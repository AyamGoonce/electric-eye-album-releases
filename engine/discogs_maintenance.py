"""Bounded Apple-discography corroboration of a selective CC0 Discogs index."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import re
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.discogs_genre import corroborate, consensus, name_key, validate_cache, verified_apple_id, evidence_source
from engine.metadata_refresh import USER_AGENT


def validate_index(index):
    if not isinstance(index,dict) or set(index)!={'schema_version','dataset_date','dataset_sha256','candidates'} or index['schema_version']!=1:
        raise ValueError('Invalid Discogs index')
    if not re.fullmatch(r'20\d{6}',index['dataset_date']) or not re.fullmatch(r'[0-9a-f]{64}',index['dataset_sha256']) or not isinstance(index['candidates'],dict) or len(index['candidates'])>5000:
        raise ValueError('Invalid Discogs index provenance')
    for key,rows in index['candidates'].items():
        if not isinstance(key,str) or not key or name_key(key)!=key or not isinstance(rows,list) or len(rows)>500:
            raise ValueError('Invalid Discogs candidates')
        for row in rows:
            if not isinstance(row,dict) or set(row)!={'id','artist_id','title','year','genres','styles'} or any(isinstance(row[k],bool) or not isinstance(row[k],int) or row[k]<1 for k in ('id','artist_id')) or not name_key(row['title']) or not re.fullmatch(r'(?:19|20)\d{2}',row['year']):
                raise ValueError('Invalid Discogs master')
            if any(not isinstance(row[k],list) or len(row[k])>50 or any(not isinstance(x,str) or not x.strip() or len(x)>100 for x in row[k]) for k in ('genres','styles')):
                raise ValueError('Invalid Discogs master labels')
    return index


def refresh(releases, cache, apple_cache, index, *, budget=10, now=None, fetch=None, pause=sleep):
    from engine.runtime_bundle import validate_apple_cache, validate_wikidata_cache
    validate_apple_cache(apple_cache)
    validate_wikidata_cache(cache)
    validate_index(index)
    if not isinstance(budget,int) or isinstance(budget,bool) or not 1 <= budget <= 20:
        raise ValueError('Invalid Discogs request budget')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError('Timezone required')
    out = deepcopy(cache)
    discogs = out.setdefault('discogs', {'schema_version':1,'dataset_date':index['dataset_date'],'dataset_sha256':index['dataset_sha256'],'artists':{}})
    if (discogs['dataset_date'],discogs['dataset_sha256']) != (index['dataset_date'],index['dataset_sha256']):
        if index['dataset_date'] <= discogs['dataset_date']:
            return out, {'failure':'dataset_mismatch','requests':0,'matched':0}
        for entry in discogs['artists'].values():
            entry.setdefault('dataset_date',discogs['dataset_date'])
            entry.setdefault('dataset_sha256',discogs['dataset_sha256'])
        discogs['dataset_date'], discogs['dataset_sha256'] = index['dataset_date'], index['dataset_sha256']
    attempts = out.setdefault('discogs_attempts',{})
    candidates = {}
    for row in releases:
        ids = row.get('artist_ids') or []
        if len(ids) > 1: continue
        identifier = ids[0] if ids else row.get('id')
        if not isinstance(identifier,str) or identifier in discogs['artists']: continue
        aid = verified_apple_id(row,apple_cache,out); name = row.get('artist'); key = name_key(name)
        masters = index['candidates'].get(key,[])
        if not masters or not isinstance(aid,int) or isinstance(aid,bool) or aid < 1: continue
        # A previously corroborated artist crosswalk is reusable for a new
        # record only when that record independently verifies the same Apple ID.
        if evidence_source(row,out,apple_cache): continue
        old = attempts.get(identifier,{})
        if old.get('dataset_date') == index['dataset_date'] and old.get('apple_artist_id') == aid and old.get('retry_after','') > now.isoformat(): continue
        dates=row.get('candidate_dates') or []
        if not dates: continue
        current=candidates.get(identifier)
        if current and current.get('conflict'): continue
        if current and name_key(current['artist']) != key:
            candidates[identifier] = {'conflict':True}; continue
        candidates[identifier]={'artist':name,'id':aid,'date':min(dates),'masters':masters,'identity_scope':'artist' if ids else 'record'}
    jobs = [(k,v) for k,v in candidates.items() if not v.get('conflict')]
    jobs.sort(key=lambda pair:(attempts.get(pair[0],{}).get('checked_at',''),pair[1]['date'],pair[0]))
    report={'requests':0,'matched':0,'unresolved':0,'pending':max(0,len(jobs)-budget),'failure':None}
    if out.get('discogs_backoff_until','') > now.isoformat():
        report['failure']='provider_backoff';return out,report
    def network(url):
        with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/json'}),timeout=20) as response:
            data=response.read(2_000_001)
            if len(data)>2_000_000: raise ValueError('Apple response too large')
            return json.loads(data)
    for identifier,job in jobs[:budget]:
        if report['requests']: pause(3.1)
        report['requests']+=1
        try:
            query=urlencode({'id':job['id'],'entity':'album','country':'fr','lang':'en_us','limit':200})
            response=(fetch or network)('https://itunes.apple.com/lookup?'+query)
            rows=response.get('results')
            if not isinstance(rows,list): raise ValueError('Invalid Apple catalogue response')
            historical=[m for m in job['masters'] if int(m['year']) < int(job['date'][:4])]
            discogs_id=corroborate(job['artist'],job['id'],rows,historical)
            genres=consensus(historical,discogs_id) if discogs_id else []
            status='unresolved'
            if discogs_id and genres:
                masters=[m for m in job['masters'] if m['artist_id']==discogs_id]
                keys={(name_key(m['title']),m['year']) for m in masters}; seen=set(); matches=[]
                for r in rows:
                    if not isinstance(r,dict) or r.get('wrapperType')!='collection' or r.get('artistId')!=job['id'] or name_key(r.get('artistName'))!=name_key(job['artist']): continue
                    title=r.get('collectionName') or ''; year=str(r.get('releaseDate') or '')[:4]; key=(name_key(title),year)
                    if key in keys and key not in seen:
                        matches.append({'title':title,'year':year});seen.add(key)
                candidate={'identity_name':job['artist'],'apple_artist_id':job['id'],'discogs_artist_id':discogs_id,'checked_at':now.isoformat(),'matches':matches,'masters':masters}
                if job['identity_scope']=='record':candidate['identity_scope']='record'
                validate_cache({'schema_version':1,'dataset_date':index['dataset_date'],'dataset_sha256':index['dataset_sha256'],'artists':{identifier:candidate}})
                if any(x.get('discogs_artist_id')==discogs_id or x.get('apple_artist_id')==job['id'] for x in discogs['artists'].values()):
                    status='ambiguous'
                else:
                    discogs['artists'][identifier]=candidate;status='matched';report['matched']+=1
            if status != 'matched': report['unresolved']+=1
            attempts[identifier]={'status':status,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=30)).isoformat(),'dataset_date':index['dataset_date'],'apple_artist_id':job['id']}
        except Exception as exc:
            attempts[identifier]={'status':'provider_error','checked_at':now.isoformat(),'retry_after':(now+timedelta(hours=1)).isoformat(),'dataset_date':index['dataset_date'],'apple_artist_id':job['id']}
            out['discogs_backoff_until']=(now+timedelta(hours=1)).isoformat();report['failure']=type(exc).__name__;break
    validate_wikidata_cache(out)
    return out,report
