"""Merge validated preview evidence into restored runtime state offline."""
import argparse
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path

from engine.metadata_refresh import _atomic_json
from engine.runtime_bundle import validate_apple_cache, validate_wikidata_cache


def merge(base, incoming, kind):
    if kind == "electric-eye":
        if any(not isinstance(x, dict) or x.get("schema_version") != 1 or not isinstance(x.get("artists"), list) for x in (base, incoming)):
            raise ValueError("Invalid Electric Eye cache")
        if any(base.get(key) != incoming.get(key) for key in ("source_revision", "index_revision")):
            raise ValueError("Electric Eye snapshot revisions differ")
        result = deepcopy(base)
        by_key = {(x.get("name"), x.get("slug")): x for x in result["artists"]}
        if len(by_key) != len(result["artists"]): raise ValueError("Ambiguous Electric Eye snapshot")
        for row in incoming["artists"]:
            target = by_key.get((row.get("name"), row.get("slug")))
            if target is None: raise ValueError("Electric Eye snapshot identity changed")
            old_id, new_id = target.get("musicbrainz_id"), row.get("musicbrainz_id")
            if old_id and new_id and old_id != new_id: raise ValueError("Conflicting Electric Eye identifier")
            for key in ("members", "article_ids", "article_urls", "all_articles_direct"):
                if key in row and key not in target: target[key] = deepcopy(row[key])
            bridge = row.get("identity_bridge")
            if not old_id and new_id and isinstance(bridge, dict) and bridge.get("musicbrainz_id") == new_id:
                target["musicbrainz_id"] = new_id
                target["identity_bridge"] = deepcopy(bridge)
        for collection in ("identity_attempts", "payload_identity_attempts"):
            if collection not in incoming: continue
            attempts = result.setdefault(collection, {})
            for key, candidate in (incoming.get(collection) or {}).items():
                old = attempts.get(key)
                if old is None or datetime.fromisoformat(candidate["checked_at"]) > datetime.fromisoformat(old["checked_at"]):
                    attempts[key] = deepcopy(candidate)
        return result
    if kind == "apple":
        validator = validate_apple_cache
        collections = ("records", "artists", "failures", "wikidata_artists", "direct_attempts")
    elif kind == "wikidata":
        validator = validate_wikidata_cache
        collections = ("artists",)
    else:
        raise ValueError("Unknown evidence cache")
    validator(base)
    validator(incoming)
    extra = {"maintenance", "wikipedia", "historical", "wikipedia_facts", "wikipedia_facts_attempts", "wikipedia_facts_backoff_until", "wikipedia_album_facts", "wikipedia_album_attempts", "wikipedia_identity_crosswalks", "wikipedia_identity_attempts", "wikipedia_reviewed_identities", "discogs", "discogs_attempts", "discogs_backoff_until", "discogs_core", "discogs_core_attempts", "discogs_core_backoff_until", "discogs_wikidata_attempts", "discogs_wikidata_backoff_until", "dbpedia_artist_genres", "emk_artist_genres", "dbpedia_genre_backoff_until", "emk_genre_backoff_until"} if kind == "wikidata" else {"genre_research"}
    if kind == 'wikidata':extra |= {'dbpedia_album_genres','dbpedia_album_genre_backoff_until','acousticbrainz_album_genres','acousticbrainz_artist_genres','acousticbrainz_backoff_until','discogs_release_genres','discogs_release_attempts','discogs_release_last_run','discogs_release_backoff_until','wikidata_album_genres','wikidata_album_backoff_until','reviewed_artist_bindings'}
    if (set(base) | set(incoming)) - ({"schema_version"} | set(collections) | extra):
        raise ValueError("Unknown cache field")
    result = deepcopy(base)
    for collection in collections:
        target = result.setdefault(collection, {})
        for key, candidate in incoming.get(collection, {}).items():
            old = target.get(key)
            if old is None:
                target[key] = deepcopy(candidate)
                continue
            previous_time = datetime.fromisoformat(old["checked_at"])
            incoming_time = datetime.fromisoformat(candidate["checked_at"])
            if incoming_time == previous_time and candidate != old:
                raise ValueError("Conflicting cache evidence with equal timestamps")
            if kind == "apple" and collection == "records" and old.get("identity") == candidate.get("identity"):
                old_verified = (old.get("result") or {}).get("status") == "verified"
                new_verified = (candidate.get("result") or {}).get("status") == "verified"
                if old_verified != new_verified:
                    if new_verified:
                        target[key] = deepcopy(candidate)
                    continue
            if incoming_time > previous_time:
                target[key] = deepcopy(candidate)
    if kind == "wikidata" and "maintenance" in incoming:
        target = result.setdefault("maintenance", {"schema_version": 1, "artists": {}})["artists"]
        for key, candidate in incoming["maintenance"]["artists"].items():
            old = target.get(key)
            if old is None or datetime.fromisoformat(candidate["updated_at"]) > datetime.fromisoformat(old["updated_at"]):
                target[key] = deepcopy(candidate)
            elif candidate["updated_at"] == old["updated_at"] and candidate != old:
                raise ValueError("Conflicting genre maintenance entries")
    if kind == "wikidata":
        for collection in ("historical", "wikipedia_facts", "wikipedia_facts_attempts", "wikipedia_album_facts", "wikipedia_album_attempts", "wikipedia_identity_crosswalks", "wikipedia_identity_attempts", "discogs_attempts", "discogs_core", "discogs_core_attempts", "discogs_wikidata_attempts", "dbpedia_artist_genres", "emk_artist_genres", "dbpedia_album_genres", "acousticbrainz_album_genres", "acousticbrainz_artist_genres", "discogs_release_genres", "discogs_release_attempts", "wikidata_album_genres", "reviewed_artist_bindings"):
            target = result.setdefault(collection, {})
            for key, candidate in incoming.get(collection, {}).items():
                old = target.get(key)
                if old is None or datetime.fromisoformat(candidate["checked_at"]) > datetime.fromisoformat(old["checked_at"]):
                    target[key] = deepcopy(candidate)
                elif candidate["checked_at"] == old["checked_at"] and candidate != old:
                    raise ValueError("Conflicting factual evidence with equal timestamps")
        for key in ('dbpedia_genre_backoff_until','dbpedia_album_genre_backoff_until','emk_genre_backoff_until','acousticbrainz_backoff_until','discogs_release_last_run','discogs_release_backoff_until','wikidata_album_backoff_until'):
            if incoming.get(key) and (not result.get(key) or incoming[key] > result[key]):result[key]=incoming[key]
    if kind == "wikidata" and "discogs" in incoming:
        candidate = incoming["discogs"]
        if "discogs" not in result:
            result["discogs"] = deepcopy(candidate)
        else:
            target = result["discogs"]
            if candidate["dataset_date"] == target["dataset_date"] and candidate["dataset_sha256"] != target["dataset_sha256"]:
                raise ValueError("Conflicting Discogs dataset checksum")
            for entry in target["artists"].values():
                entry.setdefault("dataset_date", target["dataset_date"])
                entry.setdefault("dataset_sha256", target["dataset_sha256"])
            if candidate["dataset_date"] > target["dataset_date"]:
                target["dataset_date"] = candidate["dataset_date"]
                target["dataset_sha256"] = candidate["dataset_sha256"]
            for key, original in candidate["artists"].items():
                entry = deepcopy(original)
                entry.setdefault("dataset_date", candidate["dataset_date"])
                entry.setdefault("dataset_sha256", candidate["dataset_sha256"])
                old = target["artists"].get(key)
                if old is None or datetime.fromisoformat(entry["checked_at"]) > datetime.fromisoformat(old["checked_at"]):
                    target["artists"][key] = entry
                elif entry["checked_at"] == old["checked_at"] and entry != old:
                    raise ValueError("Conflicting Discogs evidence")
    if kind == "wikidata" and incoming.get("discogs_wikidata_backoff_until"):
        if not result.get("discogs_wikidata_backoff_until") or datetime.fromisoformat(incoming["discogs_wikidata_backoff_until"]) > datetime.fromisoformat(result["discogs_wikidata_backoff_until"]):
            result["discogs_wikidata_backoff_until"] = incoming["discogs_wikidata_backoff_until"]
    if kind == "wikidata" and incoming.get("discogs_core_backoff_until"):
        if not result.get("discogs_core_backoff_until") or datetime.fromisoformat(incoming["discogs_core_backoff_until"]) > datetime.fromisoformat(result["discogs_core_backoff_until"]):
            result["discogs_core_backoff_until"] = incoming["discogs_core_backoff_until"]
    if kind == "wikidata" and incoming.get("discogs_backoff_until"):
        if not result.get("discogs_backoff_until") or datetime.fromisoformat(incoming["discogs_backoff_until"]) > datetime.fromisoformat(result["discogs_backoff_until"]):
            result["discogs_backoff_until"] = incoming["discogs_backoff_until"]
    if kind == "wikidata" and incoming.get("wikipedia_facts_backoff_until"):
        if not result.get("wikipedia_facts_backoff_until") or datetime.fromisoformat(incoming["wikipedia_facts_backoff_until"]) > datetime.fromisoformat(result["wikipedia_facts_backoff_until"]):
            result["wikipedia_facts_backoff_until"] = incoming["wikipedia_facts_backoff_until"]
    if kind == "wikidata" and "wikipedia_reviewed_identities" in incoming:
        # The reviewed document is authoritative; never resurrect a removed
        # editorial decision from a stale enrichment cache.
        if incoming["wikipedia_reviewed_identities"] != result.get("wikipedia_reviewed_identities", {}):
            raise ValueError("Reviewed identities require authoritative document synchronization")
    if kind == "wikidata" and "wikipedia" in incoming:
        target = result.setdefault("wikipedia", {})
        for key, candidate in incoming["wikipedia"].items():
            old = target.get(key)
            if old is not None and candidate.get("checked_at") == old.get("checked_at") and {k:v for k,v in candidate.items() if k != "last_error_at"} == {k:v for k,v in old.items() if k != "last_error_at"}:
                a, b = old.get("last_error_at"), candidate.get("last_error_at")
                if b and (not a or datetime.fromisoformat(b) > datetime.fromisoformat(a)):
                    target[key] = deepcopy(candidate)
                continue
            if old is None or datetime.fromisoformat(candidate["checked_at"]) > datetime.fromisoformat(old["checked_at"]):
                if candidate["status"] != "error" or old is None or old["status"] != "resolved":
                    target[key] = deepcopy(candidate)
            elif candidate["checked_at"] == old["checked_at"] and candidate != old:
                raise ValueError("Conflicting Wikipedia cache evidence")
    if kind == "apple" and "genre_research" in incoming:
        target = result.setdefault("genre_research", {})
        for key, candidate in incoming["genre_research"].items():
            old = target.get(key)
            if old is None or datetime.fromisoformat(candidate["checked_at"]) > datetime.fromisoformat(old["checked_at"]):
                if old is None or old["status"] != "resolved" or candidate["status"] != "error" or old["artist_id"] != candidate["artist_id"]:
                    target[key] = deepcopy(candidate)
            elif candidate["checked_at"] == old["checked_at"] and candidate != old:
                raise ValueError("Conflicting iTunes genre evidence")
    validator(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("apple", "wikidata", "electric-eye"))
    parser.add_argument("--base", required=True)
    parser.add_argument("--incoming", required=True)
    args = parser.parse_args()
    base = json.loads(Path(args.base).read_text())
    incoming = json.loads(Path(args.incoming).read_text())
    _atomic_json(Path(args.base), merge(base, incoming, args.kind))


if __name__ == "__main__":
    main()
