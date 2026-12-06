"""Content-addressed backend checkpoints with a verifiable current pointer."""
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile

from engine.export import build_export, validate_export
from engine.inventory import validate_state


FILES = ("inventory.json", "export.json", "releases.jsonl")


def _encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) +
            "\n").encode("utf-8")


def _write(path, payload):
    with path.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())


def _fsync_directory(path):
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _atomic_pointer(root, generation):
    descriptor, temporary = tempfile.mkstemp(prefix="CURRENT.", suffix=".tmp",
                                             dir=root)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(generation + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, root / "CURRENT")
        _fsync_directory(root)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def create_checkpoint(root, state, export):
    """Create an immutable generation, then atomically advance CURRENT."""
    validate_state(state)
    validate_export(export)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    inventory_bytes = _encoded(state)
    export_bytes = _encoded(export)
    jsonl_bytes = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
        for row in export["releases"]
    ).encode("utf-8")
    content = {
        "inventory.json": inventory_bytes,
        "export.json": export_bytes,
        "releases.jsonl": jsonl_bytes,
    }
    digest = sha256(inventory_bytes + export_bytes + jsonl_bytes).hexdigest()
    stamp = export["generated_at"].replace(":", "").replace("+", "_")
    generation = stamp + "-" + digest[:12]
    if "/" in generation or generation in {"", ".", ".."}:
        raise ValueError("Invalid checkpoint generation")
    destination = root / generation
    temporary = Path(tempfile.mkdtemp(prefix=".checkpoint-", dir=root))
    try:
        for name, payload in content.items():
            _write(temporary / name, payload)
        manifest = {
            "schema_version": 1,
            "generation": generation,
            "created_at": export["generated_at"],
            "files": {name: {"sha256": sha256(payload).hexdigest(),
                             "bytes": len(payload)}
                      for name, payload in sorted(content.items())},
        }
        _write(temporary / "manifest.json", _encoded(manifest))
        if destination.exists():
            shutil.rmtree(temporary)
            verify_checkpoint(destination)
        else:
            os.replace(temporary, destination)
            _fsync_directory(root)
        _atomic_pointer(root, generation)
        return manifest
    except BaseException:
        if temporary.exists():
            shutil.rmtree(temporary)
        raise


def verify_checkpoint(path):
    path = Path(path)
    with (path / "manifest.json").open(encoding="utf-8") as handle:
        manifest = json.load(handle)
    if manifest.get("schema_version") != 1 or manifest.get("generation") != path.name:
        raise ValueError("Invalid checkpoint manifest")
    if set(manifest.get("files", {})) != set(FILES):
        raise ValueError("Invalid checkpoint file set")
    for name in FILES:
        payload = (path / name).read_bytes()
        expected = manifest["files"][name]
        if len(payload) != expected.get("bytes") or sha256(payload).hexdigest() != expected.get("sha256"):
            raise ValueError("Checkpoint integrity failure: " + name)
    with (path / "inventory.json").open(encoding="utf-8") as handle:
        state = validate_state(json.load(handle))
    with (path / "export.json").open(encoding="utf-8") as handle:
        export = validate_export(json.load(handle))
    expected_export = build_export(state, generated_at=export["generated_at"])
    if export["schema_version"] < 7:
        expected_export["schema_version"] = export["schema_version"]
        for row in expected_export["releases"]:
            row.pop("apple_music")
    if export["schema_version"] in {4, 5}:
        expected_export["schema_version"] = export["schema_version"]
        for row in expected_export["releases"]:
            row.pop("electric_eye_artist_url")
            row.pop("electric_eye_artist_match")
            row.pop("genre_classifications")
    if export["schema_version"] == 4:
        expected_export["diagnostics"].pop("genre_coverage")
        for row in expected_export["releases"]:
            row.pop("genre_evidence")
    if export != expected_export:
        raise ValueError("Checkpoint export does not match inventory")
    rows = []
    with (path / "releases.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    if rows != export["releases"]:
        raise ValueError("Checkpoint JSONL does not match export")
    return manifest


def load_current(root):
    root = Path(root)
    pointer = root / "CURRENT"
    if not pointer.exists():
        return None
    generation = pointer.read_text(encoding="utf-8").strip()
    if not generation or "/" in generation or generation in {".", ".."}:
        raise ValueError("Invalid checkpoint pointer")
    path = root / generation
    verify_checkpoint(path)
    with (path / "inventory.json").open(encoding="utf-8") as handle:
        state = json.load(handle)
    with (path / "export.json").open(encoding="utf-8") as handle:
        export = json.load(handle)
    return {"generation": generation, "path": path, "state": state,
            "export": export}


def recover_latest(root, *, repair_pointer=False):
    """Find the newest valid generation, optionally repairing CURRENT.

    Recovery never deletes or rewrites a generation. Invalid and partial
    generations are skipped; callers must opt in before CURRENT changes.
    """
    root = Path(root)
    if not root.exists():
        return None
    valid = []
    for path in root.iterdir():
        if not path.is_dir() or path.name.startswith(".checkpoint-"):
            continue
        try:
            manifest = verify_checkpoint(path)
            created = datetime.fromisoformat(manifest["created_at"])
            if created.tzinfo is None:
                raise ValueError("Checkpoint created_at must be timezone-aware")
            valid.append((created, path.name, path, manifest))
        except (OSError, ValueError, json.JSONDecodeError, KeyError, TypeError):
            continue
    if not valid:
        return None
    _, generation, path, manifest = max(valid, key=lambda item: (item[0], item[1]))
    if repair_pointer:
        _atomic_pointer(root, generation)
    with (path / "inventory.json").open(encoding="utf-8") as handle:
        state = json.load(handle)
    with (path / "export.json").open(encoding="utf-8") as handle:
        export = json.load(handle)
    return {"generation": generation, "path": path, "manifest": manifest,
            "state": state, "export": export}
