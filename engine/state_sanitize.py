"""Conservative, explicit field-level inventory sanitization primitives.

This module does not determine rights and does not by itself clear a bundle
for remote storage. Callers must separately sanitize every cache and checkpoint.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime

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
