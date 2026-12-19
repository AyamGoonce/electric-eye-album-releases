"""Bounded MusicBrainz core label enrichment for dated inventory records."""
import argparse
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import UUID

from engine.mb_release_dump import scan
from engine.metadata_refresh import USER_AGENT, _atomic_json
from engine.release_metadata import validate_metadata_cache


def key_for(row):
    try:
        record = str(UUID(row['id']))
        group = str(UUID(row['release_group_id']))
        dates = set(row.get('candidate_dates') or [])
        if row.get('verified_date'):
            dates.add(row['verified_date'])
        if len(dates) != 1 or row.get('edition', 'original') != 'original':
            return None
        day = date.fromisoformat(next(iter(dates))).isoformat()
        return f'{record}|{group}|{day}'
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def validate(cache):
    validate_metadata_cache(cache)
    if cache['release_groups'] or cache['wikidata']:
        raise ValueError('Core label cache must be scoped to inventory records')
    for key, entry in cache['records'].items():
        try:
            rid, gid, day = key.split('|')
            if str(UUID(rid)) != rid or str(UUID(gid)) != gid or date.fromisoformat(day).isoformat() != day:
                raise ValueError
            if entry.get('artwork'):
                raise ValueError
            for label in entry.get('labels', []):
                if label['verification_status'] != 'verified_metadata' or label['entity_type'] != 'record_label':
                    raise ValueError
                if label.get('official_label_url') or label.get('catalogue_url'):
                    raise ValueError
                for item in label['provenance']:
                    if item['provider'] != 'MusicBrainz' or not item['source_url'].startswith('https://musicbrainz.org/release/'):
                        raise ValueError
                    release_id = item['source_url'].rsplit('/', 1)[-1]
                    if str(UUID(release_id)) != release_id:
                        raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError('Invalid MusicBrainz core label entry') from exc
    maintenance = cache.get('maintenance', {})
    if not isinstance(maintenance, dict):
        raise ValueError('Invalid label maintenance')
    for key, attempt in maintenance.items():
        if key not in cache['records'] or not isinstance(attempt, str):
            raise ValueError('Invalid label maintenance attempt')
        if datetime.fromisoformat(attempt).tzinfo is None:
            raise ValueError('Invalid label maintenance timestamp')
    from engine.core_artwork_refresh import validate as validate_cover_art
    validate_cover_art(cache)
    return cache


def refresh(export, cache, *, budget=20, fetch=None, pause=sleep, now=None):
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 50:
        raise ValueError('Invalid request budget')
    now = now or datetime.now(timezone.utc)
    result = deepcopy(validate(cache))
    maintenance = result.setdefault('maintenance', {})
    targets = []
    for row in export.get('releases', []):
        key = key_for(row)
        if not key or row.get('status') not in ('candidate', 'confirmed'):
            continue
        day = key.rsplit('|', 1)[-1]
        if day < now.date().isoformat() or any('labels' in e.get('manual_protected_fields', []) for e in row.get('evidence', []) if e.get('provider') == 'Electric Eye Editorial'):
            continue
        checked = maintenance.get(key)
        if checked and datetime.fromisoformat(checked) + timedelta(days=30) > now:
            continue
        targets.append((day, key, row))
    targets.sort(key=lambda t: (t[0], t[1]))
    attempted = matched = 0
    stopped = None
    for _, key, row in targets[:budget]:
        group = key.split('|')[1]
        try:
            if fetch:
                payload = fetch(group)
            else:
                url = 'https://musicbrainz.org/ws/2/release?' + urlencode({'release-group': group, 'inc': 'labels', 'fmt': 'json', 'limit': 100})
                with urlopen(Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}), timeout=30) as response:
                    payload = json.load(response)
            releases = payload.get('releases')
            count = payload.get('release-count')
            if not isinstance(releases, list) or not isinstance(count, int) or count != len(releases) or count > 100:
                raise ValueError('Incomplete release-group response')
            lines = []
            for release in releases:
                item = dict(release, **{'release-group': {'id': group}})
                lines.append(json.dumps(item).encode())
            day = key.rsplit('|', 1)[-1]
            match_export = {'releases': [{'release_group_id': group, 'candidate_dates': [day]}]}
            filtered, _ = scan(lines, match_export, {'schema_version': 1, 'release_groups': {}, 'records': {}, 'wikidata': {}}, retrieved_at=now.isoformat())
            entry = filtered['release_groups'].get(group, {'labels': [], 'artwork': []})
            prior = result['records'].get(key, {'labels': [], 'artwork': []})
            # Never erase verified matches when providers return less data.
            labels = list(prior['labels'])
            seen = {(x['name'].casefold(), x.get('territory'), x.get('catalogue_number')) for x in labels}
            for item in entry['labels']:
                marker = (item['name'].casefold(), item.get('territory'), item.get('catalogue_number'))
                if marker not in seen:
                    labels.append(item); seen.add(marker)
            result['records'][key] = {'labels': labels, 'artwork': []}
            maintenance[key] = now.isoformat()
            attempted += 1
            matched += bool(entry['labels'])
        except HTTPError as exc:
            stopped = f"HTTP {exc.code}"
            break
        except (URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
            stopped = type(exc).__name__
            break
        if attempted < min(len(targets), budget):
            pause(1.1)
    validate(result)
    return result, {'due': len(targets), 'attempted': attempted, 'matched': matched, 'stopped': stopped}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export', required=True)
    parser.add_argument('--cache', required=True)
    parser.add_argument('--budget', type=int, default=20)
    args = parser.parse_args(argv)
    export = json.loads(Path(args.export).read_text())
    cache = json.loads(Path(args.cache).read_text())
    result, report = refresh(export, cache, budget=args.budget)
    _atomic_json(args.cache, result)
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    main()
