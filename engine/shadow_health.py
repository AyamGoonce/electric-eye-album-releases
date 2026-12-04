"""Fail a unified shadow run when any qualified source is unhealthy."""
import json
import sys
from pathlib import Path


HEALTHY_STATUSES = {"complete", "not_qualified"}


def unhealthy_sources(results):
    if not isinstance(results, dict):
        raise ValueError("Shadow result must be an object")
    unhealthy = {}
    for name, result in results.items():
        if not isinstance(result, dict):
            unhealthy[name] = "invalid_result"
            continue
        status = result.get("status")
        if status not in HEALTHY_STATUSES:
            unhealthy[name] = status or "missing_status"
    return unhealthy


def main(path):
    results = json.loads(Path(path).read_text())
    unhealthy = unhealthy_sources(results)
    print(json.dumps({"unhealthy_sources": unhealthy}, sort_keys=True))
    return 1 if unhealthy else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m engine.shadow_health SHADOW_JSON")
    raise SystemExit(main(sys.argv[1]))
