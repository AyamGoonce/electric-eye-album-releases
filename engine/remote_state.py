"""Private remote state promotion with guarded pointers and immutable assets.

Transport methods must implement private(), pointer(), create(), download(),
advance() and delete(); the GitHub implementation is in github_state.py.
No remote operation is allowed without explicit source-retention consent.
"""
from hashlib import sha256
import re
from uuid import uuid4

from engine.state_archive import archive_bytes, install_archive

HEX = re.compile(r"[0-9a-f]{64}\Z")


def _validate_record(record):
    if (not isinstance(record, dict) or set(record) != {"generation", "sha256", "release_id", "asset_id"}
            or not isinstance(record["generation"], str) or not HEX.fullmatch(record["generation"])
            or not isinstance(record["sha256"], str) or not HEX.fullmatch(record["sha256"])
            or any(not isinstance(record[x], int) or isinstance(record[x], bool) or record[x] < 1 for x in ("release_id", "asset_id"))):
        raise ValueError("Invalid remote state record")
    return record


def _validate_pointer(pointer):
    if not isinstance(pointer, dict) or set(pointer) != {"schema_version", "revision", "generations"} or pointer["schema_version"] != 1 or not isinstance(pointer.get("revision"), str) or not re.fullmatch(r"[a-f0-9]{32}", pointer["revision"]) or not isinstance(pointer["generations"], list) or not 1 <= len(pointer["generations"]) <= 3:
        raise ValueError("Invalid remote state pointer")
    for record in pointer["generations"]: _validate_record(record)
    if len({r["release_id"] for r in pointer["generations"]}) != len(pointer["generations"]):
        raise ValueError("Duplicate remote generations")
    return pointer


def _private(remote, consent):
    if consent is not True:
        raise ValueError("Explicit source-retention permission is required")
    if remote.private() is not True:
        raise ValueError("Remote repository is not verified private")


def publish(remote, root, generation, *, consent, expected_version, retention_policy=None):
    """Upload, download and verify before CAS promotion; preserve two backups."""
    _private(remote, consent)
    from engine.retention_audit import audit, enforce
    enforce(audit(root, generation), retention_policy)
    previous, version = remote.pointer()
    if version != expected_version:
        raise ValueError("Stale remote state pointer")
    if previous is not None: _validate_pointer(previous)
    payload = archive_bytes(root, generation)
    digest = sha256(payload).hexdigest()
    # Each upload has a fresh immutable remote identity, even when bytes repeat.
    record = _validate_record(remote.create(generation, digest, payload))
    if record["generation"] != generation or record["sha256"] != digest:
        raise ValueError("Remote upload identity mismatch")
    downloaded = remote.download(record)
    if len(downloaded) != len(payload) or sha256(downloaded).hexdigest() != digest:
        raise ValueError("Remote upload verification failed")
    # Verify both archive checksums and the inner bundle in a fresh directory.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ee-remote-verify-") as temporary:
        install_archive(downloaded, temporary, generation, digest)
    keep = [record] + ((previous or {}).get("generations") or [])
    next_pointer = {"schema_version": 1, "revision": uuid4().hex, "generations": keep[:3]}
    _private(remote, consent)
    remote.advance(next_pointer, expected_version=version)
    # Only generations displaced from the prior pointer can be collected.
    # Concurrent successful writers cannot reintroduce these IDs: rollback
    # can select only generations still in the pointer, and new uploads use
    # unique release IDs. Stale writers fail the pointer CAS.
    failures = []
    for old in keep[3:]:
        try:
            _private(remote, consent)
            remote.delete(old)
        except Exception as exc:
            failures.append(type(exc).__name__)
    return {"generation": generation, "sha256": digest, "retained": len(next_pointer["generations"]), "prune_failures": failures}


def recover(remote, destination, *, consent, generation=None):
    _private(remote, consent)
    pointer, _ = remote.pointer()
    _validate_pointer(pointer)
    matches = [r for r in pointer["generations"] if generation is None or r["generation"] == generation]
    if not matches:
        raise ValueError("Requested remote generation is not retained")
    record = matches[0]
    payload = remote.download(record)
    return install_archive(payload, destination, record["generation"], record["sha256"])


def rollback(remote, generation, *, consent, expected_version):
    _private(remote, consent)
    pointer, version = remote.pointer()
    _validate_pointer(pointer)
    if version != expected_version: raise ValueError("Stale remote state pointer")
    matches = [r for r in pointer["generations"] if r["generation"] == generation]
    if not matches: raise ValueError("Requested remote generation is not retained")
    chosen = matches[0]
    payload = remote.download(chosen)
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ee-remote-rollback-") as temporary:
        install_archive(payload, temporary, chosen["generation"], chosen["sha256"])
    updated = {"schema_version": 1, "revision": uuid4().hex, "generations": [chosen] + [r for r in pointer["generations"] if r is not chosen]}
    _private(remote, consent)
    remote.advance(updated, expected_version=version)
    return {"generation": generation, "status": "rolled_back"}
