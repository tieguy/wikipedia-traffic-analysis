# wikipedia-traffic-analysis

Code and data pipelines used to generate two posts on Wikipedia pageview trends, 2016–present:

- [Career articles on Wikipedia: some scary numbers](https://lu.is/2026/04/wikipedia-career-cliff/) — `analysis/career-cliff/`
- [Wikipedia decline, by topic](https://lu.is/2026/04/wikipedia-decline-by-topic/) — `analysis/vital-articles/`

Companion to Monperrus's [wikipedia-decline-llm](https://github.com/monperrus/wikipedia-decline-llm). The hypothesis under test in both subprojects: LLMs (especially ChatGPT) are substituting for Wikipedia reference lookups, so per-market and per-topic pageview trends should differ in ways that line up with LLM availability.

| Subproject | What it does | Status |
| --- | --- | --- |
| `analysis/career-cliff/` | 2016 → Q1 2026 monthly pageviews for ~4,000 English Wikipedia articles about careers. | Complete |
| `analysis/vital-articles/` | Cross-language pageview trends across 12 wikis for a 5,000-article stratified sample of Wikipedia's [Level-5 Vital Articles](https://en.wikipedia.org/wiki/Wikipedia:Vital_articles/Level/5), with controls for freshness, quality, and topic. | Active |

Split out from [wikipedia-career-images](https://github.com/tieguy/career-images) on 2026-05-12; the Flask app and Openverse review tool stayed in that repo.

## Setup

Requires [`uv`](https://github.com/astral-sh/uv) and Python 3.12+.

```bash
uv sync --extra dev --extra analysis
uv run pytest tests/
```

`requests` is the only runtime dependency. The `analysis` extra adds `matplotlib` (charts) and `statsmodels` (LOESS smoothing). The `dev` extra adds pytest.

### User-Agent (required to run any fetcher)

Wikimedia's [User-Agent policy](https://meta.wikimedia.org/wiki/User-Agent_policy) requires a contactable identifier on every API request. Set it as an env var before running the fetchers — they will fail fast if it's unset rather than send anonymous (or someone else's) traffic to WMF:

```bash
export WIKIPEDIA_USER_AGENT="wikipedia-traffic-analysis/0.1 (User:YourWikiHandle; mailto:you@example.com)"
```

A working UA must include a way to contact you (en.wiki user page, GitHub URL, or email). The reports/charts/regressions don't need this — only the fetchers that hit Wikimedia APIs.

## Career Cliff pipeline (English, ~4k career articles)

Run in order from the repo root. `fetch_history.py` is resumable.

```bash
uv run python analysis/career-cliff/init_db.py
uv run python analysis/career-cliff/fetch_history.py fetch
uv run python analysis/career-cliff/compute_rankings.py
uv run python analysis/career-cliff/report.py
uv run --extra analysis python analysis/career-cliff/blog_charts.py
```

Full fetch is ~50 minutes (4k articles × monthly pageviews 2016→present, one request at a time by design). Writes to `analysis/career-cliff/history.db` (gitignored). Outputs land in `analysis/career-cliff/output/`.

Article list is seeded from `analysis/career-cliff/careers_seed.csv` (checked in, 4,114 rows of `wikidata_id, wikipedia_url`).

## Vital Articles pipeline (12 wikis, 5k Level-5 articles)

Run in order. Per-language fetchers are resumable.

```bash
uv run python analysis/vital-articles/init_db.py
uv run python analysis/vital-articles/fetch_vital_list.py
uv run python analysis/vital-articles/sample.py
uv run python analysis/vital-articles/fetch_pageviews.py fetch
uv run python analysis/vital-articles/fetch_qids.py
uv run python analysis/vital-articles/fetch_sitelinks.py
uv run python analysis/vital-articles/coverage_report.py
uv run python analysis/vital-articles/fetch_cross_lang_pageviews.py fetch --all-viable
uv run python analysis/vital-articles/fetch_freshness.py --all-viable
uv run python analysis/vital-articles/fetch_revisions.py --all-viable
uv run python analysis/vital-articles/fetch_quality_agnostic.py --all-viable
uv run python analysis/vital-articles/fetch_xtools.py --all-viable
```

Total fetch is ~6 hours end-to-end. `fetch_revisions.py` is the bottleneck: ~3.5 hours alone, because the MediaWiki API only allows `rvlimit>1` for single-title requests. Writes to `analysis/vital-articles/vital.db` (gitignored).

The 12 viable languages (≥80% sitelink coverage on the 5k en sample) are en, es, fr, de, zh, ru, it, ar, pt, fa, ja, uk. For LLM-substitution analyses, zh/ru/fa/uk are flagged as embargo/confound markets.

Then run reports and charts:

```bash
uv run python analysis/vital-articles/report.py
uv run --extra analysis --extra dev python analysis/vital-articles/cross_lang_charts.py
uv run --extra analysis --extra dev python analysis/vital-articles/topic_by_language_heatmap.py
uv run --extra analysis --extra dev python analysis/vital-articles/freshness_by_decile.py
uv run --extra analysis --extra dev python analysis/vital-articles/multivariate_cross_lang.py
```

Findings, regression tables, and open questions: `analysis/vital-articles/FINDINGS.md`. Near-term to-dos: `analysis/vital-articles/NEXT_STEPS.md`.

## Conventions

- **Sync HTTP only.** All fetchers are sequential per process with a small inter-request delay. Don't parallelize within a single language Wikipedia — a previous async fetcher with 50-way concurrency triggered rate-limit storms (1,752 false-positive missing rows). Different language wikis are different rate-limit buckets at WMF, so multiple processes across different languages is safe.
- **SQLite WAL** for `vital.db` so multiple background fetchers can write concurrently. `vital_db.py` sets `journal_mode=WAL` on every connection.
- **Apples-to-apples filtering** when comparing two windows: drop articles without full coverage in both, rather than padding with partials.

## Layout

```
analysis/
  career-cliff/      # English career articles
  vital-articles/    # Cross-language Vital Articles
docs/
  design-plans/      # The "why" of each subproject
  implementation-plans/
tests/               # Career-cliff tests (vital-articles is research code, no tests yet)
CLAUDE.md            # Operating guide for Claude Code sessions in this repo
```

The two subprojects each own their own SQLite DB and are independent except that `vital-articles` imports the shared `pageviews_api.py` helpers from `career-cliff`.

## References

- Monperrus, ["Wikipedia is in decline" (2024)](https://github.com/monperrus/wikipedia-decline-llm) — the framing this analysis tests against.
- [Wikimedia User-Agent policy](https://meta.wikimedia.org/wiki/User-Agent_policy)
- [Wikimedia Pageviews REST API](https://wikimedia.org/api/rest_v1/) — `per-article` endpoint is the workhorse.
