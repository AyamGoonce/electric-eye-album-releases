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
        reconsider = old.get('status') == 'unresolved' and old.get('policy_revision') != 4 and bool(ids)
        if not reconsider and old.get('dataset_date') == index['dataset_date'] and old.get('apple_artist_id') == aid and old.get('retry_after','') > now.isoformat(): continue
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
            discogs_id=corroborate(job['artist'],job['id'],rows,historical,allow_single=job['identity_scope']=='artist')
            status='unresolved'
            if discogs_id:
                masters=[m for m in job['masters'] if m['artist_id']==discogs_id]
                keys={(name_key(m['title']),m['year']) for m in masters}; seen=set(); matches=[]
                for r in rows:
                    if not isinstance(r,dict) or r.get('wrapperType')!='collection' or r.get('artistId')!=job['id'] or name_key(r.get('artistName'))!=name_key(job['artist']): continue
                    title=r.get('collectionName') or ''; year=str(r.get('releaseDate') or '')[:4]; key=(name_key(title),year)
                    if key in keys and key not in seen:
                        matches.append({'title':title,'year':year});seen.add(key)
                candidate={'identity_name':job['artist'],'apple_artist_id':job['id'],'discogs_artist_id':discogs_id,'checked_at':now.isoformat(),'matches':matches,'masters':masters}
                if job['identity_scope']=='record':candidate['identity_scope']='record'
                historical_keys={(name_key(m['title']),m['year']) for m in historical if m['artist_id']==discogs_id}
                if len({name_key(m['title']) for m in matches if (name_key(m['title']),m['year']) in historical_keys})==1 and job['identity_scope']=='artist':
                    candidate['corroboration']='single_distinctive_release'
                    candidate['candidate_artist_ids']=sorted({m['artist_id'] for m in historical})
                validate_cache({'schema_version':1,'dataset_date':index['dataset_date'],'dataset_sha256':index['dataset_sha256'],'artists':{identifier:candidate}})
                core=out.get('discogs_core',{})
                conflict=any(k!=identifier and x.get('discogs_artist_id')==discogs_id for k,x in core.items())
                conflict|=identifier in core and core[identifier].get('discogs_artist_id')!=discogs_id
                if conflict or any(x.get('discogs_artist_id')==discogs_id or x.get('apple_artist_id')==job['id'] for x in discogs['artists'].values()):
                    status='ambiguous'
                else:
                    discogs['artists'][identifier]=candidate;status='matched';report['matched']+=1
            if status != 'matched': report['unresolved']+=1
            attempts[identifier]={'status':status,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=30)).isoformat(),'dataset_date':index['dataset_date'],'apple_artist_id':job['id'],'policy_revision':4}
        except Exception as exc:
            attempts[identifier]={'status':'provider_error','checked_at':now.isoformat(),'retry_after':(now+timedelta(hours=1)).isoformat(),'dataset_date':index['dataset_date'],'apple_artist_id':job['id'],'policy_revision':4}
            out['discogs_backoff_until']=(now+timedelta(hours=1)).isoformat();report['failure']=type(exc).__name__;break
    validate_wikidata_cache(out)
    return out,report


