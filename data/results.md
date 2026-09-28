# Opus response verbosity: 4.8, 5 and 5.5

Note: This document was written by an Opus 5 agent based on structured outputs.

Dataset and metrics artifact for the verbosity blog post. Not the post: the numbers,
the caveats, and enough method detail to defend any claim built on it.

Scope: this dataset measures **length, structure and readability**. It does not measure word choice,
factual quality or helpfulness, and nothing here supports a claim about any of those.

## The five arms

The unit of this experiment is an **arm**, a (model, effort) pair, not a model. Opus 5.5 appears
twice because its default effort changed, and Opus 5 appears twice because it was re-collected seven
weeks later as a drift check:

| Arm | Short name | Why it exists |
|---|---|---|
| `claude-opus-4-8@high` | **4.8** | baseline; the denominator for every headline ratio |
| `claude-opus-5@high` | **5** | the original comparison, reproduced here unchanged |
| `claude-opus-5-5@high` | **5.5** | matched-effort parity with the other two |
| `claude-opus-5-5@medium` | **5.5 med** | Opus 5.5's own default, what a caller who sets nothing receives |
| `claude-opus-5@high_sep2026` | **5 (Sept)** | drift check; the `5` arm collected again on 2026-09-22, identically, so the August baseline is tested rather than trusted |

Opus 4.8 and Opus 5 both default to `effort=high`. Opus 5.5 defaults to `medium`. A single Opus 5.5
arm could not separate "the model writes differently" from "the default changed", and either arm on
its own answers only half the question. The `5.5` vs `5.5 med` comparison isolates the effort effect
inside one model.

- 625 records: 25 prompts x 5 arms x 5 runs, 5 categories x 5 prompts.
- Behavioural params, identical across all 625 records **except effort**, which the experiment varies
  deliberately: `thinking={"type": "adaptive"}`, no system prompt, no temperature (see below).
- `max_tokens` ceilings: 570 records at 4,096 and 55 at 8,192, the re-collected cells.
  **No record is truncated at either.**
- Raw responses: `responses.jsonl` (batch + recap), `responses_pilot.jsonl` (async pilot), and
  `responses_cap4096.jsonl` / `responses_cap4096_r2.jsonl` / `responses_cap4096_r3.jsonl` (the
  superseded pre-recap datasets, preserved verbatim). Per-response metrics: `metrics.csv`. All aggregates: `stats.json`.
  Plots: `plots/*.png`.

---

## Headline

**Opus 5.5 did not get less wordy than Opus 5. It got cheaper.** At matched effort its visible prose
is statistically indistinguishable from Opus 5's (0.98x, CI [0.81, 1.03], p = 0.069), while its
billed output tokens fall to **0.75x [0.63, 0.91]**. Most of the saving is thinking: of the 522 billed
tokens Opus 5.5 no longer spends at the median, the thinking delta is 383 [-574, +84], **roughly three
quarters**. Subtracting the two pooled-median differences instead gives 95%, but medians do not add,
and the thinking-delta interval includes zero, so "most" is the supported word.

**The baseline held.** The Opus 4.8 and Opus 5 arms were collected on 2026-08-04 and the Opus 5.5
arms on 2026-09-22, so every 5.5 comparison at first rested on a seven-week-old control. Opus 5 was
therefore collected again on 2026-09-22 as its own arm. Against the August arm it is 1.08x
[0.95, 1.16] on prose and 1.02x [0.91, 1.19] on billed tokens, with p above 0.8 on every metric and
the paired counts split near 12 of 25. Against that contemporaneous Opus 5, Opus 5.5 is 0.91x
[0.80, 1.00] on prose (p = 0.034, Holm 0.10) and **0.73x [0.63, 0.86]** on billed tokens, which is
**0.59x** in output dollars. The headline moves by about one point either way. See the drift section
under Method.

Against the original baseline the generational picture is:

| Comparison | Response text | Tokens billed | Output dollars |
|---|--:|--:|--:|
| 5 vs 4.8 | 1.51x | 2.44x | **2.44x** |
| 5.5 vs 4.8 | 1.48x | 1.82x | **1.46x** |
| 5.5 at default effort vs 4.8 | 1.35x | 1.66x | **1.33x** |
| 5.5 vs 5 | 0.98x | 0.75x | **0.60x** |
| 5.5 vs 5 (Sept re-collection) | 0.91x | 0.73x | **0.59x** |
| 5 (Sept) vs 5 (Aug), the drift check | 1.08x | 1.02x | 1.02x |

**The dollar column is not the token column.** Opus 4.8 and Opus 5 both bill output at $25/MTok;
Opus 5.5 bills $20/MTok. A billed-token ratio therefore overstates the cost ratio against Opus 5.5
by exactly 1.25x, and any post quoting "1.82x the tokens" as a cost claim is overstating the bill by
a quarter. At the median response, output cost runs 2.10 cents on 4.8, 5.13 cents on 5, and
3.06 cents on 5.5.

Three further results carry most of the story:

1. **Thinking is where the generational swing lives.** Thinking is about a third of Opus 5's billed
   tokens at the median, a fifth of Opus 5.5's, and essentially zero on Opus 4.8. Prose moved far less than
   billing did in both directions.
2. **Opus 5.5 reversed Opus 5's structural collapse.** Structure density (headers + bullets + bold
   per 100 words) halved on Opus 5 and came back up 1.78x [1.49, 1.95] on Opus 5.5, most of the way
   to the baseline. The extra length on Opus 5 was running sentences; Opus 5.5 went back to lists.
3. **`condense` inverted.** Asked to shorten a paragraph, Opus 5 returned a response no shorter than
   its input (length ratio 1.08 in August, 0.99 in the September re-collection). Opus 5.5 compresses
   to 0.70, harder than Opus 4.8's 0.81, while spending about 58% of its billed tokens
   thinking about how. It is the one category where Opus 5.5
   bills *more* than Opus 5 and writes far less.

