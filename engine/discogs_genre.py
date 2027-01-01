"""Selective Discogs CC0 master-dump processing and conservative identity evidence.

The dump, not the Discogs API, is the source. Never store profiles, videos or
other text while streaming. Matching requires an independently verified Apple
artist catalogue and at least two distinct title/year matches.
"""
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import re
import unicodedata
import xml.etree.ElementTree as ET

from engine.genres import STYLE_MAP, normalize as genre_key


def name_key(value):
    if not isinstance(value, str):
        return ''
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', value).casefold()))


def _year(value):
    value = str(value or '')
    return value if re.fullmatch(r'(?:19|20)\d{2}', value) else None


def iter_masters(path):
    """Stream only compact, single-artist master facts from the CC0 dump."""
    with gzip.open(path, 'rb') as source:
        events = ET.iterparse(source, events=('start', 'end'))
        _, root = next(events)
        for event, elem in events:
            if event != 'end' or elem.tag != 'master':
                continue
            entry = None
            artists = elem.findall('./artists/artist')
            if len(artists) == 1:
                artist = artists[0]; key = name_key(artist.findtext('name'))
                ident = artist.findtext('id') or ''; mid = elem.get('id') or ''
                title = (elem.findtext('title') or '').strip(); year = _year(elem.findtext('year'))
                if key and ident.isdecimal() and mid.isdecimal() and int(ident)>0 and int(mid)>0 and title and year:
                    entry = (key, {'id':int(mid),'artist_id':int(ident),'title':title,'year':year,
                                   'genres':[x.text.strip() for x in elem.findall('./genres/genre') if x.text and x.text.strip()],
                                   'styles':[x.text.strip() for x in elem.findall('./styles/style') if x.text and x.text.strip()]})
            root.clear()
            if entry: yield entry


def stream_masters(path, names):
    """Return minimal solo-master records for exact candidate names."""
    wanted = {name_key(n) for n in names if name_key(n)}
    result = defaultdict(list)
    for key, row in iter_masters(path):
        if key in wanted: result[key].append(row)
    return dict(result)


def corroborate(artist_name, apple_artist_id, apple_results, masters, *, allow_single=False):
    """Match two albums, or one distinctive exact album with unique artist ID."""
    if not name_key(artist_name) or isinstance(apple_artist_id, bool) or not isinstance(apple_artist_id, int) or apple_artist_id < 1:
        return None
    if not isinstance(apple_results, list) or not isinstance(masters, list):
        return None
    titles = {(name_key(x.get('collectionName')), _year(str(x.get('releaseDate') or '')[:4]))
              for x in apple_results if isinstance(x, dict) and x.get('wrapperType') == 'collection'
              and x.get('artistId') == apple_artist_id and name_key(x.get('artistName')) == name_key(artist_name)}
    matches = defaultdict(set)
    for row in masters:
        title, year, ident = name_key(row.get('title')), _year(row.get('year')), row.get('artist_id')
        if title and year and isinstance(ident, int) and not isinstance(ident, bool) and (title, year) in titles:
            matches[ident].add((title, year))
    candidates = [ident for ident, records in matches.items() if len({title for title, _ in records}) >= 2]
    if len(candidates)==1:return candidates[0]
    if candidates or not allow_single:return None
    all_ids={row.get('artist_id') for row in masters if isinstance(row.get('artist_id'),int) and not isinstance(row.get('artist_id'),bool)}
    if len(all_ids)!=1:return None
    ident=next(iter(all_ids));records=matches.get(ident,set())
    if len(records)!=1:return None
    title,_=next(iter(records));words=title.split()
    generic={'greatest','hits','best','collection','live','remastered','deluxe','compilation'}
    if len(title)<12 or len(words)<2 or len(set(words))<2 or title==name_key(artist_name) or generic.intersection(words):return None
    return ident


