from pathlib import Path
import unittest


class ArtifactPrivacyTests(unittest.TestCase):
    def test_raw_shadow_uploads_fail_closed_on_private_check(self):
        root = Path(__file__).resolve().parents[1]
        paths = [root / ".github/workflows" / ("shadow-" + name + ".yml")
                 for name in ("runtime", "all", "rss", "calendar", "wikidata")]
        paths.append(root / "docs/production-publication.yml.template")
        for path in paths:
            text = path.read_text()
            with self.subTest(path=path.name):
                self.assertIn("id: artifact_privacy", text)
                self.assertIn("if: always() && steps.artifact_privacy.outcome == 'success'", text)
                self.assertIn('GitHubState(os.environ["GITHUB_REPOSITORY"], os.environ["EE_ARTIFACT_TOKEN"]).private()', text)
                self.assertLess(text.index("id: artifact_privacy"), text.index("uses: actions/upload-artifact"))
