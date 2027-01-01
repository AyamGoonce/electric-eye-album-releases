"""Future album genres: exact CC0 Wikidata album identity and reviewed artist reuse.

Only the already validated MusicBrainz core identities are eligible. No name
search, external music/description retrieval, or unapproved provider scraping.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import UUID

from engine.genre_cache import VARIOUS_ARTISTS
from engine.genres import STYLE_MAP, normalize as normalize_style
from engine.identity import normalize as normalize_name
from engine.metadata_refresh import USER_AGENT
from engine.reviewed_release_genres import evidence as exact_review, REVIEWED_STYLE_MAP
from engine.wikidata_evidence import style_label

ALBUMS = "wikidata_album_genres"
BINDINGS = "reviewed_artist_bindings"
BACKOFF = "wikidata_album_backoff_until"
PROVIDERS = {"MusicBrainz core release events", "MusicBrainz core data dumps"}
ENTITY = re.compile(r"https?://www\.wikidata\.org/entity/Q[1-9][0-9]*\Z")


def uuid(value):
    try:
        return str(UUID(value)) == value
    except (ValueError, TypeError, AttributeError):
        return False


def identity(row):
    """Single exact credited artist linked to an independently sourced group."""
    ids = row.get("artist_ids") or []
    group = row.get("release_group_id")
    if (row.get("release_type") != "album" or not uuid(group) or len(ids) != 1
            or not uuid(ids[0]) or ids[0] == VARIOUS_ARTISTS):
        return None
    artist, title = row.get("artist"), row.get("title")
    if not isinstance(artist, str) or not isinstance(title, str):
        return None
    if not normalize_name(artist) or not normalize_name(title) or max(len(normalize_name(artist)), len(normalize_name(title))) > 500:
        return None
    if not any(e.get("provider") in PROVIDERS and e.get("evidence_type") == "open_metadata"
               and e.get("source_id") == group for e in row.get("evidence", [])):
        return None
    return group, {"artist_id": ids[0], "artist": normalize_name(artist), "title": normalize_name(title)}


def digest(review):
    return sha256(json.dumps(review, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def validate_bindings(entries):
    if not isinstance(entries, dict):
        raise ValueError("Invalid reviewed artist bindings")
    for key, entry in entries.items():
        if (not uuid(key) or not isinstance(entry, dict)
                or set(entry) != {"artist_id", "review_sha256", "status", "checked_at"}
                or not re.fullmatch(r"[a-f0-9]{64}", entry.get("review_sha256", ""))
                or entry["status"] not in {"matched", "conflict"}
                or (entry["status"] == "matched" and (not uuid(entry["artist_id"]) or entry["artist_id"] == VARIOUS_ARTISTS))
                or (entry["status"] == "conflict" and entry["artist_id"] is not None)
                or datetime.fromisoformat(entry["checked_at"]).tzinfo is None):
            raise ValueError("Invalid reviewed anchor binding")
    return entries


def bind_reviews(releases, cache, owned, *, now=None):
    """Bind artist-scoped reviewed records only through their original exact album.

    Keep the CC0 stable-ID bridge even when the original album leaves inventory.
    The review itself remains authoritative: editing/deleting it invalidates a
    stale bridge. An observed contradiction retires that bridge fail-closed.
    """
    now = now or datetime.now(timezone.utc)
    result = deepcopy(cache)
    bindings = result.setdefault(BINDINGS, {})
    validate_bindings(bindings)
    reviews = (owned or {}).get("releases", {})
    rows = defaultdict(list)
    for row in releases:
        if row.get("id") in reviews:
            rows[row["id"]].append(row)
    report = {"artist_review_anchors": 0, "bound": 0, "ambiguous": 0, "unbound": 0}
    for key, review in reviews.items():
        if review["scope"] != "artist":
            continue
        report["artist_review_anchors"] += 1
        fingerprint = digest(review)
        old = bindings.get(key, {})
        anchor = rows.get(key, [])
        if not anchor:
            if old.get("review_sha256") == fingerprint and old.get("status") == "matched":
                report["bound"] += 1
            else:
                report["unbound"] += 1
            continue
        # A previous exact match remains valid when its date moves (but the
        # reviewed source still refers to artist scope), unless the core
        # identity itself changed. Never establish an initial date-drifted
        # or name-only binding.
        row = anchor[0]
        core = identity(row)
        exact = exact_review(row, owned)
        already = old.get("review_sha256") == fingerprint
        if already and old.get("status") == "conflict":
            report["ambiguous"] += 1
            continue
        same_anchor = (normalize_name(row.get("artist") or "") == normalize_name(review["artist"])
                       and normalize_name(row.get("title") or "") == normalize_name(review["title"]))
        if already and (len(anchor) != 1 or not core or not same_anchor
                        or old.get("artist_id") != core[1]["artist_id"]):
            bindings[key] = {"artist_id": None, "review_sha256": fingerprint,
                             "status": "conflict", "checked_at": now.isoformat()}
            report["ambiguous"] += 1
        elif len(anchor) == 1 and core and exact and exact["scope"] == "artist":
            new = {"artist_id": core[1]["artist_id"], "review_sha256": fingerprint,
                   "status": "matched", "checked_at": now.isoformat()}
            if not already:
                bindings[key] = new
            report["bound"] += 1
        elif already:
            report["bound"] += 1
        else:
            report["unbound"] += 1
    return result, report


def artist_evidence(row, cache, owned):
    core = identity(row)
    if not core:
        return None
    matches = []
    for key, bound in (cache or {}).get(BINDINGS, {}).items():
        review = (owned or {}).get("releases", {}).get(key)
        if (bound.get("status") != "matched" or bound.get("artist_id") != core[1]["artist_id"]
                or not review or review.get("scope") != "artist"
                or digest(review) != bound.get("review_sha256")
                or normalize_name(review["artist"]) != core[1]["artist"]):
            continue
        genres = sorted(set().union(*(REVIEWED_STYLE_MAP[normalize_style(v)] for v in review["labels"])))
        matches.append((genres, key, review))
    if not matches or any(item[0] != matches[0][0] for item in matches):
        return None
    genres, _, review = min(matches, key=lambda x:x[1])
    return {"genres": genres, "source": {"provider": "Electric Eye editorial genre review",
            "licence": review["rights_basis"], "source_url": review["source_url"],
            "scope": "artist", "confidence": review["confidence"], "source_type": review["source_type"],
            "reviewed_at": review["reviewed_at"]}}


def mapped(labels):
    return sorted(set().union(*(STYLE_MAP.get(normalize_style(style_label(v)), set()) for v in labels)))


def validate_albums(entries):
    if not isinstance(entries, dict):
        raise ValueError("Invalid Wikidata album cache")
    fields = {"identity", "entity", "labels", "status", "checked_at"}
    for group, entry in entries.items():
        if (not uuid(group) or not isinstance(entry, dict) or set(entry) != fields
                or entry["status"] not in {"matched", "not_found", "ambiguous", "identity_mismatch"}
                or not isinstance(entry["identity"], dict) or set(entry["identity"]) != {"artist_id", "artist", "title"}
                or not uuid(entry["identity"]["artist_id"]) or entry["identity"]["artist_id"] == VARIOUS_ARTISTS
                or any(not isinstance(entry["identity"][k], str) or not entry["identity"][k]
                       or len(entry["identity"][k]) > 500 for k in ("artist", "title"))
                or not isinstance(entry["labels"], list) or len(entry["labels"]) > 100
                or any(not isinstance(v, str) or not v.strip() or len(v) > 200 for v in entry["labels"])
                or datetime.fromisoformat(entry["checked_at"]).tzinfo is None):
            raise ValueError("Invalid Wikidata album fact")
        if entry["status"] == "matched":
            if not ENTITY.fullmatch(entry["entity"] or "") or not entry["entity"].startswith("https://"):
                raise ValueError("Invalid Wikidata album entity")
        elif entry["entity"] is not None or entry["labels"]:
            raise ValueError("Unresolved album cannot contain genre claims")
    return entries


def album_evidence(row, cache):
    core = identity(row)
    if not core:
        return None
    group, ident = core
    entry = (cache or {}).get(ALBUMS, {}).get(group, {})
    if entry.get("status") != "matched" or entry.get("identity") != ident:
        return None
    genres = mapped(entry["labels"])
    return {"genres": genres, "source": {"provider": "Wikidata", "licence": "CC0-1.0",
            "source_url": entry["entity"], "scope": "album"}} if genres else None


def parse(payload, jobs):
    # Return every entity for the exact release-group ID, even entities with no
    # genre or performer. Filtering to the desired performer in SPARQL would
    # conceal ambiguities in duplicate Wikidata release-group mappings.
    albums = defaultdict(dict)
    for row in payload["results"]["bindings"]:
        group = row["group"]["value"]
        entity = row["album"]["value"]
        if group not in jobs or not ENTITY.fullmatch(entity):
            raise ValueError("Unexpected Wikidata album result")
        record = albums[group].setdefault(entity.replace("http://", "https://"),
                                          {"performers": set(), "ids": set(), "titles": set(), "labels": set()})
        for variable, field in (("performer", "performers"), ("artistId", "ids"),
                                ("albumLabel", "titles"), ("genreLabel", "labels")):
            value = row.get(variable, {}).get("value")
            if value:
                if not isinstance(value, str) or len(value) > 500:
                    raise ValueError("Invalid Wikidata result")
                record[field].add(value)
    out = {}
    for group, ident in jobs.items():
        entries = albums[group]
        item = {"identity": ident, "entity": None, "labels": [], "status": "not_found"}
        if len(entries) > 1:
            item["status"] = "ambiguous"
        elif entries:
            entity, facts = next(iter(entries.items()))
            if (len(facts["performers"]) != 1 or not ENTITY.fullmatch(next(iter(facts["performers"])))
                    or facts["ids"] != {ident["artist_id"]}
                    or ident["title"] not in {normalize_name(x) for x in facts["titles"]}):
                item["status"] = "identity_mismatch"
            elif len(facts["labels"]) <= 100 and all(len(v) <= 200 for v in facts["labels"]):
                item.update(status="matched", entity=entity, labels=sorted(facts["labels"]))
            else:
                raise ValueError("Unbounded Wikidata album labels")
        out[group] = item
    return out


def _fetch(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"}), timeout=30) as resp:
        body = resp.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError("Wikidata album response too large")
        return json.loads(body)


def refresh_albums(releases, cache, *, budget=30, fresh_ids=(), now=None, fetch=None):
    """Bounded daily exact release-group query; persistent positives/negatives."""
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 50:
        raise ValueError("Invalid Wikidata album budget")
    now = now or datetime.now(timezone.utc)
    result = deepcopy(cache)
    entries = result.setdefault(ALBUMS, {})
    validate_albums(entries)
    jobs, conflicts, priority = {}, set(), {}
    fresh_ids = set(fresh_ids)
    report = {"eligible": 0, "requested": 0, "matched": 0, "mapped": 0,
              "pending": 0, "conflicts": 0, "retained": 0, "failure": None}
    for row in releases:
        core = identity(row)
        if not core:
            continue
        group, ident = core
        if group in jobs and jobs[group] != ident:
            conflicts.add(group)
        jobs[group] = ident
        dates = [d for d in row.get("candidate_dates", []) if isinstance(d, str)]
        score = (row.get("id") not in fresh_ids, min(dates, default="9999-12-31"), group)
        priority[group] = min(score, priority.get(group, score))
    report["conflicts"] = len(conflicts)
    for group in conflicts:
        jobs.pop(group, None)
    report["eligible"] = len(jobs)
    due = []
    for group, ident in jobs.items():
        old = entries.get(group)
        if old is None or old["identity"] != ident or datetime.fromisoformat(old["checked_at"]) + timedelta(days=30) <= now:
            due.append(group)
    # Reserve one older due job in a large fresh cohort so previous failures
    # cannot starve. Budget 1 is reserved for the imminent new candidate.
    due.sort(key=lambda i: (priority[i][0], entries.get(i, {}).get("checked_at", ""), *priority[i][1:]))
    selected = due[:budget]
    older = [i for i in due if priority[i][0]]
    if budget > 1 and older and selected and all(not priority[i][0] for i in selected):
        selected[-1] = older[0]
    report["pending"] = len(due)
    if not selected or (result.get(BACKOFF) and datetime.fromisoformat(result[BACKOFF]) > now):
        return result, report
    values = " ".join('"' + group + '"' for group in selected)
    query = ("SELECT ?group ?album ?performer ?artistId ?albumLabel ?genreLabel WHERE { VALUES ?group { " + values +
             " } ?album wdt:P436 ?group . OPTIONAL { ?album wdt:P175 ?performer . OPTIONAL { ?performer wdt:P434 ?artistId . } } "
             "OPTIONAL { ?album rdfs:label ?albumLabel . FILTER(LANG(?albumLabel) = 'en') } "
             "OPTIONAL { ?album wdt:P136 ?genre . ?genre rdfs:label ?genreLabel . FILTER(LANG(?genreLabel) = 'en') } }")
    url = "https://query.wikidata.org/sparql?" + urlencode({"query": query, "format": "json"})
    report["requested"] = len(selected)
    try:
        facts = parse((fetch or _fetch)(url), {group: jobs[group] for group in selected})
        for group, item in facts.items():
            previous = entries.get(group, {})
            if (previous.get("identity") == item["identity"] and previous.get("status") == "matched"
                    and mapped(previous["labels"])
                    and (previous["entity"] != item["entity"] or not set(mapped(previous["labels"])) <= set(mapped(item["labels"])))):
                # Provider drift never silently removes verified genre evidence.
                item = deepcopy(previous)
                report["retained"] += 1
            item["checked_at"] = now.isoformat()
            entries[group] = item
            report["matched"] += item["status"] == "matched"
            report["mapped"] += bool(mapped(item["labels"]))
        validate_albums(entries)
        report["pending"] = len(due) - len(selected)
        result.pop(BACKOFF, None)
    except Exception as exc:
        # Never record a transport/parsing failure as a negative result.
        result = deepcopy(cache)
        result[BACKOFF] = (now + timedelta(hours=1)).isoformat()
        report["failure"] = type(exc).__name__
        report["matched"] = report["mapped"] = report["retained"] = 0
    return result, report
