"""Read-only adapters. Every adapter emits the same record envelope."""

import base64
import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from . import quality

UTC = timezone.utc
EVENT = "ci41581136"
QUERIES = ('earthquake "Manhattan Beach"', 'earthquake "Los Angeles"',
           'aftershock "South Bay"', 'sismo "Los Ángeles"', 'ShakeAlert "Los Angeles"')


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


def fetch(url, params=None, headers=None, form=None, xml=False):
    if urlsplit(url).scheme != "https":
        raise ValueError("HTTPS source URL required")
    req = Request(url + ("?" + urlencode(params) if params else ""),
                  data=urlencode(form).encode() if form else None,
                  headers={"User-Agent": "MuinEarthquakeResearch/0.1", **(headers or {})})
    with urlopen(req, timeout=20) as response:
        payload = response.read(8_000_001)
    if len(payload) > 8_000_000:
        raise ValueError("source response exceeds size limit")
    return ET.fromstring(payload) if xml else json.loads(payload)


def row(source, identifier, stamp, text, url=None, *, kind="post", context="",
        reactions=None, media=None, parent=None, query="", timestamp_basis="created",
        metadata=None):
    return {
        "schema_version": "0.1", "event_id": EVENT, "source": source,
        "record_id": f"{source}:{identifier}", "native_id": str(identifier),
        "record_type": kind, "created_at_utc": iso(stamp), "timestamp_basis": timestamp_basis,
        "collected_at_utc": now(), "text": text or "", "url": url,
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
                    if len(expanded) >= min(cap, 20):
                        if "Bluesky thread cap reached" not in notes:
                            notes.append("Bluesky thread cap reached")
                        continue
                    expanded.add(uri)
                    try:
                        thread = fetch(host + "/xrpc/app.bsky.feed.getPostThread",
                                       {"uri": uri, "depth": 3, "parentHeight": 0}, headers)["thread"]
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
                          if k in post}, metadata={"languages": record.get("langs", [])})


def gdelt(start, end, cap, notes):
    """GDELT news headlines and links for event context."""
    query = '(earthquake OR aftershock OR sismo OR terremoto) ("Los Angeles" OR "Manhattan Beach" OR "Hermosa Beach")'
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
                      metadata={"publisher": item.get("domain"), "language": item.get("language")})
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
                  kind="official_event", timestamp_basis="origin",
                  metadata={"coordinates": event["geometry"]["coordinates"], "magnitude": props["mag"],
                            "status": props["status"], "products": products,
                            "relation": "mainshock" if event["id"] == EVENT else "nearby_after_mainshock"})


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


def reddit(start, end, cap, notes):
    """Reddit posts and public comments from configured earthquake threads."""
    creds = f'{os.environ["REDDIT_CLIENT_ID"]}:{os.environ["REDDIT_CLIENT_SECRET"]}'
    headers = {"User-Agent": os.environ["REDDIT_USER_AGENT"]}
    token = fetch("https://www.reddit.com/api/v1/access_token", headers={
        **headers, "Authorization": "Basic " + base64.b64encode(creds.encode()).decode(),
    }, form={"grant_type": "client_credentials"})["access_token"]
    headers["Authorization"] = "Bearer " + token
    for thread in configured("REDDIT_THREAD_IDS")[:cap]:
        if not re.fullmatch(r"[a-z0-9]+", thread):
            raise ValueError("invalid Reddit thread ID")
        listings = fetch(f"https://oauth.reddit.com/comments/{thread}",
                         {"limit": 100, "depth": 4, "sort": "old", "raw_json": 1}, headers)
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


def youtube(start, end, cap, notes):
    """YouTube video details, public comments and replies from selected videos."""
    for video in configured("YOUTUBE_VIDEO_IDS"):
        key = os.environ["YOUTUBE_API_KEY"]
        videos = fetch("https://www.googleapis.com/youtube/v3/videos",
                       {"part": "snippet", "id": video, "key": key}).get("items", [])
        for result in videos:
            info = result["snippet"]
            watch_url = f"https://www.youtube.com/watch?v={video}"
            yield row("youtube", video, info["publishedAt"], info["title"], watch_url,
                      kind="video", query=video, media=[{"type": "video", "url": watch_url,
                          "preview_url": info.get("thumbnails", {}).get("high", {}).get("url")}])
        if not videos:
            notes.append(f"YouTube {video}: video metadata unavailable")
            continue
        title = videos[0]["snippet"]["title"]
        params = {"part": "snippet", "videoId": video, "textFormat": "plainText",
                  "maxResults": 100, "key": key}
        def call(p):
            return fetch("https://www.googleapis.com/youtube/v3/commentThreads", p)
        expanded = 0
        for page in pages(call, params, cap, notes, f"YouTube {video}", "pageToken", "nextPageToken"):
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
                    return fetch("https://www.googleapis.com/youtube/v3/comments", p)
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


