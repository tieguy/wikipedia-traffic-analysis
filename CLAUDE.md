# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Last verified: 2026-05-12

## Project Overview

Research on Wikipedia pageview trends 2016–present, testing the hypothesis that LLMs are substituting for Wikipedia reference lookups. Two self-contained subprojects share a common shape (sync Wikimedia API fetchers, SQLite + WAL, per-subproject DB) but answer different questions:

- `analysis/career-cliff/` — English-only, ~4k career articles, 2016–Q1 2026. Blog-published. Owns `history.db` (gitignored).
- `analysis/vital-articles/` — Cross-language, 5k Level-5 Vital Articles, 12 wikis, with controls for freshness/quality/topic. Owns `vital.db` (gitignored).

Both subprojects are read-only against any external data sources. There is no shared central database. `analysis/vital-articles/` imports `pageviews_api.py` from `analysis/career-cliff/` (shared HTTP + response helpers).

This repo was split out from `wikipedia-career-images` on 2026-05-12. The Flask app + Openverse review tool stay in that repo; only the analysis code (plus its design/implementation docs) moved here. Git history for the analysis paths was preserved via `git filter-repo`.

## Core conventions

**Sync HTTP, never concurrent async to Wikimedia.** A previous async fetcher with 50-way concurrency triggered rate-limit storms (1,752 false-positive `missing` rows from 429 storms). All fetchers in this repo are sequential per process with a default 0.1s inter-request delay. For large fanouts, parallelize at the *process* level across different language projects — different project subdomains are different rate-limit buckets at WMF, so multiple per-language processes are safe even though concurrency within one process is not.

**SQLite WAL mode required for vital-articles.** Multiple background fetchers write to `vital.db` concurrently (pageviews, freshness, revisions, quality, XTools all hit different tables). `vital_db.py` sets `PRAGMA journal_mode=WAL` and `timeout=30.0` on every connection. career-cliff is single-process so doesn't strictly need WAL, but it's harmless.

**Apples-to-apples filtering when comparing windows.** When the question is "how much did X decline from baseline window A to recent window B", filter to articles with full coverage in *both* windows. Don't fudge by including partial-data rows.

**Commit directly to main.** This repo (like its parent) doesn't use feature branches for routine analysis work.

## Setup

```bash
uv sync --extra dev --extra analysis
```

`requests` is the only runtime dependency. The `analysis` extra adds `matplotlib` (charts) and `statsmodels` (LOESS smoothing in career-cliff's `blog_charts.py`). `multivariate_cross_lang.py` implements OLS directly on numpy + scipy (statsmodels' formula API is incompatible with the installed scipy version).

## Career Cliff Pageview Analysis (`analysis/career-cliff/`)

