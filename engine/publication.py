"""Prepare and atomically promote validated, immutable local publication assets.

This module does not upload or deploy anything. A hosting adapter must preserve
the same asset-before-pointer ordering and serialization guarantees.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
from zoneinfo import ZoneInfo

from engine.checkpoint import _encoded, _fsync_directory, load_current
from engine.export import validate_export


ID = re.compile(r"[0-9a-f]{64}\Z")


@contextmanager
def _lock(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".publication.lock").open("a+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _atomic_write(path, data, *, immutable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if immutable and path.exists():
        if path.read_bytes() != data:
            raise ValueError("Immutable publication asset differs: " + path.name)
        return
    fd, temporary = tempfile.mkstemp(prefix=".publication-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        _fsync_directory(path.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _upcoming(export, as_of):
    return sum(any(value >= as_of for value in (row.get("candidate_dates") or []) +
                   ([row["verified_date"]] if row.get("verified_date") else []))
               for row in export["releases"])


def _validate_public_links(export):
    for row in export["releases"]:
        if row.get("electric_eye_artist_url") and (row.get("electric_eye_artist_match") or {}).get("match_status") != "identifier_confirmed":
            raise ValueError("Publication contains an unverified Electric Eye artist link")


def verify(root, generation):
    root = Path(root)
    if not isinstance(generation, str) or not ID.fullmatch(generation):
        raise ValueError("Invalid publication generation")
    manifest = json.loads((root / "manifests" / (generation + ".json")).read_bytes())
    if (not isinstance(manifest, dict) or set(manifest) != {"schema_version", "generation", "asset", "sha256", "bytes", "export_schema", "generated_at"}
            or manifest["schema_version"] != 1 or manifest["generation"] != generation
            or manifest["sha256"] != generation or manifest["asset"] != "assets/" + generation + ".json"):
        raise ValueError("Invalid publication manifest")
    payload = (root / manifest["asset"]).read_bytes()
    if len(payload) != manifest["bytes"] or sha256(payload).hexdigest() != generation:
        raise ValueError("Publication checksum mismatch")
    export = validate_export(json.loads(payload))
    _validate_public_links(export)
    if export["schema_version"] != manifest["export_schema"] or export["generated_at"] != manifest["generated_at"]:
        raise ValueError("Publication manifest does not match export")
    return {"manifest": manifest, "export": export}


def current(root):
    path = Path(root) / "current.json"
    if not path.exists():
        return None
    pointer = json.loads(path.read_bytes())
    if not isinstance(pointer, dict) or set(pointer) != {"schema_version", "generation", "manifest"} or pointer["schema_version"] != 1:
        raise ValueError("Invalid publication pointer")
    generation = pointer["generation"]
    if not isinstance(generation, str) or not ID.fullmatch(generation) or pointer["manifest"] != "manifests/" + generation + ".json":
        raise ValueError("Invalid publication pointer")
    return verify(root, generation)


def _promote(root, generation):
    pointer = {"schema_version": 1, "generation": generation,
               "manifest": "manifests/" + generation + ".json"}
    _atomic_write(root / "current.json", _encoded(pointer))


def publish(checkpoint_root, publication_root):
    """Publish a verified checkpoint locally, retaining all prior generations."""
    root = Path(publication_root)
    with _lock(root):
        checkpoint = load_current(checkpoint_root)
        if checkpoint is None:
            raise ValueError("No valid checkpoint to publish")
        export = checkpoint["export"]
        _validate_public_links(export)
        previous = current(root)
        as_of = datetime.fromisoformat(export["generated_at"]).astimezone(ZoneInfo("Europe/Paris")).date().isoformat()
        count = _upcoming(export, as_of)
        if not count:
            raise ValueError("Publication has no upcoming dated releases")
        if previous:
            old = previous["export"]
            if datetime.fromisoformat(export["generated_at"]) < datetime.fromisoformat(old["generated_at"]):
                raise ValueError("Older export requires explicit rollback")
            missing = {row["id"] for row in old["releases"]} - {row["id"] for row in export["releases"]} - set(export["record_redirects"])
            if missing:
                raise ValueError("Publication lost stable release identities")
            old_count = _upcoming(old, as_of)
            if old_count >= 10 and count * 2 < old_count:
                raise ValueError("Unexpected upcoming inventory collapse")
        payload = _encoded(export)
        digest = sha256(payload).hexdigest()
        manifest = {"schema_version": 1, "generation": digest,
                    "asset": "assets/" + digest + ".json", "sha256": digest,
                    "bytes": len(payload), "export_schema": export["schema_version"],
                    "generated_at": export["generated_at"]}
        _atomic_write(root / manifest["asset"], payload, immutable=True)
        _atomic_write(root / "manifests" / (digest + ".json"), _encoded(manifest), immutable=True)
        verify(root, digest)
        _promote(root, digest)
        return {"generation": digest, "upcoming": count, "releases": len(export["releases"])}


def rollback(publication_root, generation):
    root = Path(publication_root)
    with _lock(root):
        verify(root, generation)
        _promote(root, generation)
        return {"generation": generation, "status": "rolled_back"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("publish", "verify", "rollback"))
    parser.add_argument("--publication-root", required=True)
    parser.add_argument("--checkpoint-root")
    parser.add_argument("--generation")
    args = parser.parse_args(argv)
    if args.operation == "publish":
        if not args.checkpoint_root:
            parser.error("publish requires --checkpoint-root")
        result = publish(args.checkpoint_root, args.publication_root)
    elif args.operation == "rollback":
        if not args.generation:
            parser.error("rollback requires --generation")
        result = rollback(args.publication_root, args.generation)
    else:
        result = verify(args.publication_root, args.generation) if args.generation else current(args.publication_root)
        if result is None:
            raise ValueError("No current publication")
        result = result["manifest"]
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
