"""Persistent, non-destructive discovery inventory.

The inventory is deliberately separate from any public feed.  It retains source
observations across failed runs, merges records only on authoritative release-
group identifiers, and sends weaker cross-source similarities to research.
"""
from copy import deepcopy
from datetime import date, datetime
import json
import os
from pathlib import Path
import tempfile
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from engine.adapters import validate_candidate, validate_research_item
from engine.identity import normalize


SCHEMA_VERSION = 1
RUN_STATUSES = frozenset({"complete", "partial", "failed", "deferred",
                          "not_qualified"})


def empty_state():
    return {
        "schema_version": SCHEMA_VERSION,
        "records": {},
        "record_redirects": {},
        "observation_index": {},
        "source_runs": {},
        "research_queue": {},
    }


def _timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid inventory timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("Inventory timestamp must be timezone-aware")
    return value


def _observation_id(row):
    return str(uuid5(NAMESPACE_URL, "observation:" + row["provider"] + ":" +
                     row["source_id"]))


def _record_id(observation_id, group_id=None):
    basis = "release-group:" + group_id if group_id else "record:" + observation_id
    return str(uuid5(NAMESPACE_URL, basis))


def _group_id(row):
    value = row.get("release_group_id")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _identity(row):
    return {
        "artist": row["artist"],
        "title": row["title"],
        "release_type": row["release_type"],
        "edition": row.get("edition", "original"),
        "release_group_id": _group_id(row),
        "artist_ids": deepcopy(row.get("artist_ids") or []),
    }


def _apply_manual_identity(record):
    """Apply explicit owner field locks; conflicting owner decisions fail closed."""
    manual = [row for row in record["observations"].values()
              if row.get("provider") == "Electric Eye Editorial" and row.get("evidence_type") == "manual_editorial"]
    if not manual:
        return
    fields = {"artist", "title", "release_type"}
    allowed_fields = fields | {"date", "genres", "labels", "artwork"}
    for row in manual:
        protected = row.get("manual_protected_fields", sorted(fields))
        if (not isinstance(protected, list) or
                any(not isinstance(field, str) or field not in allowed_fields for field in protected) or
                len(protected) != len(set(protected))):
            raise ValueError("Invalid protected manual identity fields")
    automatic = [row for row in record["observations"].values() if row not in manual]
    automatic.sort(key=lambda row: (datetime.fromisoformat(row["last_seen"]), row["provider"], row["source_id"]), reverse=True)
    for field in fields:
        values = {row[field] for row in manual if field in row.get("manual_protected_fields", sorted(fields))}
        if len(values) > 1:
            raise ValueError("Conflicting protected manual identity field: " + field)
        if values:
            record["identity"][field] = next(iter(values))
        elif automatic:
            record["identity"][field] = automatic[0][field]
    _protected_date(record)


def _protected_date(record):
    dates = {row.get("date") for row in record["observations"].values()
             if row.get("provider") == "Electric Eye Editorial"
             and row.get("evidence_type") == "manual_editorial"
             and "date" in row.get("manual_protected_fields", [])}
    if len(dates) > 1 or None in dates:
        raise ValueError("Conflicting protected manual date")
    return next(iter(dates)) if dates else None


def _similarity_key(identity):
    return (
        normalize(identity["artist"]),
        normalize(identity["title"]),
        identity["release_type"],
        identity.get("edition", "original"),
    )


def _queue_item(queue, key, *, reason, observed_at, details):
    old = queue.get(key, {})
    sources = set(old.get("sources") or [])
    if details.get("source"):
        sources.add(details["source"])
    item = {
        "id": key,
        "reason": reason,
        "status": old.get("status", "open"),
        "first_seen": old.get("first_seen", observed_at),
        "last_seen": observed_at,
        "occurrences": old.get("occurrences", 0) + 1,
        "details": deepcopy(details),
        "sources": sorted(sources),
    }
    if old.get("resolution"):
        item["resolution"] = deepcopy(old["resolution"])
    queue[key] = item


def _group_index(records):
    index = {}
    for record_id, record in records.items():
        group_id = record.get("identity", {}).get("release_group_id")
        if group_id:
            if group_id in index and index[group_id] != record_id:
                raise ValueError("Duplicate authoritative release-group identity")
            index[group_id] = record_id
    return index


