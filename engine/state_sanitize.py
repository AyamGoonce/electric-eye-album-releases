"""Conservative, explicit field-level inventory sanitization primitives.

This module does not determine rights and does not by itself clear a bundle
for remote storage. Callers must separately sanitize every cache and checkpoint.
"""
from collections import Counter
import argparse
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile

from engine.adapters import REQUIRED_CANDIDATE_FIELDS
from engine.enrichment import enrich_state
from engine.inventory import _identity, _record_id, empty_state, update_lifecycle, validate_state


CORE = frozenset(REQUIRED_CANDIDATE_FIELDS | {"date", "first_seen", "last_seen"})


def sanitize_inventory(state, *, permissions, registry, policy):
    """Rebuild only observations and fields explicitly permitted per source.

    A source policy is {fields: [...], basis: nonempty description}. Its
    existence is an attestation, not a license determination. An unlisted
    source is dropped. Existing derived data, research and redirects are never
    copied: they may depend on excluded evidence. A record is retained only if
    an allowed observation independently supports its entire current identity.
    """
    validate_state(state)
    if not isinstance(permissions, dict):
        raise ValueError("Invalid source permissions")
    for source, rule in permissions.items():
        if (not isinstance(source, str) or not source or not isinstance(rule, dict)
                or set(rule) != {"fields", "basis"} or not isinstance(rule["basis"], str)
                or not rule["basis"].strip() or not isinstance(rule["fields"], list)
                or any(not isinstance(f, str) or not f for f in rule["fields"])
                or len(set(rule["fields"])) != len(rule["fields"])
                or not CORE.issubset(rule["fields"])):
            raise ValueError("Invalid source field permission")
    result = empty_state()
    removed = Counter()
    for record_id, record in state["records"].items():
        rows = {}
        for obs_id, row in record["observations"].items():
            rule = permissions.get(row["provider"])
            if rule is None:
                removed["observations"] += 1
                continue
            allowed = set(rule["fields"])
            rows[obs_id] = {key: deepcopy(value) for key, value in row.items() if key in allowed}
            removed["observation_fields"] += len(set(row) - allowed)
        # Do not preserve a composite identity whose components could have
        # originated in a removed observation or an unapproved field.
        if not rows or not any(_identity(row) == record["identity"] and
                               _record_id(obs_id, row.get("release_group_id")) == record_id
                               for obs_id, row in rows.items()):
            removed["records"] += 1
            removed["unsupported_observations"] += len(rows)
            continue
        first = min((row["first_seen"] for row in rows.values()), key=datetime.fromisoformat)
        last = max((row["last_seen"] for row in rows.values()), key=datetime.fromisoformat)
        kept = {"id": record_id, "identity": deepcopy(record["identity"]),
                "observations": rows, "first_seen": first, "last_seen": last,
                "date_history": [{key: deepcopy(value) for key, value in item.items()
                                  if key in {"observation_id", "observed_at", "date", "previous_date", "change_type"}}
                                 for item in record["date_history"] if item["observation_id"] in rows],
                "status": record["status"]}
        result["records"][record_id] = kept
        result["observation_index"].update({obs_id: record_id for obs_id in rows})
    removed["source_runs"] = len(state["source_runs"])
    removed["research_items"] = len(state["research_queue"])
    removed["redirects"] = len(state.get("record_redirects", {}))
    if result["records"]:
        result["updated_at"] = max((record["last_seen"] for record in result["records"].values()),
                                   key=datetime.fromisoformat)
        update_lifecycle(result, result["updated_at"])
    validate_state(result)
    # Explicit empty caches prevent fallback to prior derived evidence.
    result = enrich_state(result, registry, policy=policy, evidence={}, metadata_cache=None,
                          label_mappings=None, genre_cache=None, electric_eye_cache=None,
                          wikidata_cache={}, apple_cache={})
    return result, dict(sorted(removed.items()))


def sanitize_bundle(root, generation, destination, *, permissions, registry, policy, generated_at):
    """Produce a new bundle from one verified checkpoint, with empty caches.

    The caller must establish rights for each retained observation field and
    all generated metadata. This is intentionally lossy: no research, old
    checkpoints, source-run history, redirects or caches are carried over.
    It is not permission to publish the result, and never modifies the input.
    """
    from engine.checkpoint import create_checkpoint
    from engine.export import build_export
    from engine.runtime_bundle import capture, verify

    root, destination = Path(root), Path(destination)
    resolved = destination.resolve()
    if any((parent / ".git").exists() for parent in (resolved, *resolved.parents)):
        raise ValueError("Sanitized runtime must not be written inside a Git repository")
    manifest = verify(root, generation)
    checkpoint = root / generation / "checkpoint" / manifest["checkpoint_generation"]
    state = json.loads((checkpoint / "inventory.json").read_text(encoding="utf-8"))
    clean, report = sanitize_inventory(state, permissions=permissions, registry=registry, policy=policy)
    export = build_export(clean, generated_at=generated_at)
    if destination.exists() or destination.is_symlink():
        raise ValueError("Sanitized destination already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".sanitize-", dir=destination.parent) as temp:
        temp = Path(temp)
        create_checkpoint(temp / "checkpoint", clean, export)
        values = {"genre-cache.json": {"schema_version": 1, "artists": {}, "release_groups": {}},
                  "genre-queue.json": {"schema_version": 1, "jobs": {}},
                  "release-metadata-cache.json": {"schema_version": 1, "records": {}, "release_groups": {}, "wikidata": {}},
                  "electric-eye-cache.json": {"schema_version": 1, "artists": []}}
        if manifest["schema_version"] == 2:
            values.update({"apple-cache.json": {"schema_version": 1, "records": {}},
                           "wikidata-genre-cache.json": {"schema_version": 1, "artists": {}}})
        paths = {}
        for name, value in values.items():
            path = temp / name
            path.write_text(json.dumps(value), encoding="utf-8")
            paths[name] = path
        candidate = capture(temp / "bundles", temp / "checkpoint", paths)
        verify(temp / "bundles", candidate["generation"])
        os.chmod(temp / "bundles", 0o700)
        # Refuse even a dangling symlink; never replace an existing destination.
        if destination.exists() or destination.is_symlink():
            raise ValueError("Sanitized destination already exists")
        os.rename(temp / "bundles", destination)
    return {"generation": candidate["generation"], "retained_records": len(clean["records"]),
            "removed": report, "emptied_caches": sorted(values),
            "permission_status": "caller_attested_not_independently_verified"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", required=True)
    parser.add_argument("--generation", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--permissions", required=True, help="local JSON source/field attestations")
    parser.add_argument("--generated-at", required=True, help="timezone-aware ISO timestamp")
    parser.add_argument("--registry", default="data/source_registry.json")
    parser.add_argument("--policy", default="data/editorial_policy.json")
    args = parser.parse_args(argv)
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))
    result = sanitize_bundle(args.bundle_root, args.generation, args.destination,
                             permissions=read(args.permissions), registry=read(args.registry)["sources"],
                             policy=read(args.policy), generated_at=args.generated_at)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
