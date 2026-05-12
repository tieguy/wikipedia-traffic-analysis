# wikipedia-traffic-analysis

Research-grade analysis of pageview decline on English (and cross-language) Wikipedia, 2016–present.

Split out from [wikipedia-career-images](https://github.com/...) on 2026-05-12 once the analysis grew beyond the career-images Flask app's scope.

## Two subprojects

| Subproject | What it does | Status |
| --- | --- | --- |
| `analysis/career-cliff/` | 2016 → Q1 2026 pageview decline for ~4k Wikipedia career articles. Single-language (en). Blog post published. | Complete |
| `analysis/vital-articles/` | Cross-language pageview decline using the Level-5 Vital Articles list (5,000-article stratified sample) across 12 wikis, with controls for freshness, quality, and topic. | Active |

Both share the design conventions documented in `CLAUDE.md` (sync API fetchers with a small inter-request delay; SQLite + WAL; separate per-subproject DB).

## Getting started

```bash
uv sync --extra dev --extra analysis
uv run pytest tests/
```

See `CLAUDE.md` for the full per-subproject pipeline.
