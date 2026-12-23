"""Read-only snapshot and conservative matching of Electric Eye artist evidence."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, urlsplit

from engine.identity import normalize
from engine.genres import STYLE_MAP, normalize as normalize_style
from engine.metadata_refresh import _atomic_json

REPO = "https://github.com/AyamGoonce/electric-eye-concert-calendar/blob/"
PATTERN = re.compile(r"(?:dominant MusicBrainz tags:|Exact Bandcamp artist match; tags:|Wikidata genres:|subgenres map to one defensible public bucket:)\s*(.+?)(?:\.$|$)", re.I)


def _permitted_styles(row):
    """Exclude uncleared MusicBrainz supplementary-tag-derived classifications.

    An independently reviewed identity override remains separate evidence;
    merely having a MusicBrainz identity URL does not license its genre tags.
    """
    review = row.get("review") or {}
    review_text = " ".join(str(review.get(key) or "") for key in ("notes", "evidence_source", "evidence_type", "evidence_url"))
    restricted_review = "musicbrainz" in review_text.casefold()
    allowed = []
    for evidence in row.get("evidence") or []:
        url = evidence.get("source_url") or ""
        host = (urlsplit(url).hostname or "").casefold()
        independent_override = bool(re.fullmatch(re.escape(REPO) + r"[0-9a-f]{40}/concert_calendar/artist_identity_overrides\.json", url))
        if host == "musicbrainz.org" or host.endswith(".musicbrainz.org"):
            continue
        if restricted_review and not independent_override:
            continue
        allowed.append(evidence)
    return allowed


def snapshot(repo, source_ref, index_ref):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True)
    source_sha = git("rev-parse", source_ref + "^{commit}").strip()
    index_sha = git("rev-parse", index_ref + "^{commit}").strip()
    def read(rev, path):
        return json.loads(git("show", rev + ":" + path))
    mappings = read(source_sha, "concert_calendar/genre_mappings.json")
    overrides = read(source_sha, "concert_calendar/artist_identity_overrides.json")
    index = read(index_sha, "proof/artist-index.json")
    return snapshot_documents(mappings, overrides, index, source_sha, index_sha)


def snapshot_documents(mappings, overrides, index, source_sha, index_sha):
    """Construct the same filtered snapshot from commit-pinned documents."""
    if not all(re.fullmatch(r"[0-9a-f]{40}", str(x)) for x in (source_sha, index_sha)):
        raise ValueError("Invalid Electric Eye source revision")
    if mappings.get("version") != 1 or overrides.get("schemaVersion") != 1 or index.get("schemaVersion") != 1:
        raise ValueError("Unsupported Electric Eye source schema")
    mapping_by_name = {}
    for row in mappings["artists"]:
        mapping_by_name.setdefault(normalize(row["artist"]), []).append(row)
    indexed_names = {normalize(row["canonicalName"]) for row in index["artists"]}
    source_only = [{"canonicalName": row["artist"], "slug": None, "aliases": [],
                    "alternateSpellings": [], "ambiguityClass": "distinctive"}
                   for row in mappings["artists"] if normalize(row["artist"]) not in indexed_names]
    artists = []
    for row in [*index["artists"], *source_only]:
        name, slug = row["canonicalName"], row["slug"]
        if (slug is not None and (not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9-]+", slug))) or row.get("hideFromArtistIndex"):
            continue
        matches = mapping_by_name.get(normalize(name), [])
        evidence = []
        review = None
        if len(matches) == 1:
            item = matches[0]
            review = {key: item.get(key) for key in ("genre", "evidence_source", "evidence_type", "evidence_url", "review_date", "notes")}
            match = PATTERN.search(item.get("notes") or "")
            labels = [x.strip() for x in match.group(1).split(",")] if match else []
            if not labels and item.get("genre") == "Pop":
                labels = ["pop"]
            url = item.get("evidence_url") or REPO + source_sha + "/concert_calendar/genre_mappings.json"
            for label in labels:
                if normalize_style(label) in STYLE_MAP:
                    evidence.append({"label": label, "scope": "artist", "audited": True, "source_url": url})
        override = overrides.get("artists", {}).get(name, {})
        excluded = {normalize_style(x) for x in override.get("excludedGenres") or []}
        evidence = [x for x in evidence if normalize_style(x["label"]) not in excluded]
        for label in override.get("genres") or []:
            if normalize_style(label) in STYLE_MAP and normalize_style(label) not in excluded:
                evidence.append({"label": label, "scope": "artist", "audited": True, "source_url": REPO + source_sha + "/concert_calendar/artist_identity_overrides.json"})
        artist = {"name": name, "slug": slug, "aliases": row.get("aliases") or [],
                        "alternate_spellings": row.get("alternateSpellings") or [],
                        "members": row.get("members") or [],
                        "article_ids": row.get("articleIds") or [],
                        "article_urls": row.get("articleUrls") or [],
                        "all_articles_direct": bool(row.get("articleIds") and row.get("directSubjectArticleCount") == len(row["articleIds"])),
                        "musicbrainz_id": row.get("musicBrainzId"),
                        "ambiguity": row.get("ambiguityClass"), "evidence": evidence, "review": review,
                        "has_direct_articles": bool(row.get("directSubjectArticleCount") or row.get("reviewedArticleIds"))}
        artist["evidence"] = _permitted_styles(artist)
        if review and "musicbrainz" in str(review.get("notes") or "").casefold():
            review["notes"] = None
        artists.append(artist)
    return {"schema_version": 1, "source_revision": source_sha, "index_revision": index_sha, "artists": artists}


def match(record, cache, wikidata_cache=None):
    if not isinstance(cache, dict) or cache.get("schema_version") != 1 or not isinstance(cache.get("artists"), list):
        raise ValueError("Invalid Electric Eye cache")
    identity = record["identity"]
    ids = identity.get("artist_ids") or []
    if len(ids) > 1:
        return None
    name = normalize(identity["artist"])
    matches = []
    for row in cache["artists"]:
        known_id = row.get("musicbrainz_id")
        if ids and known_id and ids[0] != known_id:
            continue
        id_match = bool(ids and known_id and ids[0] == known_id)
        names = [row["name"], *row.get("aliases", []), *row.get("alternate_spellings", [])]
        review = row.get("review") or {}
        review_url = review.get("evidence_url") or ""
        review_entity = re.fullmatch(r"https://www\.wikidata\.org/(?:wiki|entity)/(Q[1-9][0-9]*)", review_url)
        cached = (wikidata_cache or {}).get("artists", {}).get(ids[0], {}) if len(ids) == 1 else {}
        wikidata_match = bool(review_entity and name in {normalize(x) for x in names} and
                              cached.get("status") == "matched" and
                              cached.get("entity") == "https://www.wikidata.org/entity/" + review_entity.group(1))
        id_match = id_match or wikidata_match
        if not id_match and (row.get("ambiguity") not in {None, "distinctive"} or name not in {normalize(x) for x in names}):
            continue
        bridge = row.get("identity_bridge") or {}
        bridge_url = bridge.get("provider") if bridge.get("musicbrainz_id") == known_id else None
        matches.append((row, id_match, review_url if wikidata_match else bridge_url))
    if len(matches) != 1:
        return None
    row, id_match, identity_provenance = matches[0]
    result = {"artist_url": "https://archive.electriceyerock.com/artist/" + quote(row["slug"], safe="") + "/" if row["slug"] and id_match and row.get("has_direct_articles") else None,
            "match_status": "identifier_confirmed" if id_match else "provisional_name",
            "evidence": _permitted_styles(row)}
    if identity_provenance:
        result["identity_provenance"] = identity_provenance
    return result


def match_distinctive(record, cache, wikidata_cache=None):
    """Resolve an index-backed distinctive exact name without network calls.

    This is presentation identity evidence, not permission to promote genres.
    Ambiguous names, identifier conflicts and collaborations remain unresolved.
    """
    identity = record["identity"]
    ids = identity.get("artist_ids") or []
    if len(ids) > 1:
        return None
    name = normalize(identity["artist"])
    words = re.findall(r"[^\W_]+", name, re.UNICODE)
    if (len(words) < 2 or sum(map(len, words)) < 8 or sum(len(w) >= 3 for w in words) < 2 or any(len(w) < 3 and w not in {"of", "in", "the"} for w in words)
            or re.search(r"[&/+]|\b(?:feat|featuring|with|tribute)\b", identity["artist"], re.I)):
        return None
    rows = [r for r in cache["artists"] if name in {
        normalize(n) for n in [r["name"], *r.get("aliases", []), *r.get("alternate_spellings", [])]}]
    if len(rows) != 1:
        return None
    row = rows[0]
    if (row.get("ambiguity") != "distinctive" or not row.get("slug") or
            not row.get("has_direct_articles") or
            (ids and row.get("musicbrainz_id") and row["musicbrainz_id"] != ids[0])):
        return None
    review_url = (row.get("review") or {}).get("evidence_url") or ""
    review_entity = re.fullmatch(r"https://www\.wikidata\.org/(?:wiki|entity)/(Q[1-9][0-9]*)", review_url)
    cached = (wikidata_cache or {}).get("artists", {}).get(ids[0], {}) if ids else {}
    if (review_entity and cached.get("status") == "matched" and
            cached.get("entity") != "https://www.wikidata.org/entity/" + review_entity.group(1)):
        return None
    return {"artist_url": "https://archive.electriceyerock.com/artist/" + quote(row["slug"], safe="") + "/",
            "match_status": "distinctive_name_confirmed", "evidence": []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concert-repo", required=True)
    parser.add_argument("--source-ref", required=True)
    parser.add_argument("--index-ref", required=True)
    parser.add_argument("--output", default="data/electric_eye_cache.json")
    args = parser.parse_args()
    document = snapshot(Path(args.concert_repo), args.source_ref, args.index_ref)
    _atomic_json(args.output, document)
    print(json.dumps({"artists": len(document["artists"]), "with_evidence": sum(bool(x["evidence"]) for x in document["artists"]), "source_revision": document["source_revision"], "index_revision": document["index_revision"]}))


if __name__ == "__main__":
    main()
