"""Export only open core metadata to the isolated public preview.

No provider-tag redistribution, link-only artwork embedding, restricted source
records, provisional artist links, or raw research/caches.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo


def build(bundle, output):
    bundle = Path(bundle)
    generation = (bundle / "CURRENT").read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{64}", generation):
        raise ValueError("Invalid bundle generation")
    base = bundle / generation
    manifest = json.loads((base / "manifest.json").read_text())
    if manifest["generation"] != generation:
        raise ValueError("Bundle generation mismatch")
    for path, meta in manifest["files"].items():
        file = (base / path).resolve()
        if not file.is_relative_to(base.resolve()):
            raise ValueError("Unsafe bundle path")
        content = file.read_bytes()
        if len(content) != meta["bytes"] or hashlib.sha256(content).hexdigest() != meta["sha256"]:
            raise ValueError("Bundle checksum mismatch: " + path)
    export_path = "checkpoint/" + manifest["checkpoint_generation"] + "/export.json"
    if export_path not in manifest["files"]:
        raise ValueError("Export is not covered by manifest")
    export = json.loads((base / export_path).read_text())
    if export["schema_version"] != 6 or export["counts"]["releases"] != len(export["releases"]):
        raise ValueError("Unexpected export schema or count")
    ids = [r["id"] for r in export["releases"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate release IDs")
    today = dt.datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
    rows = []
    for r in export["releases"]:
        if r["release_type"] != "album" or r["status"] not in ("candidate", "confirmed"):
            continue
        if not r["release_group_id"]:
            continue
        observations = [e for e in r["evidence"]
                        if e["provider"] == "ListenBrainz fresh releases"
                        and e["evidence_type"] == "open_metadata"
                        and e["source_id"] == r["release_group_id"]
                        and e["date_precision"] == "day" and e["date"]]
        dates = {dt.date.fromisoformat(e["date"]).isoformat() for e in observations}
        if len(dates) != 1:
            continue
        date = dates.pop()
        if date < today or not r["artist"].strip() or not r["title"].strip():
            continue
        labels = sorted({a["name"] for a in r["label_assignments"]
                         if a["verification_status"] == "verified_metadata"
                         and a["entity_type"] == "record_label"
                         and a["provenance"]
                         and all(p["provider"] == "MusicBrainz" for p in a["provenance"])})
        rows.append({"id": r["id"], "artist": r["artist"], "title": r["title"],
                     "date": date, "genres": [], "labels": [{"name": n} for n in labels],
                     "source": "MusicBrainz via ListenBrainz", "source_url":
                         "https://musicbrainz.org/release-group/" + r["release_group_id"],
                     "date_verified": False})
    rows.sort(key=lambda r: (r["date"], r["artist"].casefold(), r["title"].casefold(), r["id"]))
    if not rows:
        raise ValueError("Refusing empty preview publication")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    pointer = output / "current.json"
    if pointer.exists():
        previous = json.loads(pointer.read_text())
        if len(rows) < previous["count"] * 0.6:
            raise ValueError("Preview inventory collapse; review before publishing")
        if export["generated_at"] < previous["generated_at"]:
            raise ValueError("Older checkpoint cannot replace preview")
    payload = {"schema_version": 1, "mode": "public-test", "generated_at": export["generated_at"],
               "count": len(rows), "backend_count": len(export["releases"]),
               "attribution": "MusicBrainz core metadata (CC0), via ListenBrainz",
               "releases": rows}
    encoded = (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    digest = hashlib.sha256(encoded).hexdigest()
    asset = "releases-" + digest + ".json"
    path = output / asset
    if path.exists() and path.read_bytes() != encoded:
        raise ValueError("Immutable asset conflict")
    path.write_bytes(encoded)
    next_pointer = output / "current.tmp"
    next_pointer.write_text(json.dumps({"schema_version": 1, "asset": asset, "sha256": digest,
                                        "count": len(rows), "generated_at": export["generated_at"]},
                                       indent=2) + "\n")
    next_pointer.replace(pointer)
    print(f"Preview: {len(rows)} open-metadata upcoming candidates, {sum(bool(r['labels']) for r in rows)} labeled")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    build(args.bundle, args.output)
