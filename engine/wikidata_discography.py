"""Fetch bounded CC0 album facts for already verified Wikidata artist identities."""
from collections import Counter
import json
import re
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.metadata_refresh import USER_AGENT


def collect(releases, wiki, *, budget=4, fetch=None, pause=sleep):
    if isinstance(budget,bool) or not isinstance(budget,int) or not 1<=budget<=10:
        raise ValueError('Invalid Wikidata request budget')
    artists=wiki.get('artists',{});entities=Counter(x.get('entity') for x in artists.values() if x.get('status')=='matched')
    candidates={}
    for r in releases:
        ids=r.get('artist_ids') or []
        if len(ids)!=1:continue
        item=artists.get(ids[0],{});entity=item.get('entity') or ''
        if item.get('status')=='matched' and entities[entity]==1 and re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*',entity):
            candidates[ids[0]]=entity
    pairs=sorted(candidates.items());output={};report={'eligible_artists':len(pairs),'requests':0,'artists_with_two_albums':0,'failure':None,'checked_ids':[]}
    def network(url):
        with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/sparql-results+json'}),timeout=40) as response:
            raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError('Response too large')
            return json.loads(raw)
    for offset in range(0,min(len(pairs),20*budget),20):
        batch=pairs[offset:offset+20];entities_to_ids={v:k for k,v in batch};values=' '.join('wd:'+v.rsplit('/',1)[1] for _,v in batch)
        query=('SELECT ?artist ?album ?albumLabel ?date WHERE { VALUES ?artist { '+values+' } '
               '?album wdt:P175 ?artist; wdt:P31 wd:Q482994; wdt:P577 ?date. '
               'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 500')
        url='https://query.wikidata.org/sparql?'+urlencode({'query':query,'format':'json'})
        try:
            if report['requests']:pause(2)
            report['requests']+=1
            rows=(fetch or network)(url)['results']['bindings']
            if not isinstance(rows,list):raise ValueError('Invalid Wikidata response')
            groups={mbid:set() for mbid,_ in batch}
            for row in rows:
                artist=(row.get('artist') or {}).get('value','').replace('http://','https://')
                album=(row.get('album') or {}).get('value','');label=(row.get('albumLabel') or {}).get('value','');stamp=(row.get('date') or {}).get('value','')
                if artist not in entities_to_ids or not re.fullmatch(r'https?://www\.wikidata\.org/entity/Q[1-9][0-9]*',album):raise ValueError('Invalid album identity')
                if isinstance(label,str) and label.strip() and not re.fullmatch(r'Q\d+',label) and re.match(r'^\d{4}-',stamp):groups[entities_to_ids[artist]].add((label.strip(),stamp[:4]))
            if len(rows) < 500: report['checked_ids'].extend(mbid for mbid,_ in batch)
            for mbid,entity in batch:
                albums=groups[mbid]
                if len(albums)>=2:output[mbid]={'entity':entity,'albums':sorted(albums)}
        except Exception as exc:
            report['failure']=type(exc).__name__;report['http_status']=getattr(exc,'code',None);break
    report['artists_with_two_albums']=len(output)
    return output,report