def _ordered_timestamp(values, operation):
    return operation(values, key=lambda value: datetime.fromisoformat(value))


def _date_change_type(previous, current, *, initial=False):
    if initial:
        return "initial"
    if previous is None:
        return "dated"
    if current is None:
        return "date_removed"
    if current > previous:
        return "postponed"
    if current < previous:
        return "advanced"
    return "unchanged"


def update_lifecycle(state, observed_at):
    """Expire dated records in Paris time without interpreting disappearance."""
    _timestamp(observed_at)
    as_of = datetime.fromisoformat(observed_at).astimezone(ZoneInfo("Europe/Paris")).date()
    changes = 0
    for record in state["records"].values():
        protected = _protected_date(record)
        dates = ([date.fromisoformat(protected)] if protected else
                 [date.fromisoformat(row["date"]) for row in record["observations"].values() if row.get("date")])
        status = "past" if dates and max(dates) < as_of else "candidate"
        if record.get("status") != status:
            record["status"] = status
            changes += 1
    return changes


def _redirect_research(queue, old_id, target_id, observed_at):
    for item in queue.values():
        details = item.get("details") or {}
        ids = details.get("record_ids")
        if not isinstance(ids, list) or old_id not in ids:
            continue
        rewritten = sorted(set(target_id if value == old_id else value
                               for value in ids))
        details["record_ids"] = rewritten
        if len(rewritten) == 1 and item.get("status") == "open":
            item["status"] = "resolved"
            item["last_seen"] = observed_at
            item["resolution"] = {
                "type": "authoritative_release_group_merge",
                "record_id": target_id,
                "resolved_at": observed_at,
            }


def _merge_records(state, old_id, target_id, observed_at):
    """Merge an older provisional record into an authoritative group record."""
    if old_id == target_id:
        return target_id
    records = state["records"]
    old = records[old_id]
    target = records[target_id]
    for observation_id, observation in old["observations"].items():
        if observation_id in target["observations"]:
            raise ValueError("Observation occurs in multiple inventory records")
        target["observations"][observation_id] = observation
        state["observation_index"][observation_id] = target_id
    target["date_history"].extend(old.get("date_history") or [])
    target["date_history"].sort(
        key=lambda item: (datetime.fromisoformat(item["observed_at"]),
                          item["observation_id"]))
    target["first_seen"] = _ordered_timestamp(
        [target["first_seen"], old["first_seen"]], min)
    target["last_seen"] = _ordered_timestamp(
        [target["last_seen"], old["last_seen"]], max)
    if not target["identity"].get("artist_ids") and old["identity"].get("artist_ids"):
        target["identity"]["artist_ids"] = deepcopy(old["identity"]["artist_ids"])
    _apply_manual_identity(target)
    del records[old_id]
    redirects = state.setdefault("record_redirects", {})
    for alias, destination in list(redirects.items()):
        if destination == old_id:
            redirects[alias] = target_id
    redirects[old_id] = target_id
    _redirect_research(state["research_queue"], old_id, target_id, observed_at)
    return target_id


def merge_reviewed_authoritative_match(state, queue_id, target_id, observed_at):
    """Apply one reviewed exact-match queue item to an authoritative record."""
    _timestamp(observed_at)
    item = state["research_queue"].get(queue_id)
    if not item or item.get("reason") != "possible_authoritative_match":
        raise ValueError("Reviewed merge requires an authoritative-match queue item")
    record_ids = item.get("details", {}).get("record_ids") or []
    if target_id not in record_ids or target_id not in state["records"]:
        raise ValueError("Reviewed merge target is not in the queue item")
    target = state["records"][target_id]
    if not target["identity"].get("release_group_id"):
        raise ValueError("Reviewed merge target lacks authoritative identity")
    for old_id in list(record_ids):
        if old_id == target_id:
            continue
        if old_id not in state["records"]:
            raise ValueError("Reviewed merge source is missing")
        old = state["records"][old_id]
        if (_similarity_key(old["identity"]) != _similarity_key(target["identity"]) or
                old["identity"].get("release_group_id") not in {
                    None, target["identity"]["release_group_id"]}):
            raise ValueError("Reviewed merge identity mismatch")
        _merge_records(state, old_id, target_id, observed_at)
    return target_id


