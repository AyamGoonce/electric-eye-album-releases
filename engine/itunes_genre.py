"""Identity-bound iTunes artist genre research; never publication evidence."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import re
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.apple_evidence import verified_artist
from engine.genres import STYLE_MAP, normalize
from engine.metadata_refresh import USER_AGENT


def _network(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout=20) as response:
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("iTunes response too large")
        return json.loads(raw)


def artist_evidence(artist_ids, apple, wikidata):
    if not isinstance(artist_ids, list) or len(artist_ids) != 1:
        return []
    identifier = artist_ids[0]
    entry = (apple or {}).get("genre_research", {}).get(identifier, {})
    url = verified_artist({"artist_ids": artist_ids}, apple, wikidata)
    if entry.get("status") != "resolved" or not url or "/artist/id%s?" % entry.get("artist_id") not in url:
        return []
    all_ids = set((apple or {}).get("artists", {})) | set((apple or {}).get("wikidata_artists", {}))
    if sum(verified_artist({"artist_ids": [other]}, apple, wikidata) == url for other in all_ids) != 1:
        return []
    return [{"label": label, "scope": "artist", "status": "provisional", "source_url": url} for label in entry["labels"]]


def refresh(releases, apple, wikidata, *, budget=5, now=None, fetch=None, pause=sleep):
    """Lookup verified Apple artist IDs, independent of forthcoming album matches.

    The cache is research-only. The caller must establish retention permission
    before saving it or adding it to a durable runtime bundle.
    """
    from engine.runtime_bundle import validate_apple_cache, validate_wikidata_cache
    validate_apple_cache(apple)
    validate_wikidata_cache(wikidata)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 20:
        raise ValueError("Invalid iTunes budget")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    result = deepcopy(apple)
    entries = result.setdefault("genre_research", {})
    candidates = {}
    for row in releases:
        ids = row.get("artist_ids") or []
        url = verified_artist(row, apple, wikidata)
        match = re.search(r"/artist/id([1-9][0-9]*)", url or "")
        if len(ids) != 1 or not match:
            continue
        artist_id = int(match.group(1))
        old = entries.get(ids[0], {})
        try:
            checked = datetime.fromisoformat(old.get("last_error_at") or old["checked_at"])
            days = 90 if old["status"] == "resolved" else 30
            delay = timedelta(hours=1) if old.get("last_error_at") or old["status"] == "error" else timedelta(days=days)
            if old["artist_id"] == artist_id and timedelta(0) <= now - checked < delay:
                continue
        except (KeyError, TypeError, ValueError):
            pass
        date = min(row.get("candidate_dates") or ["9999-12-31"])
        candidate = (old.get("checked_at", ""), date, artist_id)
        if ids[0] not in candidates or date < candidates[ids[0]][1]:
            candidates[ids[0]] = candidate
    # A shared numeric Apple identity across MBIDs is ambiguous even if each
    # individual crosswalk happens to contain only one candidate.
    owners = {}
    all_ids = set(apple.get("artists", {})) | set(apple.get("wikidata_artists", {}))
    for identifier in all_ids:
        row = {"artist_ids": [identifier]}
        ids = row.get("artist_ids") or []
        url = verified_artist(row, apple, wikidata)
        match = re.search(r"/artist/id([1-9][0-9]*)", url or "")
        if len(ids) == 1 and match:
            owners.setdefault(int(match.group(1)), set()).add(ids[0])
    jobs = sorted(candidates, key=lambda x: (candidates[x][0], candidates[x][1], x))[:budget]
    report = {"selected": len(jobs), "requests": 0, "resolved": 0, "unresolved": 0, "errors": 0, "ambiguous": 0, "remaining": max(0, len(candidates)-budget)}
    for identifier in jobs:
        artist_id = candidates[identifier][2]
        base = {"artist_id": artist_id, "checked_at": now.isoformat(), "status": "unresolved", "labels": [], "permission": "research_only_unverified"}
        if len(owners[artist_id]) != 1:
            base["status"] = "ambiguous"
            entries[identifier] = base
            report["ambiguous"] += 1
            continue
        try:
            if report["requests"]:
                pause(1.1)
            report["requests"] += 1
            data = (fetch or _network)("https://itunes.apple.com/lookup?" + urlencode({"id": artist_id, "country": "fr"}))
            rows = data["results"]
            if not isinstance(rows, list) or data.get("resultCount") != len(rows):
                raise ValueError("Invalid iTunes result")
            matches = [r for r in rows if r.get("wrapperType") == "artist" and r.get("artistId") == artist_id]
            if len(matches) > 1 or len(rows) != len(matches):
                raise ValueError("Unexpected iTunes identity")
            label = matches[0].get("primaryGenreName") if matches else None
            if isinstance(label, str) and normalize(label) in STYLE_MAP:
                base.update(status="resolved", labels=[label])
                report["resolved"] += 1
            else:
                report["unresolved"] += 1
            entries[identifier] = base
        except Exception:
            old = entries.get(identifier, {})
            if old.get("status") == "resolved" and old.get("artist_id") == artist_id:
                old["last_error_at"] = now.isoformat()
            else:
                base["status"] = "error"
                entries[identifier] = base
            report["errors"] += 1
    validate_apple_cache(result)
    return result, report
