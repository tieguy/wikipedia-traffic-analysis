"""Fetch the latest 50 revisions of each sampled article, with full edit metadata.

Unlike fetch_freshness.py (which stores only the latest revision's timestamp),
this fetcher stores the latest N revisions including minor/bot/revert flags.
That lets us compute "days since last *substantive* edit" — a better staleness
proxy than "days since last edit of any kind."

The MW API limits rvlimit>1 to single-title queries, so this fetcher does
ONE title per HTTP request. ~5k articles × 12 languages = ~60k requests;
at 0.1s inter-request delay this takes roughly 2 hours end-to-end.

Usage:
    uv run python analysis/vital-articles/fetch_revisions.py --language en
    uv run python analysis/vital-articles/fetch_revisions.py --all-viable
    uv run python analysis/vital-articles/fetch_revisions.py --language en --limit 5   # spot-check
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))

import vital_db  # noqa: E402

USER_AGENT = (
    "WikipediaCareerImages-VitalArticles/1.0 "
    "(User:LuisVilla; https://en.wikipedia.org/wiki/User:LuisVilla/ImageDiversityTool)"
)
RVLIMIT = 50
DEFAULT_DELAY = 0.1
PROGRESS_EVERY = 100
MAX_RETRIES = 3
REQUEST_TIMEOUT = 60

VIABLE_LANGUAGES = ["en", "es", "fr", "de", "zh", "ru", "it", "ar", "pt", "fa", "ja", "uk", "nl"]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _mw_api(language: str) -> str:
    return f"https://{language}.wikipedia.org/w/api.php"


def _load_targets(language: str, refetch: bool, limit: int | None) -> list[tuple[str, str]]:
    """Return [(qid, foreign_title), ...] for a language's sampled articles."""
    if language == "en":
        query = """
            SELECT s.wikidata_id AS qid, s.title AS foreign_title
            FROM samples s
            WHERE s.wikidata_id IS NOT NULL
        """
        params: tuple = ()
    else:
        query = """
            SELECT sl.qid, sl.foreign_title
            FROM sitelinks sl
            JOIN samples s ON s.wikidata_id = sl.qid
            WHERE sl.language = ?
        """
        params = (language,)

    if not refetch:
        key = "s.wikidata_id" if language == "en" else "sl.qid"
        query += f"""
            AND ({key}, ?) NOT IN (
                SELECT qid, language FROM article_revisions_fetch_log WHERE status = 'ok'
            )
        """
        params = (*params, language)
    query += " ORDER BY 1"
    if limit is not None:
        query += f" LIMIT {int(limit)}"

    with vital_db.get_connection() as conn:
        return [(r["qid"], r["foreign_title"])
                for r in conn.execute(query, params).fetchall()]


def _fetch_one(title: str, language: str, session: requests.Session) -> tuple[str, list[dict] | None]:
    """Return (status, revisions or None). Status in {'ok', 'missing', 'error'}."""
    params = {
        "action": "query",
        "prop": "revisions",
        "rvprop": "ids|timestamp|user|flags|size|tags|comment",
        "rvlimit": RVLIMIT,
        "titles": title,
        "redirects": 1,
        "format": "json",
        "formatversion": 2,
    }
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = session.get(_mw_api(language), params=params, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            data = r.json()
            break
        except requests.RequestException:
            if attempt == MAX_RETRIES:
                return "error", None
            time.sleep(2 ** attempt)
    else:
        return "error", None

    pages = data.get("query", {}).get("pages", [])
    if not pages:
        return "missing", None
    page = pages[0]
    if page.get("missing") or "revisions" not in page:
        return "missing", None
    return "ok", page["revisions"]


def _write_revisions(qid: str, language: str, revisions: list[dict]) -> None:
    """Write (and upsert) revision rows for one article. Deletes prior rows
    for (qid, language) first so a re-fetch replaces cleanly."""
    rows = []
    for rev in revisions:
        tags = rev.get("tags")
        tags_str = " ".join(tags) if isinstance(tags, list) else None
        rows.append((
            qid, language,
            rev.get("revid"),
            rev.get("parentid"),
            rev.get("timestamp"),
            rev.get("user"),
            1 if rev.get("anon") else 0,
            1 if rev.get("bot") else 0,
            1 if rev.get("minor") else 0,
            rev.get("size"),
            tags_str,
            rev.get("comment"),
        ))
    with vital_db.get_connection() as conn:
        conn.execute(
            "DELETE FROM article_revisions WHERE qid = ? AND language = ?",
            (qid, language),
        )
        conn.executemany(
            """
            INSERT INTO article_revisions
              (qid, language, rev_id, parent_id, timestamp, user,
               is_anon, is_bot, is_minor, size, tags, comment)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()


def _log_status(qid: str, language: str, status: str, error: str | None) -> None:
    fetched_at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    with vital_db.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO article_revisions_fetch_log
              (qid, language, fetched_at, status, error)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(qid, language) DO UPDATE SET
              fetched_at = excluded.fetched_at,
              status = excluded.status,
              error = excluded.error
            """,
            (qid, language, fetched_at, status, error),
        )
        conn.commit()


def fetch_language(language: str, delay: float, refetch: bool, limit: int | None) -> None:
    targets = _load_targets(language, refetch, limit)
    if not targets:
        log(f"[{language}] nothing to do.")
        return

    log(f"[{language}] fetching up to {RVLIMIT} revisions for {len(targets):,} articles")
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    ok_n = missing_n = error_n = 0
    started = time.time()
    try:
        for i, (qid, title) in enumerate(targets, 1):
            status, revisions = _fetch_one(title, language, session)
            if status == "ok" and revisions:
                _write_revisions(qid, language, revisions)
                ok_n += 1
            elif status == "missing":
                missing_n += 1
            else:
                error_n += 1
            _log_status(qid, language, status, None)
            if i % PROGRESS_EVERY == 0 or i == len(targets):
                elapsed = time.time() - started
                rate = i / elapsed if elapsed > 0 else 0
                remaining_s = (len(targets) - i) / rate if rate > 0 else 0
                log(f"  [{language}] {i:,}/{len(targets):,}  "
                    f"ok={ok_n:,} missing={missing_n:,} err={error_n:,}  "
                    f"rate={rate:.1f}/s  eta={remaining_s/60:.1f}m")
            if delay > 0 and i < len(targets):
                time.sleep(delay)
    finally:
        session.close()
    log(f"[{language}] Done. ok={ok_n:,} missing={missing_n:,} err={error_n:,}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--language", help="Single wiki language code (e.g. en, es)")
    grp.add_argument("--all-viable", action="store_true",
                     help="Fetch revisions for all 12 viable languages in sequence")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    parser.add_argument("--refetch", action="store_true",
                        help="Re-fetch rows already stored as 'ok'")
    parser.add_argument("--limit", type=int, default=None,
                        help="Cap targets per language (for spot-checking)")
    args = parser.parse_args()

    vital_db.init_schema()

    languages = VIABLE_LANGUAGES if args.all_viable else [args.language]
    for language in languages:
        fetch_language(language, args.delay, args.refetch, args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
