"""Insert or revise owner-authored candidates in the normal inventory."""
import argparse
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from engine.adapters import normalize_candidate
from engine.checkpoint import create_checkpoint, load_current
from engine.editorial import load_policy
from engine.enrichment import enrich_state
from engine.export import build_export
from engine.inventory import _observation_id, reconcile_all
from engine.publication import _lock

PROVIDER = "Electric Eye Editorial"
OWNER_URL = "https://www.electriceyerock.com/"


def _guard_existing_metadata(previous, candidate, edited_id):
    """Never promote a manual edit that silently drops unrelated evidence."""
    after = {row["id"]: row for row in candidate["releases"]}
    for old in previous["releases"]:
        if old["id"] == edited_id:
            continue
        new = after.get(old["id"])
        if new is None:
            raise ValueError("Manual edit lost an unrelated release")
        for field in ("genres", "genre_evidence", "label_assignments", "artwork"):
            encode = lambda values: {json.dumps(value, sort_keys=True, ensure_ascii=False) for value in values}
            if not encode(old.get(field) or []) <= encode(new.get(field) or []):
                raise ValueError("Manual edit lost unrelated " + field)
        for field in ("electric_eye_artist_url", "apple_music"):
            if old.get(field) and not new.get(field):
                raise ValueError("Manual edit lost unrelated " + field)


def upsert(state, entry, observed_at):
    """Return a new inventory and stable manual ID; no name-only auto-merge."""
    allowed = {"schema_version", "id", "artist", "title", "date", "release_type", "source_url", "genres", "override", "labels", "artwork", "protected_fields"}
    if not isinstance(entry, dict) or set(entry) - allowed or entry.get("schema_version") != 1:
        raise ValueError("Invalid manual release entry")
    identifier = entry.get("id") or str(uuid4())
    try:
        if str(UUID(identifier)) != identifier:
            raise ValueError
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid manual release ID") from exc
    genres = entry.get("genres", [])
    if not isinstance(genres, list) or any(not isinstance(x, str) or not x.strip() for x in genres):
        raise ValueError("Invalid manual genres")
    override = entry.get("override", "auto")
    if override not in {"auto", "include", "exclude"}:
        raise ValueError("Invalid manual editorial override")
    source_url = entry.get("source_url") or OWNER_URL
    row = normalize_candidate({"source_id": identifier, "artist": entry.get("artist"),
        "title": entry.get("title"), "date": entry.get("date"),
        "release_type": entry.get("release_type", "album"), "source_url": source_url},
        {"name": PROVIDER}, evidence_type="manual_editorial", observed_at=observed_at)
    if not row["date"]:
        raise ValueError("Manual releases require a day-precision date")
    row["manual_override"] = override
    protected = entry.get("protected_fields", ["artist", "title", "release_type"])
    if (not isinstance(protected, list) or any(not isinstance(x, str) or x not in {"artist", "title", "release_type", "date", "genres", "labels", "artwork"} for x in protected)
            or len(protected) != len(set(protected))):
        raise ValueError("Invalid protected fields")
    row["manual_protected_fields"] = sorted(protected)
    row["genre_evidence"] = [{"label": x.strip(), "scope": "album", "audited": True, "source_url": source_url} for x in genres]
    labels = entry.get("labels", [])
    if not isinstance(labels, list):
        raise ValueError("Invalid manual labels")
    row["label_assignments"] = []
    for label in labels:
        if (not isinstance(label, dict) or set(label) - {"name", "official_label_url", "catalogue_url", "catalogue_number", "imprint", "territory", "verified"}
                or not isinstance(label.get("name"), str) or not label["name"].strip()
                or not isinstance(label.get("verified", False), bool)):
            raise ValueError("Invalid manual label")
        if label.get("verified") and not entry.get("source_url"):
            raise ValueError("Verified label requires explicit evidence URL")
        row["label_assignments"].append({**{k: v for k, v in label.items() if k != "verified"},
                                         "verification_status": "verified_metadata" if label.get("verified") else "unverified"})
    artwork = entry.get("artwork", [])
    if not isinstance(artwork, list):
        raise ValueError("Invalid manual artwork")
    for item in artwork:
        if not isinstance(item, dict) or set(item) != {"url", "usage_rights"} or item["usage_rights"] not in {"link_only", "licensed", "public_domain"}:
            raise ValueError("Invalid manual artwork")
        if item["usage_rights"] != "link_only" and not entry.get("source_url"):
            raise ValueError("Reusable artwork requires explicit evidence URL")
    row["artwork"] = deepcopy(artwork)
    updated = reconcile_all(state, {PROVIDER: {"status": "complete", "rows": [row]}}, observed_at)["state"]
    record_id = updated["observation_index"][_observation_id(row)]
    return updated, identifier, record_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--entry", required=True, help="Owner-authored version-1 JSON file")
    parser.add_argument("--registry", default="data/source_registry.json")
    parser.add_argument("--policy", default="data/editorial_policy.json")
    parser.add_argument("--evidence", default="data/enrichment_evidence.json")
    parser.add_argument("--metadata-cache", required=True)
    parser.add_argument("--label-mappings", default="data/label_mappings.json")
    parser.add_argument("--genre-cache", required=True)
    parser.add_argument("--electric-eye-cache", required=True)
    parser.add_argument("--wikidata-cache", required=True)
    parser.add_argument("--apple-cache", required=True)
    args = parser.parse_args(argv)
    def read(path): return json.loads(Path(path).read_text(encoding="utf-8"))
    now = datetime.now(ZoneInfo("Europe/Paris")).isoformat(timespec="seconds")
    with _lock(Path(args.checkpoint_root)):
        current = load_current(args.checkpoint_root)
        if current is None:
            raise ValueError("Manual entry requires an existing checkpoint")
        state, manual_id, record_id = upsert(current["state"], read(args.entry), now)
        enriched = enrich_state(state, read(args.registry)["sources"], policy=load_policy(args.policy),
            evidence=read(args.evidence), metadata_cache=read(args.metadata_cache),
            label_mappings=read(args.label_mappings), genre_cache=read(args.genre_cache),
            electric_eye_cache=read(args.electric_eye_cache),
            wikidata_cache=read(args.wikidata_cache), apple_cache=read(args.apple_cache))
        export = build_export(enriched, generated_at=now)
        _guard_existing_metadata(current["export"], export, record_id)
        manifest = create_checkpoint(args.checkpoint_root, enriched, export)
    print(json.dumps({"manual_id": manual_id, "record_id": record_id, "generation": manifest["generation"]}))


if __name__ == "__main__": main()
