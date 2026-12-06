"""Export only open core metadata to the isolated public preview.

No provider-tag redistribution, link-only artwork embedding, restricted source
records, provisional artist links, or raw research/caches.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.apple_match import APPLE_STOREFRONT, _apple_url, affiliate_url
from engine.genres import STYLE_MAP, normalize as normalize_genre
from engine.genre_cache import VARIOUS_ARTISTS
from engine.identity import normalize as normalize_identity
from engine.release_metadata import validate_label_mappings
from engine.runtime_bundle import verify as verify_bundle


def _safe_url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        return value if (parsed.scheme == "https" and parsed.hostname and
                         parsed.username is None and parsed.password is None and
                         parsed.port in (None, 443)) else None
    except ValueError:
        return None


def public_metadata(release, apple_cache=None, wikidata_cache=None, label_mappings=None):
    """Project only independently cleared metadata; never expose provenance."""
    labels = {}
    for item in release.get("label_assignments", []):
        if (item.get("verification_status") != "verified_metadata" or
                item.get("entity_type") != "record_label" or not item.get("provenance") or
                not all(p.get("provider") == "MusicBrainz" for p in item["provenance"])):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        labels.setdefault(name, {"name": name})
        url = _safe_url(item.get("official_label_url"))
        if not url and label_mappings:
            for mapping in label_mappings["labels"].values():
                names = [mapping["canonical_name"], *mapping.get("aliases", [])]
                if normalize_identity(name) in {normalize_identity(n) for n in names}:
                    url = _safe_url(mapping.get("official_label_url"))
                    break
        if url:
            labels[name]["url"] = url
    artwork = next((_safe_url(item.get("url")) for item in release.get("artwork", [])
                    if item.get("usage_rights") in {"licensed", "public_domain"}
                    and _safe_url(item.get("url"))), None)
    match = release.get("electric_eye_artist_match") or {}
    artist_url = _safe_url(release.get("electric_eye_artist_url"))
    if (match.get("match_status") != "identifier_confirmed" or not artist_url or
            urlsplit(artist_url).hostname != "archive.electriceyerock.com"):
        artist_url = None
    album_url = None
    entry = (apple_cache or {}).get("records", {}).get(release.get("id"), {})
    identity = {name: release.get(name) for name in ("artist", "title", "release_type", "edition", "artist_ids", "candidate_dates", "verified_date")}
    result = entry.get("result") or {}
    ids = release.get("artist_ids") or []
    artist_proof = len(ids) == 1 and result.get("artist_identity_provenance") == "https://musicbrainz.org/artist/" + ids[0]
    group_id = release.get("release_group_id")
    group_proof = bool(group_id and result.get("release_identity_provenance") == "https://musicbrainz.org/release-group/" + group_id)
    wd_entry = (wikidata_cache or {}).get("artists", {}).get(ids[0], {}) if len(ids) == 1 else {}
    wd_apple = (apple_cache or {}).get("wikidata_artists", {}).get(ids[0], {}) if len(ids) == 1 else {}
    qid = wd_apple.get("entity")
    wikidata_proof = bool(isinstance(qid, str) and re.fullmatch(r"Q[1-9][0-9]*", qid) and
                           wd_entry.get("status") == "matched" and
                           wd_entry.get("entity") == "https://www.wikidata.org/entity/" + qid and
                           wd_apple.get("artist_id") == result.get("artist_id") and
                           result.get("wikidata_identity_provenance") == "https://www.wikidata.org/wiki/" + qid)
    artwork_provenance = artwork_usage = None
    if (entry.get("identity") == identity and len(ids) == 1 and
            result.get("status") == "verified" and result.get("storefront") == APPLE_STOREFRONT and
            (artist_proof or group_proof or wikidata_proof)):
        album_id, apple_artist_id = result.get("album_id"), result.get("artist_id")
        if (isinstance(album_id, int) and not isinstance(album_id, bool) and album_id > 0 and
                isinstance(apple_artist_id, int) and not isinstance(apple_artist_id, bool) and apple_artist_id > 0 and
                _apple_url(result.get("album_url"), "album", album_id) and
                urlsplit(result["album_url"]).path.split("/")[1] == APPLE_STOREFRONT):
            album_url = affiliate_url(result["album_url"])
            if not artist_url and _apple_url(result.get("artist_url"), "artist", apple_artist_id) and urlsplit(result["artist_url"]).path.split("/")[1] == APPLE_STOREFRONT:
                artist_url = affiliate_url(result["artist_url"])
            from engine.apple_match import _artwork_url
            apple_artwork = _artwork_url(result.get("artwork_url"))
            if apple_artwork and result.get("artwork_usage") == "apple_promotional_badge_required" and result.get("artwork_provenance") == "Apple Search API":
                artwork = apple_artwork
                artwork_provenance = result["artwork_provenance"]
                artwork_usage = result["artwork_usage"]
    genres = set()
    if len(ids) == 1 and ids[0] != VARIOUS_ARTISTS:
        genre_entry = (wikidata_cache or {}).get("artists", {}).get(ids[0], {})
        if (genre_entry.get("status") == "matched" and
                re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", genre_entry.get("entity") or "") and
                isinstance(genre_entry.get("labels"), list)):
            for label in genre_entry["labels"]:
                if isinstance(label, str):
                    genres.update(STYLE_MAP.get(normalize_genre(label), set()))
    return {"labels": [labels[n] for n in sorted(labels)], "artwork_url": artwork,
            "artist_url": artist_url, "album_url": album_url,
            "artwork_provenance": artwork_provenance, "artwork_usage": artwork_usage,
            "genres": sorted(genres),
            "genre_scope": "artist" if genres else None,
            "genre_status": "strongly_supported" if genres else None}


def reject_metadata_loss(rows, previous_rows):
    old_by_id = {row["id"]: row for row in previous_rows}
    for row in rows:
        old = old_by_id.get(row["id"], {})
        for field in ("artwork_url", "artist_url", "album_url"):
            if old.get(field) and not row.get(field):
                raise ValueError("Preview metadata loss: " + field + " for " + row["id"])
        if not set(old.get("genres", [])) <= set(row.get("genres", [])):
            raise ValueError("Preview genre loss: " + row["id"])
        old_labels = {item["name"] for item in old.get("labels", [])}
        if not old_labels <= {item["name"] for item in row["labels"]}:
            raise ValueError("Preview label loss: " + row["id"])
        new_labels = {item["name"]: item for item in row["labels"]}
        if any(item.get("url") and not new_labels[item["name"]].get("url")
               for item in old.get("labels", [])):
            raise ValueError("Preview label link loss: " + row["id"])


def reject_upcoming_identity_loss(rows, previous_rows, export, today):
    current_ids = {row["id"] for row in rows}
    backend = {row["id"]: row for row in export["releases"]}
    redirects = export.get("record_redirects") or {}
    for old in previous_rows:
        identifier = old["id"]
        if old.get("date", "") < today or identifier in current_ids:
            continue
        target = redirects.get(identifier)
        if target in current_ids:
            continue
        if identifier in backend and backend[identifier].get("status") == "past":
            continue
        raise ValueError("Preview lost an upcoming release identity: " + identifier)


def build(bundle, output, apple_cache=None, wikidata_cache=None, label_mappings=None):
    bundle = Path(bundle)
    generation = (bundle / "CURRENT").read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{64}", generation):
        raise ValueError("Invalid bundle generation")
    base = bundle / generation
    manifest = verify_bundle(bundle, generation)
    export_path = "checkpoint/" + manifest["checkpoint_generation"] + "/export.json"
    if export_path not in manifest["files"]:
        raise ValueError("Export is not covered by manifest")
    export = json.loads((base / export_path).read_text())
    if export["schema_version"] != 6 or export["counts"]["releases"] != len(export["releases"]):
        raise ValueError("Unexpected export schema or count")
    ids = [r["id"] for r in export["releases"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate release IDs")
    today = dt.datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
    rows = []
    for r in export["releases"]:
        if r["release_type"] != "album" or r["status"] not in ("candidate", "confirmed"):
            continue
        if not r["release_group_id"]:
            continue
        observations = [e for e in r["evidence"]
                        if e["provider"] == "ListenBrainz fresh releases"
                        and e["evidence_type"] == "open_metadata"
                        and e["source_id"] == r["release_group_id"]
                        and e["date_precision"] == "day" and e["date"]]
        dates = {dt.date.fromisoformat(e["date"]).isoformat() for e in observations}
        if len(dates) != 1:
            continue
        date = dates.pop()
        if date < today or not r["artist"].strip() or not r["title"].strip():
            continue
        rows.append({"id": r["id"], "artist": r["artist"], "title": r["title"],
                     "date": date, **public_metadata(r, apple_cache, wikidata_cache, label_mappings),
                     "source": "", "source_url": "",
                     "date_verified": False})
    rows.sort(key=lambda r: (r["date"], r["artist"].casefold(), r["title"].casefold(), r["id"]))
    if not rows:
        raise ValueError("Refusing empty preview publication")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    pointer = output / "current.json"
    if pointer.exists():
        previous = json.loads(pointer.read_text())
        if not re.fullmatch(r"releases-[a-f0-9]{64}\.json", previous.get("asset", "")):
            raise ValueError("Invalid previous preview asset")
        previous_bytes = (output / previous["asset"]).read_bytes()
        if hashlib.sha256(previous_bytes).hexdigest() != previous.get("sha256"):
            raise ValueError("Previous preview checksum mismatch")
        old_payload = json.loads(previous_bytes)
        if old_payload.get("count") != previous["count"] or len(old_payload.get("releases", [])) != previous["count"]:
            raise ValueError("Previous preview count mismatch")
        if len(rows) < previous["count"] * 0.6:
            raise ValueError("Preview inventory collapse; review before publishing")
        candidate_time = dt.datetime.fromisoformat(export["generated_at"])
        previous_time = dt.datetime.fromisoformat(previous["generated_at"])
        if candidate_time.tzinfo is None or previous_time.tzinfo is None:
            raise ValueError("Preview timestamps must be timezone-aware")
        if candidate_time < previous_time:
            raise ValueError("Older checkpoint cannot replace preview")
        reject_upcoming_identity_loss(rows, old_payload["releases"], export, today)
        reject_metadata_loss(rows, old_payload["releases"])
    payload = {"schema_version": 1, "mode": "public-test", "generated_at": export["generated_at"],
               "count": len(rows), "backend_count": len(export["releases"]),
               "attribution": "",
               "releases": rows}
    encoded = (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    digest = hashlib.sha256(encoded).hexdigest()
    asset = "releases-" + digest + ".json"
    path = output / asset
    if path.exists() and path.read_bytes() != encoded:
        raise ValueError("Immutable asset conflict")
    path.write_bytes(encoded)
    next_pointer = output / "current.tmp"
    next_pointer.write_text(json.dumps({"schema_version": 1, "asset": asset, "sha256": digest,
                                        "count": len(rows), "generated_at": export["generated_at"]},
                                       indent=2) + "\n")
    next_pointer.replace(pointer)
    print(f"Preview: {len(rows)} upcoming; labels={sum(bool(r['labels']) for r in rows)}, "
          f"artwork={sum(bool(r.get('artwork_url')) for r in rows)}, "
          f"genres={sum(bool(r['genres']) for r in rows)}, "
          f"artist_links={sum(bool(r.get('artist_url')) for r in rows)}, "
          f"album_links={sum(bool(r.get('album_url')) for r in rows)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--apple-cache")
    parser.add_argument("--wikidata-cache")
    parser.add_argument("--label-mappings", default="data/label_mappings.json")
    args = parser.parse_args()
    cache = json.loads(Path(args.apple_cache).read_text()) if args.apple_cache else None
    genre_cache = json.loads(Path(args.wikidata_cache).read_text()) if args.wikidata_cache else None
    mappings = validate_label_mappings(json.loads(Path(args.label_mappings).read_text()))
    build(args.bundle, args.output, cache, genre_cache, mappings)
