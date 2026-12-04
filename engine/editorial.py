"""Transparent provisional editorial policy. No global publication quota."""
GENRES = frozenset({"rock","metal","punk","pop","jazz","blues","folk","country","soul","funk","roots"})
WEIGHTS = {"career":25,"critical":20,"scope":20,"associations":15,"label":10,"audience":10}
TYPES = frozenset({"album","live","ep","archival","reissue","box_set","compilation"})

def assess(record, evidence):
    """Evidence strengths must be assigned by audited rules, not self-reported claims."""
    scores = dict.fromkeys(WEIGHTS,0)
    for item in evidence:
        category = item.get("category")
        if category not in WEIGHTS or not item.get("source_url") or not item.get("audited"):
            continue
        strength = item.get("strength")
        if isinstance(strength,(int,float)) and not isinstance(strength,bool) and 0 <= strength <= 1:
            scores[category] = max(scores[category],round(WEIGHTS[category]*strength))
    total = sum(scores.values())
    if record.get("override") == "exclude" or record.get("release_type") not in TYPES:
        status = "excluded"
    elif record.get("verification") != "verified":
        status = "research"
    elif not GENRES.intersection(record.get("genres",[])):
        status = "research"
    elif record.get("override") == "include":
        status = "selected"
    elif total >= 60 and record.get("release_type") == "album":
        status = "selected"
    elif total >= 75:
        status = "selected"
    elif total >= 40:
        status = "review"
    else:
        status = "unselected"
    return {"status":status,"score":total,"breakdown":scores,"policy_version":"provisional-1"}