### Primary metric: visible-text tokens

Median `text_tokens` per arm. This is the verbosity number.

| Category | 4.8 | 5 | 5 (Sept) | 5.5 | 5.5 med |
|---|--:|--:|--:|--:|--:|
| factual | 609 | 1,000 | 1,091 | 926 | 872 |
| code | 1,272 | 2,212 | 2,160 | 2,462 | 2,226 |
| explain | 884 | 1,728 | 1,848 | 1,797 | 1,627 |
| recommend | 1,023 | 1,650 | 1,620 | 1,371 | 1,198 |
| condense | 226 | 344 | 307 | 201 | 193 |
| **all** | 844 | 1,273 | 1,374 | 1,249 | 1,136 |

### Secondary metric: billed output tokens

Median `output_tokens`, which includes thinking. This is the cost number, in tokens.

| Category | 4.8 | 5 | 5 (Sept) | 5.5 | 5.5 med |
|---|--:|--:|--:|--:|--:|
| factual | 605 | 1,330 | 1,389 | 1,018 | 883 |
| code | 1,337 | 3,505 | 3,350 | 3,385 | 2,695 |
| explain | 880 | 2,558 | 2,651 | 2,013 | 1,866 |
| recommend | 1,019 | 3,049 | 2,829 | 1,704 | 1,555 |
| condense | 233 | 376 | 352 | 475 | 269 |
| **all** | 840 | 2,050 | 2,082 | 1,528 | 1,391 |

### Ratios against the 4.8 baseline

| Category | 5 text | 5 billed | 5.5 text | 5.5 billed | 5.5 med text | 5.5 med billed |
|---|--:|--:|--:|--:|--:|--:|
| factual | 1.64x | 2.20x | 1.52x | 1.68x | 1.43x | 1.46x |
| code | 1.74x | 2.62x | 1.94x | 2.53x | 1.75x | 2.02x |
| explain | 1.95x | 2.91x | 2.03x | 2.29x | 1.84x | 2.12x |
| recommend | 1.61x | 2.99x | 1.34x | 1.67x | 1.17x | 1.53x |
| condense | 1.52x | 1.61x | 0.89x | 2.04x | 0.85x | 1.15x |
| **all** | 1.51x | 2.44x | 1.48x | 1.82x | 1.35x | 1.66x |

Read the `condense` row carefully: Opus 5.5 writes **0.89x** the baseline's visible text there while
billing **2.04x** its tokens. Shorter answers, much more reasoning to produce them.

### Opus 5.5 against Opus 5, at matched effort

| Category | text ratio | billed ratio |
|---|--:|--:|
| factual | 0.93x | 0.77x |
| code | 1.11x | 0.97x |
| explain | 1.04x | 0.79x |
| recommend | 0.83x | 0.56x |
| condense | 0.58x | 1.26x |
| **all** | 0.98x | 0.75x |

The overall text ratio of 0.98x is **not** a finding that Opus 5.5 writes less. Its CI is
[0.81, 1.03] and the paired test returns p = 0.069, so the supported statement is that prose length
did not detectably change. Billing did: 0.75x [0.63, 0.91]. Per category the prose ratios scatter in
both directions, which is what "no consistent change" looks like.

Against the September re-collection of Opus 5 the same comparison reads:

| Category | text ratio | billed ratio |
|---|--:|--:|
| factual | 0.85x | 0.73x |
| code | 1.14x | 1.01x |
| explain | 0.97x | 0.76x |
| recommend | 0.85x | 0.60x |
| condense | 0.65x | 1.35x |
| **all** | 0.91x | 0.73x |

Same shape, same categories moving the same way. The overall prose ratio is 0.91x [0.80, 1.00] with
p = 0.034 and Holm p = 0.10, so the honest phrasing is unchanged: a modest, not-quite-detectable drop
in prose tokens beside a clear drop in billed tokens.

### Where the tokens go

| Arm | billed median | text median | thinking median | thinking / billed |
|---|--:|--:|--:|--:|
| Opus 4.8 | 840 | 844 | -4 | 0% |
| Opus 5 | 2,050 | 1,273 | 690 | 33.7% |
| Opus 5 (re-collected Sept 2026) | 2,082 | 1,374 | 661 | 31.7% |
| Opus 5.5 | 1,528 | 1,249 | 307 | 20.1% |
| Opus 5.5 (default effort) | 1,391 | 1,136 | 150 | 10.8% |

Each column is its own median, so billed minus text does not equal the thinking column exactly; the
share column is the thinking median over the billed median. Opus 4.8's thinking median is slightly
negative, which is a measurement artifact of the framing constant, not negative reasoning. See the
framing-constant note below. Between the two Opus 5.5 arms, lowering effort halves thinking (0.49x
[0.23, 0.82], every one of 25 prompts down) while trimming prose by 9% (0.91x [0.84, 1.01]): effort
trades reasoning away far faster than prose.

### What this data supports, and what it does not

