"""Bounded CC0 genre evidence from past solo albums of identified artists."""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.genres import STYLE_MAP, normalize
from engine.identity import normalize as normalize_artist
from engine.metadata_refresh import USER_AGENT
from engine.wikidata_evidence import style_label

ENTITY = re.compile(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*\Z')


def refresh(releases, cache, *, budget=20, now=None, fetch=None):
    from engine.runtime_bundle import validate_wikidata_cache
    validate_wikidata_cache(cache)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 40:
        raise ValueError('Invalid historical genre budget')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('Timestamp must be timezone aware')
    result = deepcopy(cache)
    history = result.setdefault('historical', {})
    artists = result['artists']
    counts = Counter(x.get('entity') for x in artists.values() if x.get('status') == 'matched')
    candidates = {}
    ambiguous = set()
    for row in releases:
        ids = row.get('artist_ids') or []
        if len(ids) != 1:
            continue
        identifier = ids[0]
        current = artists.get(identifier, {})
        entity = current.get('entity') or ''
        if current.get('status') != 'matched' or not ENTITY.fullmatch(entity) or counts[entity] != 1:
            continue
        if any(normalize(style_label(label)) in STYLE_MAP for label in current.get('labels', [])):
            continue
        previous = history.get(identifier)
        if previous and previous['entity'] == entity and 'identity_name' in previous and now - datetime.fromisoformat(previous['checked_at']) < timedelta(days=30):
            continue
        dates = [d for d in (row.get('candidate_dates') or []) if isinstance(d, str)]
        name = row.get('artist')
        if not isinstance(name, str) or not name.strip():
            continue
        if identifier in candidates and normalize_artist(candidates[identifier][2]) != normalize_artist(name):
            ambiguous.add(identifier)
        candidates[identifier] = (entity, min(dates, default='9999-12-31'), name)
    for identifier in ambiguous:
        candidates.pop(identifier, None)
    chosen = sorted(candidates, key=lambda x: (history.get(x, {}).get('checked_at', ''), candidates[x][1], x))[:budget]
    if not chosen:
        return result, {'requested_artists': 0, 'artists_with_supported_genres': 0}
    mapping = {candidates[identifier][0]: identifier for identifier in chosen}
    values = ' '.join('wd:' + candidates[i][0].rsplit('/', 1)[-1] for i in chosen)
    query = ('SELECT ?artist ?artistLabel ?album ?genreLabel WHERE { VALUES ?artist { ' + values + ' } '
             '?album wdt:P175 ?artist; wdt:P31 wd:Q482994; wdt:P136 ?genre; wdt:P577 ?date. '
             'FILTER(?date < NOW()) FILTER NOT EXISTS { ?album wdt:P175 ?other. FILTER(?other != ?artist) } '
             'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 500')
    url = 'https://query.wikidata.org/sparql?' + urlencode({'query': query, 'format': 'json'})
    def network(url):
        with urlopen(Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/sparql-results+json'}), timeout=30) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError('Wikidata response too large')
            return json.loads(raw)
    try:
        rows = (fetch or network)(url)['results']['bindings']
        if not isinstance(rows, list) or len(rows) >= 500:
            raise ValueError('Incomplete historical genre response')
        grouped = {identifier: defaultdict(set) for identifier in chosen}
        identity_labels = {identifier: set() for identifier in chosen}
        for row in rows:
            entity = row['artist']['value'].replace('http://', 'https://')
            album = row['album']['value'].replace('http://', 'https://')
            label = row['genreLabel']['value']
            artist_label = row['artistLabel']['value']
            if entity not in mapping or not ENTITY.fullmatch(album) or not isinstance(label, str) or not label.strip() or len(label) > 200:
                raise ValueError('Invalid historical genre evidence')
            if not isinstance(artist_label, str) or not artist_label.strip():
                raise ValueError('Missing artist label')
            identifier = mapping[entity]
            identity_labels[identifier].add(artist_label.strip())
            if normalize_artist(artist_label) == normalize_artist(candidates[identifier][2]):
                grouped[identifier][album].add(label.strip())
        supported = 0
        for identifier in chosen:
            albums = [{'entity': album, 'labels': sorted(labels)} for album, labels in sorted(grouped[identifier].items())]
            labels = identity_labels[identifier]
            wiki_name = next(iter(labels)) if len(labels) == 1 else None
            if not wiki_name or normalize_artist(wiki_name) != normalize_artist(candidates[identifier][2]):
                albums = []
            history[identifier] = {'entity': candidates[identifier][0], 'checked_at': now.isoformat(), 'albums': albums,
                                   'identity_name': candidates[identifier][2], 'wikidata_name': wiki_name}
            counts_by_style = Counter(normalize(style_label(label)) for a in albums for label in set(a['labels']))
            supported += any(count >= 2 and style in STYLE_MAP for style, count in counts_by_style.items())
        validate_wikidata_cache(result)
        return result, {'requested_artists': len(chosen), 'artists_with_supported_genres': supported}
    except Exception as exc:
        # Never turn an outage or truncated response into a negative result.
        return deepcopy(cache), {'requested_artists': len(chosen), 'artists_with_supported_genres': 0,
                                 'failure': type(exc).__name__, 'http_status': getattr(exc, 'code', None)}
