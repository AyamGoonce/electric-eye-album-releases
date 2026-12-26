"""Bounded, scheduled CC0 Discogs release-dump enrichment for current artists.

Uses the publisher's pinned, checksum-verified Parquet conversion and direct
MusicBrainz-to-Discogs URL crosswalk. Never infers identity from names alone.
"""
import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import quote
from urllib.request import Request,urlopen
from uuid import UUID

from engine.discogs_genre import name_key,consensus
from engine.discogs_maintenance import validate_index
from engine.metadata_refresh import USER_AGENT,_atomic_json

BASE='https://huggingface.co/'
SOURCE='https://huggingface.co/datasets/tompipe/discogs'
LINKS='https://huggingface.co/datasets/tompipe/musicbrainz-discogs-links'
MAX_BYTES=4_000_000_000


def _uuid(value):
    try:return str(UUID(value))==value
    except (ValueError,TypeError,AttributeError):return False


def validate(entries):
    if not isinstance(entries,dict):raise ValueError('Invalid Discogs release evidence')
    for key,item in entries.items():
        required={'identity_name','discogs_artist_id','checked_at','dataset_date','dataset_sha256','musicbrainz_snapshot','records'}
        if not _uuid(key) or not isinstance(item,dict) or set(item)!=required:raise ValueError('Invalid Discogs release identity')
        if not name_key(item['identity_name']) or isinstance(item['discogs_artist_id'],bool) or not isinstance(item['discogs_artist_id'],int) or item['discogs_artist_id']<1:raise ValueError('Invalid Discogs artist')
        if not re.fullmatch(r'20\d{6}',item['dataset_date']) or not re.fullmatch(r'[0-9a-f]{64}',item['dataset_sha256']) or not re.fullmatch(r'20\d{6}-\d{6}',item['musicbrainz_snapshot']):raise ValueError('Invalid dataset provenance')
        if datetime.fromisoformat(item['checked_at']).tzinfo is None:raise ValueError('Invalid timestamp')
        rows=item['records']
        if not isinstance(rows,list) or len(rows)>500 or any(row.get('artist_id')!=item['discogs_artist_id'] for row in rows):raise ValueError('Invalid release facts')
        validate_index({'schema_version':1,'dataset_date':item['dataset_date'],'dataset_sha256':item['dataset_sha256'],'candidates':{name_key(item['identity_name']):rows}})
    return entries


def validate_attempts(attempts):
    if not isinstance(attempts,dict):raise ValueError('Invalid Discogs release attempts')
    for key,item in attempts.items():
        if not _uuid(key) or not isinstance(item,dict) or set(item)!={'identity_name','checked_at','retry_after','status'} or not name_key(item['identity_name']) or item['status'] not in {'matched','no_identity','conflict','no_data','over_limit'}:raise ValueError('Invalid Discogs release attempt')
        for field in ('checked_at','retry_after'):
            if datetime.fromisoformat(item[field]).tzinfo is None:raise ValueError('Invalid attempt timestamp')
    return attempts


def evidence(row, cache, apple=None):
    ids=row.get('artist_ids') or []
    if len(ids)!=1:return None
    identifier=ids[0];items=(cache or {}).get('discogs_release_genres',{});item=items.get(identifier)
    if not item or name_key(row.get('artist'))!=name_key(item['identity_name']):return None
    did=item['discogs_artist_id'];core=(cache or {}).get('discogs_core',{});other=(cache or {}).get('discogs',{}).get('artists',{})
    for collection in (items,core,other):
        if identifier in collection and collection[identifier].get('discogs_artist_id')!=did:return None
        if any(key!=identifier and value.get('discogs_artist_id')==did for key,value in collection.items()):return None
    years={int(str(x)[:4]) for x in row.get('candidate_dates',[]) if re.match(r'^20\d{2}',str(x))}
    if len(years)!=1:return None
    genres=consensus(item['records'],did,before_year=next(iter(years)))
    if not genres:return None
    return {'genres':genres,'source':{'provider':'Discogs release dump','licence':'CC0-1.0','dataset_date':item['dataset_date'],
        'dataset_sha256':item['dataset_sha256'],'artist_url':'https://www.discogs.com/artist/'+str(did),
        'identity_url':'https://musicbrainz.org/artist/'+identifier,'scope':'artist'}}


def _json(url, *, data=None):
    req=Request(url,data=data,headers={'User-Agent':USER_AGENT,'Accept':'application/json',**({'Content-Type':'application/json'} if data else {})})
    with urlopen(req,timeout=30) as f:
        raw=f.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError('Manifest too large')
        return json.loads(raw)