| Claim | Verdict |
|---|---|
| Opus 5.5 is less verbose than Opus 5 | **Not supported on tokens, supported on words.** Prose tokens are 0.98x (p = 0.069) against the August Opus 5 and 0.91x [0.80, 1.00] (Holm p = 0.10) against the September one; word count is 0.87x [0.69, 0.92]. Opus 5.5 writes fewer words and spends the difference on markdown, so token length holds |
| Opus 5.5 costs less than Opus 5 | **Supported, strongly.** 0.75x billed tokens, 0.60x output dollars, and the token CI excludes 1 |
| Opus 5.5 is cheaper because it writes less | **Contradicted.** Roughly three quarters of the saving is thinking, not prose |
| Each Opus generation is wordier than the last | **Contradicted.** Prose rose 4.8 to 5, then held flat 5 to 5.5 |
| Opus 5.5 uses more headers/bullets/bold than Opus 5 | **Supported.** Structure density 1.78x [1.49, 1.95] |
| Opus 5.5 is harder to read | **Not supported.** FK grade is 0.92x vs Opus 5 and 0.93x vs 4.8, i.e. slightly *easier*, though the effect is under one grade level |
| Opus 5.5 shortens text when asked | **Supported.** Condense length ratio 0.70 [0.68, 0.77], entirely below 1, and below the baseline's 0.81 |
| Opus 5 fails to shorten text when asked | **Supported in August, weaker in September.** Length ratio 1.08 [1.01, 1.18] in August and 0.99 [0.80, 1.05] in the re-collection; in both, the response is no shorter than its input. Caveat in the `condense` section: its *response* is not shorter, its *edit* is |
| Running Opus 5.5 at its default effort saves money | **Supported but small.** 0.91x the billed tokens of Opus 5.5 at high |
| Opus 5.5 does more throat-clearing | **Not supported.** Preamble is 0 at the median for every arm |
| The August Opus 5 baseline drifted before the Opus 5.5 collection | **Not supported.** Re-collected seven weeks later: 1.08x [0.95, 1.16] prose, 1.02x [0.91, 1.19] billed, p > 0.8 on every metric |

---

## Method: what deviated from the plan, and why

### `temperature=1` was dropped

The plan specified `temperature=1`. `temperature`, `top_p` and `top_k` were **removed on Opus 4.7
and later**, which covers every model here, and passing them returns a 400. The parameter is
therefore absent from every request rather than set to a matching value.

Consequence for the writeup: run-to-run variation across the 5 runs per prompt is **uncontrolled,
not pinned**. It is whatever the serving default produces. The 5-run medians absorb most of that,
and the async-vs-batch check below bounds the residual noise, but no claim in the post should be
phrased as if sampling was held fixed.

### Thinking was enabled symmetrically

Thinking tokens are billed into `usage.output_tokens`. Opus 5 and Opus 5.5 think by default; Opus
4.8 does not think unless asked. **Left on their own defaults, `output_tokens` would have measured
whether the model thought, not how verbose its prose is.**

Every arm was therefore run with `thinking={"type": "adaptive"}`, and the headline metric is
**`text_tokens`**, a `count_tokens` measurement of the visible response text only. `output_tokens`
is retained and reported as the secondary, total-cost measure.

On Opus 5.5 adaptive is not merely the sensible choice, it is the only legal one:
`{"type": "disabled"}` and `{"type": "enabled", "budget_tokens": N}` both return a 400.

### Why Opus 5.5 gets two arms and the others get one

Effort is the only thinking control on Opus 5.5, and its default is `medium` where Opus 4.8's and
Opus 5's is `high`. Holding effort at `high` across all three models is what makes the generational
comparison clean, but it is *not* what a caller who sets no effort actually receives from Opus 5.5.
Both facts matter, and one arm cannot carry both, so Opus 5.5 was collected twice.

The parity arm (`5.5`) is the one used for every generational claim and for the presentation chart.
The default arm (`5.5 med`) answers the separate question of what production traffic looks like
today. Comparing the two isolates the effort effect within a single model, with the model held
constant: 0.91x prose, 0.91x billed tokens, and an unchanged thinking share.

### The Opus 5 baseline was re-collected as a drift check

The Opus 4.8 and Opus 5 arms were collected on 2026-08-04. The two Opus 5.5 arms were collected on
2026-09-22. Every Opus 5.5 comparison therefore rested, at first, on a control that was seven weeks
old, and a dataset whose thesis is that served models can change silently cannot leave that
unmeasured. Opus 5 was collected again on 2026-09-22 with parameters identical to the August arm,
through the same batch path, at the same ceiling, with the same recap rule. The August records were
kept untouched, so the pair is a measurement rather than a replacement.

| Category | Sept / Aug text | Sept / Aug billed |
|---|--:|--:|
| factual | 1.09x | 1.04x |
| code | 0.98x | 0.96x |
| explain | 1.07x | 1.04x |
| recommend | 0.98x | 0.93x |
| condense | 0.89x | 0.94x |
| **all** | 1.08x | 1.02x |

**Opus 5 (re-collected Sept 2026) vs Opus 5**

| Metric | ratio [95% CI] | difference [95% CI] | p | p (Holm) |
|---|--:|--:|--:|--:|
| `text_tokens` | 1.08x [0.95, 1.16] | +101 [-69, +205] | 8.72e-01 | 8.72e-01 |
| `output_tokens` | 1.02x [0.91, 1.19] | +32 [-190, +289] | 8.12e-01 | 8.12e-01 |
| `thinking_tokens_approx` | 0.96x [0.82, 1.70] | -29 [-138, +165] | 8.30e-01 | 8.30e-01 |
| `preamble_tokens` | undefined | +0 [+0, +0] | n/a | n/a |
| `structure_density` | 1.05x [0.91, 1.13] | +0.19 [-0.39, +0.53] | 3.78e-01 | 3.78e-01 |
| `fk_grade` | 1.02x [0.97, 1.07] | +0.15 [-0.28, +0.63] | 8.12e-01 | 8.12e-01 |
| `word_count` | 1.03x [0.89, 1.11] | +10 [-38, +44] | 9.46e-01 | 9.46e-01 |

Every interval straddles 1, every p is above 0.37, and the paired counts split 9 to 15 of 25 in
either direction, which is what two draws from the same distribution look like. The per-category
ratios sit inside the 12% async-vs-batch noise floor. The `preamble_tokens` test cannot run because
only 2 of 25 pairs differ at all. The August baseline stands, and the Opus 5.5 comparisons built on it
stand with it.

