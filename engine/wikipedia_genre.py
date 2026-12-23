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

# Public factual-label extraction. Article prose is never retained.
LANGUAGES = ('en', 'fr', 'de', 'es', 'ja')
FACT_ALIASES = {
    'fr': {'rock alternatif': 'alternative rock', 'musique électronique': 'electronic music', 'musique folk': 'folk music', 'musique pop': 'pop music'},
    'de': {'elektronische musik': 'electronic music', 'volksmusik': 'folk music'},
    'es': {'música electrónica': 'electronic music', 'música folk': 'folk music', 'rock alternativo': 'alternative rock'},
    'ja': {'ロック': 'rock', 'ポップ': 'pop', 'ジャズ': 'jazz', 'ブルース': 'blues', 'フォーク': 'folk', 'エレクトロニック': 'electronic music'},
}
INFOBOX_NAMES = {
    'en': {'infobox musical artist'},
    'fr': {'infobox musique (artiste)', 'infobox artiste musical'},
    'de': {'infobox band', 'infobox musiker'},
    'es': {'ficha de artista musical'},
    'ja': {'infobox musician', 'infobox musical artist'},
}
ALBUM_INFOBOX_NAMES = {'en': {'infobox album'}, 'fr': {'infobox album'}, 'de': {'infobox album'}, 'es': {'ficha de álbum', 'ficha de album'}, 'ja': {'infobox album'}}
GENRE_FIELDS = {'genre', 'genres', 'style', 'styles', 'stil', 'stilrichtung', 'género', 'géneros', 'genero', 'ジャンル'}


def factual_infobox_genres(text, language, scope="artist"):
    """Return only exact mapped labels from a recognized artist genre field."""
    names = INFOBOX_NAMES if scope == 'artist' else ALBUM_INFOBOX_NAMES if scope == 'album' else {}
    if language not in names or not isinstance(text, str):
        return []
    pattern = re.compile(r'\{\{\s*([^|{}\n]+)')
    match = pattern.search(text)
    while match and match.group(1).strip().casefold() not in names[language]:
        match = pattern.search(text, match.end())
    if not match:
        return []
    depth, link, index, field, fields = 1, 0, match.end(), [], []
    while index < len(text) and depth:
        pair = text[index:index + 2]
        if pair == '{{': depth += 1
        elif pair == '}}': depth -= 1
        elif pair == '[[': link += 1
        elif pair == ']]': link = max(0, link - 1)
        if depth == 0:
            fields.append(''.join(field)); break
        if text[index] == '|' and depth == 1 and not link:
            fields.append(''.join(field)); field = []
        else:
            field.append(text[index])
        if pair in {'{{', '}}', '[[', ']]'}:
            field.append(text[index + 1]); index += 2
        else: index += 1
    if depth or link:
        return []
    matches = []
    for value in fields:
        name, sep, body = value.partition('=')
        if sep and name.strip().casefold() in GENRE_FIELDS: matches.append(body)
    if len(matches) != 1:
        return []
    value = re.sub(r'<!--.*?-->|<ref\b[^>]*>.*?</ref\s*>|<ref\b[^>]*/\s*>', '', matches[0], flags=re.I | re.S)
    templates = re.findall(r'\{\{\s*([^|}\n]+)', value)
    if any(t.strip().casefold() not in {'flatlist', 'hlist', 'ubl', 'unbulleted list', 'plainlist', 'liste horizontale'} for t in templates):
        return []
    value = re.sub(r'\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]', lambda m: m.group(2) or m.group(1), value)
    value = re.sub(r'\{\{\s*(?:flatlist|hlist|ubl|unbulleted list|plainlist|liste horizontale)\s*\|?', '', value, flags=re.I)
    value = re.sub(r'\}\}|<br\s*/?>|[\n;•*|]', ',', value, flags=re.I)
    if re.search(r'[{}<>\[\]]', value): return []
    result = set()
    for part in value.split(','):
        part = part.strip(" \t'\"・")
        mapped = FACT_ALIASES.get(language, {}).get(part.casefold(), part)
        if mapped and normalize(mapped) in STYLE_MAP: result.add(mapped)
    return sorted(result, key=str.casefold)



