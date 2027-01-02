from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import date
from hashlib import sha256
from pathlib import Path

from hood_pipeline.application.chronology import archive_with_evidence
from hood_pipeline.application.connection_network import build_cumulative_connections
from hood_pipeline.application.monthly_run import MonthlyRunService
from hood_pipeline.application.social_network_run import SocialNetworkRunService
from hood_pipeline.domain.models import DailyRunResult, FetchedArticle, SourceDefinition


class DailyRunService:
    def __init__(self, services) -> None:
        self.services = services

    def run(self, run_date: date, *, archive_only: bool = False) -> DailyRunResult:
        coverage_path = self.services.config.summary_dir / "coverage.json"
        previous = json.loads(coverage_path.read_text(encoding="utf-8")) if coverage_path.exists() else {}
        cursors = previous.get("next_pages", {})
        failed = []
        archive_pages = {}
        retries = previous.get("retries", {})
        incomplete = set()
        failed_items = set()
        archive_urls = set()
        source_items_by_url = {}
        definitions_by_source_id = {}
        for item in self.services.config.load_source_definitions():
            definition = SourceDefinition(
                source_id=str(item["source_id"]),
                name=str(item["name"]),
                reader=str(item["reader"]),
                url=str(item["url"]),
                enabled=bool(item.get("enabled", True)),
                metadata=dict(item.get("metadata", {})),
            )
            definitions_by_source_id[definition.source_id] = definition
            if not definition.enabled:
                continue
            reader = self.services.source_readers.get(definition.reader)
            if reader is None:
                raise ValueError(f"Unknown source reader '{definition.reader}' for source '{definition.source_id}'.")
            if definition.metadata.get("backfill_archive"):
                page = cursors.get(definition.source_id, definition.metadata["max_listing_pages"])
                try:
                    older, next_page = reader.read_archive(definition, page)
                    archive_pages[definition.source_id] = next_page
                    for source_item in older:
                        if source_item.url not in source_items_by_url and not self.services.sqlite.has_article(source_item.url):
                            source_items_by_url[source_item.url] = source_item
                            archive_urls.add(source_item.url)
                except Exception as exc:
                    failed.append(definition.source_id + " (archive)")
                    print(f"Skipping archive for {definition.source_id}: {exc}", file=sys.stderr)
            if archive_only:
                continue
            try:
                for source_item in reader.read(definition):
                    source_items_by_url[source_item.url] = source_item
            except Exception as exc:
                failed.append(definition.source_id)
                print(
                    f"Skipping source '{definition.source_id}' because reader failed: {exc}",
                    file=sys.stderr,
                )

        source_items = list(source_items_by_url.values())

        seen = len(source_items)
        stored_articles: list[FetchedArticle] = []

        for source_item in source_items:
            definition = definitions_by_source_id.get(source_item.source_id)
            if definition is not None and not self._should_fetch_source_item(source_item, definition):
                continue
            try:
                body, published_at, published_at_source = self.services.fetcher.fetch_article(
                    source_item.url,
                    fallback_published_at=source_item.published_at,
                )
            except Exception as exc:
                failed_items.add(source_item.source_id)
                if source_item.url in archive_urls:
                    incomplete.add(source_item.source_id)
                print(f"Skipping article '{source_item.url}' because fetch failed: {exc}", file=sys.stderr)
                continue
            fetched_at = self.services.clock.now()
            content_hash = sha256(body.encode("utf-8")).hexdigest()
            article = FetchedArticle(
                source_id=source_item.source_id,
                url=source_item.url,
                title=source_item.title,
                published_at=published_at,
                published_at_source=published_at_source,
                fetched_at=fetched_at,
                body=body,
                content_hash=content_hash,
                is_relevant=False,
                relevance_reason="unclassified",
            )
            existing = self.services.sqlite.stored_article(source_item.url)
            if existing is not None and existing.content_hash == content_hash:
                if self._should_backfill_story_date(existing, article):
                    self.services.sqlite.update_article_story_date(
                        source_item.url,
                        article.published_at,
                        article.published_at_source,
                    )
                continue
            is_relevant, reason = self.services.disambiguator.evaluate(article)
            article = replace(article, is_relevant=is_relevant, relevance_reason=reason)
            if not article.is_relevant:
                self.services.sqlite.save_article_with_mentions(article, [], run_date)
                continue

            try:
                extracted = self.services.extractor.extract(article)
            except Exception as exc:
                # Keep the previous hash and evidence so the next fetch retries this version.
                failed_items.add(source_item.source_id)
                if source_item.url in archive_urls:
                    incomplete.add(source_item.source_id)
                print(f"Skipping article '{source_item.url}' because extraction failed: {exc}", file=sys.stderr)
                continue
            self.services.sqlite.save_article_with_mentions(article, extracted, run_date)
            stored_articles.append(article)

        for source_id, next_page in archive_pages.items():
            if source_id in incomplete:
                failed.append(source_id + " (partial archive)")
                retries[source_id] = retries.get(source_id, 0) + 1
                if retries[source_id] < 3:
                    continue
            retries.pop(source_id, None)
            cursors[source_id] = next_page
        failed.extend(f"{key} (article)" for key in sorted(failed_items - incomplete))
        labels = {key: source.name for key, source in definitions_by_source_id.items()}
        search = self.services.config.summary_dir / "news-search.json"
        if search.exists():
            for hit in json.loads(search.read_text(encoding="utf8")):
                if hit.get("status") == "Collected":
                    labels["news_" + hit["source_id"]] = hit["publisher"]
        coverage = {
            "run_date": run_date.isoformat(),
            "archive_only": archive_only,
            "next_pages": cursors,
            "retries": retries,
            "labels": labels,
            "failed_sources": failed,
            "sources": self.services.sqlite.article_coverage(),
        }
        coverage_path.parent.mkdir(parents=True, exist_ok=True)
        temp = coverage_path.with_suffix(".tmp")
        temp.write_text(json.dumps(coverage, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temp.replace(coverage_path)
        return self.write_reports(run_date, seen, len(stored_articles))

    def write_reports(self, run_date: date, seen: int = 0, stored: int = 0) -> DailyRunResult:
        """Rebuild from stored evidence, including imports performed outside a regular daily run."""
        monthly_report_path = None
        index_path = self.services.config.summary_dir / "articles.json"
        index_path.write_text(json.dumps(archive_with_evidence(self.services.sqlite, run_date), indent=2) + "\n", encoding="utf-8")
        daily_mentions = self.services.sqlite.mentions_for_date(run_date)
        daily_articles = self.services.sqlite.relevant_articles_for_seen_date(run_date)
        discovery_path = self.services.discovery_writer.write_daily_story(
            run_date,
            daily_articles,
            daily_mentions,
        )
        evidence = self.services.sqlite.network_evidence_through_date(run_date)
        cumulative_connections = build_cumulative_connections(evidence, run_date)
        roles = {row["name"]: row["role_category"] for row in evidence}
        connection_graph_path = self.services.summary_writer.write_connection_network_graph(
            run_date,
            cumulative_connections,
            max_people=25,
            roles=roles,
        )
        connection_graph_html_path = self.services.summary_writer.write_connection_network_html(
            run_date,
            cumulative_connections,
            max_people=25,
            roles=roles,
        )
        summary_path, summary_graph_path = self.services.summary_writer.write_summary(
            self.services.sqlite.cumulative_people_summary(),
            connection_graph_name=Path(connection_graph_path).name,
            connection_graph_html_name=Path(connection_graph_html_path).name,
        )
        SocialNetworkRunService(self.services).run(run_date)
        if run_date.day == 1:
            monthly_report_path = MonthlyRunService(self.services).run(run_date).report_path
        return DailyRunResult(
            run_date=run_date,
            articles_seen=seen,
            articles_stored=stored,
            relevant_articles=daily_articles,
            mentions=daily_mentions,
            discovery_path=discovery_path,
            summary_path=summary_path,
            summary_graph_path=summary_graph_path,
            connection_graph_path=connection_graph_path,
            connection_graph_html_path=connection_graph_html_path,
            monthly_report_path=monthly_report_path,
        )

    @staticmethod
    def _should_fetch_source_item(source_item, definition: SourceDefinition) -> bool:
        keywords = definition.metadata.get("prefetch_keywords_any", [])
        if not keywords:
            return True
        combined = f"{source_item.title}\n{source_item.summary}".lower()
        return any(str(keyword).lower() in combined for keyword in keywords)

    @staticmethod
    def _should_backfill_story_date(existing, article: FetchedArticle) -> bool:
        if article.published_at is None:
            return False
        existing_priority = _date_source_priority(existing.published_at_source)
        new_priority = _date_source_priority(article.published_at_source)
        return existing.published_at is None or new_priority > existing_priority


DATE_SOURCE_PRIORITY = {
    "unknown": 0,
    "url": 1,
    "visible_text": 2,
    "source_item": 3,
    "time_tag": 4,
    "json_ld": 5,
    "meta": 6,
}


def _date_source_priority(source: str) -> int:
    return DATE_SOURCE_PRIORITY.get(source, 0)
