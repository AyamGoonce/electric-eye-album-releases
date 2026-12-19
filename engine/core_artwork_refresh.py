"""Bounded Cover Art Archive matching for existing release groups.

The archive approves image selection, not copyright licences. Usage metadata
records the owner's requested editorial display basis without asserting a grant.
"""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from engine.core_label_refresh import key_for
from engine.metadata_refresh import USER_AGENT, _atomic_json

BASIS = 'owner_directed_editorial_display'
RIGHTS = 'copyright_applies_permission_not_established'


def _uuid(value):
    try:
        return str(UUID(value)) if isinstance(value, str) else None
    except ValueError:
        return None


def validate(cache):
    art = cache.get('cover_art', {})
    jobs = cache.get('cover_art_maintenance', {})
    exclusions = cache.get('cover_art_exclusions', {'release_groups': [], 'images': []})
    if not isinstance(art, dict) or not isinstance(jobs, dict) or not isinstance(exclusions, dict) or set(exclusions) != {'release_groups', 'images'}:
        raise ValueError('Invalid cover art cache')
    for key in ('release_groups', 'images'):
        if not isinstance(exclusions[key], list) or len(exclusions[key]) != len(set(exclusions[key])):
            raise ValueError('Invalid cover art exclusions')
    if any(_uuid(x) != x for x in exclusions['release_groups']):
        raise ValueError('Invalid excluded release group')
    if any(not isinstance(x, str) or not re.fullmatch(r'[0-9a-f-]{36}/[1-9][0-9]*', x) or _uuid(x.split('/')[0]) != x.split('/')[0] for x in exclusions['images']):
        raise ValueError('Invalid excluded cover art image')
    for gid, entry in art.items():
        if _uuid(gid) != gid or not isinstance(entry, dict) or set(entry) != {'release_id', 'image_id', 'url', 'checked_at', 'usage_basis', 'rights_status'}:
            raise ValueError('Invalid cover art entry')
        rid, iid = entry['release_id'], entry['image_id']
        if _uuid(rid) != rid or not isinstance(iid, str) or not re.fullmatch(r'[1-9][0-9]*', iid):
            raise ValueError('Invalid cover art identity')
        if entry['url'] != f'https://coverartarchive.org/release/{rid}/{iid}-500.jpg' or entry['usage_basis'] != BASIS or entry['rights_status'] != RIGHTS:
            raise ValueError('Invalid cover art attribution')
        if datetime.fromisoformat(entry['checked_at']).tzinfo is None:
            raise ValueError('Invalid cover art timestamp')
    for gid, job in jobs.items():
        if _uuid(gid) != gid or not isinstance(job, dict) or set(job) != {'status', 'checked_at', 'retry_after'} or job['status'] not in {'found', 'not_found', 'error'}:
            raise ValueError('Invalid cover art retry state')
        if any(datetime.fromisoformat(job[k]).tzinfo is None for k in ('checked_at', 'retry_after')):
            raise ValueError('Invalid cover art retry timestamp')
    if cache.get('cover_art_backoff_until') is not None and datetime.fromisoformat(cache['cover_art_backoff_until']).tzinfo is None:
        raise ValueError('Invalid cover art provider backoff')
    return cache


def extract(group, payload, now):
    if not isinstance(payload, dict) or not isinstance(payload.get('images'), list):
        raise ValueError('Invalid archive response')
    release = payload.get('release') or ''
    match = re.fullmatch(r'https?://musicbrainz\.org/release/([0-9a-f-]{36})', release)
    if not match or _uuid(match.group(1)) != match.group(1):
        raise ValueError('Invalid archive release identity')
    rid = match.group(1)
    candidates = []
    for image in payload['images']:
        if not isinstance(image, dict) or image.get('front') is not True or image.get('approved') is not True:
            continue
        iid = str(image.get('id', ''))
        if not re.fullmatch(r'[1-9][0-9]*', iid):
            continue
        thumbnail = (image.get('thumbnails') or {}).get('500')
        expected = f'coverartarchive.org/release/{rid}/{iid}-500.jpg'
        if thumbnail not in ('http://' + expected, 'https://' + expected):
            continue
        candidates.append({'release_id': rid, 'image_id': iid, 'url': 'https://' + expected,
                           'checked_at': now.isoformat(), 'usage_basis': BASIS, 'rights_status': RIGHTS})
    # Ambiguity is safer than silently choosing between multiple front covers.
    return candidates[0] if len(candidates) == 1 else None