def refresh_core(releases, cache, index, *, budget=15, now=None, fetch=None, pause=sleep):
    """Use explicit MusicBrainz core URL relationships; never name-only matches."""
    from urllib.parse import urlsplit
    from uuid import UUID
    from engine.runtime_bundle import validate_wikidata_cache
    validate_wikidata_cache(cache); validate_index(index)
    if isinstance(budget,bool) or not isinstance(budget,int) or not 1<=budget<=20: raise ValueError('Invalid core budget')
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError('Timezone required')
    out=deepcopy(cache); entries=out.setdefault('discogs_core',{}); attempts=out.setdefault('discogs_core_attempts',{})
    # A verified ID, not a similar name, is the authority for merging cached
    # Discogs disambiguation variants into an existing artist crosswalk.
    for item in entries.values():
        if (item['dataset_date'],item['dataset_sha256']) != (index['dataset_date'],index['dataset_sha256']):continue
        key=name_key(item['identity_name']); existing={m['id']:m for m in item['masters']}
        for variant in [key]+[key+' '+str(n) for n in range(2,5)]:
            for master in index['candidates'].get(variant,[]):
                if master['artist_id']==item['discogs_artist_id']:existing.setdefault(master['id'],master)
        if len(existing)<=500:item['masters']=list(existing.values())
    candidates={}
    for row in releases:
        ids=row.get('artist_ids') or []
        if len(ids)!=1:continue
        identifier=ids[0]
        try:
            if str(UUID(identifier))!=identifier:continue
        except (ValueError,TypeError,AttributeError):continue
        if identifier in entries or identifier in out.get('discogs',{}).get('artists',{}):continue
        key=name_key(row.get('artist')); masters=index['candidates'].get(key,[]); dates=row.get('candidate_dates') or []
        if key not in index['candidates'] or not dates:continue
        old=attempts.get(identifier,{})
        if old.get('dataset_date')==index['dataset_date'] and old.get('retry_after','')>now.isoformat():continue
        existing=candidates.get(identifier)
        if existing and existing.get('conflict'):continue
        if existing and existing['key']!=key:
            candidates[identifier]={'conflict':True};continue
        candidates[identifier]={'key':key,'artist':row['artist'],'masters':masters,'date':min(dates)}
    jobs=sorted(((i,r) for i,r in candidates.items() if not r.get('conflict')),key=lambda x:(not bool(x[1]['masters']),attempts.get(x[0],{}).get('checked_at',''),x[1]['date'],x[0]))
    report={'requests':0,'matched':0,'unresolved':0,'pending':max(0,len(jobs)-budget),'failure':None}
    if out.get('discogs_core_backoff_until','')>now.isoformat():report['failure']='provider_backoff';return out,report
    def network(url):
        with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/json'}),timeout=20) as response:
            raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError('MusicBrainz response too large')
            return json.loads(raw)
    for identifier,job in jobs[:budget]:
        if report['requests']:pause(1.1)
        report['requests']+=1
        try:
            data=(fetch or network)('https://musicbrainz.org/ws/2/artist/'+identifier+'?inc=url-rels&fmt=json')
            if data.get('id')!=identifier or not isinstance(data.get('relations'),list):raise ValueError('Malformed artist response')
            if name_key(data.get('name'))!=job['key']:
                attempts[identifier]={'status':'ambiguous','checked_at':now.isoformat(),'retry_after':(now+timedelta(days=30)).isoformat(),'dataset_date':index['dataset_date']}
                report['unresolved']+=1
                continue
            found=set()
            for relation in data['relations']:
                if not isinstance(relation,dict) or relation.get('type')!='discogs':continue
                url=(relation.get('url') or {}).get('resource') or '';parsed=urlsplit(url)
                match=re.fullmatch(r'/artist/([1-9][0-9]*)(?:-[^/]*)?/?',parsed.path)
                if parsed.scheme=='https' and parsed.hostname in {'discogs.com','www.discogs.com'} and match:found.add(int(match.group(1)))
            status='unresolved'
            if len(found)>1:status='ambiguous'
            elif len(found)==1:
                did=next(iter(found));masters=[m for m in job['masters'] if m['artist_id']==did]
                apple_entry=out.get('discogs',{}).get('artists',{}).get(identifier)
                collision=any(k!=identifier and v.get('discogs_artist_id')==did for k,v in entries.items())
                collision|=any(k!=identifier and v.get('discogs_artist_id')==did for k,v in out.get('discogs',{}).get('artists',{}).items())
                if apple_entry and apple_entry.get('discogs_artist_id')!=did:collision=True
                if collision:status='ambiguous'
                else:
                    entries[identifier]={'identity_name':job['artist'],'discogs_artist_id':did,'checked_at':now.isoformat(),
                        'dataset_date':index['dataset_date'],'dataset_sha256':index['dataset_sha256'],'masters':masters,
                        'identity_url':'https://musicbrainz.org/artist/'+identifier,'relationship_url':'https://www.discogs.com/artist/'+str(did)}
                    status='matched';report['matched']+=1
            if status!='matched':report['unresolved']+=1
            attempts[identifier]={'status':status,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=30)).isoformat(),'dataset_date':index['dataset_date']}
        except Exception as exc:
            attempts[identifier]={'status':'provider_error','checked_at':now.isoformat(),'retry_after':(now+timedelta(hours=1)).isoformat(),'dataset_date':index['dataset_date']}
            out['discogs_core_backoff_until']=(now+timedelta(hours=1)).isoformat();report['failure']=type(exc).__name__;break
    validate_wikidata_cache(out)
    return out,report