def factual_lead_genres(text, artist_name, language):
    """Accept only an exact-name, direct lead description; never influences."""
    if language != 'en' or not isinstance(text, str) or not isinstance(artist_name, str) or not artist_name.strip(): return []
    text = re.sub(r'<!--.*?-->|<ref\b[^>]*>.*?</ref\s*>|<ref\b[^>]*/\s*>', '', text, flags=re.I | re.S)
    cleaned, depth, pos = [], 0, 0
    while pos < len(text):
        pair = text[pos:pos + 2]
        if pair == '{{': depth += 1; pos += 2; continue
        if pair == '}}':
            if not depth: return []
            depth -= 1; pos += 2; continue
        if not depth: cleaned.append(text[pos])
        pos += 1
    if depth: return []
    name = re.escape(artist_name.strip())
    pattern = (r"^\s*'{3}" + name + r"'{3}\s+is\s+an?\s+"
               r"(?:(?:American|British|English|French|Canadian|Australian|Irish|Scottish|Welsh|German|Spanish|Japanese)\s+)?"
               r"(rock|pop|jazz|blues|folk|country|soul|funk|electronic|punk|metal)\s+"
               r"(?:band|musician|singer|artist|group|singer-songwriter)\b")
    match = re.search(pattern, ''.join(cleaned), re.I | re.M)
    return [match.group(1).casefold()] if match else []


def validate_facts(entries, scope='artist'):
    from urllib.parse import urlsplit, parse_qs
    from uuid import UUID
    if not isinstance(entries, dict): raise ValueError('Invalid Wikipedia factual cache')
    for identifier, item in entries.items():
        try:
            if str(UUID(identifier)) != identifier or set(item) != {'entity', 'identity_name', 'wikidata_name', 'checked_at', 'articles'}: raise ValueError
            if not re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*', item['entity']): raise ValueError
            if not all(isinstance(item[k], str) and item[k].strip() for k in ('identity_name', 'wikidata_name')): raise ValueError
            if datetime.fromisoformat(item['checked_at']).tzinfo is None or not isinstance(item['articles'], dict): raise ValueError
            for lang, article in item['articles'].items():
                if lang not in LANGUAGES or set(article) != {'status', 'source_url', 'revision_id', 'labels', 'checked_at', 'scope', 'license', 'method'}: raise ValueError
                if article['status'] not in {'resolved', 'unresolved', 'no_article'} or not isinstance(article['labels'], list) or article['scope'] != scope or article['license'] != LICENSE or article['method'] not in {'infobox', 'lead', 'none'}: raise ValueError
                if any(not isinstance(x, str) or normalize(x) not in STYLE_MAP for x in article['labels']): raise ValueError
                if (article['status'] == 'resolved') != bool(article['labels']): raise ValueError
                if datetime.fromisoformat(article['checked_at']).tzinfo is None: raise ValueError
                if article['status'] == 'no_article':
                    if article['source_url'] is not None or article['revision_id'] is not None: raise ValueError
                else:
                    u = urlsplit(article['source_url']); q = parse_qs(u.query)
                    if u.scheme != 'https' or u.netloc != lang + '.wikipedia.org' or u.path != '/w/index.php' or set(q) != {'title', 'oldid'} or q['oldid'] != [str(article['revision_id'])] or (not isinstance(article['revision_id'], int) or isinstance(article['revision_id'], bool)) or article['revision_id'] < 1: raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError('Invalid Wikipedia factual evidence') from exc
    return entries



def validate_reviewed_identities(document):
    """Owner-reviewed record identities require two independent HTTPS sources."""
    from urllib.parse import urlsplit
    from uuid import UUID
    if not isinstance(document, dict) or set(document) != {'schema_version', 'records'} or document['schema_version'] != 1 or not isinstance(document['records'], dict): raise ValueError('Invalid reviewed identity document')
    for identifier, item in document['records'].items():
        try:
            if str(UUID(identifier)) != identifier or set(item) != {'entity', 'artist_name', 'evidence_urls', 'reviewed_at', 'reviewed_by'}: raise ValueError
            if not re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*', item['entity']) or not isinstance(item['artist_name'], str) or not item['artist_name'].strip() or item['reviewed_by'] != 'Electric Eye Editorial': raise ValueError
            if datetime.fromisoformat(item['reviewed_at']).tzinfo is None or not isinstance(item['evidence_urls'], list) or len(item['evidence_urls']) < 2: raise ValueError
            hosts = set()
            for value in item['evidence_urls']:
                url = urlsplit(value)
                if url.scheme != 'https' or not url.hostname or url.username or url.password or url.port not in (None, 443): raise ValueError
                hosts.add(url.hostname.casefold())
            if len(hosts) < 2: raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError) as exc: raise ValueError('Invalid reviewed Wikipedia identity') from exc
    return document


def identity_key(release, cache):
    """Keep reviewed record identifiers disjoint from MusicBrainz artist IDs."""
    ids = release.get('artist_ids') or []
    if len(ids) == 1: return ids[0]
    if ids: return None
    identifier = release.get('id')
    item = (cache or {}).get('wikipedia_reviewed_identities', {}).get(identifier)
    if not item or identifier in (cache or {}).get('artists', {}): return None
    return identifier


