"""Private, explicitly approved Every Noise scheduled enrichment.

The configuration is an owner attestation, not a licence determination.
The default (no configuration) performs no provider calls.
"""
import argparse
from datetime import datetime
from hashlib import sha256
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import UUID

from engine.every_noise import SOURCE, SPOTIFY, maintain, name_key, supported_labels
from engine.metadata_refresh import _atomic_json
from engine.wikipedia_genre import resolved_artist_entity

CACHE_NAME = "every-noise-cache.json"
ENV = "EE_EVERY_NOISE_POLICY"


def empty_cache():
    return {"schema_version": 1, "artists": {}}


def policy_from_env():
    return validate_policy(json.loads(os.environ[ENV])) if os.environ.get(ENV) else None


def validate_policy(value):
    required = {"source", "retention_approved", "publication_approved", "basis_url", "immutable_history_approved"}
    if not isinstance(value, dict) or set(value) != required or value["source"] != SOURCE:
        raise ValueError("Invalid Every Noise source policy")
    if any(type(value[key]) is not bool for key in ("retention_approved", "publication_approved", "immutable_history_approved")):
        raise ValueError("Invalid Every Noise approvals")
    url = urlsplit(value["basis_url"] if isinstance(value["basis_url"], str) else "")
    if url.scheme != "https" or not url.netloc or url.username or url.password:
        raise ValueError("Every Noise requires a source-specific evidence URL")
    if value["publication_approved"] and not (value["retention_approved"] and value["immutable_history_approved"]):
        raise ValueError("Publication requires private retention and immutable-history review")
    return value


def validate_cache(cache):
    def timestamp(value):
        if not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("Invalid Every Noise cache timestamp")
    def mbid(value):
        if str(UUID(value)) != value:
            raise ValueError("Invalid MusicBrainz identity")
    def binding(item, identifier):
        if set(item) != {"spotify_id", "identity_name", "identity_url", "identity_type"} or not SPOTIFY.fullmatch(item["spotify_id"]) or not name_key(item["identity_name"]):
            raise ValueError("Invalid Every Noise identity")
        if item["identity_type"] == "wikidata":
            if not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", item["identity_url"]): raise ValueError("Invalid Wikidata binding")
        elif item["identity_type"] != "musicbrainz" or item["identity_url"] != "https://musicbrainz.org/artist/" + identifier:
            raise ValueError("Invalid MusicBrainz binding")
    try:
        collections = {"artists", "identities", "attempts", "identity_attempts", "musicbrainz_attempts"}
        dates = {"backoff_until", "identity_backoff_until", "musicbrainz_backoff_until"}
        if not isinstance(cache, dict) or cache.get("schema_version") != 1 or not isinstance(cache.get("artists"), dict) or set(cache) - collections - dates - {"schema_version"}:
            raise ValueError("Invalid Every Noise cache")
        for key in dates & set(cache): timestamp(cache[key])
        for key in collections:
            entries = cache.get(key, {})
            if not isinstance(entries, dict): raise ValueError("Invalid Every Noise cache collection")
            for identifier, item in entries.items():
                mbid(identifier)
                if not isinstance(item, dict): raise ValueError("Invalid Every Noise cache item")
                if key == "identities":
                    binding(item, identifier)
                    continue
                timestamp(item["checked_at"]); timestamp(item["retry_after"])
                if key == "artists":
                    if set(item) != {"binding", "labels", "checked_at", "retry_after", "source", "rights_status", "scope"} or item["source"] != SOURCE or item["rights_status"] != "pending" or item["scope"] != "artist":
                        raise ValueError("Invalid Every Noise fact")
                    binding(item["binding"], identifier)
                    labels = item["labels"]
                    if not isinstance(labels, list) or len(labels) > 100 or any(not isinstance(x, str) or not x.strip() or len(x) > 100 for x in labels) or labels != supported_labels(labels):
                        raise ValueError("Invalid or unnormalized Every Noise labels")
                elif key == "attempts":
                    if set(item) != {"binding", "checked_at", "retry_after", "status"} or item["status"] not in {"matched", "not_found"}: raise ValueError("Invalid genre attempt")
                    binding(item["binding"], identifier)
                elif key == "identity_attempts":
                    if set(item) != {"entity", "checked_at", "retry_after"} or not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", item["entity"]): raise ValueError("Invalid identity attempt")
                elif set(item) != {"checked_at", "retry_after"}:
                    raise ValueError("Invalid relationship attempt")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid Every Noise cache") from exc
    return cache


def verified_bindings(releases, cache, wiki, apple=None):
    """Reuse only unambiguous current artist IDs with matching cached proofs."""
    names = {}
    for row in releases:
        ids = row.get("artist_ids") or []
        if len(ids) == 1: names.setdefault(ids[0], set()).add(name_key(row.get("artist")))
    identities = cache.get("identities", {})
    counts = {}
    for item in identities.values():
        counts[item["spotify_id"]] = counts.get(item["spotify_id"], 0) + 1
    result = {}
    conflicts = set()
    for row in releases:
        ids = row.get("artist_ids") or []
        if len(ids) != 1: continue
        identifier = ids[0]
        item = identities.get(identifier)
        if not item or names[identifier] != {name_key(item["identity_name"])} or not name_key(item["identity_name"]) or counts[item["spotify_id"]] != 1: continue
        if item["identity_type"] == "wikidata" and resolved_artist_entity(row, wiki, apple) != item["identity_url"]:
            conflicts.add(identifier)
            continue
        result[identifier] = item
    return {identifier: item for identifier, item in result.items() if identifier not in conflicts}


