"""Transparent, configurable assessment with no publication side effects."""
from copy import deepcopy
import json


DEFAULT_POLICY = {
    "version": "provisional-1",
    "genres": ["rock", "metal", "punk", "pop", "jazz", "blues", "folk",
               "country", "soul", "funk", "roots"],
    "release_types": ["album", "live", "ep", "archival", "reissue",
                      "box_set", "compilation"],
    "weights": {"career": 25, "critical": 20, "scope": 20,
                "associations": 15, "label": 10, "audience": 10},
    "thresholds": {"album_assess": 60, "other_assess": 75, "review": 40},
}
GENRES = frozenset(DEFAULT_POLICY["genres"])
WEIGHTS = deepcopy(DEFAULT_POLICY["weights"])
TYPES = frozenset(DEFAULT_POLICY["release_types"])


def validate_policy(policy):
    if not isinstance(policy, dict) or set(policy) != {
            "version", "genres", "release_types", "weights", "thresholds"}:
        raise ValueError("Invalid editorial policy")
    if not isinstance(policy["version"], str) or not policy["version"].strip():
        raise ValueError("Invalid editorial policy version")
    if not isinstance(policy["genres"], list) or not policy["genres"] or any(
            not isinstance(value, str) or not value.strip() for value in policy["genres"]):
        raise ValueError("Invalid editorial genres")
    if not isinstance(policy["release_types"], list) or not policy["release_types"]:
        raise ValueError("Invalid editorial release types")
    weights = policy["weights"]
    if not isinstance(weights, dict) or not weights or any(
            not isinstance(name, str) or not name or
            isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0
            for name, value in weights.items()):
        raise ValueError("Invalid editorial weights")
    thresholds = policy["thresholds"]
    if set(thresholds) != {"album_assess", "other_assess", "review"} or any(
            isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0
            for value in thresholds.values()):
        raise ValueError("Invalid editorial thresholds")
    if not thresholds["review"] <= thresholds["album_assess"] <= sum(weights.values()):
        raise ValueError("Invalid album assessment thresholds")
    if not thresholds["review"] <= thresholds["other_assess"] <= sum(weights.values()):
        raise ValueError("Invalid non-album assessment thresholds")
    return policy


def load_policy(path):
    with open(path, encoding="utf-8") as handle:
        return validate_policy(json.load(handle))

def assess(record, evidence, *, policy=None):
    """Evidence strengths must be assigned by audited rules, not self-reported claims."""
    policy = validate_policy(deepcopy(policy or DEFAULT_POLICY))
    weights = policy["weights"]
    scores = dict.fromkeys(weights, 0)
    for item in evidence:
        category = item.get("category")
        if category not in weights or not item.get("source_url") or not item.get("audited"):
            continue
        strength = item.get("strength")
        if isinstance(strength,(int,float)) and not isinstance(strength,bool) and 0 <= strength <= 1:
            scores[category] = max(scores[category],round(weights[category]*strength))
    total = sum(scores.values())
    release_types = frozenset(policy["release_types"])
    genres = frozenset(policy["genres"])
    thresholds = policy["thresholds"]
    if record.get("override") == "exclude" or record.get("release_type") not in release_types:
        status = "excluded"
    elif record.get("override") == "include" and record.get("manual_include") is True:
        status = "high"
    elif record.get("verification") != "verified":
        status = "research"
    elif not genres.intersection(record.get("genres",[])):
        status = "research"
    elif record.get("override") == "include":
        status = "high"
    elif total >= thresholds["album_assess"] and record.get("release_type") == "album":
        status = "high"
    elif total >= thresholds["other_assess"]:
        status = "high"
    elif total >= thresholds["review"]:
        status = "review"
    else:
        status = "low"
    return {"status": status, "score": total, "breakdown": scores,
            "policy_version": policy["version"]}
