from pathlib import Path
import unittest


class WorkflowSafetyTests(unittest.TestCase):
    def test_manual_preview_cannot_bypass_cleared_source_gate(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/publish-preview.yml").read_text()
        self.assertIn("--core-only", workflow)
        self.assertIn("preview.rollback_preview", workflow)
        self.assertNotIn("engine.apple_wikidata", workflow)
        self.assertNotIn("engine.artist_crosswalk", workflow)

