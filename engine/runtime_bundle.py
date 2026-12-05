"""Immutable, checksummed backend state bundles for isolated backup and restore."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile

from engine.checkpoint import FILES, _atomic_pointer, _encoded, _fsync_directory, _write, load_current, verify_checkpoint
from engine.enrichment_queue import validate as validate_queue
from engine.genre_cache import validate_cache as validate_genre_cache
from engine.publication import ID, _lock
from engine.release_metadata import validate_metadata_cache

AUXILIARY = {"genre-cache.json": validate_genre_cache,
             "genre-queue.json": validate_queue,
             "release-metadata-cache.json": validate_metadata_cache,
             "electric-eye-cache.json": None}


def _validate_aux(name, payload):
    value = json.loads(payload)
    validator = AUXILIARY[name]
    if validator:
        validator(value)
    elif not isinstance(value, dict) or value.get("schema_version") != 1 or not isinstance(value.get("artists"), list):
        raise ValueError("Invalid Electric Eye cache")


def verify(root, generation):
    root = Path(root)
    if not isinstance(generation, str) or not ID.fullmatch(generation):
        raise ValueError("Invalid runtime bundle generation")
    path = root / generation
    manifest = json.loads((path / "manifest.json").read_bytes())
    if not isinstance(manifest, dict) or set(manifest) != {"schema_version", "generation", "checkpoint_generation", "files"} or manifest["schema_version"] != 1 or manifest["generation"] != generation:
        raise ValueError("Invalid runtime bundle manifest")
    checkpoint_generation = manifest["checkpoint_generation"]
    if not isinstance(checkpoint_generation, str) or not checkpoint_generation or "/" in checkpoint_generation or checkpoint_generation in {".", ".."}:
        raise ValueError("Invalid bundled checkpoint generation")
    checkpoint_files = ["checkpoint/" + checkpoint_generation + "/" + name for name in (*FILES, "manifest.json")]
    expected_names = set(checkpoint_files) | {"cache/" + name for name in AUXILIARY}
    if not isinstance(manifest["files"], dict) or set(manifest["files"]) != expected_names:
        raise ValueError("Invalid runtime bundle file set")
    descriptor = {"checkpoint_generation": checkpoint_generation, "files": manifest["files"]}
    if sha256(_encoded(descriptor)).hexdigest() != generation:
        raise ValueError("Invalid runtime bundle identity")
    for name in sorted(expected_names):
        payload = (path / name).read_bytes()
        metadata = manifest["files"][name]
        if not isinstance(metadata, dict) or set(metadata) != {"sha256", "bytes"} or len(payload) != metadata["bytes"] or sha256(payload).hexdigest() != metadata["sha256"]:
            raise ValueError("Runtime bundle checksum mismatch: " + name)
        if name.startswith("cache/"):
            _validate_aux(name.split("/", 1)[1], payload)
    verify_checkpoint(path / "checkpoint" / checkpoint_generation)
    return manifest


def capture(root, checkpoint_root, auxiliary):
    root = Path(root)
    if set(auxiliary) != set(AUXILIARY):
        raise ValueError("All runtime cache paths are required")
    with _lock(root):
        checkpoint = load_current(checkpoint_root)
        if checkpoint is None:
            raise ValueError("Missing checkpoint")
        cp_generation = checkpoint["generation"]
        files = {"checkpoint/" + cp_generation + "/" + name: (checkpoint["path"] / name).read_bytes() for name in (*FILES, "manifest.json")}
        for name, path in auxiliary.items():
            payload = Path(path).read_bytes()
            _validate_aux(name, payload)
            files["cache/" + name] = payload
        file_meta = {name: {"sha256": sha256(payload).hexdigest(), "bytes": len(payload)} for name, payload in sorted(files.items())}
        descriptor = {"checkpoint_generation": cp_generation, "files": file_meta}
        generation = sha256(_encoded(descriptor)).hexdigest()
        manifest = {"schema_version": 1, "generation": generation, **descriptor}
        destination = root / generation
        if destination.exists():
            verify(root, generation)
        else:
            temporary = Path(tempfile.mkdtemp(prefix=".bundle-", dir=root))
            try:
                for name, payload in files.items():
                    path = temporary / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    _write(path, payload)
                _write(temporary / "manifest.json", _encoded(manifest))
                for directory in (temporary / "cache", temporary / "checkpoint" / cp_generation, temporary / "checkpoint", temporary):
                    _fsync_directory(directory)
                os.replace(temporary, destination)
                _fsync_directory(root)
            finally:
                if temporary.exists():
                    shutil.rmtree(temporary)
        verify(root, generation)
        _atomic_pointer(root, generation)
        return manifest


def restore(root, generation, destination):
    """Restore into a new directory, without overwriting existing state."""
    root, destination = Path(root), Path(destination)
    manifest = verify(root, generation)
    if destination.exists() or destination.is_symlink():
        raise ValueError("Restore destination already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".restore-", dir=destination.parent))
    try:
        for name in manifest["files"]:
            path = temporary / name
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = (root / generation / name).read_bytes()
            expected = manifest["files"][name]
            if len(payload) != expected["bytes"] or sha256(payload).hexdigest() != expected["sha256"]:
                raise ValueError("Runtime bundle changed during restore")
            _write(path, payload)
        _atomic_pointer(temporary / "checkpoint", manifest["checkpoint_generation"])
        load_current(temporary / "checkpoint")
        for directory in (temporary / "cache", temporary / "checkpoint" / manifest["checkpoint_generation"], temporary / "checkpoint", temporary):
            _fsync_directory(directory)
        if destination.exists() or destination.is_symlink():
            raise ValueError("Restore destination already exists")
        os.rename(temporary, destination)
        _fsync_directory(destination.parent)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return {"generation": generation, "checkpoint_generation": manifest["checkpoint_generation"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("capture", "verify", "restore"))
    parser.add_argument("--bundle-root", required=True)
    parser.add_argument("--checkpoint-root")
    parser.add_argument("--genre-cache", default="data/genre_cache.json")
    parser.add_argument("--genre-queue")
    parser.add_argument("--release-metadata-cache", default="data/release_metadata_cache.json")
    parser.add_argument("--electric-eye-cache", default="data/electric_eye_cache.json")
    parser.add_argument("--generation")
    parser.add_argument("--destination")
    args = parser.parse_args(argv)
    if args.operation == "capture":
        if not args.checkpoint_root or not args.genre_queue:
            parser.error("capture requires --checkpoint-root and --genre-queue")
        result = capture(args.bundle_root, args.checkpoint_root, {"genre-cache.json": args.genre_cache, "genre-queue.json": args.genre_queue, "release-metadata-cache.json": args.release_metadata_cache, "electric-eye-cache.json": args.electric_eye_cache})
    else:
        if not args.generation:
            parser.error("verify and restore require --generation")
        if args.operation == "verify":
            result = verify(args.bundle_root, args.generation)
        else:
            if not args.destination:
                parser.error("restore requires --destination")
            result = restore(args.bundle_root, args.generation, args.destination)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
