import sqlite3
import unittest
from datetime import datetime
from hood_pipeline.domain.models import FetchedArticle
from hood_pipeline.infrastructure.extraction.identity import approved_identity, candidates, registry, similar
from hood_pipeline.infrastructure.extraction.heuristic_people_extractor import HeuristicPeopleExtractor


class IdentityTest(unittest.TestCase):
    def test_review_is_scoped_to_evidence(self):
        self.assertIsNone(approved_identity("Anne Scott", "other", "Anne Scott spoke."))
        confirmed = approved_identity("Anne Scott", "other", "Professor Terry Anne Scott spoke.")
        self.assertEqual(confirmed["name"], "Terry Anne Scott")
        self.assertTrue(similar("Hanna Murchake", "Hannah Murchake"))
        self.assertIsNone(approved_identity("Nik Smith", "other", "Nik Smith"))

    def test_alias_and_full_name_count_once(self):
        url = registry()["approved"]["Hannah Murchake"]["urls"][0]
        article = FetchedArticle("hood_stories", url, "Profile", None, "unknown", datetime.now(),
            "Student Hanna Murchake attended Hood. Hannah Murchake graduated from Hood.", "x", True, "ok")
        self.assertEqual([p.name for p in HeuristicPeopleExtractor().extract(article)], ["Hanna Murchake"])

    def test_no_alias_chains(self):
        rules = registry()["approved"]
        for rule in rules.values():
            self.assertNotIn(rule["name"], rules)

    def test_new_matches_only_enter_review(self):
        with sqlite3.connect(":memory:") as db:
            db.executescript("""
                CREATE TABLE people(name TEXT);
                CREATE TABLE article_people(name TEXT, article_url TEXT, context TEXT);
                INSERT INTO people VALUES ('Anna Example'), ('Anne Example'), ('Anna Examples');
                INSERT INTO article_people VALUES ('Anna Example', 'link', 'C. Anna Example');
            """)
            results = candidates(db)
            self.assertEqual([r["issue"] for r in results], ["Similar names", "Possible fragment"])
            self.assertEqual(results, candidates(db))
            self.assertEqual(db.execute("SELECT count(*) FROM people").fetchone()[0], 3)
        self.assertIsNone(approved_identity("Anne Scott", "other", "Anne Scott and Terry Anne Scott"))