def factual_artist_evidence(release, cache, apple_cache=None):
    from engine.identity import normalize as normalize_artist
    identifier = identity_key(release, cache)
    if not identifier: return []
    entity = resolved_artist_entity(release, cache, apple_cache)
    if not entity: return []
    collection = (cache or {}).get('wikipedia_facts', {})
    entry = collection.get(identifier, {})
    if not entry and not (release.get('artist_ids') or []):
        matches = [item for item in collection.values() if item.get('entity') == entity and isinstance(item.get('identity_name'), str) and normalize_artist(item['identity_name']) == normalize_artist(release['artist'])]
        if len(matches) == 1: entry = matches[0]
    if entry.get('entity') != entity: return []
    if not (isinstance(release.get('artist'), str) and isinstance(entry.get('identity_name'), str) and isinstance(entry.get('wikidata_name'), str) and normalize_artist(release['artist']) == normalize_artist(entry['identity_name']) == normalize_artist(entry['wikidata_name'])): return []
    return [{'label': label, 'source_url': article['source_url'], 'language': lang, 'revision_id': article['revision_id'], 'scope': 'artist'}
            for lang, article in entry.get('articles', {}).items() if article['status'] == 'resolved' for label in article['labels']]


def refresh_facts(releases, cache, *, apple_cache=None, budget=20, now=None, fetch=None, pause=sleep):
    """Enrich existing uniquely identified artists, with per-language revisions."""
    from collections import Counter
    from engine.identity import normalize as normalize_artist
    from engine.runtime_bundle import validate_wikidata_cache
    validate_wikidata_cache(cache)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 20: raise ValueError('Invalid factual genre budget')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError('Timezone required')
    result = deepcopy(cache); facts = result.setdefault('wikipedia_facts', {}); attempts = result.setdefault('wikipedia_facts_attempts', {}); candidates = {}; conflicts = set()
    counts = Counter(x.get('entity') for x in result['artists'].values() if x.get('status') == 'matched')
    for row in releases:
        identifier = identity_key(row, result); name = row.get('artist')
        if not identifier or not isinstance(name, str) or not name.strip(): continue
        entity = resolved_artist_entity(row, result, apple_cache)
        if not entity: continue
        if not (row.get('artist_ids') or []) and factual_artist_evidence(row, result, apple_cache): continue
        prior = facts.get(identifier, {})
        attempt = attempts.get(identifier, {})
        if attempt.get('entity') == entity and attempt.get('retry_after') and datetime.fromisoformat(attempt['retry_after']) > now: continue
        try:
            age = now - datetime.fromisoformat(prior['checked_at'])
            if prior.get('entity') == entity and timedelta(0) <= age < timedelta(days=30): continue
        except (KeyError, ValueError, TypeError): pass
        if identifier in candidates and normalize_artist(candidates[identifier][1]) != normalize_artist(name): conflicts.add(identifier)
        candidates[identifier] = (entity, name, min(row.get('candidate_dates') or ['9999-12-31']))
    for i in conflicts: candidates.pop(i, None)
    jobs = sorted(candidates, key=lambda i: (facts.get(i, {}).get('checked_at', ''), candidates[i][2], i))[:budget]
    report = {'selected': len(jobs), 'requests': 0, 'resolved': 0, 'identity_conflicts': 0, 'languages': {}, 'failure': None}
    if not jobs: return result, report
    if result.get('wikipedia_facts_backoff_until') and datetime.fromisoformat(result['wikipedia_facts_backoff_until']) > now:
        report['failure'] = 'provider_backoff'; return result, report
    def get(host, params):
        report['requests'] += 1; params['maxlag'] = 5
        response = (fetch or _network)(host + '?' + urlencode(params))
        if response.get('error'):
            error = response['error']
            code = error.get('code') if isinstance(error, dict) else None
            report['provider_error_code'] = code if isinstance(code, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,60}', code) else 'unknown'
            raise ValueError('MediaWiki API error')
        return response
    try:
        qids = [candidates[i][0].rsplit('/', 1)[-1] for i in jobs]
        data = get('https://www.wikidata.org/w/api.php', {'action': 'wbgetentities', 'ids': '|'.join(qids), 'props': 'sitelinks|labels|aliases', 'languages': '|'.join(LANGUAGES), 'sitefilter': '|'.join(x + 'wiki' for x in LANGUAGES), 'format': 'json'})
        entities = data['entities']; selected = {}
        for i, q in zip(jobs, qids):
            item = entities.get(q, {}); expected = candidates[i][1]
            names = [x.get('value') for x in item.get('labels', {}).values()]
            names += [x.get('value') for values in item.get('aliases', {}).values() for x in values]
            exact = [x for x in names if isinstance(x, str) and normalize_artist(x) == normalize_artist(expected)]
            if not exact:
                report['identity_conflicts'] += 1
                attempts[i] = {'entity': candidates[i][0], 'status': 'identity_conflict', 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(days=30)).isoformat()}
                continue
            selected[i] = {'entity': candidates[i][0], 'identity_name': expected, 'wikidata_name': exact[0], 'checked_at': now.isoformat(), 'articles': {}}
        for lang in LANGUAGES:
            mapping = {}
            for i in selected:
                title = entities[candidates[i][0].rsplit('/', 1)[-1]].get('sitelinks', {}).get(lang + 'wiki', {}).get('title')
                if isinstance(title, str) and title: mapping[i] = title
                else: selected[i]['articles'][lang] = {'status': 'no_article', 'source_url': None, 'revision_id': None, 'labels': [], 'checked_at': now.isoformat(), 'scope': 'artist', 'license': LICENSE, 'method': 'none'}
            if not mapping: continue
            pause(1.1)
            data = get('https://' + lang + '.wikipedia.org/w/api.php', {'action': 'query', 'prop': 'revisions', 'rvprop': 'content|ids', 'rvslots': 'main', 'titles': '|'.join(sorted(set(mapping.values()))), 'format': 'json', 'formatversion': '2'})
            if data.get('query', {}).get('redirects') or data.get('query', {}).get('normalized'): raise ValueError('Unverified article redirect')
            pages = {p['title']: p for p in data['query']['pages']}
            for i, title in mapping.items():
                rev = ((pages.get(title) or {}).get('revisions') or [{}])[0]; revid = rev.get('revid'); content = (rev.get('slots') or {}).get('main', {}).get('content')
                if not isinstance(revid, int) or isinstance(revid, bool) or revid < 1 or not isinstance(content, str): raise ValueError('Missing revision')
                labels = factual_infobox_genres(content, lang)
                method = 'infobox' if labels else 'none'
                if not labels:
                    labels = factual_lead_genres(content, candidates[i][1], lang)
                    if labels: method = 'lead'
                selected[i]['articles'][lang] = {'status': 'resolved' if labels else 'unresolved', 'source_url': 'https://' + lang + '.wikipedia.org/w/index.php?' + urlencode({'title': title, 'oldid': revid}), 'revision_id': revid, 'labels': labels, 'checked_at': now.isoformat(), 'scope': 'artist', 'license': LICENSE, 'method': method}
                report['languages'][lang] = report['languages'].get(lang, 0) + bool(labels)
        for i, fresh in selected.items():
            previous = facts.get(i, {})
            if previous.get('entity') == fresh['entity'] and normalize_artist(previous.get('identity_name', '')) == normalize_artist(fresh['identity_name']):
                for lang, article in previous.get('articles', {}).items():
                    if article.get('status') == 'resolved' and fresh['articles'].get(lang, {}).get('status') != 'resolved':
                        fresh['articles'][lang] = article
        facts.update(selected)
        for i in selected:
            attempts[i] = {'entity': candidates[i][0], 'status': 'processed', 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(days=30)).isoformat()}
        report['resolved'] = sum(any(a['labels'] for a in entry['articles'].values()) for entry in selected.values())
        validate_facts(facts)
    except Exception as exc:
        from email.utils import parsedate_to_datetime
        delay = timedelta(hours=1)
        retry = getattr(exc, 'headers', {}).get('Retry-After') if getattr(exc, 'headers', None) else None
        if retry:
            try:
                deadline = now + timedelta(seconds=int(retry)) if retry.isdigit() else parsedate_to_datetime(retry)
                if deadline.tzinfo is not None and deadline > now: delay = max(delay, deadline - now)
            except (ValueError, TypeError, OverflowError): pass
        result = deepcopy(cache)
        attempts = result.setdefault('wikipedia_facts_attempts', {})
        for i in jobs:
            attempts[i] = {'entity': candidates[i][0], 'status': 'provider_error', 'checked_at': now.isoformat(), 'retry_after': (now + delay).isoformat()}
        result['wikipedia_facts_backoff_until'] = (now + delay).isoformat()
        failure = {**report, 'resolved': 0, 'failure': type(exc).__name__}
        if isinstance(getattr(exc, 'code', None), int): failure['http_status'] = exc.code
        return result, failure
    return result, report


