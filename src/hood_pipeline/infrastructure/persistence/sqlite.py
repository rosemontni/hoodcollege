from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from hood_pipeline.domain.models import (
    FacultyStaffRecord,
    FetchedArticle,
    PersonMention,
    StoredArticleMetadata,
    SummaryPoint,
    WeeklyConnection,
)


class SQLiteStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def session(self):
        connection = self.connect()
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.session() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id TEXT NOT NULL,
                    url TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    published_at TEXT,
                    published_at_source TEXT NOT NULL DEFAULT 'unknown',
                    fetched_at TEXT NOT NULL,
                    body TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    is_relevant INTEGER NOT NULL,
                    relevance_reason TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS people (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    role_category TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS article_people (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    article_id INTEGER NOT NULL,
                    article_url TEXT NOT NULL,
                    seen_date TEXT NOT NULL,
                    name TEXT NOT NULL,
                    role_category TEXT NOT NULL,
                    role_text TEXT NOT NULL,
                    context TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    inclusion_note TEXT NOT NULL,
                    FOREIGN KEY(article_id) REFERENCES articles(id)
                );

                CREATE TABLE IF NOT EXISTS weekly_connections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    week_start TEXT NOT NULL,
                    left_name TEXT NOT NULL,
                    right_name TEXT NOT NULL,
                    connection_type TEXT NOT NULL,
                    supporting_article_count INTEGER NOT NULL,
                    shared_context TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS connection_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    snapshot_date TEXT NOT NULL,
                    left_name TEXT NOT NULL,
                    right_name TEXT NOT NULL,
                    connection_type TEXT NOT NULL,
                    supporting_article_count INTEGER NOT NULL,
                    shared_context TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS faculty_staff_directory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    role_category TEXT NOT NULL,
                    faculty_types TEXT NOT NULL,
                    titles TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    email TEXT NOT NULL,
                    profile_url TEXT NOT NULL UNIQUE,
                    source_url TEXT NOT NULL,
                    imported_at TEXT NOT NULL,
                    last_seen_in_directory TEXT NOT NULL,
                    active INTEGER NOT NULL
                );
                """
            )
            self._ensure_column(connection, "articles", "collection_date", "TEXT")
            self._ensure_column(
                connection,
                table_name="articles",
                column_name="published_at_source",
                definition="TEXT NOT NULL DEFAULT 'unknown'",
            )
            self._ensure_column(
                connection,
                table_name="faculty_staff_directory",
                column_name="last_seen_in_directory",
                definition="TEXT NOT NULL DEFAULT ''",
            )
            self._ensure_column(
                connection,
                table_name="faculty_staff_directory",
                column_name="active",
                definition="INTEGER NOT NULL DEFAULT 1",
            )
            connection.execute(
                """
                UPDATE faculty_staff_directory
                SET last_seen_in_directory = imported_at
                WHERE last_seen_in_directory = ''
                """
            )

    def replace_faculty_staff_directory(self, records: list[FacultyStaffRecord]) -> None:
        with self.session() as connection:
            if records:
                connection.execute("UPDATE faculty_staff_directory SET active = 0")
            for record in records:
                connection.execute(
                    """
                    INSERT INTO faculty_staff_directory (
                        name, role_category, faculty_types, titles, phone, email, profile_url, source_url,
                        imported_at, last_seen_in_directory, active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(profile_url) DO UPDATE SET
                        name=excluded.name,
                        role_category=excluded.role_category,
                        faculty_types=excluded.faculty_types,
                        titles=excluded.titles,
                        phone=excluded.phone,
                        email=excluded.email,
                        source_url=excluded.source_url,
                        last_seen_in_directory=excluded.last_seen_in_directory,
                        active=excluded.active
                    """,
                    (
                        record.name,
                        record.role_category,
                        json.dumps(record.faculty_types, sort_keys=True),
                        json.dumps(record.titles, sort_keys=True),
                        record.phone,
                        record.email,
                        record.profile_url,
                        record.source_url,
                        record.imported_at.isoformat(),
                        record.last_seen_in_directory.isoformat(),
                        int(record.active),
                    ),
                )

    def faculty_staff_directory(self) -> list[FacultyStaffRecord]:
        with self.session() as connection:
            rows = connection.execute(
                """
                SELECT name, role_category, faculty_types, titles, phone, email, profile_url, source_url,
                       imported_at, last_seen_in_directory, active
                FROM faculty_staff_directory
                ORDER BY lower(name), name
                """
            ).fetchall()
        return [
            FacultyStaffRecord(
                name=str(row["name"]),
                role_category=str(row["role_category"]),
                faculty_types=list(json.loads(row["faculty_types"])),
                titles=list(json.loads(row["titles"])),
                phone=str(row["phone"]),
                email=str(row["email"]),
                profile_url=str(row["profile_url"]),
                source_url=str(row["source_url"]),
                imported_at=date.fromisoformat(str(row["imported_at"])),
                last_seen_in_directory=date.fromisoformat(str(row["last_seen_in_directory"])),
                active=bool(row["active"]),
            )
            for row in rows
        ]

    def article_urls(self) -> set[str]:
        with self.session() as connection:
            return {row["url"] for row in connection.execute("SELECT url FROM articles")}

    def article_index(self) -> list[dict]:
        with self.session() as connection:
            rows = connection.execute("""
                SELECT source_id, title, url, substr(published_at, 1, 10) AS published
                FROM articles WHERE is_relevant = 1
                ORDER BY published_at DESC, title, url
            """)
            return [dict(row) for row in rows]

    def article_coverage(self) -> list[dict]:
        with self.session() as connection:
            rows = connection.execute("""
                SELECT a.source_id, COUNT(*) AS collected, SUM(a.is_relevant) AS relevant,
                       COUNT(m.article_id) AS with_people
                FROM articles a
                LEFT JOIN (SELECT DISTINCT article_id FROM article_people) m ON m.article_id = a.id
                GROUP BY a.source_id ORDER BY collected DESC, a.source_id
            """)
            return [dict(row) for row in rows]

    def has_article(self, url: str, content_hash: str | None = None) -> bool:
        with self.session() as connection:
            if content_hash is None:
                row = connection.execute("SELECT 1 FROM articles WHERE url = ?", (url,)).fetchone()
            else:
                row = connection.execute(
                    "SELECT 1 FROM articles WHERE url = ? AND content_hash = ?",
                    (url, content_hash),
                ).fetchone()
        return row is not None

    def save_article_with_mentions(
        self, article: FetchedArticle, mentions: list[PersonMention], seen_at: date
    ) -> None:
        with self.session() as connection:
            article_id = self._upsert_article(connection, article)
            self._replace_article_mentions(connection, article_id, mentions, seen_at)

    def upsert_article(self, article: FetchedArticle) -> int:
        with self.session() as connection:
            return self._upsert_article(connection, article)

    def _upsert_article(self, connection: sqlite3.Connection, article: FetchedArticle) -> int:
        connection.execute(
            """
            INSERT INTO articles (
                source_id, url, title, published_at, published_at_source, fetched_at, body, content_hash, is_relevant, relevance_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                source_id=excluded.source_id,
                title=excluded.title,
                published_at=excluded.published_at,
                published_at_source=excluded.published_at_source,
                fetched_at=excluded.fetched_at,
                body=excluded.body,
                content_hash=excluded.content_hash,
                is_relevant=excluded.is_relevant,
                relevance_reason=excluded.relevance_reason
            """,
            (
                article.source_id,
                article.url,
                article.title,
                _iso(article.published_at),
                article.published_at_source,
                _iso(article.fetched_at),
                article.body,
                article.content_hash,
                int(article.is_relevant),
                article.relevance_reason,
            ),
        )
        row = connection.execute("SELECT id FROM articles WHERE url = ?", (article.url,)).fetchone()
        if row is None:
            raise RuntimeError(f"Failed to look up article id for {article.url}")
        return int(row["id"])

    def stored_article(self, url: str) -> StoredArticleMetadata | None:
        with self.session() as connection:
            row = connection.execute(
                """
                SELECT url, content_hash, published_at, published_at_source
                FROM articles
                WHERE url = ?
                """,
                (url,),
            ).fetchone()
        if row is None:
            return None
        return StoredArticleMetadata(
            url=str(row["url"]),
            content_hash=str(row["content_hash"]),
            published_at=_parse_datetime(row["published_at"]),
            published_at_source=str(row["published_at_source"] or "unknown"),
        )

    def update_article_story_date(
        self,
        url: str,
        published_at: datetime | None,
        published_at_source: str,
    ) -> None:
        with self.session() as connection:
            connection.execute(
                """
                UPDATE articles
                SET published_at = ?, published_at_source = ?
                WHERE url = ?
                """,
                (_iso(published_at), published_at_source, url),
            )

    def replace_article_mentions(self, article_id: int, mentions: list[PersonMention], seen_at: date) -> None:
        with self.session() as connection:
            self._replace_article_mentions(connection, article_id, mentions, seen_at)

    def _replace_article_mentions(
        self, connection: sqlite3.Connection, article_id: int, mentions: list[PersonMention], seen_at: date
    ) -> None:
        article_url_row = connection.execute(
            "SELECT url FROM articles WHERE id = ?",
            (article_id,),
        ).fetchone()
        if article_url_row is None:
            raise RuntimeError(f"Unknown article id {article_id}")
        article_url = str(article_url_row["url"])
        connection.execute(
            "UPDATE articles SET collection_date = ? WHERE id = ?", (seen_at.isoformat(), article_id)
        )
        connection.execute("DELETE FROM article_people WHERE article_id = ?", (article_id,))
        for mention in mentions:
            connection.execute(
                """
                INSERT INTO article_people (
                    article_id, article_url, seen_date, name, role_category, role_text, context, confidence, inclusion_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    article_id,
                    article_url,
                    seen_at.isoformat(),
                    mention.name,
                    mention.role_category,
                    mention.role_text,
                    mention.context,
                    mention.confidence,
                    mention.inclusion_note,
                ),
            )
            connection.execute(
                """
                INSERT INTO people (name, role_category, first_seen, last_seen)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name) DO NOTHING
                """,
                (mention.name, mention.role_category, seen_at.isoformat(), seen_at.isoformat()),
            )
            existing = connection.execute(
                "SELECT role_category FROM people WHERE name = ?",
                (mention.name,),
            ).fetchone()
            if existing is None:
                continue
            preferred_role = _preferred_role(existing["role_category"], mention.role_category)
            connection.execute(
                """
                UPDATE people
                SET role_category = ?, first_seen = MIN(first_seen, ?), last_seen = MAX(last_seen, ?)
                WHERE name = ?
                """,
                (
                    preferred_role,
                    seen_at.isoformat(),
                    seen_at.isoformat(),
                    mention.name,
                ),
            )

    def mentions_for_date(self, run_date: date) -> list[PersonMention]:
        with self.session() as connection:
            rows = connection.execute(
                """
                SELECT article_url, name, role_category, role_text, context, confidence, inclusion_note
                FROM article_people
                WHERE seen_date = ?
                ORDER BY name
                """,
                (run_date.isoformat(),),
            ).fetchall()
        return [PersonMention(**dict(row)) for row in rows]

    def weekly_mentions(self, week_start: date, week_end: date) -> list[sqlite3.Row]:
        with self.session() as connection:
            return connection.execute(
                """
                SELECT article_url, name
                FROM article_people
                WHERE seen_date BETWEEN ? AND ?
                ORDER BY article_url, name
                """,
                (week_start.isoformat(), week_end.isoformat()),
            ).fetchall()

    def mentions_through_date(self, run_date: date) -> list[sqlite3.Row]:
        with self.session() as connection:
            return connection.execute(
                """
                SELECT article_url, name
                FROM article_people
                WHERE seen_date <= ?
                ORDER BY article_url, name
                """,
                (run_date.isoformat(),),
            ).fetchall()

    def network_evidence_through_date(self, run_date: date) -> list[sqlite3.Row]:
        with self.session() as connection:
            return connection.execute(
                """
                SELECT ap.article_url,
                       ap.name,
                       COALESCE(p.role_category, ap.role_category) AS role_category,
                       ap.seen_date,
                       COALESCE(a.source_id, 'unknown') AS source_id,
                       COALESCE(a.title, '') AS title
                FROM article_people ap
                LEFT JOIN people p ON p.name = ap.name
                LEFT JOIN articles a ON a.id = ap.article_id
                WHERE ap.seen_date <= ?
                ORDER BY ap.article_url, lower(ap.name), ap.name
                """,
                (run_date.isoformat(),),
            ).fetchall()

    def replace_weekly_connections(self, week_start: date, connections: list[WeeklyConnection]) -> None:
        with self.session() as connection:
            connection.execute(
                "DELETE FROM weekly_connections WHERE week_start = ?",
                (week_start.isoformat(),),
            )
            for connection_row in connections:
                connection.execute(
                    """
                    INSERT INTO weekly_connections (
                        week_start, left_name, right_name, connection_type, supporting_article_count, shared_context
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        week_start.isoformat(),
                        connection_row.left_name,
                        connection_row.right_name,
                        connection_row.connection_type,
                        connection_row.supporting_article_count,
                        connection_row.shared_context,
                    ),
                )

    def replace_connection_snapshot(self, snapshot_date: date, connections: list[WeeklyConnection]) -> None:
        with self.session() as connection:
            connection.execute(
                "DELETE FROM connection_snapshots WHERE snapshot_date = ?",
                (snapshot_date.isoformat(),),
            )
            for connection_row in connections:
                connection.execute(
                    """
                    INSERT INTO connection_snapshots (
                        snapshot_date, left_name, right_name, connection_type, supporting_article_count, shared_context
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot_date.isoformat(),
                        connection_row.left_name,
                        connection_row.right_name,
                        connection_row.connection_type,
                        connection_row.supporting_article_count,
                        connection_row.shared_context,
                    ),
                )

    def relevant_articles_for_date(self, run_date: date) -> list[FetchedArticle]:
        with self.session() as connection:
            rows = connection.execute(
                """
                SELECT source_id, url, title, published_at, fetched_at, body, content_hash, is_relevant, relevance_reason
                       , published_at_source
                FROM articles
                WHERE DATE(fetched_at) = ? AND is_relevant = 1
                ORDER BY title
                """,
                (run_date.isoformat(),),
            ).fetchall()
        return self._rows_to_articles(rows)

    def relevant_articles_for_seen_date(self, run_date: date) -> list[FetchedArticle]:
        with self.session() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT a.source_id, a.url, a.title, a.published_at, a.published_at_source,
                       a.fetched_at, a.body, a.content_hash, a.is_relevant, a.relevance_reason
                FROM articles a
                LEFT JOIN article_people ap ON ap.article_id = a.id
                WHERE COALESCE(a.collection_date, ap.seen_date, substr(a.fetched_at, 1, 10)) = ?
                  AND a.is_relevant = 1
                ORDER BY COALESCE(a.published_at, a.fetched_at) DESC, a.title
                """,
                (run_date.isoformat(),),
            ).fetchall()
        return self._rows_to_articles(rows)

    def relevant_articles_published_between(self, start_date: date, end_date: date) -> list[FetchedArticle]:
        with self.session() as connection:
            rows = connection.execute(
                """
                SELECT source_id, url, title, published_at, published_at_source, fetched_at, body, content_hash, is_relevant, relevance_reason
                FROM articles
                WHERE is_relevant = 1
                  AND published_at IS NOT NULL
                  AND DATE(published_at) BETWEEN ? AND ?
                ORDER BY published_at DESC, title
                """,
                (start_date.isoformat(), end_date.isoformat()),
            ).fetchall()
        return self._rows_to_articles(rows)

    def _rows_to_articles(self, rows) -> list[FetchedArticle]:
        return [
            FetchedArticle(
                source_id=row["source_id"],
                url=row["url"],
                title=row["title"],
                published_at=_parse_datetime(row["published_at"]),
                published_at_source=str(row["published_at_source"] or "unknown"),
                fetched_at=_parse_datetime(row["fetched_at"]) or datetime.utcnow(),
                body=row["body"],
                content_hash=row["content_hash"],
                is_relevant=bool(row["is_relevant"]),
                relevance_reason=row["relevance_reason"],
            )
            for row in rows
        ]

    def mentions_for_article_urls(self, article_urls: list[str]) -> list[PersonMention]:
        if not article_urls:
            return []
        placeholders = ", ".join("?" for _ in article_urls)
        with self.session() as connection:
            rows = connection.execute(
                f"""
                SELECT article_url, name, role_category, role_text, context, confidence, inclusion_note
                FROM article_people
                WHERE article_url IN ({placeholders})
                ORDER BY name, article_url
                """,
                article_urls,
            ).fetchall()
        return [PersonMention(**dict(row)) for row in rows]

    def cumulative_people_summary(self) -> list[SummaryPoint]:
        with self.session() as connection:
            rows = connection.execute(
                """
                SELECT first_seen, role_category, COUNT(*) AS discovered_count
                FROM people
                GROUP BY first_seen, role_category
                ORDER BY first_seen, role_category
                """
            ).fetchall()
        by_date: dict[date, dict[str, int]] = {}
        for row in rows:
            run_date = date.fromisoformat(row["first_seen"])
            role_category = str(row["role_category"])
            count = int(row["discovered_count"])
            by_date.setdefault(run_date, {})[role_category] = count

        cumulative: dict[str, int] = {}
        points: list[SummaryPoint] = []
        for run_date in sorted(by_date):
            for role_category, count in by_date[run_date].items():
                cumulative[role_category] = cumulative.get(role_category, 0) + count
            points.append(
                SummaryPoint(
                    run_date=run_date,
                    counts_by_role=dict(sorted(cumulative.items())),
                    total=sum(cumulative.values()),
                )
            )
        return points

    def _ensure_column(
        self,
        connection: sqlite3.Connection,
        table_name: str,
        column_name: str,
        definition: str,
    ) -> None:
        existing = {
            str(row["name"])
            for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()
        }
        if column_name in existing:
            return
        connection.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


ROLE_PRIORITY = {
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


def _preferred_role(current_role: str, new_role: str) -> str:
    current_priority = ROLE_PRIORITY.get(current_role, 0)
    new_priority = ROLE_PRIORITY.get(new_role, 0)
    if new_priority >= current_priority:
        return new_role
    return current_role
