# vital-articles: next steps and ideas

Post-publication follow-ups and parked ideas for the Vital Articles subproject.
Last updated: 2026-04-23.

(The repo's canonical issue tracker is chainlink — `.chainlink/issues.db`. These
are parked here because the items are scoped to this subproject; promote to
chainlink issues if any grows past a weekend's worth of work.)

## Done (kept for provenance)

- **Cross-language decline comparison (QID-keyed)** — shipped 2026-04-22.
  All 12 viable languages fetched; pooled + per-language regressions complete;
  universal topic pattern finding is the centerpiece of `output/blog_post_2.md`.
- **Freshness hypothesis** — shipped 2026-04-23 as a section in blog post #2
  ("Does article maintenance matter?"). Substantive-edit filter (excluding
  bots, minor edits, reverts) applied via `article_revisions` + the
  `last_substantive_edit` view.

## Open ideas

### 1. Embargo-market post (possible post #3)

**Question.** What do the four languages excluded from post #2's causal-looking
cut — Chinese, Russian, Persian, Ukrainian — actually show? Each has its own
reason for exclusion but also its own story to tell:

- **zh**: ChatGPT blocked by the GFW; domestic LLMs (DeepSeek, Qwen) exist and
  are widely used. If zh's decline pattern looks like en's, that's evidence
  the LLM-substitution effect travels across LLM providers, not just ChatGPT.
  If zh looks different, domestic substitution is shaped differently.
- **ru**: ChatGPT VPN-only; DeepSeek and YandexGPT compete for the LLM share.
  Confounded by war, emigration, Roskomnadzor, and state-sponsored Wikipedia
  forks. Worth treating as "bundled shock" rather than clean signal.
- **fa**: OpenAI sanctions-blocked. Aggregate decline is near-flat (~+3%
  view-weighted from 2016-19 baseline). **This is the cleanest
  natural-experiment data point in the whole dataset.** A language where
  LLMs are genuinely inaccessible to most users, and Wikipedia traffic
  didn't collapse, is the strongest single-case evidence for LLM
  substitution driving the main pattern.
- **uk**: war-driven attention spike distorts 2016-19 baseline. Not a clean
  test case, but worth showing how attention patterns shifted post-2022.

**Shape.** One post on the four-language cross-cut:
- Per-language trajectories (cropped from 2021 onwards, same style as
  `09_cross_lang_trajectories_jan2021_nonembargo.png`)
- Per-language topic heatmap extending `08_topic_by_language_heatmap.png`
- Focus on the Persian natural-experiment angle (~4 paragraphs), with
  zh/ru/uk as shorter sections
- What each tells us about "LLM substitution vs background attrition"

**Data status.** All data already fetched. No new fetch needed — just
extend the existing chart scripts to include the embargoed languages and
write prose.

### 2. Singer et al. (2017) information-need classifier (possible post #4)

**Background.** Singer, Lemmerich, West et al. 2017 ("Why We Read
Wikipedia", WWW 2017) established a 3-dimensional taxonomy — motivation,
information need (quick_fact / overview / in_depth), prior knowledge
(familiar / unfamiliar) — validated against a 2016 reader survey. The
hypothesis is that "quick fact" lookups are the category most easily
substituted by LLMs, so per-bucket decline should track per-bucket
quick-fact share.

**Why we deferred it.** The "let the facts speak for themselves" first
pass used pre-existing editorial topic buckets before adding an LLM-
classifier layer. The Singer dimensions are also moving targets — 2016
session fingerprints may no longer describe 2026 behavior.

**Concrete next steps.**
- Build a content-based classifier (not behavioral) for information need,
  so it's independent of the pageview signal we're trying to explain
  (avoids circularity in any regression). Inputs: article lede + infobox
  + section headings. Labels: quick_fact / overview / in_depth.
- Bootstrap labels from Singer 2017 survey crosswalks if available;
  otherwise hand-label ~200 articles stratified across the 11 Vital
  buckets, then use as prompt exemplars for an LLM few-shot classifier
  or as a training set for a small fine-tune.
- Validate against 2016-19-only behavioral data (per-article session
  time, return rate from Clickstream) — behavioral labels from the
  stable pre-LLM era are a fair target; post-2020 behavior is
  contaminated by the thing we're measuring.
- Add `information_need` as a column on `samples` (or a parallel table
  if multi-label). Re-run the bucket aggregation grouped by
  information-need instead of by editorial topic, and by both jointly.

**Pipeline sketch.** Two-stage: (1) coarse editorial topic from Vital
Articles buckets — free, already done; (2) content-based
information-need classifier on top — adds the dimension that should
correlate with LLM substitutability. Stage 2 is non-circular w.r.t.
pageview decline because its inputs are article *content*, not
article *traffic*.

### 3. Alternative sampling-frame robustness check

**Question.** Does the universal-topic-decline finding replicate on a
different sampling frame, or is it specific to Level-5 Vital Articles?

**Why.** Vital Articles is editorially curated by English-Wikipedia
editors. There's a plausible selection effect — the articles in the list
may be disproportionately "encyclopedic reference content" that LLMs
substitute for well. A sample of, say, the top 5,000 articles by 2019
traffic (independent of editorial curation) would be a stronger claim.

**Rough plan.**
- Pull 2019 monthly-pageview data for all of en.wikipedia (or a large
  subsample), rank, take the top N.
- Reuse the existing cross-language sitelink + fetch machinery.
- Re-run the topic heatmap on the new sample. If the ordering replicates,
  the finding isn't Vital-Articles-specific. If it doesn't, something
  interesting is going on.
- **Data-size caveat.** The en.wikipedia pageview dumps are large
  (100M+ articles × 60 months); need to think about how to handle this
  without re-running the full fetcher.

### 4. Within-language topic×decline interaction

**Question.** The topic heatmap (chart 08) shows that the *rank* ordering
of topic decline is the same across languages. But are the *magnitudes*
driven by language-level factors or topic-level factors? Does the
"Math/Physical sciences/Technology" stripe of decline get steeper in
languages with higher overall decline, or do all languages show roughly
the same per-topic delta from their baseline?

**What this would test.** Whether the language-level effect and the
topic-level effect are additive (same topic shape, different language
intercept) or multiplicative (big-decline languages lose even more on
the STEM topics). The distinction matters for any policy recommendation.

**Approach.** Mixed-effects or two-way ANOVA with (language, topic) on
per-article log_ratio. Already partly captured in the pooled regression
(section `Per-language aggregates`), but not visualized as an
interaction plot.

## Anti-follow-ups (explicitly parked)

- ~~LLM-adoption-market-size scatter.~~ Independent per-country
  ChatGPT adoption data is too sparse and too confounded with methodology
  (traffic share vs user share vs survey adoption) to be worth pursuing
  as a quantitative variable. Keep the narrative caveat about Japan being
  the one clean A-category data point.
- ~~Multivariate sensitivity-to-spec analysis.~~ Already done — the
  substantive-edit filter rerun (2026-04-23) covered the biggest source
  of spec sensitivity. Further robustness checks are diminishing returns.
