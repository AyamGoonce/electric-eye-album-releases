"""Prevent rollback to assets containing explicitly excluded archive artwork."""
from hashlib import sha256
import json
from pathlib import Path
import re


def prune(root, approvals, exclusions):
    groups = set(exclusions.get('release_groups', []))
    urls = {'https://coverartarchive.org/release/' + x + '-500.jpg' for x in exclusions.get('images', [])}
    if not groups and not urls:
        return approvals
    result = dict(approvals)
    kept = []
    for name in approvals['assets']:
        match = re.fullmatch(r'releases-([a-f0-9]{64})\.json', name)
        try:
            raw = (Path(root) / name).read_bytes()
            if not match or sha256(raw).hexdigest() != match.group(1):
                continue
            payload = json.loads(raw)
            if any(row.get('artwork_provenance') == 'Cover Art Archive' and
                   (row.get('artwork_release_group_id') in groups or row.get('artwork_url') in urls)
                   for row in payload['releases']):
                continue
            kept.append(name)
        except (OSError, ValueError, TypeError, KeyError):
            continue
    result['assets'] = kept
    return result
