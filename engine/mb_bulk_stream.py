"""Stream a checksum-verified MusicBrainz JSON dump; retain CC0 fields only."""
import argparse
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from engine.mb_dump import import_stream
from engine.metadata_refresh import USER_AGENT, _atomic_json

BASE = "https://ftp.musicbrainz.org/pub/musicbrainz/data/json-dumps/"


def _read(url, limit):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=30) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Dump metadata exceeds size limit")
    return raw.decode("ascii")


class DigestReader:
    def __init__(self, source):
        self.source, self.digest, self.bytes = source, sha256(), 0
    def read(self, size=-1):
        chunk = self.source.read(size)
        self.bytes += len(chunk)
        if self.bytes > 2_500_000_000:
            raise ValueError("Dump exceeds bounded size")
        self.digest.update(chunk)
        return chunk


def download(output, *, start, end):
    snapshot = _read(BASE + "LATEST", 100).strip()
    if not re.fullmatch(r"\d{8}-\d{6}", snapshot):
        raise ValueError("Invalid official dump snapshot")
    sums = _read(BASE + snapshot + "/SHA256SUMS", 10000)
    matches = re.findall(r"^([a-f0-9]{64})\s+\*?release-group\.tar\.xz$", sums, re.M)
    if len(matches) != 1:
        raise ValueError("Missing release-group checksum")
    url = BASE + snapshot + "/release-group.tar.xz"
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=60) as response:
        stream = DigestReader(response)
        result = import_stream(stream, start, end)
        while stream.read(1024 * 1024):
            pass
    if stream.digest.hexdigest() != matches[0]:
        raise ValueError("Dump checksum mismatch")
    if result["status"] != "complete":
        summary = {k: v for k, v in result.items() if k != "rows"}
        raise ValueError("Incomplete dump scan: " + json.dumps(summary, sort_keys=True))
    result["snapshot"] = snapshot
    result["archive_sha256"] = matches[0]
    result["compressed_bytes"] = stream.bytes
    _atomic_json(Path(output), result)
    return {key: value for key, value in result.items() if key != "rows"} | {"matches": len(result["rows"])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--days", type=int, default=180)
    args = parser.parse_args(argv)
    if not 1 <= args.days <= 365:
        parser.error("--days must be between 1 and 365")
    today = datetime.now(ZoneInfo("Europe/Paris")).date()
    print(json.dumps(download(args.output, start=today.isoformat(), end=(today + timedelta(days=args.days)).isoformat()), sort_keys=True))


if __name__ == "__main__":
    main()
