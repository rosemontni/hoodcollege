# Hood College Signal Atlas

Hood College Signal Atlas is a Python pipeline for **Hood College in Frederick, Maryland**. It collects official source coverage, filters for Hood-specific relevance, extracts plausible person mentions, stores article-level evidence in SQLite, and writes markdown discovery outputs.

The project is designed around four repeatable jobs:

1. collect Hood College coverage from trusted sources
2. extract people and preserve evidence from each article
3. write a daily discovery summary in markdown
4. derive weekly co-mention connections from stored evidence

The current codebase already includes:

- a runnable CLI
- source readers for paginated `hood.edu/news`, paginated `hood.edu/discover/stories`, RSS/Atom feeds, selected Frederick-area media feeds, and Reddit search feeds
- SQLite storage
- conservative Hood-specific disambiguation
- a heuristic people extractor designed for easy replacement later
- markdown daily and weekly output writers
- narrated social-network-analysis reports over the cumulative co-mention graph
- unit tests for key first-slice behavior

## Why This Shape

This project is modeled after lessons learned in the `network` reference repo:

- start with clean official sources before adding broader media
- prefer traceable evidence over aggressive extraction
- store lower-confidence findings only when they remain inspectable
- delay connection analysis until person quality is good enough
- make reprocessing part of the design from the beginning

## Scope Guardrail

This repository is only about **Hood College at 401 Rosemont Ave., Frederick, MD 21701**, including its official academic, student-life, and athletics presence.

It must explicitly avoid false matches from similarly named institutions, places, organizations, or people.

## Outputs

- article records with normalized body text and relevance decisions
- best-effort inferred story dates, along with the source of each date inference
- article-scoped person mention records
- official faculty/staff directory records from `hood.edu/academics/faculty`, retained with active status and last-seen dates
- daily markdown discovery stories
- weekly markdown cumulative connection reports
- narrated social network analysis markdown and JSON, including strongest bonds, role leaders, faculty visibility, bridge people, role mixing, emerging people, and connected communities
- monthly reports with linked features or selected news excerpts and a dated timeline
- cumulative summary table, discovery-growth graph, top-25 connection network graph, and a draggable HTML network view
- a local SQLite database that preserves article-level evidence

## Exploring the atlas

Run `python -m hood_pipeline build-pages` and open `_site/index.html`. The layout adjusts to the available width. Select a role in the legend to highlight matching people, or select a name in the network or ranking to see every co-mention and its shared article count. Press Escape to return. The overview shows up to 25 people. An isolated circle can have connections outside that group.

Colors follow the stored role classifications, which can be imperfect. Gray indicates an unclassified person. The discovery total includes historical discoveries, while the network reflects the current article evidence.

## News and community sources

