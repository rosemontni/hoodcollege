import unittest
from datetime import datetime

from hood_pipeline.domain.models import FetchedArticle
from hood_pipeline.infrastructure.extraction.heuristic_people_extractor import HeuristicPeopleExtractor


class HeuristicPeopleExtractorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.extractor = HeuristicPeopleExtractor()

    def test_institutional_titles_do_not_swallow_names(self):
        text = ("Hood College President Robin Lane spoke to Valley University President Taylor Reed. "
                "College President Alex Hill agreed. The University President spoke again.")
        article = FetchedArticle("local", "https://example.org/news", "News", None, "unknown",
                                 datetime.now(), text, "hash", True, "accepted")
        self.assertEqual({m.name for m in self.extractor.extract(article)},
                         {"Robin Lane", "Taylor Reed", "Alex Hill"})

    def test_local_appointments_require_explicit_names(self):
        text = ("County Executive Robin Lane has appointed Taylor Reed as Director of Education. "
                "Ms. Reed earned a degree from Hood College. County Executive Forum Recap")
        article = FetchedArticle("local", "https://example.org/news", "News", None, "unknown",
                                 datetime.now(), text, "hash", True, "accepted")
        roles = {m.name: m.role_category for m in self.extractor.extract(article)}
        self.assertEqual(roles, {"Robin Lane": "guest", "Taylor Reed": "alumni"})

    def test_historical_class_years_keep_full_names(self):
        from hood_pipeline.infrastructure.extraction.role_evidence import reviewed

        for full, year in (("Elizabeth L. Chandler Rouse", "36"), ("Stella Elizabeth Ziegler Foley", "28")):
            entry = reviewed()[full]
            article = FetchedArticle("hood_stories", entry["url"], "News", None, "unknown",
                                     datetime.now(), f"Hood remembers {full} '{year} for her support.",
                                     "hash", True, "accepted")
            roles = {m.name: m.role_category for m in self.extractor.extract(article)}
            self.assertEqual(roles.get(full), "alumni")
            self.assertNotIn(entry["alias"], roles)

    def test_reviewed_dean_title_preserves_evidence_and_counts_once(self) -> None:
        for text in (
            "Dean Boulton",
            "April Boulton, Ph.D., offered advice. Dean Boulton is a student mentor.",
            "Dean\nBoulton recommended a student. Dean Boulton spoke again.",
        ):
            with self.subTest(text=text):
                article = FetchedArticle(
                    "hood_stories", "https://www.hood.edu/discover/stories/test", "News", None, "unknown",
                    datetime.now(), text, "hash", True, "accepted",
                )
                people = self.extractor.extract(article)
                self.assertEqual([(m.name, m.role_category) for m in people], [("April Boulton", "administrator")])
                self.assertIn("Dean Boulton", " ".join(people[0].context.split()))

    def test_dean_alias_does_not_match_other_sites_or_longer_names(self) -> None:
        for source, text in (("local", "Dean Boulton"), ("hood_news", "Dean Boulton-Smith")):
            article = FetchedArticle(source, "https://example.com", "Test", None, "unknown",
                                     datetime.now(), text, "hash", True, "accepted")
            self.assertNotIn("April Boulton", [m.name for m in self.extractor.extract(article)])

    def test_reviewed_non_people_even_with_strong_attribution(self) -> None:
        examples = (
            "Mount St", "All-Sportsmanship Teams", "Associate Dean", "Blazer Ambassador",
            "Chamber Singers", "Communication Arts", "Foreign Study", "Undergraduate Teaching",
            "Student Veterans", "South Korean", "Vibefounding Sprints", "On Friday",
            "Active Duty", "Blazer Club", "Graduate Admission", "Veterans Club",
        )
        for phrase in examples:
            with self.subTest(phrase=phrase):
                article = FetchedArticle(
                    "hood_news", "https://www.hood.edu/news/example", "News", None, "unknown",
                    datetime.now(), f"The news was confirmed, said {phrase}.", "hash", True, "accepted",
                )
                self.assertEqual(self.extractor.extract(article), [])

    def test_other_dates_titles_and_groups_do_not_become_people(self) -> None:
        for phrase in ("In November", "On Tuesday", "Assistant Provost", "Alumni Choir",
                       "Visiting Professor", "North American", "Honors Club", "Publishes Book"):
            with self.subTest(phrase=phrase):
                self.assertIsNotNone(self.extractor.non_person_reason(phrase))

    def test_keep_real_names_with_ambiguous_words(self) -> None:
        article = FetchedArticle(
            "hood_news", "https://www.hood.edu/news/alumni", "Alumni", None, "unknown",
            datetime.now(), "April Boulton, Ph.D., spoke at the reunion. "
            "Kim Hall ’83 spoke with Lew Dean ’16. Dean Martin ’18 attended as well. "
            "The recipient was announced, said Pierre Saint-Louis.",
            "hash", True, "accepted",
        )
        self.assertEqual(
            {item.name for item in self.extractor.extract(article)},
            {"April Boulton", "Kim Hall", "Lew Dean", "Dean Martin", "Pierre Saint-Louis"},
        )

    def test_weak_student_context_does_not_override_a_non_person(self) -> None:
        article = FetchedArticle(
            "hood_stories", "https://www.hood.edu/discover/stories/example", "Profile",
            None, "unknown", datetime.now(),
            "Performers include Chamber Singers, student soloists and guests. "
            "She was paired with a South Korean student. "
            "What is it like being an Active Duty graduate student? "
            "Blazer Ambassador, Student-Athlete Advisory Committee. "
            "Autumn Smith is a graduate student.",
            "hash", True, "accepted",
        )
        self.assertEqual([m.name for m in self.extractor.extract(article)], ["Autumn Smith"])

    def test_location_before_student_context_is_not_a_person(self) -> None:
        article = FetchedArticle(
            "hood_stories", "https://www.hood.edu/discover/stories/interview", "Interview",
            None, "unknown", datetime.now(),
            "Sam Porter is a graduate student. The trip to New Jersey included a senior seminar.",
            "hash", True, "accepted",
        )
        self.assertEqual([m.name for m in HeuristicPeopleExtractor().extract(article)], ["Sam Porter"])

    def test_player_link_and_school_split_across_lines(self) -> None:
        article = FetchedArticle(
            "hood_athletics_baseball", "https://hoodathletics.com/news/game", "Recap",
            None, "unknown", datetime.now(),
            "Mason Potter\n(Ashburn, Va./Stone Bridge)\nWinter Sports (1,737 recipients)",
            "hash", True, "accepted",
        )
        names = [m.name for m in HeuristicPeopleExtractor().extract(article)]
        self.assertEqual(names, ["Mason Potter"])

    def test_extracts_staff_and_student_athlete(self) -> None:
        article = FetchedArticle(
            source_id="hood_athletics_general",
            url="https://hoodathletics.com/news/example",
            title="Example athletics story",
            published_at=None,
            published_at_source="unknown",
            fetched_at=datetime.now(),
            body=(
                "Head coach Chad Dickman praised Jake Dallas after the freshman guard scored 12 points. "
                "Assistant director Matthew Gelhard said the team showed resilience."
            ),
            content_hash="abc",
            is_relevant=True,
            relevance_reason="accepted",
        )
        mentions = self.extractor.extract(article)
        names = {mention.name: mention.role_category for mention in mentions}
        self.assertEqual(names["Chad Dickman"], "coach")
        self.assertIn(names["Jake Dallas"], {"student", "student-athlete"})

    def test_blocks_academic_program_phrases(self) -> None:
        article = FetchedArticle(
            source_id="hood_stories",
            url="https://www.hood.edu/discover/stories/example",
            title="Graduate Student Spotlight",
            published_at=None,
            published_at_source="unknown",
            fetched_at=datetime.now(),
            body=(
                "Autumn Smith is a graduate student in the Interdisciplinary Studies program. "
                "The Graduate School highlighted Autumn Smith for her work."
            ),
            content_hash="def",
            is_relevant=True,
            relevance_reason="accepted",
        )
        mentions = self.extractor.extract(article)
        names = {mention.name for mention in mentions}
        self.assertIn("Autumn Smith", names)
        self.assertNotIn("Interdisciplinary Studies", names)
        self.assertNotIn("Graduate School", names)

    def test_blocks_known_non_person_false_positives(self) -> None:
        false_positive_phrases = {
            "Work Search",
            "Your Future",
            "Teacher Collaboration",
            "Student Research",
            "Student Life",
            "Student English",
            "Save Living",
            "Scholarships Undergraduate",
            "School Biomedical",
            "Residence Life",
            "Publishes Research",
            "On November",
            "Memorial Hall",
            "Marymount University",
            "Monocacy Elementary",
            "National Association",
            "Navy Commander",
            "Task Force",
            "Towson University",
            "Tri-State Association",
            "Virgin Islands",
            "Watershed Studies",
            "Archaeology English",
            "Army Reserve",
            "Blazer Radio",
            "Brodbeck Hall",
            "Coffman Chapel",
            "Colburn School",
            "Creative Writing",
            "Delaplaine School",
            "Different Type",
            "Enhance Pre",
            "Fall Festival",
            "Family Farmer",
            "Following Move-In",
            "Honors Partner",
            "Integrating Art",
            "Leading Colleges",
            "Look Back",
            "Ripley Person",
            "Shrove Tuesday",
            "Souder Named",
            "Sappe Mid-Distance",
            "Staff Are",
            "Students Write",
            "Wisteria Magazine",
        }
        article = FetchedArticle(
            source_id="hood_stories",
            url="https://www.hood.edu/discover/stories/false-positives",
            title="False positive examples",
            published_at=None,
            published_at_source="unknown",
            fetched_at=datetime.now(),
            body=(
                "Autumn Smith is a graduate student whose story appeared near Work Search, Your Future, "
                "Teacher Collaboration, Student Research, Student Life, Student English, Save Living, "
                "Scholarships Undergraduate, School Biomedical, Residence Life, Publishes Research, "
                "On November, Memorial Hall, Marymount University, Monocacy Elementary, National Association, "
                "Navy Commander, Task Force, Towson University, Tri-State Association, Virgin Islands, "
                "Watershed Studies, Archaeology English, Army Reserve, Blazer Radio, Brodbeck Hall, "
                "Coffman Chapel, Colburn School, Creative Writing, Delaplaine School, Different Type, "
                "Enhance Pre, Fall Festival, Family Farmer, Following Move-In, Honors Partner, Integrating Art, "
                "Leading Colleges, Look Back, Ripley Person, Shrove Tuesday, Souder Named, Sappe Mid-Distance, "
                "Staff Are, Students Write, "
                "and Wisteria Magazine in the page text."
            ),
            content_hash="ghi",
            is_relevant=True,
            relevance_reason="accepted",
        )

        names = {mention.name for mention in self.extractor.extract(article)}

        self.assertIn("Autumn Smith", names)
        self.assertFalse(false_positive_phrases & names)

    def test_class_president_is_classified_as_student(self) -> None:
        article = FetchedArticle(
            source_id="hood_news",
            url="https://www.hood.edu/news/commencement",
            title="Commencement",
            published_at=None,
            published_at_source="unknown",
            fetched_at=datetime.now(),
            body=(
                "Senior Class President Noah Turner ’24 and graduate student Maria Guiza, M.S.’24, "
                "addressed their peers during commencement."
            ),
            content_hash="jkl",
            is_relevant=True,
            relevance_reason="accepted",
        )

        names = {mention.name: mention.role_category for mention in self.extractor.extract(article)}

        self.assertEqual(names["Noah Turner"], "student")

    def test_title_after_name_refines_faculty_staff_and_guest_roles(self) -> None:
        article = FetchedArticle(
            source_id="hood_news",
            url="https://www.hood.edu/news/role-refinement",
            title="Role refinement",
            published_at=None,
            published_at_source="unknown",
            fetched_at=datetime.now(),
            body=(
                "Susan Ensel, Ph.D., professor of chemistry at Hood College praised the students. "
                "Rachel Lamb, senior climate advisor for the Maryland Department of the Environment, joined the summit. "
                "Matthew Gelhard, Assistant Director of Athletics for Communications, shared the update."
            ),
            content_hash="mno",
            is_relevant=True,
            relevance_reason="accepted",
        )

        names = {mention.name: mention.role_category for mention in self.extractor.extract(article)}

        self.assertEqual(names["Susan Ensel"], "faculty")
        self.assertEqual(names["Rachel Lamb"], "guest")
        self.assertEqual(names["Matthew Gelhard"], "staff")

    def test_does_not_join_story_listing_titles_into_fake_names(self) -> None:
        article = FetchedArticle(
            source_id="hood_stories",
            url="https://www.hood.edu/discover/stories",
            title="Stories listing",
            published_at=None,
            published_at_source="unknown",
            fetched_at=datetime.now(),
            body=(
                "Lucelia Justiniano ’08 | Local Law Advocacy and Mentorship\n"
                "Worth the Work\n"
                "Alumni\n"
                "Graduate Student Spotlight | Collin Dunnam\n"
                "Graduate School"
            ),
            content_hash="pqr",
            is_relevant=True,
            relevance_reason="accepted",
        )

        names = {mention.name for mention in self.extractor.extract(article)}

        self.assertIn("Lucelia Justiniano", names)
        self.assertNotIn("Mentorship Worth", names)

    def test_blocks_athletics_parenthetical_school_as_name(self) -> None:
        article = FetchedArticle(
            source_id="hood_athletics_general",
            url="https://hoodathletics.com/news/example",
            title="Athletics awards",
            published_at=None,
            published_at_source="unknown",
            fetched_at=datetime.now(),
            body=(
                "Catie Roberts (Elkton, Md./North East) - Soccer #12 Catie Roberts "
                "5' 6\" Senior was honored by the department."
            ),
            content_hash="stu",
            is_relevant=True,
            relevance_reason="accepted",
        )

        names = {mention.name for mention in self.extractor.extract(article)}

        self.assertIn("Catie Roberts", names)
        self.assertNotIn("North East", names)


if __name__ == "__main__":
    unittest.main()
