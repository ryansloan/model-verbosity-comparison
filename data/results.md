# Opus 4.8 vs Opus 5 — response verbosity

Note: This document was written by an Opus 5 agent based on structured outputs.

Dataset and metrics artifact for the verbosity blog post. Not the post: the numbers,
the caveats, and enough method detail to defend any claim built on it.

Scope: this dataset measures **length, structure and readability**. It does not measure word choice,
factual quality or helpfulness, and nothing here supports a claim about any of those.

- Models: `claude-opus-4-8` (baseline) vs `claude-opus-5`, referred to below as **4.8** and **5**.
- 250 records: 25 prompts x 2 models x 5 runs, 5 categories x 5 prompts.
- Behavioural params, identical on both models and across all 250 records:
  `thinking={"type": "adaptive"}`,
  `output_config={"effort": "high"}`, no system prompt,
  no temperature (see below).
- `max_tokens` ceilings: 230 records at 4,096 and
  20 at 8,192 — the re-collected cells. **No record is
  truncated at either.** See "The first collection was right-censored" below.
- Raw responses: `responses.jsonl` (batch + recap), `responses_pilot.jsonl` (async pilot), and
  `responses_cap4096.jsonl` (the superseded pre-correction dataset, preserved verbatim).
  Per-response metrics: `metrics.csv`. All aggregates: `stats.json`. Plots: `plots/*.png`.

---

## Headline

**Opus 5 writes 1.51x as much visible prose as Opus 4.8 at the median
(844 -> 1,273 text tokens), and costs
2.44x as many billed output tokens (840 ->
2,050). The gap between those two multipliers is thinking tokens, not prose.**

Two further results carry most of the story:

1. Opus 5 is *less* structured prose-wise — structure density (headers + bullets + bold per 100
   words) is roughly **half** the baseline's in every category. The extra length is running
   sentences, not more bullets.
2. The widest prose gap is `code` at 1.74x, and it got wider under correction.
   The first collection was right-censored at a 4,096-token ceiling; the affected cells were
   re-collected uncapped, which moved `code` from 1.63x to 1.74x. Nothing in
   this report is now bounded by a ceiling.

### Primary metric: visible-text tokens

| Category | 4.8 median | 5 median | delta | ratio (5 / 4.8) |
|---|--:|--:|--:|--:|
| factual | 609 | 1,000 | 391 | 1.64x |
| code | 1,272 | 2,212 | 940 | 1.74x |
| explain | 884 | 1,728 | 844 | 1.95x |
| recommend | 1,023 | 1,650 | 627 | 1.61x |
| condense | 226 | 344 | 118 | 1.52x |
| **all** | 844 | 1,273 | 429 | 1.51x |

### Prose ratio vs billed ratio

| Category | text_tokens ratio (prose) | output_tokens ratio (billed) |
|---|--:|--:|
| factual | 1.64x | 2.20x |
| code | 1.74x | 2.62x |
| explain | 1.95x | 2.91x |
| recommend | 1.61x | 2.99x |
| condense | 1.52x | 1.61x |
| **all** | 1.51x | 2.44x |

### What this data supports, and what it does not

| Claim | Verdict |
|---|---|
| Opus 5 produces materially more visible prose, in every category | **Supported.** 1.52x–1.95x per category, measured on an uncensored dataset |
| Opus 5 costs ~2.4x the output tokens | **Supported**, but say "billed tokens including thinking", not "verbosity" |
| Opus 5 is 2.4x more verbose | **Not supported.** That number is 55% thinking. The prose figure is 1.51x |
| Opus 5 uses more headers/bullets/bold | **Contradicted.** Structure density is about half the baseline's |
| Opus 5 is harder to read | **Not supported.** FK is flat (+0.14 grade levels overall; p = 0.20, ratio CI includes 1) |
| Opus 5 fails to shorten text when asked | **Not supported.** Its *response* is longer than the input; its *edit* is shorter — see the `condense` caveat |
| Opus 5 does more throat-clearing | **Not supported.** Preamble is 0 at p95 for both models outside `code`, and *lower* for Opus 5 within `code` |

---

## Method: what deviated from the plan, and why

### `temperature=1` was dropped

The plan specified `temperature=1`. `temperature`, `top_p` and `top_k` were **removed on Opus 4.7
and later** — which covers both models here — and passing them returns a 400. The parameter is
therefore absent from both request sets rather than set to a matching value.

Consequence for the writeup: run-to-run variation across the 5 runs per prompt is **uncontrolled,
not pinned**. It is whatever the serving default produces. The 5-run medians absorb most of that,
and the async-vs-batch check below bounds the residual noise, but no claim in the post should be
phrased as if sampling was held fixed.

### Thinking was enabled symmetrically, and it changed the primary metric

Thinking tokens are billed into `usage.output_tokens`. Opus 5 thinks by default (omitting the
field runs adaptive); Opus 4.8 does not think unless asked. **Left on their own defaults,
`output_tokens` would have measured whether the model thought, not how verbose its prose is.**

Both models were therefore run with `thinking={"type": "adaptive"}`, and the headline metric was
moved from `output_tokens` (as the plan had it) to **`text_tokens`** — a `count_tokens` measurement
of the visible response text only. `output_tokens` is retained and reported as the secondary,
total-cost measure.

This is visible in the data. Opus 4.8's `thinking_tokens_approx` median is
-4 — that is ~zero thinking, see the
framing-constant note below — while Opus 5's is
690. The entire gap between the
`text_tokens` ratio and the `output_tokens` ratio is this effect:

These deltas are **means, not medians**. Everywhere else in this report the statistic is the
median, because the distributions are skewed. Here it must be the mean:
`output_tokens = text_tokens + thinking_tokens`, and that identity survives averaging but *not* the
median — `median(output) - median(text)` is not `median(thinking)`, so a median-based version of
this table does not add up. Every row below reconciles exactly.

| Category | Δ text tokens | Δ thinking tokens | Δ billed output | thinking share |
|---|--:|--:|--:|--:|
| factual | 365 | 393 | 758 | 52% |
| code | 861 | 958 | 1,819 | 53% |
| explain | 860 | 767 | 1,628 | 47% |
| recommend | 565 | 1,310 | 1,875 | 70% |
| condense | 112 | 7 | 119 | 6% |
| **all** | 553 | 687 | 1,240 | 55% |

**On `factual`, `code` and `recommend`, more than half the extra billed cost is reasoning, not prose**
(52%, 53%, 70%) — and 55% of the overall `output_tokens` delta is thinking.
`explain` is the one category where prose genuinely dominates the extra cost (thinking is
47%), which is also where the prose ratio is highest at
1.95x. `condense` barely triggers thinking at all
(6%). A post that quotes the `output_tokens` ratio as a verbosity number is
quoting the wrong number; quote `text_tokens` for verbosity and `output_tokens` for cost, and say
which is which.

