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
import sys
from urllib.parse import urlsplit, quote
from zoneinfo import ZoneInfo

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.apple_evidence import valid_stored_match, verified_artist, verified_match
from engine.genres import STYLE_MAP, normalize as normalize_genre
from engine.genre_cache import VARIOUS_ARTISTS
from engine.identity import normalize as normalize_identity
from engine.release_metadata import validate_label_mappings
from engine.runtime_bundle import verify as verify_bundle
from engine.wikidata_evidence import artist_styles
from engine.electric_eye import match as match_electric_eye, match_distinctive
from engine.reviewed_artist_genres import styles as owned_artist_styles, validate as validate_owned_genres


def _safe_url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        return value if (parsed.scheme == "https" and parsed.hostname and
                         parsed.username is None and parsed.password is None and
                         parsed.port in (None, 443)) else None
    except ValueError:
        return None


def public_metadata(release, apple_cache=None, wikidata_cache=None, label_mappings=None, electric_eye_cache=None, owned_genres=None, core_cover=None, every_noise=None):
    """Project only independently cleared metadata; never expose provenance."""
    labels = {}
    # These are the label's own release announcements, not retailer or
    # distributor attributions. Never infer a label from a genre or provider
    # name alone, and require the approved official source host.
    for evidence in release.get("evidence", []):
        url = _safe_url(evidence.get("source_url"))
        if (evidence.get("provider") == "Pure Noise" and evidence.get("evidence_type") == "official_announcement" and
                url and urlsplit(url).hostname == "www.purenoise.net"):
            labels["Pure Noise Records"] = {"name": "Pure Noise Records", "url": "https://www.purenoise.net/"}
    for item in release.get("label_assignments", []):
        if (item.get("verification_status") != "verified_metadata" or
                item.get("entity_type") != "record_label" or not item.get("provenance") or
                not all(p.get("provider") in {"MusicBrainz", "Electric Eye Editorial"} for p in item["provenance"])):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        labels.setdefault(name, {"name": name})
        url = _safe_url(item.get("official_label_url"))
        if not url and label_mappings:
            for mapping in label_mappings["labels"].values():
                names = [mapping["canonical_name"], *mapping.get("aliases", [])]
                if normalize_identity(name) in {normalize_identity(n) for n in names}:
                    url = _safe_url(mapping.get("official_label_url"))
                    break
        if url:
            labels[name]["url"] = url
    artwork_item = next((item for item in release.get("artwork", [])
                         if item.get("usage_rights") in {"licensed", "public_domain"}
                         and _safe_url(item.get("url"))), None)
    artwork = _safe_url(artwork_item.get("url")) if artwork_item else None
    artwork_provenance = next((p.get("provider") for p in (artwork_item or {}).get("provenance", [])
                               if isinstance(p.get("provider"), str) and p["provider"].strip()), None)
    artwork_usage = artwork_item.get("usage_rights") if artwork_item else None
    artwork_release_id = artwork_release_group_id = artwork_rights_status = artwork_usage_basis = None
    manual_artwork_lock = any(item.get("provider") == "Electric Eye Editorial" and
                              item.get("evidence_type") == "manual_editorial" and
                              "artwork" in item.get("manual_protected_fields", [])
                              for item in release.get("evidence", []))
    if core_cover and not artwork and not manual_artwork_lock:
        artwork = core_cover["url"]
        artwork_provenance = "Cover Art Archive"
        artwork_usage = "cover_art_archive_editorial"
        artwork_release_id = core_cover["release_id"]
        artwork_release_group_id = release.get("release_group_id")
        artwork_rights_status = core_cover["rights_status"]
        artwork_usage_basis = core_cover["usage_basis"]
    match = release.get("electric_eye_artist_match") or {}
    artist_url = _safe_url(release.get("electric_eye_artist_url"))
    if electric_eye_cache is not None:
        candidate = match_electric_eye({"identity": release}, electric_eye_cache, wikidata_cache)
        if not (candidate and candidate.get("match_status") == "identifier_confirmed" and candidate.get("artist_url")):
            candidate = match_distinctive({"identity": release}, electric_eye_cache, wikidata_cache)
        if candidate and candidate.get("match_status") in {"identifier_confirmed", "distinctive_name_confirmed"} and candidate.get("artist_url"):
            match, artist_url = candidate, _safe_url(candidate["artist_url"])
    if (match.get("match_status") not in {"identifier_confirmed", "distinctive_name_confirmed"} or not artist_url or
            urlsplit(artist_url).hostname != "archive.electriceyerock.com"):
        artist_url = None
    album_url = None
    ids = release.get("artist_ids") or []
    artwork_alternatives = []
    apple = verified_match(release, apple_cache, wikidata_cache)
    if not apple and valid_stored_match(release, release.get("apple_music")):
        apple = release["apple_music"]
    if apple:
        album_url = apple["album_url"]
        if not artist_url:
            artist_url = apple["artist_url"]
        if apple["artwork_url"] and not manual_artwork_lock and artwork and artwork != apple["artwork_url"]:
            artwork_alternatives.append({"url": apple["artwork_url"], "provenance": apple["artwork_provenance"], "usage": apple["artwork_usage"]})
        if apple["artwork_url"] and not manual_artwork_lock and not artwork:
            artwork = apple["artwork_url"]
            artwork_provenance = apple["artwork_provenance"]
            artwork_usage = apple["artwork_usage"]
    if not artist_url:
        artist_url = verified_artist(release, apple_cache, wikidata_cache)
    genres = set()
    manual_urls = {item.get("source_url") for item in release.get("evidence", [])
                   if item.get("provider") == "Electric Eye Editorial" and item.get("evidence_type") == "manual_editorial"}
    album_genres = set()
    manual_genre_lock = any(item.get("provider") == "Electric Eye Editorial" and
                            item.get("evidence_type") == "manual_editorial" and
                            "genres" in item.get("manual_protected_fields", [])
                            for item in release.get("evidence", []))
    wikipedia_evidence = []
    every_noise_sources = []
    if not manual_genre_lock:
        from engine.wikipedia_genre import factual_artist_evidence, factual_album_evidence
        artist_evidence = factual_artist_evidence(release, wikidata_cache, apple_cache)
        album_evidence = factual_album_evidence(release, wikidata_cache, apple_cache)
        wikipedia_evidence = [*artist_evidence, *album_evidence]
        for item in artist_evidence:
            genres.update(STYLE_MAP.get(normalize_genre(item["label"]), set()))
        for item in album_evidence:
            album_genres.update(STYLE_MAP.get(normalize_genre(item["label"]), set()))
        for item in [*artist_styles(ids, wikidata_cache, release.get("artist")), *owned_artist_styles(release, owned_genres)]:
            genres.update(STYLE_MAP.get(normalize_genre(item["label"]), set()))
    for item in release.get("genre_classifications", []):
        if (item.get("scope") == "album" and item.get("status") == "confirmed" and
                item.get("source_url") in manual_urls):
            album_genres.update(STYLE_MAP.get(normalize_genre(item.get("label", "")), set()))
        if (item.get("scope") == "artist" and item.get("status") == "strongly_supported" and
                re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", item.get("source_url") or "")):
            genres.update(STYLE_MAP.get(normalize_genre(item.get("label", "")), set()))
    dbpedia_album_source = []
    if not manual_genre_lock and not album_genres and not genres:
        from engine.open_genre_sources import evidence as open_evidence
        album_facts = open_evidence(release, wikidata_cache or {}, 'dbpedia_album', apple_cache)
        if album_facts:
            album_genres.update(album_facts)
            source_url=wikidata_cache['dbpedia_album_genres'][release['release_group_id']]['source_url']
            dbpedia_album_source=[{'provider':'DBpedia','licence':'CC BY-SA 3.0','source_url':source_url,'scope':'album',
                                   'attribution_url':'https://en.wikipedia.org/w/index.php?title='+quote(source_url.split('/resource/',1)[-1],safe='%')+'&action=history'}]
    acoustic_source = []
    if not manual_genre_lock and not album_genres and not genres:
        from engine.acousticbrainz_genre import evidence as acoustic_evidence
        acoustic = acoustic_evidence(release,wikidata_cache or {})
        if acoustic:
            album_genres.update(acoustic)
            acoustic_source=[{'provider':'AcousticBrainz','licence':'CC0-1.0','source_url':'https://acousticbrainz.org/',
                              'scope':'album','method':'aggregated recording classifier'}]
    from engine.reviewed_release_genres import evidence as reviewed_release_evidence
    reviewed_genre = reviewed_release_evidence(release, owned_genres) if not manual_genre_lock else None
    reviewed_source = []
    discogs_genres = []
    discogs_album = None
    if not manual_genre_lock and not album_genres:
        from engine.discogs_genre import artist_evidence as discogs_artist_evidence, album_evidence as discogs_album_evidence, evidence_source as discogs_evidence_source
        discogs_album = discogs_album_evidence(release, wikidata_cache, apple_cache)
        if discogs_album:
            album_genres.update(discogs_album["genres"])
        else:
            discogs_genres = discogs_artist_evidence(release, wikidata_cache, apple_cache)
            genres.update(discogs_genres)
    discogs_core = None
    discogs_core_album = None
    if not manual_genre_lock and not album_genres:
        from engine.discogs_genre import core_evidence, core_album_evidence
        discogs_core_album = core_album_evidence(release, wikidata_cache, apple_cache)
        if discogs_core_album:
            album_genres.update(discogs_core_album['genres'])
        else:
            discogs_core = core_evidence(release, wikidata_cache, apple_cache)
            if discogs_core: genres.update(discogs_core['genres'])
    if reviewed_genre and reviewed_genre['scope']=='album' and not album_genres:
        album_genres.update(reviewed_genre['genres'])
        reviewed_source=[reviewed_genre['source']]
    # A verified release-group genre is stronger than an artist fallback.
    # Previously confirmed/reviewed album evidence retains its precedence.
    wikidata_album = None
    if not manual_genre_lock and not album_genres:
        from engine.future_genre import album_evidence as future_album_evidence
        wikidata_album = future_album_evidence(release, wikidata_cache)
        if wikidata_album:
            album_genres.update(wikidata_album["genres"])
    discogs_release = None
    if not manual_genre_lock and not album_genres and not genres:
        from engine.discogs_release_refresh import evidence as release_evidence
        discogs_release=release_evidence(release,wikidata_cache or {},apple_cache)
        if discogs_release:genres.update(discogs_release['genres'])
    open_sources = []
    if not manual_genre_lock and not album_genres:
        from engine.open_genre_sources import evidence as open_evidence
        for source, provider, licence in [('dbpedia','DBpedia','CC BY-SA 3.0'),('emk','Electronic Music Knowledge','CC0-1.0')]:
            found = open_evidence(release, wikidata_cache or {}, source, apple_cache)
            if found:
                genres.update(found)
                identifier = release['artist_ids'][0]
                item = wikidata_cache[source+'_artist_genres'][identifier]
                entry={'provider':provider,'licence':licence,'source_url':item['source_url'],'scope':'artist'}
                if source=='dbpedia':
                    entry['attribution_url']='https://en.wikipedia.org/w/index.php?title='+quote(item['source_url'].split('/resource/',1)[-1],safe='%')+'&action=history'
                open_sources.append(entry)
    if not manual_genre_lock and not album_genres:
        from engine.acousticbrainz_genre import artist_evidence as acoustic_artist_evidence
        acoustic_artist = acoustic_artist_evidence(release,wikidata_cache or {})
        if acoustic_artist:
            genres.update(acoustic_artist)
            open_sources.append({'provider':'AcousticBrainz','licence':'CC0-1.0','source_url':'https://acousticbrainz.org/',
                                 'scope':'artist','method':'aggregated historical recording classifier'})
    if not manual_genre_lock and not album_genres and every_noise:
        from engine.every_noise import public_evidence
        evidence = public_evidence(release, every_noise.get('cache'), enabled=every_noise.get('enabled', False),
                                   clearance=every_noise.get('clearance'), verified_bindings=every_noise.get('bindings'))
        source_genres = set().union(*(STYLE_MAP.get(normalize_genre(item['label']), set()) for item in evidence))
        if source_genres:
            every_noise_sources = [{**{key:evidence[0][key] for key in ('provider','scope','source_url','rights_basis')},
                                    'exclusive_genres': sorted(source_genres - genres)}]
            genres.update(source_genres)
    if reviewed_genre and reviewed_genre['scope']=='artist' and not album_genres and not genres:
        genres.update(reviewed_genre['genres'])
        reviewed_source=[reviewed_genre['source']]
    if not manual_genre_lock and not album_genres and not genres:
        from engine.future_genre import artist_evidence as future_artist_evidence
        inherited = future_artist_evidence(release, wikidata_cache, owned_genres)
        if inherited:
            genres.update(inherited["genres"])
            reviewed_source = [inherited["source"]]
    artist_genres = set(genres)
    if album_genres:
        genres = set(album_genres)
        wikipedia_evidence = [item for item in wikipedia_evidence if item["scope"] == "album"]
    return {"labels": [labels[n] for n in sorted(labels)], "artwork_url": artwork,
            "artist_url": artist_url, "album_url": album_url,
            "artwork_provenance": artwork_provenance, "artwork_usage": artwork_usage,
            "artwork_release_id": artwork_release_id, "artwork_release_group_id": artwork_release_group_id, "artwork_rights_status": artwork_rights_status,
            "artwork_usage_basis": artwork_usage_basis, "artwork_alternatives": artwork_alternatives,
            "genres": sorted(genres),
            "genre_attribution": [{"source_url": x["source_url"], "language": x["language"], "revision_id": x["revision_id"], "scope": x["scope"]} for x in wikipedia_evidence],
            "genre_sources": ([{**discogs_evidence_source(release, wikidata_cache, apple_cache),
                                "scope": "album" if discogs_album else "artist",
                                **({"master_url": "https://www.discogs.com/master/" + str(discogs_album["master_id"])} if discogs_album else {})}]
                              if discogs_album or (discogs_genres and not album_genres) else []) +
                             ([discogs_core['source']] if discogs_core and not album_genres else []) +
                             ([discogs_core_album['source']] if discogs_core_album else []) +
                             ([discogs_release['source']] if discogs_release and not album_genres else []) +
                             ([wikidata_album["source"]] if wikidata_album else []) +
                             (every_noise_sources if not album_genres else []) + (open_sources if not album_genres else []) + dbpedia_album_source + acoustic_source + reviewed_source,
            "genre_scope": ("album" if album_genres else "artist" if artist_genres else None),
            "genre_status": ("strongly_supported" if acoustic_source else "confirmed" if album_genres else "strongly_supported" if genres else None)}


def reject_metadata_loss(rows, previous_rows, *, excluded_groups=(), excluded_images=(), purged_genre_sources=()):
    old_by_id = {row["id"]: row for row in previous_rows}
    for row in rows:
        old = old_by_id.get(row["id"], {})
        for field in ("artwork_url", "artist_url", "album_url"):
            excluded_art = (field == "artwork_url" and old.get("artwork_provenance") == "Cover Art Archive" and
                            (old.get("artwork_release_group_id") in excluded_groups or
                             old.get("artwork_url") in excluded_images))
            if old.get(field) and not row.get(field) and not excluded_art:
                raise ValueError("Preview metadata loss: " + field + " for " + row["id"])
        old_artist = urlsplit(old.get("artist_url") or "")
        new_artist = urlsplit(row.get("artist_url") or "")
        if old_artist.hostname == "archive.electriceyerock.com" and new_artist.hostname != "archive.electriceyerock.com":
            raise ValueError("Preview Electric Eye artist link loss: " + row["id"])
        lost = set(old.get("genres", [])) - set(row.get("genres", []))
        removable = {genre for source in old.get('genre_sources', []) if source.get('provider') in purged_genre_sources
                     for genre in source.get('exclusive_genres', [])}
        if lost - removable:
            raise ValueError("Preview genre loss: " + row["id"])
        old_labels = {item["name"] for item in old.get("labels", [])}
        if not old_labels <= {item["name"] for item in row["labels"]}:
            raise ValueError("Preview label loss: " + row["id"])
        new_labels = {item["name"]: item for item in row["labels"]}
        if any(item.get("url") and not new_labels[item["name"]].get("url")
               for item in old.get("labels", [])):
            raise ValueError("Preview label link loss: " + row["id"])


def reject_upcoming_identity_loss(rows, previous_rows, export, today, presentation_aliases=None):
    current_ids = {row["id"] for row in rows}
    backend = {row["id"]: row for row in export["releases"]}
    redirects = export.get("record_redirects") or {}
    for old in previous_rows:
        identifier = old["id"]
        if old.get("date", "") < today or identifier in current_ids:
            continue
        target = redirects.get(identifier)
        if target in current_ids:
            continue
        if (presentation_aliases or {}).get(identifier) in current_ids:
            continue
        if identifier in backend and backend[identifier].get("status") == "past":
            continue
        if (identifier in backend and backend[identifier].get("assessment", {}).get("status") == "excluded" and
                any(e.get("provider") == "Electric Eye Editorial" and e.get("evidence_type") == "manual_editorial"
                    for e in backend[identifier].get("evidence", []))):
            continue
        raise ValueError("Preview lost an upcoming release identity: " + identifier)


def group_indistinguishable(rows, export, separate=(), reviewed_groups=()):
    """Group identical public presentations without merging backend records."""
    backend = {r["id"]: r for r in export["releases"]}
    visible = {r["id"]: r for r in rows}
    aliases = {}
    used = set()
    for group in reviewed_groups:
        if (not isinstance(group, list) or len(group) < 2 or any(not isinstance(x, str) or not x for x in group)
                or len(set(group)) != len(group) or set(group) & (used | set(separate))):
            raise ValueError("Invalid reviewed presentation group")
        used.update(group)
        def reviewed_order(row):
            seen = backend[row["id"]].get("first_seen")
            return (0, dt.datetime.fromisoformat(seen).timestamp(), not bool(row.get("date_verified")), row["id"]) if seen else (1, 0, not bool(row.get("date_verified")), row["id"])
        members = sorted((visible[x] for x in group if x in visible), key=reviewed_order)
        if len(members) < 2:
            continue
        first = members[0]
        basis = backend[first["id"]]
        for row in members[1:]:
            record = backend[row["id"]]
            if (normalize_identity(row["artist"]) != normalize_identity(first["artist"]) or
                    normalize_identity(row["title"]) != normalize_identity(first["title"]) or row["date"] != first["date"] or
                    record["release_type"] != basis["release_type"] or record["edition"] != basis["edition"] or
                    sorted(record.get("catalogue_numbers") or []) != sorted(basis.get("catalogue_numbers") or [])):
                raise ValueError("Reviewed group contains conflicting presentation or edition")
            for key, value in row.items():
                if key in {"id", "artist", "title", "date"}:
                    continue
                if key == "date_verified":
                    first[key] = bool(first.get(key) or value)
                elif key == "genres":
                    first[key] = sorted(set(first.get(key) or []) | set(value or []))
                elif key == "labels":
                    combined = {item["name"]: item for item in first.get(key) or []}
                    for item in value or []:
                        if item["name"] in combined and combined[item["name"]] != item:
                            raise ValueError("Reviewed group contains conflicting labels")
                        combined[item["name"]] = item
                    first[key] = [combined[name] for name in sorted(combined)]
                elif first.get(key) and value and first[key] != value:
                    raise ValueError("Reviewed group contains conflicting metadata")
                elif not first.get(key) and value:
                    first[key] = value
            aliases[row["id"]] = first["id"]
    groups = {}
    for row in rows:
        if row["id"] in used:
            continue
        record = backend[row["id"]]
        ids = record.get("artist_ids") or []
        if len(ids) != 1 or ids[0] == VARIOUS_ARTISTS or row["id"] in separate:
            continue
        key = (ids[0], normalize_identity(row["artist"]), normalize_identity(row["title"]),
               row["date"], record["release_type"], record["edition"],
               tuple(sorted(record.get("catalogue_numbers") or [])))
        groups.setdefault(key, []).append(row)
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda r: r["id"])
        representative = members[0]
        # Never transfer metadata between potentially different editions.
        signature = {k: v for k, v in representative.items() if k != "id"}
        for row in members[1:]:
            if {k: v for k, v in row.items() if k != "id"} == signature:
                aliases[row["id"]] = representative["id"]
    return [row for row in rows if row["id"] not in aliases], aliases


