# Opus response verbosity across generations

Does each Opus generation write more than the last, and if so, how much of the extra
cost is prose the user reads versus thinking they never see?

**Headline:** Opus 5.5 did not get less wordy than Opus 5. It got cheaper. At
matched effort its response text is statistically indistinguishable from Opus 5's
(**0.98× [0.81, 1.03]**, p = 0.069), while billed output tokens fall to
**0.75× [0.63, 0.91]** and output dollars to **0.60×**. Roughly **three quarters** of
that saving is thinking, not prose.

**The baseline held.** Opus 5 was re-collected on 2026-09-22, seven weeks after the original
arms, as a drift check. Against the August arm it is **1.08× [0.95, 1.16]** on prose and
**1.02× [0.91, 1.19]** on billed tokens, p > 0.8 on every metric. Against that contemporaneous
Opus 5, Opus 5.5 is 0.91× [0.80, 1.00] on prose, 0.73× [0.63, 0.86] on tokens and 0.59× on
dollars, so the headline moves by about a point either way.

Against the original baseline: Opus 5's response text is **1.51× [1.38, 1.88]** the
length of Opus 4.8's at **2.44× [1.86, 2.91]** the billed tokens; Opus 5.5 is
**1.48×** the text at **1.82×** the tokens, or **1.46×** the dollars. Full write-up:
**[`data/results.md`](data/results.md)**.

> **Tokens are not dollars here.** Opus 4.8 and Opus 5 bill output at $25/MTok;
> Opus 5.5 bills $20/MTok. A billed-token ratio overstates the cost ratio against
> Opus 5.5 by exactly 1.25×, so quote which one you mean.

## Layout

```
config/                  inputs — edit these to change the experiment
  prompts.json             25 prompts, 5 each across factual/code/explain/recommend/condense
  preamble_rules.txt       hedge patterns for the preamble metric
data/                    output — all regenerable except the responses
  responses.jsonl          the dataset (25 prompts × 5 arms × 5 runs)
  responses_pilot.jsonl    async records, used to check batch/async equivalence
  responses_cap*.jsonl     pre-recap datasets, kept for provenance
  metrics.csv              per-response metrics
  stats.json               every aggregate, including the inference results
  results.md               the report
  plots/                   7 analysis boxplots + the LinkedIn chart + the token composition chart
collect.py               arm definitions; preflight → pilot → batch → recap
analyze.py               metrics, statistics, stats.json
plots.py                 the analysis boxplots
linkedin_chart.py        presentation chart for the post
decomposition_chart.py   token composition chart, Opus 5 vs Opus 5.5, for the post
```

`collect.py` owns the arm list and `analyze.py` imports it, so there is one place a
model or an effort level is named.

`responses*.jsonl` are the only files that cost money to generate. Everything else in `data/`
rebuilds from them in seconds.

## Running it

```sh
python3 -m venv ~/.venvs/opus-5-verbosity        # NOT inside this directory, see requirements.txt
~/.venvs/opus-5-verbosity/bin/pip install -r requirements.txt
export ANTHROPIC_API_KEY=...                     # or: ant auth login

python collect.py --preflight   # verify model IDs, capabilities, tokenizer parity. ~free
python collect.py --pilot       # async calls, ~$1
python collect.py --batch       # the main run via the Batch API
python collect.py --recap       # re-collect any cell that hit max_tokens
python analyze.py               # metrics.csv, stats.json, plots
python linkedin_chart.py        # presentation chart
python decomposition_chart.py   # token composition chart, light and dark
```

`analyze.py` never calls the API for generation, so metrics can be revised without
re-spending tokens. Its one API dependency is `count_tokens`, which is free and
cached to `data/token_cache.json`.

## Design decisions worth knowing

**The unit is the arm, not the model.** An arm is a (model, effort) pair. There are
five arms across three models: Opus 5.5 is measured at two efforts, and Opus 5 at two dates:

