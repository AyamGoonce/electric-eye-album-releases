"""Apply reviewed evidence and source hints without inferring verification."""
from copy import deepcopy
from datetime import date
from urllib.parse import urlsplit

from engine.editorial import validate_policy
from engine.inventory import validate_state
from engine.pipeline import evaluate, research_reasons
from engine.release_metadata import enrich_release_metadata
from engine.genre_cache import styles_for, validate_cache
from engine.electric_eye import match as match_electric_eye


SOURCE_GENRE_HINTS = {
    "rock": ("rock",),
    "metal": ("metal",),
    "punk": ("punk",),
    "pop": ("pop",),
    "jazz": ("jazz",),
    "blues": ("blues",),
    "folk": ("folk",),
    "country": ("country",),
    "roots": ("roots",),
    "soul_funk": ("soul", "funk"),
}


def _source_url(value):
    parsed = urlsplit(value) if isinstance(value, str) else None
    return bool(parsed and parsed.scheme in {"http", "https"} and parsed.netloc)


def _validate_evidence(document, state, policy):
    if document is None:
        return {}
    if not isinstance(document, dict):
        raise ValueError("Invalid enrichment evidence")
    allowed = {"dates", "styles", "editorial", "override"}
    known_ids = set(state["records"]) | set(state.get("record_redirects", {}))
    for record_id, entry in document.items():
        if not isinstance(record_id, str) or not isinstance(entry, dict) or not set(entry) <= allowed:
            raise ValueError("Invalid enrichment evidence entry")
        if record_id not in known_ids:
            raise ValueError("Enrichment evidence references unknown record")
        for field in ("dates", "styles", "editorial"):
            if field in entry and not isinstance(entry[field], list):
                raise ValueError("Invalid enrichment evidence list")
        if entry.get("override") not in {None, "include", "exclude"}:
            raise ValueError("Invalid editorial override")
        for item in entry.get("dates") or []:
            if not isinstance(item, dict) or set(item) != {
                    "kind", "date", "origin_id", "source_url", "territory",
                    "authority"}:
                raise ValueError("Invalid reviewed date evidence")
            try:
                valid_date = date.fromisoformat(item["date"]).isoformat() == item["date"]
            except (TypeError, ValueError):
                valid_date = False
            if (item["kind"] != "official_release" or not valid_date or
                    not isinstance(item["origin_id"], str) or not item["origin_id"].strip() or
                    not _source_url(item["source_url"]) or
                    not isinstance(item["territory"], str) or not item["territory"].strip() or
                    item["authority"] not in {"primary", "editorial"}):
                raise ValueError("Invalid reviewed date evidence")
        for item in entry.get("styles") or []:
            if (not isinstance(item, dict) or set(item) != {
                    "label", "scope", "audited", "source_url"} or
                    not isinstance(item["label"], str) or not item["label"].strip() or
                    item["scope"] not in {"album", "artist"} or
                    item["audited"] is not True or not _source_url(item["source_url"])):
                raise ValueError("Invalid reviewed style evidence")
        for item in entry.get("editorial") or []:
            strength = item.get("strength") if isinstance(item, dict) else None
            if (not isinstance(item, dict) or set(item) != {
                    "category", "strength", "audited", "source_url"} or
                    item["category"] not in policy["weights"] or
                    isinstance(strength, bool) or not isinstance(strength, (int, float)) or
                    not 0 <= strength <= 1 or item["audited"] is not True or
                    not _source_url(item["source_url"])):
                raise ValueError("Invalid reviewed editorial evidence")
    return document


def _reviewed_for(record_id, state, evidence):
    keys = [record_id] + sorted(
        alias for alias, target in state.get("record_redirects", {}).items()
        if target == record_id
    )
    merged = {"dates": [], "styles": [], "editorial": []}
    overrides = set()
    for key in keys:
        entry = evidence.get(key) or {}
        for field in ("dates", "styles", "editorial"):
            merged[field].extend(deepcopy(entry.get(field) or []))
        if entry.get("override"):
            overrides.add(entry["override"])
    if len(overrides) > 1:
        raise ValueError("Conflicting editorial overrides across record redirects")
    if overrides:
        merged["override"] = next(iter(overrides))
    return merged


