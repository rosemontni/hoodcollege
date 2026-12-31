from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from hood_pipeline.application.build_pages import BuildPagesSiteService
from hood_pipeline.application.daily_run import DailyRunService
from hood_pipeline.application.faculty_staff_import import FacultyStaffImportService
from hood_pipeline.application.monthly_run import MonthlyRunService
from hood_pipeline.application.social_network_run import SocialNetworkRunService
from hood_pipeline.application.weekly_run import WeeklyRunService
from hood_pipeline.bootstrap import build_services
from hood_pipeline.infrastructure.sources.hood_sitemap import audit_sitemap


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hood-pipeline")
    subcommands = parser.add_subparsers(dest="command", required=True)

    daily = subcommands.add_parser("daily-run", help="Fetch new items and write the daily discovery.")
    daily.add_argument("--archive-only", action="store_true", help="Only collect the next official archive pages.")
    daily.add_argument("--date", dest="run_date", help="Run date in YYYY-MM-DD.")

    weekly = subcommands.add_parser("weekly-run", help="Build the weekly connections report.")
    weekly.add_argument("--date", dest="run_date", help="Week-ending date in YYYY-MM-DD.")

    monthly = subcommands.add_parser("monthly-run", help="Build the prior-month report.")
    monthly.add_argument("--date", dest="run_date", help="Publication date in YYYY-MM-DD.")

    social_network = subcommands.add_parser(
        "social-network-run",
        help="Build the cumulative social network analysis report.",
    )
    social_network.add_argument("--date", dest="run_date", help="Run date in YYYY-MM-DD.")

    faculty_staff = subcommands.add_parser(
        "import-faculty-staff",
        help="Import the official Hood faculty and staff directory.",
    )
    faculty_staff.add_argument("--date", dest="run_date", help="Import date in YYYY-MM-DD.")
    faculty_staff.add_argument(
        "--source-url",
        default=None,
        help="Faculty directory URL. Defaults to the official Hood faculty page.",
    )

    pages = subcommands.add_parser("build-pages", help="Build the static GitHub Pages site.")
    pages.add_argument(
        "--output-dir",
        default="_site",
        help="Directory where the Pages site should be written.",
    )

    subcommands.add_parser("sitemap-audit", help="Check stored URLs against the official Hood sitemap.")

    init_db = subcommands.add_parser("init-db", help="Create the local SQLite schema.")
    init_db.add_argument("--force", action="store_true", help="Reserved for future use.")
    return parser


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    return date.fromisoformat(value)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    services = build_services()

    if args.command == "init-db":
        services.sqlite.initialize()
        print(f"Initialized database at {services.config.database_path}")
        return 0

    if args.command == "sitemap-audit":
        result = audit_sitemap(services.fetcher, services.sqlite.article_urls())
        path = services.config.summary_dir / "sitemap-audit.json"
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        for source, row in result.items():
            print(f"{source}: {row['matched']} of {row['listed']} sitemap URLs stored")
        print(path)
        return 0

    if args.command == "daily-run":
        run_date = _parse_date(args.run_date) or services.clock.now().date()
        result = DailyRunService(services).run(run_date, archive_only=args.archive_only)
        print(
            f"Daily run complete for {result.run_date}: "
            f"{result.articles_stored} stored / {result.articles_seen} seen, "
            f"{len(result.mentions)} mentions, discovery {result.discovery_path}, "
            f"summary {result.summary_path}, "
            f"network {result.connection_graph_path}, "
            f"interactive {result.connection_graph_html_path}"
            + (
                f", monthly {result.monthly_report_path}"
                if result.monthly_report_path
                else ""
            )
        )
        return 0

    if args.command == "weekly-run":
        run_date = _parse_date(args.run_date) or services.clock.now().date()
        result = WeeklyRunService(services).run(run_date)
        print(
            f"Weekly run complete for {result.run_date}: "
            f"{len(result.connections)} connections, report {result.report_path}"
        )
        return 0

    if args.command == "monthly-run":
        run_date = _parse_date(args.run_date) or services.clock.now().date()
        result = MonthlyRunService(services).run(run_date)
        print(
            f"Monthly run complete for {result.run_date}: "
            f"{len(result.articles)} articles, report {result.report_path}"
        )
        return 0

    if args.command == "social-network-run":
        run_date = _parse_date(args.run_date) or services.clock.now().date()
        result = SocialNetworkRunService(services).run(run_date)
        print(
            f"Social network analysis complete for {result.run_date}: "
            f"{result.report.overview['people']} people, "
            f"{result.report.overview['connections']} connections, "
            f"report {result.markdown_path}, json {result.json_path}"
        )
        return 0

    if args.command == "import-faculty-staff":
        run_date = _parse_date(args.run_date) or services.clock.now().date()
        result = FacultyStaffImportService(services).run(run_date, args.source_url)
        print(
            f"Faculty/staff import complete for {result.run_date}: "
            f"{len(result.records)} records from {result.source_url}, report {result.report_path}"
        )
        return 0

    if args.command == "build-pages":
        output_dir = Path(args.output_dir)
        index_path = BuildPagesSiteService(services).run(output_dir)
        print(f"Pages build complete: {index_path}")
        return 0

    parser.error("Unknown command.")
    return 2