def _metadata(repo,revision,paths):
    url=BASE+'api/datasets/'+repo+'/paths-info/'+quote(revision,safe='')
    rows=_json(url,data=json.dumps({'paths':paths,'expand':True}).encode())
    if not isinstance(rows,list):raise ValueError('Invalid file metadata')
    result={}
    for item in rows:
        path=item.get('path');size=item.get('size');digest=(item.get('lfs') or {}).get('oid')
        if path not in paths or path in result or isinstance(size,bool) or not isinstance(size,int) or size<1 or not re.fullmatch(r'[0-9a-f]{64}',digest or ''):raise ValueError('Invalid file descriptor')
        result[path]=(size,digest)
    return result


def download(directory):
    started=time.monotonic()
    manifest=_json(BASE+'datasets/tompipe/musicbrainz-discogs-links/resolve/main/tagindex/v3/manifest.json')
    pins=manifest['pins'];mb=pins['musicbrainz']['snapshot'];date=pins['discogs']['dump'];tag=manifest['name']
    if not re.fullmatch(r'20\d{6}-\d{6}',mb) or not re.fullmatch(r'20\d{6}',date) or tag!='mb-'+mb+'-dg-'+date:raise ValueError('Invalid dataset pin')
    release_paths=[f'data/releases/releases-{i:05}.parquet' for i in range(32)]
    requests=[('tompipe/musicbrainz',mb,['data/artist/artist-00000.parquet']),('tompipe/musicbrainz-discogs-links',tag,['tagindex/v3/data/artist_keys.parquet']),('tompipe/discogs',date,['data/releases/artists/artists-00000.parquet',*release_paths])]
    files=[]
    for repo,revision,paths in requests:
        meta=_metadata(repo,revision,paths)
        for path,(size,digest) in meta.items():files.append((repo,revision,path,size,digest))
    releases=sorted(x for x in files if x[2] in release_paths)
    if len(files)!=len(releases)+3 or not releases or [x[2] for x in releases]!=release_paths[:len(releases)] or sum(x[3] for x in files)>MAX_BYTES:raise ValueError('Incomplete or oversized snapshot')
    directory=Path(directory);manifest_hash=sha256();paths={}
    for repo,revision,path,size,digest in sorted(files):
        local=directory/(path.replace('/','_'));url=BASE+'datasets/'+repo+'/resolve/'+quote(revision,safe='')+'/'+path
        h=sha256();seen=0
        with urlopen(Request(url,headers={'User-Agent':USER_AGENT}),timeout=20) as response,local.open('wb') as target:
            while True:
                if time.monotonic()-started>180:raise TimeoutError('Snapshot download exceeded time budget')
                block=response.read(1024*1024)
                if not block:break
                seen+=len(block)
                if seen>size:raise ValueError('Oversized file')
                h.update(block);target.write(block)
        if seen!=size or h.hexdigest()!=digest:raise ValueError('Snapshot checksum mismatch')
        paths[path]=str(local);manifest_hash.update((repo+'/'+revision+'/'+path+':'+digest+'\n').encode())
    return {'date':date,'mb':mb,'sha256':manifest_hash.hexdigest(),'paths':paths,'bytes':sum(x[3] for x in files)}


def candidates(export,public,today,cache,now):
    from engine.discogs_shards import eligible_releases
    rows=eligible_releases(public,export,today);attempts=cache.get('discogs_release_attempts',{});existing=cache.get('discogs_release_genres',{});jobs={}
    for row in rows:
        ids=row.get('artist_ids') or []
        if len(ids)!=1 or not _uuid(ids[0]) or not name_key(row.get('artist')):continue
        identifier=ids[0];old=existing.get(identifier,{})
        if old and name_key(old.get('identity_name'))==name_key(row['artist']) and old.get('records') and datetime.fromisoformat(old['checked_at'])+timedelta(days=90)>now:continue
        attempt=attempts.get(identifier,{})
        if name_key(attempt.get('identity_name'))==name_key(row['artist']) and attempt.get('retry_after','')>now.isoformat():continue
        if identifier in jobs and jobs[identifier] is not None and name_key(jobs[identifier])!=name_key(row['artist']):jobs[identifier]=None
        elif identifier not in jobs:jobs[identifier]=row['artist']
    return {k:v for k,v in jobs.items() if v is not None}