def consensus(masters, artist_id, *, before_year=None):
    """Classify consistent solo masters, using broad genres as a fallback."""
    groups = defaultdict(list)
    for row in masters:
        if row.get('artist_id') != artist_id:
            continue
        key, year = name_key(row.get('title')), _year(row.get('year'))
        if not key or not year or (before_year is not None and int(year) >= before_year):
            continue
        styles = set().union(*(STYLE_MAP.get(genre_key(x), set()) for x in row.get('styles', []) if isinstance(x, str)))
        broad = set().union(*(STYLE_MAP.get(genre_key(x), set()) for x in row.get('genres', []) if isinstance(x, str)))
        groups[key].append((styles or broad, broad, styles))
    eligible = []
    conflicted = False
    for variants in groups.values():
        if not variants or any(v != variants[0] for v in variants[1:]):
            conflicted = True
            continue
        eligible.append(variants[0])
    if len(eligible) == 1:
        if conflicted: return []
        chosen, broad, styles = eligible[0]
        # A single record is evidence only when its mapped style and broad
        # genre do not contradict one another; unrecognized broad labels are
        # never converted into guesses.
        compatible = set(styles)
        if styles & {'punk', 'metal', 'alternative', 'indie'}: compatible.add('rock')
        if broad and styles and broad.isdisjoint(compatible):
            return []
        return sorted(chosen)
    counts = Counter(); broad_counts = Counter(); contradictory = False
    for chosen, broad, styles in eligible:
        counts.update(chosen)
        compatible = set(styles)
        if styles & {'punk', 'metal', 'alternative', 'indie'}: compatible.add('rock')
        if broad and styles and broad.isdisjoint(compatible):
            contradictory = True
        broad_counts.update(label for label in broad if not styles or label in compatible)
    total = len(eligible)
    strong = sorted(label for label, count in counts.items() if count >= 2 and count * 5 >= total * 3)
    if strong:
        return strong
    previous_fallback = sorted(label for label, count in broad_counts.items() if count >= 2 and count * 5 >= total * 3)
    if previous_fallback:
        return previous_fallback
    if contradictory:
        return []
    # A varied discography need not have a single dominant subgenre.  Retain
    # explicitly stated, compatible umbrella genres that occur on at least a
    # quarter of the distinct historical masters.  This is a fallback only:
    # the better supported precise classification above still takes priority.
    return sorted(label for label, count in broad_counts.items() if count * 4 >= total)


def validate_cache(value):
    """Reject malformed or unlicensed cache records before publication."""
    from uuid import UUID
    if not isinstance(value, dict) or set(value) != {'schema_version', 'dataset_date', 'dataset_sha256', 'artists'} or value['schema_version'] != 1:
        raise ValueError('Invalid Discogs cache')
    if not re.fullmatch(r'20\d{6}', value['dataset_date']) or not re.fullmatch(r'[0-9a-f]{64}', value['dataset_sha256']) or not isinstance(value['artists'], dict):
        raise ValueError('Invalid Discogs dump provenance')
    for key, item in value['artists'].items():
        try:
            required={'identity_name','apple_artist_id','discogs_artist_id','checked_at','matches','masters'}
            optional={'dataset_date','dataset_sha256','identity_scope','corroboration','candidate_artist_ids'}
            if str(UUID(key)) != key or not required<=set(item) or set(item)-required-optional or (('dataset_date' in item)!=('dataset_sha256' in item)):
                raise ValueError
            if 'identity_scope' in item and item['identity_scope'] != 'record': raise ValueError
            if 'corroboration' in item:
                if item['corroboration']!='single_distinctive_release' or item.get('identity_scope')=='record' or item.get('candidate_artist_ids')!=[item['discogs_artist_id']]:raise ValueError
            elif 'candidate_artist_ids' in item:raise ValueError
            if not name_key(item['identity_name']) or any(isinstance(item[k], bool) or not isinstance(item[k], int) or item[k] < 1 for k in ('apple_artist_id','discogs_artist_id')):
                raise ValueError
            if 'dataset_date' in item and (not re.fullmatch(r'20\d{6}',item['dataset_date']) or not re.fullmatch(r'[0-9a-f]{64}',item['dataset_sha256'])): raise ValueError
            if datetime.fromisoformat(item['checked_at']).tzinfo is None or not isinstance(item['matches'], list) or not isinstance(item['masters'], list) or len(item['masters']) > 500:
                raise ValueError
            for row in item['masters']:
                if set(row) != {'id','artist_id','title','year','genres','styles'} or any(isinstance(row[k], bool) or not isinstance(row[k], int) or row[k] < 1 for k in ('id','artist_id')) or row['artist_id'] != item['discogs_artist_id'] or not name_key(row['title']) or not _year(row['year']):
                    raise ValueError
                if any(not isinstance(row[k], list) or len(row[k]) > 50 or any(not isinstance(x,str) or not x.strip() or len(x) > 100 for x in row[k]) for k in ('genres','styles')):
                    raise ValueError
            if any(not isinstance(m,dict) or set(m) != {'title','year'} or not name_key(m['title']) or not _year(m['year']) for m in item['matches']):
                raise ValueError
            apple = [{'wrapperType':'collection','artistId':item['apple_artist_id'],'artistName':item['identity_name'],'collectionName':m['title'],'releaseDate':m['year']+'-01-01'} for m in item['matches']]
            if corroborate(item['identity_name'],item['apple_artist_id'],apple,item['masters'],allow_single=item.get('corroboration')=='single_distinctive_release') != item['discogs_artist_id']:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError('Invalid Discogs artist evidence') from exc
    return value


