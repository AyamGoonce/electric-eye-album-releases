"""Corroborate Apple artist identities with two CC0 MusicBrainz albums."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import re
from time import sleep
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from engine.apple_match import _apple_url, _title_key
from engine.identity import normalize
from engine.metadata_refresh import USER_AGENT
from engine.runtime_bundle import validate_apple_cache


def eligible_name(name):
    words=re.findall(r'[^\W_]+',normalize(name),re.UNICODE)
    return (len(words)>=2 and sum(len(w)>=3 for w in words)>=2 and
            not re.search(r'[&/+]|\b(?:feat|featuring|with|tribute)\b',name,re.I))


def refresh(releases, cache, *, discographies=None, budget=30, now=None, fetch=None, pause=sleep):
    validate_apple_cache(cache)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 90:
        raise ValueError('Invalid request budget')
    now = now or datetime.now(timezone.utc)
    out = deepcopy(cache); artists=out.setdefault('artists',{}); attempts=out.setdefault('artist_attempts',{})
    jobs={}
    for r in releases:
        ids=r.get('artist_ids') or [];name=r.get('artist') or ''
        if len(ids)!=1 or not eligible_name(name): continue
        mbid=ids[0]
        if discographies is not None and (mbid not in discographies or len(discographies[mbid].get('albums',[]))<2):continue
        if artists.get(mbid,{}).get('artist_id'): continue
        old=attempts.get(mbid,{})
        try:
            age=now-datetime.fromisoformat(old['checked_at']); delay=timedelta(hours=1) if old['status']=='error' else timedelta(days=14)
            reconsider = discographies is not None and old.get('status')=='insufficient_evidence' and old.get('source')!='wikidata'
            if old.get('name')==name and timedelta(0)<=age<delay and not reconsider:continue
        except (ValueError,TypeError,KeyError):pass
        jobs.setdefault(mbid,r)
    report={'eligible_artists':len(jobs),'requests':0,'attempted':0,'verified':0,'not_found':0,'ambiguous_or_unconfirmed':0,'failure':None}
    def network(url):
        with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/json'}),timeout=20) as response:
            raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError('Response too large')
            return json.loads(raw)
    last_provider = None
    def get(url):
        nonlocal last_provider
        last_provider = urlsplit(url).hostname
        if report['requests']:pause(3.1)
        report['requests']+=1
        return (fetch or network)(url)
    for mbid,r in sorted(jobs.items(),key=lambda item:(attempts.get(item[0],{}).get('checked_at',''),min(item[1].get('candidate_dates') or ['9999']),item[0])):
        if report['requests']+(2 if discographies is not None else 3)>budget:break
        name=r['artist']; report['attempted']+=1
        try:
            url='https://itunes.apple.com/search?'+urlencode({'term':name,'entity':'musicArtist','country':'fr','lang':'en_us','limit':50})
            data=get(url); rows=data['results']
            if not isinstance(rows,list):raise ValueError('Invalid artist search')
            matches={row['artistId'] for row in rows if isinstance(row,dict) and normalize(row.get('artistName') or '')==normalize(name) and isinstance(row.get('artistId'),int) and not isinstance(row['artistId'],bool) and row['artistId']>0 and _apple_url(row.get('artistLinkUrl'),'artist',row['artistId']) and urlsplit(row['artistLinkUrl']).path.strip('/').split('/')[0]=='fr'}
            if len(matches)!=1:
                status='not_found' if not matches else 'ambiguous';report['not_found' if not matches else 'ambiguous_or_unconfirmed']+=1
                attempts[mbid]={'name':name,'checked_at':now.isoformat(),'status':status,'source':'wikidata' if discographies is not None else 'musicbrainz'};continue
            aid=next(iter(matches))
            if discographies is not None:
                core={(_title_key(title), year) for title,year in discographies[mbid]['albums']}
            else:
                mb=get('https://musicbrainz.org/ws/2/release-group/?'+urlencode({'artist':mbid,'type':'album','limit':100,'fmt':'json'}))
                groups=mb['release-groups']
                if not isinstance(groups,list):raise ValueError('Invalid MusicBrainz response')
                core={(_title_key(g['title']),g['first-release-date'][:4]) for g in groups if isinstance(g,dict) and isinstance(g.get('title'),str) and re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?',g.get('first-release-date') or '')}
            apple=get('https://itunes.apple.com/lookup?'+urlencode({'id':aid,'entity':'album','country':'fr','lang':'en_us','limit':200}))
            albums=apple['results']
            if not isinstance(albums,list):raise ValueError('Invalid Apple albums')
            overlap={(_title_key(a['collectionName']),a['releaseDate'][:4]) for a in albums if isinstance(a,dict) and a.get('artistId')==aid and a.get('collectionType')=='Album' and isinstance(a.get('collectionName'),str) and re.match(r'^\d{4}-',a.get('releaseDate') or '') and isinstance(a.get('trackCount'),int) and not isinstance(a['trackCount'],bool) and a['trackCount']>=7}
            if len(core & overlap)>=2:
                artists[mbid]={'artist_id':aid,'checked_at':now.isoformat(),'method':'two_album_wikidata' if discographies is not None else 'two_album_discography'}
                if discographies is not None: artists[mbid]['identity_entity']=discographies[mbid]['entity']
                status='verified';report['verified']+=1
            else:
                status='insufficient_evidence';report['ambiguous_or_unconfirmed']+=1
            attempts[mbid]={'name':name,'checked_at':now.isoformat(),'status':status,'source':'wikidata' if discographies is not None else 'musicbrainz'}
        except Exception as exc:
            attempts[mbid]={'name':name,'checked_at':now.isoformat(),'status':'error'};report['failure']=type(exc).__name__
            report['failed_provider'] = last_provider
            report['http_status'] = getattr(exc, 'code', None)
            if getattr(exc,'code',None) in {429,503} or isinstance(exc,OSError):break
    return out,report


def main():
    import argparse
    from hashlib import sha256
    from pathlib import Path
    from engine.apple_evidence import verified_artist
    from engine.export import validate_export
    from engine.metadata_refresh import _atomic_json
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export',required=True);parser.add_argument('--cache',required=True)
    parser.add_argument('--wikidata-cache',required=True);parser.add_argument('--eligible-preview',required=True)
    parser.add_argument('--budget',type=int,default=30)
    parser.add_argument('--wikidata-discography',action='store_true')
    args=parser.parse_args();root=Path(args.eligible_preview);p=json.loads((root/'current.json').read_bytes())
    if p['asset']!='releases-'+p['sha256']+'.json':raise ValueError('Invalid pointer')
    raw=(root/p['asset']).read_bytes()
    if sha256(raw).hexdigest()!=p['sha256']:raise ValueError('Checksum mismatch')
    eligible={r['id'] for r in json.loads(raw)['releases']}
    releases=validate_export(json.loads(Path(args.export).read_bytes()))['releases']
    cache=json.loads(Path(args.cache).read_bytes());wiki=json.loads(Path(args.wikidata_cache).read_bytes())
    rows=[r for r in releases if r['id'] in eligible and not verified_artist(r,cache,wiki)]
    discs=None;source_report=None
    if args.wikidata_discography:
        from engine.wikidata_discography import collect
        now=datetime.now(timezone.utc);negative=cache.setdefault('wikidata_discography_attempts',{})
        pending=[]
        for row in rows:
            ids=row.get('artist_ids') or []
            if len(ids)!=1 or not eligible_name(row.get('artist') or ''):continue
            mbid=ids[0]; old=negative.get(mbid,{}); artist_attempt=cache.get('artist_attempts',{}).get(mbid,{})
            try:
                age=now-datetime.fromisoformat(old['checked_at'])
                if old.get('entity')==wiki.get('artists',{}).get(mbid,{}).get('entity') and timedelta(0)<=age<timedelta(days=30):continue
            except (ValueError,TypeError,KeyError):pass
            try:
                age=now-datetime.fromisoformat(artist_attempt['checked_at'])
                delay=timedelta(hours=1) if artist_attempt.get('status')=='error' else timedelta(days=14)
                reconsider=artist_attempt.get('status')=='insufficient_evidence' and artist_attempt.get('source')!='wikidata'
                if artist_attempt.get('name')==row['artist'] and timedelta(0)<=age<delay and not reconsider:continue
            except (ValueError,TypeError,KeyError):pass
            pending.append(row)
        rows=pending
        discs,source_report=collect(rows,wiki)
        for mbid in source_report.pop('checked_ids'):
            if mbid not in discs:
                negative[mbid]={'entity':wiki['artists'][mbid]['entity'],'checked_at':now.isoformat(),'status':'no_two_albums'}
    result,report=refresh(rows,cache,discographies=discs,budget=args.budget)
    if source_report is not None:report['wikidata_discography']=source_report
    _atomic_json(args.cache,result);print(json.dumps(report,sort_keys=True))

if __name__ == '__main__':main()