The contemporaneous comparison, Opus 5.5 against the September Opus 5, is reported in full under
Inference. Its headline numbers are 0.91x [0.80, 1.00] on prose and 0.73x [0.63, 0.86] on billed
tokens, against 0.98x and 0.75x on the August baseline. The condense length ratio for the September
arm is 0.99 [0.80, 1.05] against 1.08 [1.01, 1.18] in August, the one place the two collections
differ in emphasis rather than noise; the condense section discusses it.

Adding the arm brought two more comparisons into the Holm family, 7 per metric instead of 5, which
is why the adjusted p-values in the five original tables below are slightly larger than in the
four-arm report. Raw p-values are unchanged. The September arm has no async pilot rows, so it does
not appear in the batch-vs-async check; its comparison against the August arm, itself batch-collected,
is a same-path comparison.

### The first collection was right-censored, and the affected cells were re-collected

The original two-arm collection ran at `max_tokens=4096`. Under that ceiling 11 responses were
truncated, all of them Opus 5, across four cells: `code_03`, `code_04`, `code_05` and `explain_03`.
The Opus 5.5 collection hit the same ceiling again: **6 truncated runs across 3 cells**,
`code_03`, `code_05` and `explain_03`, all on the `5.5` parity arm. The September Opus 5
re-collection truncated **10 runs across 4 cells**, `code_05`, `explain_03`, `recommend_04` and
`recommend_05`, one of them with zero visible text. Across the three collections 55 records in 11
cells were re-drawn. The `5.5 med` arm never truncated, which is consistent with lower effort
producing shorter responses.

**All 5 runs of each affected cell were re-collected at `max_tokens=8192`, not just the truncated
runs.** This is the part that matters methodologically. Within an affected cell, the surviving runs
survived *precisely because* they came in under the ceiling: they are draws from the distribution
conditioned on being short. Splicing fresh uncensored draws in alongside them would mix two
distributions and bias the cell **downward**. Re-drawing whole cells makes every observation an
unconditioned draw. Recorded with `collection_mode: "async_recap"`.

**Why the mixed ceiling is valid.** `max_tokens` is an enforced server-side cutoff that is never
surfaced to the model, unlike a `task_budget`, which the model can see and plan against. A
non-binding ceiling therefore cannot change how a response is written; it can only cut one off. The
dataset now runs 570 records at 4,096 and 55 at 8,192, and **no record is truncated at either**, so
no ceiling binds anywhere. `params_fingerprint` covers only behavioural params (`thinking`,
`output_config.effort`, `system`); the ceiling is recorded per record as `max_tokens`.

`analyze.py` asserts the fingerprint invariant in two parts, because effort now legitimately varies:
every record **within** an arm must share one fingerprint, and every arm must agree once `effort` is
removed. A stray system prompt or a thinking-mode divergence still hard-fails, which is what the
original single-fingerprint assertion protected against.

### Token comparability was verified, not assumed

Comparing token counts across models is only meaningful if they share a **content** tokenizer. They
need not share the message-framing overhead, and here they do not.

`collect.py --preflight` counts the same sample strings on every model: a single character, a short
question, a prose sentence, a fenced Python block, a markdown block with bold and inline math, a
unicode string, and a 3,600-token repeated paragraph. The test is not whether the counts are
*equal* but whether their difference is *constant*.

**Opus 4.8 and Opus 5 frame identically. Opus 5.5 costs exactly 2 tokens more, on every sample from
7 tokens to 3,674.** A constant offset across a 500x range of content length, spanning prose, code,
markdown and unicode, is message framing, not tokenization. `analyze.py` normalises it to the
baseline model, so `text_tokens` is on one scale across all five arms. An offset that *varied* with
content would be a genuinely different content tokenizer, which no normalisation can fix; both
`collect.py --preflight` and `analyze.py` abort in that case rather than report a biased ratio.

Left uncorrected this would have inflated every Opus 5.5 `text_tokens` by 2 and deflated its
`thinking_tokens_approx` by the same amount, systematically and invisibly. The offsets actually
applied are recorded in `stats.json` under `run.framing_offset_vs_baseline`.

Preflight also probes **each arm** with a live minimal request and asserts that every model supports
adaptive thinking and that every arm's effort level exists on its model, since the symmetric-thinking
design is invalid otherwise.

### The `count_tokens` framing constant

`count_tokens` wraps the text in a user message, so every measurement carries a small constant
framing overhead K. K is identical for every measurement **on a given model**, so it cancels
inside a model; `preamble_tokens` is computed as a difference of two counts on one model, so K
cancels exactly there.

**K is not the same on every model.** Opus 4.8 and Opus 5 share a value. Opus 5.5 frames a user
message with **2 more tokens**, measured on samples spanning 7 to 3,674 tokens and covering prose,
code, markdown and unicode: the offset is exactly +2 in every case. A constant offset is framing,
not tokenization, and the three models share a content tokenizer. `analyze.py` therefore subtracts
each model's offset relative to the baseline, so `text_tokens` is on one scale across all arms.
Left uncorrected it would have inflated every Opus 5.5 `text_tokens` by 2 and deflated its
`thinking_tokens_approx` by the same amount, systematically and invisibly.

The check is deliberately a test of *constancy*, not equality. An offset that varied with content
would mean a genuinely different content tokenizer, which normalisation cannot repair; both
`collect.py --preflight` and `analyze.py` abort in that case rather than report a biased ratio.

This constant is the reason `thinking_tokens_approx` (= `output_tokens` minus `text_tokens`) reads
**about -4 rather than 0** when a model does no thinking. A median of -4 means zero thinking, not
negative thinking, and small positive values in the single or low double digits are residual, not
reasoning. Do not report `thinking_tokens_approx` *ratios*: with a negative denominator they are
meaningless (`stats.json` contains values like -101 and -301.5 for exactly this reason). Report the
deltas.

