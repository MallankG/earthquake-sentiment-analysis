import os
import unittest
from unittest.mock import patch

from backend import quality, sources

POST = {"id": "p1", "title": "Earthquake", "body": "Felt it hard in Manhattan Beach",
        "creation_date_epoch_seconds": 1795887100, "url": "https://nextdoor.com/p/p1",
        "like_count": 4, "comment_count": 1, "author": {"name": "Jane D.", "neighborhood_name": "Sand Section"},
        "comments": [{"id": "c1", "body": "Same here", "creation_date": "2026-11-28T17:40:00Z",
                      "like_count": 1, "comments": [{"id": "c2", "body": "Scary",
                                                     "creation_date": "2026-11-28T17:45:00Z"}]}]}


class NextdoorTests(unittest.TestCase):
    def test_posts_and_nested_comments_map_to_records(self):
        with patch.dict(os.environ, {"NEXTDOOR_ACCESS_TOKEN": "t"}), \
             patch.object(sources, "fetch", side_effect=lambda *a, **k: {"posts": [POST]}) as fetch:
            notes = []
            records = list(sources.nextdoor(None, None, 3, notes))
        ids = [r["record_id"] for r in records]
        self.assertEqual(ids, ["nextdoor:p1", "nextdoor:c1", "nextdoor:c2"])  # repeats across terms dropped
        for r in records:
            quality.validate(r)
            self.assertNotIn("Jane", str(r))  # author names are not stored
        self.assertEqual(records[2]["parent_record_id"], "nextdoor:c1")
        self.assertEqual(records[1]["record_type"], "comment")
        self.assertEqual(records[0]["metadata"]["neighborhood"], "Sand Section")
        self.assertEqual(fetch.call_count, len(sources.NEXTDOOR_TERMS) + 1)


if __name__ == "__main__":
    unittest.main()