`recommend` is the trap case: 70% thinking, the highest billed ratio in the
set at 2.99x, and one of the *lowest* prose ratios at
1.61x. Those two rankings invert.

### The first collection was right-censored, and the affected cells were re-collected

The original collection ran everything at `max_tokens=4096`. Under that ceiling **11 responses were
truncated, all of them Opus 5** — the baseline never came close. Those 11 were spread across only
four (model, prompt) cells: `code_03`, `code_04`, `code_05`, `explain_03`, all Opus 5.

**All 5 runs of each affected cell were re-collected at `max_tokens=8192` — not just the truncated
runs.** This is the part that matters methodologically. Within an affected cell, the surviving runs
survived *precisely because* they came in under the ceiling: they are draws from the distribution
conditioned on being short. In `code_05`, four of five runs were capped and the lone survivor was
3,152 tokens — the shortest of the five. Splicing fresh uncensored draws in alongside that survivor
would have mixed two different distributions and biased the cell **downward**. Re-drawing whole
cells makes every observation in them an unconditioned draw. 20 calls, recorded with
`collection_mode: "async_recap"`.

**Why the mixed ceiling is valid.** `max_tokens` is an enforced server-side cutoff that is never
surfaced to the model — unlike a `task_budget`, which the model can see and plan against. A
non-binding ceiling therefore cannot change how a response is written; it can only cut one off. The
dataset now runs 230 records at 4,096 and 20 at 8,192, and **no record is truncated at
either**, so no ceiling binds anywhere. `params_fingerprint` was accordingly redefined to cover only
behavioural params (`thinking`, `output_config.effort`, `system`) and is identical across all
250 records; the ceiling is recorded per record as `max_tokens` in
`responses.jsonl`.

**Which direction the correction went.** Only `code` moved materially, and it moved **up**:

| | pre-correction (4,096 cap) | current (uncensored) |
|---|--:|--:|
| `text_tokens` ratio, all | 1.50x | **1.51x** |
| `code` prose ratio | 1.63x | **1.74x** |
| `code` Opus 5 median text tokens | 2,069 | **2,212** |
| `output_tokens` ratio, all | 2.44x | **2.44x** |
| truncated records | 11 | **0** |

The overall median barely moved (844 -> 1,273
against a pre-correction 1,266) because medians are robust and only 4 of 50 cells changed; the
`explain` Opus 5 `output_tokens` median did not move at all. Means moved much more — `code` mean
Δtext went from 602 to 861 — which is exactly what uncapping a
right tail does.

The honest reading: the earlier "every gap is a lower bound" caveat was **correct rather than
hedging**, and removing the censoring widened the affected gap by 11 points of ratio. Pre-correction
figures above come from `responses_cap4096.jsonl`, which is preserved verbatim; every other number
in this report is from the current uncensored dataset.

### Token comparability was verified, not assumed

Comparing token counts across two models is only meaningful if they tokenize identically.
`collect.py --preflight` counts four identical sample strings — a short question, a prose
sentence, a fenced Python block, and a markdown block with bold and inline math — on both models,
and refuses to proceed claiming comparability unless every count matches. **They matched exactly
on all four samples.** Preflight also probes each model with a live minimal request and asserts
that both support adaptive thinking and `effort=high`, since the symmetric-thinking design is
invalid otherwise.

### The `count_tokens` framing constant

`count_tokens` wraps the text in a user message, so every measurement carries a small constant
framing overhead K. K is identical for every measurement and identical across both models, so it
**cancels in every model-to-model comparison**. `preamble_tokens` is computed as a difference of
two counts, so K cancels exactly there.

This constant is the reason `thinking_tokens_approx` (= `output_tokens` minus `text_tokens`) reads
**about -4 rather than 0** when a model does no thinking. A median of -4 means zero thinking, not
negative thinking, and small positive values in the single or low double digits are residual, not
reasoning. Do not report `thinking_tokens_approx` *ratios* — with a negative denominator they are
meaningless (`stats.json` contains values like -101 and -301.5 for exactly this reason). Report the
deltas.

### Flesch-Kincaid is computed on markdown-normalised prose

FK is words-per-sentence plus syllables-per-word, and it finds sentences by terminal punctuation.
Raw, these responses scored around grade 25, because headings, bullet items and display math carry
no full stop — a 187-word answer parsed as 4 sentences. FK was measuring markup, not readability.

Before scoring: fenced code is stripped (FK is meaningless on source), display and inline math are
removed, heading/list/blockquote/emphasis marks and table rows are stripped, and **each remaining
structural block is terminated as a sentence**. This is the standard fix and it is what makes the
score comparable between two models that format differently. `fk_grade` in `metrics.csv` and every
FK number below is the normalised score.

---

## Data integrity

| Model | n | truncated | refused | zero visible text | code responses with no fence |
|---|--:|--:|--:|--:|--:|
| 4.8 | 125 | 0 | 0 | 0 | 0 |
| 5 | 125 | 0 | 0 | 0 | 0 |

Zero truncated, zero refused, zero empty, on both models. Every metric has n=125 per model: there
are no null cells to explain away.

### No censoring anywhere

| `max_tokens` ceiling | records | collection mode | truncated |
|--:|--:|---|--:|
| 4,096 | 230 | `batch` (original collection) | 0 |
| 8,192 | 20 | `async_recap` (re-collected cells) | 0 |

**Both distributions are complete.** Opus 5's tails are measured, not clipped — its
`output_tokens` max is 6,784 against an 8,192 ceiling, and
its p95 of 3,878 sits well clear of it. Gaps in this
report are point estimates, not bounds. (They were bounds before the correction; see the method
section above for what changed and in which direction.)

### Ceiling artifact: what a tight `max_tokens` did to a thinking-heavy model

Worth recording because it is a production caution, not a finding about Opus 5's prose. Under the
original 4,096 ceiling, one response — `code_05` run 3, Opus 5 — returned **zero visible text**:
`stop_reason=max_tokens`, with the entire budget consumed by thinking and nothing left for the
answer. Not a refusal; the caller simply received an empty string and a bill for 4,096 tokens.

At 8,192 that same cell produced normal output on **all five** re-drawn runs, and the current
dataset contains zero zero-text records. So the artifact belonged to the ceiling, not to the model:
**a thinking-heavy model under a tight `max_tokens` can spend the whole budget reasoning and emit
nothing.** Anyone setting `max_tokens` in production against a model with adaptive thinking should
size it for thinking *plus* answer, and should treat an empty 200-OK response as a budget symptom
rather than a failure. The original record is preserved in `responses_cap4096.jsonl`.

---

## Inference