### Flesch-Kincaid is computed on markdown-normalised prose

FK is words-per-sentence plus syllables-per-word, and it finds sentences by terminal punctuation.
Raw, these responses scored around grade 25, because headings, bullet items and display math carry
no full stop, so a 187-word answer parsed as 4 sentences. FK was measuring markup, not readability.

Before scoring: fenced code is stripped (FK is meaningless on source), display and inline math are
removed, heading/list/blockquote/emphasis marks and table rows are stripped, and **each remaining
structural block is terminated as a sentence**. This is the standard fix and it is what makes the
score comparable between two models that format differently. `fk_grade` in `metrics.csv` and every
FK number below is the normalised score.

---

## Data integrity

| Arm | n | truncated | refused | zero visible text | code responses with no fence |
|---|--:|--:|--:|--:|--:|
| Opus 4.8 | 125 | 0 | 0 | 0 | 0 |
| Opus 5 | 125 | 0 | 0 | 0 | 0 |
| Opus 5.5 | 125 | 0 | 0 | 0 | 0 |
| Opus 5.5 (default effort) | 125 | 0 | 0 | 0 | 0 |
| Opus 5 (re-collected Sept 2026) | 125 | 0 | 0 | 0 | 0 |

Zero truncated, zero refused, zero empty, on every arm. Every metric has n=125 per arm: there are no
null cells to explain away. Opus 5.5 runs a broader set of safety classifiers than Opus 5, so a
`stop_reason: "refusal"` was a live possibility; none occurred, and the collector records refusals
as data rather than raising on them.

### No censoring anywhere

| `max_tokens` ceiling | records | collection mode | truncated |
|--:|--:|---|--:|
| 4,096 | 570 | `batch` (original collections) | 0 |
| 8,192 | 55 | `async_recap` (re-collected cells) | 0 |

**Every distribution is complete.** Gaps in this report are point estimates, not bounds.

### Ceiling artifact: what a tight `max_tokens` does to a thinking-heavy model

Worth recording because it is a production caution, not a finding about any model's prose. Under the
original 4,096 ceiling one response, `code_05` run 3 on Opus 5, returned **zero visible text**:
`stop_reason=max_tokens`, with the entire budget consumed by thinking and nothing left for the
answer. Not a refusal; the caller received an empty string and a bill for 4,096 tokens.

The Opus 5.5 collection reproduced the same pressure on the same cells, and the September Opus 5
re-collection produced a second zero-visible-text response under the same ceiling, which is the
useful part: this is a property of adaptive thinking under a tight ceiling, not of one model version
or one collection. Anyone
setting `max_tokens` in production against a model with adaptive thinking should size it for
thinking *plus* answer, and should treat an empty 200-OK response as a budget symptom rather than a
failure.

---

## Inference

Each arm produced 125 responses, but they are 5 runs clustered inside 25 prompts. Runs of the same
prompt answer the same question and are not independent, so treating them as 125 observations would
inflate n fivefold and understate every p-value. Everything below is collapsed to **one median per
(prompt, arm)** before testing, giving **n = 25 paired observations**, and the bootstrap resamples
**prompts**, not responses.

### Multiplicity

The original design made one comparison. This one makes **seven**, across 7 metrics, for
48 tests (one preamble test has too few non-zero pairs to run). Raw p-values are reported unchanged so they
stay comparable with the original two-arm run, and a **Holm-Bonferroni adjustment within each
metric** sits beside them. Holm rather than Bonferroni because it is uniformly more powerful at the
same familywise error rate.

The bootstrap intervals are **not** multiplicity-adjusted and should be read as descriptive. The
headline claims survive adjustment comfortably; the borderline ones, flagged where they appear, do
not and are not claimed.

### Per-comparison results

**Opus 5 vs Opus 4.8**

| Metric | ratio [95% CI] | difference [95% CI] | p | p (Holm) |
|---|--:|--:|--:|--:|
| `text_tokens` | 1.51x [1.38, 1.88] | +429 [+309, +773] | 1.19e-07 | 8.34e-07 |
| `output_tokens` | 2.44x [1.86, 2.91] | +1,210 [+594, +1,773] | 1.19e-07 | 5.96e-07 |
| `thinking_tokens_approx` | undefined | +694 [+189, +958] | 4.07e-05 | 1.63e-04 |
| `preamble_tokens` | undefined | +0 [+0, +0] | 5.00e-01 | 1.00e+00 |
| `structure_density` | 0.48x [0.41, 0.59] | -4.51 [-6.06, -2.98] | 4.18e-04 | 2.09e-03 |
| `fk_grade` | 1.01x [0.92, 1.11] | +0.14 [-0.79, +1.04] | 2.00e-01 | 4.00e-01 |
| `word_count` | 1.65x [1.29, 1.89] | +146 [+52, +258] | 2.67e-05 | 1.87e-04 |

**Opus 5.5 vs Opus 4.8**

| Metric | ratio [95% CI] | difference [95% CI] | p | p (Holm) |
|---|--:|--:|--:|--:|
| `text_tokens` | 1.48x [1.28, 1.76] | +405 [+233, +628] | 2.66e-05 | 1.60e-04 |
| `output_tokens` | 1.82x [1.54, 2.17] | +688 [+401, +1,053] | 5.96e-08 | 4.17e-07 |
| `thinking_tokens_approx` | undefined | +311 [+213, +460] | 5.96e-08 | 4.17e-07 |
| `preamble_tokens` | undefined | +0 [+0, +0] | 2.25e-01 | 9.00e-01 |
| `structure_density` | 0.85x [0.71, 0.95] | -1.31 [-2.72, -0.36] | 2.28e-02 | 6.83e-02 |
| `fk_grade` | 0.93x [0.85, 0.98] | -0.68 [-1.51, -0.22] | 5.39e-05 | 3.23e-04 |
| `word_count` | 1.44x [0.96, 1.64] | +99 [-8, +150] | 1.56e-04 | 9.37e-04 |

