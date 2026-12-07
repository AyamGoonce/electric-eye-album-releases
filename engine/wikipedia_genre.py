"""Bounded Wikipedia infobox genre research with identity and license provenance.

Results are research-only until a publication path can satisfy attribution and
applicable share-alike requirements. No article text is retained.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import re
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.genres import STYLE_MAP, normalize
from engine.metadata_refresh import USER_AGENT

LICENSE = "CC BY-SA 4.0"


def artist_evidence(artist_ids, cache):
    """Return identity-bound evidence for research, not automatic publication."""
    if not isinstance(artist_ids, list) or len(artist_ids) != 1:
        return []
    identifier = artist_ids[0]
    entry = (cache or {}).get("wikipedia", {}).get(identifier, {})
    identity = (cache or {}).get("artists", {}).get(identifier, {})
    if (identity.get("status") != "matched" or identity.get("entity") != entry.get("entity")
            or entry.get("status") != "resolved"):
        return []
    if sum(other.get("status") == "matched" and other.get("entity") == entry["entity"]
           for other in (cache or {}).get("artists", {}).values()) != 1:
        return []
    return [{"label": label, "scope": "artist", "status": "research_only",
             "source_url": entry["source_url"], "license": entry["license"],
             "identity_entity": entry["entity"]} for label in entry["labels"]]


def infobox_genres(text):
    """Extract exact linked genres in a musical-artist infobox, never prose."""
    start = re.search(r"\{\{\s*infobox\s+musical\s+artist\b", text, re.I)
    if not start:
        return []
    depth, link, index, field, fields = 1, 0, start.end(), [], []
    while index < len(text) and depth:
        pair = text[index:index + 2]
        if pair == "{{": depth += 1
        elif pair == "}}": depth -= 1
        elif pair == "[[": link += 1
        elif pair == "]]": link = max(0, link - 1)
        if depth == 0:
            fields.append("".join(field)); break
        if text[index] == "|" and depth == 1 and not link:
            fields.append("".join(field)); field = []
        else:
            field.append(text[index])
        if pair in {"{{", "}}", "[[", "]]"}:
            field.append(text[index + 1]); index += 2
        else:
            index += 1
    if depth:
        return []
    matches = [f for f in fields if re.match(r"\s*genre\s*=", f, re.I)]
    if len(matches) != 1:
        return []
    value = re.sub(r"<!--.*?-->|<ref\b[^>]*>.*?</ref\s*>|<ref\b[^>]*/\s*>", "", matches[0], flags=re.I | re.S)
    # Unknown templates can contain citations or unrelated wikilinks; do not
    # guess their meaning. Permit only simple list-formatting wrappers.
    templates = re.findall(r"\{\{\s*([^|}\n]+)", value)
    if any(t.strip().casefold() not in {"flatlist", "hlist", "ubl", "unbulleted list", "plainlist"} for t in templates):
        return []
    labels = set()
    for target, display in re.findall(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]", value):
        label = (display or target).strip()
        if normalize(label) in STYLE_MAP:
            labels.add(label)
    return sorted(labels, key=str.casefold)


def _network(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout=20) as response:
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Wikipedia response too large")
        return json.loads(raw)


def refresh(releases, cache, *, budget=8, now=None, fetch=None, pause=sleep):
    """Persist independent provider states; at most two grouped requests per batch."""
    from engine.runtime_bundle import validate_wikidata_cache
    validate_wikidata_cache(cache)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 20:
        raise ValueError("Invalid Wikipedia artist budget")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    result = deepcopy(cache)
    attempts = result.setdefault("wikipedia", {})
    candidates = {}
    for row in releases:
        ids = row.get("artist_ids") or []
        if len(ids) != 1: continue
        entry = result["artists"].get(ids[0], {})
        entity = entry.get("entity")
        if entry.get("status") != "matched" or not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", entity or ""):
            continue
        prior = attempts.get(ids[0], {})
        try:
            if prior.get("last_error_at"):
                error_age = now - datetime.fromisoformat(prior["last_error_at"])
                if timedelta(0) <= error_age < timedelta(hours=1): continue
            age = now - datetime.fromisoformat(prior["checked_at"])
            cooldown = timedelta(hours=1) if prior["status"] == "error" else timedelta(days=90 if prior["status"] == "resolved" else 30)
            if prior.get("entity") == entity and timedelta(0) <= age < cooldown: continue
        except (KeyError, ValueError, TypeError):
            pass
        due = prior.get("checked_at", "")
        date = min(row.get("candidate_dates") or ["9999-12-31"])
        current = candidates.get(ids[0])
        if current is None or date < current[1]: candidates[ids[0]] = (due, date, entity)
    jobs = sorted(candidates, key=lambda x: (candidates[x][0], candidates[x][1], x))[:budget]
    report = {"selected": len(jobs), "requests": 0, "resolved": 0, "unresolved": 0, "errors": 0, "remaining": max(0, len(candidates) - budget)}
    if not jobs: return result, report
    counts = {}
    for entry in result["artists"].values():
        entity = entry.get("entity")
        if entry.get("status") == "matched" and entity:
            counts[entity] = counts.get(entity, 0) + 1
    ambiguous = [identifier for identifier in jobs if counts[candidates[identifier][2]] > 1]
    for identifier in ambiguous:
        attempts[identifier] = {"entity": candidates[identifier][2], "checked_at": now.isoformat(),
                                "license": LICENSE, "status": "ambiguous", "labels": [], "source_url": None}
    report["unresolved"] += len(ambiguous)
    jobs = [identifier for identifier in jobs if identifier not in ambiguous]
    if not jobs:
        validate_wikidata_cache(result)
        return result, report
    def get(host, params):
        report["requests"] += 1
        return (fetch or _network)(host + "?" + urlencode(params))
    try:
        qids = [candidates[i][2].rsplit("/", 1)[-1] for i in jobs]
        data = get("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "ids": "|".join(qids), "props": "sitelinks", "sitefilter": "enwiki", "format": "json"})
        entities = data["entities"]
        titles = {i: entities[q].get("sitelinks", {}).get("enwiki", {}).get("title") for i, q in zip(jobs, qids)}
        selected = sorted({t for t in titles.values() if isinstance(t, str) and t})
        pages = {}
        if selected:
            pause(1.1)
            data = get("https://en.wikipedia.org/w/api.php", {"action": "query", "prop": "revisions", "rvprop": "content|ids", "rvslots": "main", "titles": "|".join(selected), "format": "json", "formatversion": "2"})
            if data.get("query", {}).get("redirects") or data.get("query", {}).get("normalized"):
                raise ValueError("Unverified article redirect or normalization")
            pages = {p["title"]: p for p in data["query"]["pages"]}
        new_attempts = {}
        for i in jobs:
            entity, title = candidates[i][2], titles[i]
            base = {"entity": entity, "checked_at": now.isoformat(), "license": LICENSE}
            if not title:
                new_attempts[i] = {**base, "status": "no_article", "labels": [], "source_url": None}
            else:
                page = pages.get(title) or {}
                rev = (page.get("revisions") or [{}])[0]
                revid = rev.get("revid")
                content = (rev.get("slots") or {}).get("main", {}).get("content")
                if not isinstance(revid, int) or isinstance(revid, bool) or revid < 1 or not isinstance(content, str):
                    raise ValueError("Missing article revision")
                labels = infobox_genres(content)
                url = "https://en.wikipedia.org/w/index.php?" + urlencode({"title": title, "oldid": revid})
                new_attempts[i] = {**base, "status": "resolved" if labels else "unresolved", "labels": labels, "source_url": url}
            report["resolved" if new_attempts[i]["status"] == "resolved" else "unresolved"] += 1
        attempts.update(new_attempts)
    except Exception:
        # Preserve successful earlier evidence during transient provider failures.
        for i in jobs:
            if attempts.get(i, {}).get("status") == "resolved" and attempts[i].get("entity") == candidates[i][2]:
                attempts[i]["last_error_at"] = now.isoformat()
            else:
                attempts[i] = {"entity": candidates[i][2], "checked_at": now.isoformat(), "license": LICENSE,
                               "status": "error", "labels": [], "source_url": None}
        report.update(resolved=0, unresolved=len(ambiguous), errors=len(jobs))
    validate_wikidata_cache(result)
    return result, report
