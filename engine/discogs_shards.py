"""Compact, independently verifiable Discogs CC0 master index shards."""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import gzip
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote

from engine.discogs_genre import iter_masters, name_key
from engine.discogs_maintenance import validate_index
from engine.github_state import GitHubState
from engine.metadata_refresh import _atomic_json

COUNT=16
LIMIT=20_000_000


def bucket(name):
    value=name_key(name)
    if not value:raise ValueError('Empty artist identity')
    return sha256(value.encode('utf-8')).digest()[0] >> 4


def hash_file(path):
    h=sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def build(dump, expected_sha, date, directory):
    if not re.fullmatch(r'20\d{6}',date or '') or not re.fullmatch(r'[0-9a-f]{64}',expected_sha or ''):raise ValueError('Invalid source provenance')
    if hash_file(dump)!=expected_sha:raise ValueError('Discogs source checksum mismatch')
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True);files=[];writers=[];counts=[0]*COUNT
    try:
        for i in range(COUNT):
            path=directory/f'masters-{date}-{i:02x}.jsonl.gz';raw=path.open('wb');gz=gzip.GzipFile(filename='',mode='wb',fileobj=raw,compresslevel=6,mtime=0);writer=io.TextIOWrapper(gz,encoding='utf-8');files.append((path,raw));writers.append(writer)
        for name,row in iter_masters(dump):
            # Unreasonably long provider values are not accepted as taxonomy evidence.
            if len(name)>300 or len(row['title'])>500 or any(len(row[k])>50 or any(len(x)>100 for x in row[k]) for k in ('genres','styles')):continue
            b=bucket(name);writers[b].write(json.dumps({'name':name,**row},ensure_ascii=False,separators=(',',':'))+'\n');counts[b]+=1
    finally:
        for writer in writers:writer.close()
        for _,raw in files:raw.close()
    shards=[]
    for i,(path,_) in enumerate(files):
        size=path.stat().st_size
        if size>LIMIT:raise ValueError('Discogs shard exceeds safety limit')
        shards.append({'bucket':i,'name':path.name,'sha256':hash_file(path),'size':size,'records':counts[i]})
    manifest={'schema_version':1,'dataset_date':date,'dataset_sha256':expected_sha,'shards':shards}
    validate_manifest(manifest);_atomic_json(directory/'manifest.json',manifest)
    return manifest


def validate_manifest(value, *, kind="masters"):
    if not isinstance(value,dict) or set(value)!={'schema_version','dataset_date','dataset_sha256','shards'} or value['schema_version']!=1:raise ValueError('Invalid shard manifest')
    if not re.fullmatch(r'20\d{6}',value['dataset_date']) or not re.fullmatch(r'[0-9a-f]{64}',value['dataset_sha256']) or not isinstance(value['shards'],list) or len(value['shards'])!=COUNT:raise ValueError('Invalid shard provenance')
    for i,row in enumerate(value['shards']):
        if not isinstance(row,dict) or set(row)!={'bucket','name','sha256','size','records'} or row['bucket']!=i or row['name']!=f"{kind}-{value['dataset_date']}-{i:02x}.jsonl.gz" or not re.fullmatch(r'[0-9a-f]{64}',row['sha256']):raise ValueError('Invalid shard entry')
        if any(isinstance(row[k],bool) or not isinstance(row[k],int) or row[k]<0 for k in ('size','records')) or row['size']>LIMIT:raise ValueError('Invalid shard bounds')
    return value


def extract(data, manifest, number, names):
    validate_manifest(manifest)
    if not isinstance(number,int) or isinstance(number,bool) or not 0<=number<COUNT:raise ValueError('Invalid shard number')
    info=manifest['shards'][number]
    if len(data)!=info['size'] or sha256(data).hexdigest()!=info['sha256']:raise ValueError('Discogs shard checksum mismatch')
    wanted={name_key(x) for x in names}
    if any(not x or bucket(x)!=number for x in wanted):raise ValueError('Requested artist belongs to a different shard')
    result=defaultdict(list);seen=0;expanded=0
    with gzip.GzipFile(fileobj=io.BytesIO(data),mode='rb') as source:
        while True:
            line=source.readline(16_385)
            if not line:break
            seen+=1;expanded+=len(line)
            if seen>info['records'] or expanded>300_000_000 or len(line)>16_384:raise ValueError('Discogs shard exceeds record bounds')
            row=json.loads(line);name=row.pop('name',None)
            if not isinstance(name,str) or not name or name_key(name)!=name or bucket(name)!=number:raise ValueError('Invalid shard identity')
            # Punctuation-only or emoji-only titles cannot participate in the
            # existing exact title/identity rules; retain no misleading record.
            if name in wanted and name_key(row.get('title')):result[name].append(row)
    if seen!=info['records']:raise ValueError('Incomplete Discogs shard')
    return {name:result[name] for name in wanted if len(result[name])<=500}