def validate_presentation_policy(policy):
    if not isinstance(policy, dict) or set(policy) - {"schema_version", "separate", "groups"} or policy.get("schema_version") != 1 or not isinstance(policy.get("separate"), list) or any(not isinstance(x, str) or not x for x in policy["separate"]) or not isinstance(policy.get("groups", []), list):
        raise ValueError("Invalid presentation policy")
    return policy


def build(bundle, output, apple_cache=None, wikidata_cache=None, label_mappings=None, electric_eye_cache=None, separate=(), reviewed_groups=(), *, core_only=False, allow_core_reseed=False, allow_apple_promotional=False, owned_genres=None, every_noise=None, every_noise_policy=None):
    if owned_genres is not None:
        validate_owned_genres(owned_genres)
    if allow_core_reseed and not core_only:
        raise ValueError("Core reseed requires core-only validation")
    if core_only and apple_cache is not None:
        if not allow_apple_promotional:
            raise ValueError("Core-only preview cannot use external enrichment caches without promotional approval")
        from engine.runtime_bundle import validate_apple_cache
        validate_apple_cache(apple_cache)
        # Only the existing identity-checked promotional crosswalks are read;
        # failure logs, research, genre data and source responses are excluded.
        apple_cache = {key: apple_cache[key] for key in ("schema_version", "records", "artists", "wikidata_artists") if key in apple_cache}
    if core_only and wikidata_cache is not None:
        from engine.runtime_bundle import validate_wikidata_cache
        if set(wikidata_cache) - {"schema_version", "artists", "maintenance", "historical", "wikipedia_facts", "wikipedia_facts_attempts", "wikipedia_facts_backoff_until", "wikipedia_album_facts", "wikipedia_album_attempts", "wikipedia_identity_crosswalks", "wikipedia_identity_attempts", "wikipedia_reviewed_identities", "discogs", "discogs_attempts", "discogs_backoff_until", "discogs_core", "discogs_core_attempts", "discogs_core_backoff_until", "discogs_wikidata_attempts", "discogs_wikidata_backoff_until", "dbpedia_artist_genres", "dbpedia_album_genres", "emk_artist_genres", "dbpedia_genre_backoff_until", "dbpedia_album_genre_backoff_until", "emk_genre_backoff_until", "acousticbrainz_album_genres", "acousticbrainz_artist_genres", "acousticbrainz_backoff_until", "discogs_release_genres", "discogs_release_attempts", "discogs_release_last_run", "discogs_release_backoff_until", "wikidata_album_genres", "wikidata_album_backoff_until", "reviewed_artist_bindings"}:
            raise ValueError("Core-only preview rejects non-Wikidata research")
        validate_wikidata_cache(wikidata_cache)
    bundle = Path(bundle)
    generation = (bundle / "CURRENT").read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{64}", generation):
        raise ValueError("Invalid bundle generation")
    base = bundle / generation
    manifest = verify_bundle(bundle, generation)
    export_path = "checkpoint/" + manifest["checkpoint_generation"] + "/export.json"
    if export_path not in manifest["files"]:
        raise ValueError("Export is not covered by manifest")
    export = json.loads((base / export_path).read_text())
    if every_noise is None:
        from engine.every_noise_schedule import project
        every_noise = project(bundle, generation, manifest, export["releases"], wikidata_cache, apple_cache, every_noise_policy)
    label_cache = None
    if "cache/release-metadata-cache.json" in manifest["files"]:
        from engine.core_label_refresh import validate as validate_core_labels
        label_cache = validate_core_labels(json.loads((base / "cache/release-metadata-cache.json").read_text()))
    if export["schema_version"] not in {6, 7} or export["counts"]["releases"] != len(export["releases"]):
        raise ValueError("Unexpected export schema or count")
    ids = [r["id"] for r in export["releases"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate release IDs")
    if core_only:
        allowed = {("MusicBrainz core release events", "open_metadata"), ("MusicBrainz core data dumps", "open_metadata"), ("Electric Eye Editorial", "manual_editorial"), ("Pure Noise", "official_announcement")}
        if any((e.get("provider"), e.get("evidence_type")) not in allowed for row in export["releases"] for e in row.get("evidence", [])):
            raise ValueError("Core-only preview contains an uncleared source")
        for row in export["releases"]:
            manual_urls = {e.get("source_url") for e in row.get("evidence", []) if e.get("provider") == "Electric Eye Editorial" and e.get("evidence_type") == "manual_editorial"}
            if (row.get("apple_music") or row.get("electric_eye_artist_url") or
                    any(item.get("source_url") not in manual_urls for item in row.get("genre_classifications", [])) or
                    any(item.get("source_url") not in manual_urls for item in row.get("genre_evidence", [])) or
                    any(p.get("provider") != "Electric Eye Editorial" for field in ("label_assignments", "artwork") for item in row.get(field, []) for p in item.get("provenance", []))):
                raise ValueError("Core-only preview contains uncleared derived metadata")
    today = dt.datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
    rows = []
    for r in export["releases"]:
        if r["release_type"] != "album" or r["status"] not in ("candidate", "confirmed"):
            continue
        manual = [e for e in r["evidence"] if e["provider"] == "Electric Eye Editorial" and
                  e["evidence_type"] == "manual_editorial" and e["date_precision"] == "day" and e["date"]]
        if manual and r.get("assessment", {}).get("status") == "excluded":
            continue
        protected_manual = [e for e in manual if "date" in e.get("manual_protected_fields", [])]
        automatic = [e for e in r["evidence"]
                        if e["provider"] in {"ListenBrainz fresh releases", "MusicBrainz core release events", "MusicBrainz core data dumps"}
                        and r["release_group_id"]
                        and e["evidence_type"] == "open_metadata"
                        and e["source_id"] == r["release_group_id"]
                        and e["date_precision"] == "day" and e["date"]]
        official = [e for e in r["evidence"] if e.get("provider") == "Pure Noise" and
                    e.get("evidence_type") == "official_announcement" and
                    e.get("date_precision") == "day" and e.get("date") and
                    _safe_url(e.get("source_url")) and
                    urlsplit(e["source_url"]).hostname == "www.purenoise.net"]
        observations = protected_manual or (automatic + official) or manual
        dates = {dt.date.fromisoformat(e["date"]).isoformat() for e in observations}
        if len(dates) != 1:
            continue
        date = dates.pop()
        if date < today or not r["artist"].strip() or not r["title"].strip():
            continue
        projected = r
        if label_cache is not None:
            from engine.core_label_refresh import key_for
            key = key_for(r)
            locked = any("labels" in e.get("manual_protected_fields", []) for e in manual)
            if key and key.endswith("|" + date) and not locked:
                projected = dict(r, label_assignments=[*(r.get("label_assignments") or []),
                                                       *label_cache["records"].get(key, {}).get("labels", [])])
        core_cover = None
        if label_cache is not None and key_for(r) and key_for(r).endswith("|" + date):
            group = r.get("release_group_id")
            cover = label_cache.get("cover_art", {}).get(group)
            exclusions = label_cache.get("cover_art_exclusions", {"release_groups": [], "images": []})
            if (cover and group not in exclusions["release_groups"] and
                    cover["release_id"] + "/" + cover["image_id"] not in exclusions["images"]):
                core_cover = cover
        rows.append({"id": r["id"], "artist": r["artist"], "title": r["title"],
                     "date": date, **public_metadata(projected, apple_cache, wikidata_cache, label_mappings, electric_eye_cache, owned_genres, core_cover, every_noise),
                     "source": "", "source_url": "",
                     "date_verified": bool(official and not protected_manual)})
    rows.sort(key=lambda r: (r["date"], r["artist"].casefold(), r["title"].casefold(), r["id"]))
    rows, presentation_aliases = group_indistinguishable(rows, export, separate, reviewed_groups)
    if not rows:
        raise ValueError("Refusing empty preview publication")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    pointer = output / "current.json"
    previous = None
    if pointer.exists():
        previous = json.loads(pointer.read_text())
        if not re.fullmatch(r"releases-[a-f0-9]{64}\.json", previous.get("asset", "")):
            raise ValueError("Invalid previous preview asset")
        previous_bytes = (output / previous["asset"]).read_bytes()
        if hashlib.sha256(previous_bytes).hexdigest() != previous.get("sha256"):
            raise ValueError("Previous preview checksum mismatch")
        old_payload = json.loads(previous_bytes)
        if old_payload.get("count") != previous["count"] or len(old_payload.get("releases", [])) != previous["count"]:
            raise ValueError("Previous preview count mismatch")
        # Expired releases are expected to leave the calendar. Compare the
        # candidate against the still-upcoming prior inventory, while the
        # identity-loss guard below protects each remaining eligible release.
        previous_upcoming = sum(1 for row in old_payload["releases"] if row.get("date", "") >= today)
        if len(rows) < previous_upcoming * 0.6 and not allow_core_reseed:
            raise ValueError("Preview inventory collapse; review before publishing")
        candidate_time = dt.datetime.fromisoformat(export["generated_at"])
        previous_time = dt.datetime.fromisoformat(previous["generated_at"])
        if candidate_time.tzinfo is None or previous_time.tzinfo is None:
            raise ValueError("Preview timestamps must be timezone-aware")
        if candidate_time < previous_time:
            raise ValueError("Older checkpoint cannot replace preview")
        if not allow_core_reseed:
            reject_upcoming_identity_loss(rows, old_payload["releases"], export, today, presentation_aliases)
            exclusions = (label_cache or {}).get("cover_art_exclusions", {"release_groups": [], "images": []})
            excluded_urls = {"https://coverartarchive.org/release/" + image + "-500.jpg" for image in exclusions["images"]}
            purged = ('Every Noise at Once',) if every_noise and every_noise.get('purge') is True else ()
            reject_metadata_loss(rows, old_payload["releases"], excluded_groups=exclusions["release_groups"], excluded_images=excluded_urls, purged_genre_sources=purged)
    payload = {"schema_version": 1, "mode": "public-test", "generated_at": export["generated_at"],
               "count": len(rows), "backend_count": len(export["releases"]),
               "attribution": "", "presentation_aliases": presentation_aliases,
               "releases": rows}
    credits = sorted({(x["source_url"], x["language"]) for row in rows for x in row.get("genre_attribution", [])})
    if credits:
        payload["attributions"] = [{"text": "Wikipedia (" + lang + ") — CC BY-SA 4.0", "url": url} for url, lang in credits]
        payload["attributions"].append({"text": "Wikipedia content licence: CC BY-SA 4.0", "url": "https://creativecommons.org/licenses/by-sa/4.0/"})
    if any(source.get('provider') == 'Every Noise at Once' for row in rows for source in row.get('genre_sources', [])):
        payload.setdefault('attributions', []).append({'text':'Every Noise at Once', 'url':'https://everynoise.com/'})
    if any(source.get('provider') == 'DBpedia' for row in rows for source in row.get('genre_sources', [])):
        payload.setdefault('attributions', []).append({'text':'DBpedia and Wikipedia contributors; adapted under CC BY-SA 3.0', 'url':'https://creativecommons.org/licenses/by-sa/3.0/'})
        payload['attributions'].extend({'text':'Wikipedia article contributors', 'url':url} for url in sorted({source['attribution_url'] for row in rows for source in row.get('genre_sources', []) if source.get('provider')=='DBpedia'}))
    encoded = (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    digest = hashlib.sha256(encoded).hexdigest()
    asset = "releases-" + digest + ".json"
    path = output / asset
    if path.exists() and path.read_bytes() != encoded:
        raise ValueError("Immutable asset conflict")
    path.write_bytes(encoded)
    if core_only:
        from engine.checkpoint import _encoded
        from engine.publication import _atomic_write
        approval_path = output / "approved-assets.json"
        approvals = json.loads(approval_path.read_text()) if approval_path.exists() else {"schema_version": 1, "assets": []}
        if (not isinstance(approvals, dict) or set(approvals) != {"schema_version", "assets"} or approvals["schema_version"] != 1 or
                not isinstance(approvals["assets"], list) or any(not isinstance(x, str) or not re.fullmatch(r"releases-[a-f0-9]{64}\.json", x) for x in approvals["assets"]) or
                len(set(approvals["assets"])) != len(approvals["assets"])):
            raise ValueError("Invalid preview rollback approvals")
        from preview.artwork_exclusions import prune
        approvals = prune(output, approvals, (label_cache or {}).get("cover_art_exclusions", {}))
        from engine.every_noise_schedule import prune_approvals
        if every_noise.get("purge") and previous and any(source.get("provider") == "Every Noise at Once" for row in old_payload["releases"] for source in row.get("genre_sources", [])):
            approvals = prune_approvals(output, approvals)
        if asset not in approvals["assets"]:
            approvals["assets"].append(asset)
        _atomic_write(approval_path, _encoded(approvals))
    next_pointer = output / "current.tmp"
    next_pointer.write_text(json.dumps({"schema_version": 1, "asset": asset, "sha256": digest,
                                        "count": len(rows), "generated_at": export["generated_at"]},
                                       indent=2) + "\n")
    next_pointer.replace(pointer)
    print(f"Preview: {len(rows)} upcoming; labels={sum(bool(r['labels']) for r in rows)}, "
          f"artwork={sum(bool(r.get('artwork_url')) for r in rows)}, "
          f"genres={sum(bool(r['genres']) for r in rows)}, "
          f"artist_links={sum(bool(r.get('artist_url')) for r in rows)}, "
          f"album_links={sum(bool(r.get('album_url')) for r in rows)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--apple-cache")
    parser.add_argument("--wikidata-cache")
    parser.add_argument("--label-mappings", default="data/label_mappings.json")
    parser.add_argument("--electric-eye-cache", default="data/electric_eye_cache.json")
    parser.add_argument("--presentation-policy", default="preview/presentation-policy.json")
    parser.add_argument("--owned-genres", default="data/owned_artist_genres.json")
    parser.add_argument("--core-only", action="store_true", help="reject non-core/non-editorial observations and uncleared external caches")
    parser.add_argument("--allow-core-reseed", action="store_true", help="explicitly permit a reviewed core-only transition from a previous preview")
    parser.add_argument("--allow-apple-promotional", action="store_true", help="project only identity-verified Apple promotional links and artwork")
    args = parser.parse_args()
    cache = json.loads(Path(args.apple_cache).read_text()) if args.apple_cache else None
    genre_cache = json.loads(Path(args.wikidata_cache).read_text()) if args.wikidata_cache else None
    mappings = validate_label_mappings(json.loads(Path(args.label_mappings).read_text()))
    # Electric Eye's own reviewed index supplies links only; matching still
    # requires independently corroborated identity and a direct article.
    eye = json.loads(Path(args.electric_eye_cache).read_text())
    policy = json.loads(Path(args.presentation_policy).read_text())
    validate_presentation_policy(policy)
    owned = validate_owned_genres(json.loads(Path(args.owned_genres).read_text()))
    from engine.every_noise_schedule import policy_from_env
    build(args.bundle, args.output, cache, genre_cache, mappings, eye, set(policy["separate"]), policy.get("groups", []), core_only=args.core_only, allow_core_reseed=args.allow_core_reseed, allow_apple_promotional=args.allow_apple_promotional, owned_genres=owned, every_noise_policy=policy_from_env())