def validate_album_facts(entries):
    if not isinstance(entries, dict): raise ValueError('Invalid Wikipedia album facts')
    for group, entry in entries.items():
        if not isinstance(entry, dict) or set(entry) != {'entity', 'identity_name', 'wikidata_name', 'checked_at', 'articles', 'artist_entity', 'artist_name', 'artist_wikidata_name'}:
            raise ValueError('Invalid Wikipedia album fact entry')
        if not re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*', entry['artist_entity'] or '') or not all(isinstance(entry[k], str) and entry[k].strip() for k in ('artist_name', 'artist_wikidata_name')):
            raise ValueError('Invalid Wikipedia album artist identity')
        validate_facts({group: {k: entry[k] for k in ('entity', 'identity_name', 'wikidata_name', 'checked_at', 'articles')}}, scope='album')
    return entries


def factual_album_evidence(release, cache, apple_cache=None):
    from engine.identity import normalize as normalize_artist
    group = release.get('release_group_id'); identifier = identity_key(release, cache)
    item = (cache or {}).get('wikipedia_album_facts', {}).get(group, {})
    if not identifier or release.get('edition', 'original') != 'original' or not item: return []
    entity = resolved_artist_entity(release, cache, apple_cache)
    if not entity or item.get('artist_entity') != entity: return []
    if not all(isinstance(x, str) and x.strip() for x in (release.get('artist'), release.get('title'), item.get('identity_name'), item.get('wikidata_name'), item.get('artist_name'), item.get('artist_wikidata_name'))): return []
    if not (normalize_artist(release['artist']) == normalize_artist(item['artist_name']) == normalize_artist(item['artist_wikidata_name']) and normalize_artist(release['title']) == normalize_artist(item['identity_name']) == normalize_artist(item['wikidata_name'])): return []
    return [{'label': label, 'source_url': article['source_url'], 'language': lang, 'revision_id': article['revision_id'], 'scope': 'album'}
            for lang, article in item.get('articles', {}).items() if article['status'] == 'resolved' for label in article['labels']]