def validate_pointer(p, *, kind="masters"):
    if not isinstance(p,dict) or set(p)!={'schema_version','dataset_date','dataset_sha256','tag','manifest_sha256'} or p['schema_version']!=1:raise ValueError('Invalid shard pointer')
    if not re.fullmatch(r'20\d{6}',p['dataset_date']) or not re.fullmatch(r'[0-9a-f]{64}',p['dataset_sha256']) or not re.fullmatch(r'[0-9a-f]{64}',p['manifest_sha256']) or p['tag']!='discogs-'+kind+'-v1-'+p['dataset_date']+'-'+p['dataset_sha256'][:12]:raise ValueError('Invalid shard pointer provenance')
    return p


def publish(adapter, directory, manifest, *, kind="masters"):
    """Publish a complete immutable shard generation in the verified private repo."""
    validate_manifest(manifest,kind=kind);adapter._require_private();directory=Path(directory)
    tag='discogs-'+kind+'-v1-'+manifest['dataset_date']+'-'+manifest['dataset_sha256'][:12]
    manifest_bytes=(json.dumps(manifest,sort_keys=True,separators=(',',':'))+'\n').encode()
    pointer=validate_pointer({'schema_version':1,'dataset_date':manifest['dataset_date'],'dataset_sha256':manifest['dataset_sha256'],'tag':tag,'manifest_sha256':sha256(manifest_bytes).hexdigest()},kind=kind)
    try:
        existing=adapter._json('GET','/releases/tags/'+quote(tag,safe=''))
    except FileNotFoundError:
        existing=None
    if existing is not None:
        verified,_=_assets(adapter,pointer,kind=kind)
        if verified!=manifest:raise ValueError('Conflicting existing shard release')
        return pointer
    release=adapter._json('POST','/releases',{'tag_name':tag,'name':tag,'draft':True,'body':'Compact CC0 Discogs '+kind+' metadata; checksum-verified source.'})
    rid=release.get('id')
    if isinstance(rid,bool) or not isinstance(rid,int) or rid<1:raise ValueError('Invalid release identity')
    sources=[(x['name'],directory/x['name'],x['sha256'],x['size']) for x in manifest['shards']]
    sources.append(('manifest.json',None,sha256(manifest_bytes).hexdigest(),len(manifest_bytes)))
    for name,path,digest,size in sources:
        payload=path.read_bytes() if path else manifest_bytes
        if len(payload)!=size or sha256(payload).hexdigest()!=digest:raise ValueError('Local shard integrity failure')
        adapter._require_private()
        endpoint='https://uploads.github.com/repos/'+adapter.repo+'/releases/'+str(rid)+'/assets?name='+quote(name)
        asset=json.loads(adapter._request('POST',endpoint,data=payload,content_type='application/octet-stream'))
        aid=asset.get('id')
        if asset.get('name')!=name or asset.get('state')!='uploaded' or asset.get('size')!=size or isinstance(aid,bool) or not isinstance(aid,int) or aid<1:raise ValueError('Incomplete shard upload')
        adapter._require_private()
        saved=adapter._request('GET',adapter._url('/releases/assets/'+str(aid)),accept='application/octet-stream',limit=LIMIT)
        if len(saved)!=size or sha256(saved).hexdigest()!=digest:raise ValueError('Uploaded shard integrity failure')
    final=adapter._json('PATCH','/releases/'+str(rid),{'draft':False})
    if final.get('draft') is not False or final.get('tag_name')!=tag:raise ValueError('Incomplete shard publication')
    return pointer


