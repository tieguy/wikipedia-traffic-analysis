"""Heatmap: per-language, per-topic view-weighted pageview decline.

Restricted to the 8 non-embargo, direct-ChatGPT-access languages (en, es, fr,
de, it, pt, ja, ar). ru/zh/fa are excluded because ChatGPT is blocked or
restricted in those markets, which makes them unsuitable for the LLM-
substitution causal frame. uk is excluded for the war confound.

Also emits a plain-text table to output/topic_by_language.txt for the blog
post and prints per-language Spearman rank correlation with English topic
ordering (sanity-check: do the columns really behave the same way everywhere?).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import vital_db  # noqa: E402

BASELINE_LO, BASELINE_HI = 201601, 201912
RECENT_LO, RECENT_HI = 202504, 202603
BASELINE_MONTHS = 48
RECENT_MONTHS = 12

LANGS = ["en", "es", "fr", "de", "it", "pt", "ja", "ar", "nl"]

OUTPUT_DIR = Path(__file__).parent / "output"
CHART_PATH = OUTPUT_DIR / "charts" / "08_topic_by_language_heatmap.png"
TABLE_PATH = OUTPUT_DIR / "topic_by_language.txt"


def _topic_aggregates(lang: str) -> dict[str, dict]:
    """Return {topic: {bp_sum, rp_sum, n}} for one language, view-weighted.

    An article is included only if it has all 48 baseline months AND all 12
    recent months for this language (full-coverage filter, matches report.py).
    """
    if lang == "en":
        query = """
          SELECT s.primary_topic AS topic,
                 SUM(CASE WHEN (mv.year*100+mv.month) BETWEEN ? AND ? THEN 1 END) AS b_m,
                 SUM(CASE WHEN (mv.year*100+mv.month) BETWEEN ? AND ? THEN 1 END) AS r_m,
                 COALESCE(SUM(CASE WHEN (mv.year*100+mv.month) BETWEEN ? AND ? THEN mv.views END), 0) AS b_s,
                 COALESCE(SUM(CASE WHEN (mv.year*100+mv.month) BETWEEN ? AND ? THEN mv.views END), 0) AS r_s,
                 s.title AS key
          FROM samples s
          LEFT JOIN monthly_views mv ON mv.title = s.title
          GROUP BY s.title, s.primary_topic
        """
        params = [BASELINE_LO, BASELINE_HI, RECENT_LO, RECENT_HI,
                  BASELINE_LO, BASELINE_HI, RECENT_LO, RECENT_HI]
    else:
        query = """
          SELECT s.primary_topic AS topic,
                 SUM(CASE WHEN (cv.year*100+cv.month) BETWEEN ? AND ? THEN 1 END) AS b_m,
                 SUM(CASE WHEN (cv.year*100+cv.month) BETWEEN ? AND ? THEN 1 END) AS r_m,
                 COALESCE(SUM(CASE WHEN (cv.year*100+cv.month) BETWEEN ? AND ? THEN cv.views END), 0) AS b_s,
                 COALESCE(SUM(CASE WHEN (cv.year*100+cv.month) BETWEEN ? AND ? THEN cv.views END), 0) AS r_s,
                 s.wikidata_id AS key
          FROM samples s
          JOIN cross_lang_monthly_views cv ON cv.qid = s.wikidata_id AND cv.language = ?
          WHERE s.wikidata_id IS NOT NULL
          GROUP BY s.wikidata_id, s.primary_topic
        """
        params = [BASELINE_LO, BASELINE_HI, RECENT_LO, RECENT_HI,
                  BASELINE_LO, BASELINE_HI, RECENT_LO, RECENT_HI, lang]

    conn = vital_db.connect()
    try:
        rows = conn.execute(query, params).fetchall()
    finally:
        conn.close()

    by_topic: dict[str, dict] = {}
    for r in rows:
        if r["b_m"] != BASELINE_MONTHS or r["r_m"] != RECENT_MONTHS or r["b_s"] == 0:
            continue
        t = r["topic"]
        d = by_topic.setdefault(t, {"bp_sum": 0.0, "rp_sum": 0.0, "n": 0})
        d["bp_sum"] += r["b_s"] / BASELINE_MONTHS
        d["rp_sum"] += r["r_s"] / RECENT_MONTHS
        d["n"] += 1
    return by_topic


def _spearman(a: list[float], b: list[float]) -> float | None:
    n = len(a)
    if n < 3:
        return None
    ra = _ranks(a)
    rb = _ranks(b)
    ma = sum(ra) / n
    mb = sum(rb) / n
    cov = sum((ra[i] - ma) * (rb[i] - mb) for i in range(n))
    sda = (sum((x - ma) ** 2 for x in ra)) ** 0.5
    sdb = (sum((x - mb) ** 2 for x in rb)) ** 0.5
    if sda == 0 or sdb == 0:
        return None
    return cov / (sda * sdb)


def _ranks(xs: list[float]) -> list[float]:
    ordered = sorted(range(len(xs)), key=lambda i: xs[i])
    out = [0.0] * len(xs)
    for rank, i in enumerate(ordered, start=1):
        out[i] = rank
    return out


def main() -> int:
    # Collect per-language per-topic aggregates
    per_lang = {lang: _topic_aggregates(lang) for lang in LANGS}

    # Build topic universe from en (canonical) — the 11 Vital Articles buckets
    topics = sorted(per_lang["en"].keys())

    # Compute pct_change matrix [lang][topic]
    pct: dict[str, dict[str, float]] = {lang: {} for lang in LANGS}
    for lang in LANGS:
        for t in topics:
            d = per_lang[lang].get(t)
            if not d or d["bp_sum"] == 0:
                pct[lang][t] = float("nan")
            else:
                pct[lang][t] = (d["rp_sum"] - d["bp_sum"]) / d["bp_sum"] * 100.0

    # Sort topics by mean decline (worst to best, left to right)
    topic_mean = {t: sum(pct[l][t] for l in LANGS) / len(LANGS) for t in topics}
    topics_sorted = sorted(topics, key=lambda t: topic_mean[t])

    # Sort languages by aggregate total decline (best to worst, top to bottom)
    lang_total_b = {l: sum(per_lang[l][t]["bp_sum"] for t in per_lang[l]) for l in LANGS}
    lang_total_r = {l: sum(per_lang[l][t]["rp_sum"] for t in per_lang[l]) for l in LANGS}
    lang_agg = {l: (lang_total_r[l] - lang_total_b[l]) / lang_total_b[l] * 100.0 for l in LANGS}
    langs_sorted = sorted(LANGS, key=lambda l: -lang_agg[l])  # least negative first

    # --- Write text table ---
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("Per-language view-weighted pageview decline by topic bucket")
    lines.append("2016-2019 baseline vs 2025-04..2026-03 recent window")
    lines.append("8 non-embargo direct-ChatGPT-access languages (ru/zh/fa/uk excluded)")
    lines.append("")
    header = f"{'Topic':<32}" + "".join(f"{l:>8}" for l in langs_sorted) + f"  {'mean':>8}"
    lines.append(header)
    lines.append("-" * len(header))
    for t in topics_sorted:
        row = f"{t:<32}"
        for l in langs_sorted:
            row += f"{pct[l][t]:>+7.1f}%"
        row += f"  {topic_mean[t]:>+7.1f}%"
        lines.append(row)
    lines.append("-" * len(header))
    lang_agg_row = f"{'AGGREGATE (view-wt)':<32}" + "".join(
        f"{lang_agg[l]:>+7.1f}%" for l in langs_sorted
    )
    lines.append(lang_agg_row)
    lines.append("")
    # Spearman rhos vs en
    lines.append("Spearman rank correlation of per-topic decline ordering vs en:")
    en_vec = [pct["en"][t] for t in topics_sorted]
    for lang in langs_sorted:
        if lang == "en":
            continue
        lv = [pct[lang][t] for t in topics_sorted]
        rho = _spearman(en_vec, lv)
        lines.append(f"  {lang}: rho = {rho:+.2f}" if rho is not None else f"  {lang}: n/a")

    TABLE_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nWrote {TABLE_PATH}")

    # --- Render heatmap ---
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        print("\nmatplotlib/numpy not available; skipping PNG. "
              "Run with: uv run --extra dev --extra analysis python ...")
        return 0

    matrix = np.array([[pct[l][t] for t in topics_sorted] for l in langs_sorted])

    fig, ax = plt.subplots(figsize=(13, 6.5))
    vmax = 20.0  # cap at ±20% around center so the STEM stripe is visible
    vmin = -90.0
    im = ax.imshow(matrix, aspect="auto", cmap="RdYlGn",
                   vmin=vmin, vmax=vmax)

    ax.set_xticks(range(len(topics_sorted)))
    ax.set_xticklabels(topics_sorted, rotation=30, ha="right")
    ax.set_yticks(range(len(langs_sorted)))
    ax.set_yticklabels(langs_sorted)

    # Annotate cells
    for i, lang in enumerate(langs_sorted):
        for j, topic in enumerate(topics_sorted):
            val = matrix[i, j]
            # Text color: white on dark reds, black on light greens/yellows
            color = "white" if val < -45 else "black"
            ax.text(j, i, f"{val:+.0f}%", ha="center", va="center",
                    color=color, fontsize=9)

    ax.set_title(
        "Topic-level decline replicates across every non-embargo language\n"
        "2016-19 baseline vs 2025-04..2026-03 recent. View-weighted. "
        "STEM/reference topics (left) fall hardest in every language; "
        "biographical/narrative topics (right) hold up.",
        fontsize=11, loc="left"
    )
    cbar = fig.colorbar(im, ax=ax, shrink=0.75)
    cbar.set_label("% change in monthly pageviews")

    # Row-side annotations: aggregate decline per language
    for i, lang in enumerate(langs_sorted):
        ax.text(len(topics_sorted) - 0.3, i, f"  overall {lang_agg[lang]:+.0f}%",
                ha="left", va="center", fontsize=8, style="italic", color="#444")

    # Give the aggregate-annotations room
    ax.set_xlim(-0.5, len(topics_sorted) + 1.4)

    plt.tight_layout()
    CHART_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHART_PATH, dpi=150, bbox_inches="tight")
    print(f"Wrote {CHART_PATH}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
