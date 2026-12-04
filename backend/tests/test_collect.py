import json
import os
import tempfile
import unittest
from threading import Barrier
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend import collect, media, quality, sources

START = collect.START
END = "2026-11-29T00:00:00Z"


class CollectionTests(unittest.TestCase):
    def setUp(self):
        resumable = patch.dict(collect.RESUMABLE, {}, clear=True)
        resumable.start()
        self.addCleanup(resumable.stop)

    def test_parallel_sources_keep_separate_outputs_and_report_partial_failure(self):
        ready = Barrier(2, timeout=5)

        def bluesky(*args):
            ready.wait()
            yield sources.row("bluesky", "1", START, "Earthquake in Los Angeles", kind="reply")

        def gdelt(*args):
            ready.wait()
            yield sources.row("gdelt", "1", START, "Earthquake in Los Angeles", kind="article")
            raise TimeoutError("request URL with a secret")

        args = SimpleNamespace(source=None, x_count=False, x_only=False, include_x=False, max_pages=1)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), \
             patch.dict(collect.FREE, {"bluesky": bluesky, "gdelt": gdelt}, clear=True):
            folder = Path(tmp)
            self.assertTrue(collect.run(args, START, END, folder))
            manifest = json.loads((folder / "manifest.json").read_text())
            self.assertEqual(manifest["record_count"], 2)
            self.assertEqual(manifest["response_candidates"], 1)
            self.assertEqual(manifest["sources"]["gdelt"]["notes"], ["TimeoutError"])
            self.assertEqual(manifest["sources"]["gdelt"]["status"], "partial")
            for source in ("bluesky", "gdelt"):
                path = folder / manifest["sources"][source]["folder"]
                self.assertEqual(json.loads((path / "manifest.json").read_text())["source"], source)
                self.assertEqual(json.loads((path / "records.jsonl").read_text())["source"], source)
            self.assertEqual((folder / "sources/gdelt/responses.jsonl").read_text(), "")

    def test_free_run_window_dedup_claims_and_audit(self):
        def fixture(*args):
            for key, stamp, text, query in [
                ("a", START, "Earthquake in Los Angeles caused broken glass at LAX.", "q1"),
                ("a", START, "Earthquake in Los Angeles caused broken glass at LAX.", "q2"),
                ("b", START, "Manhattan Beach flood warning and rain.", "q1"),
                ("c", END, "Earthquake in Los Angeles", "q1"),
            ]:
                yield sources.row("bluesky", key, stamp, text, query=query)

        args = SimpleNamespace(source=None, x_count=False, x_only=False, include_x=False, max_pages=1)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), \
             patch.dict(collect.FREE, {"bluesky": fixture}, clear=True), \
             patch.object(sources, "x_posts") as x:
            self.assertFalse(collect.run(args, START, END, Path(tmp)))
            x.assert_not_called()
            records = [json.loads(line) for line in (Path(tmp) / "records.jsonl").read_text().splitlines()]
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["queries"], ["q1", "q2"])
            self.assertEqual(records[0]["quality"]["claim_status"], "needs_verification")
            manifest = json.loads((Path(tmp) / "sources/bluesky/manifest.json").read_text())
            self.assertEqual(manifest["counts"]["storm_only_discarded"], 1)
            for filename in ("records.jsonl", "responses.jsonl", "audit.jsonl", "sources/bluesky/records.jsonl"):
                self.assertNotIn("flood warning", (Path(tmp) / filename).read_text())
            audit = [json.loads(line) for line in (Path(tmp) / "audit.jsonl").read_text().splitlines()]
            for record in audit:
                record["human_relevance"] = "relevant"
            self.assertEqual(quality.evaluate(audit)["precision"], 1)

    def test_bluesky_preserves_media_and_reply(self):
        page = {"posts": [{"uri": "at://did:plc:test/app.bsky.feed.post/a",
                           "record": {"createdAt": START, "text": "felt it",
                                      "reply": {"parent": {"uri": "at://did:plc:test/app.bsky.feed.post/b"}}},
                           "embed": {"images": [{"fullsize": "https://example.com/image", "alt": "Alert"}]}}]}
        with patch.object(sources, "fetch", return_value=page):
            record = next(sources.bluesky(START, END, 1, []))
        self.assertEqual(record["url"], "https://bsky.app/profile/did:plc:test/post/a")
        self.assertEqual(record["record_type"], "reply")
        self.assertEqual(record["media"][0]["alt"], "Alert")

    def test_bluesky_thread_keeps_implicit_reply_with_context(self):
        root = "at://did:plc:test/app.bsky.feed.post/root"
        post = {"uri": root, "replyCount": 1,
                "record": {"createdAt": START, "text": "Earthquake in Los Angeles"}}
        reply = {"uri": "at://did:plc:test/app.bsky.feed.post/reply",
                 "record": {"createdAt": START, "text": "That scared me.",
                            "reply": {"parent": {"uri": root}}}}
        with patch.object(sources, "QUERIES", ("quake",)), \
             patch.object(sources, "fetch", side_effect=[
                 {"posts": [post]}, {"thread": {"replies": [{"post": reply}]}}
             ]):
            records = list(sources.bluesky(START, END, 1, []))
        self.assertEqual(records[1]["context"], post["record"]["text"])
        self.assertEqual(records[1]["parent_record_id"], "bluesky:" + root)
        self.assertEqual(quality.classify(records[1])["decision"], "review")

    def test_youtube_nested_reply_uses_actual_title_and_comment_parent(self):
        video = {"snippet": {"publishedAt": START, "title": "LA earthquake report"}}
        def comment(key):
            return {"id": key, "snippet": {"publishedAt": START, "textDisplay": "I felt it", "likeCount": 1}}
        with patch.dict(os.environ, {"YOUTUBE_VIDEO_IDS": "test-video", "YOUTUBE_API_KEY": "fake"}), \
             patch.object(sources, "YOUTUBE_QUERIES", ()), \
             patch.object(sources, "fetch", side_effect=[
                 {"items": [video]},
                 {"items": [{"snippet": {"topLevelComment": comment("top"), "totalReplyCount": 1}}]},
                 {"items": [comment("nested")]}
             ]):
            records = list(sources.youtube(START, END, 1, []))
        self.assertEqual(records[-1]["context"], "LA earthquake report")
        self.assertEqual(records[-1]["record_type"], "reply")
        self.assertEqual(records[-1]["parent_record_id"], "youtube:top")

    def test_youtube_search_keeps_local_quake_videos_within_quota(self):
        def hit(key, title):
            return {"id": {"videoId": key}, "snippet": {"title": title, "description": ""}}
        search = {"items": [hit("la", "Earthquake shakes Los Angeles"), hit("jp", "Earthquake in Japan"),
                            hit("cat", "Funny cats in Los Angeles")]}
        def fetch(url, params, **kwargs):
            if url.endswith("/search"):
                return search
            if url.endswith("/videos"):
                return {"items": [{"snippet": {"publishedAt": START, "title": params["id"]}}]}
            return {"items": []}
        notes = []
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "fake", "YOUTUBE_QUOTA_UNITS": "203"}, clear=True), \
             patch.object(sources, "YOUTUBE_QUERIES", ("q1", "q2", "q3")), \
             patch.object(sources, "fetch", side_effect=fetch) as request:
            records = list(sources.youtube(START, END, 1, notes))
        self.assertEqual([r["native_id"] for r in records], [])  # quota ran out before reading videos
        self.assertEqual(request.call_count, 2)
        self.assertIn("YouTube stopped at its 203-unit quota cap", notes)
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "fake"}, clear=True), \
             patch.object(sources, "YOUTUBE_QUERIES", ("q1",)), \
             patch.object(sources, "fetch", side_effect=fetch):
            records = list(sources.youtube(START, END, 1, []))
        self.assertEqual([r["native_id"] for r in records], ["la"])

    def test_reddit_search_keeps_threads_in_window(self):
        def post(key, stamp):
            return {"data": {"id": key, "created_utc": collect.date(stamp).timestamp()}}
        listing = {"data": {"children": [post("in", "2026-11-28T18:00:00Z"), post("old", "2026-11-20T00:00:00Z")]}}
        with patch.object(sources, "REDDIT_SUBREDDITS", ("LosAngeles", "SouthBayLA")), \
             patch.object(sources, "fetch", return_value=listing) as request:
            self.assertEqual(sources.reddit_threads(START, END, {}, []), ["in"])
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args.args[1]["restrict_sr"], 1)

    def test_google_news_reads_each_day(self):
        feed = sources.ET.fromstring(
            "<rss><channel><item><title>Earthquake hits Manhattan Beach - KTLA</title>"
            "<link>https://news.google.com/rss/articles/a</link><pubDate>Sat, 28 Nov 2026 18:00:00 GMT</pubDate>"
            "<source url='https://ktla.com'>KTLA</source></item></channel></rss>")
        with patch.object(sources, "fetch", return_value=feed) as request:
            records = list(sources.google_news(START, "2026-11-29T05:00:00Z", 1, []))
        queries = sum(len(q) for *_, q in sources.GOOGLE_NEWS)
        self.assertEqual(request.call_count, 2 * queries)
        self.assertIn("after:2026-11-28 before:2026-11-29", request.call_args_list[0].args[1]["q"])
        self.assertEqual(records[0]["metadata"], {"publisher": "KTLA", "publisher_url": "https://ktla.com"})

    def test_x_reserves_across_runs_and_before_failure(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"X_SPEND_CAP_USD": "1", "X_BEARER_TOKEN": "test"}), \
             patch.object(sources, "fetch", side_effect=TimeoutError) as request:
            ledger = Path(tmp) / "ledger.sqlite"
            for _ in range(2):
                with self.assertRaises(TimeoutError):
                    list(sources.x_posts(START, END, 1, [], ledger))
            notes = []
            self.assertEqual(list(sources.x_posts(START, END, 1, notes, ledger)), [])
            self.assertEqual(request.call_count, 2)
            self.assertIn("spend cap reached", notes[0])

    def test_mixed_and_ambiguous(self):
        self.assertEqual(quality.classify(sources.row("x", "1", START, "Flooding after the earthquake at LAX."))["mixed_weather"], True)
        self.assertEqual(quality.classify(sources.row("x", "2", START, "Earthquake in Japan"))["decision"], "review")
        self.assertIsNone(quality.evaluate([{"human_relevance": "storm_only",
                                            "quality": {"decision": "exclude"}}])["precision"])

    def test_validation_rejects_invalid_reaction(self):
        record = sources.row("bluesky", "1", START, "felt it", reactions={"likeCount": -1})
        with self.assertRaises(ValueError):
            quality.validate(record)

    def test_media_requires_record_and_rights(self):
        with patch.object(media, "urlopen") as fetch:
            with self.assertRaises(ValueError):
                media.download({"url": "https://example.com/image.jpg"}, Path("."))
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
