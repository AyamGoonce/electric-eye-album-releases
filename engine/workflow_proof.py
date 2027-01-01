"""Digest-only receipts between scheduled private refresh, preview and publication.

No private runtime files, provider payloads, or secrets are placed in artifacts.
The downloaded receipt is authenticated by the GitHub run-specific artifact
transport, then compared with the trusted workflow_run event context.
"""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from engine.metadata_refresh import _atomic_json

HEX40 = re.compile(r"[a-f0-9]{40}\Z")
HEX64 = re.compile(r"[a-f0-9]{64}\Z")
REPOSITORY = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+\Z")
UPSTREAM = {
    "refresh": ("Private core-only incremental rehearsal", "schedule"),
    "preview": ("Publish core-only isolated preview", "workflow_run"),
}


def validate(receipt, kind):
    fields = {"schema_version", "kind", "repository", "run_id", "run_attempt", "head_sha", "generation"}
    if kind == "preview":
        fields |= {"commit_sha", "stamp_sha256"}
    if (kind not in UPSTREAM or not isinstance(receipt, dict) or set(receipt) != fields
            or receipt["schema_version"] != 1 or receipt["kind"] != kind
            or not REPOSITORY.fullmatch(receipt.get("repository", ""))
            or any(isinstance(receipt[k], bool) or not isinstance(receipt[k], int) or receipt[k] < 1
                   for k in ("run_id", "run_attempt"))
            or not HEX40.fullmatch(receipt.get("head_sha", ""))
            or not HEX64.fullmatch(receipt.get("generation", ""))):
        raise ValueError("Invalid publication workflow receipt")
    if kind == "preview" and (not HEX40.fullmatch(receipt.get("commit_sha", ""))
                              or not HEX64.fullmatch(receipt.get("stamp_sha256", ""))):
        raise ValueError("Invalid preview commit receipt")
    return receipt


def verify_event(receipt, event, repository, kind, *, now=None):
    """Require the exact trusted, successful automatic upstream run attempt."""
    validate(receipt, kind)
    upstream = event.get("workflow_run") or {}
    name, trigger = UPSTREAM[kind]
    if (event.get("action") != "completed" or upstream.get("name") != name
            or upstream.get("status") != "completed" or upstream.get("conclusion") != "success"
            or upstream.get("event") != trigger or upstream.get("head_branch") != "main"
            or (upstream.get("head_repository") or {}).get("full_name") != repository
            or (event.get("repository") or {}).get("full_name") != repository
            or (receipt["repository"], receipt["run_id"], receipt["run_attempt"], receipt["head_sha"])
               != (repository, upstream.get("id"), upstream.get("run_attempt"), upstream.get("head_sha"))):
        raise ValueError("Receipt does not match the authorized completed upstream workflow")
    now = now or datetime.now(timezone.utc)
    finished = datetime.fromisoformat(upstream["updated_at"].replace("Z", "+00:00"))
    if finished.tzinfo is None or not timedelta(0) <= now - finished <= timedelta(hours=6):
        raise ValueError("Upstream workflow receipt is stale")
    return receipt


def make(kind, generation, environment, commit=None, stamp=None):
    allowed_event = "schedule" if kind == "refresh" else "workflow_run"
    if environment.get("GITHUB_EVENT_NAME") != allowed_event or environment.get("GITHUB_REF") != "refs/heads/main":
        raise ValueError("Receipt can only originate in the authorized automatic default-branch workflow")
    value = {"schema_version": 1, "kind": kind, "repository": environment["GITHUB_REPOSITORY"],
             "run_id": int(environment["GITHUB_RUN_ID"]), "run_attempt": int(environment["GITHUB_RUN_ATTEMPT"]),
             "head_sha": environment["GITHUB_SHA"], "generation": generation}
    if kind == "preview":
        value.update(commit_sha=commit, stamp_sha256=sha256(Path(stamp).read_bytes()).hexdigest())
    return validate(value, kind)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    write = sub.add_parser("write")
    write.add_argument("--kind", choices=UPSTREAM, required=True)
    write.add_argument("--generation", required=True)
    write.add_argument("--commit")
    write.add_argument("--stamp")
    write.add_argument("--output", required=True)
    check = sub.add_parser("verify")
    check.add_argument("--kind", choices=UPSTREAM, required=True)
    check.add_argument("--receipt", required=True)
    a = p.parse_args(argv)
    if a.action == "write":
        _atomic_json(Path(a.output), make(a.kind, a.generation, os.environ, a.commit, a.stamp))
    else:
        if os.environ.get("GITHUB_EVENT_NAME") != "workflow_run":
            raise ValueError("Receipt verification requires a workflow_run event")
        receipt = json.loads(Path(a.receipt).read_bytes())
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
        print(json.dumps(verify_event(receipt, event, os.environ["GITHUB_REPOSITORY"], a.kind), sort_keys=True))


if __name__ == "__main__":
    main()
