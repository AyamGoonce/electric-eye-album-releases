"""Refresh the Electric Eye snapshot from commit-pinned, published read-only data."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
from urllib.request import Request, urlopen

from engine.electric_eye import snapshot_documents
from engine.identity import normalize
from engine.metadata_refresh import USER_AGENT, _atomic_json

REPOSITORY = 'https://github.com/AyamGoonce/electric-eye-concert-calendar.git'
RAW = 'https://raw.githubusercontent.com/AyamGoonce/electric-eye-concert-calendar/'


def reconcile(previous, fresh):
    """Keep independently corroborated bridges only for unchanged identities."""
    if any(not isinstance(x,dict) or x.get('schema_version')!=1 or not isinstance(x.get('artists'),list) for x in (previous,fresh)):
        raise ValueError('Invalid Electric Eye snapshot')
    def keyed(rows):
        result={};slugs=set()
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get('name'),str) or not row['name'].strip(): raise ValueError('Invalid indexed artist')
            slug=row.get('slug')
            if slug is not None and (not isinstance(slug,str) or not re.fullmatch(r'[a-z0-9-]+',slug) or slug in slugs): raise ValueError('Invalid or duplicate artist slug')
            if slug is not None: slugs.add(slug)
            key=(normalize(row['name']),slug)
            if key in result: raise ValueError('Duplicate indexed artist')
            result[key]=row
        return result
    old=keyed(previous['artists']);new=keyed(fresh['artists'])
    old_indexed=sum(bool(row.get('slug')) for row in old.values());new_indexed=sum(bool(row.get('slug')) for row in new.values())
    if (old_indexed and new_indexed * 5 < old_indexed * 4) or (len(old) and len(new) * 5 < len(old) * 4):
        raise ValueError('Unexpected Electric Eye snapshot loss')
    result=deepcopy(fresh);targets={(normalize(x['name']),x.get('slug')):x for x in result['artists']}
    for key, row in old.items():
        bridge=row.get('identity_bridge'); identifier=row.get('musicbrainz_id')
        if not bridge:continue
        target=targets.get(key)
        if not target or not isinstance(bridge,dict) or not identifier or bridge.get('musicbrainz_id')!=identifier:
            raise ValueError('Reviewed artist bridge lost or invalid')
        if target.get('musicbrainz_id') not in (None,identifier):raise ValueError('Conflicting reviewed artist identity')
        if bridge.get('method') == 'published_apple_payload':
            source=bridge.get('source') or ''
            match=re.fullmatch(r'https://github\.com/AyamGoonce/electric-eye-concert-calendar/blob/[0-9a-f]{40}/proof/apple-payload-([0-9]{1,30})\.js',source)
            if not match or match.group(1) not in target.get('article_ids',[]) or not target.get('all_articles_direct'):
                raise ValueError('Published artist evidence no longer attached')
        target['musicbrainz_id']=identifier;target['identity_bridge']=deepcopy(bridge)
    for field in ('identity_attempts','payload_identity_attempts'):
        if field in previous:
            if not isinstance(previous[field],dict):raise ValueError('Invalid artist retry cache')
            result[field]=deepcopy(previous[field])
    return result


def remote_refs():
    lines=subprocess.check_output(['git','ls-remote','--heads',REPOSITORY,'refs/heads/supersonic-scraper','refs/heads/gh-pages'],text=True,timeout=40)
    found={}
    for line in lines.splitlines():
        parts=line.split()
        if len(parts)==2 and re.fullmatch(r'[0-9a-f]{40}',parts[0]):found[parts[1]]=parts[0]
    if set(found)!={'refs/heads/supersonic-scraper','refs/heads/gh-pages'}:raise ValueError('Missing published source references')
    return found['refs/heads/supersonic-scraper'],found['refs/heads/gh-pages']


def read_json(revision,path):
    if not re.fullmatch(r'[0-9a-f]{40}',revision) or path not in {'concert_calendar/genre_mappings.json','concert_calendar/artist_identity_overrides.json','proof/artist-index.json'}:raise ValueError('Invalid source document')
    with urlopen(Request(RAW+revision+'/'+path,headers={'User-Agent':USER_AGENT}),timeout=30) as response:
        body=response.read(12_000_001)
    if len(body)>12_000_000:raise ValueError('Electric Eye source document too large')
    return json.loads(body)


def refresh(previous, *, refs=remote_refs, read=read_json):
    source,index=refs()
    if (source,index)==(previous.get('source_revision'),previous.get('index_revision')):
        return previous,{'status':'unchanged','artists':len(previous['artists'])}
    fresh=snapshot_documents(read(source,'concert_calendar/genre_mappings.json'),read(source,'concert_calendar/artist_identity_overrides.json'),read(index,'proof/artist-index.json'),source,index)
    result=reconcile(previous,fresh)
    return result,{'status':'updated','artists':len(result['artists']),'source_revision':source,'index_revision':index,'bridges_retained':sum(bool(x.get('identity_bridge')) for x in result['artists'])}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--cache',required=True);args=parser.parse_args()
    path=Path(args.cache);previous=json.loads(path.read_text())
    try:
        result,report=refresh(previous)
        if result is not previous:_atomic_json(path,result)
    except Exception as exc:
        # The existing snapshot remains untouched on any source or validation failure.
        report={'status':'retained','error':type(exc).__name__}
    print(json.dumps(report,sort_keys=True))

if __name__=='__main__':main()
