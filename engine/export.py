"""Deterministic backend export; never filters or publishes editorial choices."""
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile

from engine.inventory import validate_state


SCHEMA_VERSION = 2


def _timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid export timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("Export timestamp must be timezone-aware")
    return value


def _release(record):
    identity = record["identity"]
    observations = []
    dates = set()
    for observation_id, row in sorted(record["observations"].items()):
        if row.get("date"):
            dates.add(row["date"])
        observations.append({
            "observation_id": observation_id,
            "provider": row["provider"],
            "source_id": row["source_id"],
            "source_url": row["source_url"],
            "date": row.get("date"),
            "date_precision": row["date_precision"],
            "territory": row["territory"],
            "evidence_type": row["evidence_type"],
            "first_seen": row["first_seen"],
            "last_seen": row["last_seen"],
        })
    enrichment = deepcopy(record.get("enrichment") or {})
    assessment = deepcopy(record.get("editorial_assessment") or {
        "status": "unassessed",
        "score": None,
        "breakdown": {},
        "policy_version": None,
    })
    return {
        "id": record["id"],
        "artist": identity["artist"],
        "title": identity["title"],
        "release_type": identity["release_type"],
        "edition": identity.get("edition", "original"),
        "release_group_id": identity.get("release_group_id"),
        "artist_ids": deepcopy(identity.get("artist_ids") or []),
        "candidate_dates": sorted(dates),
        "verified_date": enrichment.get("verified_date"),
        "verification": enrichment.get("verification", "unverified"),
        "genres": sorted(set(enrichment.get("genres") or [])),
        "genre_hints": sorted(set(enrichment.get("genre_hints") or [])),
        "unknown_styles": sorted(set(enrichment.get("unknown_styles") or [])),
        "research_reasons": sorted(set(enrichment.get("research_reasons") or [])),
        "assessment": assessment,
        "status": record.get("status", "candidate"),
        "first_seen": record["first_seen"],
        "last_seen": record["last_seen"],
        "evidence": observations,
        "date_history": deepcopy(record.get("date_history") or []),
    }


def build_export(state, *, generated_at):
    """Export every inventory record; assessment is metadata, never a filter."""
    validate_state(state)
    _timestamp(generated_at)
    releases = [_release(record) for _, record in sorted(state["records"].items())]
    research = [deepcopy(item) for _, item in sorted(state["research_queue"].items())]
    source_health = {name: deepcopy(run)
                     for name, run in sorted(state["source_runs"].items())}
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "inventory_updated_at": state.get("updated_at"),
        "counts": {
            "releases": len(releases),
            "research_items": len(research),
            "open_research_items": sum(item.get("status") == "open"
                                       for item in research),
            "sources": len(source_health),
        },
        "releases": releases,
        "research_queue": research,
        "source_health": source_health,
        "record_redirects": deepcopy(state.get("record_redirects") or {}),
    }
    return validate_export(payload)


def validate_export(payload):
    required = {"schema_version", "generated_at", "inventory_updated_at",
                "counts", "releases", "research_queue", "source_health",
                "record_redirects"}
    if not isinstance(payload, dict) or set(payload) != required:
        raise ValueError("Invalid export document")
    if payload["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported export schema")
    _timestamp(payload["generated_at"])
    if not isinstance(payload["releases"], list) or not isinstance(
            payload["research_queue"], list) or not isinstance(
            payload["source_health"], dict) or not isinstance(
            payload["record_redirects"], dict):
        raise ValueError("Invalid export collections")
    ids = [row.get("id") for row in payload["releases"]]
    if any(not value for value in ids) or len(ids) != len(set(ids)):
        raise ValueError("Invalid export release identity")
    if payload["counts"].get("releases") != len(payload["releases"]):
        raise ValueError("Invalid export release count")
    if payload["counts"].get("research_items") != len(payload["research_queue"]):
        raise ValueError("Invalid export research count")
    if set(payload["record_redirects"].values()) - set(ids):
        raise ValueError("Export redirect references missing release")
    return payload


def _atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp",
                                             dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def write_json(path, payload):
    validate_export(payload)
    _atomic_text(path, json.dumps(payload, ensure_ascii=False, indent=2,
                                  sort_keys=True) + "\n")


def write_jsonl(path, payload):
    """Write one complete release per line for downstream batch consumers."""
    validate_export(payload)
    lines = [json.dumps(row, ensure_ascii=False, sort_keys=True)
             for row in payload["releases"]]
    _atomic_text(path, "\n".join(lines) + ("\n" if lines else ""))
