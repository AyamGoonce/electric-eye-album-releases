"""Bounded, cache-first MusicBrainz release-level metadata refresh."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.release_metadata import NON_LABEL_NAMES, _merge_provenance, validate_metadata_cache


ENDPOINT = "https://musicbrainz.org/ws/2/release"
USER_AGENT = "ElectricEyeAlbumReleases/0.1 (https://github.com/AyamGoonce/electric-eye-album-releases)"


def parse_musicbrainz_release_metadata(payload, *, release_group_id, retrieved_at):
    releases = payload.get("releases")
    if not isinstance(releases, list):
        raise ValueError("Missing MusicBrainz releases")
    labels, artwork = [], []
    seen_labels, seen_artwork = {}, set()
    for release in releases:
        release_id = release.get("id")
        if not isinstance(release_id, str) or not release_id:
            raise ValueError("Missing MusicBrainz release ID")
        source_url = "https://musicbrainz.org/release/" + release_id
        provenance = [{"provider": "MusicBrainz", "source_url": source_url,
                       "retrieved_at": retrieved_at}]
        territory = release.get("country") or "unknown"
        for info in release.get("label-info") or []:
            label = info.get("label") or {}
            name = label.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            if name.strip().casefold() in NON_LABEL_NAMES:
                continue
            label_type = str(label.get("type") or "").strip().casefold()
            if label_type in {"distributor", "holding", "rights society",
                              "retailer", "publication"}:
                continue
            catalogue_number = info.get("catalog-number") or None
            key = (name.casefold(), territory, catalogue_number or "")
            if key in seen_labels:
                seen_labels[key]["provenance"] = _merge_provenance(seen_labels[key]["provenance"], provenance)
                continue
            assignment = {
                "name": name.strip(),
                "imprint": name.strip() if label_type == "imprint" else None,
                "territory": territory,
                "catalogue_number": catalogue_number,
                "official_label_url": None, "catalogue_url": None,
                "entity_type": "record_label",
                "verification_status": "verified_metadata",
                "provenance": provenance,
            }
            seen_labels[key] = assignment
            labels.append(assignment)
        cover = release.get("cover-art-archive") or {}
        if cover.get("front") is True:
            url = "https://coverartarchive.org/release/" + release_id + "/front-500"
            if url not in seen_artwork:
                seen_artwork.add(url)
                artwork.append({"url": url, "usage_rights": "link_only",
                                "provenance": provenance})
    return {"labels": labels, "artwork": artwork}


def missing_release_groups(export, cache):
    validate_metadata_cache(cache)
    return sorted({row["release_group_id"] for row in export.get("releases", [])
                   if row.get("release_group_id") and
                   row["release_group_id"] not in cache["release_groups"]})


def refresh(export, cache, *, max_requests=25, fetch=None, pause=sleep,
            retrieved_at=None):
    if isinstance(max_requests, bool) or not isinstance(max_requests, int) or not 1 <= max_requests <= 100:
        raise ValueError("Invalid MusicBrainz request budget")
    result = deepcopy(validate_metadata_cache(cache))
    identifiers = missing_release_groups(export, result)[:max_requests]
    retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")

    def network(group_id):
        url = ENDPOINT + "?" + urlencode({"release-group": group_id,
                                          "inc": "labels", "fmt": "json", "limit": 100})
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT,
                                          "Accept": "application/json"}), timeout=30) as response:
            return json.load(response)

    failures = []
    fetched = 0
    for index, group_id in enumerate(identifiers):
        try:
            payload = (fetch or network)(group_id)
            result["release_groups"][group_id] = parse_musicbrainz_release_metadata(
                payload, release_group_id=group_id, retrieved_at=retrieved_at)
            fetched += 1
        except Exception as exc:
            failures.append({"release_group_id": group_id,
                             "error": type(exc).__name__ + ": " + str(exc)})
        if index + 1 < len(identifiers):
            pause(1.1)
    validate_metadata_cache(result)
    return result, {"requested": len(identifiers), "fetched": fetched,
                    "failed": failures,
                    "remaining": len(missing_release_groups(export, result))}


def _atomic_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp",
                                             dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--cache", default="data/release_metadata_cache.json")
    parser.add_argument("--max-requests", type=int, default=25)
    args = parser.parse_args(argv)
    export = json.loads(Path(args.export).read_text(encoding="utf-8"))
    cache = json.loads(Path(args.cache).read_text(encoding="utf-8"))
    updated, diagnostics = refresh(export, cache, max_requests=args.max_requests)
    _atomic_json(args.cache, updated)
    print(json.dumps(diagnostics, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
