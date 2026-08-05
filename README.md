# Opus 4.8 vs Opus 5 — response verbosity

Does Claude Opus 5 write more than Opus 4.8, and if so, how much of the extra cost
is prose the user reads versus thinking they never see?

**Headline:** Opus 5's response text is **1.51× [1.38, 1.88]** the length of Opus
4.8's, while billed output tokens are **2.44× [1.84, 2.91]**. Roughly **55%** of the
extra billed tokens are thinking, not text. Full write-up: **[`data/results.md`](data/results.md)**.

## Layout

```
config/                  inputs — edit these to change the experiment
  prompts.json             25 prompts, 5 each across factual/code/explain/recommend/condense
  preamble_rules.txt       hedge patterns for the preamble metric
data/                    output — all regenerable except the responses
  responses.jsonl          the 250-record dataset (25 prompts × 2 models × 5 runs)
  responses_pilot.jsonl    30 async records, used to check batch/async equivalence
  responses_cap4096.jsonl  pre-recap dataset, kept for provenance
  metrics.csv              per-response metrics
  stats.json               every aggregate, including the inference results
  results.md               the report
  plots/                   7 analysis boxplots + the LinkedIn chart
collect.py               preflight → pilot → batch → recap
analyze.py               metrics, statistics, stats.json
plots.py                 the analysis boxplots
linkedin_chart.py        presentation chart for the post
```

`responses*.jsonl` are the only files that cost money to generate. Everything else in `data/`
rebuilds from them in seconds.

## Running it

```sh
python3 -m venv ~/.venvs/opus-5-verbosity        # NOT inside this directory, see requirements.txt
~/.venvs/opus-5-verbosity/bin/pip install -r requirements.txt
export ANTHROPIC_API_KEY=...                     # or: ant auth login

python collect.py --preflight   # verify model IDs, capabilities, tokenizer parity. ~free
python collect.py --pilot       # 30 async calls, ~$1
python collect.py --batch       # 250 calls via the Batch API, ~$5
python collect.py --recap       # re-collect any cell that hit max_tokens
python analyze.py               # metrics.csv, stats.json, plots
python linkedin_chart.py        # presentation chart
```

`analyze.py` never calls the API for generation, so metrics can be revised without
re-spending tokens. Its one API dependency is `count_tokens`, which is free and
cached to `data/token_cache.json`.

## Design decisions worth knowing

**Both models ran with identical parameters** — `max_tokens`, `thinking={"type":
"adaptive"}`, `effort=high`, no system prompt. `temperature` is absent because it
was removed on Opus 4.7 and later and returns a 400.

**Thinking was enabled symmetrically.** Opus 5 thinks by default; Opus 4.8 does
not. Thinking tokens are billed into `output_tokens`, so leaving each model on its
own default would have measured *whether it thought* rather than how much it wrote.

**The primary metric is visible response text**, not billed tokens. The two ratios
are independent, not a part and a whole.

**Token counts were verified comparable, not assumed** — `--preflight` counts
identical strings on both models and refuses to proceed unless they match.

**The unit of analysis is the prompt.** 125 responses per model
are 5 runs clustered inside 25 prompts, so tests collapse to per-prompt medians
(n = 25 pairs) and the bootstrap resamples prompts. Testing 125 vs 125 would
inflate n fivefold.

**The dataset is uncensored.** 11 responses originally hit the 4096-token cap, all
Opus 5's; every run of the four affected cells was re-collected at 8192. Whole
cells rather than just the capped runs, because the survivors in a censored cell
are short by construction and keeping them would bias the cell downward.
