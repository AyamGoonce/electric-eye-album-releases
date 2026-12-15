"""Resolve direct Apple album matches using exact independently known identity and date."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.apple_enrichment import _retry_after
from engine.apple_match import APPLE_STOREFRONT, affiliate_url, match_album
from engine.export import validate_export
from engine.identity import normalize
from engine.metadata_refresh import USER_AGENT, _atomic_json
from engine.runtime_bundle import validate_apple_cache


def refresh(releases, cache, *, wiki=None, budget=20, now=None, fetch=None, pause=sleep):
    validate_apple_cache(cache)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 50:
        raise ValueError('Invalid request budget')
    now = now or datetime.now(timezone.utc)
    result = deepcopy(cache)
    records = result['records']; attempts = result.setdefault('direct_attempts', {})
    artists = result.setdefault('artists', {})
    def network(url):
        with urlopen(Request(url, headers={'User-Agent': USER_AGENT, 'Accept':'application/json'}), timeout=20) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000: raise ValueError('Response too large')
            return json.loads(raw)
    # Backfill artist-level crosswalks from previously verified direct albums
    # without repeating any provider requests.
    from engine.apple_evidence import verified_match
    for release in releases:
        direct = verified_match(release, result, None)
        ids = release.get('artist_ids') or []
        if direct and direct.get('identity_provenance') == 'Apple Search API exact album/date match' and len(ids) == 1:
            known = artists.get(ids[0], {}).get('artist_id')
            if known is None:
                artists[ids[0]] = {'artist_id':direct['artist_id'], 'checked_at':now.isoformat(),
                                   'method':'exact_album_date', 'source_release_id':release['id']}
    jobs = []
    for r in releases:
        ids = r.get('artist_ids') or []
        words = re.findall(r'[^\W_]+', normalize(r.get('artist','')), re.UNICODE)
        if len(ids) != 1 or len(words) < 2 or sum(len(w) >= 3 for w in words) < 2 or re.search(r'[&/+]|\b(?:feat|featuring|with|tribute)\b', r['artist'], re.I):
            continue
        identity = {k:r.get(k) for k in ('artist','title','release_type','edition','artist_ids','candidate_dates','verified_date')}
        previous = records.get(r['id'], {})
        if previous.get('identity') == identity and (previous.get('result') or {}).get('status') == 'verified':
            continue
        old = attempts.get(r['id'], {})
        try:
            age = now - datetime.fromisoformat(old['checked_at'])
            delay = timedelta(hours=1) if old['status'] == 'error' else _retry_after(r, old['status'], now)
            if old.get('identity') == identity and timedelta(0) <= age < delay: continue
        except (KeyError, ValueError, TypeError): pass
        dates = [r['verified_date']] if r.get('verified_date') else (r.get('candidate_dates') or [])
        if r.get('release_type') != 'album' or r.get('edition','original') != 'original' or len(set(dates)) != 1: continue
        jobs.append((r, identity))
    jobs.sort(key=lambda x:(attempts.get(x[0]['id'],{}).get('checked_at',''),min(x[0].get('candidate_dates') or ['9999']),x[0]['id']))
    report={'eligible':len(jobs),'requests':0,'verified':0,'absent':0,'ambiguous_or_rejected':0,'failure':None}
    for r, identity in jobs[:budget]:
        try:
            if report['requests']: pause(3.1)
            query = urlencode({'term':r['artist']+' '+r['title'],'entity':'album','country':APPLE_STOREFRONT,'lang':'en_us','limit':50})
            report['requests'] += 1
            payload = (fetch or network)('https://itunes.apple.com/search?'+query)
            rows = payload['results']
            if not isinstance(rows,list): raise ValueError('Invalid response')
            ids = {x.get('artistId') for x in rows if isinstance(x,dict) and normalize(x.get('artistName') or '') == normalize(r['artist']) and isinstance(x.get('artistId'),int) and not isinstance(x['artistId'],bool) and x['artistId']>0}
            evaluations = [match_album(r, rows, verified_apple_artist_id=i, storefront=APPLE_STOREFRONT) for i in ids]
            matches = [x for x in evaluations if x.get('status') == 'verified']
            if len(matches) == 1:
                match = matches[0]
                mbid = r['artist_ids'][0]
                known = artists.get(mbid, {}).get('artist_id')
                wd = (wiki or {}).get('artists', {}).get(mbid, {})
                cross = result.get('wikidata_artists', {}).get(mbid, {})
                wd_id = cross.get('artist_id') if (wd.get('status') == 'matched' and wd.get('entity') == 'https://www.wikidata.org/entity/' + str(cross.get('entity'))) else None
                if any(value and value != match['artist_id'] for value in (known, wd_id)):
                    attempts[r['id']] = {'identity':identity,'checked_at':now.isoformat(),'status':'rejected'}
                    report['ambiguous_or_rejected'] += 1
                    continue
                match.pop('genre_evidence',None)
                match['album_url'] = affiliate_url(match['album_url'])
                if match.get('artist_url'): match['artist_url'] = affiliate_url(match['artist_url'])
                match['direct_album_identity'] = {'artist':r['artist'], 'title':r['title'], 'date':(r.get('verified_date') or r['candidate_dates'][0])}
                mbid = r['artist_ids'][0]
                known = artists.get(mbid, {}).get('artist_id')
                if known is None:
                    artists[mbid] = {'artist_id':match['artist_id'], 'checked_at':now.isoformat(),
                                     'method':'exact_album_date', 'source_release_id':r['id']}
                records[r['id']] = {'identity':identity,'checked_at':now.isoformat(),'result':match}
                attempts[r['id']] = {'identity':identity,'checked_at':now.isoformat(),'status':'verified'}
                report['verified'] += 1
            else:
                status = 'absent' if not rows else 'ambiguous' if len(matches) > 1 or any(x.get('status') == 'ambiguous' for x in evaluations) else 'rejected'
                attempts[r['id']] = {'identity':identity,'checked_at':now.isoformat(),'status':status}
                report['absent' if not rows else 'ambiguous_or_rejected'] += 1
        except Exception as exc:
            attempts[r['id']] = {'identity':identity,'checked_at':now.isoformat(),'status':'error', 'provider':'itunes.apple.com', 'http_status':getattr(exc, 'code', None)}
            report['failure'] = type(exc).__name__
            report['failed_provider'] = 'itunes.apple.com'
            report['http_status'] = getattr(exc, 'code', None)
            if getattr(exc,'code',None) in {429,503} or isinstance(exc,OSError): break
    return result, report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export',required=True);parser.add_argument('--cache',required=True)
    parser.add_argument('--eligible-preview',required=True);parser.add_argument('--wikidata-cache');parser.add_argument('--budget',type=int,default=20)
    args=parser.parse_args();root=Path(args.eligible_preview);p=json.loads((root/'current.json').read_bytes())
    if p['asset'] != 'releases-'+p['sha256']+'.json': raise ValueError('Invalid pointer')
    raw=(root/p['asset']).read_bytes()
    if sha256(raw).hexdigest()!=p['sha256']: raise ValueError('Checksum mismatch')
    eligible={r['id'] for r in json.loads(raw)['releases']}
    releases=validate_export(json.loads(Path(args.export).read_bytes()))['releases']
    wiki=json.loads(Path(args.wikidata_cache).read_bytes()) if args.wikidata_cache else None
    updated,report=refresh([r for r in releases if r['id'] in eligible],json.loads(Path(args.cache).read_bytes()),wiki=wiki,budget=args.budget)
    _atomic_json(args.cache,updated);print(json.dumps(report,sort_keys=True))

if __name__ == '__main__': main()
