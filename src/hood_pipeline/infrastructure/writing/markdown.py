from __future__ import annotations

from collections import Counter
from datetime import date
from pathlib import Path

from .monthly import feature
from hood_pipeline.domain.models import FacultyStaffRecord, FetchedArticle, PersonMention, WeeklyConnection


class MarkdownDiscoveryWriter:
    def __init__(self, discoveries_dir: Path) -> None:
        self.discoveries_dir = discoveries_dir

    def write_daily_story(
        self,
        run_date: date,
        articles: list[FetchedArticle],
        mentions: list[PersonMention],
    ) -> str:
        self.discoveries_dir.mkdir(parents=True, exist_ok=True)
        path = self.discoveries_dir / f"{run_date.isoformat()}.md"
        articles_by_url = {article.url: article for article in articles}
        merged_mentions = self._merge_mentions(mentions, articles_by_url)
        top_names = Counter(
            {name: item["article_count"] for name, item in merged_mentions.items()}
        ).most_common(6)
        name_list = ", ".join(name for name, _ in top_names)
        story_dates = sorted(
            {
                article.published_at.date().isoformat()
                for article in articles
                if article.published_at is not None
            }
        )
        date_span = self._date_span_label(story_dates)
        if articles:
            opening = (
                f"During the collection run on {run_date.isoformat()}, the pipeline stored {len(articles)} "
                f"Hood College article(s) spanning story dates {date_span}, with people such as "
                f"{name_list or 'no clearly extractable names'} appearing across campus news and athletics updates."
            )
        else:
            opening = (
                f"On {run_date.isoformat()}, the pipeline did not store any new relevant Hood College "
                "articles worth turning into a discovery story."
            )

        lines = [
            f"# Hood College Discovery for {run_date.isoformat()}",
            "",
            opening,
            "",
            "## Sources",
            "",
        ]
        if articles:
            for article in sorted(
                articles,
                key=lambda item: (
                    (item.published_at or item.fetched_at).isoformat(),
                    item.title.lower(),
                ),
                reverse=True,
            ):
                lines.append(
                    f"- {self._story_date_label(article)} - [{article.title}]({article.url}) "
                    f"({article.source_id}, date source: {article.published_at_source})"
                )
        else:
            lines.append("- No new relevant sources were stored.")

        lines.extend(["", "## People Observed", ""])
        if merged_mentions:
            for name, item in merged_mentions.items():
                article_label = "article" if item["article_count"] == 1 else "articles"
                context_preview = str(item["context"])[:220].rstrip()
                lines.append(
                    f"- **{name}** ({item['role_category']}, {item['article_count']} {article_label}) - "
                    f"stories dated {item['story_dates_label']}; {context_preview}"
                )
        else:
            lines.append("- No people were extracted for this day.")

        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def _merge_mentions(
        self,
        mentions: list[PersonMention],
        articles_by_url: dict[str, FetchedArticle],
    ) -> dict[str, dict[str, object]]:
        merged: dict[str, dict[str, object]] = {}
        for mention in sorted(mentions, key=lambda item: (item.name.lower(), -item.confidence)):
            current = merged.get(mention.name)
            article = articles_by_url.get(mention.article_url)
            story_date = article.published_at.date().isoformat() if article and article.published_at else "date unavailable"
            if current is None:
                merged[mention.name] = {
                    "role_category": mention.role_category,
                    "context": mention.context,
                    "article_urls": {mention.article_url},
                    "story_dates": {story_date},
                    "best_confidence": mention.confidence,
                }
                continue

            current["article_urls"].add(mention.article_url)
            current["story_dates"].add(story_date)
            if mention.confidence > current["best_confidence"]:
                current["best_confidence"] = mention.confidence
                current["context"] = mention.context
                current["role_category"] = mention.role_category

        for item in merged.values():
            item["article_count"] = len(item["article_urls"])
            item["story_dates_label"] = self._date_span_label(sorted(item["story_dates"]))
        return merged

    def _story_date_label(self, article: FetchedArticle) -> str:
        if article.published_at is None:
            return "date unavailable"
        return article.published_at.date().isoformat()

    def _date_span_label(self, dates: list[str]) -> str:
        cleaned = [value for value in dates if value]
        if not cleaned:
            return "date unavailable"
        if len(cleaned) == 1:
            return cleaned[0]
        return f"{cleaned[0]} to {cleaned[-1]}"


