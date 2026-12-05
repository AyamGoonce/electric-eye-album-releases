"""Validate and apply human-reviewed research queue decisions."""
from copy import deepcopy
from datetime import datetime

from engine.inventory import merge_reviewed_authoritative_match, validate_state


SCHEMA_VERSION = 1
DECISION_STATUSES = frozenset({"resolved", "dismissed"})


def _timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid research resolution timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("Research resolution timestamp must be timezone-aware")
    return value


def validate_resolutions(payload):
    if (not isinstance(payload, dict) or
            set(payload) != {"schema_version", "resolutions"} or
            payload.get("schema_version") != SCHEMA_VERSION or
            not isinstance(payload.get("resolutions"), dict)):
        raise ValueError("Invalid research resolutions document")
    for queue_id, decision in payload["resolutions"].items():
        if (not isinstance(queue_id, str) or not queue_id or
                not isinstance(decision, dict) or
                set(decision) - {"status", "resolution"} or
                decision.get("status") not in DECISION_STATUSES or
                not isinstance(decision.get("resolution"), dict)):
            raise ValueError("Invalid research resolution")
        resolution = decision["resolution"]
        if (set(resolution) - {"type", "reviewed_at", "notes", "record_id",
                              "source_url"} or
                not isinstance(resolution.get("type"), str) or
                not resolution["type"].strip()):
            raise ValueError("Invalid research resolution evidence")
        _timestamp(resolution.get("reviewed_at"))
        for field in ("notes", "record_id", "source_url"):
            value = resolution.get(field)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError("Invalid research resolution evidence")
    return payload


def apply_resolutions(state, payload):
    """Apply reviewed decisions without mutating the caller's state."""
    validate_state(state)
    validate_resolutions(payload)
    updated = deepcopy(state)
    queue = updated["research_queue"]
    orphaned = sorted(set(payload["resolutions"]) - set(queue))
    if orphaned:
        raise ValueError("Research resolutions reference unknown queue items: " +
                         ", ".join(orphaned))
    valid_records = set(updated["records"]) | set(
        updated.get("record_redirects") or {})
    for queue_id, decision in payload["resolutions"].items():
        resolution = deepcopy(decision["resolution"])
        if (resolution.get("record_id") is not None and
                resolution["record_id"] not in valid_records):
            raise ValueError("Research resolution references unknown record")
        if resolution.get("type") == "authoritative_identity_merge":
            if decision["status"] != "resolved" or not resolution.get("record_id"):
                raise ValueError("Authoritative merge requires a resolved target")
            merge_reviewed_authoritative_match(
                updated, queue_id, resolution["record_id"],
                resolution["reviewed_at"])
        queue[queue_id]["status"] = decision["status"]
        queue[queue_id]["resolution"] = resolution
    validate_state(updated)
    return updated
