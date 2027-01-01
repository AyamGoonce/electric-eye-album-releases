"""Immutable, checksummed backend state bundles for isolated backup and restore."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile
from datetime import datetime
import re
from uuid import UUID

from engine.checkpoint import FILES, _atomic_pointer, _encoded, _fsync_directory, _write, load_current, verify_checkpoint
from engine.enrichment_queue import validate as validate_queue
from engine.genre_cache import validate_cache as validate_genre_cache
from engine.publication import ID, _lock
from engine.release_metadata import validate_metadata_cache

AUXILIARY = {"genre-cache.json": validate_genre_cache,
             "genre-queue.json": validate_queue,
             "release-metadata-cache.json": validate_metadata_cache,
             "electric-eye-cache.json": None}


def _time(value):
    try:
        if datetime.fromisoformat(value).tzinfo is None:
            raise ValueError
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid cache timestamp") from exc


def validate_apple_cache(value):
    if not isinstance(value, dict) or value.get("schema_version") != 1 or not isinstance(value.get("records"), dict):
        raise ValueError("Invalid Apple cache")
    for collection in ("records", "artists", "failures", "wikidata_artists", "direct_attempts", "artist_attempts", "wikidata_discography_attempts"):
        entries = value.get(collection, {})
        if not isinstance(entries, dict):
            raise ValueError("Invalid Apple cache collection")
        for key, entry in entries.items():
            if not isinstance(key, str) or not key or not isinstance(entry, dict):
                raise ValueError("Invalid Apple cache entry")
            _time(entry.get("checked_at"))
            if collection == "records" and (not isinstance(entry.get("identity"), dict) or not isinstance(entry.get("result"), dict) or not isinstance(entry["result"].get("status"), str)):
                raise ValueError("Invalid Apple cache result")
            if collection in {"failures", "direct_attempts"} and not isinstance(entry.get("identity"), dict):
                raise ValueError("Invalid Apple cache identity")
            if collection == "wikidata_discography_attempts" and (entry.get("status") != "no_two_albums" or not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", entry.get("entity") or "")):
                raise ValueError("Invalid Wikidata discography attempt")
            if collection == "artist_attempts" and (not isinstance(entry.get("name"), str) or not entry["name"].strip() or entry.get("status") not in {"verified", "not_found", "ambiguous", "insufficient_evidence", "error"}):
                raise ValueError("Invalid artist attempt")
            if collection == "direct_attempts" and not isinstance(entry.get("status"), str):
                raise ValueError("Invalid Apple cache status")
            if collection in {"artists", "wikidata_artists"} and (entry.get("artist_id") is not None and (isinstance(entry["artist_id"], bool) or not isinstance(entry["artist_id"], int) or entry["artist_id"] < 1)):
                raise ValueError("Invalid Apple artist ID")
            if collection == "wikidata_artists" and not re.fullmatch(r"Q[1-9][0-9]*", entry.get("entity") or ""):
                raise ValueError("Invalid Apple Wikidata identity")
    entries = value.get("genre_research", {})
    if not isinstance(entries, dict):
        raise ValueError("Invalid iTunes genre research")
    for identifier, item in entries.items():
        try:
            if str(UUID(identifier)) != identifier or not isinstance(item, dict): raise ValueError
            if set(item) - {"artist_id", "checked_at", "status", "labels", "permission", "last_error_at"}: raise ValueError
            if isinstance(item["artist_id"], bool) or not isinstance(item["artist_id"], int) or item["artist_id"] < 1: raise ValueError
            if item["permission"] != "research_only_unverified" or item["status"] not in {"resolved", "unresolved", "ambiguous", "error"}: raise ValueError
            if not isinstance(item["labels"], list) or any(not isinstance(x, str) or not x.strip() for x in item["labels"]): raise ValueError
            if (item["status"] == "resolved") != bool(item["labels"]): raise ValueError
            _time(item["checked_at"])
            if item.get("last_error_at") is not None: _time(item["last_error_at"])
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid iTunes genre research entry") from exc
    return value


def validate_wikidata_cache(value):
    if not isinstance(value, dict) or value.get("schema_version") != 1 or not isinstance(value.get("artists"), dict):
        raise ValueError("Invalid Wikidata cache")
    from engine.future_genre import validate_albums, validate_bindings
    if "wikidata_album_genres" in value: validate_albums(value["wikidata_album_genres"])
    if "reviewed_artist_bindings" in value: validate_bindings(value["reviewed_artist_bindings"])
    if "wikidata_album_backoff_until" in value: _time(value["wikidata_album_backoff_until"])
    from engine.open_genre_sources import validate as validate_open_genres
    for source in ('dbpedia', 'emk'):
        if source + '_artist_genres' in value: validate_open_genres(value[source + '_artist_genres'])
        if source + '_genre_backoff_until' in value: _time(value[source + '_genre_backoff_until'])
    if 'dbpedia_album_genres' in value: validate_open_genres(value['dbpedia_album_genres'])
    if 'dbpedia_album_genre_backoff_until' in value: _time(value['dbpedia_album_genre_backoff_until'])
    if 'acousticbrainz_album_genres' in value:
        from engine.acousticbrainz_genre import validate as validate_acousticbrainz
        validate_acousticbrainz(value['acousticbrainz_album_genres'])
    if 'acousticbrainz_artist_genres' in value:
        from engine.acousticbrainz_genre import validate_artists
        validate_artists(value['acousticbrainz_artist_genres'])
    if 'acousticbrainz_backoff_until' in value: _time(value['acousticbrainz_backoff_until'])
    if 'discogs_release_genres' in value or 'discogs_release_attempts' in value:
        from engine.discogs_release_refresh import validate as validate_releases, validate_attempts
        validate_releases(value.get('discogs_release_genres',{}));validate_attempts(value.get('discogs_release_attempts',{}))
    for key in ('discogs_release_last_run','discogs_release_backoff_until'):
        if key in value:_time(value[key])
    for identifier, entry in value["artists"].items():
        try:
            if str(UUID(identifier)) != identifier:
                raise ValueError
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid Wikidata artist ID") from exc
        if not isinstance(entry, dict) or entry.get("status") not in {"matched", "not_found", "ambiguous"} or not isinstance(entry.get("labels"), list) or any(not isinstance(x, str) or not x.strip() for x in entry["labels"]):
            raise ValueError("Invalid Wikidata artist entry")
        _time(entry.get("checked_at"))
        if entry["status"] == "matched":
            if not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", entry.get("entity") or ""):
                raise ValueError("Invalid Wikidata entity")
        elif entry.get("entity") is not None or entry["labels"]:
            raise ValueError("Invalid unresolved Wikidata entry")
    if "discogs_backoff_until" in value:
        _time(value["discogs_backoff_until"])
    if "discogs_attempts" in value:
        attempts = value["discogs_attempts"]
        if not isinstance(attempts, dict): raise ValueError("Invalid Discogs attempts")
        for identifier, item in attempts.items():
            try:
                if str(UUID(identifier)) != identifier or set(item) not in ({"status", "checked_at", "retry_after", "dataset_date", "apple_artist_id"}, {"status", "checked_at", "retry_after", "dataset_date", "apple_artist_id", "policy_revision"}): raise ValueError
                if "policy_revision" in item and item["policy_revision"] not in (2,3,4): raise ValueError
                if item["status"] not in {"matched", "unresolved", "ambiguous", "provider_error"} or not re.fullmatch(r"20\d{6}", item["dataset_date"]): raise ValueError
                if isinstance(item["apple_artist_id"], bool) or not isinstance(item["apple_artist_id"], int) or item["apple_artist_id"] < 1: raise ValueError
                _time(item["checked_at"]); _time(item["retry_after"])
            except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError("Invalid Discogs attempt") from exc
    if "discogs_wikidata_backoff_until" in value: _time(value["discogs_wikidata_backoff_until"])
    if "discogs_wikidata_attempts" in value:
        if not isinstance(value["discogs_wikidata_attempts"], dict): raise ValueError("Invalid Discogs Wikidata attempts")
        for identifier, item in value["discogs_wikidata_attempts"].items():
            try:
                if str(UUID(identifier)) != identifier or set(item) != {"status", "checked_at", "retry_after", "dataset_date", "entity"}: raise ValueError
                if item["status"] not in {"matched", "unresolved", "ambiguous", "provider_error"} or not re.fullmatch(r"20\d{6}", item["dataset_date"]) or not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", item["entity"]): raise ValueError
                _time(item["checked_at"]); _time(item["retry_after"])
            except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError("Invalid Discogs Wikidata attempt") from exc
    if "discogs_core" in value:
        from engine.discogs_genre import validate_core
        validate_core(value["discogs_core"])
    if "discogs_core_backoff_until" in value: _time(value["discogs_core_backoff_until"])
    if "discogs_core_attempts" in value:
        if not isinstance(value["discogs_core_attempts"], dict): raise ValueError("Invalid Discogs core attempts")
        for identifier, item in value["discogs_core_attempts"].items():
            try:
                if str(UUID(identifier)) != identifier or set(item) != {"status", "checked_at", "retry_after", "dataset_date"}: raise ValueError
                if item["status"] not in {"matched", "unresolved", "ambiguous", "provider_error"} or not re.fullmatch(r"20\d{6}", item["dataset_date"]): raise ValueError
                _time(item["checked_at"]); _time(item["retry_after"])
            except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError("Invalid Discogs core attempt") from exc
    if "discogs" in value:
        from engine.discogs_genre import validate_cache
        validate_cache(value["discogs"])
    if "historical" in value:
        if not isinstance(value["historical"], dict):
            raise ValueError("Invalid historical genre cache")
        for identifier, item in value["historical"].items():
            try:
                if str(UUID(identifier)) != identifier or not isinstance(item, dict): raise ValueError
                if set(item) not in ({"entity", "checked_at", "albums"}, {"entity", "checked_at", "albums", "identity_name", "wikidata_name"}) or not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", item["entity"]): raise ValueError
                _time(item["checked_at"])
                if "identity_name" in item and (not isinstance(item["identity_name"], str) or not item["identity_name"].strip() or (item["wikidata_name"] is not None and (not isinstance(item["wikidata_name"], str) or not item["wikidata_name"].strip()))): raise ValueError
                if not isinstance(item["albums"], list) or len(item["albums"]) > 500: raise ValueError
                seen = set()
                for album in item["albums"]:
                    if not isinstance(album, dict) or set(album) != {"entity", "labels"} or not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", album["entity"]) or album["entity"] in seen: raise ValueError
                    if not isinstance(album["labels"], list) or any(not isinstance(x, str) or not x.strip() or len(x) > 200 for x in album["labels"]): raise ValueError
                    seen.add(album["entity"])
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise ValueError("Invalid historical genre evidence") from exc
    if "maintenance" in value:
        from engine.genre_maintenance import validate_queue
        validate_queue(value["maintenance"])
    if "wikipedia_reviewed_identities" in value:
        from engine.wikipedia_genre import validate_reviewed_identities
        validate_reviewed_identities({"schema_version": 1, "records": value["wikipedia_reviewed_identities"]})
    if "wikipedia_identity_crosswalks" in value:
        crosswalks = value["wikipedia_identity_crosswalks"]
        if not isinstance(crosswalks, dict): raise ValueError("Invalid Wikipedia identity crosswalks")
        for identifier, item in crosswalks.items():
            try:
                if str(UUID(identifier)) != identifier or set(item) != {"entity", "apple_artist_id", "identity_name", "wikidata_name", "checked_at"}: raise ValueError
                if not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", item["entity"]) or not all(isinstance(item[k], str) and item[k].strip() for k in ("identity_name", "wikidata_name")): raise ValueError
                if isinstance(item["apple_artist_id"], bool) or not isinstance(item["apple_artist_id"], int) or item["apple_artist_id"] < 1: raise ValueError
                _time(item["checked_at"])
            except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError("Invalid Wikipedia identity crosswalk") from exc
    if "wikipedia_identity_attempts" in value:
        attempts = value["wikipedia_identity_attempts"]
        if not isinstance(attempts, dict): raise ValueError("Invalid Wikipedia identity retry queue")
        for identifier, item in attempts.items():
            try:
                if str(UUID(identifier)) != identifier or set(item) != {"status", "checked_at", "retry_after"} or item["status"] not in {"matched", "not_found", "ambiguous", "provider_error"}: raise ValueError
                _time(item["checked_at"]); _time(item["retry_after"])
            except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError("Invalid Wikipedia identity retry entry") from exc
    if "wikipedia_facts_backoff_until" in value:
        _time(value["wikipedia_facts_backoff_until"])
    if "wikipedia_facts_attempts" in value:
        attempts = value["wikipedia_facts_attempts"]
        if not isinstance(attempts, dict): raise ValueError("Invalid Wikipedia factual retry queue")
        for identifier, item in attempts.items():
            try:
                if str(UUID(identifier)) != identifier or set(item) != {"entity", "status", "checked_at", "retry_after"}: raise ValueError
                if not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", item["entity"]) or item["status"] not in {"processed", "identity_conflict", "provider_error"}: raise ValueError
                _time(item["checked_at"]); _time(item["retry_after"])
            except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError("Invalid Wikipedia factual retry entry") from exc
    if "wikipedia_album_facts" in value:
        from engine.wikipedia_genre import validate_album_facts
        validate_album_facts(value["wikipedia_album_facts"])
    if "wikipedia_album_attempts" in value:
        if not isinstance(value["wikipedia_album_attempts"], dict): raise ValueError("Invalid Wikipedia album retry queue")
        for group, item in value["wikipedia_album_attempts"].items():
            try:
                if str(UUID(group)) != group or set(item) != {"status", "checked_at", "retry_after"} or item["status"] not in {"processed", "identity_unresolved", "provider_error"}: raise ValueError
                _time(item["checked_at"]); _time(item["retry_after"])
            except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError("Invalid Wikipedia album retry entry") from exc
    if "wikipedia_facts" in value:
        from engine.wikipedia_genre import validate_facts
        validate_facts(value["wikipedia_facts"])
    if "wikipedia" in value:
        from urllib.parse import urlsplit, parse_qs
        entries = value["wikipedia"]
        if not isinstance(entries, dict):
            raise ValueError("Invalid Wikipedia cache")
        for identifier, item in entries.items():
            try:
                if str(UUID(identifier)) != identifier or not isinstance(item, dict): raise ValueError
                if set(item) - {"entity", "checked_at", "license", "status", "labels", "source_url", "last_error_at"} or not {"entity", "checked_at", "license", "status", "labels", "source_url"}.issubset(item): raise ValueError
                if not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", item["entity"]): raise ValueError
                if item["license"] != "CC BY-SA 4.0" or item["status"] not in {"resolved", "unresolved", "no_article", "ambiguous", "error"}: raise ValueError
                if not isinstance(item["labels"], list) or any(not isinstance(x, str) or not x.strip() for x in item["labels"]): raise ValueError
                if (item["status"] == "resolved") != bool(item["labels"]): raise ValueError
                _time(item["checked_at"])
                if item.get("last_error_at") is not None: _time(item["last_error_at"])
                if item["status"] in {"resolved", "unresolved"}:
                    u = urlsplit(item["source_url"]); q = parse_qs(u.query)
                    if u.scheme != "https" or u.netloc != "en.wikipedia.org" or u.path != "/w/index.php" or set(q) != {"title", "oldid"} or len(q["title"]) != 1 or len(q["oldid"]) != 1 or not q["oldid"][0].isdigit(): raise ValueError
                elif item["source_url"] is not None: raise ValueError
            except (TypeError, ValueError, KeyError, AttributeError) as exc:
                raise ValueError("Invalid Wikipedia cache entry") from exc
    return value


AUXILIARY_V2 = {**AUXILIARY, "apple-cache.json": validate_apple_cache,
                "wikidata-genre-cache.json": validate_wikidata_cache}


def validate_every_noise_cache(value):
    from engine.every_noise_schedule import validate_cache
    return validate_cache(value)

AUXILIARY_V3 = {**AUXILIARY_V2, "every-noise-cache.json": validate_every_noise_cache}
AUXILIARY_SCHEMAS = {1: AUXILIARY, 2: AUXILIARY_V2, 3: AUXILIARY_V3}

def _validate_aux(name, payload):
    value = json.loads(payload)
    validator = AUXILIARY_V3[name]
    if validator:
        validator(value)
    elif not isinstance(value, dict) or value.get("schema_version") != 1 or not isinstance(value.get("artists"), list):
        raise ValueError("Invalid Electric Eye cache")


def verify(root, generation):
    root = Path(root)
    if not isinstance(generation, str) or not ID.fullmatch(generation):
        raise ValueError("Invalid runtime bundle generation")
    path = root / generation
    manifest = json.loads((path / "manifest.json").read_bytes())
    if not isinstance(manifest, dict) or set(manifest) != {"schema_version", "generation", "checkpoint_generation", "files"} or manifest["schema_version"] not in AUXILIARY_SCHEMAS or manifest["generation"] != generation:
        raise ValueError("Invalid runtime bundle manifest")
    checkpoint_generation = manifest["checkpoint_generation"]
    if not isinstance(checkpoint_generation, str) or not checkpoint_generation or "/" in checkpoint_generation or checkpoint_generation in {".", ".."}:
        raise ValueError("Invalid bundled checkpoint generation")
    checkpoint_files = ["checkpoint/" + checkpoint_generation + "/" + name for name in (*FILES, "manifest.json")]
    auxiliary = AUXILIARY_SCHEMAS[manifest["schema_version"]]
    expected_names = set(checkpoint_files) | {"cache/" + name for name in auxiliary}
    if not isinstance(manifest["files"], dict) or set(manifest["files"]) != expected_names:
        raise ValueError("Invalid runtime bundle file set")
    descriptor = {"checkpoint_generation": checkpoint_generation, "files": manifest["files"]}
    if sha256(_encoded(descriptor)).hexdigest() != generation:
        raise ValueError("Invalid runtime bundle identity")
    for name in sorted(expected_names):
        payload = (path / name).read_bytes()
        metadata = manifest["files"][name]
        if not isinstance(metadata, dict) or set(metadata) != {"sha256", "bytes"} or len(payload) != metadata["bytes"] or sha256(payload).hexdigest() != metadata["sha256"]:
            raise ValueError("Runtime bundle checksum mismatch: " + name)
        if name.startswith("cache/"):
            _validate_aux(name.split("/", 1)[1], payload)
    verify_checkpoint(path / "checkpoint" / checkpoint_generation)
    return manifest


def capture(root, checkpoint_root, auxiliary):
    root = Path(root)
    schema_version = next((version for version, names in AUXILIARY_SCHEMAS.items() if set(auxiliary) == set(names)), None)
    if schema_version is None:
        raise ValueError("All runtime cache paths are required")
    with _lock(root):
        checkpoint = load_current(checkpoint_root)
        if checkpoint is None:
            raise ValueError("Missing checkpoint")
        cp_generation = checkpoint["generation"]
        files = {"checkpoint/" + cp_generation + "/" + name: (checkpoint["path"] / name).read_bytes() for name in (*FILES, "manifest.json")}
        for name, path in auxiliary.items():
            payload = Path(path).read_bytes()
            _validate_aux(name, payload)
            files["cache/" + name] = payload
        file_meta = {name: {"sha256": sha256(payload).hexdigest(), "bytes": len(payload)} for name, payload in sorted(files.items())}
        descriptor = {"checkpoint_generation": cp_generation, "files": file_meta}
        generation = sha256(_encoded(descriptor)).hexdigest()
        manifest = {"schema_version": schema_version, "generation": generation, **descriptor}
        destination = root / generation
        if destination.exists():
            verify(root, generation)
        else:
            temporary = Path(tempfile.mkdtemp(prefix=".bundle-", dir=root))
            try:
                for name, payload in files.items():
                    path = temporary / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    _write(path, payload)
                _write(temporary / "manifest.json", _encoded(manifest))
                for directory in (temporary / "cache", temporary / "checkpoint" / cp_generation, temporary / "checkpoint", temporary):
                    _fsync_directory(directory)
                os.replace(temporary, destination)
                _fsync_directory(root)
            finally:
                if temporary.exists():
                    shutil.rmtree(temporary)
        verify(root, generation)
        _atomic_pointer(root, generation)
        return manifest


def restore(root, generation, destination):
    """Restore into a new directory, without overwriting existing state."""
    root, destination = Path(root), Path(destination)
    manifest = verify(root, generation)
    if destination.exists() or destination.is_symlink():
        raise ValueError("Restore destination already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".restore-", dir=destination.parent))
    try:
        for name in manifest["files"]:
            path = temporary / name
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = (root / generation / name).read_bytes()
            expected = manifest["files"][name]
            if len(payload) != expected["bytes"] or sha256(payload).hexdigest() != expected["sha256"]:
                raise ValueError("Runtime bundle changed during restore")
            _write(path, payload)
        _atomic_pointer(temporary / "checkpoint", manifest["checkpoint_generation"])
        load_current(temporary / "checkpoint")
        for directory in (temporary / "cache", temporary / "checkpoint" / manifest["checkpoint_generation"], temporary / "checkpoint", temporary):
            _fsync_directory(directory)
        if destination.exists() or destination.is_symlink():
            raise ValueError("Restore destination already exists")
        os.rename(temporary, destination)
        _fsync_directory(destination.parent)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return {"generation": generation, "checkpoint_generation": manifest["checkpoint_generation"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("capture", "verify", "restore"))
    parser.add_argument("--bundle-root", required=True)
    parser.add_argument("--checkpoint-root")
    parser.add_argument("--genre-cache", default="data/genre_cache.json")
    parser.add_argument("--genre-queue")
    parser.add_argument("--release-metadata-cache", default="data/release_metadata_cache.json")
    parser.add_argument("--electric-eye-cache", default="data/electric_eye_cache.json")
    parser.add_argument("--apple-cache")
    parser.add_argument("--wikidata-genre-cache")
    parser.add_argument("--generation")
    parser.add_argument("--destination")
    args = parser.parse_args(argv)
    if args.operation == "capture":
        if not args.checkpoint_root or not args.genre_queue:
            parser.error("capture requires --checkpoint-root and --genre-queue")
        auxiliary = {"genre-cache.json": args.genre_cache, "genre-queue.json": args.genre_queue, "release-metadata-cache.json": args.release_metadata_cache, "electric-eye-cache.json": args.electric_eye_cache}
        if bool(args.apple_cache) != bool(args.wikidata_genre_cache):
            parser.error("both --apple-cache and --wikidata-genre-cache are required together")
        if args.apple_cache:
            auxiliary.update({"apple-cache.json": args.apple_cache, "wikidata-genre-cache.json": args.wikidata_genre_cache})
        result = capture(args.bundle_root, args.checkpoint_root, auxiliary)
    else:
        if not args.generation:
            parser.error("verify and restore require --generation")
        if args.operation == "verify":
            result = verify(args.bundle_root, args.generation)
        else:
            if not args.destination:
                parser.error("restore requires --destination")
            result = restore(args.bundle_root, args.generation, args.destination)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
