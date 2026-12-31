import unittest

from hood_pipeline.domain.models import SourceDefinition
from hood_pipeline.infrastructure.sources.hood_news import HoodSiteListingReader
from hood_pipeline.infrastructure.sources.hood_sitemap import INDEX, audit_sitemap


class _FakeFetcher:
    def __init__(self, payloads: dict[str, str]) -> None:
        self.payloads = payloads
        self.requested_urls: list[str] = []

    def fetch_text(self, url: str) -> str:
        self.requested_urls.append(url)
        return self.payloads[url]


class HoodSiteListingReaderTest(unittest.TestCase):
    def test_sitemap_audit_only_checks_official_news_and_stories(self) -> None:
        fetcher = _FakeFetcher({
            INDEX: f"""<sitemapindex><sitemap><loc>{INDEX}?page=1</loc></sitemap>
                <sitemap><loc>https://other.example/sitemap.xml</loc></sitemap></sitemapindex>""",
            INDEX + "?page=1": """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                <url><loc>https://www.hood.edu/news/one/</loc></url>
                <url><loc>https://www.hood.edu/discover/stories/two</loc></url>
                <url><loc>https://www.hood.edu/news</loc></url>
                <url><loc>https://other.example/news/three</loc></url></urlset>""",
        })
        report = audit_sitemap(fetcher, {"https://www.hood.edu/news/one"})
        self.assertEqual(report["hood_news"], {"listed": 1, "matched": 1, "missing": []})
        self.assertEqual(report["hood_stories"]["missing"], ["https://www.hood.edu/discover/stories/two"])

    def test_archive_advances_then_wraps_without_following_more_links(self) -> None:
        url = "https://www.hood.edu/news"
        fetcher = _FakeFetcher({
            url: '<a href="?page=13">Last</a><a href="/news/recent">New</a>',
            url + "?page=12": '<a href="?page=13">Next</a><a href="/news/older">Older</a>',
            url + "?page=13": '<a href="?page=12">Previous</a><a href="/news/oldest">Oldest</a>',
        })
        reader = HoodSiteListingReader(fetcher)
        source = SourceDefinition("hood_news", "Hood", "hood_site_listing", url,
                                  metadata={"max_listing_pages": 12, "backfill_archive": True})
        self.assertEqual([item.title for item in reader.read(source)], ["New"])
        self.assertEqual(fetcher.requested_urls, [url])
        items, page = reader.read_archive(source, 12)
        self.assertEqual([item.title for item in items], ["Older"])
        self.assertEqual(page, 13)
        items, page = reader.read_archive(source, page)
        self.assertEqual([item.title for item in items], ["Oldest"])
        self.assertEqual(page, 12)

    def test_reader_follows_pagination_and_collects_unique_news_articles(self) -> None:
        fetcher = _FakeFetcher(
            {
                "https://www.hood.edu/news": """
                    <html>
                      <body>
                        <a href="/news/first-story">First Story</a>
                        <a href="/news?page=1">Next page</a>
                        <a href="https://example.com/not-hood">Ignore me</a>
                      </body>
                    </html>
                """,
                "https://www.hood.edu/news?page=1": """
                    <html>
                      <body>
                        <a href="/news/second-story">Second Story</a>
                        <a href="/news/first-story">First Story</a>
                      </body>
                    </html>
                """,
            }
        )
        reader = HoodSiteListingReader(fetcher)
        definition = SourceDefinition(
            source_id="hood_news",
            name="Hood College News",
            reader="hood_site_listing",
            url="https://www.hood.edu/news",
            metadata={
                "domain": "www.hood.edu",
                "article_path_prefixes": ["/news/"],
                "max_listing_pages": 4,
            },
        )

        items = reader.read(definition)

        self.assertEqual(
            [item.url for item in items],
            [
                "https://www.hood.edu/news/first-story",
                "https://www.hood.edu/news/second-story",
            ],
        )
        self.assertEqual(
            fetcher.requested_urls,
            [
                "https://www.hood.edu/news",
                "https://www.hood.edu/news?page=1",
            ],
        )

    def test_reader_supports_story_listings_with_custom_article_prefix(self) -> None:
        fetcher = _FakeFetcher(
            {
                "https://www.hood.edu/discover/stories": """
                    <html>
                      <body>
                        <a href="/discover/stories/student-spotlight">Student Spotlight</a>
                        <a href="/news/not-a-story">News link</a>
                      </body>
                    </html>
                """
            }
        )
        reader = HoodSiteListingReader(fetcher)
        definition = SourceDefinition(
            source_id="hood_stories",
            name="Hood College Stories",
            reader="hood_site_listing",
            url="https://www.hood.edu/discover/stories",
            metadata={
                "domain": "www.hood.edu",
                "article_path_prefixes": ["/discover/stories/"],
            },
        )

        items = reader.read(definition)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].url, "https://www.hood.edu/discover/stories/student-spotlight")
        self.assertEqual(items[0].title, "Student Spotlight")

    def test_reader_can_filter_by_article_path_substring(self) -> None:
        fetcher = _FakeFetcher(
            {
                "https://www.fredericknewspost.com/search/?k=hood+college&t=article&f=html": """
                    <html>
                      <body>
                        <a href="/news/education/">Education section</a>
                        <a href="/news/education/hood-story/article_123.html">Hood story</a>
                        <a href="/site/contact.html">Contact</a>
                      </body>
                    </html>
                """
            }
        )
        reader = HoodSiteListingReader(fetcher)
        definition = SourceDefinition(
            source_id="frederick_news_post_search",
            name="Frederick News-Post search for Hood College",
            reader="hood_site_listing",
            url="https://www.fredericknewspost.com/search/?k=hood+college&t=article&f=html",
            metadata={
                "domain": "www.fredericknewspost.com",
                "article_path_prefixes": ["/"],
                "article_path_substrings_any": ["/article_"],
            },
        )

        items = reader.read(definition)

        self.assertEqual(len(items), 1)
        self.assertEqual(
            items[0].url,
            "https://www.fredericknewspost.com/news/education/hood-story/article_123.html",
        )
        self.assertEqual(items[0].title, "Hood story")


if __name__ == "__main__":
    unittest.main()
