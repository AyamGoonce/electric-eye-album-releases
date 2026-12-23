"""Build a small, inventory-targeted index from a verified CC0 master dump."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from engine.discogs_genre import stream_masters
from engine.discogs_maintenance import validate_index
from engine.metadata_refresh import _atomic_json


def build(dump, expected_sha, dataset_date, releases):
    if not re.fullmatch(r'[0-9a-f]{64}',expected_sha or '') or not re.fullmatch(r'20\d{6}',dataset_date or ''):
        raise ValueError('Invalid Discogs dataset provenance')
    digest=hashlib.sha256()
    with open(dump,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):digest.update(chunk)
    if digest.hexdigest()!=expected_sha: raise ValueError('Discogs dump checksum mismatch')
    names=[r.get('artist') for r in releases if isinstance(r.get('artist'),str)]
    raw=stream_masters(dump,names)
    # Ignore unusually large candidate sets rather than silently truncate.
    candidates={key:rows for key,rows in raw.items() if len(rows)<=500}
    return validate_index({'schema_version':1,'dataset_date':dataset_date,'dataset_sha256':expected_sha,'candidates':candidates})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dump',required=True);p.add_argument('--sha256',required=True);p.add_argument('--dataset-date',required=True)
    p.add_argument('--export',required=True);p.add_argument('--preview',required=True);p.add_argument('--output',required=True)
    args=p.parse_args();root=Path(args.preview);pointer=json.loads((root/'current.json').read_text());name=pointer['asset']
    if not re.fullmatch(r'releases-[0-9a-f]{64}\.json',name):raise ValueError('Invalid preview asset')
    raw=(root/name).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pointer['sha256']:raise ValueError('Preview checksum mismatch')
    ids={row['id'] for row in json.loads(raw)['releases'] if not row.get('genres')}
    export=json.loads(Path(args.export).read_text()); rows=[r for r in export['releases'] if r['id'] in ids]
    result=build(args.dump,args.sha256,args.dataset_date,rows);_atomic_json(Path(args.output),result)
    print(json.dumps({'dataset_date':args.dataset_date,'candidates':len(result['candidates'])},sort_keys=True))

if __name__=='__main__':main()
