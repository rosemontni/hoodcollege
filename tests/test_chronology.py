import unittest
from datetime import datetime
from types import SimpleNamespace

from hood_pipeline.application.chronology import event_dates


class EventTests(unittest.TestCase):
    def dates(self, body, title="Basketball"):
        article = SimpleNamespace(title=title, published_at=datetime(2026, 12, 30), body=body)
        return [e["date"] for e in event_dates(article)]

    def test_events_cross_year_and_deduplicate(self):
        body = "Hood will play on Wednesday, January 6 at 7 p.m.\nHood returns to York on January 6th, 2027."
        self.assertEqual(self.dates(body), ["2027-01-06"])

    def test_false_positives(self):
        for body in [
            "Hood will return on February 31.",
            "Hood will return on Friday, January 6.",
            "Hood will host an event December 21, 2026.",
            "Hood will host an event December 21, 2027.",
            "Hood will host a concert on January 8 but it was cancelled.",
            "Hood welcomes the class of 2027 on January 4.",
        ]:
            with self.subTest(body=body):
                self.assertEqual(self.dates(body), [])

    def test_distinct_dates(self):
        self.assertEqual(self.dates("Hood will host events January 1 and January 8, 2027."),
                         ["2027-01-01", "2027-01-08"])
