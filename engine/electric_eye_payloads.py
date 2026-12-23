"""Corroborate indexed artists against the concert calendar's published payloads."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

from engine.apple_evidence import verified_artist, verified_match
from engine.electric_eye import match, match_distinctive
from engine.identity import normalize
from engine.metadata_refresh import USER_AGENT, _atomic_json

RAW='https://raw.githubusercontent.com/AyamGoonce/electric-eye-concert-calendar/'
BLOB='https://github.com/AyamGoonce/electric-eye-concert-calendar/blob/'
PREFIX='window.__EE_APPLE_STATIC_PAYLOAD__='


def parse_payload(text):
    if not isinstance(text,str) or not text.startswith(PREFIX):raise ValueError('Invalid published Apple payload')
    obj,end=json.JSONDecoder().raw_decode(text[len(PREFIX):])
    tail=text[len(PREFIX)+end:].strip()
    if tail not in ('',';',';if(window.__eeAppleStaticReceive)window.__eeAppleStaticReceive(window.__EE_APPLE_STATIC_PAYLOAD__);') or not isinstance(obj,dict):raise ValueError('Unexpected published payload content')
    return obj


def corroborate(row,release,apple_id,article_id,payload):
    ids=release.get('artist_ids') or []
    if len(ids)!=1 or row.get('musicbrainz_id') not in (None,ids[0]) or row.get('ambiguity')!='distinctive' or not row.get('slug') or not row.get('all_articles_direct'):
        return False
    names={normalize(n) for n in [row['name'],*row.get('aliases',[]),*row.get('alternate_spellings',[])]}
    subject=payload.get('subject') or {};identity=payload.get('identity') or {};subjects=subject.get('primaryArtists')
    return bool(article_id in row.get('article_ids',[]) and payload.get('schemaVersion')==1 and str(payload.get('postId'))==article_id and payload.get('storefront')=='FR' and
                isinstance(subjects,list) and len(subjects)==1 and isinstance(subjects[0],str) and normalize(subjects[0])==normalize(release['artist']) and normalize(subjects[0]) in names and
                identity.get('level')=='HIGH' and isinstance(identity.get('confidenceScore'),(int,float)) and not isinstance(identity.get('confidenceScore'),bool) and 90<=identity['confidenceScore']<=100 and str(identity.get('artistId'))==str(apple_id))


def refresh(releases,cache,apple_cache,wikidata_cache,*,budget=10,now=None,fetch=None):
    if isinstance(budget,bool) or not isinstance(budget,int) or not 1<=budget<=20:raise ValueError('Invalid payload budget')
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None:raise ValueError('Timezone required')
    revision=cache.get('index_revision') or ''
    if not re.fullmatch(r'[0-9a-f]{40}',revision):raise ValueError('Invalid published index revision')
    result=deepcopy(cache);attempts=result.setdefault('payload_identity_attempts',{});names={}
    for row in result['artists']:
        for name in {normalize(x) for x in [row['name'],*row.get('aliases',[]),*row.get('alternate_spellings',[])]}:names.setdefault(name,[]).append(row)
    jobs={}
    for release in releases:
        ids=release.get('artist_ids') or []
        if len(ids)!=1:continue
        identifier=ids[0]
        try:
            if str(UUID(identifier))!=identifier:continue
        except (ValueError,TypeError,AttributeError):continue
        rows=names.get(normalize(release.get('artist') or ''),[])
        if len(rows)!=1:continue
        row=rows[0]
        if row.get('musicbrainz_id') not in (None,identifier) or not row.get('slug') or row.get('ambiguity')!='distinctive' or not row.get('all_articles_direct'):continue
        if (match({'identity':release},result,wikidata_cache) or {}).get('artist_url') or (match_distinctive({'identity':release},result,wikidata_cache) or {}).get('artist_url'):continue
        album=verified_match(release,apple_cache,wikidata_cache);artist_url=verified_artist(release,apple_cache,wikidata_cache)
        artist_id=(album or {}).get('artist_id')
        if artist_id is None and artist_url:
            m=re.search(r'/id([0-9]+)(?:\?|$)',artist_url)
            if m:artist_id=int(m.group(1))
        if not isinstance(artist_id,int) or isinstance(artist_id,bool) or artist_id<1:continue
        articles=[str(x) for x in row.get('article_ids',[]) if re.fullmatch(r'[0-9]{1,30}',str(x))][:2]
        if not articles:continue
        fingerprint=sha256(json.dumps([revision,row['name'],row['slug'],articles,artist_id],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        old=attempts.get(identifier,{})
        if old.get('retry_after','')>now.isoformat() and (old.get('status')=='error' or old.get('fingerprint')==fingerprint):continue
        current=jobs.get(identifier)
        if current and current.get('conflict'):continue
        if current and (current['row'] is not row or current['artist_id']!=artist_id):jobs[identifier]={'conflict':True};continue
        jobs[identifier]={'row':row,'release':release,'artist_id':artist_id,'articles':articles,'fingerprint':fingerprint,'date':min(release.get('candidate_dates') or ['9999'])}
    ordered=sorted(((i,j) for i,j in jobs.items() if not j.get('conflict')),key=lambda x:(attempts.get(x[0],{}).get('checked_at',''),x[1]['date'],x[0]))[:budget]
    report={'candidates':len(jobs),'checked':0,'requests':0,'resolved':[],'failure':None}
    def network(url):
        with urlopen(Request(url,headers={'User-Agent':USER_AGENT}),timeout=20) as response:
            data=response.read(2_000_001)
        if len(data)>2_000_000:raise ValueError('Published payload too large')
        return data.decode('utf-8')
    for identifier,job in ordered:
        status='unresolved';report['checked']+=1
        try:
            for article_id in job['articles']:
                url=RAW+revision+'/proof/apple-payload-'+article_id+'.js';report['requests']+=1
                try:text=(fetch or network)(url)
                except HTTPError as exc:
                    if exc.code==404:continue
                    raise
                payload=parse_payload(text)
                if corroborate(job['row'],job['release'],job['artist_id'],article_id,payload):
                    job['row']['musicbrainz_id']=identifier
                    job['row']['identity_bridge']={'musicbrainz_id':identifier,'method':'published_apple_payload','source':BLOB+revision+'/proof/apple-payload-'+article_id+'.js','provider':'https://music.apple.com/fr/artist/id'+str(job['artist_id']),'apple_artist_id':job['artist_id'],'checked_at':now.isoformat()}
                    status='verified';report['resolved'].append(job['row']['name']);break
            attempts[identifier]={'status':status,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=30)).isoformat(),'fingerprint':job['fingerprint']}
        except Exception as exc:
            attempts[identifier]={'status':'error','checked_at':now.isoformat(),'retry_after':(now+timedelta(hours=1)).isoformat(),'fingerprint':job['fingerprint']};report['failure']=type(exc).__name__
            break
    return result,report


def main():
    from hashlib import sha256 as digest
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--export',required=True);p.add_argument('--cache',required=True);p.add_argument('--apple',required=True);p.add_argument('--wiki',required=True);p.add_argument('--preview',required=True);p.add_argument('--budget',type=int,default=10);a=p.parse_args()
    root=Path(a.preview);ptr=json.loads((root/'current.json').read_text());name=ptr.get('asset','')
    if not re.fullmatch(r'releases-[0-9a-f]{64}\.json',name):raise ValueError('Invalid preview asset')
    data=(root/name).read_bytes()
    if digest(data).hexdigest()!=ptr.get('sha256'):raise ValueError('Preview checksum mismatch')
    ids={x['id'] for x in json.loads(data)['releases']};export=json.loads(Path(a.export).read_text());path=Path(a.cache);cache=json.loads(path.read_text())
    from zoneinfo import ZoneInfo
    today=datetime.now(ZoneInfo('Europe/Paris')).date().isoformat()
    eligible=[x for x in export['releases'] if x['id'] in ids or (x.get('status')=='candidate' and any(isinstance(d,str) and d>=today for d in (x.get('candidate_dates') or [])))]
    try:
        result,report=refresh(eligible,cache,json.loads(Path(a.apple).read_text()),json.loads(Path(a.wiki).read_text()),budget=a.budget)
        _atomic_json(path,result)
    except Exception as exc:
        report={'failure':type(exc).__name__,'resolved':[]}
    print(json.dumps(report,sort_keys=True))

if __name__=='__main__':main()