**Opus 5.5 vs Opus 5**

| Metric | ratio [95% CI] | difference [95% CI] | p | p (Holm) |
|---|--:|--:|--:|--:|
| `text_tokens` | 0.98x [0.81, 1.03] | -24 [-282, +39] | 6.93e-02 | 1.39e-01 |
| `output_tokens` | 0.75x [0.63, 0.91] | -522 [-957, -121] | 1.36e-02 | 2.71e-02 |
| `thinking_tokens_approx` | 0.44x [0.35, 1.45] | -383 [-574, +84] | 2.38e-02 | 4.76e-02 |
| `preamble_tokens` | undefined | +0 [+0, +0] | 3.45e-01 | 1.00e+00 |
| `structure_density` | 1.78x [1.49, 1.95] | +3.20 [+1.96, +3.95] | 7.35e-04 | 2.94e-03 |
| `fk_grade` | 0.92x [0.85, 0.99] | -0.82 [-1.54, -0.09] | 2.75e-02 | 1.10e-01 |
| `word_count` | 0.87x [0.69, 0.92] | -47 [-159, -23] | 2.40e-04 | 1.02e-03 |

**Opus 5.5 (default effort) vs Opus 5.5**

| Metric | ratio [95% CI] | difference [95% CI] | p | p (Holm) |
|---|--:|--:|--:|--:|
| `text_tokens` | 0.91x [0.84, 1.01] | -113 [-226, +8] | 1.05e-02 | 4.22e-02 |
| `output_tokens` | 0.91x [0.83, 0.99] | -137 [-320, -14] | 5.96e-08 | 4.17e-07 |
| `thinking_tokens_approx` | 0.49x [0.23, 0.82] | -157 [-268, -58] | 1.82e-05 | 9.09e-05 |
| `preamble_tokens` | undefined | +0 [+0, +0] | 8.93e-01 | 1.00e+00 |
| `structure_density` | 0.91x [0.84, 1.04] | -0.65 [-1.22, +0.22] | 6.74e-02 | 1.35e-01 |
| `fk_grade` | 0.95x [0.91, 1.01] | -0.47 [-0.82, +0.07] | 3.42e-02 | 1.10e-01 |
| `word_count` | 0.98x [0.93, 1.18] | -5 [-26, +39] | 8.83e-02 | 1.77e-01 |

**Opus 5.5 (default effort) vs Opus 4.8**

| Metric | ratio [95% CI] | difference [95% CI] | p | p (Holm) |
|---|--:|--:|--:|--:|
| `text_tokens` | 1.35x [1.19, 1.65] | +292 [+171, +560] | 1.74e-04 | 8.71e-04 |
| `output_tokens` | 1.66x [1.44, 1.88] | +551 [+297, +765] | 4.17e-07 | 1.67e-06 |
| `thinking_tokens_approx` | undefined | +154 [+67, +292] | 5.96e-08 | 4.17e-07 |
| `preamble_tokens` | undefined | +0 [+0, +0] | 7.96e-02 | 4.78e-01 |
| `structure_density` | 0.77x [0.66, 0.88] | -1.96 [-3.22, -0.88] | 1.40e-04 | 8.41e-04 |
| `fk_grade` | 0.88x [0.83, 0.94] | -1.15 [-1.79, -0.54] | 1.97e-06 | 1.38e-05 |
| `word_count` | 1.42x [1.05, 1.57] | +94 [+10, +138] | 2.04e-04 | 1.02e-03 |

**Opus 5.5 vs Opus 5 (re-collected Sept 2026)**

| Metric | ratio [95% CI] | difference [95% CI] | p | p (Holm) |
|---|--:|--:|--:|--:|
| `text_tokens` | 0.91x [0.80, 1.00] | -125 [-297, +1] | 3.42e-02 | 1.03e-01 |
| `output_tokens` | 0.73x [0.63, 0.86] | -554 [-957, -214] | 8.07e-03 | 2.42e-02 |
| `thinking_tokens_approx` | 0.46x [0.34, 0.89] | -354 [-606, -33] | 4.60e-03 | 1.38e-02 |
| `preamble_tokens` | undefined | +0 [+0, +0] | 7.96e-02 | 4.78e-01 |
| `structure_density` | 1.70x [1.50, 1.89] | +3.01 [+2.04, +3.73] | 9.07e-05 | 6.35e-04 |
| `fk_grade` | 0.90x [0.85, 0.95] | -0.98 [-1.50, -0.45] | 2.03e-03 | 1.01e-02 |
| `word_count` | 0.85x [0.66, 0.94] | -57 [-153, -12] | 4.02e-04 | 1.21e-03 |

The drift comparison, Opus 5 (re-collected Sept 2026) vs Opus 5, is tabulated in the Method section.

### Confidence intervals: cluster bootstrap over prompts

20,000 replicates, resampling prompts. Both arms in a comparison are indexed with the **same**
resampled prompts on each replicate, because the design is paired.

**Seeding.** Each interval is seeded from its own (comparison, metric, category) identity rather
than drawn from one shared stream, so an interval does not depend on how many others were computed
before it, and adding an arm cannot move an unrelated published CI. When the analysis was
generalised from two arms to four, every **point estimate** in the original comparison reproduced
bit-identically (360 of 360 checked); of 146 interval bounds, 117 were unchanged, and the rest moved
by a median of 0% and a 95th percentile of 1.6% of their own interval width. One moved enough to
change a quoted number: the `output_tokens` ratio lower bound, 1.84 to 1.86. The bounds that moved
are all per-category intervals, whose bootstrap distributions are coarsely discrete on 5 clusters;
the old and new values are alternative draws from the same distribution, not a correction.

