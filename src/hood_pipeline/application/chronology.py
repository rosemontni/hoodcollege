"""Attach dated evidence to the archive without publishing full article bodies."""
import calendar
from datetime import date, timedelta
import re

MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if i}
WHEN = re.compile(
    r"\b(?:(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+)?("
    + "|".join(MONTHS)
    + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(20\d{2})\b)?", re.I
)
PLAN = re.compile(
    r"\b(?:will (?:be held|host|present|take place|perform|return|play|face|meet|welcome|begin|open)"
    r"|scheduled for|set to|matchup against|returns? to|join us|invites? .{0,55} to"
    r"|to host|to perform|takes? place|up next)\b", re.I
)
EXCLUDE = re.compile(r"\b(?:cancel\w*|postpon\w*|deadline|applications?|originally|was scheduled|last year)\b", re.I)


def event_dates(article):
    published = article.published_at.date()
    seen = set()
    if article.title.lower().startswith(("skip to", "main navigation")):
        return
    for line in article.body.splitlines():
        for sentence in re.split(r"(?<=[!?])\s+|(?<!Md)(?<!Dr)(?<!\.m)\.\s+(?=[A-Z])", " ".join(line.split())):
            if not PLAN.search(sentence) or EXCLUDE.search(sentence) or len(sentence) > 440:
                continue
            for match in WHEN.finditer(sentence):
                weekday, month, day, year = match.groups()
                number = MONTHS[month.lower()]
                # A January fixture can be announced in December.
                rollover = published.month >= 10 and number <= 3
                try:
                    event = date(int(year) if year else published.year + rollover, number, int(day))
                except ValueError:
                    continue
                if weekday and weekday.lower() != calendar.day_name[event.weekday()].lower():
                    continue
                if 0 < (event - published).days <= 180 and event not in seen:
                    seen.add(event)
                    yield {"date": event.isoformat(), "excerpt": sentence}


def archive_with_evidence(store, run_date):
    rows = store.article_index()
    index = {row["url"]: row for row in rows}
    for mention in store.network_evidence_through_date(run_date):
        row = index.get(mention["article_url"])
        if row:
            row.setdefault("people", {})[mention["name"]] = mention["role_category"] or "person"
    for article in store.relevant_articles_published_between(run_date - timedelta(days=180), run_date):
        events = [entry for entry in event_dates(article) if entry["date"] >= run_date.isoformat()]
        if events and article.url in index:
            index[article.url]["events"] = events
    return rows
