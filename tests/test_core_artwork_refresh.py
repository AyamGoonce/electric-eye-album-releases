import unittest
from copy import deepcopy
from datetime import datetime, timezone
from urllib.error import HTTPError
from engine.core_artwork_refresh import BASIS, RIGHTS, extract, refresh, validate
from preview.build_preview import public_metadata
from tests.test_core_label_refresh import CACHE, ROW

NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)
GROUP = ROW['release_group_id']
RID = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'
URL = f'https://coverartarchive.org/release/{RID}/123-500.jpg'
PAYLOAD = {'release': f'https://musicbrainz.org/release/{RID}', 'images': [{'id': 123, 'front': True, 'approved': True, 'thumbnails': {'500': URL}}]}

class CoreArtworkTests(unittest.TestCase):
    def test_extract_and_public_projection_without_apple(self):
        entry = extract(GROUP, PAYLOAD, NOW)
        self.assertEqual((entry['url'], entry['usage_basis'], entry['rights_status']), (URL, BASIS, RIGHTS))
        row = public_metadata({}, core_cover=entry)
        self.assertEqual(row['artwork_url'], URL)
        self.assertEqual(row['artwork_provenance'], 'Cover Art Archive')
        self.assertEqual(row['artwork_release_id'], RID)
        self.assertIsNone(row['album_url'])
        self.assertNotIn(row['artwork_usage'], ('licensed', 'public_domain'))

    def test_preserves_apple_alternative_and_album_link(self):
        from unittest.mock import patch
        apple = {'album_url': 'https://music.apple.com/fr/album/id1', 'artist_url': None,
                 'artwork_url': 'https://example.test/apple.jpg', 'artwork_provenance': 'Apple Search API',
                 'artwork_usage': 'apple_promotional_badge_required'}
        with patch('preview.build_preview.verified_match', return_value=apple):
            row = public_metadata({'release_group_id': GROUP}, core_cover=extract(GROUP, PAYLOAD, NOW))
        self.assertEqual(row['artwork_url'], URL)
        self.assertEqual(row['artwork_release_group_id'], GROUP)
        self.assertEqual(row['album_url'], apple['album_url'])
        self.assertEqual(row['artwork_alternatives'][0]['url'], apple['artwork_url'])

    def test_reject_unapproved_ambiguous_and_foreign_thumbnail(self):
        value = deepcopy(PAYLOAD); value['images'][0]['approved'] = False
        self.assertIsNone(extract(GROUP, value, NOW))
        value = deepcopy(PAYLOAD); value['images'].append(deepcopy(value['images'][0]))
        self.assertIsNone(extract(GROUP, value, NOW))
        value = deepcopy(PAYLOAD); value['images'][0]['thumbnails']['500'] = 'https://evil.test/image.jpg'
        self.assertIsNone(extract(GROUP, value, NOW))

    def test_cache_negative_retry_failure_preserves_success_and_exclusions(self):
        export = {'releases': [ROW]}
        cache, report = refresh(export, CACHE, now=NOW, fetch=lambda _: PAYLOAD)
        self.assertEqual(report['found'], 1)
        self.assertEqual(cache['cover_art'][GROUP]['url'], URL)
        again, report = refresh(export, cache, now=NOW, fetch=lambda _: self.fail('unexpected request'))
        self.assertEqual(report['attempted'], 0)
        self.assertEqual(again, cache)
        cache['cover_art_maintenance'][GROUP]['retry_after'] = '2026-01-01T00:00:00+00:00'
        def unavailable(_): raise HTTPError('https://coverartarchive.org', 503, 'busy', {}, None)
        after, report = refresh(export, cache, now=NOW, fetch=unavailable)
        self.assertEqual(report['stopped'], 'HTTP 503')
        self.assertEqual(after['cover_art'][GROUP], cache['cover_art'][GROUP])
        self.assertEqual(after['cover_art_maintenance'][GROUP]['status'], 'error')
        self.assertIn('cover_art_backoff_until', after)
        _, blocked = refresh(export, after, now=NOW, fetch=lambda _: self.fail('provider backoff'))
        self.assertEqual(blocked['stopped'], 'provider_backoff')
        after.pop('cover_art_backoff_until')
        after['cover_art_exclusions']['release_groups'].append(GROUP)
        after['cover_art_maintenance'][GROUP]['retry_after'] = '2026-01-01T00:00:00+00:00'
        _, report = refresh(export, after, now=NOW, fetch=lambda _: self.fail('excluded'))
        self.assertEqual(report['attempted'], 0)
        validate(after)

    def test_exclusion_cli_is_reversible_without_network(self):
        import json, tempfile
        from pathlib import Path
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from engine.core_artwork_refresh import main
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'cache.json'; path.write_text(json.dumps(CACHE))
            with patch('engine.core_artwork_refresh.urlopen', side_effect=AssertionError('unexpected network')), redirect_stdout(StringIO()):
                main(['--cache', str(path), '--exclude-image', RID + '/123'])
                self.assertIn(RID + '/123', json.loads(path.read_text())['cover_art_exclusions']['images'])
                main(['--cache', str(path), '--restore-image', RID + '/123'])
            self.assertEqual(json.loads(path.read_text())['cover_art_exclusions']['images'], [])

    def test_404_is_cached_and_manual_lock_is_respected(self):
        def missing(_): raise HTTPError('https://coverartarchive.org', 404, 'missing', {}, None)
        cache, report = refresh({'releases': [ROW]}, CACHE, now=NOW, fetch=missing)
        self.assertEqual(cache['cover_art_maintenance'][GROUP]['status'], 'not_found')
        self.assertEqual(report['attempted'], 1)
        locked = dict(ROW, evidence=[{'provider': 'Electric Eye Editorial', 'manual_protected_fields': ['artwork']}])
        _, report = refresh({'releases': [locked]}, CACHE, now=NOW, fetch=lambda _: self.fail('locked'))
        self.assertEqual(report['due'], 0)
        row = public_metadata({'evidence': [{'provider': 'Electric Eye Editorial', 'evidence_type': 'manual_editorial', 'manual_protected_fields': ['artwork']}]}, core_cover=extract(GROUP, PAYLOAD, NOW))
        self.assertIsNone(row['artwork_url'])

