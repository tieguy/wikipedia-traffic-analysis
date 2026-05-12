"""Wikimedia Pageviews REST API client helpers.

Stateless functions. Network calls live in fetch_history.py; this module only
handles URL construction and response parsing so it can be unit-tested without
mocks.

Also exposes get_user_agent() — the single source of truth for the User-Agent
header that every fetcher in this repo (both subprojects) sends to Wikimedia
APIs. Reads from the WIKIPEDIA_USER_AGENT environment variable and refuses to
proceed if unset, so a fork's traffic never gets attributed to someone else.
"""
from __future__ import annotations

import os
from collections import defaultdict
from urllib.parse import quote

BASE_URL = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
    "en.wikipedia/all-access/user"
)


def get_user_agent() -> str:
    """Return the User-Agent for Wikimedia API requests.

    Reads WIKIPEDIA_USER_AGENT from the environment. Raises RuntimeError if
    unset: Wikimedia's User-Agent policy
    (https://meta.wikimedia.org/wiki/User-Agent_policy) requires a contactable
    identifier on every request, and we refuse to silently send one under
    someone else's identity or under an anonymous placeholder.
    """
    ua = os.environ.get("WIKIPEDIA_USER_AGENT")
    if not ua:
        raise RuntimeError(
            "WIKIPEDIA_USER_AGENT environment variable is not set. "
            "Wikimedia's User-Agent policy requires a contactable identifier "
            "on every API request "
            "(see https://meta.wikimedia.org/wiki/User-Agent_policy). "
            "Set it before running, e.g.:\n"
            '  export WIKIPEDIA_USER_AGENT='
            '"wikipedia-traffic-analysis/0.1 (User:YourWikiHandle; '
            'mailto:you@example.com)"'
        )
    return ua


def build_url(
    title: str,
    start_year: int,
    end_year: int,
    end_month: int = 12,
) -> str:
    """Construct the Pageviews API URL for a single article over a year range.

    Title is URL-encoded (quote with safe=''), preserving underscores naturally
    since they are unreserved characters. Slashes and other special chars are
    percent-encoded, matching the behavior of python-mwviews.

    end_month allows partial-year fetches (e.g. end_month=3 for Q1 end). For
    monthly granularity the day and hour are ignored; we pass the last day of
    the month (31) defensively — the API treats it as "through this month".
    """
    encoded = quote(title, safe="")
    start = f"{start_year}010100"
    end = f"{end_year}{end_month:02d}3100"
    return f"{BASE_URL}/{encoded}/monthly/{start}/{end}"


def extract_title_from_url(wikipedia_url: str) -> str:
    """Extract the article title from a Wikipedia URL.

    Mirrors fetcher.py:extract_title_from_url exactly so both modules agree.
    """
    if "/wiki/" not in wikipedia_url:
        return ""
    return wikipedia_url.split("/wiki/")[-1]


def sum_monthly_views_by_year(items: list[dict]) -> dict[int, int]:
    """Sum a response's items[] into {year: total_views}.

    The API returns one item per month for monthly granularity, with timestamps
    of the form YYYYMM0100. Items missing a views field are skipped (defensive
    against API oddities).
    """
    totals: dict[int, int] = defaultdict(int)
    for item in items:
        if "views" not in item:
            continue
        ts = item.get("timestamp", "")
        if len(ts) < 4:
            continue
        try:
            year = int(ts[:4])
        except ValueError:
            continue
        totals[year] += int(item["views"])
    return dict(totals)


def extract_monthly_views(items: list[dict]) -> list[tuple[int, int, int]]:
    """Extract a response's items[] into [(year, month, views), ...].

    Monthly timestamps have the form YYYYMM0100. Items with malformed or short
    timestamps are skipped, consistent with sum_monthly_views_by_year.
    """
    result: list[tuple[int, int, int]] = []
    for item in items:
        if "views" not in item:
            continue
        ts = item.get("timestamp", "")
        if len(ts) < 6:
            continue
        try:
            year = int(ts[:4])
            month = int(ts[4:6])
        except ValueError:
            continue
        if not (1 <= month <= 12):
            continue
        result.append((year, month, int(item["views"])))
    return result


def group_by_year(
    monthly: list[tuple[int, int, int]],
) -> dict[int, list[tuple[int, int]]]:
    """Group [(year, month, views)] into {year: [(month, views), ...]}."""
    groups: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for year, month, views in monthly:
        groups[year].append((month, views))
    return dict(groups)
