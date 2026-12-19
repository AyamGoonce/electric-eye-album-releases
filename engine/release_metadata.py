"""Deterministic record-label and artwork enrichment.

Network retrieval is deliberately outside the six-hour build.  This module
combines source-owned fields with a reviewed, identifier-keyed cache.
"""
from copy import deepcopy
import json
from urllib.parse import urlsplit

from engine.identity import normalize


LABEL_STATUSES = frozenset({"official_source", "verified_metadata", "unverified"})
ARTWORK_RIGHTS = frozenset({"link_only", "licensed", "public_domain"})
NON_LABEL_NAMES = frozenset({"[no label]", "[unknown]"})


def _url(value):
    parsed = urlsplit(value) if isinstance(value, str) else None
    return bool(parsed and parsed.scheme in {"http", "https"} and parsed.netloc)


def validate_label_mappings(document):
    if document is None:
        return {"schema_version": 1, "labels": {}}
    if (not isinstance(document, dict) or set(document) != {"schema_version", "labels"}
            or document["schema_version"] != 1 or not isinstance(document["labels"], dict)):
        raise ValueError("Invalid label mappings")
    seen = {}
    for key, entry in document["labels"].items():
        if (not isinstance(key, str) or not key or not isinstance(entry, dict)
                or set(entry) - {"canonical_name", "aliases", "official_label_url"}
                or not isinstance(entry.get("canonical_name"), str)
                or not entry["canonical_name"].strip()
                or not isinstance(entry.get("aliases", []), list)):
            raise ValueError("Invalid label mapping entry")
        if entry.get("official_label_url") and not _url(entry["official_label_url"]):
            raise ValueError("Invalid mapped label URL")
        for value in [entry["canonical_name"], *entry.get("aliases", [])]:
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Invalid label alias")
            alias = normalize(value)
            if alias in seen and seen[alias] != entry["canonical_name"]:
                raise ValueError("Conflicting label alias")
            seen[alias] = entry["canonical_name"]
    return document


def validate_metadata_cache(document):
    if document is None:
        return {"schema_version": 1, "release_groups": {}, "wikidata": {}, "records": {}}
    required = {"schema_version", "release_groups", "wikidata", "records"}
    if (not isinstance(document, dict) or not required <= set(document) or set(document) - required - {"maintenance", "cover_art", "cover_art_maintenance", "cover_art_exclusions", "cover_art_backoff_until"}
            or document["schema_version"] != 1
            or any(not isinstance(document[field], dict) for field in required - {"schema_version"})):
        raise ValueError("Invalid release metadata cache")
    for collection in required - {"schema_version"}:
        for identifier, entry in document[collection].items():
            if not isinstance(identifier, str) or not identifier or not isinstance(entry, dict):
                raise ValueError("Invalid metadata cache entry")
            _validate_metadata_entry(entry)
    return document


def _provenance(item):
    if (not isinstance(item, dict)
            or set(item) != {"provider", "source_url", "retrieved_at"}
            or not isinstance(item["provider"], str) or not item["provider"].strip()
            or not _url(item["source_url"])
            or not isinstance(item["retrieved_at"], str) or not item["retrieved_at"].strip()):
        raise ValueError("Invalid label/artwork provenance")
    return deepcopy(item)


def _label(item):
    allowed = {"name", "imprint", "territory", "catalogue_number",
               "official_label_url", "catalogue_url", "entity_type",
               "verification_status", "provenance"}
    if (not isinstance(item, dict) or set(item) - allowed
            or item.get("entity_type") != "record_label"
            or not isinstance(item.get("name"), str) or not item["name"].strip()
            or item["name"].strip().casefold() in NON_LABEL_NAMES
            or item.get("verification_status") not in LABEL_STATUSES):
        raise ValueError("Invalid record label assignment")
    for field in ("imprint", "territory", "catalogue_number"):
        if item.get(field) is not None and (not isinstance(item[field], str) or not item[field].strip()):
            raise ValueError("Invalid record label assignment")
    for field in ("official_label_url", "catalogue_url"):
        if item.get(field) is not None and not _url(item[field]):
            raise ValueError("Invalid record label URL")
    provenance = item.get("provenance")
    if not isinstance(provenance, list) or not provenance:
        raise ValueError("Record label provenance is required")
    result = deepcopy(item)
    result["provenance"] = [_provenance(value) for value in provenance]
    return result


def _artwork(item):
    if (not isinstance(item, dict)
            or set(item) != {"url", "usage_rights", "provenance"}
            or not _url(item.get("url"))
            or item.get("usage_rights") not in ARTWORK_RIGHTS
            or not isinstance(item.get("provenance"), list)
            or not item["provenance"]):
        raise ValueError("Invalid artwork metadata")
    result = deepcopy(item)
    result["provenance"] = [_provenance(value) for value in item["provenance"]]
    return result


def _validate_metadata_entry(entry):
    if set(entry) - {"labels", "artwork"}:
        raise ValueError("Invalid metadata cache fields")
    if not isinstance(entry.get("labels", []), list) or not isinstance(entry.get("artwork", []), list):
        raise ValueError("Invalid metadata cache collections")
    for item in entry.get("labels", []):
        _label(item)
    for item in entry.get("artwork", []):
        _artwork(item)


def _canonicalize(item, mappings):
    aliases = {}
    for entry in mappings["labels"].values():
        for value in [entry["canonical_name"], *entry.get("aliases", [])]:
            aliases[normalize(value)] = entry
    result = _label(item)
    mapped = aliases.get(normalize(result["name"]))
    if mapped:
        result["name"] = mapped["canonical_name"]
        if not result.get("official_label_url") and mapped.get("official_label_url"):
            result["official_label_url"] = mapped["official_label_url"]
    return result


