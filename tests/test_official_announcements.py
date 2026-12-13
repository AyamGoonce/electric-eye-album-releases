from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
import json

from engine.official_announcements import catalogue_target, extract_article, extract_catalogue
from engine.core_bootstrap import main
from preview.build_preview import build

URL = "https://www.purenoise.net/2026/silent-planet-announces-new-album/"
NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)
HTML = '''<p><a href="/artists/silent-planet/">Silent Planet</a> announced their new album
<a href="/releases/pne496-infinite-sleep/">Infinite Sleep</a>, out on January 29, 2027.</p>'''


class OfficialAnnouncementTests(TestCase):
    def row(self, html=HTML, headline="Silent Planet Announces New Album"):
        return extract_article(html, URL, headline, today=date(2026, 12, 13), observed_at=NOW.isoformat())

    def test_explicit_album_fact_and_ambiguous_evidence(self):
        row = self.row()
        self.assertEqual((row["artist"], row["title"], row["date"]), ("Silent Planet", "Infinite Sleep", "2027-01-29"))
        self.assertNotIn("release_group_id", row)
        self.assertIsNone(self.row(HTML.replace("January 29, 2027", "January 29, 2027 and out on February 5, 2027")))
        self.assertIsNone(self.row(HTML.replace("/artists/silent-planet/", "/artists/unrelated/"), headline="Someone Else Announces New Album"))
        self.assertIsNone(self.row(HTML.replace("out on January 29, 2027", "on tour January 29, 2027")))
        self.assertIsNone(self.row(HTML.replace("out on January 29, 2027", "first single is out on January 29, 2027")))

    def test_persistent_reconciliation_and_public_projection_without_musicbrainz(self):
        # Keep the lifecycle fixture future-dated beyond the real release so
        # unattended regression tests do not fail after January 2027.
        future = dict(self.row(), date="2099-01-29")
        batch = {"status": "complete", "rows": [future], "research": []}
        empty = {"status": "partial", "rows": [], "research": []}
        report = {"attempted": 0, "accepted": 0}
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()):
            path = Path(temp)
            args = ["--official", "--checkpoint-root", str(path / "checkpoint"), "--bundle-root", str(path / "bundle")]
            with patch("engine.core_bootstrap.collect", return_value=(empty, report)), patch("engine.official_announcements.collect", return_value=batch):
                main(args)
            pointer = path / "bundle" / "CURRENT"
            build(path / "bundle", path / "public", core_only=True)
            public = path / "public"
            payload = json.loads((public / json.loads((public / "current.json").read_text())["asset"]).read_text())
            self.assertEqual([(x["artist"], x["title"]) for x in payload["releases"]], [("Silent Planet", "Infinite Sleep")])
            self.assertTrue(payload["releases"][0]["date_verified"])
            self.assertEqual(payload["releases"][0]["labels"], [{"name": "Pure Noise Records", "url": "https://www.purenoise.net/"}])
            identifier = payload["releases"][0]["id"]
            with patch("engine.core_bootstrap.collect", return_value=(empty, report)), patch("engine.official_announcements.collect", return_value={"status": "failed", "rows": [], "research": []}):
                main(args)
            build(path / "bundle", public, core_only=True)
            next_payload = json.loads((public / json.loads((public / "current.json").read_text())["asset"]).read_text())
            self.assertEqual(next_payload["releases"][0]["id"], identifier)

    def test_linked_label_catalogue_requires_matching_identity_and_full_date(self):
        article = '''<p><a href="/artists/cloud-nothings/">Cloud Nothings</a> announce their new album
        <a href="/releases/pne494-example/">What Kind of Hell Did You Survive?</a>, arriving January 29th.</p>'''
        headline = "Cloud Nothings Announce New Album What Kind of Hell Did You Survive?"
        target = catalogue_target(article, URL, headline)
        page = "<h4>Cloud Nothings<br>What Kind of Hell Did You Survive?<br>January 29, 2027</h4>"
        row = extract_catalogue(page, target, URL, today=NOW.date(), observed_at=NOW.isoformat())
        self.assertEqual(row["date"], "2027-01-29")
        self.assertIsNone(extract_catalogue(page.replace("Cloud Nothings", "Different Artist"), target, URL, today=NOW.date(), observed_at=NOW.isoformat()))
        self.assertIsNone(catalogue_target(article.replace("January 29th", "January 29, 2027 and February 5, 2027"), URL, headline))
