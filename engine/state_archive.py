"""Portable, bounded, integrity-checked runtime bundle archives.

This is a transport building block, not remote storage or publication.
"""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import argparse

from engine.checkpoint import _fsync_directory, _write
from engine.publication import _lock
from engine.runtime_bundle import verify

MAX_ARCHIVE = 25_000_000
MAX_UNCOMPRESSED = 50_000_000
MAX_FILE = 20_000_000


def archive_bytes(root, generation):
    manifest = verify(root, generation)
    root = Path(root) / generation
    names = sorted([*manifest["files"], "manifest.json"])
    buffer = BytesIO()
    total = 0
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name in names:
            data = (root / name).read_bytes()
            total += len(data)
            if len(data) > MAX_FILE or total > MAX_UNCOMPRESSED:
                raise ValueError("Runtime archive exceeds size limit")
            info = ZipInfo(generation + "/" + name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100600 << 16
            archive.writestr(info, data)
    payload = buffer.getvalue()
    if len(payload) > MAX_ARCHIVE: raise ValueError("Runtime archive exceeds size limit")
    return payload


def install_archive(payload, root, generation, expected_sha256):
    if (not isinstance(payload, bytes) or len(payload) > MAX_ARCHIVE or
            not isinstance(generation, str) or not re.fullmatch(r"[a-f0-9]{64}", generation) or
            not isinstance(expected_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_sha256) or
            sha256(payload).hexdigest() != expected_sha256):
        raise ValueError("Runtime archive checksum or identity mismatch")
    root = Path(root)
    if root.is_symlink(): raise ValueError("Runtime archive root is a symlink")
    root.mkdir(parents=True, exist_ok=True)
    with _lock(root):
        destination = root / generation
        if destination.exists() or destination.is_symlink():
            raise ValueError("Runtime archive generation already exists")
        temporary = Path(tempfile.mkdtemp(prefix=".archive-", dir=root))
        try:
            with ZipFile(BytesIO(payload)) as archive:
                infos = archive.infolist()
                if not infos or len(infos) > 64: raise ValueError("Invalid runtime archive file count")
                seen = set(); total = 0
                for info in infos:
                    path = PurePosixPath(info.filename)
                    mode = (info.external_attr >> 16) & 0o170000
                    if (path.is_absolute() or path.as_posix() != info.filename or len(path.parts) < 2 or path.parts[0] != generation or
                            any(part in {".", ".."} for part in path.parts) or "\\" in info.filename or
                            info.filename in seen or info.is_dir() or mode not in {0, 0o100000}):
                        raise ValueError("Unsafe runtime archive entry")
                    seen.add(info.filename); total += info.file_size
                    if info.file_size > MAX_FILE or total > MAX_UNCOMPRESSED:
                        raise ValueError("Runtime archive exceeds size limit")
                    target = temporary.joinpath(*path.parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    _write(target, archive.read(info))
            manifest = verify(temporary, generation)
            expected = {generation + "/" + name for name in (*manifest["files"], "manifest.json")}
            if seen != expected: raise ValueError("Unexpected runtime archive files")
            os.rename(temporary / generation, destination)
            _fsync_directory(root)
            return manifest
        finally:
            shutil.rmtree(temporary, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("pack", "install"))
    parser.add_argument("--root", required=True)
    parser.add_argument("--generation", required=True)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--sha256")
    args = parser.parse_args(argv)
    if args.operation == "pack":
        payload = archive_bytes(args.root, args.generation)
        descriptor = os.open(args.archive, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload); handle.flush(); os.fsync(handle.fileno())
        print(sha256(payload).hexdigest())
    else:
        if not args.sha256: parser.error("install requires --sha256")
        with Path(args.archive).open("rb") as handle:
            payload = handle.read(MAX_ARCHIVE + 1)
        manifest = install_archive(payload, args.root, args.generation, args.sha256)
        print(manifest["generation"])


if __name__ == "__main__": main()
