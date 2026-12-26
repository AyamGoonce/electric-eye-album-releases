"""Bounded artist-identity genre enrichment from DBpedia and EMK."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import re
from urllib.parse import urlencode, unquote, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

from engine.discogs_genre import name_key
from engine.genres import STYLE_MAP, normalize
from engine.wikipedia_genre import resolved_artist_entity
from engine.metadata_refresh import USER_AGENT

EMK_ELECTRONIC = {'house','deep house','tech house','progressive house','techno','minimal techno','dark electro','electro','electro house','breakbeat','drum n bass','drum and bass','trance','dubstep','electronica','synthwave','ambient','downtempo','idm','electroclash','hard trance','hard techno','acid house'}


def _resource_name(url):
    path=urlsplit(url).path
    if not path.startswith('/resource/'):return ''
    title=unquote(path[len('/resource/'):]).replace('_',' ')
    return name_key(re.sub(r'\s*\([^()]*\)\s*$', '', title))


def labels(values, source):
    out=set()
    for value in values:
        if not isinstance(value,str): continue
        key=normalize(value)
        out.update(STYLE_MAP.get(key,set()))
        if source=='emk' and key in EMK_ELECTRONIC:out.add('electronic')
    return sorted(out)


def _get(url):
    with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/sparql-results+json, application/json;q=0.9'}),timeout=15) as response:
        raw=response.read(2000001)
        if len(raw)>2000000:raise ValueError('Provider response too large')
        return json.loads(raw)


def _core_discogs(row, cache, apple):
    ids=row.get('artist_ids') or []
    if len(ids)!=1:return None
    from engine.discogs_genre import _verified_entry
    verified=_verified_entry(row,cache,apple)
    if verified:return verified[0]['discogs_artist_id']
    identifier=ids[0];items=cache.get('discogs_core',{});item=items.get(identifier)
    if not item or name_key(row.get('artist'))!=name_key(item.get('identity_name')):return None
    if sum(x.get('discogs_artist_id')==item.get('discogs_artist_id') for x in items.values())!=1:return None
    other=cache.get('discogs',{}).get('artists',{})
    if any(k!=identifier and v.get('discogs_artist_id')==item.get('discogs_artist_id') for k,v in other.items()):return None
    if identifier in other and other[identifier].get('discogs_artist_id')!=item.get('discogs_artist_id'):return None
    if item.get('wikidata_entity') and resolved_artist_entity(row,cache,apple)!=item['wikidata_entity']:return None
    return item.get('discogs_artist_id')


def _album_entity(row,cache,apple):
    group=row.get('release_group_id'); item=cache.get('wikipedia_album_facts',{}).get(group,{})
    if not item or row.get('edition','original')!='original':return None
    artist=resolved_artist_entity(row,cache,apple)
    if not artist or item.get('artist_entity')!=artist:return None
    if not name_key(row.get('artist')) or not name_key(row.get('title')):return None
    if not (name_key(row['artist'])==name_key(item.get('artist_name'))==name_key(item.get('artist_wikidata_name')) and name_key(row['title'])==name_key(item.get('identity_name'))==name_key(item.get('wikidata_name'))):return None
    entity=item.get('entity')
    if sum(other.get('entity')==entity for other in cache.get('wikipedia_album_facts',{}).values())!=1:return None
    return entity


def validate(entries):
    if not isinstance(entries,dict):raise ValueError('Invalid open genre cache')
    for key,item in entries.items():
        if str(UUID(key))!=key or not isinstance(item,dict) or set(item)!={'entity','identity_name','labels','source_url','checked_at','retry_after','status'}:raise ValueError('Invalid open genre entry')
        if not isinstance(item['entity'],str) or not item['entity'] or not name_key(item['identity_name']):raise ValueError('Invalid open genre identity')
        if item['status'] not in {'matched','not_found','rejected'} or not isinstance(item['labels'],list) or any(not isinstance(x,str) for x in item['labels']) or item['labels']!=sorted(set(item['labels'])) or (item['status']=='matched')!=bool(item['labels']):raise ValueError('Invalid open genre labels')
        if any(x not in set().union(*STYLE_MAP.values()) for x in item['labels']):raise ValueError('Invalid genre family')
        url=item['source_url']
        dbpedia=(re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*',item['entity']) and isinstance(url,str) and (url=='https://dbpedia.org/' or re.fullmatch(r'https://dbpedia\.org/resource/[^\s?#]+',url)))
        emk=(re.fullmatch(r'[1-9][0-9]*',item['entity']) and url=='https://huggingface.co/datasets/NaturNestAI/electronic-music-knowledge')
        if not (dbpedia or emk):raise ValueError('Invalid source URL or identity')
        for field in ('checked_at','retry_after'):
            if datetime.fromisoformat(item[field]).tzinfo is None:raise ValueError('Invalid timestamp')
    return entries


def evidence(row, cache, source, apple=None):
    if source=='dbpedia_album':
        item=cache.get('dbpedia_album_genres',{}).get(row.get('release_group_id'))
        return item['labels'] if item and item['status']=='matched' and name_key(row.get('title'))==name_key(item['identity_name'])==_resource_name(item['source_url']) and _album_entity(row,cache,apple)==item['entity'] else []
    ids=row.get('artist_ids') or []
    if len(ids)!=1:return []
    item=cache.get(source+'_artist_genres',{}).get(ids[0])
    if not item or item['status']!='matched' or name_key(row.get('artist'))!=name_key(item['identity_name']):return []
    if source=='dbpedia':
        if resolved_artist_entity(row,cache,apple)!=item['entity'] or _resource_name(item['source_url'])!=name_key(row.get('artist')):return []
    elif source=='emk':
        if str(_core_discogs(row,cache,apple))!=item['entity']:return []
    else:return []
    return item['labels']


def refresh(releases, cache, source, *, apple=None, budget=10, now=None, fetch=None):
    if source not in {'dbpedia','dbpedia_album','emk'} or not 1<=budget<=20:raise ValueError('Invalid source or budget')
    now=now or datetime.now(timezone.utc);out=deepcopy(cache);collection=out.setdefault('dbpedia_album_genres' if source=='dbpedia_album' else source+'_artist_genres',{});validate(collection)
    if source in {'dbpedia','dbpedia_album'}:
        for key,item in list(collection.items()):
            if item['status']=='matched' and _resource_name(item['source_url'])!=name_key(item['identity_name']):
                del collection[key]
    backoff=source+'_genre_backoff_until';report={'requests':0,'matched':0,'unresolved':0,'pending':0,'failure':None}
    if out.get(backoff,'')>now.isoformat():report['failure']='provider_backoff';return out,report
    jobs={}
    for row in releases:
        ids=row.get('artist_ids') or []
        if len(ids)!=1:continue
        identifier=row.get('release_group_id') if source=='dbpedia_album' else ids[0]
        try:
            if str(UUID(identifier))!=identifier:continue
        except (ValueError,TypeError,AttributeError):continue
        entity=_album_entity(row,out,apple) if source=='dbpedia_album' else resolved_artist_entity(row,out,apple) if source=='dbpedia' else _core_discogs(row,out,apple)
        if not entity:continue
        identity_name=row.get('title') if source=='dbpedia_album' else row.get('artist')
        entity=str(entity);old=collection.get(identifier,{})
        if old.get('entity')==entity and name_key(old.get('identity_name'))==name_key(identity_name) and old.get('retry_after','')>now.isoformat():continue
        if identifier in jobs and (jobs[identifier][0]!=entity or name_key(jobs[identifier][1])!=name_key(identity_name)):jobs[identifier]=None
        elif identifier not in jobs:jobs[identifier]=(entity,identity_name)
    jobs={k:v for k,v in jobs.items() if v};chosen=sorted(jobs,key=lambda k:(collection.get(k,{}).get('checked_at',''),k))[:budget];report['pending']=len(jobs)-len(chosen)
    if not chosen:return out,report
    try:
        if source in {'dbpedia','dbpedia_album'}:
            entities={jobs[k][0].replace('https://','http://'):k for k in chosen}
            if len(entities)!=len(chosen):raise ValueError('Ambiguous Wikidata identities')
            query='SELECT ?entity ?resource ?label WHERE { VALUES ?entity {'+' '.join('<'+x+'>' for x in entities)+'} ?resource <http://www.w3.org/2002/07/owl#sameAs> ?entity; <http://dbpedia.org/ontology/genre> ?genre . ?genre <http://www.w3.org/2000/01/rdf-schema#label> ?label . FILTER(lang(?label)="en") } LIMIT 500'
            report['requests']=1;data=(fetch or _get)('https://dbpedia.org/sparql?'+urlencode({'query':query,'format':'application/sparql-results+json'}))
            rows=data['results']['bindings']
            if not isinstance(rows,list) or len(rows)>=500:raise ValueError('Incomplete DBpedia batch')
            grouped={k:[] for k in chosen};resources={k:set() for k in chosen}
            for row in rows:
                ent=row['entity']['value'];resource=row['resource']['value'];label=row['label']['value']
                if ent not in entities or not re.fullmatch(r'http://dbpedia\.org/resource/[^\s]+',resource) or not isinstance(label,str):raise ValueError('Unexpected DBpedia row')
                key=entities[ent];grouped[key].append(label);resources[key].add(resource)
            results={}
            for k in chosen:
                urls=resources[k];url=next(iter(urls),'http://dbpedia.org/').replace('http://','https://') if len(urls)<=1 else 'https://dbpedia.org/'
                results[k]=(labels(grouped[k],source) if len(urls)==1 and _resource_name(url)==name_key(jobs[k][1]) else [],url)
        else:
            results={};rejected=set()
            for position,key in enumerate(chosen):
                did=jobs[key][0];query=urlencode({'dataset':'NaturNestAI/electronic-music-knowledge','config':'artists','split':'train','where':'"discogs_artist_id"=\''+did+'\'','length':2})
                try:
                    report['requests']+=1
                    data=(fetch or _get)('https://datasets-server.huggingface.co/filter?'+query)
                    rows=data['rows']
                    if not isinstance(rows,list) or data.get('num_rows_total',0)>1 or len(rows)>1:raise ValueError('Ambiguous EMK artist')
                    if rows:
                        item=rows[0]['row']
                        if item.get('source')!='discogs' or item.get('discogs_artist_id')!=did:raise ValueError('Incorrect EMK identity')
                        values=re.split(r'\s*[,|;]\s*',item.get('primary_genres') or '')
                    else:values=[]
                    results[key]=(labels(values,source),'https://huggingface.co/datasets/NaturNestAI/electronic-music-knowledge')
                except OSError as exc:
                    out[backoff]=(now+timedelta(hours=1)).isoformat();report['failure']=type(exc).__name__;report['http_status']=getattr(exc,'code',None)
                    report['pending']+=len(chosen)-position-1
                    break
                except (ValueError,TypeError,KeyError):
                    report['rejected']=report.get('rejected',0)+1
                    rejected.add(key)
                    continue
            for key in rejected:
                old=collection.get(key,{})
                if old.get('status')=='matched' and old.get('entity')==jobs[key][0]:continue
                collection[key]={'entity':jobs[key][0],'identity_name':jobs[key][1],'labels':[],
                                 'source_url':'https://huggingface.co/datasets/NaturNestAI/electronic-music-knowledge',
                                 'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=30)).isoformat(),'status':'rejected'}
        for key in chosen:
            if key not in results:continue
            found,url=results[key];old=collection.get(key,{})
            if not found and old.get('status')=='matched' and old.get('entity')==jobs[key][0]:continue
            collection[key]={'entity':jobs[key][0],'identity_name':jobs[key][1],'labels':found,'source_url':url,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=180 if found else 30)).isoformat(),'status':'matched' if found else 'not_found'}
            report['matched' if found else 'unresolved']+=1
    except Exception as exc:
        out=deepcopy(cache);out[backoff]=(now+timedelta(hours=1)).isoformat();report['failure']=type(exc).__name__;report['http_status']=getattr(exc,'code',None)
    return out,report
