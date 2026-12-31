"""Compare Hood's official article sitemap with stored evidence."""

from urllib.parse import urlsplit
from xml.etree import ElementTree

INDEX = "https://www.hood.edu/sitemap.xml"
PREFIXES = {"hood_news": "/news/", "hood_stories": "/discover/stories/"}


def _locations(root):
    return [node.text.strip() for node in root.findall("./*/{*}loc") if node.text]


def audit_sitemap(fetcher, stored_urls: set[str]) -> dict:
    index = ElementTree.fromstring(fetcher.fetch_text(INDEX))
    pages = [index]
    if index.tag.endswith("sitemapindex"):
        pages = []
        for url in _locations(index):
            parts = urlsplit(url)
            if parts.scheme == "https" and parts.netloc == "www.hood.edu" and parts.path == "/sitemap.xml":
                pages.append(ElementTree.fromstring(fetcher.fetch_text(url)))
    if not pages or not all(page.tag.endswith("urlset") for page in pages):
        raise ValueError("No valid Hood sitemap pages found")
    result = {}
    for source_id, prefix in PREFIXES.items():
        found = set()
        for page in pages:
            for url in _locations(page):
                parts = urlsplit(url)
                if (parts.scheme == "https" and parts.netloc == "www.hood.edu"
                        and parts.path.rstrip("/").startswith(prefix)):
                    found.add(url.rstrip("/"))
        if not found:
            raise ValueError(f"No sitemap entries for {source_id}")
        missing = sorted(found - {url.rstrip("/") for url in stored_urls})
        result[source_id] = {"listed": len(found), "missing": missing, "matched": len(found) - len(missing)}
    return result