class MarkdownConnectionWriter:
    def __init__(self, connections_dir: Path) -> None:
        self.connections_dir = connections_dir

    def write_weekly_report(
        self,
        run_date: date,
        connections: list[WeeklyConnection],
    ) -> str:
        self.connections_dir.mkdir(parents=True, exist_ok=True)
        path = self.connections_dir / f"{run_date.isoformat()}.md"
        nodes = sorted({connection.left_name for connection in connections} | {connection.right_name for connection in connections})
        hub_counts = Counter()
        adjacency: dict[str, set[str]] = {}
        for connection in connections:
            hub_counts[connection.left_name] += 1
            hub_counts[connection.right_name] += 1
            adjacency.setdefault(connection.left_name, set()).add(connection.right_name)
            adjacency.setdefault(connection.right_name, set()).add(connection.left_name)
        components = self._components(adjacency)
        lines = [
            f"# Hood College Cumulative Connections for {run_date.isoformat()}",
            "",
            (
                f"As of {run_date.isoformat()}, the cumulative Hood College network links "
                f"{len(nodes)} people through {len(connections)} evidence-backed co-mention connection(s)."
                if connections
                else f"As of {run_date.isoformat()}, the pipeline has not yet derived any cumulative people connections."
            ),
            "",
            "## Network Snapshot",
            "",
        ]
        if connections:
            lines.extend(
                [
                    f"- People in network: {len(nodes)}",
                    f"- Connections in network: {len(connections)}",
                    f"- Connected groups: {len(components)}",
                ]
            )
        else:
            lines.append("- No cumulative connections are available yet.")

        lines.extend(["", "## Strongest Co-Mentions", ""])
        if connections:
            for connection in connections:
                lines.append(
                    f"- **{connection.left_name}** and **{connection.right_name}** "
                    f"appeared together in {connection.supporting_article_count} article(s)."
                )
        else:
            lines.append("- No cumulative connections were derived.")

        lines.extend(["", "## Network Hubs", ""])
        if hub_counts:
            for name, degree in hub_counts.most_common(10):
                people_label = "person" if degree == 1 else "people"
                lines.append(f"- **{name}** is directly connected to {degree} {people_label}.")
        else:
            lines.append("- No network hubs are available yet.")

        lines.extend(["", "## Connected Groups", ""])
        if components:
            for index, component in enumerate(sorted(components, key=lambda item: (-len(item), item)), start=1):
                preview = ", ".join(component[:10])
                suffix = "" if len(component) <= 10 else ", ..."
                lines.append(f"- Group {index} ({len(component)} people): {preview}{suffix}")
        else:
            lines.append("- No connected groups were derived.")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def _components(self, adjacency: dict[str, set[str]]) -> list[list[str]]:
        visited: set[str] = set()
        components: list[list[str]] = []
        for start in sorted(adjacency):
            if start in visited:
                continue
            stack = [start]
            component: list[str] = []
            while stack:
                current = stack.pop()
                if current in visited:
                    continue
                visited.add(current)
                component.append(current)
                stack.extend(sorted(adjacency.get(current, set()) - visited, reverse=True))
            components.append(sorted(component))
        return components


