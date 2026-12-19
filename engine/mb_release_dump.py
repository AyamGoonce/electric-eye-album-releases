"""Join MusicBrainz release-dump core facts to an existing inventory.

Only matching official, date-compatible releases contribute labels. The raw
mixed-license dump is read as a stream and never written by this module.
"""
import argparse
from copy import deepcopy
from datetime import date, datetime, timezone
import json
from hashlib import sha256
import re
from pathlib import Path
import tarfile
from uuid import UUID

from engine.mb_dump import bounded_lines
from engine.metadata_refresh import _atomic_json, parse_musicbrainz_release_metadata
from engine.release_metadata import validate_metadata_cache


def _uuid(value):
    try:
        return str(UUID(value)) if isinstance(value, str) else None
    except ValueError:
        return None


def targets_from_export(export):
    targets = {}
    for row in export.get('releases', []):
        gid = _uuid(row.get('release_group_id'))
        if not gid or row.get('edition', 'original') != 'original':
            continue
        dates = set(row.get('candidate_dates') or [])
        if row.get('verified_date'):
            dates.add(row['verified_date'])
        valid = set()
        for value in dates:
            try:
                if isinstance(value, str) and len(value) == 10:
                    valid.add(date.fromisoformat(value).isoformat())
            except ValueError:
                pass
        if valid:
            targets.setdefault(gid, set()).update(valid)
    return targets


def scan(lines, export, cache, *, retrieved_at):
    result = deepcopy(validate_metadata_cache(cache))
    targets = targets_from_export(export)
    grouped = {}
    scanned = matched = malformed = 0
    for line in lines:
        scanned += 1
        try:
            release = json.loads(line)
            if not isinstance(release, dict):
                raise ValueError('invalid release')
            group = release.get('release-group') or {}
            gid = _uuid(group.get('id')) if isinstance(group, dict) else None
            rid = _uuid(release.get('id'))
            if gid not in targets or not rid:
                continue
            if release.get('status') != 'Official' or release.get('date') not in targets[gid]:
                continue
            # Explicitly project CC0 fields before handing data to the existing
            # metadata parser; restricted tags/genres never enter the cache.
            clean = {'id': rid, 'country': release.get('country'), 'label-info': []}
            for info in release.get('label-info') or []:
                if not isinstance(info, dict) or not isinstance(info.get('label'), dict):
                    continue
                label = info['label']
                kind = str(label.get('type') or '').strip().casefold()
                if kind not in {'', 'original production', 'reissue production', 'imprint'}:
                    continue
                clean['label-info'].append({'catalog-number': info.get('catalog-number'),
                                            'label': {'name': label.get('name'), 'type': label.get('type')}})
            if clean['label-info']:
                grouped.setdefault(gid, []).append(clean)
                matched += 1
        except (ValueError, TypeError, UnicodeDecodeError, AttributeError):
            malformed += 1
    # A corrupt or oversized record makes the scan incomplete; do not install
    # a partial cache that could be mistaken for a fully processed generation.
    if malformed:
        raise ValueError(f'Incomplete release dump: {malformed} malformed records')
    for gid, releases in grouped.items():
        parsed = parse_musicbrainz_release_metadata({'releases': releases}, release_group_id=gid, retrieved_at=retrieved_at)
        old = result['release_groups'].get(gid, {'labels': [], 'artwork': []})
        # Preserve previous facts and provenance; downstream enrichment merges
        # duplicate assignments in the established deterministic path.
        labels = list(old.get('labels', []))
        known = {(x.get('name', '').casefold(), x.get('territory'), x.get('catalogue_number'),
                  tuple(sorted(p['source_url'] for p in x.get('provenance', [])))) for x in labels}
        for item in parsed['labels']:
            key = (item['name'].casefold(), item.get('territory'), item.get('catalogue_number'),
                   tuple(sorted(p['source_url'] for p in item['provenance'])) )
            if key not in known:
                labels.append(item)
                known.add(key)
        result['release_groups'][gid] = {'labels': labels, 'artwork': old.get('artwork', [])}
    validate_metadata_cache(result)
    return result, {'scanned': scanned, 'target_groups': len(targets), 'matched_releases': matched,
                    'matched_groups': len(grouped)}


def import_archive(path, export, cache, *, retrieved_at):
    with tarfile.open(path, 'r|*') as archive:
        for member in archive:
            if member.isfile() and member.name.rsplit('/', 1)[-1] == 'release':
                with archive.extractfile(member) as stream:
                    return scan(bounded_lines(stream, 16_000_000), export, cache, retrieved_at=retrieved_at)
    raise ValueError('Release dump data member missing')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, help='Pre-verified official release.tar.xz')
    parser.add_argument('--sha256', required=True, help='Official SHA256SUMS digest for the archive')
    parser.add_argument('--export', required=True)
    parser.add_argument('--cache', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    if not re.fullmatch(r'[0-9a-f]{64}', args.sha256):
        parser.error('Invalid SHA-256 digest')
    digest = sha256()
    with open(args.archive, 'rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != args.sha256:
        raise ValueError('Release dump checksum mismatch')
    export = json.loads(Path(args.export).read_text())
    cache = json.loads(Path(args.cache).read_text())
    output, report = import_archive(args.archive, export, cache, retrieved_at=datetime.now(timezone.utc).isoformat())
    _atomic_json(args.output, output)
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    main()