def reconcile_all(previous, source_results, observed_at):
    """Reconcile a complete multi-source run into durable inventory state.

    Missing rows never imply deletion, cancellation, or postponement.  Failed or
    partial source runs update health metadata while retaining prior records.
    """
    _timestamp(observed_at)
    state = deepcopy(previous) if previous else empty_state()
    state.setdefault("record_redirects", {})
    validate_state(state)
    records = state["records"]
    observation_index = state["observation_index"]
    queue = state["research_queue"]
    groups = _group_index(records)
    changes = {"new_records": 0, "updated_records": 0, "new_observations": 0,
               "research_touches": 0, "status_changes": 0}

    for source_name in sorted(source_results):
        result = source_results[source_name]
        status = result.get("status")
        if status not in RUN_STATUSES:
            raise ValueError("Unknown discovery status")
        rows = result.get("rows") or []
        research = result.get("research") or []
        prior_run = state["source_runs"].get(source_name, {})
        run = {
            "status": status,
            "observed_at": observed_at,
            "candidate_count": len(rows),
            "research_count": len(research),
        }
        if result.get("error"):
            run["error"] = str(result["error"])
        if status == "complete":
            run["last_success_at"] = observed_at
        elif prior_run.get("last_success_at"):
            run["last_success_at"] = prior_run["last_success_at"]
        state["source_runs"][source_name] = run

        for row in rows:
            validate_candidate(row)
            if row["provider"] != source_name:
                raise ValueError("Result source/provider mismatch")
            observation_id = _observation_id(row)
            group_id = _group_id(row)
            record_id = observation_index.get(observation_id)
            group_record_id = groups.get(group_id) if group_id else None
            if record_id is not None and group_record_id is not None and record_id != group_record_id:
                record_id = _merge_records(state, record_id, group_record_id,
                                           observed_at)
            elif record_id is None and group_record_id is not None:
                record_id = group_record_id
            is_new_record = record_id is None
            if is_new_record:
                record_id = _record_id(observation_id, group_id)
                record = {
                    "id": record_id,
                    "identity": _identity(row),
                    "observations": {},
                    "date_history": [],
                    "first_seen": observed_at,
                    "last_seen": observed_at,
                    "status": "candidate",
                }
                records[record_id] = record
                if group_id:
                    groups[group_id] = record_id
                changes["new_records"] += 1
            else:
                if record_id not in records:
                    raise ValueError("Observation index references missing record")
                record = records[record_id]
                changes["updated_records"] += 1
                current_group = record["identity"].get("release_group_id")
                if group_id and current_group not in {None, group_id}:
                    raise ValueError("Conflicting authoritative release-group identity")
                if group_id and not current_group:
                    record["identity"]["release_group_id"] = group_id
                    groups[group_id] = record_id
                if not record["identity"].get("artist_ids") and row.get("artist_ids"):
                    record["identity"]["artist_ids"] = deepcopy(row["artist_ids"])

            prior_observation = record["observations"].get(observation_id)
            if prior_observation is None:
                changes["new_observations"] += 1
            prior_date = (prior_observation or {}).get("date")
            new_date = row.get("date")
            if prior_observation is None or prior_date != new_date:
                record["date_history"].append({
                    "observation_id": observation_id,
                    "observed_at": observed_at,
                    "date": new_date,
                    "previous_date": prior_date,
                    "change_type": _date_change_type(
                        prior_date, new_date, initial=prior_observation is None),
                })
            observation = deepcopy(row)
            observation["first_seen"] = (prior_observation or {}).get(
                "first_seen", observed_at)
            observation["last_seen"] = observed_at
            record["observations"][observation_id] = observation
            record["last_seen"] = observed_at
            observation_index[observation_id] = record_id
            _apply_manual_identity(record)

            # Exact text similarity is diagnostic only.  Without a shared
            # authoritative identifier, it must never silently merge records.
            if is_new_record and not group_id:
                key = _similarity_key(record["identity"])
                possible = sorted(
                    candidate_id for candidate_id, candidate in records.items()
                    if candidate_id != record_id and
                    _similarity_key(candidate["identity"]) == key and
                    not candidate["identity"].get("release_group_id")
                )
                if possible:
                    ids = sorted(possible + [record_id])
                    queue_id = str(uuid5(NAMESPACE_URL, "possible-duplicate:" +
                                         ":".join(ids)))
                    _queue_item(queue, queue_id,
                                reason="possible_duplicate",
                                observed_at=observed_at,
                                details={"record_ids": ids})
                    changes["research_touches"] += 1

        for item in research:
            validate_research_item(item)
            queue_id = str(uuid5(NAMESPACE_URL, "research-url:" + item["source_url"]))
            _queue_item(queue, queue_id,
                        reason=item["reason"],
                        observed_at=observed_at,
                        details={"source": source_name, **deepcopy(item)})
            changes["research_touches"] += 1

    # A unique exact identity and shared date is strong corroboration, but it
    # remains a reviewed merge candidate until an authoritative identifier is
    # explicitly assigned.
    by_similarity = {}
    for record_id, record in records.items():
        by_similarity.setdefault(_similarity_key(record["identity"]), []).append(
            (record_id, record))
    for candidates in by_similarity.values():
        authoritative = [(record_id, record) for record_id, record in candidates
                         if record["identity"].get("release_group_id")]
        provisional = [(record_id, record) for record_id, record in candidates
                       if not record["identity"].get("release_group_id")]
        if len(authoritative) != 1:
            continue
        target_id, target = authoritative[0]
        target_dates = {row.get("date") for row in target["observations"].values()
                        if row.get("date")}
        for candidate_id, candidate in provisional:
            candidate_dates = {row.get("date") for row in candidate["observations"].values()
                               if row.get("date")}
            matching_dates = sorted(target_dates & candidate_dates)
            if not matching_dates:
                continue
            ids = sorted([target_id, candidate_id])
            queue_id = str(uuid5(NAMESPACE_URL, "possible-authoritative-match:" +
                                 ":".join(ids)))
            _queue_item(queue, queue_id, reason="possible_authoritative_match",
                        observed_at=observed_at,
                        details={"record_ids": ids, "target_record_id": target_id,
                                 "release_group_id": target["identity"]["release_group_id"],
                                 "matching_dates": matching_dates})
            changes["research_touches"] += 1

    # Lifecycle is date-driven, never disappearance-driven. Records remain in
    # inventory after release and can return to candidate if a source later
    # supplies an explicit postponement into the future.
    changes["status_changes"] += update_lifecycle(state, observed_at)

    state["updated_at"] = observed_at
    validate_state(state)
    return {"state": state, "changes": changes}


