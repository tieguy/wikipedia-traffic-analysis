"""Per-article freshness vs pageview decline, for the 8 non-embargo languages.

Two freshness sources are supported (select with --source):
  any_edit     — days since `article_freshness.rev_timestamp` (the single most
                 recent revision of any kind, including bots, minor edits, and
                 reverts — this is what was used in the first draft analysis).
  substantive  — days since the most recent *substantive* edit from the
                 `last_substantive_edit` view (which filters out minor edits,
                 bot-named users, and reverts from the latest 50 revisions
                 stored in `article_revisions`). This is the default.

Decline = view-weighted baseline (2016-19) vs recent (2025-04..2026-03) per-
article ratio.

Renders three charts + a correlation table:
  10_freshness_deciles_smallmultiples.png  — 4x2 grid, one panel per language
  11_freshness_deciles_combined.png        — all 8 languages on one axis
  12_freshness_spread_bars.png             — decile-10-minus-decile-1 spread per lang

Each chart tests the same question: does article freshness predict how much
traffic an article lost between the pre-LLM baseline and now?
"""
from __future__ import annotations

import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import vital_db  # noqa: E402

SNAP = datetime(2026, 4, 22)
BASELINE_LO, BASELINE_HI = 201601, 201912
RECENT_LO, RECENT_HI = 202504, 202603
BASELINE_MONTHS = 48
RECENT_MONTHS = 12
LANGS = ["en", "es", "fr", "de", "it", "pt", "ja", "ar"]
MIN_BASELINE_MO = 30
N_DECILES = 10

OUTPUT_DIR = Path(__file__).parent / "output"
CHARTS_DIR = OUTPUT_DIR / "charts"


def _get_freshness(lang: str, source: str) -> dict[str, float]:
    """Returns {qid: days_since_edit} for the given source.

    source='any_edit'    — article_freshness.rev_timestamp (last edit of any kind)
    source='substantive' — last_substantive_edit.timestamp (last non-bot, non-minor,
                           non-revert edit in the latest 50 revisions)
    """
    conn = vital_db.connect()
    if source == "any_edit":
        query = ("SELECT qid, rev_timestamp AS ts FROM article_freshness "
                 "WHERE language = ? AND status = 'ok' AND rev_timestamp IS NOT NULL")
    elif source == "substantive":
        query = ("SELECT qid, timestamp AS ts FROM last_substantive_edit "
                 "WHERE language = ?")
    else:
        raise ValueError(f"unknown freshness source: {source}")
    rows = conn.execute(query, (lang,)).fetchall()
    conn.close()
    out: dict[str, float] = {}
    for r in rows:
        try:
            ts = datetime.fromisoformat(r["ts"].replace("Z", "+00:00"))
            ts = ts.replace(tzinfo=None)
        except Exception:
            continue
        days = (SNAP - ts).total_seconds() / 86400
        if days > 0:
            out[r["qid"]] = days
    return out