def verified_apple_id(release, apple_cache, wikidata_cache):
    """Use a verified artist mapping or an exact, independently cached album."""
    from urllib.parse import urlsplit
    from engine.apple_evidence import verified_artist
    from engine.apple_match import _apple_url
    ids = release.get('artist_ids') or []
    if len(ids) == 1:
        artist = (apple_cache or {}).get('artists', {}).get(ids[0], {})
        aid = artist.get('artist_id')
        url = verified_artist(release, apple_cache, wikidata_cache)
        return aid if isinstance(aid,int) and not isinstance(aid,bool) and url and urlsplit(url).path.endswith('/id'+str(aid)) else None
    if ids:
        return None
    entry = (apple_cache or {}).get('records', {}).get(release.get('id'), {})
    identity = {name: release.get(name) for name in ('artist','title','release_type','edition','artist_ids','candidate_dates','verified_date')}
    result = entry.get('result') or {}
    dates = {release['verified_date']} if release.get('verified_date') else set(release.get('candidate_dates') or [])
    if (entry.get('identity') != identity or result.get('status') != 'verified' or result.get('storefront') != 'fr' or len(dates) != 1 or
            result.get('direct_album_identity') != {'artist':release.get('artist'),'title':release.get('title'),'date':next(iter(dates))}):
        return None
    aid, album = result.get('artist_id'), result.get('album_id')
    if not all(isinstance(x,int) and not isinstance(x,bool) and x>0 for x in (aid,album)):
        return None
    for kind, ident in (('artist',aid),('album',album)):
        url = result.get(kind+'_url')
        if not _apple_url(url,kind,ident) or urlsplit(url).path.split('/')[1] != 'fr': return None
    return aid


