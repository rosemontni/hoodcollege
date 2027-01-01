"""Conservative second pass for people who lack a role in every mention."""
import json
import re
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def reviewed():
    return json.loads(Path(__file__).with_name("reviewed_roles.json").read_text(encoding="utf8"))


def directory_role(records):
    if len(records) != 1:
        return None
    matches = set()
    for record in records:
        titles = json.loads(record["titles"])
        for title in titles:
            if re.search(r"\b(professor|lecturer|instructor)\b", title, re.I):
                matches.add(("faculty", title, record["profile_url"]))
            elif re.search(r"\b(manager|coordinator|registrar)\b", title, re.I):
                matches.add(("staff", title, record["profile_url"]))
    if len(matches) == 1:
        return matches.pop()


def article_role(name, row):
    """Return a role and its evidence, keeping the clue attached to the named person."""
    body = " ".join(row["body"].split())
    title = " ".join(row["title"].split())
    url = row["url"]
    if row["source_id"] not in {"hood_news", "hood_stories"}:
        return None
    target = re.escape(name)
    profile = re.fullmatch(
        rf"(?:[\w-]+ ){{0,4}}(Student|Faculty|Staff|Alumni|Alumna|Alumnus|Athlete) "
        rf"(?:Spotlight|Focus|Highlight)\s*\|\s*(?:Prof\. |Dr\. )?{target}(?:,.*)?",
        title, re.I,
    )
    if profile:
        role = profile[1].lower()
        if role.startswith("alum"):
            role = "alumni"
        if role == "athlete":
            role = "student-athlete"
        return role, "Hood profile · " + title, url

    if re.search(rf"\b(?:Spotlight on|Meet) (?:\w+ ){{0,4}}(?:Graduate|Undergraduate) Student\s*\|\s*{target}$", title, re.I):
        return "student", "Hood profile · " + title, url

    for category, pattern, description in (
        ("student", rf"(?<![\w-]){target}(?:,| is) (?:an? )?(?:current )?(?:international )?(?:graduate |undergraduate )?student (?:at Hood|in Hood|in the .{{0,55}}program)\b", "Named as a student in a Hood program"),
        ("faculty", rf"(?<![\w-]){target}, (?:Ph\.D\., )?(?:an? )?(?:associate |assistant |adjunct )?professor (?:at Hood|of [^,.;]{{2,55}} at Hood)\b", "Identified as a Hood professor"),
        ("staff", rf"(?<![\w-]){target}, (?:the )?(?:[a-z-]+ ){{0,4}}(?:manager|coordinator|registrar|director) at Hood\b", "Named Hood staff position"),
        ("alumni", rf"\bHood (?:College )?(?:alumna|alumnus|graduate),? {target}(?![\w-])", "Explicitly named as a Hood graduate"),
        ("guest", rf"(?<![\w-]){target}(?:, Ph\.D\.,?)? (?:will (?:speak|give a (?:public )?lecture) at Hood|to speak at Hood)\b", "Invited Hood speaker"),
    ):
        if re.search(pattern, body, re.I):
            return category, description, url

    # Do not infer a class year from somebody else's suffix or a parent designation.
    matches = re.findall(
        rf"(?<![\w-]){target}(?:,?\s*(?:M\.[AS]\.|MBA|B\.[AS]\.))?\s*['’](\d\d)\b",
        body,
    )
    published = row["published_at"]
    if len(set(matches)) != 1 or not published:
        return None
    year = int(published[:4])
    cohort = 2000 + int(matches[0])
    if cohort > year + 5:
        if int(matches[0]) < 40:
            return None
        cohort -= 100
    if not year - 90 <= cohort <= year + 5:
        return None
    reason = f"Inferred from class of {cohort} and story date {published[:10]}"
    if cohort < year:
        return "alumni", reason, url
    if cohort > year or published[5:7] <= "04":
        return "student", reason, url
    # In a graduation year a class suffix alone is inconclusive after April.
    return None
