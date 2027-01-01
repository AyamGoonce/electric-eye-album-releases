"""Attest the exact verified enrichment inputs consumed by a public preview.

Only digests and aggregate diagnostics leave the workflow; no private inventory
or source responses are copied to the public branch. The stamp is committed
with the preview pointer, its immutable asset and all enrichment caches.
"""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo
from engine.metadata_refresh import _atomic_json
from engine.runtime_bundle import verify

ASSET = re.compile(r"releases-([a-f0-9]{64})\.json\Z")
SHA = re.compile(r"[a-f0-9]{64}\Z")
INPUTS = {"wikidata", "apple", "electric_eye", "reviewed"}
FIELDS = {"evaluated_candidates", "unclassified_candidates",
          "without_exact_core_identity", "fresh_candidates_still_unclassified"}


def canonical(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def snapshot(bundle):
    bundle = Path(bundle)
    generation = (bundle / "CURRENT").read_text().strip()
    if not SHA.fullmatch(generation):
        raise ValueError("Invalid runtime generation")
    manifest = verify(bundle, generation)
    relative = "checkpoint/" + manifest["checkpoint_generation"] + "/export.json"
    if relative not in manifest["files"]:
        raise ValueError("Runtime export is not verified")
    return {"export_sha256": sha256((bundle / generation / relative).read_bytes()).hexdigest(),
            "generation_sha256": sha256(generation.encode()).hexdigest()}


def asset(root):
    root = Path(root)
    pointer = json.loads((root / "current.json").read_bytes())
    match = ASSET.fullmatch(pointer.get("asset", ""))
    if not match or pointer.get("sha256") != match.group(1):
        raise ValueError("Invalid validation preview pointer")
    raw = (root / pointer["asset"]).read_bytes()
    if sha256(raw).hexdigest() != pointer["sha256"]:
        raise ValueError("Immutable validation preview digest mismatch")
    payload = json.loads(raw)
    if (payload.get("mode") != "public-test" or payload.get("schema_version") != 1
            or payload.get("generated_at") != pointer.get("generated_at")
            or not isinstance(payload.get("releases"), list) or not payload["releases"]
            or payload.get("count") != len(payload["releases"]) or payload["count"] != pointer.get("count")
            or len({r["id"] for r in payload["releases"]}) != payload["count"]):
        raise ValueError("Invalid validation preview asset")
    return pointer, payload


def diagnostics(value):
    if (not isinstance(value, dict) or set(value) != FIELDS
            or any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in value.values())
            or value["unclassified_candidates"] > value["evaluated_candidates"]
            or any(value[k] > value["unclassified_candidates"] for k in FIELDS - {"evaluated_candidates", "unclassified_candidates"})):
        raise ValueError("Invalid prepublication maintenance audit")
    return value


def input_digests(inputs):
    if set(inputs) != INPUTS or any(not isinstance(value, dict) for value in inputs.values()):
        raise ValueError("Missing validation enrichment input")
    return {key: canonical(value) for key, value in inputs.items()}


def stamp(bundle, preview, inputs, report):
    pointer, _ = asset(preview)
    return {"schema_version": 1, **snapshot(bundle),
            "asset_sha256": pointer["sha256"], "input_digests": input_digests(inputs),
            "maintenance": diagnostics(report["prepublication_genre_audit"])}


def check(bundle, preview, inputs):
    """Fail before any production asset changes if preview and inputs differ."""
    value = json.loads((Path(preview) / "genre-validation.json").read_bytes())
    if (not isinstance(value, dict) or set(value) != {"schema_version", "export_sha256", "generation_sha256", "asset_sha256", "input_digests", "maintenance"}
            or value["schema_version"] != 1 or not SHA.fullmatch(value.get("asset_sha256", ""))
            or not SHA.fullmatch(value.get("export_sha256", "")) or not SHA.fullmatch(value.get("generation_sha256", ""))):
        raise ValueError("Invalid prepublication validation stamp")
    diagnostics(value["maintenance"])
    pointer, payload = asset(preview)
    if (pointer["sha256"] != value["asset_sha256"]
            or any(value[key] != digest for key, digest in snapshot(bundle).items())
            or value["input_digests"] != input_digests(inputs)):
        raise ValueError("Production enrichment inputs lack a matching validated preview")
    return payload


def require_same_projection(projected, preview, *, today=None):
    """Permit legitimate expiration, not new/changed unchecked genre rows."""
    today = today or datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
    def by_id(payload):
        rows = [r for r in payload["releases"] if r["date"] >= today]
        fields = ("artist", "title", "date", "genres", "genre_scope", "genre_status")
        return {r["id"]: tuple(r.get(key) for key in fields) for r in rows}
    if by_id(projected) != by_id(preview):
        raise ValueError("Production genre/identity differs from validated preview")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", required=True)
    p.add_argument("--preview", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--report", required=True)
    for name in sorted(INPUTS):
        p.add_argument("--" + name.replace("_", "-"), required=True)
    a = p.parse_args(argv)
    inputs = {name: json.loads(Path(getattr(a, name)).read_bytes()) for name in INPUTS}
    value = stamp(a.bundle, a.preview, inputs, json.loads(Path(a.report).read_bytes()))
    _atomic_json(Path(a.output), value)


if __name__ == "__main__":
    main()