def _verified_entry(release, cache, apple_cache):
    """Return the unique identity-bound artist, cache key and cutoff."""
    ids = release.get('artist_ids') or []
    aid = verified_apple_id(release, apple_cache, cache)
    if aid is None: return None
    artists = (cache or {}).get('discogs', {}).get('artists', {})
    if len(ids) == 1:
        key = ids[0]; item = artists.get(key) or {}
        if item.get('identity_scope') == 'record': return None
    elif not ids:
        candidates = [(key,entry) for key,entry in artists.items() if entry.get('apple_artist_id') == aid and name_key(entry.get('identity_name')) == name_key(release.get('artist'))]
        if len(candidates) != 1: return None
        key,item = candidates[0]
    else:
        return None
    if not item or aid != item['apple_artist_id'] or name_key(release.get('artist')) != name_key(item['identity_name']): return None
    core=(cache or {}).get('discogs_core',{})
    if key in core and core[key].get('discogs_artist_id')!=item['discogs_artist_id']:return None
    if any(other_key!=key and other.get('discogs_artist_id')==item['discogs_artist_id'] for other_key,other in core.items()):return None
    candidates = release.get('candidate_dates') or []
    years = [_year(str(x)[:4]) for x in candidates]
    years = [int(x) for x in years if x]
    if not years: return None
    cutoff = min(years)
    if sum(other.get('discogs_artist_id') == item['discogs_artist_id'] or other.get('apple_artist_id') == aid for other in artists.values()) != 1:
        return None
    historical = [m for m in item['masters'] if int(m['year']) < cutoff]
    apple = [{'wrapperType':'collection','artistId':aid,'artistName':item['identity_name'],
              'collectionName':m['title'],'releaseDate':m['year']+'-01-01'} for m in item['matches'] if int(m['year']) < cutoff]
    if corroborate(item['identity_name'], aid, apple, historical, allow_single=item.get('corroboration')=='single_distinctive_release') != item['discogs_artist_id']:
        return None
    return item, cutoff, key


def evidence_source(release,cache,apple_cache):
    verified = _verified_entry(release,cache,apple_cache)
    if not verified:return None
    item, _, _ = verified
    return {'provider':'Discogs data dump','licence':'CC0-1.0',
            'dataset_date':item.get('dataset_date',cache['discogs']['dataset_date']),
            'artist_url':'https://www.discogs.com/artist/'+str(item['discogs_artist_id'])}


def artist_evidence(release, cache, apple_cache):
    verified = _verified_entry(release, cache, apple_cache)
    if not verified: return []
    item, cutoff, _ = verified
    return consensus(item['masters'], item['discogs_artist_id'], before_year=cutoff)


def album_evidence(release, cache, apple_cache):
    """Use a unique exact title and year only after artist corroboration."""
    verified = _verified_entry(release, cache, apple_cache)
    title = name_key(release.get('title'))
    if not verified or not title: return None
    item, _, _ = verified
    dates = {x for x in (release.get('candidate_dates') or []) if isinstance(x,str) and re.fullmatch(r'20\d{2}-\d{2}-\d{2}',x)}
    if release.get('verified_date'):
        dates = {release['verified_date']} if re.fullmatch(r'20\d{2}-\d{2}-\d{2}',release['verified_date']) else set()
    if len(dates) != 1: return None
    year = next(iter(dates))[:4]
    rows = [m for m in item['masters'] if m['artist_id'] == item['discogs_artist_id'] and name_key(m['title']) == title and m['year'] == year]
    if len(rows) != 1: return None
    row = rows[0]
    styles = set().union(*(STYLE_MAP.get(genre_key(x), set()) for x in row['styles']))
    genres = set().union(*(STYLE_MAP.get(genre_key(x), set()) for x in row['genres']))
    labels = sorted(styles or genres)
    return {'genres':labels,'master_id':row['id']} if labels else None


def validate_core(entries):
    """Validate compact MusicBrainz-core-to-Discogs crosswalk evidence."""
    from uuid import UUID
    from engine.discogs_maintenance import validate_index
    if not isinstance(entries, dict): raise ValueError('Invalid Discogs core crosswalk')
    for key, item in entries.items():
        try:
            fields={'identity_name','discogs_artist_id','checked_at','dataset_date','dataset_sha256','masters','identity_url','relationship_url'}
            if str(UUID(key)) != key or set(item) not in (fields, fields | {'wikidata_entity','wikidata_name'}): raise ValueError
            if not name_key(item['identity_name']) or isinstance(item['discogs_artist_id'],bool) or not isinstance(item['discogs_artist_id'],int) or item['discogs_artist_id']<1: raise ValueError
            if item['relationship_url'] != 'https://www.discogs.com/artist/'+str(item['discogs_artist_id']): raise ValueError
            if 'wikidata_entity' in item:
                if not re.fullmatch(r'https://www\.wikidata\.org/entity/Q[1-9][0-9]*',item['wikidata_entity']): raise ValueError
                if item['identity_url'] != 'https://www.wikidata.org/wiki/'+item['wikidata_entity'].rsplit('/',1)[-1] or name_key(item['wikidata_name']) != name_key(item['identity_name']): raise ValueError
            elif item['identity_url'] != 'https://musicbrainz.org/artist/'+key: raise ValueError
            if datetime.fromisoformat(item['checked_at']).tzinfo is None: raise ValueError
            if any(row.get('artist_id') != item['discogs_artist_id'] for row in item['masters']): raise ValueError
            validate_index({'schema_version':1,'dataset_date':item['dataset_date'],'dataset_sha256':item['dataset_sha256'],'candidates':{name_key(item['identity_name']):item['masters']}})
        except (ValueError,TypeError,KeyError,AttributeError) as exc: raise ValueError('Invalid Discogs core identity') from exc
    return entries


