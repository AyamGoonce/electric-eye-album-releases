from datetime import datetime, timedelta, timezone
import unittest

from engine.genre_maintenance import maintain, eligible_from_preview, cohort_diagnostics
from engine.merge_evidence_cache import merge
from engine.runtime_bundle import validate_wikidata_cache


class GenreMaintenanceTests(unittest.TestCase):
    def test_new_and_returning_candidates_enter_without_expired_records(self):
        public=[{'id':'returning','genres':['rock']},{'id':'unresolved','genres':[]}]
        export={'releases':[{'id':'returning','status':'candidate','candidate_dates':['2027-01-01']},
                            {'id':'unresolved','status':'candidate','candidate_dates':['2027-01-01']},
                            {'id':'new','status':'candidate','candidate_dates':['2027-01-02']},
                            {'id':'new-confirmed','status':'confirmed','candidate_dates':['2027-01-03']},
                            {'id':'expired','status':'candidate','candidate_dates':['2026-01-01']}]}
        eligible,unclassified=eligible_from_preview(export,public,'2026-12-26')
        self.assertEqual(eligible,{'returning','unresolved','new','new-confirmed'})
        self.assertEqual(unclassified,{'unresolved','new','new-confirmed'})
    def test_cohorts_count_new_and_returning_without_expired_candidates(self):
        returning='00000000-0000-4000-8000-000000000001';new='00000000-0000-4000-8000-000000000002'
        def row(identifier,artist,date):return {'id':identifier,'artist':artist,'artist_ids':[returning if artist=='Old' else new],
            'candidate_dates':[date],'status':'candidate','evidence':[],'genre_classifications':[],'artwork':[]}
        public=[{'id':'prior','genres':['rock'],'date':'2027-01-01'}]
        export={'releases':[row('prior','Old','2027-01-01'),row('returning','Old','2027-02-01'),
                            row('new','New','2027-03-01'),row('expired','New','2026-01-01')]}
        cache={'schema_version':1,'artists':{returning:{'status':'matched','entity':'https://www.wikidata.org/entity/Q10','labels':['rock']},
                                             new:{'status':'matched','entity':'https://www.wikidata.org/entity/Q11','labels':['jazz']}}}
        eligible,_=eligible_from_preview(export,public,'2026-12-26')
        report=cohort_diagnostics(export,public,eligible,cache)
        self.assertEqual(report,{'new_candidate_releases':2,'new_candidates_classified':2,'new_artists':1,'new_artists_classified':1,'returning_artist_candidates_classified':1})
    def test_existing_presentation_alias_is_not_counted_as_new(self):
        public=[{'id':'visible','genres':['rock'],'date':'2027-01-01'}]
        export={'releases':[{'id':'alias','status':'candidate','candidate_dates':['2027-01-01']}]}
        eligible,unclassified=eligible_from_preview(export,public,'2026-12-26',{'alias':'visible'})
        self.assertIn('alias',eligible);self.assertNotIn('alias',unclassified)
        report=cohort_diagnostics(export,public,eligible,{'schema_version':1,'artists':{}},aliases={'alias':'visible'})
        self.assertEqual(report['new_candidate_releases'],0)
    def setUp(self):
        self.now = datetime(2026, 12, 6, tzinfo=timezone.utc)
        self.ids = ["00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"]
        self.rows = [{"artist_ids": [i], "candidate_dates": [d]} for i, d in zip(self.ids, ["2027-03-01", "2026-12-07"])]
        self.cache = {"schema_version": 1, "artists": {}}

    def test_priority_cache_and_future_release_inheritance(self):
        def fetch(url):
            self.assertIn(self.ids[1], url)
            return {"results": {"bindings": [{"mbid": {"value": self.ids[1]}, "artist": {"value": "http://www.wikidata.org/entity/Q10"}, "genreLabel": {"value": "jazz"}}]}}
        cache, report = maintain(self.rows, self.cache, budget=1, now=self.now, fetch=fetch)
        self.assertEqual(report["states"], {"pending": 1, "resolved": 1})
        self.assertEqual(cache["artists"][self.ids[1]]["labels"], ["jazz"])
        validate_wikidata_cache(cache)
        only_same_artist = [dict(self.rows[1], candidate_dates=["2027-12-01"])]
        _, report = maintain(only_same_artist, cache, budget=1, now=self.now + timedelta(days=1), fetch=lambda _: self.fail("fresh artist queried again"))
        self.assertEqual(report["requested"], 0)

    def test_failure_is_persisted_and_later_recovers(self):
        def fail(_): raise OSError("outage")
        cache, report = maintain(self.rows, self.cache, budget=1, now=self.now, fetch=fail)
        self.assertEqual(report["failure"], "OSError")
        self.assertEqual(cache["maintenance"]["artists"][self.ids[1]]["state"], "error")
        cache, report = maintain([self.rows[1]], cache, budget=1, now=self.now + timedelta(minutes=30), fetch=lambda _: self.fail("retried too soon"))
        self.assertEqual(report["requested"], 0)
        cache, report = maintain([self.rows[1]], cache, budget=1, now=self.now + timedelta(hours=2), fetch=lambda _: {"results": {"bindings": []}})
        self.assertEqual(cache["maintenance"]["artists"][self.ids[1]]["state"], "unresolved")
        self.assertIsNone(report["failure"])

    def test_queue_survives_runtime_cache_merge(self):
        cache, _ = maintain(self.rows, self.cache, budget=1, now=self.now, fetch=lambda _: {"results": {"bindings": []}})
        merged = merge(self.cache, cache, "wikidata")
        self.assertEqual(merged["maintenance"], cache["maintenance"])
        validate_wikidata_cache(merged)

    def test_existing_unresolved_is_reclassified_offline_after_taxonomy_update(self):
        identifier = self.ids[0]
        cache = {"schema_version": 1, "artists": {identifier: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q10", "labels": ["Q3071"], "checked_at": self.now.isoformat()}},
                 "maintenance": {"schema_version": 1, "artists": {identifier: {"state": "unresolved", "attempts": 0, "updated_at": self.now.isoformat(), "due_at": (self.now + timedelta(days=10)).isoformat(), "release_date": "2027-03-01"}}}}
        updated, report = maintain([self.rows[0]], cache, now=self.now + timedelta(days=1), fetch=lambda _: self.fail("must stay offline"))
        self.assertEqual(updated["maintenance"]["artists"][identifier]["state"], "resolved")
        self.assertEqual(report["requested"], 0)
