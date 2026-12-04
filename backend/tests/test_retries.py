import io
import unittest
from email.message import Message
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from backend import sources


def http_error(code, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return HTTPError("https://example.org", code, "test", headers, io.BytesIO())


class RetryTests(unittest.TestCase):
    def test_429_uses_retry_after_and_reserves_retry(self):
        reserve = Mock()
        with patch.object(sources, "pace") as pace, patch.dict(sources.NEXT_REQUEST, {}, clear=True), \
             patch.object(sources.time, "monotonic", return_value=100), \
             patch.object(sources, "urlopen", side_effect=[http_error(429, 15), io.BytesIO(b'{"ok":true}')]):
            self.assertEqual(sources.fetch("https://example.org/api", before_attempt=reserve), {"ok": True})
            self.assertGreaterEqual(sources.NEXT_REQUEST["example.org"], 115)
        self.assertEqual(pace.call_count, 2)
        reserve.assert_called_once()

    def test_permission_errors_and_long_cooldowns_stop(self):
        for code, delay in [(403, None), (429, 901)]:
            with patch.object(sources, "pace"), \
                 patch.object(sources, "urlopen", side_effect=http_error(code, delay)) as request:
                with self.assertRaises(HTTPError):
                    sources.fetch("https://example.org/api")
                request.assert_called_once()