def _core_entry(release, cache, apple_cache=None):
    ids=release.get('artist_ids') or []
    if len(ids)!=1:return None
    identifier=ids[0]; entries=(cache or {}).get('discogs_core',{}); item=entries.get(identifier)
    if not item or name_key(release.get('artist'))!=name_key(item['identity_name']):return None
    if 'wikidata_entity' in item:
        from engine.wikipedia_genre import resolved_artist_entity
        if resolved_artist_entity(release,cache,apple_cache)!=item['wikidata_entity']:return None
        if name_key(item['wikidata_name'])!=name_key(release.get('artist')):return None
    if sum(other.get('discogs_artist_id')==item['discogs_artist_id'] for other in entries.values())!=1:return None
    apple_item=(cache or {}).get('discogs',{}).get('artists',{}).get(identifier)
    if apple_item and apple_item.get('discogs_artist_id')!=item['discogs_artist_id']:return None
    other_apple=(cache or {}).get('discogs',{}).get('artists',{})
    if any(key!=identifier and other.get('discogs_artist_id')==item['discogs_artist_id'] for key,other in other_apple.items()):return None
    return item


def core_album_evidence(release, cache, apple_cache=None):
    """Unique exact title/year master with independently verified artist crosswalk."""
    item = _core_entry(release, cache, apple_cache)
    title = name_key(release.get('title'))
    if not item or not title: return None
    dates = {x for x in (release.get('candidate_dates') or []) if isinstance(x,str) and re.fullmatch(r'20\d{2}-\d{2}-\d{2}',x)}
    if release.get('verified_date'):
        dates = {release['verified_date']} if re.fullmatch(r'20\d{2}-\d{2}-\d{2}',release['verified_date']) else set()
    if len(dates) != 1: return None
    year = next(iter(dates))[:4]
    rows = [m for m in item['masters'] if m['artist_id'] == item['discogs_artist_id'] and name_key(m['title']) == title and m['year'] == year]
    if len(rows) != 1: return None
    row = rows[0]
    styles = set().union(*(STYLE_MAP.get(genre_key(x), set()) for x in row['styles']))
    genres = set().union(*(STYLE_MAP.get(genre_key(x), set()) for x in row['genres']))
    labels = sorted(styles or genres)
    if not labels: return None
    return {'genres': labels, 'source': {'provider':'Discogs data dump','licence':'CC0-1.0','dataset_date':item['dataset_date'],'artist_url':item['relationship_url'],'identity_url':item['identity_url'],'master_url':'https://www.discogs.com/master/'+str(row['id']),'scope':'album'}}


def core_evidence(release, cache, apple_cache=None):
    item = _core_entry(release, cache, apple_cache)
    if not item: return None
    dates=release.get('candidate_dates') or []
    years=[int(str(date)[:4]) for date in dates if _year(str(date)[:4])]
    if not years:return None
    genres=consensus(item['masters'],item['discogs_artist_id'],before_year=min(years))
    if not genres:return None
    return {'genres':genres,'source':{'provider':'Discogs data dump','licence':'CC0-1.0','dataset_date':item['dataset_date'],'artist_url':item['relationship_url'],'identity_url':item['identity_url'],'scope':'artist'}}
