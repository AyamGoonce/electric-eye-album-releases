"""Owner-reviewed factual genre evidence, bound to one exact release identity.

The reviewer establishes permitted factual reuse and the source identity before
entering a record. No provider scraping or raw descriptions are retained.
"""
from datetime import date
from urllib.parse import urlsplit
from uuid import UUID
from engine.genres import STYLE_MAP, normalize as normalize_style
from engine.identity import normalize as normalize_identity

# Explicitly reviewed, complete subgenre labels only. Restrict these additions
# to manually reviewed rows so legacy caches are not silently reclassified.
REVIEWED_STYLE_MAP = {**STYLE_MAP, **{
    normalize_style('sweet soul'): {'soul'},
    normalize_style('psychedelic sweet soul'): {'soul'},
    normalize_style('noise-pop'): {'pop', 'alternative'},
    normalize_style('alt-pop'): {'pop'},
    normalize_style('rave-rock'): {'rock', 'electronic'},
    normalize_style('rock ’n’ roll'): {'rock'},
}}


def validate(entries):
    if not isinstance(entries,dict): raise ValueError('Invalid reviewed release genres')
    for ident,item in entries.items():
        try:
            fields={'artist','title','date','labels','scope','source_url','source_type','rights_basis','identity_evidence','genre_evidence','reviewed_at','confidence'}
            if str(UUID(ident))!=ident or not isinstance(item,dict) or set(item)!=fields:raise ValueError
            if any(not isinstance(item[k],str) or not item[k].strip() or len(item[k])>1000 for k in fields-{'labels'}):raise ValueError
            if item['scope'] not in {'album','artist'} or item['confidence']!=('confirmed' if item['scope']=='album' else 'strongly_supported'):raise ValueError
            if item['source_type'] not in {'official_artist','official_label','official_distributor','official_promoter','official_agency','authorized_publicist','artist_press_release','wikidata','discogs_cc0'}:raise ValueError
            if item['rights_basis']!=('CC0-1.0' if item['source_type'] in {'wikidata','discogs_cc0'} else 'owner-reviewed public factual genre labels'):raise ValueError
            url=urlsplit(item['source_url'])
            if url.scheme!='https' or not url.hostname or url.username or url.password or url.port not in (None,443) or url.fragment:raise ValueError
            if item['source_type']=='wikidata' and url.hostname not in {'www.wikidata.org','wikidata.org'}:raise ValueError
            if item['source_type']=='discogs_cc0' and url.hostname not in {'www.discogs.com','discogs.com'}:raise ValueError
            if not isinstance(item['labels'],list) or not 1<=len(item['labels'])<=12 or any(not isinstance(x,str) or normalize_style(x) not in REVIEWED_STYLE_MAP for x in item['labels']):raise ValueError
            for k in ('date','reviewed_at'):
                if date.fromisoformat(item[k]).isoformat()!=item[k]:raise ValueError
        except (ValueError,TypeError,KeyError,AttributeError) as exc:raise ValueError('Invalid reviewed release genre entry: '+str(ident)) from exc
    return entries


def evidence(release, owned):
    item=(owned or {}).get('releases',{}).get(release.get('id'))
    if not item or normalize_identity(item['artist'])!=normalize_identity(release.get('artist') or '') or normalize_identity(item['title'])!=normalize_identity(release.get('title') or ''):return None
    dates={release['verified_date']} if release.get('verified_date') else set(release.get('candidate_dates') or [])
    if dates!={item['date']}:return None
    labels=sorted(set().union(*(REVIEWED_STYLE_MAP[normalize_style(x)] for x in item['labels'])))
    return {'scope':item['scope'],'genres':labels,'source':{'provider':'Electric Eye editorial genre review','licence':item['rights_basis'],'source_url':item['source_url'],'scope':item['scope'],'confidence':item['confidence'],'source_type':item['source_type'],'reviewed_at':item['reviewed_at']}}