Single-language English monthly pageviews for ~4,000 Wikipedia career articles, 2016-01 → 2026-03. Reads career list from `analysis/career-cliff/careers_seed.csv` (4,114 rows of `wikidata_id, wikipedia_url`, exported from the parent repo's `careers.db` at split time on 2026-05-12 — this is now the canonical input); writes to its own `analysis/career-cliff/history.db` (gitignored). The subproject's `output/` directory is mostly gitignored except for the publishable `blog_post.md` and `charts/*.png` artifacts. Tests live in `tests/test_historical_*.py` (name retained from when the subproject was called `historical-decline`).

Pipeline (run in order):

```bash
uv run python analysis/career-cliff/init_db.py              # Create history.db from schema.sql
uv run python analysis/career-cliff/fetch_history.py fetch  # Sync-fetch monthly pageviews 2016-01 → 2026-03, resumable
uv run python analysis/career-cliff/compute_rankings.py     # Compute annual ranks + ever-top set
uv run python analysis/career-cliff/report.py               # Print decline summary + CSV
uv run --extra analysis python analysis/career-cliff/blog_charts.py  # Render blog PNGs
```

**Data layout**: `monthly_views` stores per-month rows for the full fetch range; `annual_totals` is a derived rollup for complete years only (missing a year just means that year wasn't complete in the fetch window, e.g., 2026). `ever_top` is the union of articles that ranked top-50 in any year.

**Modules**: `pageviews_api.py` (URL + response helpers; also imported by vital-articles), `history_db.py` (connection + write helpers), `rankings.py` (rank/ever-top logic), `report.py` (per-month-normalized decline analysis), `blog_charts.py` (matplotlib PNGs). `schema.sql` + `init_db.py` initialize the DB; `fetch_history.py` does the fetching; `compute_rankings.py` is the ranking CLI.

Design doc: `docs/design-plans/2026-04-18-historical-pageview-analysis.md`. Implementation plan: `docs/implementation-plans/2026-04-18-historical-pageview-analysis/`. Blog draft: `analysis/career-cliff/output/blog_post.md`. (Design/implementation-plan filenames retained for history; the subproject directory was renamed from `historical-decline` to `career-cliff` on 2026-04-18 to match the published blog post slug.)

## Vital Articles Cross-Language Analysis (`analysis/vital-articles/`)

Self-contained cross-language pageview-trend analysis using Wikipedia's [Level-5 Vital Articles](https://en.wikipedia.org/wiki/Wikipedia:Vital_articles/Level/5) as a topic-stratified sampling frame. 5,000 articles sampled with stratification across 11 editorial buckets. Broader in scope than career-cliff (which was just careers); intended to test how much of Wikipedia's traffic change is topic-specific vs wiki-wide.

**Hypothesis being tested**: LLMs (especially ChatGPT) are substituting for Wikipedia reference lookups. If true, the decline should be steeper in markets with high LLM penetration and in reference-like content, and weaker in markets where ChatGPT is blocked (zh, fa, ru).

Pipeline (run in order, per-language fetchers are resumable):

```bash
uv run python analysis/vital-articles/init_db.py                         # Create vital.db
uv run python analysis/vital-articles/fetch_vital_list.py                # Pull on-wiki JSON (Vital Articles topic assignment)
uv run python analysis/vital-articles/sample.py                          # Stratified 5k sample (seed pinned)
uv run python analysis/vital-articles/fetch_pageviews.py fetch           # en pageviews (title-keyed, sync)
uv run python analysis/vital-articles/fetch_qids.py                      # Resolve titles → Wikidata QIDs via SPARQL
uv run python analysis/vital-articles/fetch_sitelinks.py                 # Per-QID sitelinks across all wikis
uv run python analysis/vital-articles/coverage_report.py                 # Which languages clear the 80% coverage bar
uv run python analysis/vital-articles/fetch_cross_lang_pageviews.py fetch --all-viable   # Non-en pageviews (qid-keyed)
uv run python analysis/vital-articles/fetch_freshness.py --all-viable    # Current revision timestamp per (QID, language)
uv run python analysis/vital-articles/fetch_revisions.py --all-viable    # Last 50 revisions per (QID, language); feeds last_substantive_edit view
uv run python analysis/vital-articles/fetch_quality_agnostic.py --all-viable  # Lift Wing language-agnostic articlequality
uv run python analysis/vital-articles/fetch_xtools.py --all-viable       # XTools articleinfo (revs, editors, watchers, etc.)
uv run python analysis/vital-articles/report.py                          # Per-bucket decline report (en only)
uv run --extra analysis --extra dev python analysis/vital-articles/cross_lang_charts.py  # Render all cross-language PNGs (incl. chart 09, Jan-2021 non-embargo)
uv run --extra analysis --extra dev python analysis/vital-articles/topic_by_language_heatmap.py  # Chart 08 + topic_by_language.txt
uv run --extra analysis --extra dev python analysis/vital-articles/freshness_by_decile.py      # Charts 10/11/12 (accepts --source {substantive,any_edit})
uv run --extra analysis --extra dev python analysis/vital-articles/multivariate_cross_lang.py  # Per-language + pooled OLS (--freshness-source {substantive,any_edit}, default substantive)
```

`fetch_revisions.py` is constrained to one title per request (MW API only allows `rvlimit>1` with a single title) and takes ~3.5 hours across all 12 languages / ~60k calls.

**Viable-language set (12)** — those clearing the 80% sitelink-coverage bar for a 5k en-sample article set: **en, es, fr, de, zh, ru, it, ar, pt, fa, ja, uk**. 19 additional wikis are in a 50–80% "partial" tier (pl, ko, nl, sv, etc.) but were not fetched in the v1 pass. Embargo/confound markets for LLM-penetration analyses: **zh, ru, fa, uk** (excluded from chart 09 and the topic-by-language heatmap).

**MW `bot` flag on historical revisions is unreliable** — named bots like Citation bot, AnomieBOT, OAbot return `bot=0` in the API response. `last_substantive_edit` falls back to username-pattern matching (`LOWER(user) NOT LIKE '%bot%'`) alongside the stored `is_bot` flag. Keep this workaround in mind for any future fetcher that reads revision metadata.

**Schema (vital.db)** — core tables:

- `articles`, `article_topics` — on-wiki Vital Articles list and topic→article mapping
- `samples` — stratified 5k sample of Level-5 articles, with `wikidata_id` column populated by `fetch_qids.py`
- `monthly_views` — en-only, title-keyed (parallel to career-cliff's table)
- `cross_lang_monthly_views` — non-en, (qid, language) keyed
- `sitelinks` — (qid, language, foreign_title) mapping from Wikidata
- `article_freshness`, `article_quality_score`, `article_stats` — all keyed on (qid, language)
- `article_revisions` — per-revision metadata (up to 50 latest revs per (qid, language)): `is_minor`, `is_bot`, `tags`, `comment`, `user`, `size`. Populated by `fetch_revisions.py`; fetch status tracked in `article_revisions_fetch_log`.
- `last_substantive_edit` (view) — most recent non-bot, non-minor, non-reverted edit timestamp per (qid, language). Used as the freshness proxy of record; `article_freshness.rev_timestamp` (which includes bot/minor/revert edits) is kept for comparison via the `any_edit` flag.
- `article_quality` (en-only, class-probability per en.wiki-articlequality model) and `article_quality_xlang` (per-language class model, partial — superseded by `article_quality_score` which uses Lift Wing's language-agnostic model)

**Two quality-model layers exist** because Lift Wing has two families:

1. Per-language `{lang}wiki-articlequality` models return Stub..FA class probabilities, but only exist for 6 wikis (en/fr/pt/ru/uk/fa on our viable set). Stored in `article_quality` (en) and `article_quality_xlang` (partial).
2. Language-agnostic `articlequality` model returns a 0–1 scalar, works for every WMF wiki. Stored in `article_quality_score`. **This is the primary quality variable for cross-language regressions** since it's comparable across all 12 languages.

**Modules**: `pageviews_api.py` (shared from career-cliff, `extract_monthly_views` shared), `vital_db.py` (connection + migration), `report.py` (en-only per-bucket decline table), `cross_lang_charts.py` (all PNGs for en + cross-lang views; `chart_trajectories_pegged` takes optional `xlim_start_ym` to crop the x-axis and suppress off-screen baseline shading), `topic_by_language_heatmap.py` (chart 08 view-weighted heatmap, excludes embargo/confound markets), `freshness_by_decile.py` (charts 10/11/12 with `--source {substantive,any_edit}` flag), `multivariate_cross_lang.py` (per-language + pooled OLS with language fixed effects; `--freshness-source {substantive,any_edit}` flag, default `substantive` → queries `last_substantive_edit`).

**Output directory** `analysis/vital-articles/output/` is mostly gitignored. Current `.gitignore` whitelist: `charts/*.png`, `representative_articles.txt`, `multivariate_regression.txt`, `blog_post.md`. `FINDINGS.md`, `NEXT_STEPS.md`, `blog_post_2.md`, `topic_by_language.txt`, and `multivariate_regression_substantive.txt` also live under this tree but are not yet whitelisted — add entries if/when they become publishable. Per-article CSVs and intermediate outputs stay local.

**Status snapshot (2026-04-22)**: Full data pipeline complete for all 12 languages. See `analysis/vital-articles/FINDINGS.md` for the current-state summary including key numbers, regression results, and open questions. Near-term next steps are tracked in `analysis/vital-articles/NEXT_STEPS.md`.

## Tests

```bash
uv run pytest tests/
```

The tests cover `analysis/career-cliff/` (pageviews API, history_db, fetch logic, rankings, report). `tests/conftest.py` puts `analysis/career-cliff/` on `sys.path` so test modules can `import pageviews_api`, `import history_db`, etc. directly.

There are no tests yet for `analysis/vital-articles/`; the subproject is research code where the verification is "do the charts and regressions reproduce." Worth adding if/when any of those modules get refactored.

## References

- Monperrus, "Wikipedia is in decline" (2024) — overall traffic trend
- [Wikimedia User-Agent policy](https://meta.wikimedia.org/wiki/User-Agent_policy) — required for all API requests
- [Pageviews REST API docs](https://wikimedia.org/api/rest_v1/) — `per-article` endpoint is the workhorse