def mastodon(start, end, cap, notes):
    """Public earthquake hashtag posts from configured Mastodon servers."""
    for base in configured("MASTODON_INSTANCES"):
        for tag in ("earthquake", "sismo", "aftershock"):
            params = {"limit": 40}
            for _ in range(cap):
                batch = fetch(base.rstrip("/") + f"/api/v1/timelines/tag/{tag}", params)
                if not batch:
                    break
                for item in batch:
                    if item["visibility"] == "public" and not item.get("reblog"):
                        yield row("mastodon", item["uri"], item["created_at"], item["content"],
                                  item["url"], query=tag, kind="reply" if item.get("in_reply_to_id") else "post",
                                  reactions={k: item[k] for k in ("replies_count", "reblogs_count",
                                                                   "favourites_count")},
                                  media=[{"type": m["type"], "url": m["url"],
                                          "alt": m.get("description")} for m in item["media_attachments"]])
                if iso(batch[-1]["created_at"]) < start:
                    break
                params["max_id"] = batch[-1]["id"]
            else:
                notes.append(f"Mastodon {base}/{tag}: page cap reached")


def x_posts(start, end, cap, notes, ledger, archive=False, counts=False):
    """Optional paid X search with a shared spending ledger."""
    # Reserve the worst-case cost before each request, including failures. No expansions.
    budget = int(os.getenv("X_SPEND_CAP_USD", "50")) * 1000
    if not 0 < budget <= 450_000:
        raise ValueError("X_SPEND_CAP_USD must be an integer from 1 to 450")
    endpoint = ("counts/" if counts else "search/") + ("all" if archive else "recent")
    headers = {"Authorization": "Bearer " + os.environ["X_BEARER_TOKEN"]}
    query = '(earthquake OR quake OR aftershock OR sismo OR terremoto OR ShakeAlert) ("Los Angeles" OR "Manhattan Beach" OR "Hermosa Beach" OR "South Bay" OR LAX OR SoCal) -is:retweet'
    params = dict(query=query, start_time=start, end_time=end)
    media_cost = int(os.getenv("X_MEDIA_PAGE_RESERVE_MILLIDOLLARS", "0"))
    if not counts:
        params.update({"max_results": 100, "tweet.fields": "created_at,public_metrics,lang,referenced_tweets,attachments"})
        if media_cost > 0:
            params.update({"expansions": "attachments.media_keys",
                           "media.fields": "type,url,preview_image_url,alt_text,width,height,duration_ms,variants"})
    seen = set()
    for _ in range(cap):
        cost = (10 if archive else 5) if counts else 500 + max(0, media_cost)
        with sqlite3.connect(ledger, isolation_level="IMMEDIATE") as db:
            db.execute("CREATE TABLE IF NOT EXISTS reservations (millidollars INTEGER NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            total = db.execute("SELECT COALESCE(SUM(millidollars),0) FROM reservations").fetchone()[0]
            if total + cost > budget:
                notes.append("X local spend cap reached (worst-case reservations)")
                return
            db.execute("INSERT INTO reservations VALUES (?)", (cost,))
        payload = fetch("https://api.x.com/2/tweets/" + endpoint, params, headers)
        if payload.get("errors"):
            notes.append("X returned partial response errors")
        if counts:
            notes.append({"query": query, "reported_count": sum(x["tweet_count"] for x in payload.get("data", []))})
        else:
            expanded = {a["media_key"]: {
                "media_key": a["media_key"], "type": "image" if a["type"] == "photo" else a["type"],
                "url": a.get("url"), "preview_url": a.get("preview_image_url"),
                "alt": a.get("alt_text"), "variants": a.get("variants", []),
                "width": a.get("width"), "height": a.get("height"), "duration_ms": a.get("duration_ms"),
            } for a in payload.get("includes", {}).get("media", [])}
            for item in payload.get("data", []):
                ref = next(iter(item.get("referenced_tweets", [])), {})
                kind = {"replied_to": "reply", "quoted": "quote", "retweeted": "repost"}.get(ref.get("type"), "post")
                yield row("x", item["id"], item["created_at"], item["text"],
                          "https://x.com/i/web/status/" + item["id"], kind=kind,
                          parent=ref.get("id"), query=query, reactions=item.get("public_metrics"),
                          media=[expanded.get(k, {"media_key": k, "type": "unknown"})
                                 for k in item.get("attachments", {}).get("media_keys", [])],
                          metadata={"language": item.get("lang")})
        cursor = payload.get("meta", {}).get("next_token")
        if not cursor:
            return
        if cursor in seen:
            notes.append("X returned a repeated cursor")
            return
        seen.add(cursor)
        params["next_token"] = cursor
    notes.append("X page cap reached")
