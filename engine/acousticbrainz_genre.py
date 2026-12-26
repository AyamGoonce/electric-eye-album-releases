"""Conservative, recording-level AcousticBrainz CC0 album enrichment."""
from collections import Counter
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import json
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request,urlopen
from uuid import UUID
from engine.discogs_genre import name_key
from engine.metadata_refresh import USER_AGENT

CLASSES={'rock':'rock','metal':'metal','jazz':'jazz','blues':'blues','electronic':'electronic','pop':'pop','raphiphop':'hip_hop'}


def _get(url):
    with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/json'}),timeout=15) as response:
        raw=response.read(2000001)
        if len(raw)>2000000:raise ValueError('Provider response too large')
        return json.loads(raw)


def _uuid(value):
    try:return str(UUID(value))==value
    except (ValueError,TypeError,AttributeError):return False


def _credit(value):
    if not isinstance(value,list):return []
    return [x.get('artist',{}).get('id') for x in value if isinstance(x,dict)]


def aggregate(recording_ids, data):
    if not isinstance(data,dict) or set(data)-set(recording_ids)-{'mbid_mapping'}:raise ValueError('Unexpected recordings')
    votes=Counter();eligible=0
    for recording in recording_ids:
        entry=data.get(recording,{})
        if not isinstance(entry,dict):raise ValueError('Invalid recording')
        item=entry.get('0',{}).get('highlevel',{}).get('genre_dortmund',{})
        value=item.get('value');probability=item.get('probability')
        if value in CLASSES and isinstance(probability,(int,float)) and not isinstance(probability,bool) and 0.8<=probability<=1:
            votes[CLASSES[value]]+=1;eligible+=1
    return sorted(label for label,count in votes.items() if eligible>=3 and count>=3 and count*3>=eligible*2)


def validate(entries):
    if not isinstance(entries,dict):raise ValueError('Invalid AcousticBrainz cache')
    for key,item in entries.items():
        if not _uuid(key) or not isinstance(item,dict) or set(item)!={'identity_name','artist_id','labels','recording_ids','checked_at','retry_after','status'}:raise ValueError('Invalid AcousticBrainz album')
        if not name_key(item['identity_name']) or not _uuid(item['artist_id']) or item['status'] not in {'matched','not_found'}:raise ValueError('Invalid album identity')
        if not isinstance(item['recording_ids'],list) or len(item['recording_ids'])>20 or any(not _uuid(x) for x in item['recording_ids']):raise ValueError('Invalid recordings')
        if not isinstance(item['labels'],list) or any(x not in CLASSES.values() for x in item['labels']) or (item['status']=='matched')!=bool(item['labels']):raise ValueError('Invalid predictions')
        for field in ('checked_at','retry_after'):
            if datetime.fromisoformat(item[field]).tzinfo is None:raise ValueError('Invalid timestamp')
    return entries


def evidence(row,cache):
    group=row.get('release_group_id');ids=row.get('artist_ids') or [];item=cache.get('acousticbrainz_album_genres',{}).get(group,{})
    if len(ids)!=1 or not item or ids[0]!=item['artist_id'] or name_key(row.get('title'))!=name_key(item['identity_name']) or row.get('edition','original')!='original':return []
    return item.get('labels',[]) if item.get('status')=='matched' else []


def refresh(releases,cache,*,budget=1,now=None,fetch_mb=None,fetch_ab=None,pause=sleep):
    if budget!=1:raise ValueError('AcousticBrainz budget must be one album')
    now=now or datetime.now(timezone.utc);out=deepcopy(cache);entries=out.setdefault('acousticbrainz_album_genres',{});validate(entries)
    report={'requests':0,'matched':0,'unresolved':0,'failure':None}
    if max(out.get('acousticbrainz_backoff_until',''),out.get('discogs_core_backoff_until',''))>now.isoformat():report['failure']='provider_backoff';return out,report
    candidates={}
    for row in releases:
        group=row.get('release_group_id');ids=row.get('artist_ids') or []
        if not _uuid(group) or len(ids)!=1 or not _uuid(ids[0]) or not name_key(row.get('title')) or row.get('edition','original')!='original':continue
        old=entries.get(group,{})
        if old.get('artist_id')==ids[0] and name_key(old.get('identity_name'))==name_key(row['title']) and old.get('retry_after','')>now.isoformat():continue
        if group in candidates and candidates[group] is not None and (name_key(candidates[group]['title'])!=name_key(row['title']) or candidates[group]['artist_ids']!=ids):
            candidates[group]=None
        elif group not in candidates:candidates[group]=row
    candidates={key:row for key,row in candidates.items() if row is not None}
    if not candidates:return out,report
    group=sorted(candidates,key=lambda k:(entries.get(k,{}).get('checked_at',''),k))[0];row=candidates[group];artist=row['artist_ids'][0]
    try:
        report['requests']+=1
        data=(fetch_mb or _get)('https://musicbrainz.org/ws/2/release-group/'+group+'?inc=releases+artist-credits&fmt=json')
        if data.get('id')!=group or name_key(data.get('title'))!=name_key(row['title']) or _credit(data.get('artist-credit'))!=[artist]:raise ValueError('Release group identity mismatch')
        releases=[r for r in data.get('releases',[]) if _uuid(r.get('id')) and r.get('status')=='Official']
        recordings=[];found=[]
        if releases:
            chosen=sorted(releases,key=lambda x:(x.get('date') or '9999',x['id']))[0];pause(1.1);report['requests']+=1
            release=(fetch_mb or _get)('https://musicbrainz.org/ws/2/release/'+chosen['id']+'?inc=recordings+artist-credits+release-groups&fmt=json')
            if release.get('id')!=chosen['id'] or (release.get('release-group') or {}).get('id')!=group or _credit(release.get('artist-credit'))!=[artist]:raise ValueError('Release identity mismatch')
            for medium in release.get('media',[]):
                for track in medium.get('tracks',[]):
                    rec=track.get('recording') or {};rid=rec.get('id')
                    if _uuid(rid) and _credit(rec.get('artist-credit'))==[artist] and rid not in recordings:recordings.append(rid)
            recordings=recordings[:20]
            if len(recordings)>=3:
                url='https://acousticbrainz.org/api/v1/high-level?'+urlencode({'recording_ids':';'.join(recordings),'map_classes':'true'})
                report['requests']+=1;found=aggregate(recordings,(fetch_ab or _get)(url))
        old=entries.get(group,{})
        if not found and old.get('status')=='matched' and old.get('artist_id')==artist and name_key(old.get('identity_name'))==name_key(row['title']):return out,report
        entries[group]={'identity_name':row['title'],'artist_id':artist,'labels':found,'recording_ids':recordings,'checked_at':now.isoformat(),'retry_after':(now+timedelta(days=180 if found else 30)).isoformat(),'status':'matched' if found else 'not_found'}
        report['matched' if found else 'unresolved']=1
    except Exception as exc:
        out=deepcopy(cache);out['acousticbrainz_backoff_until']=(now+timedelta(hours=1)).isoformat();report['failure']=type(exc).__name__
    return out,report