def refresh(export, cache, *, public_rows=(), budget=20, fetch=None, pause=sleep, now=None):
    from engine.core_label_refresh import validate as validate_core
    validate_core(cache)
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 50:
        raise ValueError('Invalid cover art request budget')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('Timezone required')
    result = deepcopy(cache)
    art = result.setdefault('cover_art', {})
    jobs = result.setdefault('cover_art_maintenance', {})
    excludes = result.setdefault('cover_art_exclusions', {'release_groups': [], 'images': []})
    visible = {r['id']: r for r in public_rows if isinstance(r, dict) and isinstance(r.get('id'), str)}
    targets = {}
    for row in export.get('releases', []):
        key = key_for(row)
        if not key or row.get('status') not in ('candidate', 'confirmed'):
            continue
        gid, day = key.split('|')[1:]
        if day < now.date().isoformat() or gid in excludes['release_groups']:
            continue
        if any('artwork' in e.get('manual_protected_fields', []) for e in row.get('evidence', []) if e.get('provider') == 'Electric Eye Editorial'):
            continue
        prior = jobs.get(gid)
        if prior and datetime.fromisoformat(prior['retry_after']) > now:
            continue
        public = visible.get(row['id']) or {}
        # Prefer missing public art; then offer alternatives to Apple artwork.
        rank = 0 if not public.get('artwork_url') else 1 if public.get('artwork_provenance') == 'Apple Search API' else 2
        targets[gid] = min(targets.get(gid, (rank, day)), (rank, day))
    ordered = sorted(targets, key=lambda x: (*targets[x], x))[:budget]
    report = {'due': len(targets), 'attempted': 0, 'found': 0, 'stopped': None}
    if result.get('cover_art_backoff_until') and datetime.fromisoformat(result['cover_art_backoff_until']) > now:
        report['stopped'] = 'provider_backoff'
        return result, report
    for index, gid in enumerate(ordered):
        try:
            if fetch:
                payload = fetch(gid)
            else:
                url = 'https://coverartarchive.org/release-group/' + gid
                with urlopen(Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}), timeout=30) as response:
                    data = response.read(2_000_001)
                    if len(data) > 2_000_000: raise ValueError('Archive response too large')
                    payload = json.loads(data)
            entry = extract(gid, payload, now)
            if entry and entry['release_id'] + '/' + entry['image_id'] not in excludes['images']:
                art[gid] = entry
                report['found'] += 1
            status = 'found' if entry else 'not_found'
            jobs[gid] = {'status': status, 'checked_at': now.isoformat(),
                         'retry_after': (now + timedelta(days=30 if entry else 7)).isoformat()}
            report['attempted'] += 1
        except HTTPError as exc:
            if exc.code == 404:
                jobs[gid] = {'status': 'not_found', 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(days=7)).isoformat()}
                report['attempted'] += 1
            else:
                jobs[gid] = {'status': 'error', 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(hours=6)).isoformat()}
                report['stopped'] = f'HTTP {exc.code}'
                result['cover_art_backoff_until'] = (now + timedelta(hours=6)).isoformat()
                break
        except (URLError, OSError, ValueError, TypeError, KeyError) as exc:
            jobs[gid] = {'status': 'error', 'checked_at': now.isoformat(), 'retry_after': (now + timedelta(hours=6)).isoformat()}
            report['stopped'] = type(exc).__name__
            result['cover_art_backoff_until'] = (now + timedelta(hours=6)).isoformat()
            break
        if index + 1 < len(ordered): pause(1.1)
    validate_core(result)
    return result, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export')
    parser.add_argument('--cache', required=True)
    parser.add_argument('--preview-root')
    parser.add_argument('--budget', type=int, default=20)
    parser.add_argument('--exclude-group')
    parser.add_argument('--restore-group')
    parser.add_argument('--exclude-image', help='release UUID/image ID')
    parser.add_argument('--restore-image', help='release UUID/image ID')
    args = parser.parse_args(argv)
    cache = json.loads(Path(args.cache).read_text())
    if sum(bool(x) for x in (args.exclude_group, args.restore_group, args.exclude_image, args.restore_image)) > 1:
        parser.error('Choose one exclusion action')
    if args.exclude_group or args.restore_group:
        gid = args.exclude_group or args.restore_group
        if _uuid(gid) != gid or (args.exclude_group and args.restore_group): parser.error('Invalid exclusion')
        exclusions = cache.setdefault('cover_art_exclusions', {'release_groups': [], 'images': []})
        groups = set(exclusions['release_groups'])
        if args.exclude_group: groups.add(gid)
        else: groups.discard(gid)
        exclusions['release_groups'] = sorted(groups)
    if args.exclude_image or args.restore_image:
        image = args.exclude_image or args.restore_image
        exclusions = cache.setdefault('cover_art_exclusions', {'release_groups': [], 'images': []})
        images = set(exclusions['images'])
        if args.exclude_image: images.add(image)
        else: images.discard(image)
        exclusions['images'] = sorted(images)
    if args.exclude_group or args.restore_group or args.exclude_image or args.restore_image:
        from engine.core_label_refresh import validate as validate_core
        validate_core(cache)
        _atomic_json(args.cache, cache)
        print(json.dumps({'updated_exclusions': True}))
        return
    if not args.export: parser.error('--export is required for refresh')
    rows = []
    if args.preview_root:
        from hashlib import sha256
        root = Path(args.preview_root)
        pointer = json.loads((root / 'current.json').read_text())
        name = pointer.get('asset', '')
        if not re.fullmatch(r'releases-[0-9a-f]{64}\.json', name): raise ValueError('Invalid preview asset')
        data = (root / name).read_bytes()
        if sha256(data).hexdigest() != pointer.get('sha256'): raise ValueError('Preview checksum mismatch')
        rows = json.loads(data)['releases']
    updated, report = refresh(json.loads(Path(args.export).read_text()), cache, public_rows=rows, budget=args.budget)
    _atomic_json(args.cache, updated)
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    main()
