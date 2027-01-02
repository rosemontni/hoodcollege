import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from hood_pipeline.application.connection_network import build_cumulative_connections
from hood_pipeline.infrastructure.extraction.heuristic_people_extractor import HeuristicPeopleExtractor
from hood_pipeline.infrastructure.extraction.hood_disambiguator import HoodDisambiguator
from hood_pipeline.infrastructure.persistence.sqlite import SQLiteStore
from hood_pipeline.infrastructure.sources.news_browser import publisher_url, screen
from hood_pipeline.news_import import import_article, pending
from hood_pipeline.news_search import merge


class NewsImportTest(unittest.TestCase):
    def test_skip_locked_and_incomplete_pages(self):
        paragraphs = ["word " * 60] * 3
        for text in ("Subscribe to continue reading", "Already a subscriber?", "Sign in to read this story"):
            self.assertEqual(screen(dict(text=text, paragraphs=paragraphs, locked=False)), "Restricted")
        self.assertEqual(screen(dict(locked=True)), "Restricted")
        self.assertEqual(screen(dict(locked=False, text="", paragraphs=["teaser"])), "No full article")
        self.assertIsNone(screen(dict(locked=False, text="Story", paragraphs=paragraphs)))

    def test_publisher_boundaries(self):
        for url in ("https://fakeexample.org/story", "https://example.org@other.org/",
                    "https://example.org:123/story", "http://example.org/", "file:///tmp"):
            self.assertIsNone(publisher_url(url, "example.org"))
        self.assertEqual(publisher_url("https://www.example.org/article?id=5&utm_source=x#text", "example.org"),
                         "https://www.example.org/article?id=5")

    def test_retry_only_temporary_failures(self):
        rows = [{"title": "a", "status": status} for status in
                ["Restricted", "Collected", "Retry", "Unavailable", "No full article"]]
        self.assertEqual(pending(rows), [rows[2]])

    def test_search_refresh_preserves_completed_links(self):
        hit = dict(url="https://news.google.com/rss/articles/a", title="Hood College",
                   published="2026-12-01", source_id="example.org")
        prior = dict(hit, status="Collected", people_count=2)
        refreshed = merge([prior], [dict(hit, url="https://news.google.com/rss/articles/b")])
        self.assertEqual(refreshed, [prior])
        self.assertFalse(pending(refreshed))

    def test_publisher_evidence_to_network(self):
        with TemporaryDirectory() as root:
            db = SQLiteStore(Path(root) / "test.db")
            db.initialize()
            clock = Mock()
            clock.now.return_value = datetime(2026, 12, 30, tzinfo=timezone.utc)
            services = SimpleNamespace(sqlite=db, clock=clock, extractor=HeuristicPeopleExtractor(),
                                       disambiguator=HoodDisambiguator())
            hit = dict(source_id="example.org", title="Hood College", published="2026-12-23")
            url = "https://example.org/story"
            body = "Dr. Jordan M. Lane and Dr. Morgan Greene spoke at Hood College."
            self.assertEqual(import_article(services, hit, url, "Other college."), "No campus match")
            self.assertEqual(import_article(services, hit, url, "Fort Hood College Fair"), "No campus match")
            self.assertEqual(import_article(services, hit, url, body), "Collected")
            self.assertEqual(import_article(services, hit, url, body), "Already collected")
            self.assertEqual(import_article(services, hit, url+"2", body), "Duplicate text")
            day = clock.now().date()
            evidence = db.network_evidence_through_date(day)
            self.assertEqual({m["name"] for m in evidence}, {"Jordan M. Lane", "Morgan Greene"})
            self.assertEqual(len(build_cumulative_connections(evidence, day)), 1)
            with db.session() as conn:
                self.assertEqual(conn.execute("SELECT body FROM articles").fetchone()[0], "")
