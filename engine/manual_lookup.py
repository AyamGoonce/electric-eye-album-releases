"""Bounded MusicBrainz core lookup for owner-entered releases.

Exact artist, title, type and date produce a review candidate, never an
automatic identity merge. Attempts are stored in the inventory checkpoint.
"""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from time import sleep
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from engine.adapters import normalize_candidate
from engine.checkpoint import create_checkpoint, load_current
from engine.export import build_export
from engine.identity import normalize
from engine.inventory import reconcile_all, validate_state
from engine.manual_entries import PROVIDER
from engine.metadata_refresh import USER_AGENT
from engine.musicbrainz import parse_page
from engine.publication import _lock

SOURCE = "MusicBrainz manual lookup"


def _query(value):
    # Escape Lucene syntax within quoted values; urlencode handles URL syntax.
    return value.replace("\\", "\\\\").replace('"', '\\"')


def lookup(state, *, now=None, budget=5, fetch=None, pause=sleep):
    validate_state(state)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 20:
        raise ValueError("Invalid lookup budget")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError("Invalid lookup timestamp")
    result = deepcopy(state)
    cache = result.setdefault("manual_lookup_attempts", {})
    if not isinstance(cache, dict): raise ValueError("Invalid manual lookup cache")
    jobs = []
    for rid, record in result["records"].items():
        if record.get("status") != "candidate" or record["identity"].get("release_group_id"):
            continue
        manual = [o for o in record["observations"].values() if o.get("provider") == PROVIDER and o.get("evidence_type") == "manual_editorial"]
        if len(manual) != 1 or manual[0].get("release_type") != "album": continue
        item = manual[0]
        identity = {k: item.get(k) for k in ("artist", "title", "date", "release_type")}
        old = cache.get(item["source_id"], {})
        try:
            checked = datetime.fromisoformat(old["checked_at"])
            wait = timedelta(hours=1) if old.get("status") == "error" else timedelta(days=30)
            if old.get("identity") == identity and timedelta(0) <= now - checked < wait: continue
        except (KeyError, TypeError, ValueError): pass
        jobs.append((item.get("date") or "9999", item["source_id"], identity))
    jobs.sort()
    def network(url):
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout=20) as response:
            body = response.read(2_000_001)
            if len(body) > 2_000_000: raise ValueError("MusicBrainz response too large")
            return json.loads(body)
    counts = {"attempted": 0, "review_candidates": 0, "not_found": 0, "ambiguous": 0, "errors": 0}
    for index, (_, manual_id, identity) in enumerate(jobs[:budget]):
        if index: pause(1.1)
        counts["attempted"] += 1
        error = None
        try:
            query = 'releasegroup:"' + _query(identity["title"]) + '" AND artist:"' + _query(identity["artist"]) + '"'
            url = "https://musicbrainz.org/ws/2/release-group/?" + urlencode({"query": query, "fmt": "json", "limit": 20})
            payload = (fetch or network)(url)
            total = payload.get("count")
            if not isinstance(total, int) or isinstance(total, bool) or total < 0: raise ValueError("Invalid search count")
            rows = parse_page(payload)
            exact = [row for row in rows if normalize(row["artist"]) == normalize(identity["artist"]) and
                     normalize(row["title"]) == normalize(identity["title"]) and row["date"] == identity["date"] and
                     len(row["artist_ids"]) == 1]
            # A truncated result set cannot establish uniqueness.
            status = "ambiguous" if total > 20 or len(exact) > 1 else "review_candidates" if len(exact) == 1 else "not_found"
            if status == "review_candidates":
                candidate = normalize_candidate(exact[0], {"name": SOURCE}, evidence_type="open_metadata", observed_at=now.isoformat())
                result = reconcile_all(result, {SOURCE: {"status": "complete", "rows": [candidate]}}, now.isoformat())["state"]
                cache = result["manual_lookup_attempts"]
            counts[status] += 1
        except Exception as exc:
            status = "error"; counts["errors"] += 1
            error = "HTTP " + str(exc.code) if isinstance(exc, HTTPError) else type(exc).__name__
        cache[manual_id] = {"identity": identity, "status": status, "checked_at": now.isoformat(), "error": error}
    counts["remaining"] = max(0, len(jobs) - budget)
    validate_state(result)
    return result, counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--budget", type=int, default=5)
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    with _lock(Path(args.checkpoint_root)):
        current = load_current(args.checkpoint_root)
        if current is None: raise ValueError("Manual lookup requires a checkpoint")
        state, report = lookup(current["state"], now=now, budget=args.budget)
        if report["attempted"]:
            export = build_export(state, generated_at=now.isoformat())
            create_checkpoint(args.checkpoint_root, state, export)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__": main()
