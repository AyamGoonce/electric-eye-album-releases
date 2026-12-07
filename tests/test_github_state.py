import io
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.request import Request

from engine.github_state import GitHubState, _SafeRedirect


class GitHubStateTests(unittest.TestCase):
    def test_requires_exact_private_repository(self):
        client = GitHubState("owner/state", "example-token")
        with patch.object(client, "_json", return_value={"private": True, "visibility": "private", "full_name": "owner/state"}):
            self.assertTrue(client.private())
        with patch.object(client, "_json", return_value={"private": True, "visibility": "internal", "full_name": "owner/state"}):
            self.assertFalse(client.private())
        with self.assertRaises(ValueError): GitHubState("owner/state/../../other", "token")

    def test_redirect_never_forwards_auth_to_asset_host(self):
        handler = _SafeRedirect()
        request = Request("https://api.github.com/repos/a/b/releases/assets/1", headers={"Authorization": "Bearer example-token"})
        redirected = handler.redirect_request(request, io.BytesIO(), 302, "Found", {}, "https://release-assets.githubusercontent.com/object?signature=secret")
        self.assertIsNone(redirected.get_header("Authorization"))
        with self.assertRaises(ValueError):
            handler.redirect_request(request, io.BytesIO(), 302, "Found", {}, "https://evil.example/asset")

    def test_refuses_to_delete_unrelated_release(self):
        client = GitHubState("owner/state", "example-token")
        record = {"release_id": 1, "asset_id": 2, "sha256": "a" * 64}
        with patch.object(client, "_require_private"), patch.object(client, "_json", return_value={"id": 1, "draft": False, "tag_name": "unrelated", "assets": []}) as api:
            with self.assertRaisesRegex(ValueError, "unexpected"):
                client.delete(record)
            self.assertEqual(api.call_count, 1)

    def test_orphan_report_is_bounded_read_only_and_detects_pointer_race(self):
        client = GitHubState("owner/state", "example-token")
        release = {"id": 9, "draft": True, "tag_name": "runtime-" + "a" * 32,
                   "created_at": "2026-12-01T00:00:00Z", "assets": []}
        with patch.object(client, "_require_private"), patch.object(client, "pointer", return_value=(None, None)), patch.object(client, "_json", return_value=[release]) as api:
            report = client.orphan_report(now=datetime(2026, 12, 7, tzinfo=timezone.utc))
            self.assertEqual([x["release_id"] for x in report["candidates"]], [9])
            self.assertEqual(api.call_args.args[0], "GET")
            self.assertTrue(report["complete"])
        with patch.object(client, "_require_private"), patch.object(client, "pointer", side_effect=[(None, None), (None, "changed")]), patch.object(client, "_json", return_value=[release]):
            with self.assertRaisesRegex(ValueError, "pointer changed"):
                client.orphan_report(now=datetime(2026, 12, 7, tzinfo=timezone.utc))