[Browse relevant articles](https://rosemontni.github.io/hoodcollege/articles.html) by headline, publication year or publisher. The archive links to the original articles. Source counts reflect the publisher feed credited for each URL. Repeated RSS entries share a single record.

Alongside Hood News and Stories, the collector checks 20 team feeds, general athletics, The Blue and Grey, Frederick Pulse, DC News Now, Radio Free Hub City, Frederick Chamber Insights, and the city and county announcement feeds. See the [source strategy](docs/source-strategy.md) for selection criteria, gaps and further venues.

## Archive coverage

Each daily run checks the first 12 listing pages of Hood News and Stories, plus one older page per section. The collector skips previously stored archive URLs. After the last page it returns to the start of the archive. Failed archive article downloads or extractions hold that page for up to three attempts before moving on. A failed listing request leaves its cursor unchanged.

Use `python -m hood_pipeline daily-run --archive-only` to process one additional batch without refreshing current feeds. This updates the database and reports. Keep `data/summary/coverage.json` with its database to retain progress. The file records cumulative source counts and failed readers for the latest run. Daily discoveries include relevant articles even if no person was extracted. The optional SQLite `articles.collection_date` column records the run date for this purpose. Older rows fall back to mention or fetch dates.

Run `python -m hood_pipeline sitemap-audit` to compare stored URLs with the official news and stories in the Hood sitemap. The audit writes `data/summary/sitemap-audit.json`. It makes no article changes.

## Quick Start

```powershell
python -m pip install -r requirements.txt -e .
python -m hood_pipeline init-db
python -m hood_pipeline daily-run
python -m hood_pipeline weekly-run
python -m hood_pipeline social-network-run
python -m hood_pipeline monthly-run --date 2026-05-01
python -m hood_pipeline import-faculty-staff
python -m hood_pipeline build-pages
```

The default source configuration lives in `sources/hood_sources.json`.

## CLI

```powershell
python -m hood_pipeline init-db
python -m hood_pipeline daily-run --date 2026-03-20
python -m hood_pipeline weekly-run --date 2026-03-20
python -m hood_pipeline social-network-run --date 2026-03-20
python -m hood_pipeline monthly-run --date 2026-05-01
python -m hood_pipeline import-faculty-staff --date 2026-04-29
python -m hood_pipeline build-pages --output-dir _site
```

Supported commands:

- `init-db`: create the SQLite schema
- `daily-run`: fetch sources, ingest articles, extract people, and write the daily discovery
- `weekly-run`: build a cumulative co-mention network snapshot and write the weekly report
- `social-network-run`: build the cumulative social network analysis report from stored evidence
- `monthly-run` builds the previous calendar month from story dates. An edited feature in `src/hood_pipeline/infrastructure/writing/editions/YYYY-MM.md` is used only if all its source URLs occur in that month. Otherwise the report selects up to six stories and quotes source sentences.
  The optional 100.6 MiB SmolLM2-135M-Instruct Q4_K_M model uses two CPU threads to select supporting sentences by letter. Without the model, the strongest matching sentence or a linked headline still appears. To enable local selection, install `llama-cpp-python==0.3.19` and set `HOOD_MONTHLY_MODEL` to the GGUF path.

- `import-faculty-staff`: import the official paginated Hood faculty directory into SQLite, mark current entries active, retain prior entries, and write a markdown directory report
- `build-pages`: build a static GitHub Pages site from the generated summary artifacts

Each article and its mentions are saved in one transaction. If extraction fails, the daily run skips that update and keeps the previous evidence. The pipeline retries the changed content the next time it fetches that URL. A successful extraction with zero names clears the article's previous mentions.

Backdated runs preserve the earliest and latest discovery dates for each person. The social network report counts recent activity over 30 calendar days, including the run date and the preceding 29 days.

The daily run also refreshes:

- `data/summary/discovery-summary.md`
- `data/summary/discovery-growth.svg`
- `data/summary/connection-network.svg`
- `data/summary/connection-network.html`
- `data/summary/social-network-analysis.md`
- `data/summary/social-network-analysis.json`

On the first day of each month, `daily-run` also publishes:

- `data/monthly/YYYY-MM.md`

The Pages build writes a publishable static site to `_site/` by default, wrapping the interactive network, social network analysis report, discovery graph, cumulative discovery table, and latest monthly story into one browser-friendly landing page.

## CI/CD

GitHub Actions workflows now live in `.github/workflows/`:

- `ci.yml`: runs the unit test suite on pushes to `main` and on pull requests
- `daily-pipeline.yml`: runs the daily Hood pipeline on a schedule and commits generated `data/` outputs back to `main`
- `weekly-pipeline.yml`: runs the weekly connections report on a schedule and commits generated `data/` outputs back to `main`
- `pages.yml`: builds and deploys the GitHub Pages site from the current summary artifacts on `main`

The Pages workflow runs after normal pushes to relevant code, docs, and generated summary paths. It also runs after successful scheduled daily or weekly pipeline runs, so GitHub Pages is refreshed from the latest committed `data/summary/` and `data/monthly/` artifacts even when the update was produced by GitHub Actions.

Current schedules:

- daily pipeline: `13:05 UTC` every day
- weekly connections: `13:35 UTC` every Sunday

In `America/New_York`, those map to:

- daily pipeline: `9:05 AM EDT` or `8:05 AM EST`
- weekly connections: `9:35 AM EDT` or `8:35 AM EST`

## Runtime Paths

By default the pipeline writes to:

- `data/hood_people.db`
- `data/discoveries/YYYY-MM-DD.md`
- `data/connections/YYYY-MM-DD.md`
- `data/directory/faculty-staff-directory.md`
- `data/monthly/YYYY-MM.md`
- `data/summary/social-network-analysis.md`
- `data/summary/social-network-analysis.json`

These can be overridden with environment variables:

- `HOOD_PIPELINE_DATA_DIR`
- `HOOD_PIPELINE_DATABASE_PATH`
- `HOOD_PIPELINE_DISCOVERIES_DIR`
- `HOOD_PIPELINE_CONNECTIONS_DIR`
- `HOOD_PIPELINE_DIRECTORY_DIR`
- `HOOD_PIPELINE_MONTHLY_REPORTS_DIR`
- `HOOD_PIPELINE_SUMMARY_DIR`
- `HOOD_PIPELINE_SOURCES_PATH`
- `HOOD_PIPELINE_USER_AGENT`
- `HOOD_PIPELINE_REQUEST_TIMEOUT`

## Repository Layout

- `src/hood_pipeline/`: application, domain, ports, and infrastructure code
- `tests/`: unit tests for the first implementation slice
- `sources/`: source configuration
- `research/`: source notes and collection research
- `docs/`: planning and architecture documents

## Documentation

- [docs/getting-started.md](docs/getting-started.md)
- [docs/operations.md](docs/operations.md)
- [docs/project-plan.md](docs/project-plan.md)
- [docs/source-strategy.md](docs/source-strategy.md)
- [docs/data-model.md](docs/data-model.md)
- [docs/architecture.md](docs/architecture.md)

## Repository Metadata

- [CONTRIBUTING.md](CONTRIBUTING.md)
- [SECURITY.md](SECURITY.md)
- [CODEOWNERS](CODEOWNERS)

## Current Status

The scheduled pipeline builds the public article archive, dashboards and narrative reports.

Current limitations:

- extraction is still heuristic and intentionally conservative
- person canonicalization is still basic
- weekly connections are currently co-mention based, not richer relationship inference
- social network metrics are public co-mention and visibility measures, not claims about private relationships or influence
- GitHub Actions automation is implemented, but the scheduled data outputs still depend on the current heuristic extractor quality
- the GitHub Pages site is only as fresh as the latest committed `data/summary/` artifacts

## Recurring role review

Run `python -m hood_pipeline.role_review` to preview unresolved names. The daily GitHub Actions job runs `python -m hood_pipeline.role_review --apply --refresh-directory` after collection. It checks exact names against the public Hood directory, stored profile headlines and article text. Directory lookups fall back to dated local records. Only people still marked `person` are eligible. Original article mentions are preserved.

The rules interpret class years relative to the article date. An earlier student profile can be followed by a later alumni profile. Ambiguous cases remain open. Individual historical decisions in `src/hood_pipeline/infrastructure/extraction/reviewed_roles.json` require a matching article URL and name in its text. Role labels describe reported affiliations and do not verify current employment or graduation.

The command records decisions in SQLite, writes `data/summary/role-review.json`, and rebuilds the network when roles change. Pages renders the audit at `roles.html`. The daily workflow also supports manual runs.

### Daily name review

The extractor uses approved source URLs and full-name patterns in
`src/hood_pipeline/infrastructure/extraction/identities.json` to restore names
and count each person once per article. Similar spellings alone never trigger a merge.
The daily role review also scans the people registry and article contexts for possible
duplicates, incomplete names and conflicting class years. Review the evidence on
[Name review](https://rosemontni.github.io/hoodcollege/identities.html)
or in `data/summary/identity-review.json`. Record confirmed separate pairs in
`distinct` and remove resolved entries from `pending`. New alias rules apply at
extraction time. Existing records and historical links need a separate migration.

### Google News and the network

The daily workflow runs `python -m hood_pipeline.news_search`, then
`python -m hood_pipeline.news_import` before building reports. The importer
uses Playwright with the runner's Chrome to follow Google News links. It checks
up to 24 results per run, newest untried stories first within each headline
group. It retries browser errors up to three attempts and skips access gates,
short previews, unrelated matches, duplicate URLs and duplicate article text.
The status of each result is saved in `data/summary/news-search.json`.

Only visible publisher paragraphs are used for extraction. The repository stores
the publisher URL, headline, date, content hash and name evidence without the
article body. A co-mention means two people appear in the same article. It does
not imply that they know each other.