class ExclusionGuardTests(unittest.TestCase):
    def test_explicit_exclusion_allows_only_that_artwork_loss(self):
        from preview.build_preview import reject_metadata_loss
        old = [{'id': 'one', 'artwork_url': URL, 'artwork_provenance': 'Cover Art Archive', 'artwork_release_group_id': GROUP, 'genres': [], 'labels': []}]
        new = [{'id': 'one', 'artwork_url': None, 'genres': [], 'labels': []}]
        with self.assertRaises(ValueError):
            reject_metadata_loss(new, old)
        reject_metadata_loss(new, old, excluded_groups=[GROUP])
        reject_metadata_loss(new, old, excluded_images=[URL])
        old[0]['artwork_provenance'] = 'Apple Search API'
        with self.assertRaises(ValueError):
            reject_metadata_loss(new, old, excluded_groups=[GROUP])

    def test_excluded_assets_cannot_remain_rollback_approved(self):
        import tempfile, json
        from pathlib import Path
        from hashlib import sha256
        from preview.artwork_exclusions import prune
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rows = [{'artwork_url': URL, 'artwork_provenance': 'Cover Art Archive', 'artwork_release_group_id': GROUP}]
            raw = json.dumps({'releases': rows}).encode()
            name = 'releases-' + sha256(raw).hexdigest() + '.json'
            (root / name).write_bytes(raw)
            approved = {'schema_version': 1, 'assets': [name]}
            self.assertEqual(prune(root, approved, {'release_groups': [GROUP], 'images': []})['assets'], [])
            self.assertEqual(prune(root, approved, {'release_groups': [], 'images': [RID + '/123']})['assets'], [])
            self.assertEqual(prune(root, approved, {'release_groups': [], 'images': []})['assets'], [name])
