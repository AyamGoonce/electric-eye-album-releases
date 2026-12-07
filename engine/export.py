"""Deterministic backend export; never filters or publishes editorial choices."""
from copy import deepcopy
from datetime import date, datetime
import json
import os
import re
from pathlib import Path
import tempfile

from engine.inventory import validate_state


SCHEMA_VERSION = 7
RELEASE_FIELDS = frozenset({
    "id", "artist", "title", "release_type", "edition", "release_group_id",
    "artist_ids", "candidate_dates", "verified_date", "verification", "genres",
    "genre_hints", "unknown_styles", "research_reasons", "assessment", "status",
    "first_seen", "last_seen", "evidence", "date_history",
    "label_assignments", "record_label_names", "official_label_urls",
    "label_catalogue_urls", "catalogue_numbers", "label_metadata_provenance",
    "label_verification_status", "artwork_urls", "artwork_provenance",
    "artwork",
    "date_evidence", "territorial_dates", "genre_evidence", "electric_eye_artist_url", "electric_eye_artist_match", "genre_classifications",
    "apple_music",
})
ASSESSMENT_STATUSES = frozenset({
    "unassessed", "high", "review", "low", "research", "excluded",
})


def _timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid export timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("Export timestamp must be timezone-aware")
    return value


def _release(record, source_runs):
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
            "seen_in_latest_run": (
                row["last_seen"] == (source_runs.get(row["provider"]) or {}).get(
                    "observed_at")),
        })
        if row.get("provider") == "Electric Eye Editorial" and row.get("evidence_type") == "manual_editorial":
            observations[-1]["manual_protected_fields"] = deepcopy(row.get("manual_protected_fields", ["artist", "release_type", "title"]))
    enrichment = deepcopy(record.get("enrichment") or {})
    assessment = deepcopy(record.get("editorial_assessment") or {
        "status": "unassessed",
        "score": None,
        "breakdown": {},
        "policy_version": None,
    })
    metadata = deepcopy(record.get("release_metadata") or {})
    labels = metadata.get("label_assignments") or []
    artwork = metadata.get("artwork") or []
    label_statuses = {item["verification_status"] for item in labels}
    label_status = ("official_source" if "official_source" in label_statuses else
                    "verified_metadata" if "verified_metadata" in label_statuses else
                    "unverified" if labels else "missing")
    label_provenance = []
    for item in labels:
        label_provenance.extend(deepcopy(item["provenance"]))
    artwork_provenance = []
    for item in artwork:
        artwork_provenance.extend(deepcopy(item["provenance"]))
    date_evidence = deepcopy(enrichment.get("date_evidence") or [])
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
        "genre_evidence": deepcopy(enrichment.get("genre_evidence") or []),
        "electric_eye_artist_url": enrichment.get("electric_eye_artist_url"),
        "electric_eye_artist_match": deepcopy(enrichment.get("electric_eye_artist_match")),
        "genre_classifications": deepcopy(enrichment.get("genre_classifications") or []),
        "apple_music": deepcopy(enrichment.get("apple_music")),
        "research_reasons": sorted(set(enrichment.get("research_reasons") or [])),
        "assessment": assessment,
        "status": record.get("status", "candidate"),
        "first_seen": record["first_seen"],
        "last_seen": record["last_seen"],
        "evidence": observations,
        "date_history": deepcopy(record.get("date_history") or []),
        "label_assignments": labels,
        "record_label_names": sorted({item["name"] for item in labels}),
        "official_label_urls": sorted({item["official_label_url"] for item in labels
                                       if item.get("official_label_url")}),
        "label_catalogue_urls": sorted({item["catalogue_url"] for item in labels
                                        if item.get("catalogue_url")}),
        "catalogue_numbers": sorted({item["catalogue_number"] for item in labels
                                     if item.get("catalogue_number")}),
        "label_metadata_provenance": _dedupe_objects(label_provenance),
        "label_verification_status": label_status,
        "artwork_urls": [item["url"] for item in artwork],
        "artwork_provenance": _dedupe_objects(artwork_provenance),
        "artwork": artwork,
        "date_evidence": date_evidence,
        "territorial_dates": [
            {"territory": territory, "date": value}
            for territory, value in sorted({
                (item["territory"], item["date"]) for item in date_evidence
            })
        ],
    }


