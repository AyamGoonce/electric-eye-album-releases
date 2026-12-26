"""Bounded, identity-bound Every Noise research; publication is rights-gated.

The caller must separately establish permission before retaining this cache.
Never put it in the public preview branch or an unapproved runtime bundle.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import urlsplit
from uuid import UUID

from engine.genres import STYLE_MAP, normalize
from engine.discogs_genre import name_key
from engine.apple_wikidata import _values
from engine.wikipedia_genre import resolved_artist_entity

SPOTIFY = re.compile(r'[A-Za-z0-9]{22}')
SOURCE = 'Every Noise at Once'
UMBRELLAS = ('rock', 'metal', 'jazz', 'blues', 'country', 'folk', 'pop', 'soul', 'funk', 'electronic', 'hip hop')


def supported_labels(labels):
    """Use reviewed exact styles, then explicit umbrella words in genre labels."""
    result = set()
    for label in labels:
        key = normalize(label)
        if key in STYLE_MAP:
            result.add(label)
            continue
        for family in UMBRELLAS:
            if re.search(r'(?<!\w)' + re.escape(family) + r'(?!\w)', key):
                result.add(family)
    return sorted(result)


def wikidata_bindings(releases, wiki, entities, apple=None):
    """Accept only existing unique Wikidata identities with matching P434/P1902."""
    bindings = {}
    for row in releases:
        ids = row.get('artist_ids') or []
        if len(ids) != 1:
            continue
        mbid = ids[0]
        try:
            if str(UUID(mbid)) != mbid: continue
        except (ValueError, TypeError, AttributeError):
            continue
        entity_url = resolved_artist_entity(row, wiki, apple)
        qid = (entity_url or '').rsplit('/', 1)[-1]
        entity = entities.get(qid, {})
        if entity.get('id') != qid or _values(entity, 'P434') != {mbid}: continue
        ids_found = _values(entity, 'P1902')
        if len(ids_found) != 1: continue
        spotify = next(iter(ids_found))
        if not SPOTIFY.fullmatch(spotify): continue
        candidate = {'spotify_id': spotify, 'identity_name': row.get('artist'),
                     'identity_url': entity_url, 'identity_type': 'wikidata'}
        if mbid in bindings and bindings[mbid] != candidate:
            bindings[mbid] = None
        elif mbid not in bindings:
            bindings[mbid] = candidate
    return _unique(bindings)


def musicbrainz_binding(row, payload):
    """A core URL relationship is accepted only for the exact MBID and name."""
    ids = row.get('artist_ids') or []
    if len(ids) != 1 or payload.get('id') != ids[0] or not name_key(row.get('artist')) or name_key(row.get('artist')) != name_key(payload.get('name')):
        return None
    found = set()
    for rel in payload.get('relations', []):
        if not isinstance(rel, dict) or rel.get('type') not in {'streaming', 'free streaming', 'paid streaming'}: continue
        url = urlsplit((rel.get('url') or {}).get('resource') or '')
        match = re.fullmatch(r'/artist/([A-Za-z0-9]{22})/?', url.path)
        if url.scheme == 'https' and url.hostname == 'open.spotify.com' and match:
            found.add(match.group(1))
    if len(found) != 1: return None
    return {'spotify_id': next(iter(found)), 'identity_name': row['artist'],
            'identity_url': 'https://musicbrainz.org/artist/' + ids[0], 'identity_type': 'musicbrainz'}


def _unique(bindings):
    counts = {}
    for item in bindings.values():
        if item: counts[item['spotify_id']] = counts.get(item['spotify_id'], 0) + 1
    return {key: item for key, item in bindings.items() if item and counts[item['spotify_id']] == 1}


def refresh(bindings, cache, *, enabled=False, budget=20, now=None, fetch=None):
    """Process at most one batch; failures never replace successful evidence."""
    if not isinstance(cache, dict) or cache.get('schema_version') != 1 or not isinstance(cache.get('artists'), dict):
        raise ValueError('Invalid Every Noise research cache')
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 20:
        raise ValueError('Invalid Every Noise budget')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError('Timezone required')
    result = deepcopy(cache)
    report = {'enabled': bool(enabled), 'requested': 0, 'matched': 0, 'unresolved': 0, 'pending': 0, 'failure': None}
    if not enabled: return result, report
    if result.get('backoff_until', '') > now.isoformat():
        report['failure'] = 'provider_backoff'; return result, report
    unique = _unique(bindings)
    attempts = result.setdefault('attempts', {})
    jobs = []
    for mbid, binding in unique.items():
        try:
            if str(UUID(mbid)) != mbid or not SPOTIFY.fullmatch(binding['spotify_id']): continue
        except (ValueError, TypeError, KeyError, AttributeError): continue
        old = result['artists'].get(mbid, {})
        attempt = attempts.get(mbid, {})
        if attempt.get('binding') == binding and attempt.get('retry_after', '') > now.isoformat(): continue
        if old.get('binding') == binding and old.get('retry_after', '') > now.isoformat(): continue
        jobs.append((mbid, binding))
    jobs.sort(key=lambda job: (result['artists'].get(job[0], {}).get('checked_at', ''), job[0]))
    selected = jobs[:budget]; report['pending'] = len(jobs)-len(selected)
    if not selected: return result, report
    report['requested'] = len(selected)
    try:
        if fetch is None:
            from urllib.request import Request, urlopen
            from engine.metadata_refresh import USER_AGENT
            def fetch(url):
                with urlopen(Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}), timeout=20) as response:
                    body = response.read(500001)
                    if len(body) > 500000: raise ValueError('Response too large')
                    import json
                    return json.loads(body)
        payload = fetch('https://everynoise.com/api/' + ','.join(binding['spotify_id'] for _, binding in selected))
        if not isinstance(payload, dict) or set(payload) != {b['spotify_id'] for _, b in selected}:
            raise ValueError('Unexpected response identities')
        for mbid, binding in selected:
            labels = payload.get(binding['spotify_id'], [])
            if not isinstance(labels, list) or len(labels) > 100 or any(not isinstance(x, str) or not x.strip() or len(x) > 100 for x in labels):
                raise ValueError('Invalid response genres')
        for mbid, binding in selected:
            labels = sorted(set(payload.get(binding['spotify_id'], [])))
            old = result['artists'].get(mbid, {})
            attempts[mbid] = {'binding': binding, 'checked_at': now.isoformat(),
                              'retry_after': (now + timedelta(days=180 if labels else 30)).isoformat(),
                              'status': 'matched' if labels else 'not_found'}
            if not labels and old.get('labels') and old.get('binding') == binding:
                report['unresolved'] += 1
                continue
            result['artists'][mbid] = {'binding': binding, 'labels': labels, 'checked_at': now.isoformat(),
                                      'retry_after': (now + timedelta(days=180 if labels else 30)).isoformat(),
                                      'source': SOURCE, 'rights_status': 'pending', 'scope': 'artist'}
            report['matched' if labels else 'unresolved'] += 1
    except Exception as exc:
        result['backoff_until'] = (now + timedelta(hours=1)).isoformat()
        report['failure'] = type(exc).__name__
    return result, report


def public_evidence(release, cache, *, enabled=False, clearance=None, verified_bindings=None):
    """Fail closed until the source has explicit publication clearance."""
    if not enabled or not isinstance(clearance, dict) or clearance.get('source') != SOURCE or clearance.get('publication_approved') is not True:
        return []
    basis = urlsplit(clearance.get('basis_url') or '')
    if basis.scheme != 'https' or not basis.netloc: return []
    ids = release.get('artist_ids') or []
    if len(ids) != 1: return []
    item = (cache or {}).get('artists', {}).get(ids[0], {})
    binding = item.get('binding', {})
    if not binding or (verified_bindings or {}).get(ids[0]) != binding or name_key(binding.get('identity_name')) != name_key(release.get('artist')): return []
    return [{'label': label, 'scope': 'artist', 'audited': True,
             'source_url': 'https://everynoise.com/api/' + binding['spotify_id'],
             'provider': SOURCE, 'rights_basis': clearance['basis_url']}
            for label in supported_labels(item.get('labels', []))]


def purge(cache):
    """Remove only this source's facts, including failures and retry state."""
    if not isinstance(cache, dict) or cache.get('schema_version') != 1: raise ValueError('Invalid cache')
    return {'schema_version': 1, 'artists': {}}


