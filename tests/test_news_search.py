import unittest

from hood_pipeline.news_search import merge, search_results


class NewsSearchTest(unittest.TestCase):
    def test_new_publishers_and_duplicate_results(self):
        item = """<item><title>Hood College opens lab - Regional News</title>
        <source url="https://www.example.org">Regional News</source>
        <link>https://news.google.com/rss/articles/abc</link>
        <pubDate>Tue, 22 Dec 2026 13:00:00 GMT</pubDate></item>"""
        xml = "<rss><channel>" + item + item.replace("https://news.google.com", "https://other.example") + "</channel></rss>"
        rows = list(search_results(xml))
        self.assertEqual(len(rows), 1)
        hit = rows[0]
        self.assertEqual(hit["source_id"], "example.org")
        self.assertEqual(hit["published"], "2026-12-22")
        self.assertEqual(hit["title"], "Hood College opens lab")
        self.assertEqual(merge(rows, [dict(hit, url="other")]), rows)
        self.assertEqual(len(merge(rows, [dict(hit, source_id="another.org", url="other")])), 2)
        self.assertEqual(merge(rows, []), rows)

    def test_invalid_response(self):
        with self.assertRaises(ValueError):
            list(search_results("<html/>"))