def project(bundle, generation, manifest, releases, wiki, apple, policy):
    if policy is not None: validate_policy(policy)
    if not policy or not policy["publication_approved"]:
        return {"purge": True}
    key = "cache/" + CACHE_NAME
    if key not in manifest["files"]: return {"enabled": False}
    cache = validate_cache(json.loads((Path(bundle) / generation / key).read_text()))
    return {"enabled": True, "cache": cache, "clearance": policy,
            "bindings": verified_bindings(releases, cache, wiki, apple)}


def contains_source(payload):
    return any(item.get("provider") == SOURCE for row in payload["releases"] for item in row.get("genre_sources", []))


def require_rollback_permission(payload, policy):
    if policy is not None: validate_policy(policy)
    sources = [item for row in payload["releases"] for item in row.get("genre_sources", []) if item.get("provider") == SOURCE]
    if sources and (not policy or not policy["publication_approved"] or any(item.get("rights_basis") != policy["basis_url"] for item in sources)):
        raise ValueError("Rollback would restore Every Noise evidence outside current clearance")


def prune_approvals(root, approvals):
    """Remove rollback eligibility, not the historical public Git objects."""
    result = dict(approvals)
    kept = []
    for asset in approvals["assets"]:
        try:
            match = re.fullmatch(r"releases-([a-f0-9]{64})\.json", asset)
            if not match: continue
            raw = (Path(root) / asset).read_bytes()
            if sha256(raw).hexdigest() != match.group(1): continue
            if not contains_source(json.loads(raw)): kept.append(asset)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    result["assets"] = kept
    return result


def target_releases(releases, public_rows, cache):
    """Prioritize current unclassified artists and already retained identities.

    Include every release sharing the selected MBID so a conflicting name
    cannot be hidden by filtering to unclassified releases.
    """
    today = datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
    wanted = {row["id"] for row in public_rows if row["date"] >= today and
              (not row.get("genres") or any(source.get("provider") == SOURCE for source in row.get("genre_sources", [])))}
    selected = set(cache.get("artists", {}))
    for row in releases:
        ids = row.get("artist_ids") or []
        if row.get("id") in wanted and len(ids) == 1: selected.add(ids[0])
    return [row for row in releases if len(row.get("artist_ids") or []) == 1 and row["artist_ids"][0] in selected]


def read_preview(root):
    root = Path(root)
    pointer = json.loads((root / "current.json").read_text())
    match = re.fullmatch(r"releases-([a-f0-9]{64})\.json", pointer["asset"])
    if not match or pointer["sha256"] != match.group(1): raise ValueError("Invalid preview pointer")
    raw = (root / pointer["asset"]).read_bytes()
    if sha256(raw).hexdigest() != pointer["sha256"]: raise ValueError("Invalid preview checksum")
    payload = json.loads(raw)
    if payload["count"] != pointer["count"] or len(payload["releases"]) != pointer["count"]: raise ValueError("Invalid preview count")
    return payload["releases"]


def refresh_private(path, releases, wiki, apple, policy, retention, *, budget=20, maintain_fn=maintain, public_rows=None):
    path = Path(path).resolve()
    if path.is_relative_to(Path(__file__).resolve().parent.parent):
        raise ValueError("Every Noise cache must be outside the repository")
    if policy is not None: validate_policy(policy)
    if not policy or not policy["retention_approved"]:
        # Drop only this source from the next generation; previous immutable
        # backups must be separately retired according to their retention rules.
        path.unlink(missing_ok=True)
        return {"enabled": False}
    names = set(retention.get("approved_caches", []))
    key = "cache/" + CACHE_NAME
    if not {key, key + "#nonempty"} <= names:
        raise ValueError("Private retention policy does not approve Every Noise cache")
    cache = validate_cache(json.loads(path.read_text())) if path.exists() else empty_cache()
    if public_rows is not None:
        releases = target_releases(releases, public_rows, cache)
    updated, report = maintain_fn(releases, wiki, cache, apple=apple, enabled=True, budget=budget)
    # Store only supported taxonomy labels, never an entire provider response.
    for item in updated["artists"].values():
        item["labels"] = supported_labels(item["labels"])
    validate_cache(updated)
    _atomic_json(path, updated)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--cache", required=True)
    parser.add_argument("--wiki", required=True)
    parser.add_argument("--apple", required=True)
    parser.add_argument("--budget", type=int, default=20)
    parser.add_argument("--preview-root")
    args = parser.parse_args()
    policy = policy_from_env()
    # Disabled runs do not need a preview snapshot or external provider.
    export = json.loads(Path(args.export).read_text()) if policy and policy["retention_approved"] else {"releases": []}
    wiki = json.loads(Path(args.wiki).read_text()) if export["releases"] else {}
    apple = json.loads(Path(args.apple).read_text()) if export["releases"] else {}
    retention = json.loads(os.environ.get("EE_STATE_RETENTION_POLICY", "{}"))
    rows = read_preview(args.preview_root) if args.preview_root and export["releases"] else None
    print(json.dumps(refresh_private(args.cache, export["releases"], wiki, apple, policy, retention, budget=args.budget, public_rows=rows), sort_keys=True))


if __name__ == "__main__":
    main()