def maintain(releases, wiki, cache, *, apple=None, enabled=False, budget=20, now=None, fetch_wiki=None, fetch_mb=None, fetch_genres=None):
    """One bounded identity request and one direct-artist genre request.

    Callers must store this isolated cache only under an approved private
    retention policy. No results are added to the shared Wikidata cache.
    """
    from urllib.parse import urlencode
    from engine.metadata_refresh import USER_AGENT
    from urllib.request import Request, urlopen
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError('Timezone required')
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 20: raise ValueError('Invalid budget')
    out = deepcopy(cache)
    report = {'enabled': bool(enabled), 'identity_requests': 0, 'identity_matched': 0,
              'identity_pending': 0, 'genre': None, 'failure': None}
    if not enabled: return out, report
    identities = out.setdefault('identities', {})
    attempts = out.setdefault('identity_attempts', {})
    jobs = {}
    artist_names = {}
    conflicts = set()
    for row in releases:
        ids = row.get('artist_ids') or []
        if len(ids) != 1: continue
        mbid = ids[0]
        try:
            if str(UUID(mbid)) != mbid: continue
        except (ValueError, TypeError, AttributeError): continue
        name = name_key(row.get('artist'))
        if not name or (mbid in artist_names and artist_names[mbid] != name):
            conflicts.add(mbid)
        artist_names.setdefault(mbid, name)
        entity = resolved_artist_entity(row, wiki, apple)
        if not entity: continue
        if mbid in jobs and jobs[mbid][1] != entity:
            conflicts.add(mbid)
        elif mbid not in jobs: jobs[mbid] = (row, entity)
    jobs = {k:v for k,v in jobs.items() if k not in conflicts}
    due = []
    for mbid,(row,entity) in jobs.items():
        known=identities.get(mbid, {})
        if known.get('identity_url') == entity and name_key(known.get('identity_name')) == name_key(row.get('artist')): continue
        old=attempts.get(mbid, {})
        if old.get('entity') == entity and old.get('retry_after','') > now.isoformat(): continue
        due.append((mbid,row,entity))
    due.sort(key=lambda x:(attempts.get(x[0],{}).get('checked_at',''), x[0]))
    selected=due[:budget];report['identity_pending']=len(due)-len(selected)
    if selected and out.get('identity_backoff_until','') <= now.isoformat():
        qids=sorted({entity.rsplit('/',1)[-1] for _,_,entity in selected})
        url='https://www.wikidata.org/w/api.php?'+urlencode({'action':'wbgetentities','ids':'|'.join(qids),'props':'claims','format':'json'})
        def network(url):
            with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/json'}),timeout=25) as response:
                raw=response.read(2000001)
                if len(raw)>2000000:raise ValueError('Wikidata response too large')
                import json
                return json.loads(raw)
        try:
            data=(fetch_wiki or network)(url)
            entities=data['entities']
            if not isinstance(entities,dict) or any(q not in entities for q in qids):raise ValueError('Incomplete Wikidata response')
            found=wikidata_bindings([row for _,row,_ in selected],wiki,entities,apple)
            for mbid,row,entity in selected:
                item=found.get(mbid)
                if item: identities[mbid]=item
                attempts[mbid]={'entity':entity,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=180 if item else 30)).isoformat()}
            report['identity_requests']=1;report['identity_matched']=len(found)
        except Exception as exc:
            out['identity_backoff_until']=(now+timedelta(hours=1)).isoformat()
            report['identity_requests']=1;report['failure']=type(exc).__name__
    # One MusicBrainz core relationship lookup is a bounded fallback when no
    # usable Wikidata identity exists. Honour the shared provider circuit.
    mb_attempts=out.setdefault('musicbrainz_attempts',{})
    missing=[]
    for row in releases:
        ids=row.get('artist_ids') or []
        if len(ids)!=1 or ids[0] in identities or ids[0] in conflicts:continue
        try:
            if str(UUID(ids[0]))!=ids[0]:continue
        except (ValueError,TypeError,AttributeError):continue
        if mb_attempts.get(ids[0],{}).get('retry_after','')<=now.isoformat():missing.append(row)
    if missing and max(out.get('musicbrainz_backoff_until',''), wiki.get('discogs_core_backoff_until','')) <= now.isoformat():
        row=sorted(missing,key=lambda x:(mb_attempts.get(x['artist_ids'][0],{}).get('checked_at',''),x['artist_ids'][0]))[0]
        mbid=row['artist_ids'][0]
        try:
            def mb_network(url):
                import json
                with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/json'}),timeout=20) as response:
                    raw=response.read(2000001)
                    if len(raw)>2000000:raise ValueError('MusicBrainz response too large')
                    return json.loads(raw)
            payload=(fetch_mb or mb_network)('https://musicbrainz.org/ws/2/artist/'+mbid+'?inc=url-rels&fmt=json')
            item=musicbrainz_binding(row,payload)
            if item:identities[mbid]=item
            mb_attempts[mbid]={'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=180 if item else 30)).isoformat()}
            report['musicbrainz_requests']=1
        except Exception as exc:
            out['musicbrainz_backoff_until']=(now+timedelta(hours=1)).isoformat()
            report['musicbrainz_requests']=1;report['musicbrainz_failure']=type(exc).__name__
    counts={}
    for item in identities.values():
        if isinstance(item,dict) and isinstance(item.get('spotify_id'),str):
            counts[item['spotify_id']]=counts.get(item['spotify_id'],0)+1
    current={}
    for row in releases:
        ids=row.get('artist_ids') or []
        if len(ids)!=1 or ids[0] not in identities or ids[0] in conflicts:continue
        mbid=ids[0];item=identities[mbid]
        valid_wiki=mbid in jobs and item.get('identity_type')=='wikidata' and item.get('identity_url')==jobs[mbid][1]
        valid_mb=item.get('identity_type')=='musicbrainz' and item.get('identity_url')=='https://musicbrainz.org/artist/'+mbid
        if (valid_wiki or valid_mb) and name_key(item.get('identity_name'))==name_key(row.get('artist')) and counts.get(item.get('spotify_id'))==1:current[mbid]=item
    out,report['genre']=refresh(current,out,enabled=True,budget=budget,now=now,fetch=fetch_genres)
    return out,report


def main():
    import argparse
    import json
    from pathlib import Path
    from engine.metadata_refresh import _atomic_json
    parser=argparse.ArgumentParser(description='Remove the isolated Every Noise research cache')
    parser.add_argument('--purge', required=True, metavar='PRIVATE_CACHE')
    args=parser.parse_args()
    path=Path(args.purge).resolve()
    if path.is_relative_to(Path(__file__).resolve().parent.parent): parser.error('Cache must be outside the repository')
    if not path.exists(): return
    cache=json.loads(path.read_text())
    _atomic_json(path,purge(cache))
    print('Every Noise facts, identities and retry state removed')


if __name__ == '__main__': main()
