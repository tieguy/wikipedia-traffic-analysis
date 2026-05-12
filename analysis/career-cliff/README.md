# Career Cliff: English Pageview Analysis

Companion analysis to Monperrus's [wikipedia-decline-llm](https://github.com/monperrus/wikipedia-decline-llm) paper, narrowed to ~4,000 English Wikipedia articles about careers and occupations.

Asks: how have monthly pageviews for these articles changed between 2016 and 2026, and which articles changed the most?

Published findings: [Career articles on Wikipedia: some scary numbers](https://lu.is/2026/04/wikipedia-career-cliff/).

## Pipeline

Run in order:

```bash
uv run python analysis/career-cliff/init_db.py
uv run python analysis/career-cliff/fetch_history.py fetch
uv run python analysis/career-cliff/compute_rankings.py
uv run python analysis/career-cliff/report.py
uv run --extra analysis python analysis/career-cliff/blog_charts.py
```

`fetch_history.py` is resumable; the full fetch is ~50 minutes against the Wikimedia Pageviews REST API.

## Data

Input: `careers_seed.csv` — 4,114 rows of `wikidata_id, wikipedia_url`, seeded once from an upstream `careers.db` at split time on 2026-05-12. The seed CSV is the canonical input now; no upstream DB is required at runtime.

Output: all derived data goes to `analysis/career-cliff/history.db` (SQLite, gitignored). Reports and CSVs land in `analysis/career-cliff/output/`.

## Design

See `docs/design-plans/2026-04-18-historical-pageview-analysis.md`.
