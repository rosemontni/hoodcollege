from __future__ import annotations

import re
from collections import OrderedDict

from hood_pipeline.domain.models import PersonMention
from .role_evidence import reviewed
from .identity import approved_identity, registry


class HeuristicPeopleExtractor:
    NAME_PATTERN = re.compile(
        r"\b([A-Z][a-z]+(?:[-'][A-Z][a-z]+)?(?:\s+[A-Z][a-z]+(?:[-'][A-Z][a-z]+)?){1,2})\b"
    )
    BLOCKED_TOKENS = {
        "Academy",
        "Application",
        "Council",
        "Coalition",
        "Curriculum",
        "Festival",
        "Government",
        "Honors",
        "Institute",
        "International",
        "Meeting",
        "National",
        "Organizational",
        "Research",
        "Science",
        "Society",
        "Studies",
        "Student",
        "Association",
        "University",
        "School",
        "Schools",
        "Academic",
        "Affairs",
        "All-District",
        "All-America",
        "America",
        "Annex",
        "Arena",
        "Atlantic",
        "Athletics",
        "Award",
        "Awards",
        "Basketball",
        "Baseball",
        "Football",
        "Hockey",
        "Lacrosse",
        "Soccer",
        "Softball",
        "Sports",
        "Swimming",
        "Tennis",
        "Volleyball",
        "Executive",
        "Jr",
        "Sr",
        "Beneficial-Hodson",
        "Blue",
        "Box",
        "Campus",
        "Career",
        "Center",
        "Centre",
        "Championship",
        "Hood",
        "College",
        "Conference",
        "Contact",
        "County",
        "Cupboard",
        "Day",
        "Department",
        "Director",
        "Division",
        "Earth",
        "Education",
        "Faculty",
        "Field",
        "Final",
        "First",
        "Food",
        "Frederick",
        "General",
        "Golf",
        "Grant",
        "Health",
        "Honor",
        "Inside",
        "Links",
        "Manager",
        "Maryland",
        "Community",
        "Middle",
        "Miss",
        "NCAA",
        "Network",
        "Program",
        "Programs",
        "Office",
        "News",
        "Open",
        "Partnership",
        "Phone",
        "Phoenix",
        "Play",
        "Players",
        "Position",
        "President",
        "Print",
        "Registration",
        "Related",
        "Representative",
        "Round",
        "River",
        "Security",
        "Senior",
        "Senator",
        "Set",
        "Speaker",
        "Spartans",
        "Staff",
        "Stories",
        "Story",
        "Summary",
        "System",
        "Team",
        "Teen",
        "Technology",
        "The",
        "Tickets",
        "Tournament",
        "Version",
        "Video",
        "Videos",
        "Vice",
        "Varsity",
        "Washington",
        "Wilson",
        "Woodsboro",
        "Blazers",
        "Brewers",
        "Hawks",
        "Mid-Distance",
    }
    BLOCKED_PHRASES = (
        "By Mason Cavalier",
        "Media Contact Mason",
        "Cavalier Media Manager",
        "Business Administration",
        "Middle Atlantic Conference",
        "Play Video",
        "Related Stories",
        "Computer Science",
        "Graduate School",
        "Graduate Student",
        "Humanities Sociology",
        "Interdisciplinary Studies",
        "Players Mentioned",
        "Print Friendly Version",
        "First Round",
        "School Counseling",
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
        "Students Write",
        "Wisteria Magazine",
        "Mortar Board",
        "Golden Wolves",
        "New Jersey",
        "United States",
        "Montclair State",
        "African American",
        "Environmental Biology",
        "Ethical Culture",
        "Acquisitions Directorate",
        "Pharmaceutical Extraction",
        "Rising Stars",
        "Following White",
        "Admiral Hopper",
        "Cross Country",
        "Grossnickle Young",  # Surname fragment in the name of a campus center.
    )
    ACADEMIC_PROGRAM_TOKENS = {
        "Administration",
        "Behavior",
        "Business",
        "Clinical",
        "Computer",
        "Counseling",
        "Education",
        "Graduate",
        "Health",
        "Human",
        "Humanities",
        "Interdisciplinary",
        "Mental",
        "Program",
        "Programs",
        "School",
        "Science",
        "Sociology",
        "Staff",
        "Student",
        "Studies",
        "Thanatology",
    }
    PROGRAM_CONTEXT_HINTS = (
        "department",
        "program",
        "graduate school",
        "graduate student",
        "certificate",
        "major",
        "(m.s.)",
        "(b.a.)",
        "(b.s.)",
        "concentration",
    )

    def extract(self, article) -> list[PersonMention]:
        mentions: "OrderedDict[str, PersonMention]" = OrderedDict()

        body = article.body
        # Restore verified mentions even when the name spans markup or a short caption.
        compact = re.sub(r"\s*-\s*", "-", " ".join(body.split()))
        for old, entry in registry()["approved"].items():
            if article.url not in entry["urls"]:
                continue
            full = entry["name"]
            found = re.search(r"(?<![\w-])(?:" + re.escape(full) + "|" + re.escape(old) + r")(?![\w-])", compact)
            if found:
                mentions[full] = PersonMention(
                    article_url=article.url, name=full, role_category=entry["role"],
                    role_text="Reviewed source identity",
                    context=compact[max(0, found.start()-80):found.end()+80], confidence=1.0,
                    inclusion_note="Verified name in a reviewed article.",
                )
        # A middle initial or a longer given name can leave only the surname pair.
        aliases = {entry["alias"]: full for full, entry in reviewed().items()
                   if "alias" in entry and entry["url"] == article.url and full in " ".join(body.split())}
        for full in aliases.values():
            entry = reviewed()[full]
            mentions[full] = PersonMention(
                article_url=article.url, name=full, role_category=entry["role"],
                role_text=entry["reason"], context=full, confidence=1.0,
                inclusion_note="Reviewed full name and class year.",
            )
        # The reviewed title is specific to Hood's graduate dean. Keep the
        # original wording in the evidence, including standalone linked text.
        if article.source_id in {"hood_news", "hood_stories"}:
            alias = re.search(r"(?<![\w-])Dean\s+Boulton(?![\w-])", body)
            if alias:
                mentions["April Boulton"] = PersonMention(
                    article_url=article.url,
                    name="April Boulton",
                    role_category="administrator",
                    role_text="Dean of the Graduate School",
                    context=body[max(0, alias.start() - 100):alias.end() + 100].strip(),
                    confidence=1.0,
                    inclusion_note="Reviewed Hood title reference: Dean Boulton.",
                )

        if article.source_id.startswith("hood_athletics"):
            # Sidearm places player links and hometown/school details on separate lines.
            body = re.sub(r"(?m)\n(?=\([^()\n]+/[^()\n]+\))", " ", body)
        if not article.source_id.startswith("hood_"):
            self._local_mentions(article, mentions)
        for context_window in self._context_windows(body):
            if len(context_window) < 20:
                continue
            # Separate institutional titles from names without changing evidence offsets.
            scan = re.sub(r"\b(?:University|College) President\b",
                          lambda m: m[0].lower(), context_window)
            for match in self.NAME_PATTERN.finditer(scan):
                name = match.group(1).strip()
                local_context = context_window[max(0, match.start() - 80) : match.end() + 80]
                if name == "Dean Boulton" and "April Boulton" in mentions:
                    continue
                if self._blocked(name, local_context):
                    continue
                if not self._has_context_evidence(name, local_context, article.source_id):
                    continue
                role_category, role_text = self._classify(name, local_context, article.source_id)
                if any(full == name or full.endswith(" " + name) or full.startswith(name + " ") for full in aliases.values()):
                    continue
                decision = reviewed().get(name)
                if decision and "source" in decision and decision["url"] == article.url:
                    role_category, role_text = decision["role"], decision["reason"]
                identity = approved_identity(name, article.url, local_context)
                if identity:
                    name = identity["name"]
                    role_category = identity["role"]
                    role_text = "Reviewed identity in a matching source."
                confidence = self._confidence(local_context, role_category)
                if confidence < 0.52:
                    continue
                if name not in mentions:
                    mentions[name] = PersonMention(
                        article_url=article.url,
                        name=name,
                        role_category=role_category,
                        role_text=role_text,
                        context=context_window[:500],
                        confidence=confidence,
                        inclusion_note=f"Matched a plausible full name with nearby role context in {article.source_id}.",
                    )
        return list(mentions.values())

    def _local_mentions(self, article, mentions):
        """Use explicit public appointments and affiliations in local reporting."""
        name = r"([A-Z][a-z]+(?:[-'][A-Z][a-z]+)? [A-Z][a-z]+(?:[-'][A-Z][a-z]+)?)"
        patterns = (
            r"\bCounty Executive " + name + r"(?= (?:has |will |said\b|announced\b|and\b)|[,\.])",
            r"\b" + name + r" was (?:officially )?sworn in [^.!?\n]{0,60}as [^.!?\n]{0,30}County Executive\b",
            r"\b(?:appointed|appointment of) " + name + r" as (?:the new )?[A-Z][a-z]+",
            r"\bDr\. " + name + r"\s*, Hood College[;,.]",
        )
        for pattern in patterns:
            for match in re.finditer(pattern, article.body):
                full = match[1]
                context = article.body[max(0, match.start()-45):match.end()+60]
                if full in mentions or self._blocked(full, context):
                    continue
                role, reason = "guest", "Public appointment or institutional affiliation in local coverage."
                surname = re.escape(full.split()[-1])
                if re.search(r"\b" + surname + r" (?:earned|received|holds) [^.!?\n]{0,125}from Hood College\b",
                             article.body):
                    role, reason = "alumni", "Named degree recipient from Hood College."
                mentions[full] = PersonMention(
                    article_url=article.url, name=full, role_category=role, role_text=reason,
                    context=context, confidence=.8, inclusion_note=reason,
                )

    def _context_windows(self, body: str) -> list[str]:
        windows: list[str] = []
        for block in re.split(r"\n+", body):
            for sentence in re.split(r"(?<=[.!?])\s+", block):
                clean_sentence = " ".join(sentence.split())
                if clean_sentence:
                    windows.append(clean_sentence)
        return windows

    # Match word combinations, since April, May, Dean, Hall and similar words
    # are legitimate parts of names as well as common campus vocabulary.
    NON_PERSON_PATTERNS = (
        ("Calendar phrase", re.compile(
            r"(?:On|In|By|From|Since|Until|This|Last|Next|Every) "
            r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|January|February|March|"
            r"April|May|June|July|August|September|October|November|December)"
        )),
        ("Job title", re.compile(
            r"(?:Associate|Assistant|Interim|Acting|Deputy|Visiting|Adjunct|Distinguished|Emeritus) "
            r"(?:Dean|Provost|Professor|Chair|Chancellor|Registrar|Principal|Coach)"
        )),
        ("Geographic description", re.compile(
            r"(?:Mount|Fort|Point|Lake) (?:St|Mt)|"
            r"(?:North|South|East|West|Central|Latin) (?:Korean|American|African|Asian|European)"
        )),
        ("Group or activity", re.compile(
            r"\S+ (?:Teams|Club|Choir|Chorus|Singers|Ensemble|Orchestra|Committee|Ambassador|Sprints)"
        )),
        ("Academic subject or office", re.compile(
            r"(?:Graduate|Undergraduate|International|Transfer) (?:Teaching|Admission|Admissions|Advising)|"
            r"(?:Communication|Performing|Visual|Liberal|Fine|Language) Arts|"
            r"(?:Foreign|Independent|Directed) Study|Human Behavior|Restorative Practices"
        )),
        ("Headline fragment", re.compile(
            r"(?:Writes|Publishes|Presents|Releases|Receives|Earns|Wins|Strengthen|Announces) \S+"
        )),
        ("Description or service", re.compile(r"Active Duty|High Achievement|Google Maps")),
    )

    @classmethod
    def non_person_reason(cls, name: str, *, titled: bool = False) -> str | None:
        """Apply the same name-only checks to live candidates and historical labels."""
        for reason, pattern in cls.NON_PERSON_PATTERNS:
            if pattern.fullmatch(name):
                return reason
        if any(phrase in name for phrase in cls.BLOCKED_PHRASES):
            return "Known non-person phrase or fragment"
        if cls.BLOCKED_TOKENS.intersection(name.split()):
            return "Institutional or other non-name term"
        if len(name.split()) != 2 and not (titled and len(name.split()) == 3):
            return "Unsupported name length"
        return None

    def _blocked(self, name: str, context: str) -> bool:
        return (
            self.non_person_reason(name) is not None
            or self._looks_like_parenthetical_location_or_school(name, context)
            or self._looks_like_academic_program(name, context)
        )

    def _looks_like_parenthetical_location_or_school(self, name: str, context: str) -> bool:
        escaped_name = re.escape(name)
        return re.search(rf"\([^)()]*/\s*{escaped_name}\)", context) is not None

    def _looks_like_academic_program(self, name: str, context: str) -> bool:
        tokens = name.split()
        if not tokens:
            return False
        if all(token in self.ACADEMIC_PROGRAM_TOKENS for token in tokens):
            lowered_context = context.lower()
            if any(hint in lowered_context for hint in self.PROGRAM_CONTEXT_HINTS):
                return True
        return False

    def _has_context_evidence(self, name: str, context: str, source_id: str) -> bool:
        escaped_name = re.escape(name)
        patterns = (
            rf"(president|dean|provost|representative|senator|director|manager|coordinator|coach|professor)\s+{escaped_name}",
            rf"{escaped_name},\s*(Ph\.D\.|M\.S\.|MBA|DMA|Ed\.D\.|executive director|assistant director|graduate assistant)",
            rf"(said|according to)\s+{escaped_name}",
            rf"{escaped_name}\s*\([^)]+/[^)]+\)",
            rf"{escaped_name}\s+[’']\d{{2}}",
            rf"{escaped_name}(?:,| is| was| after)?\s+(?:(?:a|an|the|graduate|undergraduate|first-year|transfer)\s+){{0,3}}"
            rf"(freshman|junior|senior|student|guard|forward|setter|outside hitter)\b",
            rf"{escaped_name}\s+(?:had|posted|recorded|added|tallied|picked up)\s+[^,;.]{{0,35}}\b(kills|assists|digs)\b",
        )
        lowered_context = context.lower()
        return any(re.search(pattern, lowered_context, re.IGNORECASE) for pattern in patterns)

    def _classify(self, name: str, context: str, source_id: str) -> tuple[str, str]:
        lowered = context.lower()
        lowered_name = name.lower()
        if f"head coach {lowered_name}" in lowered or f"coach {lowered_name}" in lowered:
            return "coach", "Coach context found near the name."
        if re.search(rf"{re.escape(lowered_name)}.{{0,100}}\b(assistant director of athletics|graduate assistant)\b", lowered):
            return "staff", "Athletics staff title found near the name."
        if re.search(rf"{re.escape(lowered_name)}.{{0,130}}\b(assistant professor|associate professor|visiting assistant professor|professor|instructor)\b", lowered):
            return "faculty", "Academic title found near the name."
        if re.search(rf"{re.escape(lowered_name)}.{{0,130}}\b(provost|dean|vice president|president of hood|hood'?s .* president)\b", lowered):
            return "administrator", "Senior academic or administrative title found near the name."
        if re.search(rf"\b(board chair|hood.?s own president|hood college president|dean|provost|vice president).{{0,80}}{re.escape(lowered_name)}\b", lowered):
            return "administrator", "Senior academic or administrative title found near the name."
        if re.search(rf"{re.escape(lowered_name)}.{{0,100}}\bsenior (climate )?advisor\b", lowered):
            return "guest", "External advisor context found near the name."
        if self._student_leadership_context(lowered, lowered_name):
            return "student", "Student leadership context found near the name."
        if any(f"{title} {lowered_name}" in lowered for title in ("president", "dean", "vice president")):
            return "administrator", "Senior academic or administrative title found near the name."
        if any(f"{title} {lowered_name}" in lowered for title in ("professor", "lecturer", "chair")):
            return "faculty", "Academic title found near the name."
        if any(
            f"{title} {lowered_name}" in lowered
            for title in ("executive director", "director", "manager", "coordinator")
        ):
            return "staff", "Operational staff title found near the name."
        if any(keyword in lowered for keyword in ("alumn", "'12", "'13", "'14", "'15", "'16", "'17", "'18")):
            return "alumni", "Alumni marker found near the name."
        if any(keyword in lowered for keyword in ("freshman", "senior", "junior", "major", "student", "guard", "forward", "setter", "outside hitter")):
            return "student", "Student context found near the name."
        if source_id.startswith("hood_athletics"):
            return "student-athlete", "Athletics source implies student-athlete context."
        return "person", "General person mention."

    def _student_leadership_context(self, lowered_context: str, lowered_name: str) -> bool:
        class_president_patterns = (
            f"senior class president {lowered_name}",
            f"class president {lowered_name}",
            f"student government president {lowered_name}",
            f"{lowered_name}, president of the class",
            f"{lowered_name}, president of class",
            f"{lowered_name}, senior class president",
            f"{lowered_name}, class president",
        )
        return any(pattern in lowered_context for pattern in class_president_patterns)

    def _confidence(self, context: str, role_category: str) -> float:
        score = 0.52
        lowered = context.lower()
        if any(keyword in lowered for keyword in ("said", "quote", "according to", "scored", "recorded")):
            score += 0.08
        if role_category != "person":
            score += 0.1
        if len(context) > 60:
            score += 0.05
        return min(score, 0.92)
