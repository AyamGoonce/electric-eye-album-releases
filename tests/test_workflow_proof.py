import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from engine.workflow_proof import make, verify_event

NOW = datetime(2027, 1, 1, 8, tzinfo=timezone.utc)
REPO = "AyamGoonce/electric-eye-album-releases"
ENV = {"GITHUB_EVENT_NAME": "schedule", "GITHUB_REF": "refs/heads/main", "GITHUB_REPOSITORY": REPO,
       "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": "a"*40}


def event(kind="refresh"):
    return {"action": "completed", "repository": {"full_name": REPO},
            "workflow_run": {"name": ("Private core-only incremental rehearsal" if kind=="refresh" else "Publish core-only isolated preview"),
                "event": ("schedule" if kind=="refresh" else "workflow_run"),
                "status": "completed", "conclusion": "success", "head_branch": "main",
                "head_repository": {"full_name": REPO}, "id": 123, "run_attempt": 1,
                "head_sha": "a"*40, "updated_at": (NOW-timedelta(minutes=2)).isoformat()}}


class WorkflowProofTests(unittest.TestCase):
    def test_exact_scheduled_refresh_receipt(self):
        receipt = make("refresh", "b"*64, ENV)
        self.assertEqual(verify_event(receipt, event(), REPO, "refresh", now=NOW), receipt)
        for key, value in (("id",124), ("run_attempt",2), ("head_sha","c"*40), ("event","workflow_dispatch"),
                           ("head_branch","pr"), ("head_repository",{"full_name":"outsider/repo"}),
                           ("conclusion","failure"), ("name","Other"), ("updated_at",(NOW-timedelta(hours=7)).isoformat())):
            with self.subTest(key=key):
                payload = event()
                payload["workflow_run"][key] = value
                with self.assertRaises(ValueError):
                    verify_event(receipt, payload, REPO, "refresh", now=NOW)
        with self.assertRaises(ValueError):
            make("refresh", "b"*64, dict(ENV,GITHUB_EVENT_NAME="workflow_dispatch"))
        with self.assertRaises(ValueError):
            make("refresh", "b"*64, dict(ENV,GITHUB_REF="refs/heads/feature"))

    def test_preview_receipt_must_be_automatic_and_bind_commit_and_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            stamp=Path(tmp)/"stamp.json"
            stamp.write_text(json.dumps({"digest":"c"*64}))
            receipt=make("preview","b"*64,dict(ENV,GITHUB_EVENT_NAME="workflow_run"),"d"*40,stamp)
            self.assertEqual(verify_event(receipt,event("preview"),REPO,"preview",now=NOW),receipt)
            self.assertEqual(receipt["commit_sha"],"d"*40)
            self.assertEqual(len(receipt["stamp_sha256"]),64)
            manual=event("preview")
            manual["workflow_run"]["event"]="workflow_dispatch"
            with self.assertRaises(ValueError):
                verify_event(receipt,manual,REPO,"preview",now=NOW)
            with self.assertRaises(ValueError):
                verify_event(dict(receipt,commit_sha="main"),event("preview"),REPO,"preview",now=NOW)

    def test_workflows_have_only_one_scheduled_root_and_digest_receipt_handoff(self):
        root=Path(__file__).resolve().parents[1]/".github"/"workflows"
        refresh=(root/"private-core-refresh.yml").read_text()
        preview=(root/"private-core-preview.yml").read_text()
        production=(root/"production-publish.yml").read_text()
        self.assertIn("cron: '17 4 * * *'",refresh)
        self.assertNotIn("cron:", preview)
        self.assertNotIn("cron:", production)
        for source,name,expected in ((preview,"Private core-only incremental rehearsal","schedule"),
                                     (production,"Publish core-only isolated preview","workflow_run")):
            self.assertIn('workflows: ["'+name+'"]',source)
            self.assertIn("branches: [main]",source)
            self.assertIn("types: [completed]",source)
            self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository",source)
            self.assertIn("github.event.workflow_run.event == '"+expected+"'",source)
            self.assertIn("github.event.workflow_run.conclusion == 'success'",source)
            self.assertIn("actions: read",source)
            self.assertIn("run-id: ${{ github.event.workflow_run.id }}",source)
            self.assertIn("test \"$generation\" = \"$(jq -er .generation",source)
        self.assertIn('path: ${{ runner.temp }}/refresh-generation-receipt.json',refresh)
        self.assertIn('path: ${{ runner.temp }}/preview-validation-receipt.json',preview)
        self.assertIn("inputs.confirm_activation == true",production)
        self.assertIn("--validated-preview",production)
        self.assertIn("git merge-base --is-ancestor",production)


if __name__ == "__main__":
    unittest.main()