def validate_state(state):
    required = {"schema_version", "records", "observation_index",
                "source_runs", "research_queue"}
    if not isinstance(state, dict) or not required.issubset(state):
        raise ValueError("Invalid inventory state")
    if state["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported inventory schema")
    cursor = state.get("core_discovery_cursor", 0)
    if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0:
        raise ValueError("Invalid core discovery cursor")
    if any(not isinstance(state[name], dict) for name in required - {"schema_version"}):
        raise ValueError("Invalid inventory collection")
    redirects = state.get("record_redirects", {})
    if not isinstance(redirects, dict):
        raise ValueError("Invalid record redirects")
    if set(redirects) & set(state["records"]):
        raise ValueError("Live record cannot also be a redirect")
    if set(redirects.values()) - set(state["records"]):
        raise ValueError("Record redirect references missing record")
    if state.get("updated_at") is not None:
        _timestamp(state["updated_at"])
    _group_index(state["records"])
    indexed_observations = set()
    for record_id, record in state["records"].items():
        if record.get("id") != record_id or not isinstance(record.get("observations"), dict):
            raise ValueError("Invalid inventory record")
        if record.get("status") not in {"candidate", "past"}:
            raise ValueError("Invalid inventory record status")
        if not record.get("identity", {}).get("artist") or not record["identity"].get("title"):
            raise ValueError("Invalid inventory identity")
        first_seen = _timestamp(record.get("first_seen"))
        last_seen = _timestamp(record.get("last_seen"))
        if datetime.fromisoformat(first_seen) > datetime.fromisoformat(last_seen):
            raise ValueError("Invalid inventory record chronology")
        history = record.get("date_history")
        if not isinstance(history, list):
            raise ValueError("Invalid inventory date history")
        for observation_id, observation in record["observations"].items():
            validate_candidate(observation)
            if observation_id != _observation_id(observation):
                raise ValueError("Invalid observation identity")
            indexed_observations.add(observation_id)
            if state["observation_index"].get(observation_id) != record_id:
                raise ValueError("Invalid observation index")
            observation_first = _timestamp(observation.get("first_seen"))
            observation_last = _timestamp(observation.get("last_seen"))
            if datetime.fromisoformat(observation_first) > datetime.fromisoformat(observation_last):
                raise ValueError("Invalid observation chronology")
        for item in history:
            if (not isinstance(item, dict) or
                    item.get("observation_id") not in record["observations"]):
                raise ValueError("Invalid inventory date history")
            if item.get("change_type") is not None and item["change_type"] not in {
                    "initial", "dated", "date_removed", "postponed", "advanced",
                    "unchanged"}:
                raise ValueError("Invalid inventory date history")
            _timestamp(item.get("observed_at"))
            for field in ("date", "previous_date"):
                value = item.get(field)
                if value is not None:
                    try:
                        if date.fromisoformat(value).isoformat() != value:
                            raise ValueError
                    except (TypeError, ValueError) as exc:
                        raise ValueError("Invalid inventory date history") from exc
    if set(state["observation_index"].values()) - set(state["records"]):
        raise ValueError("Observation index references missing record")
    if set(state["observation_index"]) != indexed_observations:
        raise ValueError("Observation index does not match records")
    for source, run in state["source_runs"].items():
        if not isinstance(source, str) or not source or not isinstance(run, dict):
            raise ValueError("Invalid source run")
        if run.get("status") not in RUN_STATUSES:
            raise ValueError("Invalid source run status")
        _timestamp(run.get("observed_at"))
        if run.get("last_success_at") is not None:
            _timestamp(run["last_success_at"])
        for field in ("candidate_count", "research_count"):
            value = run.get(field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("Invalid source run count")
    for queue_id, item in state["research_queue"].items():
        if (not isinstance(item, dict) or item.get("id") != queue_id or
                item.get("reason") not in {
                    "possible_duplicate", "possible_authoritative_match",
                    "album_identity_or_date_incomplete"} or
                item.get("status") not in {"open", "resolved", "dismissed"} or
                not isinstance(item.get("details"), dict) or
                not isinstance(item.get("sources"), list) or
                any(not isinstance(value, str) or not value
                    for value in item["sources"]) or
                isinstance(item.get("occurrences"), bool) or
                not isinstance(item.get("occurrences"), int) or
                item["occurrences"] < 1):
            raise ValueError("Invalid research queue item")
        _timestamp(item.get("first_seen"))
        _timestamp(item.get("last_seen"))
        resolution = item.get("resolution")
        if item.get("status") in {"resolved", "dismissed"}:
            if (not isinstance(resolution, dict) or
                    not isinstance(resolution.get("type"), str) or
                    not resolution["type"].strip()):
                raise ValueError("Invalid research queue resolution")
            resolved_at = resolution.get("reviewed_at", resolution.get("resolved_at"))
            _timestamp(resolved_at)
            record_id = resolution.get("record_id")
            if (record_id is not None and record_id not in state["records"] and
                    record_id not in redirects):
                raise ValueError("Research resolution references missing record")
        elif resolution is not None:
            raise ValueError("Open research queue item cannot have a resolution")
    _group_index(state["records"])
    return state


def load_state(path):
    path = Path(path)
    if not path.exists():
        return empty_state()
    with path.open(encoding="utf-8") as handle:
        return validate_state(json.load(handle))


def save_state(path, state):
    """Atomically replace a validated state file in its destination directory."""
    validate_state(state)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp",
                                             dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2, sort_keys=True)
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

def reconcile(previous, result, observed_on):
    """Backward-compatible per-source retention helper."""
    date.fromisoformat(observed_on)
    if result["status"] not in {"complete","partial","failed"}:
        raise ValueError("Unknown discovery status")
    records = deepcopy(previous)
    for row in result["rows"]:
        key = str(uuid5(NAMESPACE_URL, row["source"] + ":" + row["source_id"]))
        old = records.get(key, {})
        record = deepcopy(old)
        record.update({"id":key,"candidate":deepcopy(row),"last_seen":observed_on,
                       "first_seen":old.get("first_seen", observed_on)})
        records[key] = record
    return records