def _dedupe_objects(values):
    unique = []
    seen = set()
    for value in values:
        key = json.dumps(value, sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(value)
    return unique


def build_export(state, *, generated_at):
    """Export every inventory record; assessment is metadata, never a filter."""
    validate_state(state)
    _timestamp(generated_at)
    source_health = {name: deepcopy(run)
                     for name, run in sorted(state["source_runs"].items())}
    releases = [_release(record, source_health)
                for _, record in sorted(state["records"].items())]
    research = [deepcopy(item) for _, item in sorted(state["research_queue"].items())]
    labelled = sum(bool(row["record_label_names"]) for row in releases)
    label_verified = sum(row["label_verification_status"] in {
        "official_source", "verified_metadata"} for row in releases)
    catalogued = sum(bool(row["catalogue_numbers"]) for row in releases)
    illustrated = sum(bool(row["artwork_urls"] or (row.get("apple_music") or {}).get("artwork_url")) for row in releases)
    date_changes = {kind: sum(
        item.get("change_type") == kind
        for row in releases for item in row["date_history"])
                    for kind in ("postponed", "advanced", "date_removed")}
    inventory_status = {
        status: sum(row["status"] == status for row in releases)
        for status in ("candidate", "past")
    }
    observations = [item for row in releases for item in row["evidence"]]
    source_retention = {
        "observations": len(observations),
        "seen_in_latest_run": sum(item["seen_in_latest_run"] for item in observations),
        "retained_observations": sum(not item["seen_in_latest_run"]
                                     for item in observations),
        "records_without_latest_observation": sum(
            bool(row["evidence"]) and
            not any(item["seen_in_latest_run"] for item in row["evidence"])
            for row in releases),
    }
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
        "diagnostics": {
            "genre_coverage": {"records": sum(bool(row["genres"]) for row in releases),
                               "percent": round(100 * sum(bool(row["genres"]) for row in releases) / len(releases), 2) if releases else 0.0},
            "label_coverage": {"records": labelled, "verified_records": label_verified,
                               "catalogue_number_records": catalogued,
                               "percent": round(100 * labelled / len(releases), 2) if releases else 0.0},
            "artwork_coverage": {"records": illustrated,
                                 "percent": round(100 * illustrated / len(releases), 2) if releases else 0.0},
            "date_changes": date_changes,
            "inventory_status": inventory_status,
            "source_retention": source_retention,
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
                "record_redirects", "diagnostics"}
    if not isinstance(payload, dict) or set(payload) != required:
        raise ValueError("Invalid export document")
    if payload["schema_version"] not in {4, 5, 6, SCHEMA_VERSION}:
        raise ValueError("Unsupported export schema")
    _timestamp(payload["generated_at"])
    if payload["inventory_updated_at"] is not None:
        _timestamp(payload["inventory_updated_at"])
    if not isinstance(payload["releases"], list) or not isinstance(
            payload["research_queue"], list) or not isinstance(
            payload["source_health"], dict) or not isinstance(
            payload["record_redirects"], dict):
        raise ValueError("Invalid export collections")
    if any(not isinstance(row, dict) for row in payload["releases"]):
        raise ValueError("Invalid export release")
    ids = [row.get("id") for row in payload["releases"]]
    if any(not isinstance(value, str) or not value for value in ids) or len(ids) != len(set(ids)):
        raise ValueError("Invalid export release identity")
    if any(row.get("release_group_id") is not None and (not isinstance(row["release_group_id"], str) or not row["release_group_id"].strip()) for row in payload["releases"]):
        raise ValueError("Invalid export release-group identity")
    groups = [row.get("release_group_id") for row in payload["releases"] if row.get("release_group_id")]
    if len(groups) != len(set(groups)):
        raise ValueError("Duplicate authoritative release-group identity")
    if any(not isinstance(row.get("evidence"), list) for row in payload["releases"]):
        raise ValueError("Invalid export source evidence")
    observation_ids = [item.get("observation_id") for row in payload["releases"] for item in row["evidence"] if isinstance(item, dict)]
    if any(not isinstance(value, str) or not value for value in observation_ids) or len(observation_ids) != len(set(observation_ids)):
        raise ValueError("Invalid export observation identity")
    if payload["counts"].get("releases") != len(payload["releases"]):
        raise ValueError("Invalid export release count")
    if payload["counts"].get("research_items") != len(payload["research_queue"]):
        raise ValueError("Invalid export research count")
    if payload["counts"].get("open_research_items") != sum(
            item.get("status") == "open" for item in payload["research_queue"]):
        raise ValueError("Invalid export open research count")
    if payload["counts"].get("sources") != len(payload["source_health"]):
        raise ValueError("Invalid export source count")
    for row in payload["releases"]:
        expected_fields = RELEASE_FIELDS - ({"apple_music"} if payload["schema_version"] < 7 else set())
        if payload["schema_version"] < 6:
            expected_fields -= {"electric_eye_artist_url", "electric_eye_artist_match", "genre_classifications"}
        if payload["schema_version"] == 4:
            expected_fields -= {"genre_evidence"}
        if set(row) != expected_fields:
            raise ValueError("Invalid export release fields")
        if payload["schema_version"] >= 5 and (not isinstance(row["genre_evidence"], list) or any(not isinstance(item, dict) or set(item) != {"label", "scope", "audited", "source_url"} or item.get("scope") not in {"album", "artist"} or item.get("audited") is not True or not isinstance(item.get("label"), str) or not item["label"].strip() or not isinstance(item.get("source_url"), str) or not item["source_url"].startswith(("https://", "http://")) for item in row["genre_evidence"])):
            raise ValueError("Invalid export genre evidence")
        if payload["schema_version"] >= 6 and row["electric_eye_artist_url"] is not None and (not isinstance(row["electric_eye_artist_url"], str) or not row["electric_eye_artist_url"].startswith("https://archive.electriceyerock.com/artist/")):
            raise ValueError("Invalid Electric Eye artist URL")
        if payload["schema_version"] >= 6 and row["electric_eye_artist_match"] is not None:
            match = row["electric_eye_artist_match"]
            if not isinstance(match, dict) or set(match) not in ({"artist_url", "match_status", "evidence"}, {"artist_url", "match_status", "evidence", "identity_provenance"}) or match["artist_url"] != row["electric_eye_artist_url"] or match["match_status"] not in {"identifier_confirmed", "provisional_name"} or not isinstance(match["evidence"], list) or ("identity_provenance" in match and (not isinstance(match["identity_provenance"], str) or not re.fullmatch(r"(?:https://www\.wikidata\.org/(?:wiki|entity)/Q[1-9][0-9]*|https://musicbrainz\.org/artist/[a-f0-9-]{36})", match["identity_provenance"]))):
                raise ValueError("Invalid Electric Eye artist match")
        if payload["schema_version"] >= 6 and (not isinstance(row["genre_classifications"], list) or any(not isinstance(item, dict) or set(item) != {"label", "scope", "status", "source_url"} or item["scope"] not in {"album", "artist"} or item["status"] not in {"confirmed", "strongly_supported", "provisional"} or not isinstance(item["label"], str) or not item["label"].strip() or not isinstance(item["source_url"], str) or not item["source_url"].startswith(("https://", "http://")) for item in row["genre_classifications"])):
            raise ValueError("Invalid genre classifications")
        if payload["schema_version"] >= 7 and row["apple_music"] is not None:
            from engine.apple_evidence import valid_stored_match
            if not valid_stored_match(row, row["apple_music"]):
                raise ValueError("Invalid Apple match")
        if any(not isinstance(row[field], str) or not row[field]
               for field in ("id", "artist", "title", "release_type", "edition",
                             "verification", "status", "first_seen", "last_seen")):
            raise ValueError("Invalid export release")
        _timestamp(row["first_seen"])
        _timestamp(row["last_seen"])
        if datetime.fromisoformat(row["first_seen"]) > datetime.fromisoformat(row["last_seen"]):
            raise ValueError("Invalid export release chronology")
        for field in ("artist_ids", "candidate_dates", "genres", "genre_hints",
                      "unknown_styles", "research_reasons", "evidence", "date_history",
                      "label_assignments", "record_label_names", "official_label_urls",
                      "label_catalogue_urls", "catalogue_numbers",
                      "label_metadata_provenance", "artwork_urls", "artwork_provenance",
                      "artwork"):
            if not isinstance(row[field], list):
                raise ValueError("Invalid export release collection")
        if not isinstance(row["date_evidence"], list) or not isinstance(
                row["territorial_dates"], list):
            raise ValueError("Invalid export date evidence")
        for item in row["date_evidence"]:
            if (not isinstance(item, dict) or
                    not isinstance(item.get("kind"), str) or not item["kind"] or
                    not isinstance(item.get("origin_id"), str) or not item["origin_id"] or
                    not isinstance(item.get("source_url"), str) or
                    not item["source_url"].startswith(("https://", "http://")) or
                    not isinstance(item.get("territory"), str) or not item["territory"] or
                    item.get("authority") not in {"primary", "editorial"}):
                raise ValueError("Invalid export date evidence")
            try:
                if date.fromisoformat(item.get("date", "")).isoformat() != item["date"]:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid export date evidence") from exc
        expected_territorial_dates = [
            {"territory": territory, "date": value}
            for territory, value in sorted({
                (item["territory"], item["date"]) for item in row["date_evidence"]
            })
        ]
        if row["territorial_dates"] != expected_territorial_dates:
            raise ValueError("Invalid export territorial dates")
        for value in row["candidate_dates"]:
            try:
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid export candidate date") from exc
        if any(not isinstance(item, dict) or
               not isinstance(item.get("seen_in_latest_run"), bool)
               for item in row["evidence"]):
            raise ValueError("Invalid export source retention evidence")
        if row["verified_date"] is not None:
            try:
                if date.fromisoformat(row["verified_date"]).isoformat() != row["verified_date"]:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid export verified date") from exc
        assessment = row["assessment"]
        if (not isinstance(assessment, dict) or
                assessment.get("status") not in ASSESSMENT_STATUSES):
            raise ValueError("Invalid export assessment")
        if row["label_verification_status"] not in {
                "official_source", "verified_metadata", "unverified", "missing"}:
            raise ValueError("Invalid label verification status")
    expected_diagnostics = {
        "label_coverage": {
            "records": sum(bool(row["record_label_names"]) for row in payload["releases"]),
            "verified_records": sum(row["label_verification_status"] in {
                "official_source", "verified_metadata"} for row in payload["releases"]),
            "catalogue_number_records": sum(bool(row["catalogue_numbers"])
                                             for row in payload["releases"]),
            "percent": round(100 * sum(bool(row["record_label_names"])
                                       for row in payload["releases"]) /
                             len(payload["releases"]), 2) if payload["releases"] else 0.0,
        },
        "artwork_coverage": {
            "records": sum(bool(row["artwork_urls"] or (row.get("apple_music") or {}).get("artwork_url")) for row in payload["releases"]),
            "percent": round(100 * sum(bool(row["artwork_urls"] or (row.get("apple_music") or {}).get("artwork_url"))
                                       for row in payload["releases"]) /
                             len(payload["releases"]), 2) if payload["releases"] else 0.0,
        },
        "date_changes": {kind: sum(
            item.get("change_type") == kind
            for row in payload["releases"] for item in row["date_history"])
                         for kind in ("postponed", "advanced", "date_removed")},
        "inventory_status": {
            status: sum(row["status"] == status for row in payload["releases"])
            for status in ("candidate", "past")
        },
        "source_retention": {
            "observations": sum(len(row["evidence"])
                                for row in payload["releases"]),
            "seen_in_latest_run": sum(
                item.get("seen_in_latest_run") is True
                for row in payload["releases"] for item in row["evidence"]),
            "retained_observations": sum(
                item.get("seen_in_latest_run") is False
                for row in payload["releases"] for item in row["evidence"]),
            "records_without_latest_observation": sum(
                bool(row["evidence"]) and not any(
                    item.get("seen_in_latest_run") is True
                    for item in row["evidence"])
                for row in payload["releases"]),
        },
    }
    if payload["schema_version"] >= 5:
        expected_diagnostics["genre_coverage"] = {
            "records": sum(bool(row["genres"]) for row in payload["releases"]),
            "percent": round(100 * sum(bool(row["genres"]) for row in payload["releases"]) / len(payload["releases"]), 2) if payload["releases"] else 0.0,
        }
    if payload["diagnostics"] != expected_diagnostics:
        raise ValueError("Invalid export diagnostics")
    research_ids = [item.get("id") for item in payload["research_queue"]
                    if isinstance(item, dict)]
    if (len(research_ids) != len(payload["research_queue"]) or
            any(not value for value in research_ids) or
            len(research_ids) != len(set(research_ids))):
        raise ValueError("Invalid export research identity")
    if any(not isinstance(run, dict) or run.get("status") not in {
            "complete", "partial", "failed", "deferred", "not_qualified"}
           for run in payload["source_health"].values()):
        raise ValueError("Invalid export source health")
    if set(payload["record_redirects"].values()) - set(ids):
        raise ValueError("Export redirect references missing release")
    if set(payload["record_redirects"]) & set(ids):
        raise ValueError("Live export release cannot be a redirect")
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
