"""Download individually approved direct media URLs from a local JSONL manifest."""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

MAX_BYTES = 100 * 1024 * 1024
MIME_SUFFIXES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
                 "image/gif": ".gif", "video/mp4": ".mp4", "video/webm": ".webm"}


def download(item, target):
    url = item["url"]
    if (not item.get("rights_basis", "").strip() or not item.get("record_id")
            or urlsplit(url).scheme != "https"):
        raise ValueError("HTTPS, record_id and documented rights_basis are required")
    with urlopen(Request(url, headers={"User-Agent": "MuinEarthquakeResearch/0.1"}), timeout=20) as response:
        mime = response.headers.get_content_type()
        if mime not in MIME_SUFFIXES or urlsplit(response.url).scheme != "https":
            raise ValueError("expected a direct HTTPS photo or video file")
        digest = hashlib.sha256()
        size = 0
        with tempfile.NamedTemporaryFile(dir=target) as temp:
            while chunk := response.read(128 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ValueError("file exceeds 100 MiB")
                digest.update(chunk)
                temp.write(chunk)
            if not size:
                raise ValueError("empty media file")
            checksum = digest.hexdigest()
            path = target / (checksum + MIME_SUFFIXES[mime])
            temp.flush()
            if not path.exists():
                os.link(temp.name, path)
    return {"record_id": item["record_id"], "path": path.name, "sha256": checksum,
            "bytes": size, "mime": mime, "rights_basis": item["rights_basis"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    target = Path(__file__).resolve().parents[1] / "data" / "media"
    target.mkdir(parents=True, mode=0o700, exist_ok=True)
    with args.manifest.open(encoding="utf-8") as inputs, (target / "downloads.jsonl").open("a", encoding="utf-8") as log:
        for line in inputs:
            if line.strip():
                result = download(json.loads(line), target)
                log.write(json.dumps(result) + "\n")
                log.flush()


if __name__ == "__main__":
    main()