def refresh_album_facts(releases, cache, *, apple_cache=None, budget=20, now=None, fetch=None, pause=sleep):
    """Find exact album QIDs via release-group and artist IDs; cache factual labels."""
    from collections import Counter
    from urllib.parse import urlencode
    from uuid import UUID
    from engine.identity import normalize as normalize_artist
    from engine.runtime_bundle import validate_wikidata_cache
    validate_wikidata_cache(cache)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 20: raise ValueError('Invalid Wikipedia album budget')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError('Timezone required')
    result = deepcopy(cache); facts = result.setdefault('wikipedia_album_facts', {}); attempts = result.setdefault('wikipedia_album_attempts', {})
    counts = Counter(x.get('entity') for x in result['artists'].values() if x.get('status') == 'matched')
    candidates = {}; conflicts = set()
    for row in releases:
        identifier = identity_key(row, result); group = row.get('release_group_id'); name = row.get('artist'); title = row.get('title')
        try:
            if str(UUID(group)) != group: continue
        except (ValueError, TypeError, AttributeError): continue
        if not identifier or row.get('edition', 'original') != 'original' or not isinstance(name, str) or not name.strip() or not isinstance(title, str) or not title.strip(): continue
        entity = resolved_artist_entity(row, result, apple_cache)
        if not entity: continue
        prior = attempts.get(group, {})
        if prior.get('retry_after') and datetime.fromisoformat(prior['retry_after']) > now: continue
        if group in facts and now - datetime.fromisoformat(facts[group]['checked_at']) < timedelta(days=30): continue
        pair = (entity, name, title, min(row.get('candidate_dates') or ['9999-12-31']))
        if group in candidates and candidates[group][:3] != pair[:3]: conflicts.add(group)
        candidates[group] = pair
    for group in conflicts: candidates.pop(group, None)
    jobs = sorted(candidates, key=lambda g: (attempts.get(g, {}).get('checked_at', ''), candidates[g][3], g))[:budget]
    report = {'selected': len(jobs), 'requests': 0, 'resolved': 0, 'identity_conflicts': 0, 'languages': {}, 'failure': None}
    if not jobs: return result, report
    if result.get('wikipedia_facts_backoff_until') and datetime.fromisoformat(result['wikipedia_facts_backoff_until']) > now:
        report['failure'] = 'provider_backoff'; return result, report
    def get(url):
        report['requests'] += 1
        data = (fetch or _network)(url)
        if isinstance(data, dict) and data.get('error'): raise ValueError('MediaWiki API error')
        return data
    def api(host, params):
        params['maxlag'] = 5
        return get(host + '?' + urlencode(params))
    try:
        values = ' '.join('("' + group + '" wd:' + candidates[group][0].rsplit('/', 1)[-1] + ')' for group in jobs)
        query = ('SELECT ?gid ?album ?artist ?artistLabel WHERE { VALUES (?gid ?artist) { ' + values + ' } '
                 '?album wdt:P436 ?gid; wdt:P175 ?artist. SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 100')
        data = get('https://query.wikidata.org/sparql?' + urlencode({'query': query, 'format': 'json'}))
        rows = data['results']['bindings']
        if not isinstance(rows, list) or len(rows) >= 100: raise ValueError('Incomplete album identity response')
        found = {g: set() for g in jobs}
        for row in rows:
            group = row['gid']['value']; entity = row['artist']['value'].replace('http://', 'https://'); q = row['album']['value'].replace('http://', 'https://'); name = row['artistLabel']['value']
            if group not in found or entity != candidates[group][0] or not re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*', q): raise ValueError('Invalid album identity result')
            if normalize_artist(name) == normalize_artist(candidates[group][1]): found[group].add((q, name))
        selected = {g: next(iter(x)) for g, x in found.items() if len(x) == 1}
        for g in jobs:
            if g not in selected: attempts[g] = {'status': 'identity_unresolved', 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(days=30)).isoformat()}
        if not selected:
            return result, report
        pause(1.1)
        qids = sorted({q.rsplit('/', 1)[-1] for q, _ in selected.values()})
        data = api('https://www.wikidata.org/w/api.php', {'action': 'wbgetentities', 'ids': '|'.join(qids), 'props': 'sitelinks|labels|aliases', 'languages': '|'.join(LANGUAGES), 'sitefilter': '|'.join(x + 'wiki' for x in LANGUAGES), 'format': 'json'})
        entities = data['entities']; accepted = {}
        for group, (album, artist_label) in selected.items():
            obj = entities.get(album.rsplit('/', 1)[-1], {}); names = [x.get('value') for x in obj.get('labels', {}).values()]
            names += [x.get('value') for values in obj.get('aliases', {}).values() for x in values]
            exact = [x for x in names if isinstance(x, str) and normalize_artist(x) == normalize_artist(candidates[group][2])]
            if not exact:
                report['identity_conflicts'] += 1; attempts[group] = {'status': 'identity_unresolved', 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(days=30)).isoformat()}; continue
            accepted[group] = {'entity': album, 'identity_name': candidates[group][2], 'wikidata_name': exact[0], 'checked_at': now.isoformat(), 'articles': {}, 'artist_entity': candidates[group][0], 'artist_name': candidates[group][1], 'artist_wikidata_name': artist_label}
        for lang in LANGUAGES:
            mapping = {}
            for group, item in accepted.items():
                title = entities[item['entity'].rsplit('/', 1)[-1]].get('sitelinks', {}).get(lang + 'wiki', {}).get('title')
                if isinstance(title, str) and title: mapping[group] = title
                else: item['articles'][lang] = {'status': 'no_article', 'source_url': None, 'revision_id': None, 'labels': [], 'checked_at': now.isoformat(), 'scope': 'album', 'license': LICENSE, 'method': 'none'}
            if not mapping: continue
            pause(1.1)
            data = api('https://' + lang + '.wikipedia.org/w/api.php', {'action': 'query', 'prop': 'revisions', 'rvprop': 'content|ids', 'rvslots': 'main', 'titles': '|'.join(sorted(set(mapping.values()))), 'format': 'json', 'formatversion': '2'})
            if data.get('query', {}).get('redirects') or data.get('query', {}).get('normalized'): raise ValueError('Unverified article redirect')
            pages = {p['title']: p for p in data['query']['pages']}
            for group, title in mapping.items():
                rev = ((pages.get(title) or {}).get('revisions') or [{}])[0]; revid = rev.get('revid'); content = (rev.get('slots') or {}).get('main', {}).get('content')
                if not isinstance(revid, int) or isinstance(revid, bool) or revid < 1 or not isinstance(content, str): raise ValueError('Missing revision')
                labels = factual_infobox_genres(content, lang, scope='album')
                accepted[group]['articles'][lang] = {'status': 'resolved' if labels else 'unresolved', 'source_url': 'https://' + lang + '.wikipedia.org/w/index.php?' + urlencode({'title': title, 'oldid': revid}), 'revision_id': revid, 'labels': labels, 'checked_at': now.isoformat(), 'scope': 'album', 'license': LICENSE, 'method': 'infobox' if labels else 'none'}
                report['languages'][lang] = report['languages'].get(lang, 0) + bool(labels)
        for group, item in accepted.items():
            previous = facts.get(group, {})
            if previous.get('entity') == item['entity'] and previous.get('artist_entity') == item['artist_entity']:
                for lang, article in previous.get('articles', {}).items():
                    if article.get('status') == 'resolved' and item['articles'].get(lang, {}).get('status') != 'resolved': item['articles'][lang] = article
            facts[group] = item
            attempts[group] = {'status': 'processed', 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(days=30)).isoformat()}
        report['resolved'] = sum(any(a['labels'] for a in item['articles'].values()) for item in accepted.values())
        validate_album_facts(facts)
    except Exception as exc:
        from email.utils import parsedate_to_datetime
        delay = timedelta(hours=1)
        retry = getattr(exc, 'headers', {}).get('Retry-After') if getattr(exc, 'headers', None) else None
        if retry:
            try:
                deadline = now + timedelta(seconds=int(retry)) if retry.isdigit() else parsedate_to_datetime(retry)
                if deadline.tzinfo is not None and deadline > now: delay = max(delay, deadline - now)
            except (ValueError, TypeError, OverflowError): pass
        result = deepcopy(cache); attempts = result.setdefault('wikipedia_album_attempts', {})
        for group in jobs: attempts[group] = {'status': 'provider_error', 'checked_at': now.isoformat(), 'retry_after': (now + delay).isoformat()}
        result['wikipedia_facts_backoff_until'] = (now + delay).isoformat()
        return result, {**report, 'resolved': 0, 'failure': type(exc).__name__}
    return result, report