def _assets(adapter,pointer,*,kind="masters"):
    validate_pointer(pointer,kind=kind);adapter._require_private()
    release=adapter._json('GET','/releases/tags/'+quote(pointer['tag'],safe=''))
    if release.get('tag_name')!=pointer['tag'] or release.get('draft') is not False:raise ValueError('Invalid shard release')
    assets=release.get('assets')
    if not isinstance(assets,list):raise ValueError('Invalid shard assets')
    by_name={a.get('name'):a for a in assets if isinstance(a,dict)}
    if len(by_name)!=len(assets) or 'manifest.json' not in by_name:raise ValueError('Invalid shard asset names')
    def download(name, limit):
        item=by_name.get(name) or {};aid=item.get('id')
        if isinstance(aid,bool) or not isinstance(aid,int) or aid<1:raise ValueError('Missing shard asset')
        adapter._require_private()
        return adapter._request('GET',adapter._url('/releases/assets/'+str(aid)),accept='application/octet-stream',limit=limit)
    data=download('manifest.json',100_000)
    if sha256(data).hexdigest()!=pointer['manifest_sha256']:raise ValueError('Shard manifest checksum mismatch')
    manifest=validate_manifest(json.loads(data),kind=kind)
    if (manifest['dataset_date'],manifest['dataset_sha256'])!=(pointer['dataset_date'],pointer['dataset_sha256']):raise ValueError('Shard dataset mismatch')
    return manifest,download


def hydrate(index,pointer,releases,adapter,*,budget=3,now=None,blocked=(),genre_cache=None):
    """Add names absent from the cached index using bounded private shard reads."""
    validate_index(index);validate_pointer(pointer)
    if (index['dataset_date'],index['dataset_sha256'])!=(pointer['dataset_date'],pointer['dataset_sha256']):raise ValueError('Index and shard generation differ')
    if isinstance(budget,bool) or not isinstance(budget,int) or not 1<=budget<=COUNT:raise ValueError('Invalid shard budget')
    pending={}
    for row in releases:
        name=name_key(row.get('artist'));dates=row.get('candidate_dates') or []
        if not name or name in index['candidates'] or name in blocked or not dates:continue
        pending[name]=min(pending.get(name,'9999'),min(dates))
    # Discogs commonly appends numeric disambiguators to artist names. Only
    # search these variants for an independently verified artist ID; matching
    # masters are subsequently admitted by ID, never by the similar name.
    from engine.discogs_genre import validate_core
    crosswalks=(genre_cache or {}).get('discogs_core',{})
    validate_core(crosswalks)
    for row in releases:
        ids=row.get('artist_ids') or []; dates=row.get('candidate_dates') or []
        if len(ids)!=1 or not dates:continue
        item=crosswalks.get(ids[0]); name=name_key(row.get('artist'))
        if not item or name!=name_key(item['identity_name']):continue
        if (item['dataset_date'],item['dataset_sha256']) != (index['dataset_date'],index['dataset_sha256']):continue
        if item['masters']:continue
        for n in range(2,5):
            variant=name+' '+str(n)
            if variant not in index['candidates'] and variant not in blocked:
                pending[variant]=min(pending.get(variant,'9999'),min(dates))
    ordered=sorted(pending,key=lambda n:(pending[n],n));selected=[]
    for name in ordered:
        b=bucket(name)
        if b not in selected:
            if len(selected)>=budget:continue
            selected.append(b)
    if not selected:return index,{'shards':0,'names':0,'found':0,'pending':0,'over_limit':[]}
    manifest,download=_assets(adapter,pointer);result=json.loads(json.dumps(index));found=0;count=0;over_limit=[]
    for number in selected:
        names=[name for name in ordered if bucket(name)==number];info=manifest['shards'][number];data=download(info['name'],LIMIT)
        matches=extract(data,manifest,number,names)
        # A name with more than 500 masters is left unindexed, never truncated.
        for name in names:
            if name not in matches:
                over_limit.append(name);continue
            result['candidates'][name]=matches[name];count+=1;found+=bool(matches[name])
    validate_index(result)
    return result,{'shards':len(selected),'names':count,'found':found,'pending':max(0,len(pending)-count-len(over_limit)),'over_limit':over_limit}