def _source_date_evidence(observation, source):
    if not observation.get("date"):
        return None
    configured = source.get("date_evidence") or {}
    if source.get("kind") == "label":
        configured = {"kind": "official_release", "authority": "primary",
                      **configured}
    if configured.get("kind") != "official_release" or configured.get(
            "authority") not in {"primary", "editorial"}:
        return None
    return {
        "kind": "official_release",
        "date": observation["date"],
        "origin_id": configured.get("origin_id") or observation["provider"],
        "source_url": observation["source_url"],
        "territory": configured.get("territory") or observation["territory"],
        "authority": configured["authority"],
    }


def _source_style_evidence(observation):
    styles = []
    for item in observation.get("genre_evidence") or []:
        if (not isinstance(item, dict) or set(item) != {
                "label", "scope", "audited", "source_url"} or
                not isinstance(item["label"], str) or not item["label"].strip() or
                item["scope"] not in {"album", "artist"} or
                item["audited"] is not True or not _source_url(item["source_url"])):
            raise ValueError("Invalid source genre evidence")
        styles.append(deepcopy(item))
    return styles


def enrich_state(state, registry, *, evidence=None, policy, metadata_cache=None,
                 label_mappings=None, genre_cache=None, electric_eye_cache=None,
                 wikidata_cache=None, apple_cache=None):
    """Return a copy enriched from explicit evidence plus nonbinding source hints."""
    validate_state(state)
    validate_policy(policy)
    evidence = _validate_evidence(evidence, state, policy)
    genre_cache = validate_cache(genre_cache or {"schema_version": 1, "release_groups": {}, "artists": {}})
    by_name = {source["name"]: source for source in registry}
    result = deepcopy(state)
    for record_id, record in result["records"].items():
        reviewed = _reviewed_for(record_id, result, evidence)
        manual_overrides = {row.get("manual_override") for row in record["observations"].values()
                            if row.get("provider") == "Electric Eye Editorial" and row.get("evidence_type") == "manual_editorial"
                            and row.get("manual_override") in {"include", "exclude"}}
        if reviewed.get("override"):
            manual_overrides.add(reviewed["override"])
        if len(manual_overrides) > 1:
            raise ValueError("Conflicting editorial overrides")
        if manual_overrides:
            reviewed["override"] = next(iter(manual_overrides))
        genre_locks = [row for row in record["observations"].values()
                       if row.get("provider") == "Electric Eye Editorial"
                       and row.get("evidence_type") == "manual_editorial"
                       and "genres" in row.get("manual_protected_fields", [])]
        if genre_locks:
            genre_sets = {tuple(sorted(item["label"].strip().casefold()
                                      for item in _source_style_evidence(row))) for row in genre_locks}
            if len(genre_sets) != 1:
                raise ValueError("Conflicting protected manual genres")
        styles = deepcopy(reviewed.get("styles") or [])
        styles.extend(styles_for(record, genre_cache))
        from engine.wikidata_evidence import artist_styles
        artist_ids = record["identity"].get("artist_ids") or []
        previous = record.get("enrichment") or {}
        if wikidata_cache is None and previous.get("wikidata_artist_ids") == artist_ids:
            styles.extend(deepcopy(previous.get("wikidata_styles") or []))
        else:
            styles.extend(artist_styles(artist_ids, wikidata_cache, record["identity"].get("artist")))
        electric_eye = match_electric_eye(record, electric_eye_cache, wikidata_cache) if electric_eye_cache is not None else None
        if electric_eye:
            for item in deepcopy(electric_eye["evidence"]):
                if electric_eye["match_status"] == "provisional_name":
                    item.update(scope="source", audited=False)
                styles.append(item)
        dates = deepcopy(reviewed.get("dates") or [])
        for observation in record["observations"].values():
            source = by_name.get(observation["provider"], {})
            date_evidence = _source_date_evidence(observation, source)
            if date_evidence:
                dates.append(date_evidence)
            styles.extend(_source_style_evidence(observation))
            hints = observation.get("genre_hints") or []
            hint_url = observation.get("genre_hint_source_url") or observation["source_url"]
            if not isinstance(hints, list) or not _source_url(hint_url) or any(not isinstance(label, str) or not label.strip() for label in hints):
                raise ValueError("Invalid source genre hints")
            for label in hints:
                styles.append({"label": label, "scope": "source", "audited": False, "source_url": hint_url})
            for label in SOURCE_GENRE_HINTS.get(source.get("genre"), ()):
                styles.append({
                    "label": label,
                    "scope": "source",
                    "audited": False,
                    "source_url": observation["source_url"],
                })
        if genre_locks:
            # Keep all underlying observations and caches intact. Only the
            # editorially selected view is replaced; an empty list is an
            # intentional lock to blank and removing the lock restores it.
            styles = []
            for row in genre_locks:
                styles.extend(_source_style_evidence(row))
        candidate = deepcopy(record["identity"])
        if reviewed.get("override"):
            candidate["override"] = reviewed["override"]
        candidate["manual_include"] = any(row.get("provider") == "Electric Eye Editorial" and row.get("evidence_type") == "manual_editorial" and row.get("manual_override") == "include" for row in record["observations"].values())
        assessed = evaluate(candidate,
                            dates=dates,
                            styles=styles,
                            editorial=deepcopy(reviewed.get("editorial") or []),
                            policy=policy)
        classifications = [{"label": item["label"], "scope": item["scope"],
                            "status": ("strongly_supported" if item["source_url"].startswith(("https://musicbrainz.org/", "https://www.wikidata.org/entity/")) else "confirmed"),
                            "source_url": item["source_url"]}
                           for item in styles if item.get("scope") in {"album", "artist"} and item.get("audited") is True]
        if not genre_locks and electric_eye and electric_eye["match_status"] == "provisional_name":
            classifications.extend({"label": item["label"], "scope": "artist", "status": "provisional", "source_url": item["source_url"]} for item in electric_eye["evidence"])
        # Attribution/share-alike handling is not yet available in the public
        # projection. Preserve Wikipedia as provisional research only, never
        # promote it into publishable genre buckets automatically.
        from engine.wikipedia_genre import artist_evidence as wikipedia_evidence
        if not genre_locks:
            classifications.extend({"label": item["label"], "scope": "artist", "status": "provisional", "source_url": item["source_url"]}
                                   for item in wikipedia_evidence(artist_ids, wikidata_cache))
        from engine.itunes_genre import artist_evidence as itunes_evidence
        if not genre_locks:
            classifications.extend(itunes_evidence(artist_ids, apple_cache, wikidata_cache))
        for observation in record["observations"].values():
            if not genre_locks and observation.get("genre_hint_scope") == "album":
                classifications.extend({"label": label, "scope": "album", "status": "provisional", "source_url": observation.get("genre_hint_source_url") or observation["source_url"]} for label in observation.get("genre_hints") or [])
        record["enrichment"] = {
            "verification": assessed["verification"],
            "verified_date": assessed["verified_date"],
            "genres": assessed["genres"],
            "genre_hints": assessed["genre_hints"],
            "unknown_styles": assessed["unknown_styles"],
            "research_reasons": research_reasons(assessed),
            "date_evidence": dates,
            "genre_evidence": [item for item in styles if item.get("scope") in {"album", "artist"}],
            "electric_eye_artist_url": electric_eye["artist_url"] if electric_eye else None,
            "electric_eye_artist_match": electric_eye,
            "genre_classifications": classifications,
            "wikidata_artist_ids": deepcopy(artist_ids),
            "wikidata_styles": [deepcopy(item) for item in styles
                                if item.get("scope") == "artist" and
                                item.get("source_url", "").startswith("https://www.wikidata.org/entity/")],
            "apple_music": deepcopy(previous.get("apple_music")),
        }
        record["editorial_assessment"] = assessed["editorial_assessment"]
    result = enrich_release_metadata(result, registry,
                                     metadata_cache=metadata_cache,
                                     label_mappings=label_mappings)
    from engine.apple_evidence import valid_stored_match, verified_match
    from engine.export import _release
    for record in result["records"].values():
        row = _release(record, result["source_runs"])
        existing = record["enrichment"].get("apple_music")
        if apple_cache is not None:
            found = verified_match(row, apple_cache, wikidata_cache)
            record["enrichment"]["apple_music"] = found or (existing if valid_stored_match(row, existing) else None)
        elif not valid_stored_match(row, existing):
            record["enrichment"]["apple_music"] = None
    validate_state(result)
    return result
