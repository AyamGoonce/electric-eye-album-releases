"""Measure discovery and assessment separately; never infer coverage from a green run."""
from collections import Counter

def summarize(records, source_results):
    genres = Counter()
    high_assessment = Counter()
    unknown = 0
    for row in records:
        families = set(row.get("genres") or [])
        if not families:
            unknown += 1
        genres.update(families)
        if row.get("assessment") == "high":
            high_assessment.update(families)
    sources = {}
    for name, result in source_results.items():
        rows = result.get("rows", [])
        sources[name] = {"status": result["status"], "candidates": len(rows),
                         "error": result.get("error")}
    return {"records":len(records), "unknown_genre":unknown,
            "discovered_by_genre":dict(sorted(genres.items())),
            "high_assessment_by_genre":dict(sorted(high_assessment.items())),
            "sources":sources}