def resolved_artist_entity(release, cache, apple_cache=None):
    """Use a unique MBID crosswalk or an independently verified Apple crosswalk."""
    from engine.apple_evidence import verified_artist
    from engine.identity import normalize as normalize_artist
    from urllib.parse import urlsplit
    ids = release.get('artist_ids') or []
    if not ids:
        identifier = identity_key(release, cache)
        reviewed = (cache or {}).get('wikipedia_reviewed_identities', {}).get(identifier, {})
        if not identifier or not isinstance(release.get('artist'), str) or not isinstance(reviewed.get('artist_name'), str) or normalize_artist(release['artist']) != normalize_artist(reviewed['artist_name']): return None
        return reviewed.get('entity')
    if len(ids) != 1: return None
    identifier = ids[0]; current = (cache or {}).get('artists', {}).get(identifier, {})
    entity = current.get('entity') if current.get('status') == 'matched' else None
    prior_crosswalk = (cache or {}).get('wikipedia_identity_crosswalks', {}).get(identifier, {})
    if entity and prior_crosswalk.get('entity') and prior_crosswalk['entity'] != entity: return None
    if not entity:
        cross = (cache or {}).get('wikipedia_identity_crosswalks', {}).get(identifier, {})
        url = verified_artist(release, apple_cache, cache)
        artist_id = cross.get('apple_artist_id')
        if not (url and isinstance(artist_id, int) and not isinstance(artist_id, bool) and urlsplit(url).path == '/fr/artist/id' + str(artist_id) and isinstance(release.get('artist'), str) and isinstance(cross.get('identity_name'), str) and isinstance(cross.get('wikidata_name'), str) and normalize_artist(release['artist']) == normalize_artist(cross['identity_name']) == normalize_artist(cross['wikidata_name'])):
            return None
        owners = {i for collection in ('artists', 'wikidata_artists') for i, item in (apple_cache or {}).get(collection, {}).items() if item.get('artist_id') == artist_id}
        if owners != {identifier}: return None
        entity = cross.get('entity')
    if not isinstance(entity, str) or not re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*', entity): return None
    others = [(i, x.get('entity')) for i, x in (cache or {}).get('artists', {}).items() if x.get('status') == 'matched']
    others += [(i, x.get('entity')) for i, x in (cache or {}).get('wikipedia_identity_crosswalks', {}).items()]
    if any(i != identifier and value == entity for i, value in others): return None
    return entity


