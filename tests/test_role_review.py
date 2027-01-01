from datetime import date
import sqlite3
import unittest

from hood_pipeline.role_review import resolve
from hood_pipeline.infrastructure.extraction.role_evidence import article_role, directory_role


class RoleReviewTest(unittest.TestCase):
    def test_class_year_is_bound_to_name_and_story_date(self):
        def role(text, published="2025-10-02"):
            row = dict(title="", body=text, url="https://www.hood.edu/news/test",
                       source_id="hood_news", published_at=published)
            return article_role("Alex Green", row)
        self.assertEqual(role("Alex Green, M.S.’23")[0], "alumni")
        self.assertEqual(role("Alex Green ’26")[0], "student")
        self.assertIsNone(role("Alex Green and Dana Jones ’23"))
        self.assertIsNone(role("Alex Green P’25"))
        self.assertIsNone(role("Alex Green ’25"))
        self.assertIsNone(role("Alex Green ’26", None))
        self.assertIsNone(role("Alex Green ’23 and Alex Green ’25"))

    def test_directory_needs_one_person_and_explicit_title(self):
        row = dict(titles='["Program Manager"]', profile_url="https://www.hood.edu/test")
        self.assertEqual(directory_role([row])[0], "staff")
        self.assertIsNone(directory_role([row, row]))

    def test_independent_profile_and_conflict(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE people(name,role_category,first_seen);
            CREATE TABLE faculty_staff_directory(name,titles,profile_url,imported_at,active);
            CREATE TABLE article_people(name,article_id,seen_date);
            CREATE TABLE articles(id,title,url,source_id,published_at,body,is_relevant,fetched_at);
            INSERT INTO people VALUES ('Sam Green','person','2025-01-01'),('Jane Doe','staff','2025-01-01');
            INSERT INTO articles VALUES
              (1,'Graduate Student Spotlight | Sam Green','a','hood_stories','2025-01-02','',1,'2025-01-02'),
              (2,'Graduate Alumni Spotlight | Sam Green','b','hood_stories','2026-01-02','',1,'2026-01-02'),
              (3,'Staff Spotlight | Sam Green','c','hood_stories','2027-01-02','',1,'2027-01-02');
        """)
        for year, expected in [(2025, "student"), (2026, "alumni"), (2027, "person")]:
            result = resolve(db, date(year, 6, 1).isoformat())
            self.assertEqual(list(result), ["Sam Green"])
            self.assertEqual(result["Sam Green"]["role"], expected)
