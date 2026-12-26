"""Selective CC0 MusicBrainz-to-Discogs crosswalk shards for new artists."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
from uuid import UUID

from engine.discogs_genre import name_key
from engine.discogs_shards import COUNT, LIMIT, _assets, hash_file, publish, validate_manifest, validate_pointer
from engine.discogs_maintenance import validate_index
from engine.github_state import GitHubState
from engine.metadata_refresh import _atomic_json
from engine.runtime_bundle import validate_wikidata_cache

KIND='artist-links'

def bucket(identifier):
    if str(UUID(identifier)) != identifier: raise ValueError('Invalid artist identifier')
    return sha256(identifier.encode()).digest()[0] >> 4

def build(mb_path, links_path, date, directory, *, mb_sha256, links_sha256):
    """Build once from locally available pinned CC0 Parquet snapshots."""
    import duckdb
    root=Path(directory);root.mkdir(parents=True,exist_ok=True)
    if not all(re.fullmatch(r'[0-9a-f]{64}',x or '') for x in (mb_sha256,links_sha256)) or hash_file(mb_path)!=mb_sha256 or hash_file(links_path)!=links_sha256:raise ValueError('Crosswalk source checksum mismatch')
    source=sha256((mb_sha256+'\n'+links_sha256+'\n').encode()).hexdigest()
    db=duckdb.connect();db.execute('SET threads=2');db.execute("SET memory_limit='3GB'")
    cursor=db.execute('''with good as (select collated_key from read_parquet(?) group by collated_key having count(*) filter(where catalogue='musicbrainz')=1 and count(*) filter(where catalogue='discogs')=1 and not bool_or(conflict)) select mb.gid,mb.name,dg.artist_id from read_parquet(?) mb join read_parquet(?) mk on mk.catalogue='musicbrainz' and mk.artist_id=mb.id join good g on g.collated_key=mk.collated_key join read_parquet(?) dg on dg.catalogue='discogs' and dg.collated_key=g.collated_key qualify count(*) over(partition by mb.gid)=1 and count(*) over(partition by dg.artist_id)=1''',[str(links_path),str(mb_path),str(links_path),str(links_path)])
    streams=[];counts=[0]*COUNT
    try:
        for i in range(COUNT):
            raw=(root/f'{KIND}-{date}-{i:02x}.jsonl.gz').open('wb');gz=gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0);streams.append((raw,gz))
        while batch:=cursor.fetchmany(10000):
            for identifier,name,did in batch:
                try:b=bucket(identifier)
                except (ValueError,TypeError,AttributeError):continue
                if not isinstance(name,str) or not name_key(name) or len(name)>300 or not isinstance(did,int) or did<1:continue
                streams[b][1].write((json.dumps([identifier,name,did],ensure_ascii=False,separators=(',',':'))+'\n').encode());counts[b]+=1
    finally:
        for raw,gz in streams:gz.close();raw.close()
    shards=[]
    for i in range(COUNT):
        path=root/f'{KIND}-{date}-{i:02x}.jsonl.gz';shards.append({'bucket':i,'name':path.name,'sha256':hash_file(path),'size':path.stat().st_size,'records':counts[i]})
    manifest={'schema_version':1,'dataset_date':date,'dataset_sha256':source,'shards':shards};validate_manifest(manifest,kind=KIND)
    return manifest

def extract(data, manifest, number, ids):
    validate_manifest(manifest,kind=KIND);info=manifest['shards'][number]
    if len(data)!=info['size'] or sha256(data).hexdigest()!=info['sha256']:raise ValueError('Crosswalk checksum mismatch')
    wanted=set(ids);result={};seen=0;expanded=0
    if any(bucket(x)!=number for x in wanted):raise ValueError('Wrong crosswalk shard')
    with gzip.GzipFile(fileobj=io.BytesIO(data),mode='rb') as f:
        while line:=f.readline(4097):
            expanded+=len(line);seen+=1
            if len(line)>4096 or expanded>300_000_000 or seen>info['records']:raise ValueError('Crosswalk bounds exceeded')
            row=json.loads(line)
            if not isinstance(row,list) or len(row)!=3:raise ValueError('Malformed crosswalk')
            identifier,name,did=row
            if bucket(identifier)!=number or not isinstance(name,str) or not name_key(name) or len(name)>300 or isinstance(did,bool) or not isinstance(did,int) or did<1:raise ValueError('Invalid crosswalk row')
            if identifier in wanted:
                if identifier in result:raise ValueError('Duplicate crosswalk identity')
                result[identifier]=(name,did)
    if seen!=info['records']:raise ValueError('Incomplete crosswalk shard')
    return result

def hydrate(cache,index,pointer,releases,state,adapter,*,budget=3,now=None):
    validate_wikidata_cache(cache);validate_index(index);validate_pointer(pointer,kind=KIND)
    if not 1<=budget<=COUNT:raise ValueError('Invalid crosswalk budget')
    now=now or datetime.now(timezone.utc);out=deepcopy(cache);newstate=deepcopy(state)
    if set(state)!={'schema_version','dataset_sha256','attempted','retry_after'} or state['schema_version']!=1 or not isinstance(state['attempted'],dict):raise ValueError('Invalid crosswalk state')
    if newstate['dataset_sha256']!=pointer['dataset_sha256']:newstate={'schema_version':1,'dataset_sha256':pointer['dataset_sha256'],'attempted':{},'retry_after':None}
    if newstate['retry_after'] and datetime.fromisoformat(newstate['retry_after'])>now:return out,newstate,{'status':'backoff'}
    entries=out.setdefault('discogs_core',{});apple=out.get('discogs',{}).get('artists',{});pending={}
    for row in releases:
        ids=row.get('artist_ids') or [];name=row.get('artist');dates=row.get('candidate_dates') or []
        if len(ids)!=1 or not dates or not name_key(name) or name_key(name) not in index['candidates']:continue
        identifier=ids[0]
        try:bucket(identifier)
        except (ValueError,TypeError,AttributeError):continue
        attempt=newstate['attempted'].get(identifier,'')
        if identifier in entries or identifier in apple or attempt=='name:'+name_key(name) or (isinstance(attempt,str) and not attempt.startswith('name:') and attempt>now.isoformat()):continue
        if identifier in pending and name_key(pending[identifier][0])!=name_key(name):pending[identifier]=('',min(dates));continue
        pending[identifier]=(name,min(dates))
    pending={k:v for k,v in pending.items() if v[0]};selected=[]
    for identifier,_ in sorted(pending.items(),key=lambda x:(x[1][1],x[0])):
        b=bucket(identifier)
        if b not in selected and len(selected)<budget:selected.append(b)
    if not selected:return out,newstate,{'status':'current','matched':0,'pending':0}
    manifest,download=_assets(adapter,pointer,kind=KIND);matched=0;checked=0
    for number in selected:
        ids=[k for k in pending if bucket(k)==number];info=manifest['shards'][number];found=extract(download(info['name'],LIMIT),manifest,number,ids)
        for identifier in ids:
            name,_=pending[identifier];pair=found.get(identifier);checked+=1
            newstate['attempted'][identifier]='name:'+name_key(name)
            if not pair or name_key(pair[0])!=name_key(name):continue
            did=pair[1]
            if any(k!=identifier and v.get('discogs_artist_id')==did for group in (entries,apple,out.get('discogs_release_genres',{})) for k,v in group.items()):continue
            prev=out.get('discogs_release_genres',{}).get(identifier)
            if prev and prev.get('discogs_artist_id')!=did:continue
            masters=[x for x in index['candidates'][name_key(name)] if x['artist_id']==did]
            entries[identifier]={'identity_name':name,'discogs_artist_id':did,'checked_at':now.isoformat(),'dataset_date':index['dataset_date'],'dataset_sha256':index['dataset_sha256'],'masters':masters,'identity_url':'https://musicbrainz.org/artist/'+identifier,'relationship_url':'https://www.discogs.com/artist/'+str(did)};matched+=1
    newstate['retry_after']=None;validate_wikidata_cache(out)
    return out,newstate,{'status':'ok','shards':len(selected),'checked':checked,'matched':matched,'pending':len(pending)-checked}

def main():
    p=argparse.ArgumentParser();p.add_argument('--export',required=True);p.add_argument('--preview',required=True);p.add_argument('--index',required=True);p.add_argument('--cache',required=True);p.add_argument('--pointer',required=True);p.add_argument('--state',required=True);p.add_argument('--repository',required=True);p.add_argument('--budget',type=int,default=3);args=p.parse_args()
    from engine.discogs_shards import eligible_releases
    from zoneinfo import ZoneInfo
    root=Path(args.preview);pointer=json.loads((root/'current.json').read_text());name=pointer['asset']
    if not re.fullmatch(r'releases-[0-9a-f]{64}\.json',name):raise ValueError('Invalid preview pointer')
    raw=(root/name).read_bytes()
    if sha256(raw).hexdigest()!=pointer['sha256']:raise ValueError('Preview checksum mismatch')
    public=json.loads(raw);export=json.loads(Path(args.export).read_text());today=datetime.now(ZoneInfo('Europe/Paris')).date().isoformat();releases=eligible_releases(public,export,today)
    now=datetime.now(timezone.utc);state_path=Path(args.state);cache_path=Path(args.cache)
    try:
        shard_pointer=validate_pointer(json.loads(Path(args.pointer).read_text()),kind=KIND);state=json.loads(state_path.read_text()) if state_path.exists() else {'schema_version':1,'dataset_sha256':shard_pointer['dataset_sha256'],'attempted':{},'retry_after':None}
        cache=json.loads(cache_path.read_text());index=json.loads(Path(args.index).read_text());adapter=GitHubState(args.repository,os.environ.get('EE_STATE_TOKEN',''))
        out,state,report=hydrate(cache,index,shard_pointer,releases,state,adapter,budget=args.budget,now=now)
        _atomic_json(cache_path,out);_atomic_json(state_path,state)
    except Exception as exc:
        # Failure cannot erase cached matches or interrupt other enrichment.
        if 'state' in locals():
            state['retry_after']=(now+timedelta(hours=1)).isoformat();_atomic_json(state_path,state)
        report={'status':'provider_error','error':type(exc).__name__}
    print(json.dumps(report,sort_keys=True))

if __name__=='__main__':main()
