"""Discover coverage across publishers. Search hits are not network evidence."""
from datetime import timezone
from email.utils import parsedate_to_datetime
import json
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from hood_pipeline.config import AppConfig
from hood_pipeline.infrastructure.fetching.http_fetcher import RequestsArticleFetcher

SEARCH = "https://news.google.com/rss/search?q=%22Hood%20College%22&hl=en-US&gl=US&ceid=US:en"


def search_results(xml):
    channel = ET.fromstring(xml).find("channel")
    if channel is None:
        raise ValueError("No RSS channel in Google News response")
    for item in channel.findall("item"):
        url = (item.findtext("link") or "").strip()
        if not url.startswith("https://news.google.com/rss/articles/"):
            continue
        source = item.find("source")
        if source is None:
            continue
        domain = (urlsplit(source.get("url", "")).hostname or "").removeprefix("www.")
        publisher = (source.text or "").strip()
        title = (item.findtext("title") or "").removesuffix(" - " + publisher).strip()
        if not (domain and publisher and title):
            continue
        try:
            stamp = parsedate_to_datetime(item.findtext("pubDate") or "")
            published = stamp.astimezone(timezone.utc).date().isoformat()
        except (ValueError, TypeError, OverflowError):
            continue
        yield dict(source_id=domain, publisher=publisher.rstrip(" -"), title=title,
                   url=url, published=published)


def merge(previous, hits):
    records = {}
    seen = set()
    for row in [*previous, *hits]:
        key = (row["source_id"], row["published"], " ".join(row["title"].casefold().split()))
        if key in seen or row["url"] in records:
            continue
        seen.add(key)
        records[row["url"]] = row
    return sorted(records.values(), key=lambda row: row["published"], reverse=True)


def main():
    config = AppConfig.load()
    fetcher = RequestsArticleFetcher(config.user_agent, config.request_timeout_seconds)
    path = config.summary_dir / "news-search.json"
    previous = json.loads(path.read_text(encoding="utf8")) if path.exists() else []
    hits = list(search_results(fetcher.fetch_text(SEARCH)))
    if not hits:
        raise ValueError("Google News returned no usable results")
    rows = merge(previous, hits)
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    temp.replace(path)
    print(f"Google News returned {len(hits)} hits, {len(rows)-len(previous)} new, "
          f"{len(rows)} saved from {len({r['source_id'] for r in rows})} domains.")


if __name__ == "__main__":
    main()
