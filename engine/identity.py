"""Conservative cross-source identity matching. Ambiguity is not a match."""
import unicodedata

def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())

def match_release(candidate, records):
    """Return (status, ids). Never use release date as a permanent identity."""
    group = candidate.get("release_group_id")
    if group:
        exact = [r["id"] for r in records if r.get("release_group_id") == group]
        if exact:
            return ("match" if len(exact)==1 else "ambiguous", exact)
    matches = []
    for r in records:
        if group and r.get("release_group_id") and group != r["release_group_id"]:
            continue
        if not candidate.get("artist_ids") or candidate["artist_ids"] != r.get("artist_ids"):
            continue
        if normalize(candidate["title"]) != normalize(r["title"]):
            continue
        if candidate.get("release_type") != r.get("release_type"):
            continue
        if candidate.get("edition","original") != r.get("edition","original"):
            continue
        matches.append(r["id"])
    # A title/artist match without a shared authoritative group ID is review-only:
    # artists can release multiple distinct self-titled albums.
    return ("review" if matches else "unresolved", matches)