class MarkdownDirectoryWriter:
    def __init__(self, directory_dir: Path) -> None:
        self.directory_dir = directory_dir

    def write_faculty_staff_directory(
        self,
        run_date: date,
        source_url: str,
        records: list[FacultyStaffRecord],
    ) -> str:
        self.directory_dir.mkdir(parents=True, exist_ok=True)
        path = self.directory_dir / "faculty-staff-directory.md"
        counts_by_role = Counter(record.role_category for record in records)
        active_count = sum(1 for record in records if record.active)
        inactive_count = len(records) - active_count
        lines = [
            "# Hood College Faculty and Staff Directory",
            "",
            f"Imported on {run_date.isoformat()} from [{source_url}]({source_url}).",
            "",
            "## Snapshot",
            "",
            f"- Directory records: {len(records)}",
            f"- Active records: {active_count}",
            f"- Inactive retained records: {inactive_count}",
        ]
        for role, count in sorted(counts_by_role.items()):
            lines.append(f"- {role.title()}: {count}")
        lines.extend(
            [
                "",
                "## Records",
                "",
                "| Name | Role | Active | Last Seen In Directory | Faculty Type | Titles | Email | Phone | Profile |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for record in sorted(records, key=lambda item: (not item.active, item.name.lower())):
            profile = f"[Profile]({record.profile_url})" if record.profile_url else ""
            lines.append(
                "| "
                + " | ".join(
                    [
                        self._escape_table(record.name),
                        self._escape_table(record.role_category),
                        "yes" if record.active else "no",
                        record.last_seen_in_directory.isoformat(),
                        self._escape_table(", ".join(record.faculty_types)),
                        self._escape_table("; ".join(record.titles)),
                        self._escape_table(record.email),
                        self._escape_table(record.phone),
                        profile,
                    ]
                )
                + " |"
            )
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def _escape_table(self, value: str) -> str:
        return value.replace("|", "\\|")


class MarkdownMonthlyWriter:
    def __init__(self, monthly_reports_dir: Path) -> None:
        self.monthly_reports_dir = monthly_reports_dir

    def write_monthly_report(
        self,
        run_date: date,
        period_start: date,
        period_end: date,
        articles: list[FetchedArticle],
        mentions: list[PersonMention],
    ) -> str:
        self.monthly_reports_dir.mkdir(parents=True, exist_ok=True)
        path = self.monthly_reports_dir / f"{period_start.strftime('%Y-%m')}.md"
        article_urls_by_person, role_by_person = self._roll_up_people(mentions)

        source_counts = Counter(article.source_id for article in articles)
        distinct_people = len(article_urls_by_person)
        story = feature(period_start.strftime("%Y-%m"), articles)
        lines = [
            f"# {period_start:%B %Y} — {story}",
            "",
            "## Snapshot",
            "",
            f"- Stories: {len(articles)}",
            f"- People mentioned: {distinct_people}",
            f"- Sources and feeds: {len(source_counts)}",
        ]
        if articles:
            lines.extend(["", "## Story Timeline", ""])
            for article in sorted(articles, key=lambda a: a.published_at.date() if a.published_at else period_end):
                day = article.published_at.date().isoformat() if article.published_at else "Undated"
                lines.append(f"- {day} - [{article.title}]({article.url})")

        recurring = sorted(
            ((name, urls) for name, urls in article_urls_by_person.items() if len(urls) > 1),
            key=lambda item: (-len(item[1]), item[0].lower()),
        )
        if recurring:
            lines.extend(["", "## People in multiple stories", ""])
            for name, urls in recurring[:15]:
                links = ", ".join(f"[{i}]({url})" for i, url in enumerate(sorted(urls), 1))
                lines.append(f"- **{name}** ({role_by_person[name]}) — {links}")

        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def _roll_up_people(
        self,
        mentions: list[PersonMention],
    ) -> tuple[dict[str, set[str]], dict[str, str]]:
        article_urls_by_person: dict[str, set[str]] = {}
        role_by_person: dict[str, str] = {}
        for mention in mentions:
            article_urls_by_person.setdefault(mention.name, set()).add(mention.article_url)
            existing_role = role_by_person.get(mention.name, "person")
            role_by_person[mention.name] = self._preferred_role(existing_role, mention.role_category)
        return article_urls_by_person, role_by_person

    def _preferred_role(self, current_role: str, new_role: str) -> str:
        priority = {
            "person": 0,
            "guest": 1,
            "student": 2,
            "student-athlete": 3,
            "alumni": 3,
            "staff": 4,
            "coach": 4,
            "faculty": 5,
            "administrator": 6,
        }
        if priority.get(new_role, 0) >= priority.get(current_role, 0):
            return new_role
        return current_role
