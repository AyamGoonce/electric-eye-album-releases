"""Apply reviewed evidence and source hints without inferring verification."""
from copy import deepcopy

from engine.editorial import validate_policy
from engine.inventory import validate_state
from engine.pipeline import evaluate, research_reasons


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


def _validate_evidence(document):
    if document is None:
        return {}
    if not isinstance(document, dict):
        raise ValueError("Invalid enrichment evidence")
    allowed = {"dates", "styles", "editorial", "override"}
    for record_id, entry in document.items():
        if not isinstance(record_id, str) or not isinstance(entry, dict) or not set(entry) <= allowed:
            raise ValueError("Invalid enrichment evidence entry")
        for field in ("dates", "styles", "editorial"):
            if field in entry and not isinstance(entry[field], list):
                raise ValueError("Invalid enrichment evidence list")
        if entry.get("override") not in {None, "include", "exclude"}:
            raise ValueError("Invalid editorial override")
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


def enrich_state(state, registry, *, evidence=None, policy):
    """Return a copy enriched from explicit evidence plus nonbinding source hints."""
    validate_state(state)
    validate_policy(policy)
    evidence = _validate_evidence(evidence)
    by_name = {source["name"]: source for source in registry}
    result = deepcopy(state)
    for record_id, record in result["records"].items():
        reviewed = _reviewed_for(record_id, result, evidence)
        styles = deepcopy(reviewed.get("styles") or [])
        for observation in record["observations"].values():
            source = by_name.get(observation["provider"], {})
            for label in SOURCE_GENRE_HINTS.get(source.get("genre"), ()):
                styles.append({
                    "label": label,
                    "scope": "source",
                    "audited": False,
                    "source_url": observation["source_url"],
                })
        candidate = deepcopy(record["identity"])
        if reviewed.get("override"):
            candidate["override"] = reviewed["override"]
        assessed = evaluate(candidate,
                            dates=deepcopy(reviewed.get("dates") or []),
                            styles=styles,
                            editorial=deepcopy(reviewed.get("editorial") or []),
                            policy=policy)
        record["enrichment"] = {
            "verification": assessed["verification"],
            "verified_date": assessed["verified_date"],
            "genres": assessed["genres"],
            "genre_hints": assessed["genre_hints"],
            "unknown_styles": assessed["unknown_styles"],
            "research_reasons": research_reasons(assessed),
        }
        record["editorial_assessment"] = assessed["editorial_assessment"]
    validate_state(result)
    return result