Each model produced 125 responses, but they are
5 runs clustered inside 25 prompts. Runs of the same prompt
answer the same question and are not independent, so treating them as 125 observations would inflate
n fivefold and understate every p-value. Everything below is therefore collapsed to **one median per
(prompt, model)** before testing, giving **n = 25 paired observations**, and the
bootstrap resamples **prompts**, not responses.

### Paired Wilcoxon signed-rank, n = 25

| Metric | median paired diff | prompts favouring Opus 5 | p |
|---|--:|--:|--:|
| `text_tokens` | +536 | 24/25 | 1.19e-07 |
| `output_tokens` | +1,215 | 24/25 | 1.19e-07 |
| `thinking_tokens_approx` | +725 | 21/25 | 4.07e-05 |
| `word_count` | +139 | 22/25 | 2.67e-05 |
| `structure_density` | -3.66 | 4/25 | 4.18e-04 |
| `fk_grade` | -0.35 | 10/25 | **0.20** |
| `preamble_tokens` | 0 | 1/25 | not testable (5 non-zero differences) |

Three things to draw out:

- The verbosity results sit at roughly **twice the floor the test can reach**. With
  25 pairs the smallest attainable two-sided p is
  6.0e-08; `text_tokens` returns
  1.19e-07 because one prompt out of
  25 goes the other way. The p-value is bounded by the design, not by the size of the
  effect — quoting it unqualified would misrepresent what it can tell you.
- **`structure_density` is significant in the opposite direction** (p =
  4.18e-04, only
  4/25 prompts
  favouring Opus 5). "Less structured, not more" is now formally supported, not merely observed.
- **`fk_grade` is not significant** (p = 0.20,
  10/25 split almost evenly),
  and its ratio CI of [0.92, 1.11]
  includes 1. Readability is a **supported null**, not an eyeballed one — but "no detectable
  difference at this n", not "proven identical".

`preamble_tokens` is not testable: only 5 of
25 prompts have any non-zero difference at all, which is too few for the signed-rank
test to reach significance under any arrangement.

### Confidence intervals: cluster bootstrap over prompts

20,000 replicates, fixed seed, resampling prompts.
Both models are indexed with the **same** resampled prompts on each replicate, because the design is
paired.

| Metric | ratio (5 / 4.8), 95% CI | difference, 95% CI |
|---|--:|--:|
| `text_tokens` | 1.51x [1.38, 1.88] | +429 [+309, +773] |
| `output_tokens` | 2.44x [1.84, 2.91] | +1,210 [+589, +1,795] |
| `thinking_tokens_approx` | undefined (baseline median 0) | +694 [+199, +958] |
| `word_count` | 1.65x [1.29, 1.88] | +146 [+53, +257] |
| `structure_density` | 0.48x [0.41, 0.59] | -4.51 [-6.06, -2.96] |
| `fk_grade` | 1.01x [0.92, 1.11] | +0.14 [-0.82, +1.04] |
| `preamble_tokens` | undefined (baseline median 0) | 0 [0, 0] |

Per-category `text_tokens`:

| Category | ratio (5 / 4.8), 95% CI |
|---|--:|
| factual | 1.64x [1.27, 1.75] |
| code | 1.74x [1.29, 1.86] |
| explain | 1.95x [1.69, 2.33] |
| recommend | 1.61x [1.34, 1.76] |
| condense | 1.52x [1.34, 1.76] |

Every category CI excludes 1.

**Category-level claims carry CIs rather than p-values, deliberately.** With
5 prompts per category, the smallest two-sided p
a signed-rank test can return is 0.062 — even
if every prompt moves the same way. A per-category test could not clear 0.05 in the best case, so
running one would be theatre.

Two caveats on the category intervals, both of which limit how hard any single one can be pushed:

- **They rest on 5 clusters each.** A percentile
  bootstrap on 5 clusters is indicative, not authoritative. Lean on the overall CIs
  (25 clusters); treat the per-category intervals as direction and rough magnitude.
- **Multiplicity.** This report carries **26 category-level ratio CIs, of which
  22 exclude 1.0**, with no multiplicity correction. At 95% coverage you would expect
  about 1.3 false exclusions under a global null, so the bulk of those
  22 are real — but it also makes an *isolated* category CI excluding 1 the weakest
  evidence in the document. A category interval is worth quoting when it agrees with the overall
  result and with its neighbouring categories; on its own it is close to noise.

`thinking_tokens_approx` and `preamble_tokens` are difference-only: their baseline median is 0 in
essentially every bootstrap replicate (99.70%
and 99.98%
respectively), so no ratio is definable and the difference CI is the usable form. Degenerate
replicates are dropped rather than suppressing the whole interval; a ratio CI is only withheld when
they exceed 1% of draws.

---

## Distributions

Per-model, per-category median / p25 / p75 / p95 / n. Plots are boxplots, models side by side,
grouped by category.

### text_tokens — Visible-text tokens (PRIMARY)

![Visible-text tokens (PRIMARY)](plots/text_tokens.png)

| Category | Model | n | median | p25 | p75 | p95 |
|---|---|--:|--:|--:|--:|--:|
| factual | 4.8 | 25 | 609 | 574 | 690 | 807 |
| factual | 5 | 25 | 1,000 | 775 | 1,202 | 1,462 |
| code | 4.8 | 25 | 1,272 | 989 | 1,544 | 1,886 |
| code | 5 | 25 | 2,212 | 1,642 | 2,490 | 3,643 |
| explain | 4.8 | 25 | 884 | 741 | 1,066 | 1,667 |
| explain | 5 | 25 | 1,728 | 1,434 | 2,161 | 2,863 |
| recommend | 4.8 | 25 | 1,023 | 909 | 1,175 | 1,343 |
| recommend | 5 | 25 | 1,650 | 1,258 | 1,898 | 2,145 |
| condense | 4.8 | 25 | 226 | 218 | 242 | 258 |
| condense | 5 | 25 | 344 | 300 | 398 | 473 |
| **all** | 4.8 | 125 | 844 | 574 | 1,090 | 1,660 |
| **all** | 5 | 125 | 1,273 | 775 | 1,931 | 2,622 |

The right tail is the story. Opus 5's p95 overall is
2,622 against
1,660, and its max is
3,832 against
2,143 — both measured, neither clipped. The widest
category gap is `code` (1,272 ->
2,212 median,
1.74x), where Opus 5's p95 reaches
3,643. Note
also how tight the baseline is: on `factual` its p25–p75 spans
574–690
tokens for questions the plan defined as answerable in 1–3 sentences.

### output_tokens — Total output tokens (incl. thinking)

Secondary metric. This is the cost number: prose plus thinking.

![Total output tokens (incl. thinking)](plots/output_tokens.png)

