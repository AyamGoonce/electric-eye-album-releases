"""Explicit, compare-and-swap rollback of an isolated preview generation."""
import argparse
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
import re

from engine.publication import _atomic_write
from engine.checkpoint import _encoded


ASSET = re.compile(r"releases-([0-9a-f]{64})\.json\Z")


def rollback(root, asset, expected_current, *, every_noise_policy=None):
    root = Path(root)
    match = ASSET.fullmatch(asset) if isinstance(asset, str) else None
    if not match or not ASSET.fullmatch(expected_current or ""):
        raise ValueError("Invalid preview asset name")
    try:
        approvals = json.loads((root / "approved-assets.json").read_text())
    except (OSError, ValueError) as exc:
        raise ValueError("Missing preview rollback approvals") from exc
    if (not isinstance(approvals, dict) or set(approvals) != {"schema_version", "assets"} or approvals["schema_version"] != 1 or
            not isinstance(approvals["assets"], list) or any(not isinstance(x, str) or not ASSET.fullmatch(x) for x in approvals["assets"]) or
            len(set(approvals["assets"])) != len(approvals["assets"])):
        raise ValueError("Invalid preview rollback approvals")
    if asset not in approvals["assets"]:
        raise ValueError("Preview rollback asset is not approved")
    pointer = json.loads((root / "current.json").read_text())
    if pointer.get("asset") != expected_current:
        raise ValueError("Preview changed since the rollback was requested")
    current_match = ASSET.fullmatch(expected_current)
    current_bytes = (root / expected_current).read_bytes()
    if pointer.get("sha256") != current_match.group(1) or sha256(current_bytes).hexdigest() != current_match.group(1):
        raise ValueError("Current preview checksum mismatch")
    raw = (root / asset).read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != match.group(1):
        raise ValueError("Rollback asset checksum mismatch")
    payload = json.loads(raw)
    rows = payload.get("releases")
    timestamp = datetime.fromisoformat(payload.get("generated_at", ""))
    if (payload.get("schema_version") != 1 or payload.get("mode") != "public-test" or
            not isinstance(rows, list) or not rows or payload.get("count") != len(rows) or
            timestamp.tzinfo is None or payload.get("attribution")):
        raise ValueError("Invalid rollback payload")
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] or row["id"] in ids or row.get("source") or row.get("source_url"):
            raise ValueError("Unsafe or duplicate rollback release")
        if not all(isinstance(row.get(field), str) and row[field].strip() for field in ("artist", "title", "date")):
            raise ValueError("Incomplete rollback release")
        date.fromisoformat(row["date"])
        ids.add(row["id"])
    from engine.every_noise_schedule import require_rollback_permission
    require_rollback_permission(payload, every_noise_policy)
    next_pointer = {"schema_version": 1, "asset": asset, "sha256": digest,
                    "count": len(rows), "generated_at": payload["generated_at"]}
    _atomic_write(root / "current.json", _encoded(next_pointer))
    return next_pointer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--asset", required=True)
    parser.add_argument("--expected-current", required=True)
    args = parser.parse_args()
    from engine.every_noise_schedule import policy_from_env
    print(json.dumps(rollback(args.root, args.asset, args.expected_current, every_noise_policy=policy_from_env()), sort_keys=True))


if __name__ == "__main__":
    main()
