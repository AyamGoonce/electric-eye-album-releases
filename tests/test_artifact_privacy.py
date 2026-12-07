from pathlib import Path
import json
import unittest


class ArtifactPrivacyTests(unittest.TestCase):
    def test_public_seed_contains_no_supplementary_genres(self):
        root = Path(__file__).resolve().parents[1]
        cache = json.loads((root / "data/genre_cache.json").read_text())
        self.assertEqual(cache, {"schema_version": 1, "artists": {}, "release_groups": {}})

    def test_runtime_does_not_fetch_uncleared_supplementary_genres(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/shadow-runtime.yml").read_text()
        self.assertNotIn("python -m engine.enrichment_queue", workflow)

    def test_preview_remains_manual_while_private_seed_is_unavailable(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/publish-preview.yml").read_text()
        self.assertIn("  workflow_dispatch:", workflow)
        self.assertNotIn("  push:", workflow)
        self.assertIn("preview.rollback_preview", workflow)
        self.assertIn("python -m engine.github_state recover", workflow)
        self.assertIn('test "$RETENTION_CONFIRMED" = true', workflow)
        self.assertIn("from engine.retention_audit import audit,enforce", workflow)
        self.assertNotIn("gh run download", workflow)

    def test_raw_shadow_uploads_fail_closed_on_private_check(self):
        root = Path(__file__).resolve().parents[1]
        paths = [root / ".github/workflows" / ("shadow-" + name + ".yml")
                 for name in ("runtime", "all", "rss", "calendar", "wikidata")]
        paths.append(root / "docs/production-publication.yml.template")
        paths.append(root / ".github/workflows/audit-all.yml")
        for path in paths:
            text = path.read_text()
            with self.subTest(path=path.name):
                self.assertIn("id: artifact_privacy", text)
                self.assertIn("if: always() && steps.artifact_privacy.outcome == 'success'", text)
                self.assertIn('GitHubState(os.environ["GITHUB_REPOSITORY"], os.environ["EE_ARTIFACT_TOKEN"]).private()', text)
                self.assertLess(text.index("id: artifact_privacy"), text.index("uses: actions/upload-artifact"))