def _get_decline(lang: str) -> dict[str, tuple[float, float]]:
    """Returns {qid: (baseline_per_mo, recent_per_mo)} for full-coverage articles."""
    conn = vital_db.connect()
    if lang == "en":
        query = """
          SELECT s.wikidata_id AS qid,
                 SUM(CASE WHEN (mv.year*100+mv.month) BETWEEN ? AND ? THEN 1 END) AS b_m,
                 SUM(CASE WHEN (mv.year*100+mv.month) BETWEEN ? AND ? THEN 1 END) AS r_m,
                 COALESCE(SUM(CASE WHEN (mv.year*100+mv.month) BETWEEN ? AND ? THEN mv.views END), 0) AS b_s,
                 COALESCE(SUM(CASE WHEN (mv.year*100+mv.month) BETWEEN ? AND ? THEN mv.views END), 0) AS r_s
          FROM samples s JOIN monthly_views mv ON mv.title = s.title
          WHERE s.wikidata_id IS NOT NULL
          GROUP BY s.wikidata_id
        """
        params = [BASELINE_LO, BASELINE_HI, RECENT_LO, RECENT_HI,
                  BASELINE_LO, BASELINE_HI, RECENT_LO, RECENT_HI]
    else:
        query = """
          SELECT s.wikidata_id AS qid,
                 SUM(CASE WHEN (cv.year*100+cv.month) BETWEEN ? AND ? THEN 1 END) AS b_m,
                 SUM(CASE WHEN (cv.year*100+cv.month) BETWEEN ? AND ? THEN 1 END) AS r_m,
                 COALESCE(SUM(CASE WHEN (cv.year*100+cv.month) BETWEEN ? AND ? THEN cv.views END), 0) AS b_s,
                 COALESCE(SUM(CASE WHEN (cv.year*100+cv.month) BETWEEN ? AND ? THEN cv.views END), 0) AS r_s
          FROM samples s
          JOIN cross_lang_monthly_views cv ON cv.qid = s.wikidata_id AND cv.language = ?
          WHERE s.wikidata_id IS NOT NULL
          GROUP BY s.wikidata_id
        """
        params = [BASELINE_LO, BASELINE_HI, RECENT_LO, RECENT_HI,
                  BASELINE_LO, BASELINE_HI, RECENT_LO, RECENT_HI, lang]
    rows = conn.execute(query, params).fetchall()
    conn.close()
    out: dict[str, tuple[float, float]] = {}
    for r in rows:
        if r["b_m"] != BASELINE_MONTHS or r["r_m"] != RECENT_MONTHS:
            continue
        b = r["b_s"] / BASELINE_MONTHS
        rp = r["r_s"] / RECENT_MONTHS
        if b < MIN_BASELINE_MO:
            continue
        out[r["qid"]] = (b, rp)
    return out


def _deciles_for_lang(lang: str, source: str) -> list[dict]:
    """For one language, return list of 10 decile summaries sorted by freshness."""
    fresh = _get_freshness(lang, source)
    dec = _get_decline(lang)
    keys = sorted(set(fresh) & set(dec))
    data: list[tuple[float, float]] = []  # (days, pct_change)
    for k in keys:
        b, r = dec[k]
        pct = (r - b) / b * 100.0
        data.append((fresh[k], pct))
    data.sort(key=lambda x: x[0])
    step = len(data) / N_DECILES
    out: list[dict] = []
    for i in range(N_DECILES):
        bucket = data[int(i * step) : int((i + 1) * step)]
        if not bucket:
            continue
        days = [d for d, _ in bucket]
        pcts = [p for _, p in bucket]
        pct_sorted = sorted(pcts)
        n = len(pcts)
        # Approx 95% CI on median via order stats (normal approx is fine at n~400)
        ci_half = 1.96 * 0.5 * math.sqrt(n)
        lo_idx = max(0, int(n / 2 - ci_half))
        hi_idx = min(n - 1, int(n / 2 + ci_half))
        out.append({
            "decile": i + 1,
            "median_days": statistics.median(days),
            "median_pct": statistics.median(pcts),
            "pct_lo": pct_sorted[lo_idx],
            "pct_hi": pct_sorted[hi_idx],
            "n": n,
        })
    return out


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


def _language_color(lang: str) -> str:
    try:
        import cross_lang_charts as c
        return c.LANGUAGE_COLORS.get(lang, "#444444")
    except Exception:
        palette = {"en": "#1f77b4", "es": "#d62728", "fr": "#2ca02c",
                   "de": "#9467bd", "it": "#8c564b", "pt": "#e377c2",
                   "ja": "#bcbd22", "ar": "#17becf"}
        return palette.get(lang, "#444444")