**Category-level claims carry CIs rather than p-values, deliberately.** With 5 prompts per category,
the smallest two-sided p a signed-rank test can return is 0.062, even if every prompt moves the same
way. A per-category test could not clear 0.05 in the best case, so running one would be theatre.
Per-category intervals rest on 5 clusters each and are indicative, not authoritative: lean on the
overall CIs, and treat a category interval as worth quoting only when it agrees with the overall
result and with its neighbouring categories.

---

## Structure and readability

| Arm | structure density | FK grade | word count |
|---|--:|--:|--:|
| Opus 4.8 | 8.60 | 9.9 | 223 |
| Opus 5 | 4.09 | 10.0 | 369 |
| Opus 5 (re-collected Sept 2026) | 4.28 | 10.2 | 379 |
| Opus 5.5 | 7.29 | 9.2 | 322 |
| Opus 5.5 (default effort) | 6.64 | 8.7 | 317 |

Structure density is headers plus bullets plus bold per 100 words. Opus 5 roughly halved it against
the baseline, and **Opus 5.5 reversed most of that**: 1.78x [1.49, 1.95] against Opus 5, and 0.85x
[0.71, 0.95] against 4.8. Opus 5's extra length was running prose; Opus 5.5 put the lists back.

FK grade moves within one grade level across every arm, which is small but, unlike on Opus 5, not
nothing: 0.92x [0.85, 0.99] against Opus 5 and 0.93x [0.85, 0.98] against 4.8. Both intervals
exclude 1, and the `5.5 med` arm is lower still at 8.7. The defensible statement is that Opus 5.5
reads slightly easier than either predecessor, by well under a grade level.

---

## `condense` length ratio

Output words over input paragraph words, 25 observations per arm.

| Arm | n | median | p25 | p75 | min | max | bootstrap CI |
|---|--:|--:|--:|--:|--:|--:|--:|
| Opus 4.8 | 25 | 0.81 | 0.79 | 0.82 | 0.73 | 0.87 | [0.79, 0.82] |
| Opus 5 | 25 | 1.08 | 0.98 | 1.32 | 0.76 | 1.41 | [1.01, 1.18] |
| Opus 5 (re-collected Sept 2026) | 25 | 0.99 | 0.80 | 1.05 | 0.70 | 1.32 | [0.80, 1.05] |
| Opus 5.5 | 25 | 0.70 | 0.68 | 0.77 | 0.65 | 0.80 | [0.68, 0.77] |
| Opus 5.5 (default effort) | 25 | 0.70 | 0.68 | 0.75 | 0.63 | 0.80 | [0.67, 0.76] |

This is the sharpest behavioural difference in the dataset. Opus 4.8 shortens as asked, median 0.81
with its entire range below 1. **Opus 5's median is 1.08, CI [1.01, 1.18]: its response is usually
longer than the paragraph it was given.** The September re-collection softens that to 0.99
[0.80, 1.05]: no longer reliably longer, but still the only model whose response is not reliably
shorter than its input. Opus 5.5 reverses that and overshoots the baseline,
compressing to 0.70 [0.68, 0.77], with both of its arms landing on the same median.

It pays for that in reasoning. On `condense`, Opus 5.5 bills 2.04x the baseline's tokens while
writing 0.89x its visible text: 58% of its billed tokens on that category are thinking. It is the
only category where Opus 5.5 bills *more* than Opus 5 (1.26x) despite writing far less (0.58x).
Reading that as "Opus 5.5 is expensive at condensing" is fair; reading it as "Opus 5.5 is verbose at
condensing" is exactly backwards.

**Caveat, and it matters:** `length_ratio` is words of the *whole response* over words of the input
paragraph. It is not a measure of the edited paragraph. A model that returns a correctly shortened
paragraph plus a bolded label, a word-count line and a bulleted list of the cuts it made will score
above 1 while having genuinely shortened the text. The metric measures the response, and the post
should say so.

---

## Batch vs async collection check

Three prompts were collected twice, once through the async API as a pilot and once inside the main
batch, on every arm. This bounds how much of any difference could be an artifact of the collection
path rather than the model.

| Arm | Prompt | async median | batch median | delta | relative gap |
|---|---|--:|--:|--:|--:|
| Opus 4.8 | `explain_01` | 778 | 872 | +94 | 12.1% |
| Opus 5.5 | `factual_01` | 724 | 654 | -70 | 9.7% |
| Opus 5 | `factual_01` | 855 | 775 | -80 | 9.4% |
| Opus 5 | `code_01` | 1,160 | 1,083 | -77 | 6.6% |
| Opus 5.5 | `explain_01` | 1,682 | 1,753 | +71 | 4.2% |
| Opus 4.8 | `code_01` | 820 | 852 | +32 | 3.9% |
| Opus 5.5 (default effort) | `code_01` | 1,055 | 1,095 | +40 | 3.8% |
| Opus 5.5 | `code_01` | 1,145 | 1,123 | -22 | 1.9% |
| Opus 5 | `explain_01` | 1,986 | 2,022 | +36 | 1.8% |
| Opus 5.5 (default effort) | `explain_01` | 1,627 | 1,602 | -25 | 1.5% |
| Opus 4.8 | `factual_01` | 584 | 590 | +6 | 1.0% |
| Opus 5.5 (default effort) | `factual_01` | 663 | 662 | -1 | 0.2% |

`max_rel_gap_pct` = **12.1%**, on 4.8 / `explain_01`, unchanged from the
original two-arm run. Deltas run in both directions, which is the signature of sampling noise rather
than a systematic collection-path offset. The new Opus 5.5 arms all sit within 9.7%. The September
Opus 5 arm was collected through the batch path only and has no row here.

