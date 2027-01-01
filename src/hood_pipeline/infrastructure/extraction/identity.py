"""Reviewed aliases are source-scoped. Similarity only creates review candidates."""
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path
import re


@lru_cache(maxsize=1)
def registry():
    return json.loads(Path(__file__).with_name("identities.json").read_text(encoding="utf8"))


def approved_identity(name, url, context):
    entry = registry()["approved"].get(name)
    if not entry:
        return None
    if url in entry["urls"]:
        return entry
    # A second, standalone use of the short form could identify someone else.
    if context.count(name) == 1 and any(re.search(pattern, context) for pattern in entry.get("patterns", [])):
        return entry
    return None


def similar(a, b):
    first, last = a.split()[0], a.split()[-1]
    other, family = b.split()[0], b.split()[-1]
    if last == family:
        return (first == other or first.startswith(other) or other.startswith(first)
                or SequenceMatcher(None, first, other).ratio() >= .82)
    return first == other and (last.startswith(family + "-") or family.startswith(last + "-")
                               or SequenceMatcher(None, last, family).ratio() >= .84)


def candidates(db):
    names = {r[0] for r in db.execute("SELECT name FROM people")}
    urls = defaultdict(set)
    years = defaultdict(set)
    fragments = set()
    for name, url, context in db.execute("SELECT name,article_url,context FROM article_people"):
        urls[name].add(url)
        if re.search(r"(?:\b[A-Z]\. |“[\w-]+” )" + re.escape(name) + r"\b|"
                     + re.escape(name) + r"\s*-[A-Z][a-z]+", context):
            fragments.add(name)
        years[name].update(re.findall(re.escape(name) + r"\s*['’](\d\d)\b", context))
    pending = [x for x in registry()["pending"] if set(x["names"]) <= names]
    known = {tuple(sorted(x["names"])) for x in pending}
    known.update(tuple(sorted(pair)) for pair in registry()["distinct"])
    groups = defaultdict(list)
    for name in sorted(names):
        for key in {("first", name.split()[0]), ("last", name.split()[-1])}:
            groups[key].append(name)

    def flag(pair, issue, reason):
        key = tuple(sorted(pair))
        if key not in known:
            known.add(key)
            refs = sorted({url for n in pair for url in urls[n]})
            pending.append(dict(names=list(pair), issue=issue, reason=reason, urls=refs))

    for old, entry in registry()["approved"].items():
        if old in names and entry["name"] in names:
            flag([old, entry["name"]], "Unverified alias", "The short form appeared in another context.")
    for key in sorted(groups):
        for a, b in combinations(groups[key], 2):
            if similar(a, b):
                flag([a, b], "Similar names", "Check spelling, class years and affiliations before merging.")
    for n in sorted(fragments):
        flag([n], "Possible fragment", "A nearby initial, nickname or hyphen may belong to the name.")
    for n in sorted(names):
        if len(years[n]) > 1:
            flag([n], "Class year", "Different class markers appear beside this name.")
    return pending
