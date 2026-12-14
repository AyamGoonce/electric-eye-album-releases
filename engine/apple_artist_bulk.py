"""Join cached Wikidata identities to Apple artist IDs in bounded entity batches."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.apple_wikidata import _values
from engine.apple_match import _apple_url
from urllib.parse import urlsplit
from engine.export import validate_export
from engine.metadata_refresh import USER_AGENT, _atomic_json
from engine.runtime_bundle import validate_apple_cache, validate_wikidata_cache


def refresh(releases, apple, wiki, *, budget=4, now=None, fetch=None, pause=sleep):
    validate_apple_cache(apple)
    validate_wikidata_cache(wiki)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 10:
        raise ValueError('Invalid request budget')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('Timestamp must be timezone-aware')
    result = deepcopy(apple)
    cross = result.setdefault('wikidata_artists', {})
    jobs = {}
    for row in releases:
        ids = row.get('artist_ids') or []
        if len(ids) != 1:
            continue
        mbid = ids[0]
        wd = wiki['artists'].get(mbid, {})
        match = re.fullmatch(r'https://www\.wikidata\.org/entity/(Q[1-9][0-9]*)', wd.get('entity') or '')
        if wd.get('status') != 'matched' or not match:
            continue
        old = cross.get(mbid, {})
        try:
            age = now - datetime.fromisoformat(old['checked_at'])
            if old.get('entity') == match.group(1) and timedelta(0) <= age < timedelta(days=30 if old.get('artist_id') else 7):
                continue
        except (ValueError, KeyError, TypeError):
            pass
        jobs[mbid] = match.group(1)
    items = sorted(jobs.items())
    report = {'eligible': len(jobs), 'attempted': 0, 'requests': 0, 'verified': 0, 'not_found_or_conflict': 0, 'failure': None}
    def network(url):
        with urlopen(Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}), timeout=30) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError('Wikidata response too large')
            return json.loads(raw)
    for offset in range(0, min(len(items), 50 * budget), 50):
        batch = items[offset:offset + 50]
        query = urlencode({'action':'wbgetentities', 'ids':'|'.join(sorted({qid for _, qid in batch})), 'props':'claims', 'format':'json'})
        try:
            if report['requests']:
                pause(1)
            report['requests'] += 1
            entities = (fetch or network)('https://www.wikidata.org/w/api.php?' + query)['entities']
            if not isinstance(entities, dict):
                raise ValueError('Invalid entities')
            staged = {}
            for mbid, qid in batch:
                entity = entities.get(qid)
                if not isinstance(entity, dict) or entity.get('id') != qid or not isinstance(entity.get('claims'), dict):
                    raise ValueError('Missing entity claims')
                mbids, artists = _values(entity, 'P434'), _values(entity, 'P2850')
                verified = mbids == {mbid} and len(artists) == 1 and re.fullmatch(r'[1-9][0-9]*', next(iter(artists)))
                artist_id = int(next(iter(artists))) if verified else None
                previous = cross.get(mbid, {})
                # Preserve a still-corresponding established positive unless
                # independently conflicting evidence warrants review.
                if previous.get('artist_id') and previous.get('entity') == qid and artist_id is None:
                    continue
                if previous.get('artist_id') and artist_id and previous['artist_id'] != artist_id:
                    continue
                staged[mbid] = {'entity': qid, 'artist_id': artist_id, 'checked_at': now.isoformat()}
            positives = {item['artist_id'] for item in staged.values() if item['artist_id']}
            if positives:
                # P2850 denotes an Apple artist but does not establish French
                # storefront availability. Verify all IDs in one lookup.
                lookup = urlencode({'id': ','.join(map(str, sorted(positives))), 'country':'fr', 'entity':'musicArtist'})
                pause(3.1)
                report['requests'] += 1
                found = (fetch or network)('https://itunes.apple.com/lookup?' + lookup)
                if not isinstance(found, dict) or not isinstance(found.get('results'), list):
                    raise ValueError('Invalid Apple lookup response')
                verified_ids = {row['artistId'] for row in found['results'] if isinstance(row, dict) and row.get('wrapperType') == 'artist' and isinstance(row.get('artistId'), int) and not isinstance(row['artistId'], bool) and _apple_url(row.get('artistLinkUrl'), 'artist', row['artistId']) and urlsplit(row['artistLinkUrl']).path.strip('/').split('/')[0] == 'fr'}
                staged = {mbid:item for mbid,item in staged.items() if not item['artist_id'] or item['artist_id'] in verified_ids}
            cross.update(staged)
            report['attempted'] += len(batch)
            report['verified'] += sum(bool(x['artist_id']) for x in staged.values())
            report['not_found_or_conflict'] += len(batch) - sum(bool(x['artist_id']) for x in staged.values())
        except Exception as exc:
            report['failure'] = type(exc).__name__
            break
    return result, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export', required=True)
    parser.add_argument('--cache', required=True)
    parser.add_argument('--wikidata-cache', required=True)
    parser.add_argument('--eligible-preview', required=True)
    parser.add_argument('--budget', type=int, default=4)
    args = parser.parse_args()
    root = Path(args.eligible_preview)
    pointer = json.loads((root / 'current.json').read_bytes())
    if pointer['asset'] != 'releases-' + pointer['sha256'] + '.json':
        raise ValueError('Invalid preview pointer')
    raw = (root / pointer['asset']).read_bytes()
    if sha256(raw).hexdigest() != pointer['sha256']:
        raise ValueError('Invalid preview checksum')
    eligible = {r['id'] for r in json.loads(raw)['releases']}
    releases = validate_export(json.loads(Path(args.export).read_bytes()))['releases']
    apple = json.loads(Path(args.cache).read_bytes())
    wiki = json.loads(Path(args.wikidata_cache).read_bytes())
    result, report = refresh([r for r in releases if r['id'] in eligible], apple, wiki, budget=args.budget)
    _atomic_json(args.cache, result)
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    main()