def _official_assignment(source, observation):
    identity = source.get("label_identity")
    if (identity is None and source.get("kind") == "label" and
            (source.get("audit") or {}).get("permission_confirmed") is True):
        identity = {"name": source["name"],
                    "official_label_url": source.get("url"),
                    "catalogue_url": source.get("url")}
    if not identity:
        return None
    return {
        "name": identity["name"],
        "imprint": identity.get("imprint"),
        "territory": observation.get("territory") or "unknown",
        "catalogue_number": observation.get("catalogue_number"),
        "official_label_url": identity.get("official_label_url") or source.get("url"),
        "catalogue_url": observation.get("label_catalogue_url") or identity.get("catalogue_url"),
        "entity_type": "record_label",
        "verification_status": "official_source",
        "provenance": [{
            "provider": source["name"],
            "source_url": observation["source_url"],
            "retrieved_at": observation["last_seen"],
        }],
    }


def _source_assignment(item, observation):
    if not isinstance(item, dict):
        raise ValueError("Invalid source record label assignment")
    value = deepcopy(item)
    value.setdefault("entity_type", "record_label")
    value.setdefault("verification_status", "unverified")
    value.setdefault("provenance", [{
        "provider": observation["provider"],
        "source_url": observation["source_url"],
        "retrieved_at": observation["last_seen"],
    }])
    return value


def _source_artwork(item, observation):
    if isinstance(item, str):
        item = {"url": item, "usage_rights": "link_only"}
    if not isinstance(item, dict):
        raise ValueError("Invalid source artwork")
    value = deepcopy(item)
    value.setdefault("usage_rights", "link_only")
    value.setdefault("provenance", [{
        "provider": observation["provider"],
        "source_url": observation["source_url"],
        "retrieved_at": observation["last_seen"],
    }])
    return value


def _cache_entries(record_id, record, cache):
    entries = []
    group_id = record["identity"].get("release_group_id")
    if group_id and group_id in cache["release_groups"]:
        entries.append(cache["release_groups"][group_id])
    if record_id in cache["records"]:
        entries.append(cache["records"][record_id])
    wikidata_ids = {row["source_id"] for row in record["observations"].values()
                    if row.get("provider") == "Wikidata"}
    entries.extend(cache["wikidata"][value] for value in sorted(wikidata_ids)
                   if value in cache["wikidata"])
    return entries


def _merge_provenance(left, right):
    values = {(item["provider"], item["source_url"], item["retrieved_at"]): item
              for item in [*left, *right]}
    return [values[key] for key in sorted(values)]


def enrich_release_metadata(state, registry, *, metadata_cache=None, label_mappings=None):
    """Attach source and cached label/artwork facts without affecting selection."""
    cache = validate_metadata_cache(metadata_cache)
    mappings = validate_label_mappings(label_mappings)
    sources = {source["name"]: source for source in registry}
    result = deepcopy(state)
    for record_id, record in result["records"].items():
        labels, artwork = [], []
        locks = {}
        for field, key in (("labels", "label_assignments"), ("artwork", "artwork")):
            locked = [row for row in record["observations"].values()
                      if row.get("provider") == "Electric Eye Editorial"
                      and row.get("evidence_type") == "manual_editorial"
                      and field in row.get("manual_protected_fields", [])]
            if locked:
                values = {json.dumps(sorted(row.get(key) or [], key=lambda x: json.dumps(x, sort_keys=True)), sort_keys=True) for row in locked}
                if len(values) != 1:
                    raise ValueError("Conflicting protected manual " + field)
                locks[field] = locked
        for observation in record["observations"].values():
            source = sources.get(observation["provider"], {})
            official = _official_assignment(source, observation)
            if official and "labels" not in locks:
                labels.append(official)
            if "labels" not in locks or observation in locks["labels"]:
                for item in observation.get("label_assignments") or []:
                    labels.append(_source_assignment(item, observation))
            if "artwork" not in locks or observation in locks["artwork"]:
                for item in observation.get("artwork") or []:
                    artwork.append(_source_artwork(item, observation))
        for entry in _cache_entries(record_id, record, cache):
            if "labels" not in locks: labels.extend(entry.get("labels", []))
            if "artwork" not in locks: artwork.extend(entry.get("artwork", []))

        normalized_labels = []
        seen_labels = {}
        for item in labels:
            value = _canonicalize(item, mappings)
            key = tuple(value.get(field) or "" for field in (
                "name", "imprint", "territory", "catalogue_number",
                "official_label_url", "catalogue_url"))
            if key not in seen_labels:
                seen_labels[key] = value
                normalized_labels.append(value)
            else:
                existing = seen_labels[key]
                existing["provenance"] = _merge_provenance(existing["provenance"], value["provenance"])
                rank = {"unverified": 0, "verified_metadata": 1, "official_source": 2}
                if rank[value["verification_status"]] > rank[existing["verification_status"]]:
                    existing["verification_status"] = value["verification_status"]
        normalized_artwork = []
        seen_artwork = {}
        for item in artwork:
            value = _artwork(item)
            if value["url"] not in seen_artwork:
                seen_artwork[value["url"]] = value
                normalized_artwork.append(value)
            else:
                existing = seen_artwork[value["url"]]
                existing["provenance"] = _merge_provenance(existing["provenance"], value["provenance"])
                if existing["usage_rights"] != value["usage_rights"]:
                    existing["usage_rights"] = "link_only"
        record["release_metadata"] = {
            "label_assignments": sorted(normalized_labels, key=lambda value: (
                value["name"].casefold(), value.get("territory") or "",
                value.get("catalogue_number") or "")),
            "artwork": sorted(normalized_artwork, key=lambda value: value["url"]),
        }
    return result