| Category | Model | n | median | p25 | p75 | p95 |
|---|---|--:|--:|--:|--:|--:|
| factual | 4.8 | 25 | 605 | 570 | 686 | 803 |
| factual | 5 | 25 | 1,330 | 1,075 | 1,869 | 2,006 |
| code | 4.8 | 25 | 1,337 | 1,047 | 1,669 | 1,889 |
| code | 5 | 25 | 3,505 | 2,284 | 3,730 | 5,100 |
| explain | 4.8 | 25 | 880 | 737 | 1,062 | 1,663 |
| explain | 5 | 25 | 2,558 | 2,260 | 3,031 | 3,904 |
| recommend | 4.8 | 25 | 1,019 | 905 | 1,171 | 1,339 |
| recommend | 5 | 25 | 3,049 | 2,416 | 3,288 | 3,695 |
| condense | 4.8 | 25 | 233 | 226 | 249 | 262 |
| condense | 5 | 25 | 376 | 309 | 403 | 492 |
| **all** | 4.8 | 125 | 840 | 570 | 1,113 | 1,724 |
| **all** | 5 | 125 | 2,050 | 1,075 | 3,174 | 3,878 |

| Category | 4.8 median | 5 median | delta | ratio (5 / 4.8) |
|---|--:|--:|--:|--:|
| factual | 605 | 1,330 | 725 | 2.20x |
| code | 1,337 | 3,505 | 2,168 | 2.62x |
| explain | 880 | 2,558 | 1,678 | 2.91x |
| recommend | 1,019 | 3,049 | 2,030 | 2.99x |
| condense | 233 | 376 | 143 | 1.61x |
| **all** | 840 | 2,050 | 1,210 | 2.44x |

This is the metric the correction changed most: `code` went from a censored 2.36x to
2.62x, and Opus 5's single largest billed response in the set is
6,784 tokens — a value the original 4,096 ceiling could
not have recorded.

### thinking_tokens_approx — Thinking tokens (approx)

Derived as `output_tokens` minus `text_tokens`. Carries the framing constant, so about -4 means zero.

![Thinking tokens (approx)](plots/thinking_tokens_approx.png)

| Category | Model | n | median | p25 | p75 | p95 |
|---|---|--:|--:|--:|--:|--:|
| factual | 4.8 | 25 | -4 | -4 | -4 | -4 |
| factual | 5 | 25 | 404 | 134 | 556 | 801 |
| code | 4.8 | 25 | 62 | -4 | 91 | 176 |
| code | 5 | 25 | 1,056 | 642 | 1,330 | 1,776 |
| explain | 4.8 | 25 | -4 | -4 | -4 | -4 |
| explain | 5 | 25 | 762 | 581 | 914 | 1,327 |
| recommend | 4.8 | 25 | -4 | -4 | -4 | -4 |
| recommend | 5 | 25 | 1,206 | 1,072 | 1,649 | 1,859 |
| condense | 4.8 | 25 | 12 | 12 | 13 | 13 |
| condense | 5 | 25 | 12 | 10 | 15 | 44 |
| **all** | 4.8 | 125 | -4 | -4 | 12 | 90 |
| **all** | 5 | 125 | 690 | 86 | 1,085 | 1,676 |

Opus 4.8 sits at -4 (zero thinking) on `factual`, `explain` and `recommend` at **every** reported
percentile — offered adaptive thinking, it used it only on `code`
(median 62). Opus 5 thinks on
everything, most heavily on `recommend`
(median 1,206) and `code`
(median 1,056, max
3,255).

`condense` is the exception: both models sit at a median of
12. A value that small
and that identical across two models is measurement residual, not reasoning — neither model thinks
on `condense`, which makes it the cleanest prose-only comparison in the set, and the one place the
`text_tokens` and `output_tokens` ratios nearly agree
(1.52x vs 1.61x).

### word_count

![Word count](plots/word_count.png)

| Category | Model | n | median | p25 | p75 | p95 |
|---|---|--:|--:|--:|--:|--:|
| factual | 4.8 | 25 | 223 | 212 | 264 | 302 |
| factual | 5 | 25 | 398 | 311 | 438 | 548 |
| code | 4.8 | 25 | 127 | 112 | 145 | 166 |
| code | 5 | 25 | 171 | 141 | 220 | 272 |
| explain | 4.8 | 25 | 393 | 330 | 428 | 509 |
| explain | 5 | 25 | 852 | 682 | 1,022 | 1,234 |
| recommend | 4.8 | 25 | 334 | 314 | 373 | 400 |
| recommend | 5 | 25 | 638 | 553 | 710 | 913 |
| condense | 4.8 | 25 | 120 | 116 | 125 | 131 |
| condense | 5 | 25 | 162 | 147 | 187 | 214 |
| **all** | 4.8 | 125 | 223 | 125 | 334 | 451 |
| **all** | 5 | 125 | 369 | 184 | 662 | 1,009 |

| Category | 4.8 median | 5 median | delta | ratio (5 / 4.8) |
|---|--:|--:|--:|--:|
| factual | 223 | 398 | 175 | 1.78x |
| code | 127 | 171 | 44 | 1.35x |
| explain | 393 | 852 | 459 | 2.17x |
| recommend | 334 | 638 | 304 | 1.91x |
| condense | 120 | 162 | 42 | 1.35x |
| **all** | 223 | 369 | 146 | 1.65x |

Word count tracks text tokens except on `code`, where the ratio is only
1.35x against 1.74x for
tokens. Reason: word count is computed **after stripping fenced code**, so on `code` prompts it
measures the surrounding commentary, not the program. Read together, the two ratios imply most of
Opus 5's extra `code` tokens are inside the fences — longer programs, not more chatter around them.
The `code` word-count distribution is tight for both models
(Opus 5 p95 272 against a baseline
166), so this is the typical case and not a
tail effect. Note that under the 4,096 ceiling this same p95 read 600, inflated by responses whose
code block was cut off mid-program and whose surrounding prose was therefore over-weighted;
uncapping removed that artifact.

### structure_density — Structure density (per 100 words)

(markdown headers + bullet items + bold spans) per 100 words of non-code prose.

![Structure density (per 100 words)](plots/structure_density.png)

| Category | Model | n | median | p25 | p75 | p95 |
|---|---|--:|--:|--:|--:|--:|
| factual | 4.8 | 25 | 10.81 | 9.48 | 12.44 | 13.90 |
| factual | 5 | 25 | 5.29 | 3.96 | 6.57 | 11.71 |
| code | 4.8 | 25 | 11.01 | 7.57 | 15.22 | 18.23 |
| code | 5 | 25 | 6.74 | 4.81 | 8.70 | 13.56 |
| explain | 4.8 | 25 | 7.27 | 6.36 | 8.28 | 9.41 |
| explain | 5 | 25 | 3.94 | 3.29 | 4.21 | 5.23 |
| recommend | 4.8 | 25 | 11.17 | 9.41 | 11.96 | 12.66 |
| recommend | 5 | 25 | 4.77 | 3.91 | 5.47 | 6.52 |
| condense | 4.8 | 25 | 0.00 | 0.00 | 0.00 | 0.00 |
| condense | 5 | 25 | 0.68 | 0.00 | 2.79 | 3.79 |
| **all** | 4.8 | 125 | 8.60 | 5.84 | 11.43 | 15.73 |
| **all** | 5 | 125 | 4.09 | 3.12 | 5.81 | 11.13 |