def refresh_apple_identities(releases, cache, apple_cache, *, budget=40, now=None, fetch=None):
    """Resolve Wikidata via existing verified Apple IDs, never name alone."""
    from collections import Counter, defaultdict
    from engine.apple_evidence import verified_artist
    from engine.identity import normalize as normalize_artist
    from engine.runtime_bundle import validate_apple_cache, validate_wikidata_cache
    from urllib.parse import urlsplit
    from uuid import UUID
    validate_wikidata_cache(cache); validate_apple_cache(apple_cache)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 40: raise ValueError('Invalid identity budget')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError('Timezone required')
    result = deepcopy(cache); attempts = result.setdefault('wikipedia_identity_attempts', {}); crosswalks = result.setdefault('wikipedia_identity_crosswalks', {}); candidates = {}; conflicts = set()
    for row in releases:
        ids = row.get('artist_ids') or []; name = row.get('artist')
        if len(ids) != 1 or not isinstance(name, str) or not name.strip(): continue
        i = ids[0]
        try:
            if str(UUID(i)) != i: continue
        except (ValueError, TypeError, AttributeError): continue
        if resolved_artist_entity(row, result, apple_cache): continue
        prior = attempts.get(i, {})
        if prior.get('retry_after') and datetime.fromisoformat(prior['retry_after']) > now: continue
        url = verified_artist(row, apple_cache, result)
        match = re.fullmatch(r'/fr/artist/id([1-9][0-9]*)', urlsplit(url).path) if url else None
        if not match: continue
        apple_id = match.group(1)
        if i in candidates and (candidates[i][0] != apple_id or normalize_artist(candidates[i][1]) != normalize_artist(name)): conflicts.add(i)
        candidates[i] = (apple_id, name, min(row.get('candidate_dates') or ['9999-12-31']))
    for i in conflicts: candidates.pop(i, None)
    owners = defaultdict(set)
    for collection in ('artists', 'wikidata_artists'):
        for owner, entry in apple_cache.get(collection, {}).items():
            value = entry.get('artist_id')
            if isinstance(value, int) and not isinstance(value, bool) and value > 0: owners[str(value)].add(owner)
    id_counts = Counter(value[0] for value in candidates.values())
    candidates = {i: value for i, value in candidates.items() if id_counts[value[0]] == 1 and owners[value[0]] == {i}}
    jobs = sorted(candidates, key=lambda i: (attempts.get(i, {}).get('checked_at', ''), candidates[i][2], i))[:budget]
    report = {'selected': len(jobs), 'requests': 0, 'matched': 0, 'ambiguous': 0, 'failure': None}
    if not jobs: return result, report
    if result.get('wikipedia_facts_backoff_until') and datetime.fromisoformat(result['wikipedia_facts_backoff_until']) > now:
        report['failure'] = 'provider_backoff'; return result, report
    values = ' '.join('"' + candidates[i][0] + '"' for i in jobs)
    query = ('SELECT ?apple ?artist ?artistLabel ?mbid WHERE { VALUES ?apple { ' + values + ' } '
             '?artist wdt:P2850 ?apple. OPTIONAL { ?artist wdt:P434 ?mbid. } '
             'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 500')
    url = 'https://query.wikidata.org/sparql?' + urlencode({'query': query, 'format': 'json'})
    try:
        report['requests'] = 1
        data = (fetch or _network)(url); rows = data['results']['bindings']
        if not isinstance(rows, list) or len(rows) >= 500: raise ValueError('Incomplete identity response')
        by_apple = {candidates[i][0]: i for i in jobs}; groups = {i: defaultdict(lambda: {'names': set(), 'mbids': set()}) for i in jobs}
        for row in rows:
            apple = row['apple']['value']; entity = row['artist']['value'].replace('http://', 'https://'); label = row['artistLabel']['value']
            if apple not in by_apple or not re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*', entity) or not isinstance(label, str): raise ValueError('Invalid identity response')
            target = groups[by_apple[apple]][entity]; target['names'].add(label)
            if row.get('mbid'): target['mbids'].add(row['mbid']['value'])
        existing = {x.get('entity') for x in result['artists'].values() if x.get('status') == 'matched'} | {x.get('entity') for x in crosswalks.values()}
        for i in jobs:
            entities = groups[i]; accepted = []
            for entity, item in entities.items():
                if (entity not in existing and any(normalize_artist(x) == normalize_artist(candidates[i][1]) for x in item['names']) and (not item['mbids'] or item['mbids'] == {i})):
                    accepted.append(entity)
            if len(entities) == 1 and len(accepted) == 1:
                entity = accepted[0]; existing.add(entity)
                name = sorted(x for x in entities[entity]['names'] if normalize_artist(x) == normalize_artist(candidates[i][1]))[0]
                crosswalks[i] = {'entity': entity, 'apple_artist_id': int(candidates[i][0]), 'identity_name': candidates[i][1], 'wikidata_name': name, 'checked_at': now.isoformat()}
                state = 'matched'; report['matched'] += 1
            else:
                state = 'ambiguous' if entities else 'not_found'; report['ambiguous'] += bool(entities)
            attempts[i] = {'status': state, 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(days=30)).isoformat()}
        validate_wikidata_cache(result)
    except Exception as exc:
        from email.utils import parsedate_to_datetime
        delay = timedelta(hours=1); retry = getattr(exc, 'headers', {}).get('Retry-After') if getattr(exc, 'headers', None) else None
        if retry:
            try:
                deadline = now + timedelta(seconds=int(retry)) if retry.isdigit() else parsedate_to_datetime(retry)
                if deadline.tzinfo is not None and deadline > now: delay = max(delay, deadline - now)
            except (ValueError, TypeError, OverflowError): pass
        result = deepcopy(cache); attempts = result.setdefault('wikipedia_identity_attempts', {})
        for i in jobs: attempts[i] = {'status': 'provider_error', 'checked_at': now.isoformat(), 'retry_after': (now + delay).isoformat()}
        result['wikipedia_facts_backoff_until'] = (now + delay).isoformat()
        report.update(matched=0, failure=type(exc).__name__)
    return result, report
