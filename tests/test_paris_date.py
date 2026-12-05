from datetime import date, datetime, timezone
import unittest

from engine.adapters import paris_today


class ParisDateTests(unittest.TestCase):
    def test_discovery_uses_paris_date_at_utc_midnight_boundary(self):
        self.assertEqual(paris_today(datetime(2026, 12, 5, 23, 30, tzinfo=timezone.utc)), date(2026, 12, 6))
        with self.assertRaises(ValueError):
            paris_today(datetime(2026, 12, 5, 23, 30))

