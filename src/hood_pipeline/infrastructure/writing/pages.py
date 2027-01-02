from __future__ import annotations

from urllib.parse import quote
from collections import Counter
from dataclasses import dataclass
from html import escape
from pathlib import Path
import shutil
import json
from datetime import date
from string import Template
from bs4 import BeautifulSoup

from .summary import PERSON_ROLES
from .network import ROLE_COLORS, asset, graph_html, model_json, standalone


@dataclass(frozen=True)
class SummaryTable:
    headers: list[str]
    rows: list[list[str]]


@dataclass(frozen=True)
class MonthlyReportEntry:
    title: str
    markdown_name: str
    html_name: str
    intro: str
    preview: str
    bullet_points: list[str]


class GitHubPagesSiteWriter:
    def __init__(self, repo_name: str, summary_dir: Path, monthly_reports_dir: Path) -> None:
        self.repo_name = repo_name
        self.summary_dir = summary_dir
        self.monthly_reports_dir = monthly_reports_dir

    def build_site(self, output_dir: Path) -> str:
        output_dir.mkdir(parents=True, exist_ok=True)
        artifact_names = [
            "connection-network.html",
            "connection-network.svg",
            "discovery-growth.svg",
            "discovery-summary.md",
        ]
        optional_artifact_names = [
            "role-review.json",
            "identity-review.json",
            "coverage.json",
            "articles.json",
            "news-search.json",
            "social-network-analysis.md",
            "social-network-analysis.json",
        ]
        source_paths = {name: self.summary_dir / name for name in artifact_names}
        missing = [name for name, path in source_paths.items() if not path.exists()]
        if missing:
            joined = ", ".join(missing)
            raise FileNotFoundError(
                f"Cannot build the GitHub Pages site because these summary artifacts are missing: {joined}"
            )

        for name, source_path in source_paths.items():
            shutil.copyfile(source_path, output_dir / name)
        optional_source_paths = {
            name: self.summary_dir / name
            for name in optional_artifact_names
            if (self.summary_dir / name).exists()
        }
        for name, source_path in optional_source_paths.items():
            shutil.copyfile(source_path, output_dir / name)

        summary_text = source_paths["discovery-summary.md"].read_text(encoding="utf-8")
        social_network_text = ""
        social_network_path = optional_source_paths.get("social-network-analysis.md")
        if social_network_path is not None:
            social_network_text = social_network_path.read_text(encoding="utf-8")
        table = self._parse_summary_table(summary_text)
        monthly_reports = self._build_monthly_reports(output_dir)
        index_path = output_dir / "index.html"
        graph = BeautifulSoup(source_paths["connection-network.html"].read_text(encoding="utf-8"), "html.parser")
        data = graph.find("script", id="model")
        if data is None:
            raise ValueError("The network predates role support. Regenerate the summary with daily-run.")
        model = json.loads(data.string)
        analysis = optional_source_paths.get("social-network-analysis.json")
        overview = json.loads(analysis.read_text(encoding="utf-8")).get("overview", {}) if analysis else {}
        if social_network_text:
            (output_dir / "analysis.html").write_text(
                self._render_markdown_page("Network analysis", social_network_text, "index.html"), encoding="utf-8"
            )
        coverage_file = optional_source_paths.get("coverage.json")
        coverage = json.loads(coverage_file.read_text(encoding="utf-8")) if coverage_file else {}
        queue = optional_source_paths.get("identity-review.json")
        if queue:
            cases = json.loads(queue.read_text(encoding="utf8"))
            lines = ["# Names to review", "",
                     "These entries are still separate or need clarification. Check the linked sources before deciding.", ""]
            for i, case in enumerate(cases, 1):
                lines.extend([f"## {i}. " + " / ".join(case["names"]), "",
                              case["issue"] + " · " + case["reason"], "",
                              " · ".join(f"[Source {j}]({url})" for j, url in enumerate(case["urls"], 1)
                                         if url.startswith(("https://", "http://"))), ""])
            page = self._render_markdown_page("Names to review", "\n".join(lines), "index.html")
            (output_dir / "identities.html").write_text(page, encoding="utf8")
            coverage["identity_count"] = len(cases)
        review = optional_source_paths.get("role-review.json")
        if review:
            records = json.loads(review.read_text(encoding="utf-8"))
            (output_dir / "roles.html").write_text(self._render_roles(records), encoding="utf-8")
            coverage["unresolved"] = sum(r["role"] == "person" for r in records)
        news = optional_source_paths.get("news-search.json")
        if news:
            results = json.loads(news.read_text(encoding="utf8"))
            publishers = {r["source_id"]: r["publisher"] for r in results}
            coverage["news_count"] = len(results)
            page = self._render_articles(results, publishers, search=True)
            (output_dir / "news.html").write_text(page, encoding="utf8")
        articles = optional_source_paths.get("articles.json")
        if articles:
            rows = json.loads(articles.read_text(encoding="utf-8"))
            archive = self._render_articles(rows, coverage.get("labels", {}), news_link=bool(news))
            safe = [a for a in rows if a["url"].startswith(("https://", "http://"))]
            coverage["events_html"] = self._events(safe, coverage.get("labels", {}), model["run_date"])
            if any(a.get("people") for a in safe):
                # Send only names and source IDs to the network, without article bodies.
                evidence = [a for a in safe if a.get("people")]
                roles = {n: role for a in evidence for n, role in a["people"].items()}
                if review:
                    roles.update({r["name"]: r["role"] for r in records})
                labels = coverage.get("labels", {})
                model["archive"] = {
                    "sources": {s: labels.get(s, s) for s in sorted({a["source_id"] for a in safe})},
                    "counts": dict(Counter(a["source_id"] for a in safe)),
                    "articles": [[a["source_id"], list(a["people"])] for a in evidence],
                    "people": {n: [PERSON_ROLES.get(r, "Unclassified"), ROLE_COLORS.get(r, ROLE_COLORS["person"])]
                               for n, r in roles.items()},
                }
                lab = Template(asset("lab.html")).substitute(
                    styles=asset("atlas.css") + asset("lab.css"), script=asset("lab.js"),
                    data=model_json({"rows": safe, "colors": ROLE_COLORS, "date": model["run_date"]}),
                )
                (output_dir / "lab.html").write_text(lab, encoding="utf-8")
                coverage["lab"] = True
            (output_dir / "articles.html").write_text(archive, encoding="utf-8")
            coverage["has_archive"] = True
        (output_dir / "connection-network.html").write_text(standalone(model), encoding="utf-8")
        index_html = self._render_index(table, monthly_reports, model, overview, bool(social_network_text), coverage)
        index_path.write_text(index_html, encoding="utf-8")
        (output_dir / "404.html").write_text(index_html, encoding="utf-8")
        (output_dir / ".nojekyll").write_text("", encoding="utf-8")
        return str(index_path)

    def _parse_summary_table(self, markdown_text: str) -> SummaryTable:
        table_lines = [line.strip() for line in markdown_text.splitlines() if line.strip().startswith("|")]
        if len(table_lines) < 2:
            return SummaryTable(headers=[], rows=[])

        headers = self._split_row(table_lines[0])
        rows = []
        for line in table_lines[2:]:
            cells = self._split_row(line)
            if len(cells) == len(headers):
                rows.append(cells)
        return SummaryTable(headers=headers, rows=rows)

    @staticmethod
    def _split_row(row: str) -> list[str]:
        return [cell.strip() for cell in row.strip().strip("|").split("|")]

    def _render_index(self, table, monthly_reports, model, overview, has_report, coverage):
        latest = table.rows[-1] if table.rows else ["No discoveries yet", "0"]
        metrics = [
            ("People discovered", latest[-1], "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 3a4 4 0 1 0 .01 0M17 4a4 4 0 0 1 0 7.5M22 21v-2a4 4 0 0 0-3-4"),
            ("Connections", overview.get("connections"), "M5 9a3 3 0 1 0 .01 0M18 2a3 3 0 1 0 .01 0M18 16a3 3 0 1 0 .01 0M8 11l7-5M8 13l7 5"),
            ("Articles collected" if coverage.get("sources") else "Articles with people",
             sum(row["collected"] for row in coverage["sources"]) if coverage.get("sources") else overview.get("articles"), "M5 3h10l5 5v13H5zM14 3v6h6M9 13h7M9 17h7"),
            ("Sources collected" if coverage.get("sources") else "Source families",
             len(coverage["sources"]) if coverage.get("sources") else overview.get("sources"), "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"),
        ]
        cards = "".join(
            f'<div class="metric"><i><svg viewBox="0 0 24 24"><path d="{path}"/></svg></i>'
            f'<div><b>{escape(f"{int(value):,}" if str(value).isdigit() else str(value))}</b>{label}</div></div>'
            for label, value, path in metrics if value is not None
        )
        analysis = "<h3>Social network analysis</h3>"
        if has_report:
            analysis += (
                "<p>See which people appear together most often, who connects different groups, "
                "and how coverage varies by role.</p>"
                '<a href="analysis.html">Read analysis &rarr;</a><a href="social-network-analysis.md">Markdown</a>'
            )
        else:
            analysis += "<p>The analysis will appear after a pipeline run.</p>"
        if overview:
            analysis += '<a href="social-network-analysis.json">JSON</a>'
        return Template(asset("atlas.html")).substitute(
            coverage=self._render_coverage(coverage),
            articles_link='<a href="articles.html">Articles</a>' if coverage.get("has_archive") else "",
            lab='<a href="lab.html">Network Lab <span>↗</span></a>' if coverage.get("lab") else "",
            news_link=('<p><a href="news.html">Explore Google News coverage →</a></p>'
                       if coverage.get("news_count") else ""),
            events=coverage.get("events_html", ""),
            identity_link=(f'<p><a href="identities.html">Review {coverage["identity_count"]} name cases →</a></p>'
                           if coverage.get("identity_count") else ""),
            role_link=(f'<a href="roles.html">Role evidence · {coverage["unresolved"]} unresolved →</a>'
                       if "unresolved" in coverage else ""),
            event_link='<a href="#events">Events</a>' if coverage.get("events_html") else "",
            styles=asset("atlas.css") + asset("lab.css"), script=asset("atlas.js"), repo=escape(self.repo_name),
            graph=graph_html(model), model=model_json(model), metrics=cards,
            date=date.fromisoformat(model["run_date"]).strftime("%B %d, %Y").replace(" 0", " "),
            latest=escape(latest[0]), table=self._render_table(table),
            growth='<img class="chart" src="discovery-growth.svg" alt="Cumulative discoveries by role">',
            monthly=self._render_latest_monthly(monthly_reports[0]) if monthly_reports else self._render_empty_monthly(),
            archive=self._render_monthly_archive(monthly_reports[1:]), analysis=analysis,
        )

    @staticmethod
    def _events(rows, labels, snapshot):
        items = []
        for row in rows:
            for event in row.get("events", []):
                when = date.fromisoformat(event["date"])
                if event["date"] < snapshot:
                    continue
                label = labels.get(row["source_id"], row["source_id"])
                items.append((when, (
                    f'<div class="eventrow"><time datetime="{when}">{when:%b %d}<small>{when:%a · %Y}</small></time>'
                    f'<div><b>{escape(label)}</b><p>{escape(event["excerpt"])}</p>'
                    f'<small><a href="{escape(row["url"])}">Announcement ↗</a> · {escape(row["published"])}</small></div></div>'
                )))
        if not items:
            return ""
        return ('<section id="events" class="panel"><div class="heading"><div><h2>On the horizon</h2>'
                f'<p>Upcoming mentions as of {snapshot}. Check the source for schedule changes. '
                'Dates without a year are inferred from the story date.</p></div></div>'
                + "".join(html for _, html in sorted(items)) + '</section>')

    def _render_roles(self, records):
        from .summary import PERSON_ROLES

        body = []
        for item in records:
            role = item["role"]
            name = escape(item["name"])
            url = item["url"]
            link = f'<a href="{escape(url)}">{name} ↗</a>' if url.startswith(("https://", "http://")) else name
            body.append(
                f'<tr data-role="{escape(role)}"><td>{link}</td><td>{escape(PERSON_ROLES[role])}</td>'
                f'<td>{escape(item["method"])}</td><td>{escape(item["reason"])}</td></tr>'
            )
        options = "".join(
            f'<option value="{role}">{escape(label)}</option>'
            for role, label in PERSON_ROLES.items() if any(r["role"] == role for r in records)
        )
        return Template(asset("roles.html")).substitute(styles=asset("atlas.css"),
                                                       rows="".join(body), options=options)

    def _render_articles(self, articles, labels, search=False, news_link=False):
        heading = "Google News search" if search else "Article archive"
        intro = "Search headlines or filter by publication year and source."
        if search:
            intro = (f'{len(articles)} results from {len(labels)} publisher domains for “Hood College”. '
                     'Only readable articles with a campus match enter the archive. '
                     'Two or more identified people in one article create a network connection. '
                     '<a href="https://www.google.com/search?q=%22Hood%20College%22">Search the web on Google ↗</a>'
                     ' · <a href="articles.html">Article archive</a>')
        elif news_link:
            intro += ' <a href="news.html">Explore Google News results →</a>'
        sources = set()
        years = set()
        items = []
        for item in articles:
            url = item.get("article_url") or item["url"]
            status = ""
            if search:
                status = " · " + escape(item.get("status", "Pending"))
                if "people_count" in item:
                    count = int(item["people_count"])
                    status += f" · {count} " + ("person" if count == 1 else "people")
                    if count:
                        key = quote("news_" + item["source_id"], safe="")
                        status += f' · <a href="index.html?source={key}#network">Publisher network →</a>'
            if not url.startswith(("https://", "http://")):
                continue
            source = item["source_id"]
            published = item.get("published") or "Undated"
            year = published[:4] if published != "Undated" else published
            years.add(year)
            sources.add(source)
            items.append(
                f'<li data-source="{escape(source)}" data-year="{escape(year)}">'
                f'<small>{escape(published)} · {escape(labels.get(source, source))}{status}</small>'
                f'<a href="{escape(url)}">{escape(item["title"])}</a></li>'
            )
        return Template(asset("articles.html")).substitute(
            heading=heading, intro=intro,
            explicit=('<label><input type="checkbox" id="explicit"> Hood College or Hood Blazers in headline</label>'
                      if search else ""),
            styles=asset("atlas.css"), items="\n".join(items),
            sources="".join(
                f'<option value="{escape(key)}">{escape(labels.get(key, key))}</option>'
                for key in sorted(sources, key=lambda value: labels.get(value, value))
            ),
            years="".join(f"<option>{escape(year)}</option>" for year in sorted(years, reverse=True)),
        )

    def _render_coverage(self, coverage):
        if not coverage.get("sources"):
            return ""
        labels = coverage.get("labels", {})
        rows = []
        counts = ("collected", "relevant", "with_people")
        sources = coverage["sources"]
        totals = [str(sum(row[key] for row in sources)) for key in counts]
        for row in sources:
            name = labels.get(row["source_id"], row["source_id"])
            rows.append([name, *(str(row[key]) for key in counts)])
        rows.append(["All sources", *totals])
        table = SummaryTable(["Source", "Collected", "Relevant", "With people"], rows)
        mode = "Archive update" if coverage["archive_only"] else "Daily collection"
        if coverage.get("historical_import"):
            mode = "Historical import"
        failures = []
        for key in coverage["failed_sources"]:
            source, separator, detail = key.partition(" ")
            failures.append(labels.get(source, source) + separator + detail)
        browse = '<a href="articles.html">Browse all relevant articles &rarr;</a>' if coverage.get("has_archive") else ""
        if coverage.get("news_count"):
            browse += f'<a href="news.html">Google News · {coverage["news_count"]} results →</a>'
        notice = f'<p>Incomplete sources: {escape(", ".join(failures))}</p>' if failures else ""
        return (
            '<section id="coverage" class="panel" style="margin-top:24px"><div class="heading"><div>'
            f'<h2>Article coverage</h2><p>{mode} · {escape(coverage["run_date"])}</p>'
            f'<p>Of {totals[0]} articles collected, {totals[1]} matched Hood College. '
            f'The network uses the {totals[2]} with identified people.</p>{notice}</div>'
            f'<div>{browse}<a href="coverage.json">JSON</a></div></div>'
            f'<div class="scroll">{self._render_table(table)}</div></section>'
        )

    def _render_table(self, table: SummaryTable) -> str:
        if not table.headers:
            return "<p>No summary data has been generated yet.</p>"

        header_html = "".join(f"<th>{escape(cell)}</th>" for cell in table.headers)
        row_html = []
        for row in table.rows:
            cells = "".join(f"<td>{escape(cell)}</td>" for cell in row)
            row_html.append(f"<tr>{cells}</tr>")
        return (
            "<table>"
            f"<thead><tr>{header_html}</tr></thead>"
            f"<tbody>{''.join(row_html)}</tbody>"
            "</table>"
        )

    def _build_monthly_reports(self, output_dir: Path) -> list[MonthlyReportEntry]:
        monthly_output_dir = output_dir / "monthly"
        monthly_output_dir.mkdir(parents=True, exist_ok=True)
        entries: list[MonthlyReportEntry] = []
        for markdown_path in sorted(self.monthly_reports_dir.glob("*.md"), reverse=True):
            markdown_text = markdown_path.read_text(encoding="utf-8")
            html_name = f"{markdown_path.stem}.html"
            entry = self._parse_monthly_report(markdown_path.name, html_name, markdown_text)
            (monthly_output_dir / markdown_path.name).write_text(markdown_text, encoding="utf-8")
            (monthly_output_dir / html_name).write_text(
                self._render_markdown_page(entry.title, markdown_text),
                encoding="utf-8",
            )
            entries.append(entry)
        return entries

    def _parse_monthly_report(
        self,
        markdown_name: str,
        html_name: str,
        markdown_text: str,
    ) -> MonthlyReportEntry:
        lines = [line.rstrip() for line in markdown_text.splitlines()]
        title = "Monthly Report"
        intro = ""
        preview = ""
        bullet_points: list[str] = []
        current_section = ""
        current_paragraph: list[str] = []
        essay_paragraphs: list[str] = []
        for line in lines:
            stripped = line.strip()
            if line.startswith("# ") and title == "Monthly Report":
                title = line[2:].strip()
                continue
            if line.startswith("## "):
                if current_section == "Narrative Essay" and current_paragraph:
                    essay_paragraphs.append(" ".join(current_paragraph))
                    current_paragraph.clear()
                current_section = line[3:].strip()
                continue
            if current_section == "Narrative Essay":
                if not stripped:
                    if current_paragraph:
                        essay_paragraphs.append(" ".join(current_paragraph))
                        current_paragraph.clear()
                    continue
                if not stripped.startswith("- "):
                    current_paragraph.append(stripped)
                continue
            if not intro and stripped and not stripped.startswith("#") and not stripped.startswith("- "):
                intro = stripped
                continue
            if current_section == "Snapshot" and stripped.startswith("- ") and len(bullet_points) < 3:
                bullet_points.append(stripped[2:].strip())
        if current_section == "Narrative Essay" and current_paragraph:
            essay_paragraphs.append(" ".join(current_paragraph))
        preview = essay_paragraphs[0] if essay_paragraphs else intro
        return MonthlyReportEntry(
            title=title,
            markdown_name=markdown_name,
            html_name=html_name,
            intro=intro,
            preview=preview,
            bullet_points=bullet_points,
        )

    def _render_latest_monthly(self, report: MonthlyReportEntry) -> str:
        bullets = "".join(f"<li>{self._render_inline_markdown(item)}</li>" for item in report.bullet_points)
        bullet_html = f"<ul>{bullets}</ul>" if bullets else ""
        return (
            '<div class="report-item">'
            f'<h3><a href="monthly/{escape(report.html_name)}">{escape(report.title)}</a></h3>'
            f"<p>{self._render_inline_markdown(report.preview)}</p>"
            f"{bullet_html}"
            f'<p><a href="monthly/{escape(report.markdown_name)}">Markdown</a></p>'
            "</div>"
        )

    def _render_empty_monthly(self) -> str:
        return (
            '<div class="report-item">'
            "<h3>No monthly report yet</h3>"
            "<p>The first report will appear once the pipeline completes a first-of-month publishing run.</p>"
            "</div>"
        )

    def _render_monthly_archive(self, monthly_reports: list[MonthlyReportEntry]) -> str:
        if not monthly_reports:
            return ""
        items = []
        for report in monthly_reports[:12]:
            items.append(
                '<div class="report-item">'
                f'<h3><a href="monthly/{escape(report.html_name)}">{escape(report.title)}</a></h3>'
                f'<p><a href="monthly/{escape(report.markdown_name)}">Markdown</a></p>'
                "</div>"
            )
        return "".join(items)

    def _render_markdown_page(self, title, markdown_text, home="../index.html"):
        story, separator, timeline = markdown_text.partition("\n## Story Timeline\n")
        content = self._render_markdown_blocks(story)
        if separator:
            content += ("<details><summary>Browse the full timeline and people</summary>"
                        + self._render_markdown_blocks(timeline) + "</details>")
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>{asset('atlas.css')}</style></head>
<body><article><a href="{home}#reports">&larr; Signal Atlas reports</a>
{content}</article></body></html>"""

    def _render_markdown_blocks(self, markdown_text: str) -> str:
        html_parts: list[str] = []
        list_items: list[str] = []
        paragraph_lines: list[str] = []

        def flush_paragraph() -> None:
            if not paragraph_lines:
                return
            html_parts.append(f"<p>{self._render_inline_markdown(' '.join(paragraph_lines))}</p>")
            paragraph_lines.clear()

        def flush_list() -> None:
            if not list_items:
                return
            html_parts.append("<ul>" + "".join(f"<li>{item}</li>" for item in list_items) + "</ul>")
            list_items.clear()

        table_lines = []
        for raw_line in markdown_text.splitlines() + [""]:
            line = raw_line.strip()
            if line.startswith("|"):
                flush_paragraph()
                flush_list()
                table_lines.append(line)
                continue
            if table_lines:
                table = self._parse_summary_table("\n".join(table_lines))
                html_parts.append('<div class="scroll">' + self._render_table(table) + '</div>')
                table_lines.clear()
            if line.startswith("### "):
                flush_paragraph()
                flush_list()
                html_parts.append(f"<h3>{escape(line[4:])}</h3>")
                continue
            if not line:
                flush_paragraph()
                flush_list()
                continue
            if line.startswith("# "):
                flush_paragraph()
                flush_list()
                html_parts.append(f"<h1>{self._render_inline_markdown(line[2:].strip())}</h1>")
                continue
            if line.startswith("## "):
                flush_paragraph()
                flush_list()
                html_parts.append(f"<h2>{self._render_inline_markdown(line[3:].strip())}</h2>")
                continue
            if line.startswith("- "):
                flush_paragraph()
                list_items.append(self._render_inline_markdown(line[2:].strip()))
                continue
            flush_list()
            paragraph_lines.append(line)

        flush_paragraph()
        flush_list()
        return "".join(html_parts)

    def _render_inline_markdown(self, text: str) -> str:
        rendered = escape(text)
        rendered = rendered.replace("`", "")
        rendered = rendered.replace("**", "<strong>", 1).replace("**", "</strong>", 1) if rendered.count("**") >= 2 else rendered
        rendered = self._replace_links(rendered)
        return rendered

    def _replace_links(self, text: str) -> str:
        result = []
        cursor = 0
        while True:
            start = text.find("[", cursor)
            if start == -1:
                result.append(text[cursor:])
                break
            middle = text.find("](", start)
            end = text.find(")", middle + 2) if middle != -1 else -1
            if middle == -1 or end == -1:
                result.append(text[cursor:])
                break
            result.append(text[cursor:start])
            label = text[start + 1 : middle]
            href = text[middle + 2 : end]
            if href.startswith(("https://", "http://")):
                result.append(f'<a href="{href}">{label}</a>')
            else:
                result.append(label)
            cursor = end + 1
        return "".join(result)