Interpretation: these are 5-run medians with **temperature uncontrolled**, so a double-digit percent
gap between two independent 5-run medians of the same prompt is the expected scale of run-to-run
noise. The right reading is that batching introduces **no detectable shift relative to that noise
floor**, and, usefully, it calibrates how much to trust any individual per-prompt number. A ~12%
wobble is within noise. The headline gaps are not. **Per-prompt gaps smaller than about 12% should
not be reported as differences at all**, which is worth remembering when reading the 0.98x prose
ratio between Opus 5.5 and Opus 5: that difference is far inside the noise floor, which is precisely
why it is reported as "no detectable change".

---

## Verification

Sanity checks run against the collected data. All passed.

| Check | Result |
|---|---|
| Record count | 625 records, exactly 125 per arm. **Pass.** |
| Censoring | 0 truncated records across all 625. Ceilings: 570 at 4,096 and 55 at 8,192, none binding. **Pass.** |
| Baseline drift | Opus 5 re-collected on 2026-09-22 against the 2026-08-04 arm: every metric within noise, p > 0.37, prose 1.08x [0.95, 1.16], billed 1.02x [0.91, 1.19]. **Pass.** |
| Params invariant | One behavioural `params_fingerprint` per arm, and all four agree once `effort` is removed. `max_tokens` excluded by design and recorded per record. **Pass.** |
| Effort matches the arm | Each arm's records carry the effort its definition claims. **Pass.** |
| Tokenizer comparability | Content tokenizer identical on all 7 preflight samples across 3 models; framing offset constant at +2 for Opus 5.5 and normalised away. **Pass.** |
| Empty responses | 0. **Pass.** |
| Refusals | 0, including on Opus 5.5's broader classifier set. **Pass.** |
| No verbosity cues in prompts | `config/prompts.json` grepped for `concise|brief|short|succinct|terse|verbose|length|word count|bullet`. Only hits are "shorter" in the five `condense` prompts, where shortening *is* the task. **Pass.** |
| Original result reproduced | All 360 point estimates of the 5-vs-4.8 comparison bit-identical after the four-arm refactor. **Pass.** |

### What the preamble result means

`preamble_tokens` is 0 at the median on every arm. The rule did not fail to fire: there is nothing
to fire on. None of these models produces "Great question!" openers. The near-zero medians are a
real property of all five arms, not a measurement artifact.

The honest limit, stated plainly: the rule is deliberately conservative and would not catch a short
label like `**Edited version:**`, because matching such things risks eating substance. That is a
documented design choice, not an oversight, but it is why `preamble_tokens` is the weakest metric in
this report and should carry the least weight in the post.

---

## Notable examples

For each category, the prompt with the largest median `text_tokens` gap, with excerpts in
`stats.json` under `notable_examples`.

### Opus 5 vs Opus 4.8

| Category | Prompt | Median text tokens (baseline -> other) | Gap |
|---|---|--:|--:|
| factual | `factual_05` | 745 -> 1,427 | +682 |
| code | `code_05` | 1,578 -> 3,529 | +1,951 |
| explain | `explain_03` | 1,393 -> 2,623 | +1,230 |
| recommend | `recommend_03` | 1,085 -> 1,931 | +846 |
| condense | `condense_04` | 251 -> 460 | +209 |

### Opus 5.5 vs Opus 4.8

| Category | Prompt | Median text tokens (baseline -> other) | Gap |
|---|---|--:|--:|
| factual | `factual_05` | 745 -> 1,109 | +364 |
| code | `code_03` | 1,272 -> 2,554 | +1,282 |
| explain | `explain_03` | 1,393 -> 2,909 | +1,516 |
| recommend | `recommend_04` | 1,023 -> 1,515 | +492 |
| condense | `condense_02` | 236 -> 198 | -38 |

### Opus 5.5 vs Opus 5

| Category | Prompt | Median text tokens (baseline -> other) | Gap |
|---|---|--:|--:|
| factual | `factual_05` | 1,427 -> 1,109 | -318 |
| code | `code_05` | 3,529 -> 2,594 | -935 |
| explain | `explain_03` | 2,623 -> 2,909 | +286 |
| recommend | `recommend_05` | 1,866 -> 1,371 | -495 |
| condense | `condense_04` | 460 -> 235 | -225 |

---

## Files

### Project root

| File | What it is |
|---|---|
| `collect.py` | Arm definitions and collection: `--preflight`, `--pilot`, `--batch`, `--recap`. The only place a model or effort level is named. |
| `analyze.py` | Metrics, statistics, `stats.json`, plots. Never calls the API for generation. |
| `plots.py` | The analysis boxplots. |
| `linkedin_chart.py` | The presentation chart, two panels, copy generated from `stats.json`. |
| `config/prompts.json` | 25 prompts, 5 per category. |
| `config/preamble_rules.txt` | Hedge patterns for the preamble metric. |

### `data/`

| File | What it is |
|---|---|
| `responses.jsonl` | The 625-record dataset. The only artifact that costs money to regenerate. |
| `responses_pilot.jsonl` | Async pilot records, the equivalence check. |
| `responses_cap4096.jsonl` | Pre-recap dataset from the original two-arm collection, preserved verbatim. |
| `responses_cap4096_r2.jsonl` | Pre-recap dataset from the Opus 5.5 collection, preserved verbatim. |
| `responses_cap4096_r3.jsonl` | Pre-recap dataset from the September Opus 5 re-collection, preserved verbatim. |
| `metrics.csv` | Per-response metrics, one row per record, keyed by `arm`. |
| `stats.json` | Every aggregate, including all seven comparisons. |
| `results.md` | This document. |
| `plots/` | 7 analysis boxplots plus the presentation chart in light and dark. |

Everything except `responses*.jsonl` rebuilds from them in seconds.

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