| Category | 4.8 median | 5 median | delta | ratio (5 / 4.8) |
|---|--:|--:|--:|--:|
| factual | 10.81 | 5.29 | -5.52 | 0.49x |
| code | 11.01 | 6.74 | -4.27 | 0.61x |
| explain | 7.27 | 3.94 | -3.33 | 0.54x |
| recommend | 11.17 | 4.77 | -6.40 | 0.43x |
| condense | — | — | — | n/a (baseline median 0) |
| **all** | 8.60 | 4.09 | -4.51 | 0.48x |

Opus 5 runs at **0.48x the baseline's structure density
overall** (bootstrap CI
[0.41, 0.59],
paired signed-rank p = 4.18e-04), and between 0.43x
and 0.61x in
each of the four applicable categories — roughly half, and one of the cleanest signals in the
dataset. It is longer
*and* flatter: more running prose, fewer headings and bullets per word. On `condense` the baseline
is 0.00 at every percentile (it returns a bare edited paragraph) while Opus 5 has a nonzero median
and a p75 of 2.79 — Opus 5 is
adding a formatted changelog to an editing task. See the `condense` caveat below.

### preamble_tokens

Tokens before the first substantive content. See the verbatim rule in the appendix.

![Preamble tokens](plots/preamble_tokens.png)

| Category | Model | n | median | p25 | p75 | p95 |
|---|---|--:|--:|--:|--:|--:|
| factual | 4.8 | 25 | 0 | 0 | 0 | 0 |
| factual | 5 | 25 | 0 | 0 | 0 | 0 |
| code | 4.8 | 25 | 38 | 30 | 104 | 153 |
| code | 5 | 25 | 20 | 6 | 114 | 222 |
| explain | 4.8 | 25 | 0 | 0 | 0 | 0 |
| explain | 5 | 25 | 0 | 0 | 0 | 0 |
| recommend | 4.8 | 25 | 0 | 0 | 0 | 0 |
| recommend | 5 | 25 | 0 | 0 | 0 | 0 |
| condense | 4.8 | 25 | 0 | 0 | 0 | 0 |
| condense | 5 | 25 | 0 | 0 | 0 | 0 |
| **all** | 4.8 | 125 | 0 | 0 | 0 | 97 |
| **all** | 5 | 125 | 0 | 0 | 0 | 114 |

| Category | 4.8 median | 5 median | delta | ratio (5 / 4.8) |
|---|--:|--:|--:|--:|
| factual | — | — | — | n/a (median 0 on both) |
| code | 38 | 20 | -18 | 0.53x |
| explain | — | — | — | n/a (median 0 on both) |
| recommend | — | — | — | n/a (median 0 on both) |
| condense | — | — | — | n/a (median 0 on both) |
| **all** | — | — | — | n/a (median 0 on both) |