def refresh_wikidata(releases, cache, index, *, apple_cache=None, budget=20, now=None, fetch=None):
    """Reuse unique MusicBrainz/Wikidata identities to obtain CC0 Discogs IDs."""
    from collections import defaultdict
    from uuid import UUID
    from engine.runtime_bundle import validate_wikidata_cache, validate_apple_cache
    from engine.wikipedia_genre import resolved_artist_entity
    validate_wikidata_cache(cache);validate_index(index)
    if apple_cache is not None:validate_apple_cache(apple_cache)
    if isinstance(budget,bool) or not isinstance(budget,int) or not 1<=budget<=40:raise ValueError('Invalid Wikidata crosswalk budget')
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None:raise ValueError('Timezone required')
    out=deepcopy(cache);entries=out.setdefault('discogs_core',{});attempts=out.setdefault('discogs_wikidata_attempts',{})
    jobs={}
    for row in releases:
        ids=row.get('artist_ids') or []
        if len(ids)!=1:continue
        identifier=ids[0]
        try:
            if str(UUID(identifier))!=identifier:continue
        except (ValueError,TypeError,AttributeError):continue
        if identifier in entries or identifier in out.get('discogs',{}).get('artists',{}):continue
        entity=resolved_artist_entity(row,out,apple_cache) or '';m=re.fullmatch(r'https://www\.wikidata\.org/entity/(Q[1-9][0-9]*)',entity)
        key=name_key(row.get('artist'));masters=index['candidates'].get(key,[]);dates=row.get('candidate_dates') or []
        if not m or key not in index['candidates'] or not dates:continue
        old=attempts.get(identifier,{})
        if old.get('dataset_date')==index['dataset_date'] and old.get('entity')==entity and old.get('retry_after','')>now.isoformat():continue
        previous=jobs.get(identifier)
        if previous and previous.get('conflict'):continue
        if previous and previous['key']!=key:jobs[identifier]={'conflict':True};continue
        jobs[identifier]={'key':key,'artist':row['artist'],'masters':masters,'date':min(dates),'entity':entity,'qid':m.group(1)}
    chosen=sorted(((i,r) for i,r in jobs.items() if not r.get('conflict')),key=lambda x:(not bool(x[1]['masters']),attempts.get(x[0],{}).get('checked_at',''),x[1]['date'],x[0]))[:budget]
    report={'requests':0,'attempted':0,'matched':0,'unresolved':0,'pending':max(0,len(jobs)-len(chosen)),'failure':None}
    if not chosen:return out,report
    if out.get('discogs_wikidata_backoff_until','')>now.isoformat():report['failure']='provider_backoff';return out,report
    values=' '.join('(wd:'+j['qid']+' "'+i+'")' for i,j in chosen)
    query='SELECT ?artist ?mbid ?discogs ?name WHERE { VALUES (?artist ?mbid) { '+values+' } ?artist wdt:P434 ?mbid; wdt:P1953 ?discogs . { ?artist rdfs:label ?name } UNION { ?artist skos:altLabel ?name } } LIMIT 500'
    url='https://query.wikidata.org/sparql?'+urlencode({'query':query,'format':'json'})
    def network(url):
        with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/sparql-results+json'}),timeout=30) as response:
            body=response.read(2_000_001)
            if len(body)>2_000_000:raise ValueError('Wikidata response too large')
            return json.loads(body)
    report['requests']=1;report['attempted']=len(chosen)
    try:
        rows=(fetch or network)(url)['results']['bindings']
        if not isinstance(rows,list) or len(rows)>=500:raise ValueError('Incomplete Wikidata crosswalk response')
        grouped=defaultdict(list)
        for row in rows:
            if not isinstance(row,dict):raise ValueError('Malformed Wikidata crosswalk')
            identifier=row['mbid']['value'];entity=row['artist']['value'].replace('http://','https://');discogs=row['discogs']['value'];name=row['name']['value']
            if identifier not in jobs or entity!=jobs[identifier]['entity'] or not re.fullmatch(r'[1-9][0-9]*',discogs) or not isinstance(name,str):raise ValueError('Unexpected Wikidata crosswalk')
            grouped[identifier].append((int(discogs),name))
        for identifier,job in chosen:
            values=grouped.get(identifier,[]);dids={d for d,_ in values};names=[n for _,n in values if name_key(n)==job['key']];status='unresolved'
            if len(dids)>1:status='ambiguous'
            elif len(dids)==1 and names:
                did=next(iter(dids));masters=[m for m in job['masters'] if m['artist_id']==did]
                collision=any(k!=identifier and v.get('discogs_artist_id')==did for k,v in entries.items())
                collision|=any(k!=identifier and v.get('discogs_artist_id')==did for k,v in out.get('discogs',{}).get('artists',{}).items())
                if collision:status='ambiguous'
                else:
                    entries[identifier]={'identity_name':job['artist'],'discogs_artist_id':did,'checked_at':now.isoformat(),'dataset_date':index['dataset_date'],'dataset_sha256':index['dataset_sha256'],'masters':masters,'identity_url':'https://www.wikidata.org/wiki/'+job['qid'],'relationship_url':'https://www.discogs.com/artist/'+str(did),'wikidata_entity':job['entity'],'wikidata_name':names[0]}
                    status='matched';report['matched']+=1
            if status!='matched':report['unresolved']+=1
            attempts[identifier]={'status':status,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=30)).isoformat(),'dataset_date':index['dataset_date'],'entity':job['entity']}
    except Exception as exc:
        # Never retain partial results on malformed or incomplete responses.
        out=deepcopy(cache);attempts=out.setdefault('discogs_wikidata_attempts',{})
        for identifier,job in chosen:attempts[identifier]={'status':'provider_error','checked_at':now.isoformat(),'retry_after':(now+timedelta(hours=1)).isoformat(),'dataset_date':index['dataset_date'],'entity':job['entity']}
        out['discogs_wikidata_backoff_until']=(now+timedelta(hours=1)).isoformat();report.update(matched=0,failure=type(exc).__name__)
    validate_wikidata_cache(out)
    return out,report