def _language_label(lang: str) -> str:
    labels = {"en": "English", "es": "Spanish", "fr": "French",
              "de": "German", "it": "Italian", "pt": "Portuguese",
              "ja": "Japanese", "ar": "Arabic"}
    return labels.get(lang, lang)


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("substantive", "any_edit"),
                        default="substantive",
                        help="Which freshness definition to use. Default: substantive")
    args = parser.parse_args()

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib required; run with: uv run --extra dev --extra analysis python ...")
        return 1

    CHARTS_DIR.mkdir(parents=True, exist_ok=True)

    suffix = "" if args.source == "any_edit" else f"_{args.source}"
    source_label = ("last edit (any kind)" if args.source == "any_edit"
                    else "last substantive edit (excluding bots/minor/reverts)")
    print(f"Freshness source: {args.source} — {source_label}")

    # Gather all data
    decile_data: dict[str, list[dict]] = {}
    raw_points: dict[str, list[tuple[float, float]]] = {}  # for correlation
    for lang in LANGS:
        decile_data[lang] = _deciles_for_lang(lang, args.source)
        fresh = _get_freshness(lang, args.source)
        dec = _get_decline(lang)
        keys = sorted(set(fresh) & set(dec))
        raw_points[lang] = [
            (math.log10(fresh[k]),
             math.log10((dec[k][1] + 1) / (dec[k][0] + 1)))
            for k in keys
        ]

    # Sort langs by overall aggregate decline (descending) for display — use the
    # d10 level as a stand-in for "worst overall" since it's widely available
    lang_overall = {lang: statistics.median(
        [p[1] for p in raw_points[lang]]
    ) * 100.0 * math.log(10) / math.log10(math.e) for lang in LANGS}
    # Simpler: use median pct_change across all deciles for sort
    lang_median_pct = {lang: statistics.median([d["median_pct"] for d in decile_data[lang]])
                       for lang in LANGS}
    langs_sorted = sorted(LANGS, key=lambda l: -lang_median_pct[l])  # least decline first

    # Spread (d1 - d10) per language
    spread = {}
    for lang in LANGS:
        d = decile_data[lang]
        if len(d) < 2:
            continue
        spread[lang] = d[0]["median_pct"] - d[-1]["median_pct"]  # positive = stale worse

    # --- Chart 10: Small multiples (4x2) ---
    fig, axes = plt.subplots(2, 4, figsize=(15, 7), sharey=False)
    for i, lang in enumerate(langs_sorted):
        ax = axes[i // 4][i % 4]
        data = decile_data[lang]
        xs = [d["median_days"] for d in data]
        ys = [d["median_pct"] for d in data]
        los = [d["pct_lo"] for d in data]
        his = [d["pct_hi"] for d in data]
        color = _language_color(lang)
        ax.fill_between(xs, los, his, color=color, alpha=0.15)
        ax.plot(xs, ys, "o-", color=color, linewidth=2, markersize=5)
        ax.axhline(0, color="#999", linewidth=0.5)
        ax.set_xscale("log")
        r = _pearson([p[0] for p in raw_points[lang]],
                     [p[1] for p in raw_points[lang]])
        r_str = f"r = {r:+.2f}" if r is not None else ""
        sp = spread.get(lang, 0)
        ax.set_title(
            f"{_language_label(lang)} ({lang})\nspread: {sp:+.0f} pp   {r_str}",
            fontsize=10,
        )
        ax.set_xlabel("days since last edit (log scale)", fontsize=8)
        if i % 4 == 0:
            ax.set_ylabel("median pageview change", fontsize=8)
        ax.grid(True, alpha=0.3, linewidth=0.5)
        ax.tick_params(labelsize=8)
        ax.yaxis.set_major_formatter(
            plt.FuncFormatter(lambda v, _: f"{v:+.0f}%"))

    fig.suptitle(
        f"Freshness vs pageview decline, per language — article-level deciles\n"
        f"x = median days since {source_label} within decile; "
        f"y = median pct change 2016-19 → 2025 recent year",
        fontsize=11, y=0.995, ha="center",
    )
    plt.tight_layout()
    p1 = CHARTS_DIR / f"10_freshness_deciles_smallmultiples{suffix}.png"
    fig.savefig(p1, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {p1}")

    # --- Chart 11: Combined single-panel ---
    fig, ax = plt.subplots(figsize=(10, 6))
    for lang in langs_sorted:
        data = decile_data[lang]
        xs = [d["median_days"] for d in data]
        ys = [d["median_pct"] for d in data]
        color = _language_color(lang)
        r = _pearson([p[0] for p in raw_points[lang]],
                     [p[1] for p in raw_points[lang]])
        r_str = f"r={r:+.2f}" if r is not None else ""
        label = f"{_language_label(lang)} ({lang})  {r_str}"
        ax.plot(xs, ys, "o-", color=color, linewidth=2, markersize=5, label=label)

    ax.set_xscale("log")
    ax.axhline(0, color="#999", linewidth=0.5)
    ax.set_xlabel(f"Median days since {source_label} within decile (log scale)")
    ax.set_ylabel("Median pageview change, 2016-19 → 2025 recent")
    ax.yaxis.set_major_formatter(
        plt.FuncFormatter(lambda v, _: f"{v:+.0f}%"))
    ax.grid(True, alpha=0.3, linewidth=0.5)
    ax.legend(fontsize=9, loc="lower left", frameon=False)
    fig.suptitle(
        "Do stale articles decline more? Per-language freshness deciles",
        fontsize=13, fontweight="bold", y=0.995,
    )
    ax.set_title(
        "Each point = median of 10% of a language's articles binned by "
        "freshness. Downward slope = stale articles lost more traffic.",
        fontsize=9.5, color="#444", pad=6,
    )
    plt.tight_layout()
    p2 = CHARTS_DIR / f"11_freshness_deciles_combined{suffix}.png"
    fig.savefig(p2, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {p2}")

    # --- Chart 12: Spread bar chart ---
    fig, ax = plt.subplots(figsize=(9, 5))
    spread_sorted = sorted(spread.items(), key=lambda kv: kv[1])  # smallest first
    labels = [f"{_language_label(l)} ({l})" for l, _ in spread_sorted]
    vals = [v for _, v in spread_sorted]
    colors = [_language_color(l) for l, _ in spread_sorted]
    ax.barh(labels, vals, color=colors)
    ax.axvline(0, color="#444", linewidth=0.7)
    ax.set_xlabel("Percentage-point gap (freshest decile − stalest decile median %Δ)\n"
                  "Positive = stale articles declined more")
    ax.grid(True, alpha=0.3, linewidth=0.5, axis="x")
    # Give negative bars room for the label so it doesn't collide with tick labels
    xmin = min(vals)
    xmax = max(vals)
    ax.set_xlim(xmin - 3 if xmin < 0 else -1, xmax + 3)
    for i, (l, v) in enumerate(spread_sorted):
        # Label sits just past the bar end, on the outside of 0
        offset = 0.5 if v >= 0 else -0.5
        ax.text(v + offset, i, f"{v:+.0f} pp",
                va="center",
                ha="left" if v >= 0 else "right",
                fontsize=9)
    fig.suptitle(
        "How much does freshness matter, per language?",
        fontsize=13, fontweight="bold", y=0.995,
    )
    ax.set_title(
        "Gap between freshest and stalest deciles' median decline, "
        "same articles set as chart 10/11. Bigger bar = freshness predicts decline more.",
        fontsize=9.5, color="#444", pad=6,
    )
    plt.tight_layout()
    p3 = CHARTS_DIR / f"12_freshness_spread_bars{suffix}.png"
    fig.savefig(p3, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {p3}")

    # --- Correlation table ---
    print()
    print(f"{'lang':<6} {'n':>6} {'Pearson':>10} {'spread (pp)':>13}")
    print("-" * 40)
    for lang in LANGS:
        pts = raw_points[lang]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        r = _pearson(xs, ys)
        sp = spread.get(lang, 0)
        r_str = f"{r:+.3f}" if r is not None else "n/a"
        print(f"{lang:<6} {len(pts):>6} {r_str:>10} {sp:>+13.1f}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
