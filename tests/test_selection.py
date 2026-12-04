from copy import deepcopy
import unittest
from engine.identity import match_release
from engine.verification import verify_date
from engine.editorial import assess, DEFAULT_POLICY, GENRES, validate_policy

class SelectionTests(unittest.TestCase):
    def test_identity(self):
        row={"id":"local","title":"Album","artist_ids":["a"],"release_type":"album","release_group_id":"mb"}
        self.assertEqual(match_release(dict(row,date="2027-03-01"),[row]),("match",["local"]))
        self.assertEqual(match_release(dict(row,release_group_id="other"),[row]),("unresolved",[]))
        self.assertEqual(match_release(dict(row,release_group_id=None),[row]),("review",["local"]))

    def evidence(self, **kw):
        e={"kind":"official_release","date":"2027-01-15","origin_id":"label","source_url":"https://example.org","territory":"worldwide","authority":"primary"}
        e.update(kw)
        return e

    def test_dates(self):
        self.assertEqual(verify_date([self.evidence()])["status"],"verified")
        self.assertEqual(verify_date([self.evidence(kind="radio_add")])["status"],"unverified")
        self.assertEqual(verify_date([self.evidence(),self.evidence(date="2027-02-01")])["status"],"conflict")
        self.assertEqual(verify_date([self.evidence(authority="editorial")]*2)["status"],"unverified")
        self.assertEqual(verify_date([self.evidence(authority="editorial"),self.evidence(authority="editorial",origin_id="magazine")])["status"],"verified")

    def test_equal_genre_paths(self):
        evidence=[{"category":c,"strength":1,"audited":True,"source_url":"https://example.org"} for c in ["career","critical","scope"]]
        for genre in GENRES:
            self.assertEqual(assess({"genres":[genre],"release_type":"album","verification":"verified"},evidence)["status"],"high")

    def test_unverified_override(self):
        self.assertEqual(assess({"override":"include","genres":["jazz"],"release_type":"album"},[])["status"],"research")

    def test_no_popularity_requirement(self):
        evidence=[{"category":c,"strength":1,"audited":True,"source_url":"https://example.org"} for c in ["career","critical","scope"]]
        result=assess({"genres":["blues"],"release_type":"album","verification":"verified"},evidence)
        self.assertEqual(result["status"],"high")
        self.assertEqual(result["breakdown"]["audience"],0)

    def test_policy_thresholds_are_configurable(self):
        policy = deepcopy(DEFAULT_POLICY)
        policy["version"] = "strict-test"
        policy["thresholds"]["album_assess"] = 80
        evidence = [{"category": c, "strength": 1, "audited": True,
                     "source_url": "https://example.org"}
                    for c in ["career", "critical", "scope"]]
        result = assess({"genres": ["rock"], "release_type": "album",
                         "verification": "verified"}, evidence, policy=policy)
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["policy_version"], "strict-test")

    def test_invalid_policy_is_rejected(self):
        policy = deepcopy(DEFAULT_POLICY)
        policy["thresholds"]["review"] = 101
        with self.assertRaises(ValueError):
            validate_policy(policy)
