"""Import public Google News articles before the daily reports are generated."""
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from time import monotonic
from urllib.parse import urlsplit

from hood_pipeline.bootstrap import build_services
from hood_pipeline.domain.models import FetchedArticle, PersonMention
from hood_pipeline.infrastructure.sources.news_browser import read, publisher_url


def source_key(hit):
    return "news_" + hit["source_id"]


TITLED = re.compile(
    r"\b(?:Dr|Prof|Gen|Maj|Col|Capt|Lt|Sgt|Sen|Rep)\.\s+"
    r"([A-Z][a-z]+(?:[-'][A-Z][a-z]+)?(?: (?:[A-Z]\.|[A-Z][a-z]+))?"
    r" [A-Z][a-z]+(?:[-'][A-Z][a-z]+)?)\b(?! [A-Z][a-z]+)"
)


def import_article(services, hit, url, body):
    url = publisher_url(url, hit["source_id"])
    if not url or urlsplit(url).path in ("", "/"):
        return "Invalid destination"
    if services.sqlite.has_article(url):
        return "Already collected"
    if (not re.search(r"\bHood (?:College|Blazers)\b|\bhood\.edu\b", body, re.I)
            or re.search(r"\b(?:Mt\.?|Mount|Fort)\s+Hood (?:Community )?College\b", body, re.I)):
        return "No campus match"
    digest = sha256(" ".join(body.split()).encode()).hexdigest()
    with services.sqlite.session() as db:
        if db.execute("SELECT 1 FROM articles WHERE content_hash=?", (digest,)).fetchone():
            return "Duplicate text"
        known = dict(db.execute("SELECT name, role_category FROM people"))
    now = services.clock.now()
    article = FetchedArticle(source_key(hit), url, hit["title"],
                             datetime.fromisoformat(hit["published"]).replace(tzinfo=timezone.utc),
                             "source_item", now, body, digest, False, "")
    relevant, reason = services.disambiguator.evaluate(article)
    if not relevant:
        return "No campus match"
    article = replace(article, is_relevant=True, relevance_reason=reason)
    people = {m.name: m for m in services.extractor.extract(article)}
    # A previously established full name may appear here without its campus title.
    for name, role in known.items():
        if name in people or len(name.split()) < 2 or name not in body:
            continue
        found = re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", body)
        if found:
            people[name] = PersonMention(url, name, role, "Existing network role",
                                         name, .8, "Exact full name in publisher text.")
    for match in TITLED.finditer(body):
        name = match[1]
        if (name in people or services.extractor.non_person_reason(name, titled=True)
                or any(name.startswith(n + " ") or name.endswith(" " + n) for n in people)):
            continue
        people[name] = PersonMention(url, name, "person", "Explicit title in publisher article",
                                     name, .8, "Full name following an abbreviated title.")
    # The SQLite file is public. Retain attribution and names, not publisher copy.
    mentions = [replace(m, context=m.name, role_category=known.get(m.name, m.role_category))
                for m in people.values()]
    services.sqlite.save_article_with_mentions(replace(article, body=""), mentions, now.date())
    hit["article_url"] = url
    hit["people_count"] = len(mentions)
    return "Collected"


def pending(rows):
    return sorted((r for r in rows if r.get("status") in (None, "Retry") and r.get("attempts", 0) < 3),
                  key=lambda r: (r.get("attempts", 0), "hood college" not in r["title"].lower()))


def save(path, rows):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


def main():
    from playwright.sync_api import sync_playwright, Error
    services = build_services()
    path = services.config.summary_dir / "news-search.json"
    rows = json.loads(path.read_text(encoding="utf8"))
    queue = pending(rows)[:24]
    if not queue:
        print("No Google News links waiting.")
        return
    deadline = monotonic() + 420
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(service_workers="block", accept_downloads=False)
        for hit in queue:
            if monotonic() > deadline:
                break
            page = context.new_page()
            try:
                hit["attempts"] = hit.get("attempts", 0) + 1
                status, url, body = read(page, hit)
                if status == "Read":
                    status = import_article(services, hit, url, body)
            except (Error, ValueError) as exc:
                status = "Retry" if hit["attempts"] < 3 else "Unavailable"
                print(type(exc).__name__, hit["source_id"])
            finally:
                page.close()
            hit["status"] = status
            save(path, rows)
            print(hit["source_id"], status, hit.get("people_count", 0), flush=True)
        browser.close()


if __name__ == "__main__":
    main()
