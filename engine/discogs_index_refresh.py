"""Refresh the small Discogs index at most once per available dump month."""
import argparse
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote
from urllib.request import Request, urlopen

from engine.discogs_index import build
from engine.discogs_maintenance import validate_index
from engine.metadata_refresh import USER_AGENT, _atomic_json

BASE='https://data.discogs.com/'

class IndexRollbackError(RuntimeError):
    pass


def _get(url, limit):
    with urlopen(Request(url,headers={'User-Agent':USER_AGENT}),timeout=30) as r:
        data=r.read(limit+1)
    if len(data)>limit: raise ValueError('Discogs response too large')
    return data


def refresh(current, releases, *, now=None, get=_get, download=None, on_dump=None):
    validate_index(current)
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError('Timezone required')
    if current['dataset_date'][:6] >= now.strftime('%Y%m'):
        return current, {'status':'current'}
    year=now.strftime('%Y'); today=now.strftime('%Y%m%d')
    listing=get(BASE+'?prefix='+quote('data/'+year+'/',safe=''),2_000_000).decode('utf-8')
    dates=sorted({x for x in re.findall(r'discogs_(20\d{6})_masters\.xml\.gz',listing) if x<=today and x>current['dataset_date']})
    if not dates: return current, {'status':'not_published'}
    date=dates[-1]; filename='discogs_'+date+'_masters.xml.gz'
    checksum_name='data/'+year+'/discogs_'+date+'_CHECKSUM.txt'
    checksum=get(BASE+'?download='+quote(checksum_name,safe=''),8192).decode('utf-8')
    lines=re.findall(r'^([0-9a-f]{64})\s+'+re.escape(filename)+r'\s*$',checksum,re.M)
    if len(lines)!=1: raise ValueError('Missing official master checksum')
    url=BASE+'?download='+quote('data/'+year+'/'+filename,safe='')
    with tempfile.TemporaryDirectory(prefix='ee-discogs-') as tmp:
        path=Path(tmp)/filename
        if download:
            download(url,path)
        else:
            with urlopen(Request(url,headers={'User-Agent':USER_AGENT}),timeout=60) as response, path.open('wb') as out:
                total=0
                while chunk:=response.read(1024*1024):
                    total+=len(chunk)
                    if total>2_000_000_000: raise ValueError('Discogs dump exceeds size cap')
                    out.write(chunk)
        candidate=build(path,lines[0],date,releases)
        if on_dump:on_dump(path,lines[0],date)
    return candidate, {'status':'updated','dataset_date':date,'candidates':len(candidate['candidates'])}


def main():
    from hashlib import sha256
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--export',required=True);p.add_argument('--preview',required=True);p.add_argument('--index',required=True);p.add_argument('--state',required=True);p.add_argument('--shards-pointer');p.add_argument('--repository');args=p.parse_args()
    path=Path(args.index);root=Path(args.preview)
    try: current=validate_index(json.loads(path.read_text()))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({'status':'invalid_index','error':type(exc).__name__},sort_keys=True));return
    pointer=json.loads((root/'current.json').read_text());name=pointer.get('asset','')
    if not re.fullmatch(r'releases-[0-9a-f]{64}\.json',name):raise ValueError('Invalid preview asset')
    raw=(root/name).read_bytes()
    if sha256(raw).hexdigest()!=pointer.get('sha256'):raise ValueError('Preview checksum mismatch')
    from engine.discogs_shards import eligible_releases
    from zoneinfo import ZoneInfo
    today=datetime.now(ZoneInfo('Europe/Paris')).date().isoformat()
    releases=eligible_releases(json.loads(raw),json.loads(Path(args.export).read_text()),today)
    state_path=Path(args.state);now=datetime.now(timezone.utc)
    try:
        state=json.loads(state_path.read_text()) if state_path.exists() else {'schema_version':1,'retry_after':None}
        if set(state)!={'schema_version','retry_after'} or state['schema_version']!=1: raise ValueError('Invalid Discogs index retry state')
        if state['retry_after'] is not None:
            retry=datetime.fromisoformat(state['retry_after'])
            if retry.tzinfo is None: raise ValueError('Invalid Discogs retry timestamp')
            if retry > now:
                print(json.dumps({'status':'provider_backoff'},sort_keys=True));return
        shard_result=[]
        def publish_shards(dump,source_sha,date):
            if not args.shards_pointer or not args.repository: return
            from engine.discogs_shards import build as build_shards, publish
            from engine.github_state import GitHubState
            with tempfile.TemporaryDirectory(prefix='ee-discogs-shards-') as directory:
                manifest=build_shards(dump,source_sha,date,directory)
                shard_result.append(publish(GitHubState(args.repository,os.environ.get('EE_STATE_TOKEN','')),directory,manifest))
        updated,report=refresh(current,releases,now=now,on_dump=publish_shards)
        if updated != current:
            previous_pointer=None
            pointer_path=Path(args.shards_pointer) if args.shards_pointer else None
            if pointer_path:
                if len(shard_result)!=1:raise ValueError('Missing verified shard generation')
                previous_pointer=json.loads(pointer_path.read_text()) if pointer_path.exists() else None
            try:
                if pointer_path:_atomic_json(pointer_path,shard_result[0])
                _atomic_json(path,updated)
            except Exception:
                # An unsuccessful rollback must abort publication, not commit mixed generations.
                try:
                    _atomic_json(path,current)
                    if pointer_path and previous_pointer is not None:_atomic_json(pointer_path,previous_pointer)
                    elif pointer_path and pointer_path.exists():pointer_path.unlink()
                except Exception as exc:raise IndexRollbackError('Unable to restore previous index generation') from exc
                raise
        state={'schema_version':1,'retry_after':None}
    except IndexRollbackError:
        raise
    except Exception as exc:
        # Keep the last known good index and allow all unrelated providers and publication to run.
        state={'schema_version':1,'retry_after':(now+timedelta(days=1)).isoformat()}
        report={'status':'provider_error','error':type(exc).__name__}
    _atomic_json(state_path,state)
    print(json.dumps(report,sort_keys=True))

if __name__=='__main__':main()