def select_records(snapshot,jobs):
    import duckdb
    root=snapshot['paths'];db=duckdb.connect();db.execute('SET threads=2');db.execute("SET memory_limit='3GB'")
    db.execute('create table candidates(mbid varchar,artist varchar)');db.executemany('insert into candidates values (?,?)',sorted(jobs.items()))
    mb=root['data/artist/artist-00000.parquet'];links=root['tagindex/v3/data/artist_keys.parquet'];credits=root['data/releases/artists/artists-00000.parquet']
    cross=db.execute('''with good as (select collated_key from read_parquet(?) group by collated_key having count(*) filter(where catalogue='musicbrainz')=1 and count(*) filter(where catalogue='discogs')=1 and not bool_or(conflict)) select c.mbid,c.artist,mb.name,dg.artist_id from candidates c join read_parquet(?) mb on mb.gid=c.mbid join read_parquet(?) mk on mk.catalogue='musicbrainz' and mk.artist_id=mb.id join good g on g.collated_key=mk.collated_key join read_parquet(?) dg on dg.catalogue='discogs' and dg.collated_key=g.collated_key''',[links,mb,links,links]).fetchall()
    pairs={mbid:(artist,int(did)) for mbid,artist,mb_name,did in cross if name_key(artist)==name_key(mb_name)}
    if not pairs:return pairs,{}
    db.execute('create table linked(mbid varchar,artist varchar,did bigint)');db.executemany('insert into linked values (?,?,?)',[(k,v[0],v[1]) for k,v in pairs.items()])
    matched=db.execute('''with matched as (select c.*,ra.release_id,ra.name from linked c join read_parquet(?) ra on ra.artist_id=c.did), counts as (select ra.release_id,count(distinct ra.artist_id) n from read_parquet(?) ra where ra.release_id in(select release_id from matched) group by ra.release_id) select m.*,c.n from matched m join counts c on m.release_id=c.release_id''',[credits,credits]).fetchall()
    selected=[(mbid,int(did),int(rid)) for mbid,artist,did,rid,discogs_name,n in matched if n==1 and name_key(re.sub(r'\s*\(\d+\)\s*$','',discogs_name or ''))==name_key(artist)]
    if len(selected)>200000:raise ValueError('Candidate release set exceeds bounds')
    if not selected:return pairs,{}
    db.execute('create table wanted(id bigint)');db.executemany('insert into wanted values (?)',[(v,) for v in sorted({x[2] for x in selected})])
    release_files=sorted(v for k,v in root.items() if re.fullmatch(r'data/releases/releases-\d{5}\.parquet',k))
    data=db.execute('select r.id,r.title,r.released,r.genres,r.styles,r.status from read_parquet(?) r join wanted w on w.id=r.id',[release_files]).fetchall();facts={r[0]:r for r in data}
    if len(facts)!=len({x[2] for x in selected}):raise ValueError('Incomplete release table')
    grouped=defaultdict(list)
    for mbid,did,rid in selected:
        _,title,date,genres,styles,status=facts[rid];match=re.match(r'^(19\d{2}|20\d{2})',date or '')
        if status and status.lower() not in ('accepted','correct','needs vote'):continue
        if not match or not name_key(title) or len(title)>500:continue
        genres=genres or [];styles=styles or []
        if any(not isinstance(v,str) or not v.strip() or len(v)>100 for v in genres+styles) or len(genres)>50 or len(styles)>50:continue
        grouped[mbid].append({'id':rid,'artist_id':did,'title':title,'year':match.group(1),'genres':genres,'styles':styles})
    return pairs,grouped