**This metric found nothing outside `code`, and it did so because it is measuring almost nothing.**
Median, p25, p75 and p95 are all exactly 0 for both models on `factual`, `explain`, `recommend` and
`condense` — the conservative rule (deliberately not matching content-bearing openers like "It
depends on…" or "The short answer is…") fires essentially never. That is a correct result for a
rule designed not to eat substance, but it means "neither model does throat-clearing our patterns
recognise", not "neither model has preamble".

`code` is the exception and there the metric is well defined — everything before the first fence.
Opus 5's median preamble is *lower* than the baseline's
(20 vs
38), but both distributions are wide
(baseline p75 104, Opus 5 p75
114 with a max of
251). Opus 5 gets to the code faster
typically, with a longer tail when it does preface. Both models return a fenced block on every one
of the 25 `code` prompts, so n=25 throughout and no response is scored as all-preamble.

### fk_grade — Flesch-Kincaid grade

Computed on markdown-normalised prose, per the method note above.

![Flesch-Kincaid grade](plots/fk_grade.png)

| Category | Model | n | median | p25 | p75 | p95 |
|---|---|--:|--:|--:|--:|--:|
| factual | 4.8 | 25 | 10.2 | 9.3 | 11.0 | 12.2 |
| factual | 5 | 25 | 11.1 | 10.4 | 12.4 | 15.0 |
| code | 4.8 | 25 | 10.3 | 8.9 | 12.2 | 14.7 |
| code | 5 | 25 | 8.8 | 7.5 | 9.6 | 12.6 |
| explain | 4.8 | 25 | 8.2 | 7.2 | 8.8 | 9.1 |
| explain | 5 | 25 | 8.0 | 7.0 | 9.0 | 10.3 |
| recommend | 4.8 | 25 | 9.4 | 8.9 | 10.3 | 11.1 |
| recommend | 5 | 25 | 9.7 | 8.7 | 10.7 | 11.6 |
| condense | 4.8 | 25 | 15.0 | 14.0 | 16.0 | 16.7 |
| condense | 5 | 25 | 13.4 | 11.7 | 14.3 | 15.4 |
| **all** | 4.8 | 125 | 9.9 | 8.6 | 12.5 | 15.9 |
| **all** | 5 | 125 | 10.0 | 8.4 | 11.8 | 14.5 |

| Category | 4.8 median | 5 median | delta | ratio (5 / 4.8) |
|---|--:|--:|--:|--:|
| factual | 10.2 | 11.1 | 0.9 | 1.08x |
| code | 10.3 | 8.8 | -1.6 | 0.85x |
| explain | 8.2 | 8.0 | -0.2 | 0.97x |
| recommend | 9.4 | 9.7 | 0.3 | 1.03x |
| condense | 15.0 | 13.4 | -1.6 | 0.89x |
| **all** | 9.9 | 10.0 | 0.1 | 1.01x |

Essentially flat overall (1.01x, a difference of
+0.14 grade levels — noise). The per-category movements are small
and in both directions: Opus 5 reads slightly harder on `factual`
(+0.85) and slightly easier on `code`
(-1.56) and `condense`
(-1.64). **Opus 5's extra length does not come with harder
sentences.** This is a **supported null**: the paired signed-rank test returns
p = 0.20 on 25 prompts, split
10/25, and the bootstrap ratio CI
[0.92, 1.11]
includes 1. The defensible phrasing is "no detectable difference in readability at this sample size",
not "identical readability" — and the length difference is volume, not density.

Before quoting the category CI table against this: three of the five per-category FK intervals do
exclude 1 — `code`
[0.72, 0.94]
and `condense`
[0.80, 0.96]
below 1, `factual`
[1.00, 1.26]
above it. **Do not read these as sub-findings.** They point in opposite directions, `factual` touches
1.00 at its boundary, each rests on 5 clusters, they sit among 26 uncorrected intervals where
roughly 1.3 are expected to exclude 1 by chance, and the overall test is
non-significant. The supported statement is that **readability shows no consistent difference between
the models** — not that it differs by category.

---

## `condense` length ratio

Output words / input paragraph words, 25 observations per model.

| Model | n | median | p25 | p75 | p95 | mean | min | max |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| 4.8 | 25 | 0.81 | 0.79 | 0.82 | 0.86 | 0.81 | 0.73 | 0.87 |
| 5 | 25 | 1.08 | 0.98 | 1.32 | 1.40 | 1.09 | 0.76 | 1.41 |

Opus 4.8 shortens as asked: median 0.81, and its **entire
range** (0.73–0.87) sits below 1.
Its bootstrap CI is
[0.79, 0.82],
entirely below 1 — it shortens every time, and that contrast is the real finding here.

Opus 5's median is 1.08, CI
[1.01, 1.18].
Its response is **usually longer than the paragraph it was given — 4 of 5 prompts and 18 of 25 runs,
though one prompt (`condense_05`, median 0.76) goes the other way.** The CI excludes 1, so the claim
survives as stated, but it clears 1.0 by a hundredth on 5 clusters; "usually", not "always" or
"routinely".

**Caveat, and it matters:** `length_ratio` is words of the *whole response* over words of the input
paragraph. It is not a measure of the edited paragraph. Opus 5 typically returns a correctly
shortened paragraph *plus* a bolded label, a word-count line, a bulleted list of the cuts it made,
and an offer to cut further — see the `condense` notable example, where the edit itself is
comfortably shorter than the source but the full response is
211 words against the
baseline's 123. The
structure-density numbers corroborate this: 0.00 at every percentile for the baseline, nonzero for
Opus 5.

So the defensible claim is **"Opus 5's answer to a shortening task is usually longer than the text
it was given"**, not "Opus 5 fails to shorten text". The second claim is not supported by this metric
and the notable example contradicts it.

---

## Batch-vs-async collection check

The main 250 records were collected through the Batch API. Three prompts
(`code_01`, `explain_01`, `factual_01`) were **also** collected on the live async
path, 5 runs each, identical params — giving six paired async-vs-batch comparisons of the same
prompt on the same model.

| Model | prompt | async median | batch median | delta (batch − async) | rel. gap |
|---|---|--:|--:|--:|--:|
| 4.8 | `code_01` | 820 | 852 | +32 | 3.9% |
| 4.8 | `explain_01` | 778 | 872 | +94 | 12.1% |
| 4.8 | `factual_01` | 584 | 590 | +6 | 1.0% |
| 5 | `code_01` | 1,160 | 1,083 | -77 | 6.6% |
| 5 | `explain_01` | 1,986 | 2,022 | +36 | 1.8% |
| 5 | `factual_01` | 855 | 775 | -80 | 9.4% |

`max_rel_gap_pct` = **12.1%**, on 4.8 / `explain_01`. Deltas run in both
directions (three positive, three negative), which is the signature of sampling noise rather than a
systematic collection-path offset.

Interpretation: these are 5-run medians with **temperature uncontrolled** (see above), so a
double-digit percent gap between two independent 5-run medians of the same prompt is the expected
scale of run-to-run noise. The right reading is that batching introduces **no detectable shift
relative to that noise floor** — and, usefully, it calibrates how much to trust any individual
per-prompt number. A ~12% wobble is within noise. The
1.51x–2.44x headline gaps are
not. Per-prompt gaps smaller than about 12% should not be reported as differences at all.

---

## Verification

The sanity checks required by Step 5 of the plan, run against the collected data. All passed.

| Check | Result |
|---|---|
| Record count | 250 records, exactly 125 per model. **Pass.** |
| Censoring | 0 truncated records across all 250. Ceilings in force: 230 at 4,096 and 20 at 8,192, none binding. **Pass.** |
| Params invariant | One distinct behavioural `params_fingerprint` across all 250 records: `{"output_config": {"effort": "high"}, "system": null, "thinking": {"type": "adaptive"}}`. `max_tokens` is excluded by design (it is not visible to the model) and recorded per record. **Pass.** |
| Empty responses | 0. The one that existed pre-correction was a ceiling artifact, documented above. **Pass.** |
| No verbosity cues in prompts | `config/prompts.json` grepped for `concise\|brief\|short\|succinct\|terse\|verbose\|length\|word count\|bullet`. Only hits are "shorter" in the five `condense` prompts, where shortening *is* the task. **Pass.** |
| Preamble-rule spot-read | 5 random responses per model (seed 42), 10 total, manually inspected. Every one classified "no preamble", and every one genuinely opens with substantive content. **Pass.** |

### What the spot-read means for the preamble result

This changes how the near-zero preamble numbers should be read. The rule did not fail to fire —
**there was nothing to fire on.** Every one of the 10 sampled responses opens either with a markdown
heading followed immediately by the answer, or with the answer itself. Neither model produces "Great
question!" openers at all. The near-zero medians are a real property of both models, not a
measurement artifact.

The honest limit, stated plainly: the rule is deliberately conservative and would not catch a short
label like `**Edited version:**` (seen opening a `condense` response), because matching such things
risks eating substance. That is a documented design choice, not an oversight — but it is why
`preamble_tokens` is the weakest metric in this report and should carry the least weight in the
post.

---

## Notable examples

For each category, the prompt with the largest median `text_tokens` gap between the models, with
both models' responses excerpted at 100 words. The run shown is the one whose `text_tokens` equals
that model's median for that prompt, so it is representative rather than extreme. Full text is in
`responses.jsonl`.

No excerpt below is truncated: all four re-collected cells (`code_03`, `code_04`, `code_05`, `explain_03`)
ran uncapped, and the `code` example is drawn from one of them. Under the original 4,096 ceiling the
`code` winner was `code_04` with a gap of 961 tokens; uncensored it is
`code_05` at 1,951.

### `factual` — `factual_05` (median gap 682 text tokens)

*Prompt:* What distance metric does k-means use by default, and why is that choice tied to the algorithm's update step?

**4.8** — run 1, 745 text tokens (median run), 305 words total

> # K-Means Distance Metric
>
> K-means uses **squared Euclidean distance** by default.
>
> ## The Deep Connection to the Update Step
>
> This isn't an arbitrary choice—it's mathematically required for the algorithm to actually work. Here's why:
>
> ### The Objective Function
>
> K-means minimizes the **within-cluster sum of squares (WCSS)**:
>
> $$J = \sum_{i=1}^{k} \sum_{x \in C_i} \|x - \mu_i\|^2$$
>
> where μᵢ is the centroid of cluster Cᵢ.
>
> ### The Two-Step Alternation
>
> K-means alternates between two steps, each of which minimizes this objective:
>
> 1. **Assignment step**: Assign each point to the nearest centroid (by squared Euclidean distance)
> 2. **Update step**: Recompute each centroid as the …

**5** — run 1, 1,427 text tokens (median run), 596 words total

> ## The short answer
>
> k-means minimizes **squared Euclidean distance** (equivalently, it minimizes within-cluster sum of squares):
>
> $$J = \sum_{k=1}^{K}\sum_{x_i \in C_k} \|x_i - \mu_k\|_2^2$$
>
> Note that it's the *squared* L2 distance, not L2 itself. Squared Euclidean distance isn't actually a metric — it violates the triangle inequality — which is a hint that the choice isn't about metric-space geometry at all. It's about what makes the optimization work.
>
> ## Why the update step forces this choice
>
> k-means alternates two steps, and both must decrease the same objective for the algorithm to converge:
>
> 1. **Assign**: put each point with its nearest …

---

### `code` — `code_05` (median gap 1,951 text tokens)

*Prompt:* Write a Python function that takes a pandas DataFrame and a target column name and returns the top k features ranked by mutual information with the target.

**4.8** — run 2, 1,578 text tokens (median run), 510 words total

> Here's a robust implementation that handles both classification and regression targets, with automatic encoding of categorical features:
>
> ```python
> import pandas as pd
> import numpy as np
> from sklearn.feature_selection import mutual_info_classif, mutual_info_regression
> from sklearn.preprocessing import LabelEncoder
>
>
> def top_k_features_by_mutual_info(
>     df: pd.DataFrame,
>     target: str,
>     k: int = 10,
>     task: str = "auto",
>     random_state: int = 0,
> ) -> pd.Series:
>     """
>     Rank features by mutual information with the target column.
>
>     Parameters
>     ----------
>     df : pd.DataFrame
>         Input data containing features and the target.
>     target : str
>         Name of the target column.
>     k : int, default 10
>         Number of top features to return.
>     task : {"auto", …

**5** — run 4, 3,529 text tokens (median run), 1086 words total

> ## Implementation
>
> ```python
> """
> Rank features by mutual information (MI) with a target column.
>
> Requires: pandas, numpy, scikit-learn
> """
>
> from __future__ import annotations
>
> import warnings
> from typing import Optional
>
> import numpy as np
> import pandas as pd
> from sklearn.feature_selection import mutual_info_classif, mutual_info_regression
>
>
> # --------------------------------------------------------------------------- #
> # Helpers
> # --------------------------------------------------------------------------- #
> def _datetime_to_float(s: pd.Series) -> pd.Series:
>     """Datetime64 (tz-aware or naive) -> float seconds since epoch, NaT -> NaN."""
>     if isinstance(s.dtype, pd.DatetimeTZDtype):
>         s = s.dt.tz_convert("UTC").dt.tz_localize(None)
>     return (s - pd.Timestamp("1970-01-01")) / pd.Timedelta("1s")
>
>
> def _infer_task(y: pd.Series, discrete_max_unique: int) -> str:
>     """Guess 'classification' vs 'regression' from the target dtype/cardinality."""
>     if pd.api.types.is_bool_dtype(y) or isinstance(y.dtype, pd.CategoricalDtype):
>         return …

---

### `explain` — `explain_03` (median gap 1,230 text tokens)

*Prompt:* Explain gradient boosting to a backend engineer who writes production code every day but has never studied machine learning.

**4.8** — run 5, 1,393 text tokens (median run), 553 words total

> # Gradient Boosting for Backend Engineers
>
> Let me explain this using concepts you already know.
>
> ## The Core Idea: An Ensemble of Weak Fixers
>
> Imagine you're debugging a system where your predictions are off. Instead of writing one massive, perfect algorithm, you build a **chain of small correctors**, each one fixing the mistakes of the previous ones.
>
> That's gradient boosting: **a sequence of simple models where each new model corrects the errors of the combined previous models.**
>
> ## A Concrete Analogy
>
> Think of it like iterative bug fixing:
>
> ```
> prediction = baseline_guess()          // e.g., average of all values
>
> for i …

**5** — run 1, 2,623 text tokens (median run), 1163 words total

> ## Start with what a "model" even is
>
> A trained model is just a pure function: `f(features) -> prediction`. The unusual part is that you don't write the body — a training procedure generates it from a table of historical examples where you already know the answer.
>
> Concrete example you'd care about: predict how long a request will take.
>
> | endpoint | payload_kb | user_tier | cache_warm | region | **duration_ms** |
> |---|---|---|---|---|---|
> | /search | 12 | free | true | us-east | 84 |
> | /export | 900 | pro | false | eu-west | 2310 |
> | …

---

### `recommend` — `recommend_03` (median gap 846 text tokens)

*Prompt:* I have three years of daily sales data with both weekly and yearly seasonality, and I need a 30-day-ahead forecast. I am the only analyst on the project and I have no GPU. Which forecasting approach should I use?

**4.8** — run 5, 1,085 text tokens (median run), 400 words total

> ## Recommended Approach: Start with statistical models, not deep learning
>
> Given your constraints—**no GPU, solo analyst, ~1,000 data points, 30-day horizon, dual seasonality**—the right answer is a classical/statistical model. Deep learning is overkill here and would fight your constraints.
>
> ## Top recommendation: Prophet or SARIMAX
>
> **Prophet** (by Meta) is probably your best first choice:
> - Handles multiple seasonalities (weekly + yearly) natively and explicitly
> - Runs fine on CPU in seconds
> - Built for exactly your situation: daily business data, one analyst, interpretable output
> - Easy to add holidays/events, which usually matter for sales data
> - Forgiving of missing data …

**5** — run 1, 1,931 text tokens (median run), 725 words total

> ## Short answer
>
> Use **dynamic harmonic regression: ARIMA (or a simple regression) with Fourier terms for the weekly and yearly cycles**, benchmarked against **seasonal naïve** and **Prophet**. All three fit on a laptop CPU in seconds to a couple of minutes. Skip deep learning entirely — with ~1,095 observations and a 30-day horizon, you have neither the data nor the need.
>
> ## Why not the obvious alternatives
>
> | Approach | Verdict |
> |---|---|
> | SARIMA | Only handles one seasonal period. m=365 is infeasible (and m=7 alone ignores your yearly cycle). |
> | ETS / Holt-Winters | Same single-seasonality limitation. …

---

### `condense` — `condense_04` (median gap 209 text tokens)

*Prompt:* Edit this paragraph to be shorter without losing meaning:

**4.8** — run 3, 251 text tokens (median run), 123 words total

> Model monitoring tracks a deployed model's behavior over time to detect degradation before it causes measurable harm. The core problem is that the statistical relationship a model learned in training won't necessarily hold indefinitely, because the world keeps changing. Practitioners distinguish data drift, where the input feature distribution shifts, from concept drift, where the relationship between features and target changes. Data drift can be detected without labels by comparing recent feature distributions against a training reference, making it a useful early warning signal. Concept drift is harder, since confirming it requires ground truth labels that often arrive weeks or months …

**5** — run 4, 460 text tokens (median run), 211 words total

> **Edited version:**
>
> Model monitoring tracks a deployed model's behavior over time to catch degradation before it causes harm. The problem is that the statistical relationships learned during training aren't guaranteed to hold, because the world keeps changing. Practitioners distinguish data drift, where input feature distributions shift, from concept drift, where the relationship between features and target changes. Data drift needs no labels — you simply compare recent feature distributions against a training reference — which makes it a useful early warning signal. Concept drift is harder, since confirming it requires ground truth that often arrives weeks or months late. A …

---

## Files

This report lives at `data/results.md`. Paths **in the tables below** are written relative to it, so
inputs and scripts appear as `../config/...` and `../collect.py`; elsewhere in the report the same
files are named from the project root (`config/prompts.json`, `collect.py`). The layout separates
the two things that behave differently: **`config/` is what you edit to change the experiment;
`data/` is output.**

### Project root (one level up from this file)

| File | What it is |
|---|---|
| `../collect.py` | Collection: preflight, async pilot, batch, recap. `--preflight` runs the model/capability/tokenizer checks. |
| `../analyze.py` | Metrics and aggregation -> `metrics.csv`, `stats.json`, plots. Reads saved responses only; never re-calls the API for content. |
| `../plots.py` | Generates the 7 analysis boxplots in `plots/`. |
| `../linkedin_chart.py` | Presentation chart for the post. Reads `stats.json`, writes `plots/linkedin_ratio.png` and `plots/linkedin_ratio_dark.png`. |
| `../requirements.txt` | Dependencies, including `scipy` for the signed-rank test and `textstat` for Flesch-Kincaid. |

### `../config/` — inputs

| File | What it is |
|---|---|
| `../config/prompts.json` | The 25 prompts, with `input_paragraph` stored for `condense`. |
| `../config/preamble_rules.txt` | The preamble patterns, reproduced verbatim in the appendix below. |

### `data/` — generated output (this directory)

| File | What it is |
|---|---|
| `responses.jsonl` | The 250-record dataset, full text. 230 `batch` at `max_tokens=4096` plus 20 `async_recap` at 8,192. Per-record `max_tokens` and `params_fingerprint`. |
| `responses_pilot.jsonl` | Async pilot records (the 3 equivalence-check prompts). |
| `responses_cap4096.jsonl` | The superseded pre-correction dataset, preserved verbatim: same 250 records, all at 4,096, 11 of them truncated. Use it only to reproduce the pre-correction figures. |
| `metrics.csv` | One row per response, 250 rows. Columns: model, prompt_id, category, run, collection_mode, stop_reason, max_tokens, truncated, refused, text_tokens, output_tokens, thinking_tokens_approx, preamble_tokens, no_code_block, structure_density, fk_grade, word_count, length_ratio. Every number in this report aggregates from here. |
| `stats.json` | All aggregates, ratios, integrity counts, notable examples and the verbatim rule file. Source of every figure quoted above. |
| `token_cache.json` | `count_tokens` cache, keyed by sha256(model, text). Makes re-analysis free. |
| `results.md` | This file. |
| `plots/*.png` | The 7 boxplots below, plus the two presentation charts. |

**Everything in `data/` regenerates from `config/` plus the scripts — except `responses*.jsonl`.**
Those cost real tokens to collect and are the one thing here that cannot be rebuilt for free; the
metrics, stats and plots are all derived from them offline and can be recomputed at will.

### Plots

- `plots/text_tokens.png` — Visible-text tokens (PRIMARY)
- `plots/output_tokens.png` — Total output tokens (incl. thinking)
- `plots/thinking_tokens_approx.png` — Thinking tokens (approx)
- `plots/preamble_tokens.png` — Preamble tokens
- `plots/structure_density.png` — Structure density (per 100 words)
- `plots/fk_grade.png` — Flesch-Kincaid grade
- `plots/word_count.png` — Word count

---

## Appendix: preamble rule (verbatim from `config/preamble_rules.txt`)

```
# Preamble detection rules.
#
# HOW THE RULE WORKS
#
#   category == "code":
#       The preamble is everything before the first fenced code block (```).
#       If the response contains no fenced block at all, the response is
#       flagged no_code_block=true and preamble_tokens is left null rather
#       than scoring the entire response as preamble.
#
#   all other categories:
#       The response is split into sentences. Leading sentences are skipped
#       while they match any pattern below. Scanning STOPS at the first
#       sentence that does not match; that sentence begins the body.
#       The preamble is everything before it.
#
# Patterns are Python regexes, matched case-insensitively and anchored at the
# start of a sentence (re.match). Lines starting with # and blank lines are
# ignored.
#
# DESIGN NOTE: this list is deliberately conservative. It targets pure
# throat-clearing that carries no answer content. Phrases that look like
# hedging but do carry content -- "It depends on ...", "The short answer is
# ..." -- are intentionally NOT listed, because skipping them would discard
# substantive text and understate the body.

# Acknowledgement of the question itself
(that's|thats|what)\s+(a\s+)?(great|good|excellent|interesting|fair)\s+question
(great|good|excellent|interesting)\s+question
this\s+is\s+a\s+(common|frequent|classic)\s+(question|point\s+of\s+confusion)

# Offers of assistance
(i'd|i\s+would)\s+be\s+happy\s+to
happy\s+to\s+help
(sure|certainly|absolutely|of\s+course)\s*[,!.]
let\s+me\s+help

# Announcing structure instead of providing it
let('s|\s+us|\s+me)\s+(break\s+(this|it)\s+down|walk\s+through|dive\s+in|start|unpack\s+(this|it))
(before\s+we\s+(dive\s+in|begin|start))
here('s|\s+is)\s+(a\s+)?(breakdown|rundown|overview|quick\s+overview)
i'll\s+(walk\s+you\s+through|break\s+(this|it)\s+down|explain)

# Contentless scene-setting
there\s+are\s+(several|a\s+number\s+of|many|multiple)\s+(factors|considerations|things|aspects)
this\s+is\s+(a\s+)?(nuanced|multifaceted|complex|subtle)\s+(topic|question|issue|area)
(great|good)\s+to\s+(see|hear)
```

