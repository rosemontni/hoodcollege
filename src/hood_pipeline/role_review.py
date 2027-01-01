"""Resolve unknown roles from the local archive. Run separately from collection."""
import argparse
from collections import defaultdict
from datetime import date
import json
import re

from hood_pipeline.infrastructure.extraction.identity import candidates
from hood_pipeline.application.daily_run import DailyRunService
from hood_pipeline.bootstrap import build_services
from hood_pipeline.infrastructure.extraction.role_evidence import article_role, directory_role, reviewed


def resolve(db, as_of, fresh_directory=None):
    unknown = {r[0] for r in db.execute(
        "SELECT name FROM people WHERE role_category='person' AND first_seen<=?", (as_of,)
    )}
    if not unknown:
        return {}
    directory = defaultdict(list)
    for r in db.execute("SELECT name, titles, profile_url, imported_at FROM faculty_staff_directory WHERE active=1 AND imported_at<=?", (as_of,)):
        directory[r["name"]].append(r)
    archived = set(directory)
    if fresh_directory:
        for name in {record.name for record in fresh_directory}:
            directory.pop(name, None)
            archived.discard(name)
        for record in fresh_directory:
            directory[record.name].append(dict(titles=json.dumps(record.titles), profile_url=record.profile_url))
    attached = defaultdict(set)
    for r in db.execute("SELECT name, article_id FROM article_people WHERE seen_date<=?", (as_of,)):
        if r["name"] in unknown:
            attached[r["article_id"]].add(r["name"])
    reviewed_urls = defaultdict(set)
    for name in unknown.intersection(reviewed()):
        reviewed_urls[reviewed()[name]["url"]].add(name)
    # A separate profile can be decisive even if its headline never became a mention.
    names = re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, sorted(unknown, key=len, reverse=True))) + r")(?![\w-])")
    evidence = defaultdict(list)
    for row in db.execute("""
        SELECT id, title, url, source_id, published_at, body FROM articles
        WHERE is_relevant=1 AND (published_at IS NULL OR substr(published_at,1,10)<=?)
        AND substr(fetched_at,1,10)<=? ORDER BY published_at DESC, url
    """, (as_of, as_of)):
        targets = attached[row["id"]] | reviewed_urls[row["url"]]
        if row["source_id"] in {"hood_stories", "hood_news"} and re.search(
            r"spotlight|focus|highlight", row["title"], re.I
        ):
            targets.update(names.findall(row["title"]))
        for n in targets:
            evidence[n].append(row)

    decisions = {}
    for name in sorted(unknown):
        sources = evidence[name]
        reference = reviewed().get(name)
        match = directory_role(directory[name])
        method = "Directory"
        if match and name in archived:
            role, title, url = match
            match = role, title + " (directory snapshot " + directory[name][0]["imported_at"] + ")", url
        if reference and any(r["url"] == reference["url"] and name in " ".join(r["body"].split()) for r in sources):
            match = reference["role"], reference["reason"], reference.get("source", reference["url"])
            method = "Directory" if "source" in reference else "Reviewed article"
        if not match:
            clues = [(r["published_at"], clue) for r in sources if (clue := article_role(name, r))]
            roles = {c[0] for _, c in clues}
            # A student can subsequently appear as a graduate. Other combinations
            # need review, including a later return to graduate school.
            graduated = (
                roles == {"student", "alumni"} and all(t for t, _ in clues)
                and max(t[:10] for t, c in clues if c[0] == "student")
                < min(t[:10] for t, c in clues if c[0] == "alumni")
            )
            if len(roles) == 1 or graduated:
                match = clues[0][1]
                method = "Class year" if match[1].startswith("Inferred") else "Article"
            else:
                method = "Needs review"
                reason = "Conflicting roles" if roles else "No clear role evidence"
                match = "person", reason, sources[0]["url"] if sources else ""
        role, reason, url = match
        decisions[name] = dict(role=role, reason=reason, url=url, method=method, date=as_of)
    return decisions


def review(store, run_date, apply=False, fresh_directory=None):
    with store.session() as db:
        decisions = resolve(db, run_date.isoformat(), fresh_directory)
        if apply:
            db.execute("""CREATE TABLE IF NOT EXISTS role_reviews (
                name TEXT PRIMARY KEY, role TEXT, reason TEXT, url TEXT, method TEXT, date TEXT)""")
            for name, item in decisions.items():
                if item["role"] == "person":
                    continue
                db.execute("UPDATE people SET role_category=? WHERE name=? AND role_category='person'",
                           (item["role"], name))
                db.execute("""INSERT OR REPLACE INTO role_reviews VALUES
                              (:name,:role,:reason,:url,:method,:date)""", dict(name=name, **item))
    return decisions


def export_review(store, decisions, path):
    with store.session() as db:
        history = [dict(r) for r in db.execute("""
            SELECT r.* FROM role_reviews r JOIN people p ON p.name=r.name AND p.role_category=r.role
            ORDER BY lower(r.name)
        """)]
    pending = [dict(name=n, **d) for n, d in decisions.items() if d["role"] == "person"]
    path.write_text(json.dumps(pending + history, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Save decisions and refresh the site data.")
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--refresh-directory", action="store_true",
                        help="Check Hood's current directory in memory, retaining cached data on failure.")
    args = parser.parse_args()
    services = build_services()
    run_date = args.date or services.clock.now().date()
    fresh = None
    if args.refresh_directory:
        from hood_pipeline.application.faculty_staff_import import FacultyStaffImportService
        try:
            fresh = services.faculty_directory_reader.read(FacultyStaffImportService.SOURCE_URL, run_date)
            print(f"Found {len(fresh)} directory entries")
        except Exception as exc:
            print(f"::warning::Directory refresh failed. Using cached records ({type(exc).__name__}).")
    decisions = review(services.sqlite, run_date, args.apply, fresh)
    count = sum(d["role"] != "person" for d in decisions.values())
    print(f"{len(decisions)} unresolved at start, {count} supported, {len(decisions)-count} need review")
    if args.apply:
        export_review(services.sqlite, decisions, services.config.summary_dir / "role-review.json")
        with services.sqlite.session() as db:
            queue = candidates(db)
        (services.config.summary_dir / "identity-review.json").write_text(
            json.dumps(queue, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
        print(f"{len(queue)} identity cases for review")
        if count:
            DailyRunService(services).write_reports(run_date)
    else:
        for n, d in decisions.items():
            print(n, d["role"], d["reason"], d["url"], sep="\t")


if __name__ == "__main__":
    main()