| Arm | Why it exists |
|---|---|
| `claude-opus-4-8@high` | baseline; the denominator for every headline ratio |
| `claude-opus-5@high` | the original comparison |
| `claude-opus-5-5@high` | matched-effort parity with the other two |
| `claude-opus-5-5@medium` | Opus 5.5's own default, which is what a caller who sets nothing gets |
| `claude-opus-5@high_sep2026` | drift check; the same arm as `claude-opus-5@high`, collected seven weeks later |

**Opus 5.5 needs two arms because its default effort changed.** Opus 4.8 and Opus 5
both default to `effort=high`; Opus 5.5 defaults to `medium`. A single arm cannot
separate "the model writes differently" from "the default changed", and either arm
alone would answer only half the question. Comparing the two 5.5 arms isolates the
effort effect inside one model.

**The baseline was re-collected, not trusted.** The Opus 4.8 and Opus 5 arms date from
2026-08-04 and the Opus 5.5 arms from 2026-09-22. A comparison whose point is that served
models can change silently cannot rest on a seven-week-old control, so Opus 5 was collected
again on the same day as Opus 5.5, as its own arm, with the August records left untouched.
The two Opus 5 arms are within noise of each other on every metric, which is reported as a
finding rather than assumed.

**Arms ran with identical parameters apart from effort:** `max_tokens`,
`thinking={"type": "adaptive"}`, no system prompt. `temperature` is absent because
it was removed on Opus 4.7 and later and returns a 400. `analyze.py` asserts this
rather than trusting it: every record within an arm must share one params
fingerprint, and every arm must agree once `effort` is removed.

**Thinking was enabled symmetrically.** Opus 5 and Opus 5.5 think by default; Opus
4.8 does not. Thinking tokens are billed into `output_tokens`, so leaving each model
on its own default would have measured *whether it thought* rather than how much it
wrote. On Opus 5.5 adaptive is also the only legal setting: thinking cannot be
disabled at all.

**Per-token price is not constant across the three models.** Opus 4.8 and Opus 5 are
$5/$25 per MTok; Opus 5.5 is $4/$20. A billed-token ratio therefore overstates the
dollar ratio against Opus 5.5 by 1.25x. The report quotes both and says which is
which.

**The primary metric is visible response text**, not billed tokens. The two ratios
are independent, not a part and a whole.

**Token counts were verified comparable, not assumed.** `--preflight` counts the
same strings on every model. The test is not that the counts are *equal* but that
their difference is *constant*: `count_tokens` wraps text in a user message, and
that wrapper costs a different number of tokens per model. Opus 4.8 and Opus 5
frame identically; Opus 5.5 costs 2 tokens more, on every sample from 7 tokens to
3,674. A constant offset is framing, and `analyze.py` normalises it to the baseline
model so `text_tokens` stays comparable. An offset that *varied* with the content
would be a different content tokenizer, which no normalisation can fix, and both
scripts abort rather than report a biased ratio.

**The unit of analysis is the prompt.** 125 responses per arm
are 5 runs clustered inside 25 prompts, so tests collapse to per-prompt medians
(n = 25 pairs) and the bootstrap resamples prompts. Testing 125 vs 125 would
inflate n fivefold.

**Several comparisons means multiplicity is reported.** Seven (baseline, other) pairs
× 7 metrics. Raw p-values are kept so they stay comparable with the original two-arm
run, and a Holm adjustment within each metric sits beside them. Bootstrap intervals
are not multiplicity-adjusted and are descriptive.

**Each bootstrap interval is seeded from its own identity**, not drawn from one
shared stream, so an interval does not depend on how many others were computed
before it and adding an arm cannot move an unrelated published CI.

**The dataset is uncensored.** Across the three collections 27 responses hit the
4096-token cap, 21 of them Opus 5's; every run of the eleven affected cells was
re-collected at 8192. Whole
cells rather than just the capped runs, because the survivors in a censored cell
are short by construction and keeping them would bias the cell downward.
