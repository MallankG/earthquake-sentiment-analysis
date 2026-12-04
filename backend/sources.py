"""Read-only adapters. Every adapter emits the same record envelope."""

import base64
import hashlib
import json
import os
import re
import random
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from . import quality

UTC = timezone.utc
EVENT = "ci41581136"
# Bluesky search takes one phrase set per query, so place names are separate queries. The bare
# "earthquake" query catches posts with no place name; relevance rules sort them afterwards.
QUERIES = ('earthquake', 'earthquake "Manhattan Beach"', 'earthquake "Los Angeles"', 'earthquake LA',
           'quake "Los Angeles"', 'quake LA', 'earthquake SoCal', 'earthquake "Southern California"',
           'earthquake Torrance', 'earthquake "Redondo Beach"', 'earthquake "Hermosa Beach"',
           'earthquake "El Segundo"', 'earthquake "South Bay"', 'earthquake LAX', 'aftershock "Los Angeles"',
           'aftershock "Manhattan Beach"', 'aftershock', 'ShakeAlert', '"felt that" earthquake',
           'sismo "Los Ángeles"', 'temblor "Los Ángeles"', 'terremoto "Los Ángeles"', 'sismo California')
PACE = {"api.x.com": 4, "api.gdeltproject.org": 6, "news.google.com": 2}
BLUESKY_THREADS = 100  # reply threads expanded per call (per hour slice when resuming)
NEXT_REQUEST = {}
PACE_LOCK = Lock()
MAX_RETRY_WAIT = 900