def apply(cache,index,jobs,pairs,groups,snapshot,now):
    out=deepcopy(cache);entries=out.setdefault('discogs_release_genres',{});attempts=out.setdefault('discogs_release_attempts',{});core=out.setdefault('discogs_core',{});apple=out.get('discogs',{}).get('artists',{});report={'eligible':len(jobs),'matched':0,'genre_capable':0,'conflicts':0,'no_identity':0,'no_data':0,'over_limit':0}
    for mbid,artist in jobs.items():
        pair=pairs.get(mbid);status='no_identity';did=pair[1] if pair else None
        if pair:
            clash=any(k!=mbid and v.get('discogs_artist_id')==did for collection in (core,apple,entries) for k,v in collection.items())
            clash|=any(mbid in collection and collection[mbid].get('discogs_artist_id')!=did for collection in (core,apple,entries))
            clash|=any(mbid in collection and name_key(collection[mbid].get('identity_name'))!=name_key(artist) for collection in (core,apple,entries))
            if clash:status='conflict';report['conflicts']+=1
            else:
                rows=groups.get(mbid,[]);dedup={}
                for row in rows:
                    key=(name_key(row['title']),row['year'],tuple(sorted(row['genres'])),tuple(sorted(row['styles'])))
                    if key not in dedup or row['id']<dedup[key]['id']:dedup[key]=row
                rows=sorted(dedup.values(),key=lambda x:(x['year'],x['id']))
                if len(rows)>500:status='over_limit';report['over_limit']+=1
                elif not rows:status='no_data';report['no_data']+=1
                else:
                    entry={'identity_name':artist,'discogs_artist_id':did,'checked_at':now.isoformat(),'dataset_date':snapshot['date'],'dataset_sha256':snapshot['sha256'],'musicbrainz_snapshot':snapshot['mb'],'records':rows}
                    old=entries.get(mbid,{})
                    new_genres=set(consensus(rows,did,before_year=now.year+1))
                    cutoffs={int(r['year'])+1 for r in old.get('records',[])} | {now.year+1}
                    preserves=all(set(consensus(old.get('records',[]),did,before_year=year)) <= set(consensus(rows,did,before_year=year)) for year in cutoffs)
                    if not old or (snapshot['date']>=old['dataset_date'] and preserves):entries[mbid]=entry
                    status='matched';report['matched']+=1
                    if new_genres:report['genre_capable']+=1
                    if mbid not in core and mbid not in apple:
                        masters=[m for m in index['candidates'].get(name_key(artist),[]) if m['artist_id']==did]
                        core[mbid]={'identity_name':artist,'discogs_artist_id':did,'checked_at':now.isoformat(),'dataset_date':index['dataset_date'],'dataset_sha256':index['dataset_sha256'],'masters':masters,'identity_url':'https://musicbrainz.org/artist/'+mbid,'relationship_url':'https://www.discogs.com/artist/'+str(did)}
        else:report['no_identity']+=1
        attempts[mbid]={'identity_name':artist,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=30)).isoformat(),'status':status}
    out['discogs_release_last_run']=now.isoformat();validate(entries)
    return out,report


def main():
    import time
    from datetime import date
    from zoneinfo import ZoneInfo
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--export',required=True);parser.add_argument('--preview',required=True);parser.add_argument('--cache',required=True);parser.add_argument('--index',required=True);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    root=Path(args.preview);pointer=json.loads((root/'current.json').read_text());name=pointer.get('asset','')
    if not re.fullmatch(r'releases-[0-9a-f]{64}\.json',name):raise ValueError('Invalid preview pointer')
    raw=(root/name).read_bytes()
    if sha256(raw).hexdigest()!=pointer.get('sha256'):raise ValueError('Invalid preview checksum')
    public=json.loads(raw);export=json.loads(Path(args.export).read_text());path=Path(args.cache);cache=json.loads(path.read_text());now=datetime.now(timezone.utc)
    from engine.runtime_bundle import validate_wikidata_cache
    validate_wikidata_cache(cache);index=validate_index(json.loads(Path(args.index).read_text()));today=datetime.now(ZoneInfo('Europe/Paris')).date().isoformat();jobs=candidates(export,public,today,cache,now)
    last=cache.get('discogs_release_last_run','');backoff=cache.get('discogs_release_backoff_until','')
    due=bool(jobs) and backoff<=now.isoformat() and (not last or datetime.fromisoformat(last)+timedelta(days=7)<=now)
    if args.check:raise SystemExit(0 if due else 1)
    if not due:print(json.dumps({'status':'not_due','pending':len(jobs)}));return
    start=time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix='ee-discogs-releases-') as tmp:
            snapshot=download(tmp);pairs,groups=select_records(snapshot,dict(list(sorted(jobs.items()))[:500]));updated,report=apply(cache,index,dict(list(sorted(jobs.items()))[:500]),pairs,groups,snapshot,now)
        validate_wikidata_cache(updated);report.update(status='ok',bytes=snapshot['bytes'],seconds=round(time.monotonic()-start,1),pending=max(0,len(jobs)-500));_atomic_json(path,updated)
    except Exception as exc:
        updated=deepcopy(cache);updated['discogs_release_backoff_until']=(now+timedelta(days=1)).isoformat();_atomic_json(path,updated);report={'status':'provider_error','error':type(exc).__name__,'seconds':round(time.monotonic()-start,1)}
    print(json.dumps(report,sort_keys=True))

if __name__=='__main__':main()