def eligible_releases(public, export, today):
    """Prior still-upcoming blanks and every new forthcoming core candidate."""
    published={r['id'] for r in public['releases']}
    unresolved={r['id'] for r in public['releases'] if not r.get('genres') and
                (not r.get('date') or r['date']>=today)}
    def upcoming(row):
        # Verified/official/protected dates can be publishable even if a
        # legacy candidate_dates list is empty. The preview itself remains
        # responsible for rejecting conflicts and non-album observations.
        dates=[row.get('verified_date'), *(row.get('candidate_dates') or [])]
        dates += [e.get('date') for e in row.get('evidence', []) if e.get('date_precision')=='day']
        return row.get('status') in {'candidate','confirmed'} and any(
            isinstance(d,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',d) and d>=today for d in dates)
    return [r for r in export['releases'] if r['id'] in unresolved or
            (r['id'] not in published and upcoming(r))]


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--export',required=True);p.add_argument('--preview',required=True);p.add_argument('--index',required=True);p.add_argument('--pointer',required=True);p.add_argument('--state',required=True);p.add_argument('--repository',required=True);p.add_argument('--genre-cache');p.add_argument('--budget',type=int,default=3);p.add_argument('--probe',action='store_true');args=p.parse_args()
    root=Path(args.preview);pointer=json.loads((root/'current.json').read_text());name=pointer.get('asset','')
    if not re.fullmatch(r'releases-[0-9a-f]{64}\.json',name):raise ValueError('Invalid preview asset')
    raw=(root/name).read_bytes()
    if sha256(raw).hexdigest()!=pointer.get('sha256'):raise ValueError('Preview checksum mismatch')
    public=json.loads(raw);export=json.loads(Path(args.export).read_text())
    from zoneinfo import ZoneInfo
    today=datetime.now(ZoneInfo('Europe/Paris')).date().isoformat()
    releases=eligible_releases(public,export,today)
    index_path=Path(args.index);state_path=Path(args.state);now=datetime.now(timezone.utc)
    try:
        index=validate_index(json.loads(index_path.read_text()));shard_pointer=validate_pointer(json.loads(Path(args.pointer).read_text()))
        state=json.loads(state_path.read_text()) if state_path.exists() else {'schema_version':1,'dataset_date':shard_pointer['dataset_date'],'retry_after':None,'over_limit':[]}
        if set(state)!={'schema_version','dataset_date','retry_after','over_limit'} or state['schema_version']!=1 or not isinstance(state['over_limit'],list) or any(not isinstance(x,str) or not x for x in state['over_limit']):raise ValueError('Invalid shard retry state')
        if state['dataset_date']!=shard_pointer['dataset_date']:state={'schema_version':1,'dataset_date':shard_pointer['dataset_date'],'retry_after':None,'over_limit':[]}
        if state['retry_after'] is not None:
            retry=datetime.fromisoformat(state['retry_after'])
            if retry.tzinfo is None:raise ValueError('Invalid shard retry timestamp')
            if retry>now:
                if args.probe:raise ValueError('Shard verification is in provider backoff')
                print(json.dumps({'status':'provider_backoff'},sort_keys=True));return
        adapter=GitHubState(args.repository,os.environ.get('EE_STATE_TOKEN',''))
        if args.probe:
            sample=next((k for k,v in sorted(index['candidates'].items()) if v),None)
            if not sample:raise ValueError('No indexed artist available for verification')
            copied=json.loads(json.dumps(index));expected=copied['candidates'].pop(sample)
            checked,proof=hydrate(copied,shard_pointer,[{'artist':sample,'candidate_dates':['9999-12-31']}],adapter,budget=1)
            if checked['candidates'].get(sample)!=expected:raise ValueError('Recovered shard does not match cached artist facts')
            print(json.dumps({'status':'verified','artist':sample,'shards':proof['shards']},sort_keys=True));return
        genre_cache=json.loads(Path(args.genre_cache).read_text()) if args.genre_cache else None
        updated,report=hydrate(index,shard_pointer,releases,adapter,budget=args.budget,blocked=set(state['over_limit']),genre_cache=genre_cache)
        state['retry_after']=None;state['over_limit']=sorted(set(state['over_limit'])|set(report.pop('over_limit')))
        if updated is not index:_atomic_json(index_path,updated)
        _atomic_json(state_path,state);report['status']='ok'
    except Exception as exc:
        if args.probe:raise
        # Never replace the index on provider or integrity failures.
        try:
            dataset=shard_pointer['dataset_date']
            _atomic_json(state_path,{'schema_version':1,'dataset_date':dataset,'retry_after':(now+timedelta(hours=1)).isoformat(),'over_limit':state.get('over_limit',[])})
        except (NameError,KeyError,AttributeError):pass
        safe_reasons={'Invalid Discogs master','Invalid shard identity','Discogs shard checksum mismatch','Incomplete Discogs shard','Index and shard generation differ','Invalid shard manifest'}
        report={'status':'retained','error':type(exc).__name__,'reason':str(exc) if isinstance(exc,ValueError) and str(exc) in safe_reasons else None}
    print(json.dumps(report,sort_keys=True))

if __name__=='__main__':main()
