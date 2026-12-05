"""Fail a unified shadow run when any qualified source is unhealthy."""
import json
import sys
from pathlib import Path


HEALTHY_STATUSES = {"complete", "not_qualified"}


def _baseline(source):
    shadow = (source.get("audit") or {}).get("shadow") or {}
    if shadow.get("status") == "unexpected_empty":
        return {}
    announcements = shadow.get("announcements")
    if not isinstance(announcements, int):
        groups = shadow.get("groups") or {}
        values = list(groups.values()) if isinstance(groups, dict) else []
        if values and all(isinstance(value, int) for value in values):
            announcements = sum(values)
    candidates = shadow.get("candidates")
    if not isinstance(candidates, int):
        candidates = shadow.get("album_candidates")
    baseline = {}
    if source.get("adapter") == "rss" and isinstance(announcements, int) and announcements > 0:
        baseline["announcements"] = 1
    if source.get("adapter") != "rss" and isinstance(candidates, int) and candidates > 0:
        baseline["candidates"] = 1
    return baseline


def _yield_failure(source, result):
    baseline = _baseline(source)
    if not baseline or result.get("status") != "complete":
        return None
    if "announcements" in baseline:
        feeds = result.get("feeds") or []
        count = sum(item.get("announcements", 0) for item in feeds
                    if isinstance(item, dict) and
                    isinstance(item.get("announcements", 0), int))
        if count < baseline["announcements"]:
            return "unexpected_empty_announcements"
    if "candidates" in baseline and len(result.get("rows") or []) < baseline["candidates"]:
        return "unexpected_empty_candidates"
    return None


def unhealthy_sources(results, registry=None):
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
    if registry is not None:
        by_name = {source["name"]: source for source in registry}
        for name, result in results.items():
            if name in unhealthy or name not in by_name:
                continue
            failure = _yield_failure(by_name[name], result)
            if failure:
                unhealthy[name] = failure
    return unhealthy


def main(path, registry_path=None):
    results = json.loads(Path(path).read_text())
    registry = None
    if registry_path:
        registry = json.loads(Path(registry_path).read_text())["sources"]
    unhealthy = unhealthy_sources(results, registry)
    print(json.dumps({"unhealthy_sources": unhealthy}, sort_keys=True))
    return 1 if unhealthy else 0


if __name__ == "__main__":
    if len(sys.argv) not in {2, 3}:
        raise SystemExit("usage: python -m engine.shadow_health SHADOW_JSON [REGISTRY_JSON]")
    raise SystemExit(main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None))
