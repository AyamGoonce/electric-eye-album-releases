"""Merge validated preview evidence into restored runtime state offline."""
import argparse
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path

from engine.metadata_refresh import _atomic_json
from engine.runtime_bundle import validate_apple_cache, validate_wikidata_cache


def merge(base, incoming, kind):
    if kind == "apple":
        validator = validate_apple_cache
        collections = ("records", "artists", "failures", "wikidata_artists", "direct_attempts")
    elif kind == "wikidata":
        validator = validate_wikidata_cache
        collections = ("artists",)
    else:
        raise ValueError("Unknown evidence cache")
    validator(base)
    validator(incoming)
    if (set(base) | set(incoming)) - ({"schema_version"} | set(collections)):
        raise ValueError("Unknown cache field")
    result = deepcopy(base)
    for collection in collections:
        target = result.setdefault(collection, {})
        for key, candidate in incoming.get(collection, {}).items():
            old = target.get(key)
            if old is None:
                target[key] = deepcopy(candidate)
                continue
            previous_time = datetime.fromisoformat(old["checked_at"])
            incoming_time = datetime.fromisoformat(candidate["checked_at"])
            if incoming_time == previous_time and candidate != old:
                raise ValueError("Conflicting cache evidence with equal timestamps")
            if kind == "apple" and collection == "records" and old.get("identity") == candidate.get("identity"):
                old_verified = (old.get("result") or {}).get("status") == "verified"
                new_verified = (candidate.get("result") or {}).get("status") == "verified"
                if old_verified != new_verified:
                    if new_verified:
                        target[key] = deepcopy(candidate)
                    continue
            if incoming_time > previous_time:
                target[key] = deepcopy(candidate)
    validator(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("apple", "wikidata"))
    parser.add_argument("--base", required=True)
    parser.add_argument("--incoming", required=True)
    args = parser.parse_args()
    base = json.loads(Path(args.base).read_text())
    incoming = json.loads(Path(args.incoming).read_text())
    _atomic_json(Path(args.base), merge(base, incoming, args.kind))


if __name__ == "__main__":
    main()