def iso(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        dt = parsedate_to_datetime(value)
    if dt.tzinfo is None:
        raise ValueError("timestamp must include a time zone")
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def now():
    return iso(datetime.now(UTC).timestamp())


def delay_hint(headers):
    delays = []
    retry = headers.get("Retry-After")
    if retry:
        try:
            delays.append(float(retry))
        except ValueError:
            try:
                delays.append(parsedate_to_datetime(retry).timestamp() - time.time())
            except (ValueError, TypeError, OverflowError):
                pass
    for key in ("x-rate-limit-reset", "ratelimit-reset"):
        reset = headers.get(key)
        if reset:
            try:
                value = float(reset)
            except ValueError:
                try:
                    value = parsedate_to_datetime(reset).timestamp()
                except (ValueError, TypeError, OverflowError):
                    continue
            delays.append(value - time.time() if value > 1_000_000_000 else value)
    return max(0, *delays) if delays else 0


def pace(host):
    with PACE_LOCK:
        start = max(time.monotonic(), NEXT_REQUEST.get(host, 0))
        NEXT_REQUEST[host] = start + PACE.get(host, 1)
    time.sleep(max(0, start - time.monotonic()))


def fetch(url, params=None, headers=None, form=None, xml=False, before_attempt=None, body=None):
    target = urlsplit(url)
    if target.scheme != "https":
        raise ValueError("HTTPS source URL required")
    posting = bool(form) or body is not None  # POSTs are never retried: a retry could be billed twice
    req = Request(url + ("?" + urlencode(params) if params else ""),
                  data=urlencode(form).encode() if form else json.dumps(body).encode() if body is not None else None,
                  headers={"User-Agent": "MuinEarthquakeResearch/0.1",
                           **({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})})
    for attempt in range(1 if posting else 4):
        pace(target.hostname)
        if attempt and before_attempt:
            before_attempt()
        try:
            with urlopen(req, timeout=20) as response:
                payload = response.read(8_000_001)
            break
        except (HTTPError, URLError, TimeoutError, ConnectionError) as exc:
            if isinstance(exc, HTTPError):
                exc.close()
            if posting or attempt == 3:
                raise
            if isinstance(exc, HTTPError):
                if exc.code not in (408, 429, 500, 502, 503, 504):
                    raise
                hint = delay_hint(exc.headers or {})
                if hint > MAX_RETRY_WAIT:
                    raise
            else:
                hint = 0
            wait = max(hint, 2 ** (attempt + 1)) + random.uniform(0, 0.5)
            print(f"{target.hostname}: retry {attempt + 1}/3 in at least {wait:.1f}s", file=sys.stderr, flush=True)
            with PACE_LOCK:
                NEXT_REQUEST[target.hostname] = max(NEXT_REQUEST.get(target.hostname, 0),
                                                    time.monotonic() + wait)
    if len(payload) > 8_000_000:
        raise ValueError("source response exceeds size limit")
    return ET.fromstring(payload) if xml else json.loads(payload)


def row(source, identifier, stamp, text, url=None, *, kind="post", context="",
        reactions=None, media=None, parent=None, query="", timestamp_basis="created",
        metadata=None, language=None):
    language = quality.language_code(language)
    return {
        "schema_version": "0.2", "event_id": EVENT, "source": source,
        "record_id": f"{source}:{identifier}", "native_id": str(identifier),
        "record_type": kind, "created_at_utc": iso(stamp), "timestamp_basis": timestamp_basis,
        "collected_at_utc": now(), "text": text or "", "url": url,
        "language": language, "language_basis": "platform" if language else None,
        "context": context, "parent_record_id": f"{source}:{parent}" if parent else None,
        "reactions": reactions or {}, "media": media or [], "query": query,
        "metadata": metadata or {},
    }


def pages(call, params, cap, notes, label, token="cursor", response_token=None, continue_on_error=False):
    seen = set()
    for _ in range(cap):
        try:
            payload = call(params)
        except HTTPError as exc:
            if not continue_on_error or exc.code == 429:
                raise
            notes.append(f"{label}: HTTP {exc.code}, request series stopped")
            return
        yield payload
        cursor = payload.get(response_token or token)
        if not cursor:
            return
        if cursor in seen:
            notes.append(f"{label}: repeated cursor")
            return
        seen.add(cursor)
        params = {**params, token: cursor}
    notes.append(f"{label}: page cap reached")


def bluesky(start, end, cap, notes):
    """Bluesky public posts and replies from matching conversation threads."""
    host = "https://api.bsky.app"
    headers = {}
    expanded = set()
    for query in QUERIES:
        params = dict(q=query, since=start, until=end, sort="latest", limit=100)
        def call(p):
            nonlocal host, headers
            try:
                return fetch(host + "/xrpc/app.bsky.feed.searchPosts", p, headers)
            except HTTPError as exc:
                if exc.code not in (401, 403) or headers or not os.getenv("BLUESKY_APP_PASSWORD"):
                    raise
                host = "https://bsky.social"
                auth = Request(host + "/xrpc/com.atproto.server.createSession",
                               json.dumps({"identifier": os.environ["BLUESKY_IDENTIFIER"],
                                           "password": os.environ["BLUESKY_APP_PASSWORD"]}).encode(),
                               {"Content-Type": "application/json"})
                with urlopen(auth, timeout=20) as response:
                    headers = {"Authorization": "Bearer " + json.load(response)["accessJwt"]}
                return fetch(host + "/xrpc/app.bsky.feed.searchPosts", p, headers)
        for page in pages(call, params, cap, notes, f"Bluesky {query}", continue_on_error=True):
            for post in page["posts"]:
                record = bluesky_record(post, query)
                yield record
                if (post.get("replyCount", 0) and record["record_type"] != "reply"
                        and quality.classify(record)["decision"] == "retain"):
                    uri = post["uri"]
                    if uri in expanded:
                        continue
                    if len(expanded) >= BLUESKY_THREADS:
                        if "Bluesky thread cap reached" not in notes:
                            notes.append("Bluesky thread cap reached")
                        continue
                    expanded.add(uri)
                    try:
                        thread = fetch(host + "/xrpc/app.bsky.feed.getPostThread",
                                       {"uri": uri, "depth": 6, "parentHeight": 0}, headers)["thread"]
                    except HTTPError as exc:
                        if exc.code == 429:
                            raise
                        notes.append(f"Bluesky thread {uri}: HTTP {exc.code}")
                        continue
                    stack = list(thread.get("replies", []))
                    while stack:
                        node = stack.pop()
                        if "post" in node:
                            yield bluesky_record(node["post"], f"thread:{uri}", record["text"])
                            stack.extend(node.get("replies", []))


def bluesky_record(post, query, context=""):
    record = post["record"]
    uri = post["uri"]
    did, _, key = uri.removeprefix("at://").split("/", 2)
    embed = post.get("embed", {})
    view = embed.get("media", embed)
    media = [{"type": "image", "url": im.get("fullsize"), "alt": im.get("alt")}
             for im in view.get("images", [])]
    if view.get("playlist"):
        media.append({"type": "video", "url": view["playlist"],
                      "preview_url": view.get("thumbnail"), "alt": view.get("alt")})
    reply = record.get("reply", {}).get("parent", {}).get("uri")
    kind = "reply" if reply else "quote" if "record" in embed else "post"
    return row("bluesky", uri, record["createdAt"], record["text"],
               f"https://bsky.app/profile/{did}/post/{key}", kind=kind,
               parent=reply, context=context, media=media, query=query,
               reactions={k: post[k] for k in ("likeCount", "repostCount", "replyCount", "quoteCount")
                          if k in post}, metadata={"languages": record.get("langs", [])},
               language=next(iter(record.get("langs") or []), None))


GDELT_LANGUAGES = {"English": "en", "Spanish": "es", "French": "fr", "German": "de", "Portuguese": "pt",
                   "Italian": "it", "Chinese": "zh", "Japanese": "ja", "Korean": "ko", "Russian": "ru",
                   "Arabic": "ar", "Vietnamese": "vi", "Tagalog": "tl", "Hindi": "hi"}


GDELT_QUERY = ('(earthquake OR quake OR aftershock OR sismo OR terremoto OR temblor OR ShakeAlert) '
               '("Los Angeles" OR "Manhattan Beach" OR "Hermosa Beach" OR "Redondo Beach" OR "El Segundo" '
               'OR Torrance OR "South Bay" OR "Southern California")')


def gdelt(start, end, cap, notes):
    """GDELT news headlines and links for event context."""
    query = GDELT_QUERY
    first, last = (datetime.fromisoformat(t.replace("Z", "+00:00")) for t in (start, end))
    for offset in range(min(cap, (last-first).days + 1)):
        left = first + timedelta(days=offset)
        right = min(left + timedelta(days=1), last)
        if left >= right:
            break
        result = fetch("https://api.gdeltproject.org/api/v2/doc/doc", {
            "query": query, "mode": "artlist", "format": "json", "maxrecords": 250,
            "startdatetime": left.strftime("%Y%m%d%H%M%S"),
            "enddatetime": right.strftime("%Y%m%d%H%M%S"),
        })
        articles = result.get("articles", [])
        if len(articles) >= 250:
            notes.append(f"GDELT result cap reached for {left.isoformat()}")
        for item in articles:
            url = item["url"]
            stamp = datetime.strptime(item["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            yield row("gdelt", hashlib.sha256(url.encode()).hexdigest(), stamp.isoformat(),
                      item["title"], url, kind="article", query=query, timestamp_basis="indexed",
                      metadata={"publisher": item.get("domain"), "language": item.get("language")},
                      language=GDELT_LANGUAGES.get(item.get("language")))
        if right < last and offset + 1 < cap:
            time.sleep(5)
    if first + timedelta(days=cap) < last:
        notes.append("GDELT day cap reached")


def usgs(start, end, cap, notes):
    """USGS earthquake catalogue and official hazard-product references."""
    endpoint = "https://earthquake.usgs.gov/fdsnws/event/1/query"
    detail = fetch(endpoint, {"format": "geojson", "eventid": EVENT})
    nearby = fetch(endpoint, {"format": "geojson", "latitude": 33.85, "longitude": -118.48,
                             "maxradiuskm": 35, "starttime": start, "endtime": end,
                             "minmagnitude": 2.5, "limit": 500, "orderby": "time-asc"})
    if len(nearby["features"]) == 500:
        notes.append("USGS regional catalog limit reached")
    for event in [detail, *nearby["features"]]:
        if event["id"] != EVENT and event["properties"]["time"] < detail["properties"]["time"]:
            continue
        props = event["properties"]
        products = {k: [{name: asset.get("url") for name, asset in p.get("contents", {}).items()
                         if name.endswith((".xml", ".json", ".csv", ".zip"))}
                        for p in props.get("products", {}).get(k, [])]
                    for k in ("shakemap", "dyfi", "losspager")}
        yield row("usgs", event["id"], props["time"] / 1000, props["title"], props.get("url"),
                  kind="official_event", timestamp_basis="origin", language="en",
                  metadata={"coordinates": event["geometry"]["coordinates"], "magnitude": props["mag"],
                            "status": props["status"], "products": products,
                            "relation": "mainshock" if event["id"] == EVENT else "nearby_after_mainshock"})
    yield from dyfi_zips(detail, notes)


def dyfi_zips(detail, notes):
    """USGS 'Did You Feel It?' intensity and response counts per ZIP code (latest product)."""
    product = next(iter(detail["properties"]["products"].get("dyfi", [])), None)
    asset = (product or {}).get("contents", {}).get("dyfi_zip.geojson")
    if not asset:
        notes.append("USGS DYFI ZIP summary not published")
        return
    for feature in fetch(asset["url"])["features"]:
        props = feature["properties"]
        code = str(props["name"]).split("<br>")[0].strip()
        coordinates = ((feature.get("geometry") or {}).get("coordinates") or [])[:2] or None
        yield row("usgs", f"dyfi-zip:{code}", product["updateTime"] / 1000, "", asset["url"],
                  kind="felt_report_zip", timestamp_basis="product_updated", language="en",
                  metadata={"zip": code, "cdi": props["cdi"], "responses": props["nresp"],
                            "distance_km": props.get("dist"), "population": props.get("population"),
                            "coordinates": coordinates})


FIRECRAWL_QUERIES = ('earthquake "Manhattan Beach"', 'earthquake "Los Angeles" aftershock', 'sismo "Los Ángeles"')
RELATIVE = re.compile(r"(\d+)\s+(minute|hour|day|week)s?\s+ago", re.I)


def loose_date(text, collected):
    """News dates arrive as ISO, 'Nov 29, 2026' or '3 hours ago'. Returns (UTC datetime, basis) or (None, None)."""
    text = (text or "").strip()
    match = RELATIVE.fullmatch(text)
    if match:
        return collected - timedelta(**{match[2].lower() + "s": int(match[1])}), "relative_search_date"
    try:
        return datetime.fromisoformat(iso(text).replace("Z", "+00:00")), "published"
    except (ValueError, TypeError, AttributeError):
        pass
    for pattern in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).replace(tzinfo=UTC), "published_date"
        except ValueError:
            continue
    return None, None


def firecrawl_news(start, end, cap, notes):
    """Fallback news search through Firecrawl. Runs only when GDELT has nothing; spends at most FIRECRAWL_MAX_CREDITS."""
    budget = int(os.getenv("FIRECRAWL_MAX_CREDITS", "20"))
    headers = {"Authorization": "Bearer " + os.environ["FIRECRAWL_API_KEY"]}
    first, last = (datetime.fromisoformat(t.replace("Z", "+00:00")) for t in (start, end))
    tbs = f"cdr:1,cd_min:{first:%m/%d/%Y},cd_max:{last:%m/%d/%Y}"
    collected = datetime.now(UTC)
    spent = undated = 0
    for query in FIRECRAWL_QUERIES:
        if spent + 2 > budget:  # a 10-result search costs 2 credits
            notes.append(f"Firecrawl stopped at its {budget}-credit cap")
            break
        payload = fetch("https://api.firecrawl.dev/v2/search", headers=headers,
                        body={"query": query, "sources": [{"type": "news"}], "limit": 10, "tbs": tbs})
        spent += payload.get("creditsUsed") or 2
        for item in (payload.get("data") or {}).get("news") or []:
            url = item.get("url")
            stamp, basis = loose_date(item.get("date"), collected)
            if not url or urlsplit(url).scheme not in ("http", "https"):
                continue
            if stamp is None:
                undated += 1
                continue
            yield row("firecrawl", hashlib.sha256(url.encode()).hexdigest(), stamp.isoformat(),
                      f"{item.get('title') or ''} {item.get('snippet') or ''}".strip(), url, kind="article",
                      query=query, timestamp_basis=basis,
                      metadata={"publisher": urlsplit(url).hostname, "firecrawl_credits": spent})
    if undated:
        notes.append(f"Firecrawl: {undated} results without a usable date were skipped")
    notes.append({"firecrawl_credits_used": spent})


# Each search returns at most 100 headlines a day, so narrower queries recover more of the busiest days.
GOOGLE_NEWS = (("en-US", "US", "US:en", ('earthquake "Manhattan Beach"', 'earthquake "Los Angeles"',
                                         'quake "Los Angeles"', 'aftershock "Los Angeles"',
                                         'aftershock "Manhattan Beach"', 'earthquake Torrance',
                                         'earthquake "Redondo Beach"', 'earthquake "Hermosa Beach"',
                                         'earthquake "El Segundo"', 'earthquake LAX', 'earthquake "South Bay"',
                                         'earthquake "Southern California"', 'earthquake damage "Los Angeles"',
                                         'ShakeAlert earthquake California', 'earthquake "Long Beach"')),
               ("es-419", "US", "US:es-419", ('sismo "Los Ángeles"', 'terremoto "Los Ángeles"',
                                              'temblor "Los Ángeles"', 'sismo California')))


def google_news(start, end, cap, notes):
    """Headlines from Google News RSS search, one day at a time because each search returns at most 100."""
    first, last = (datetime.fromisoformat(t.replace("Z", "+00:00")).date() for t in (start, end))
    day = first
    while day <= last:
        for hl, gl, ceid, queries in GOOGLE_NEWS:
            for query in queries:
                root = fetch("https://news.google.com/rss/search", {
                    "q": f"{query} after:{day} before:{day + timedelta(days=1)}", "hl": hl, "gl": gl, "ceid": ceid,
                }, xml=True)
                items = root.findall(".//item")
                if len(items) >= 100:
                    notes.append(f"Google News {query} on {day}: 100-result cap")
                for item in items:
                    link, source, stamp = item.findtext("link"), item.find("source"), item.findtext("pubDate")
                    if not link or not stamp or urlsplit(link).scheme != "https":
                        continue
                    yield row("google_news", hashlib.sha256(link.encode()).hexdigest(), stamp, item.findtext("title"),
                              link, kind="article", query=query,
                              metadata={"publisher": source.text if source is not None else None,
                                        "publisher_url": source.get("url") if source is not None else None})
        day += timedelta(days=1)


def configured(name):
    return [entry.strip() for entry in os.getenv(name, "").split(",") if entry.strip()]


def rss(start, end, cap, notes):
    """Headlines from configured publisher or agency feeds."""
    for url in configured("NEWS_FEEDS"):
        root = fetch(url, xml=True)
        for item in root.findall(".//item") + root.findall("{*}entry"):
            stamp = item.findtext("{*}pubDate") or item.findtext("{*}published")
            link = item.find("{*}link")
            if not stamp or link is None:
                continue
            target = link.get("href") or link.text
            if target and urlsplit(target).scheme in ("http", "https"):
                yield row("rss", hashlib.sha256(target.encode()).hexdigest(), stamp,
                          item.findtext("{*}title"), target, kind="article", query=url,
                          metadata={"publisher": urlsplit(target).hostname})


def news_seeds(start, end, cap, notes):
    """Hand-selected news stories bundled as a fallback index."""
    path = os.path.join(os.path.dirname(__file__), "news_seeds.json")
    with open(path, encoding="utf-8") as handle:
        for item in json.load(handle):
            url = item["url"]
            yield row("news_seed", hashlib.sha256(url.encode()).hexdigest(), item["timestamp"],
                      item["title"], url, kind="article", query="curated_event_articles",
                      timestamp_basis=item.get("timestamp_basis", "created"),
                      metadata={"publisher": item["publisher"]})
    notes.append("Curated seed, limited to manually sourced event articles")


REDDIT_SUBREDDITS = ("LosAngeles", "AskLosAngeles", "SouthBayLA", "Earthquakes", "socal", "California",
                     "longbeach", "Torrance", "ManhattanBeach", "burbank", "Pasadena", "orangecounty",
                     "SantaMonica", "Glendale", "Inglewood")
REDDIT_TERMS = "earthquake OR quake OR aftershock OR temblor OR sismo"


def reddit_threads(start, end, headers, notes):
    """Find quake threads posted in the window across LA subreddits."""
    first, last = (datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() for t in (start, end))
    found = []
    for sub in REDDIT_SUBREDDITS:
        listing = fetch(f"https://oauth.reddit.com/r/{sub}/search", {
            "q": REDDIT_TERMS, "restrict_sr": 1, "sort": "new", "t": "month", "limit": 100, "raw_json": 1,
        }, headers)
        children = listing["data"]["children"]
        if len(children) == 100:
            notes.append(f"Reddit r/{sub}: 100-result search cap")
        found += [c["data"]["id"] for c in children if first <= c["data"]["created_utc"] < last]
    return list(dict.fromkeys(found))


def reddit(start, end, cap, notes):
    """Reddit posts and public comments from configured threads and quake threads found by search."""
    creds = f'{os.environ["REDDIT_CLIENT_ID"]}:{os.environ["REDDIT_CLIENT_SECRET"]}'
    headers = {"User-Agent": os.environ["REDDIT_USER_AGENT"]}
    token = fetch("https://www.reddit.com/api/v1/access_token", headers={
        **headers, "Authorization": "Basic " + base64.b64encode(creds.encode()).decode(),
    }, form={"grant_type": "client_credentials"})["access_token"]
    headers["Authorization"] = "Bearer " + token
    threads = list(dict.fromkeys(configured("REDDIT_THREAD_IDS") + reddit_threads(start, end, headers, notes)))
    notes.append({"reddit_threads": len(threads)})
    for thread in threads[:int(os.getenv("REDDIT_MAX_THREADS", "150"))]:
        if not re.fullmatch(r"[a-z0-9]+", thread):
            raise ValueError("invalid Reddit thread ID")
        listings = fetch(f"https://oauth.reddit.com/comments/{thread}",
                         {"limit": 500, "depth": 10, "sort": "old", "raw_json": 1}, headers)
        post = listings[0]["data"]["children"][0]["data"]
        title = post["title"]
        yield row("reddit", post["name"], post["created_utc"], title + " " + post.get("selftext", ""),
                  "https://www.reddit.com" + post["permalink"], query=thread,
                  reactions={"score": post["score"], "comments": post["num_comments"]})
        stack = list(listings[1]["data"]["children"])
        while stack:
            node = stack.pop()
            if node["kind"] == "more":
                notes.append(f"Reddit {thread}: additional comments omitted by thread response")
                continue
            item = node["data"]
            if item["body"] not in ("[deleted]", "[removed]"):
                yield row("reddit", item["name"], item["created_utc"], item["body"],
                          "https://www.reddit.com" + item["permalink"], kind="comment",
                          context=title, parent=item["parent_id"], query=thread,
                          reactions={"score": item["score"]})
            if isinstance(item.get("replies"), dict):
                stack.extend(item["replies"]["data"]["children"])


YOUTUBE_QUERIES = ("Los Angeles earthquake", "Manhattan Beach earthquake", "LA earthquake aftershock",
                   "Southern California earthquake", "earthquake South Bay Torrance Redondo",
                   "LA earthquake today", "earthquake Hermosa Beach El Segundo", "LAX earthquake",
                   "earthquake damage Los Angeles", "ShakeAlert earthquake", "terremoto Los Ángeles",
                   "sismo Los Ángeles", "temblor Los Ángeles hoy")
YOUTUBE_SEARCH_PAGES = 3  # 50 results a page, 100 quota units a page


class YouTubeQuotaReached(Exception):
    pass


def youtube(start, end, cap, notes):
    """YouTube comments and replies on configured videos and on quake videos found by search."""
    try:
        yield from youtube_videos(start, end, cap, notes)
    except YouTubeQuotaReached:
        notes.append(f"YouTube stopped at its {os.getenv('YOUTUBE_QUOTA_UNITS', '8000')}-unit quota cap")


def youtube_videos(start, end, cap, notes):
    budget = int(os.getenv("YOUTUBE_QUOTA_UNITS", "8000"))  # the free daily quota is 10,000 units
    used = 0

    def reserve(units):
        nonlocal used
        if used + units > budget:
            raise YouTubeQuotaReached
        used += units

    def read(resource, params, units=1):  # search costs 100 units, every other read 1
        reserve(units)
        return fetch(f"https://www.googleapis.com/youtube/v3/{resource}", params,
                     before_attempt=lambda: reserve(units))

    key = os.environ["YOUTUBE_API_KEY"]
    chosen = configured("YOUTUBE_VIDEO_IDS")
    for query in YOUTUBE_QUERIES:
        params = {"part": "snippet", "q": query, "type": "video", "publishedAfter": start,
                  "publishedBefore": end, "maxResults": 50, "order": "relevance", "key": key}
        for page in pages(lambda p: read("search", p, 100), params, YOUTUBE_SEARCH_PAGES, notes,
                          f"YouTube search {query}",
                          "pageToken", "nextPageToken", continue_on_error=True):
            for item in page.get("items", []):
                info = item["snippet"]
                text = f"{info.get('title', '')} {info.get('description', '')}"
                # Search matches many unrelated quakes: keep videos that name the quake and an LA place.
                if quality.QUAKE.search(text) and quality.PLACE.search(text):
                    chosen.append(item["id"]["videoId"])
    chosen = list(dict.fromkeys(chosen))[:int(os.getenv("YOUTUBE_MAX_VIDEOS", "200"))]
    notes.append({"youtube_videos": len(chosen)})
    for video in chosen:
        videos = read("videos", {"part": "snippet", "id": video, "key": key}).get("items", [])
        for result in videos:
            info = result["snippet"]
            watch_url = f"https://www.youtube.com/watch?v={video}"
            yield row("youtube", video, info["publishedAt"], info["title"], watch_url,
                      kind="video", query=video,
                      language=info.get("defaultAudioLanguage") or info.get("defaultLanguage"), media=[{"type": "video", "url": watch_url,
                          "preview_url": info.get("thumbnails", {}).get("high", {}).get("url")}])
        if not videos:
            notes.append(f"YouTube {video}: video metadata unavailable")
            continue
        title = videos[0]["snippet"]["title"]
        params = {"part": "snippet", "videoId": video, "textFormat": "plainText",
                  "maxResults": 100, "key": key}
        def call(p):
            return read("commentThreads", p)
        expanded = 0
        # continue_on_error: videos with comments turned off answer 403; skip them, not the whole source.
        for page in pages(call, params, cap, notes, f"YouTube {video}", "pageToken", "nextPageToken",
                          continue_on_error=True):
            for thread in page.get("items", []):
                top = thread["snippet"]["topLevelComment"]
                item = top["snippet"]
                yield row("youtube", top["id"], item["publishedAt"], item["textDisplay"],
                          f"https://www.youtube.com/watch?v={video}&lc={top['id']}",
                          kind="comment", context=title, parent=video,
                          query=video, reactions={"likes": item["likeCount"],
                                                  "replies": thread["snippet"]["totalReplyCount"]})
                if not thread["snippet"]["totalReplyCount"]:
                    continue
                if expanded >= cap:
                    if f"YouTube {video}: reply thread cap reached" not in notes:
                        notes.append(f"YouTube {video}: reply thread cap reached")
                    continue
                expanded += 1
                def replies(p):
                    return read("comments", p)
                reply_params = {k: v for k, v in params.items() if k != "videoId"}
                reply_params["parentId"] = top["id"]
                for batch in pages(replies, reply_params, cap, notes, f"YouTube {top['id']}",
                                   "pageToken", "nextPageToken", continue_on_error=True):
                    for comment in batch.get("items", []):
                        reply = comment["snippet"]
                        yield row("youtube", comment["id"], reply["publishedAt"], reply["textDisplay"],
                                  f"https://www.youtube.com/watch?v={video}&lc={comment['id']}",
                                  kind="reply", context=title, parent=top["id"], query=video,
                                  reactions={"likes": reply["likeCount"]})


MASTODON_TAGS = ("earthquake", "quake", "aftershock", "sismo", "temblor", "terremoto", "shakealert",
                 "laquake", "losangeles")


def mastodon(start, end, cap, notes):
    """Public earthquake hashtag posts from configured Mastodon servers."""
    for base in configured("MASTODON_INSTANCES"):
        for tag in MASTODON_TAGS:
            params = {"limit": 40}
            for _ in range(cap):
                batch = fetch(base.rstrip("/") + f"/api/v1/timelines/tag/{tag}", params)
                if not batch:
                    break
                for item in batch:
                    if item["visibility"] == "public" and not item.get("reblog"):
                        yield row("mastodon", item["uri"], item["created_at"], item["content"],
                                  item["url"], query=tag, language=item.get("language"), kind="reply" if item.get("in_reply_to_id") else "post",
                                  reactions={k: item[k] for k in ("replies_count", "reblogs_count",
                                                                   "favourites_count")},
                                  media=[{"type": m["type"], "url": m["url"],
                                          "alt": m.get("description")} for m in item["media_attachments"]])
                if iso(batch[-1]["created_at"]) < start:
                    break
                params["max_id"] = batch[-1]["id"]
            else:
                notes.append(f"Mastodon {base}/{tag}: page cap reached")


NEXTDOOR_TERMS = ("earthquake", "aftershock", "shaking", "temblor", "sismo")


def nextdoor_comments(comments, post_id, title):
    stack = [(c, post_id) for c in comments]
    while stack:
        item, parent = stack.pop()
        yield row("nextdoor", item["id"], item["creation_date"], item.get("body"), kind="comment",
                  context=title, parent=parent, query=f"post:{post_id}",
                  reactions={k: item[k] for k in ("like_count", "reply_count", "downvote_count")
                             if type(item.get(k)) is int},
                  media=[{"type": "unknown", "url": u} for u in item.get("media") or []
                         if isinstance(u, str) and u.startswith("https://")])
        stack.extend((child, item["id"]) for child in item.get("comments") or [])


def nextdoor(start, end, cap, notes):
    """Public 'anyone' Nextdoor posts and comments near the epicenter (Search API beta, last 7 days only)."""
    headers = {"Authorization": "Bearer " + os.environ["NEXTDOOR_ACCESS_TOKEN"]}
    seen = set()
    for term in NEXTDOOR_TERMS:
        for page in range(1, cap + 1):
            params = {"query": term, "lat": 33.85, "lon": -118.48, "radius": 15,
                      "include_comments": "true", "current_page": page}
            payload = fetch("https://nextdoor.com/content_api/v2/search_post", params, headers)
            posts = payload if isinstance(payload, list) else (
                payload.get("posts") or payload.get("data") or payload.get("results") or [])
            fresh = [p for p in posts if p["id"] not in seen]
            # ponytail: paging param is undocumented beyond current_page; stop when a page adds nothing new.
            if not fresh:
                break
            for post in fresh:
                seen.add(post["id"])
                title = post.get("title") or ""
                yield row("nextdoor", post["id"], post["creation_date_epoch_seconds"],
                          f"{title} {post.get('body') or ''}".strip(), post.get("url"), query=term,
                          reactions={k: post[k] for k in ("like_count", "comment_count", "downvote_count")
                                     if type(post.get(k)) is int},
                          media=[{"type": "unknown", "url": u} for u in post.get("media") or []
                                 if isinstance(u, str) and u.startswith("https://")],
                          metadata={"category": post.get("category"),
                                    "reaction_types": post.get("reaction_types"),
                                    "neighborhood": (post.get("author") or {}).get("neighborhood_name"),
                                    "agency_type": ((post.get("author") or {}).get("agency_info") or {}).get("type"),
                                    "lat": post.get("latitude"), "lon": post.get("longitude")})
                yield from nextdoor_comments(post.get("comments") or [], post["id"], title or post.get("body", "")[:200])
        else:
            notes.append(f"Nextdoor {term}: page cap reached")
    notes.append("Nextdoor Search API returns only posts from the last 7 days")


X_LEGACY_QUERY = '(earthquake OR quake OR aftershock OR sismo OR terremoto OR ShakeAlert) ("Los Angeles" OR "Manhattan Beach" OR "Hermosa Beach" OR "South Bay" OR LAX OR SoCal) -is:retweet'
X_TOPIC = '(earthquake OR quake OR aftershock OR tremor OR sismo OR temblor OR terremoto OR ShakeAlert OR "felt that" OR "ground shook" OR "did you feel it")'
X_PLACES = '("Los Angeles" OR "Manhattan Beach" OR "Hermosa Beach" OR "Redondo Beach" OR "El Segundo" OR "South Bay" OR Torrance OR LAX OR SoCal OR "Southern California")'
X_REGION = '(place:"Los Angeles" OR bounding_box:[-118.60 33.73 -118.20 34.08])'
X_QUERIES = {
    "hybrid": f'(({X_TOPIC} ({X_PLACES} OR {X_REGION})) OR url:"earthquake.usgs.gov/earthquakes/eventpage/ci41581136") -is:retweet',
    "geographic": f"{X_REGION} -is:retweet",
    "legacy": X_LEGACY_QUERY,
}


def x_query():
    try:
        return X_QUERIES[os.getenv("X_SEARCH_SCOPE", "hybrid")]
    except KeyError as exc:
        raise ValueError("X_SEARCH_SCOPE must be hybrid, geographic, or legacy") from exc


def x_budget_millidollars(value):
    try:
        amount = Decimal(value)
        if amount.is_finite() and 0 < amount <= 450:
            cents = amount * 100
            if cents == cents.to_integral_value():
                return int(cents) * 10
    except InvalidOperation:
        pass
    raise ValueError("X_SPEND_CAP_USD must be a positive dollar amount up to 450 with no fractions of a cent")


class XBudgetReached(Exception):
    pass


def x_posts(start, end, cap, notes, ledger, archive=False, counts=False, *,
            token=None, save_page=None, page_size=100, query=None):
    """Optional paid X search with a shared spending ledger."""
    # Reserve the worst-case cost before each request, including failures.
    budget = x_budget_millidollars(os.getenv("X_SPEND_CAP_USD", "99.95"))
    endpoint = ("counts/" if counts else "search/") + ("all" if archive else "recent")
    headers = {"Authorization": "Bearer " + os.environ["X_BEARER_TOKEN"]}
    query = query or x_query()
    params = dict(query=query, start_time=start, end_time=end)
    media_cost = int(os.getenv("X_MEDIA_PAGE_RESERVE_MILLIDOLLARS", "0"))
    if not counts:
        params.update({"max_results": page_size, "sort_order": "recency",
                       "tweet.fields": "created_at,public_metrics,lang,referenced_tweets,attachments"})
        if media_cost > 0:
            params.update({"expansions": "attachments.media_keys",
                           "media.fields": "type,url,preview_image_url,alt_text,width,height,duration_ms,variants"})
    seen = {token} if token else set()
    if token:
        params["next_token"] = token
    cost = (10 if archive else 5) if counts else page_size * 5 + max(0, media_cost)
    def reserve():
        with closing(sqlite3.connect(ledger, isolation_level="IMMEDIATE")) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS reservations (millidollars INTEGER NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            total = db.execute("SELECT COALESCE(SUM(millidollars),0) FROM reservations").fetchone()[0]
            if total + cost > budget:
                raise XBudgetReached
            return db.execute("INSERT INTO reservations VALUES (?)", (cost,)).lastrowid

    for _ in range(cap):
        def reserve_attempt():
            nonlocal reservation
            reservation = reserve()
        try:
            reservation = reserve()
            payload = fetch("https://api.x.com/2/tweets/" + endpoint, params, headers,
                            before_attempt=reserve_attempt)
        except XBudgetReached:
            notes.append("X local spend cap reached (worst-case reservations)")
            return
        if payload.get("errors"):
            notes.append("X returned partial response errors")
            return
        if save_page and type(payload.get("meta", {}).get("result_count")) is not int:
            notes.append("X response had no result count. The checkpoint was kept.")
            return
        cursor = payload.get("meta", {}).get("next_token")
        if cursor in seen:
            notes.append("X returned a repeated cursor")
            return
        if counts:
            notes.append({"query": query, "reported_count": sum(x["tweet_count"] for x in payload.get("data", []))})
        else:
            expanded = {a["media_key"]: {
                "media_key": a["media_key"], "type": "image" if a["type"] == "photo" else a["type"],
                "url": a.get("url"), "preview_url": a.get("preview_image_url"),
                "alt": a.get("alt_text"), "variants": a.get("variants", []),
                "width": a.get("width"), "height": a.get("height"), "duration_ms": a.get("duration_ms"),
            } for a in payload.get("includes", {}).get("media", [])}
            page = []
            for item in payload.get("data", []):
                ref = next(iter(item.get("referenced_tweets", [])), {})
                kind = {"replied_to": "reply", "quoted": "quote", "retweeted": "repost"}.get(ref.get("type"), "post")
                page.append(row("x", item["id"], item["created_at"], item["text"],
                          "https://x.com/i/web/status/" + item["id"], kind=kind,
                          parent=ref.get("id"), query=query, reactions=item.get("public_metrics"),
                          media=[expanded.get(k, {"media_key": k, "type": "unknown"})
                                 for k in item.get("attachments", {}).get("media_keys", [])],
                          metadata={"language": item.get("lang")}, language=item.get("lang")))
            if save_page:
                save_page(page, cursor, reservation, len(page) * 5 + max(0, media_cost))
            else:
                yield from page
        if not cursor:
            return
        seen.add(cursor)
        params["next_token"] = cursor
    if not save_page:
        notes.append("X page cap reached")
