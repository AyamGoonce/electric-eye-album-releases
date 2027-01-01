"""Stage permission-cleared production assets locally; never deploy or activate."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from engine.checkpoint import _encoded
from engine.publication import _atomic_write, _lock
from engine.retention_audit import audit, enforce
from preview.build_preview import build, validate_presentation_policy
from engine.reviewed_artist_genres import validate as validate_owned_genres

ASSET = re.compile(r"releases-([0-9a-f]{64})\.json\Z")


def _read_pointer(root):
    pointer = root / "current.json"
    if not pointer.exists(): return None
    value = json.loads(pointer.read_bytes())
    match = ASSET.fullmatch(value.get("asset", ""))
    if not match or value.get("sha256") != match.group(1):
        raise ValueError("Invalid production pointer")
    raw = (root / value["asset"]).read_bytes()
    if sha256(raw).hexdigest() != value["sha256"]:
        raise ValueError("Invalid production asset checksum")
    payload = json.loads(raw)
    if (payload.get("schema_version") != 1 or payload.get("mode") != "public-production" or
            not isinstance(payload.get("releases"), list) or not payload["releases"] or
            payload.get("count") != len(payload["releases"]) or value.get("count") != payload["count"]):
        raise ValueError("Invalid production payload")
    return value


def _approvals(root):
    path = root / "approved-assets.json"
    value = json.loads(path.read_bytes()) if path.exists() else {"schema_version": 1, "assets": []}
    if (not isinstance(value, dict) or set(value) != {"schema_version", "assets"} or value["schema_version"] != 1 or
            not isinstance(value["assets"], list) or any(not isinstance(x, str) or not ASSET.fullmatch(x) for x in value["assets"]) or
            len(value["assets"]) != len(set(value["assets"]))):
        raise ValueError("Invalid production approvals")
    return value


def publish(bundle, output, policy, *, expected_current, wikidata_cache=None, electric_eye_cache=None, apple_cache=None, allow_apple_promotional=False, presentation_policy=None, owned_genres=None, label_mappings=None, every_noise_policy=None, validated_preview=None):
    """Validate, project, and atomically stage a production generation."""
    bundle, output = Path(bundle), Path(output)
    generation = (bundle / "CURRENT").read_text().strip()
    enforce(audit(bundle, generation), policy)
    preview_candidate = None
    if validated_preview is not None:
        from engine.preview_validation import check
        preview_candidate = check(bundle, validated_preview, {"wikidata": wikidata_cache,
            "apple": apple_cache, "electric_eye": electric_eye_cache, "reviewed": owned_genres})
    presentation = validate_presentation_policy({"schema_version": 1, "separate": []} if presentation_policy is None else presentation_policy)
    with _lock(output):
        previous = _read_pointer(output)
        if (previous or {}).get("asset", "absent") != expected_current:
            raise ValueError("Production pointer changed")
        approvals = _approvals(output)
        if previous and previous["asset"] not in approvals["assets"]:
            raise ValueError("Current production asset not approved")
        with TemporaryDirectory(prefix="ee-production-") as temp:
            staging = Path(temp)
            if previous:
                shutil.copyfile(output / "current.json", staging / "current.json")
                shutil.copyfile(output / previous["asset"], staging / previous["asset"])
            build(bundle, staging, apple_cache=apple_cache, wikidata_cache=wikidata_cache, label_mappings=label_mappings, electric_eye_cache=electric_eye_cache, separate=set(presentation["separate"]), reviewed_groups=presentation.get("groups", []), core_only=True, allow_apple_promotional=allow_apple_promotional, owned_genres=owned_genres, every_noise_policy=every_noise_policy)
            projected_pointer = json.loads((staging / "current.json").read_bytes())
            payload = json.loads((staging / projected_pointer["asset"]).read_bytes())
            if preview_candidate is not None:
                from engine.preview_validation import require_same_projection
                require_same_projection(payload, preview_candidate)
            payload["mode"] = "public-production"
            # CC0 core facts require no displayed credit. Keep provenance below
            # and supply the renderer contract without exposing provider names.
            payload.setdefault("attributions", [])
            payload["attribution_sources"] = [{"name": "MusicBrainz", "url": "https://musicbrainz.org/", "license": "CC0"}]
            if any(row.get("genres") for row in payload["releases"]):
                payload["attribution_sources"].append({"name": "Wikidata", "url": "https://www.wikidata.org/", "license": "CC0"})
            if any(source.get('provider')=='DBpedia' for row in payload['releases'] for source in row.get('genre_sources', [])):
                payload['attribution_sources'].append({'name':'DBpedia and Wikipedia contributors','url':'https://dbpedia.org/','license':'CC BY-SA 3.0'})
            raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
        digest = sha256(raw).hexdigest()
        asset = "releases-" + digest + ".json"
        _atomic_write(output / asset, raw, immutable=True)
        from preview.artwork_exclusions import prune
        cache_path = bundle / generation / "cache" / "release-metadata-cache.json"
        cache = json.loads(cache_path.read_bytes())
        approvals = prune(output, approvals, cache.get("cover_art_exclusions", {}))
        from engine.every_noise_schedule import prune_approvals
        if previous and (not every_noise_policy or not every_noise_policy["publication_approved"]):
            from engine.every_noise_schedule import contains_source
            if contains_source(json.loads((output / previous["asset"]).read_bytes())):
                approvals = prune_approvals(output, approvals)
        if asset not in approvals["assets"]: approvals["assets"].append(asset)
        _atomic_write(output / "approved-assets.json", _encoded(approvals))
        pointer = {"schema_version": 1, "asset": asset, "sha256": digest,
                   "count": payload["count"], "generated_at": payload["generated_at"]}
        _atomic_write(output / "current.json", _encoded(pointer))
        return pointer


def rollback(output, asset, *, expected_current, every_noise_policy=None):
    """Roll back only to a previously approved and checksum-valid asset."""
    root = Path(output)
    with _lock(root):
        current = _read_pointer(root)
        if not current or current["asset"] != expected_current:
            raise ValueError("Production pointer changed")
        if asset not in _approvals(root)["assets"] or not ASSET.fullmatch(asset or ""):
            raise ValueError("Production rollback asset not approved")
        raw = (root / asset).read_bytes()
        if sha256(raw).hexdigest() != ASSET.fullmatch(asset).group(1):
            raise ValueError("Invalid production rollback checksum")
        payload = json.loads(raw)
        if payload.get("schema_version") != 1 or payload.get("mode") != "public-production" or not isinstance(payload.get("releases"), list) or not payload["releases"] or payload.get("count") != len(payload["releases"]):
            raise ValueError("Invalid production rollback payload")
        from engine.every_noise_schedule import require_rollback_permission
        require_rollback_permission(payload, every_noise_policy)
        pointer = {"schema_version": 1, "asset": asset, "sha256": ASSET.fullmatch(asset).group(1), "count": payload["count"], "generated_at": payload["generated_at"]}
        _atomic_write(root / "current.json", _encoded(pointer))
        return pointer


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle")
    parser.add_argument("--output", required=True)
    parser.add_argument("--policy", help="path to source-retention policy")
    parser.add_argument("--policy-env", help="environment variable containing source-retention policy JSON")
    parser.add_argument("--expected-current", required=True)
    parser.add_argument("--wikidata-cache")
    parser.add_argument("--electric-eye-cache")
    parser.add_argument("--apple-cache")
    parser.add_argument("--allow-apple-promotional", action="store_true")
    parser.add_argument("--presentation-policy")
    parser.add_argument("--owned-genres", default="data/owned_artist_genres.json")
    parser.add_argument("--label-mappings", default="data/label_mappings.json")
    parser.add_argument("--validated-preview", help="exact preview snapshot and genre validation stamp")
    parser.add_argument("--rollback-asset", help="previously approved production asset")
    args = parser.parse_args(argv)
    from engine.every_noise_schedule import policy_from_env
    every_noise_policy = policy_from_env()
    if args.rollback_asset:
        if args.bundle or args.policy or args.policy_env or args.wikidata_cache or args.electric_eye_cache or args.apple_cache or args.allow_apple_promotional or args.presentation_policy or args.validated_preview:
            parser.error("rollback does not accept publication inputs")
        print(json.dumps(rollback(args.output, args.rollback_asset, expected_current=args.expected_current, every_noise_policy=every_noise_policy), sort_keys=True))
        return
    if not args.bundle:
        parser.error("--bundle is required for publication")
    if bool(args.policy) == bool(args.policy_env):
        parser.error("exactly one of --policy and --policy-env is required")
    wiki = json.loads(Path(args.wikidata_cache).read_bytes()) if args.wikidata_cache else None
    eye = json.loads(Path(args.electric_eye_cache).read_bytes()) if args.electric_eye_cache else None
    apple = json.loads(Path(args.apple_cache).read_bytes()) if args.apple_cache else None
    presentation = json.loads(Path(args.presentation_policy).read_bytes()) if args.presentation_policy else None
    owned = validate_owned_genres(json.loads(Path(args.owned_genres).read_bytes()))
    from engine.release_metadata import validate_label_mappings
    mappings = validate_label_mappings(json.loads(Path(args.label_mappings).read_bytes()))
    policy = json.loads(Path(args.policy).read_bytes()) if args.policy else json.loads(os.environ[args.policy_env])
    print(json.dumps(publish(args.bundle, args.output, policy, expected_current=args.expected_current, wikidata_cache=wiki, electric_eye_cache=eye, apple_cache=apple, allow_apple_promotional=args.allow_apple_promotional, presentation_policy=presentation, owned_genres=owned, label_mappings=mappings, every_noise_policy=every_noise_policy, validated_preview=args.validated_preview), sort_keys=True))


if __name__ == "__main__": main()
