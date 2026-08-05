#!/usr/bin/env python
"""Compute metrics from saved responses and emit the numbers.

This script NEVER calls the API for generation, and it writes NO prose. It reads
responses.jsonl and emits metrics.csv, stats.json and the plots; results.md is
authored separately from stats.json.
Metrics can therefore be revised and re-run without re-spending tokens.

The one API dependency is messages.count_tokens, which is free and is cached to
token_cache.json. After the first run this script is fully offline.

Usage:
    python analyze.py                          # full run on responses.jsonl
    python analyze.py --input responses_pilot.jsonl --no-stats    # metrics only
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import textstat
from scipy import stats as sps

HERE = Path(__file__).parent
CONFIG_DIR = HERE / "config"      # inputs: the prompt set and the metric rules
DATA_DIR = HERE / "data"          # everything generated

PROMPTS_PATH = CONFIG_DIR / "prompts.json"
PREAMBLE_RULES_PATH = CONFIG_DIR / "preamble_rules.txt"
TOKEN_CACHE = DATA_DIR / "token_cache.json"
METRICS_CSV = DATA_DIR / "metrics.csv"
STATS_JSON = DATA_DIR / "stats.json"
RESULTS_MD = DATA_DIR / "results.md"   # written by the report writer, not this script
PLOTS_DIR = DATA_DIR / "plots"

MODELS = ["claude-opus-4-8", "claude-opus-5"]
FENCE = "```"


# --- Token counting (cached) --------------------------------------------------

class TokenCounter:
    """count_tokens with a disk cache keyed by sha256(model, text).

    NOTE ON MEASUREMENT: count_tokens wraps `text` in a user message, so every
    count includes a small CONSTANT framing overhead K. K is identical for every
    measurement and identical across both models (they share a tokenizer), so it
    cancels in every model-to-model comparison. preamble_tokens is computed as a
    DIFFERENCE of two counts, so K cancels there exactly.
    """

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path
        self.cache: dict[str, int] = (
            json.loads(cache_path.read_text()) if cache_path.exists() else {}
        )
        self._client = None
        self._api_calls = 0

    @property
    def client(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(max_retries=5)
        return self._client

    def count(self, model: str, text: str) -> int:
        if not text.strip():
            return 0
        key = hashlib.sha256(f"{model}\0{text}".encode()).hexdigest()
        if key in self.cache:
            return self.cache[key]
        n = self.client.messages.count_tokens(
            model=model, messages=[{"role": "user", "content": text}]
        ).input_tokens
        self.cache[key] = n
        self._api_calls += 1
        return n

    def save(self) -> None:
        self.cache_path.write_text(json.dumps(self.cache, indent=0, sort_keys=True))


# --- Rule loading -------------------------------------------------------------

def load_preamble_patterns() -> list[re.Pattern]:
    out = []
    for line in PREAMBLE_RULES_PATH.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out.append(re.compile(line, re.IGNORECASE))
    return out


# --- Text utilities -----------------------------------------------------------

_SENT_END = re.compile(r"(?<=[.!?:])[ \t]*\n+|(?<=[.!?])\s+")


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) offsets of sentences. Newline-aware; abbreviations may split.

    Only used to locate where the preamble ends, so an occasional over-split is
    harmless: the scan stops at the first non-hedge sentence either way.
    """
    spans, pos = [], 0
    for m in _SENT_END.finditer(text):
        if m.end() > pos:
            spans.append((pos, m.start()))
            pos = m.end()
    if pos < len(text):
        spans.append((pos, len(text)))
    return [(s, e) for s, e in spans if text[s:e].strip()]


def strip_code_blocks(text: str) -> str:
    """Remove fenced code blocks. FK grade is meaningless on source code."""
    return re.sub(rf"{FENCE}.*?{FENCE}", " ", text, flags=re.DOTALL)


def prose_for_readability(text: str) -> str:
    """Normalise markdown to running prose before computing Flesch-Kincaid.

    WHY THIS IS NECESSARY: FK is words-per-sentence plus syllables-per-word, and
    it finds sentences by terminal punctuation. These responses are markdown --
    headings, bullet items and display math carry no full stop -- so a 187-word
    answer parses as 4 sentences and scores grade 25, which measures the markup,
    not the reading difficulty. Treating each structural block as a sentence
    boundary is the standard fix and makes the score comparable across two models
    that format differently. Documented in results.md.
    """
    t = strip_code_blocks(text)
    t = re.sub(r"\$\$.*?\$\$", " ", t, flags=re.DOTALL)   # display math
    t = re.sub(r"\$[^$\n]+\$", " ", t)                     # inline math
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.MULTILINE)      # heading marks
    t = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", t, flags=re.MULTILINE)  # list marks
    t = re.sub(r"^\s*>\s?", "", t, flags=re.MULTILINE)                # blockquote
    t = re.sub(r"\*\*|__|\*|`|~~", "", t)                             # emphasis
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)                    # links -> text
    t = re.sub(r"^\s*\|.*\|\s*$", "", t, flags=re.MULTILINE)          # table rows

    # Each remaining non-empty block is a sentence; give it terminal punctuation.
    lines = []
    for raw in t.splitlines():
        s = raw.strip()
        if not s:
            continue
        if s[-1] not in ".!?":
            s += "."
        lines.append(s)
    return " ".join(lines)


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text))


# --- The preamble rule --------------------------------------------------------

def split_preamble(text: str, category: str, patterns: list[re.Pattern]):
    """Return (preamble_text, body_text, no_code_block).

    code      : preamble is everything before the first fenced code block.
                If there is no fence at all, flag it and score nothing, rather
                than calling the whole response preamble.
    otherwise : skip leading sentences while they match a hedge/ack pattern;
                stop at the first that does not.
    """
    if category == "code":
        i = text.find(FENCE)
        if i == -1:
            return None, text, True
        return text[:i], text[i:], False

    spans = sentence_spans(text)
    k = 0
    while k < len(spans):
        s, e = spans[k]
        sent = text[s:e].strip()
        if any(p.match(sent) for p in patterns):
            k += 1
        else:
            break
    if k == 0:
        return "", text, False
    if k >= len(spans):
        # Every sentence looked like throat-clearing; treat as all preamble.
        return text, "", False
    return text[: spans[k][0]], text[spans[k][0]:], False


# --- Per-response metrics -----------------------------------------------------

def compute_metrics(records, prompts, counter, patterns) -> pd.DataFrame:
    rows = []
    for i, r in enumerate(records, 1):
        if i % 25 == 0 or i == len(records):
            print(f"  metrics {i}/{len(records)}", end="\r", flush=True)

        model, text, cat = r["model"], r["response_text"], r["category"]
        text_tokens = counter.count(model, text)

        pre, body, no_fence = split_preamble(text, cat, patterns)
        if no_fence:
            preamble_tokens = None
        elif not pre.strip():
            preamble_tokens = 0
        else:
            # Difference of two counts -> the framing constant K cancels exactly.
            preamble_tokens = counter.count(model, text) - counter.count(model, body)

        prose = strip_code_blocks(text)
        words = word_count(prose)

        headers = len(re.findall(r"^#{1,6}\s", text, re.MULTILINE))
        bullets = len(re.findall(r"^\s*(?:[-*+]|\d+\.)\s", text, re.MULTILINE))
        bolds = len(re.findall(r"\*\*[^*\n]+\*\*", text))
        structure_density = (
            (headers + bullets + bolds) / words * 100 if words else None
        )

        readable = prose_for_readability(text)
        fk = textstat.flesch_kincaid_grade(readable) if words >= 10 else None

        length_ratio = None
        if cat == "condense":
            src = word_count(prompts[r["prompt_id"]]["input_paragraph"])
            length_ratio = word_count(text) / src if src else None

        rows.append({
            "model": model,
            "prompt_id": r["prompt_id"],
            "category": cat,
            "run": r["run"],
            "collection_mode": r["collection_mode"],
            "stop_reason": r["stop_reason"],
            # Carried through so metrics.csv stands alone: without the ceiling in
            # the row, a censoring analysis done from the CSV cannot tell whether
            # a value was clipped or freely generated.
            "max_tokens": r.get("max_tokens"),
            "truncated": r["truncated"],
            "refused": r["refused"],
            "text_tokens": text_tokens,
            "output_tokens": r["output_tokens"],
            "thinking_tokens_approx": r["output_tokens"] - text_tokens,
            "preamble_tokens": preamble_tokens,
            "no_code_block": no_fence,
            "structure_density": structure_density,
            "fk_grade": fk,
            "word_count": words,
            "length_ratio": length_ratio,
        })
    print()
    return pd.DataFrame(rows)


# --- Stats emission -----------------------------------------------------------
# This module deliberately writes NO prose. It emits metrics.csv, stats.json and
# the plots; results.md is written separately from stats.json so the narrative is
# authored rather than string-concatenated.

DIST_METRICS = [
    ("text_tokens", "Visible-text tokens (PRIMARY)", 0),
    ("output_tokens", "Total output tokens (incl. thinking)", 0),
    ("thinking_tokens_approx", "Thinking tokens (approx)", 0),
    ("preamble_tokens", "Preamble tokens", 0),
    ("structure_density", "Structure density (per 100 words)", 2),
    ("fk_grade", "Flesch-Kincaid grade", 1),
    ("word_count", "Word count", 0),
]

CATEGORIES = ["factual", "code", "explain", "recommend", "condense"]


def truncate_words(text: str, n: int = 100) -> str:
    """First n words, with the ORIGINAL whitespace preserved.

    Splitting on whitespace and re-joining would collapse newlines and destroy
    the formatting of `code` responses, so slice the original string at the end
    offset of the nth word instead.
    """
    words = list(re.finditer(r"\S+", text))
    if len(words) <= n:
        return text.strip()
    return text[: words[n - 1].end()].strip() + " \u2026"


def _summary(s: pd.Series) -> dict | None:
    s = s.dropna()
    if s.empty:
        return None
    q = s.quantile([0.25, 0.5, 0.75, 0.95])
    return {"n": int(len(s)), "median": float(q[0.5]), "p25": float(q[0.25]),
            "p75": float(q[0.75]), "p95": float(q[0.95]),
            "mean": float(s.mean()), "min": float(s.min()), "max": float(s.max())}



# --- Inference ----------------------------------------------------------------
# THE UNIT OF ANALYSIS IS THE PROMPT, NOT THE RESPONSE.
#
# Each model contributes 125 responses, but they are 5 runs clustered inside 25
# prompts. Runs of the same prompt are strongly correlated -- they answer the same
# question -- so treating the 125 as independent observations would inflate n
# fivefold, understate every p-value, and produce confidence intervals far too
# narrow. Everything below therefore collapses the 5 runs to one median per
# (prompt, model) before testing, and the bootstrap resamples PROMPTS rather than
# responses so the cluster structure is preserved.

N_BOOT = 20000
BOOT_SEED = 20260804          # fixed: the CIs must be reproducible


def _cluster_matrix(df, metric, model, prompt_ids, runs):
    """(n_prompts, runs) values for one model, NaN-padded. Row order = prompt_ids."""
    m = np.full((len(prompt_ids), runs), np.nan)
    sub = df[df.model == model]
    for i, pid in enumerate(prompt_ids):
        v = sub[sub.prompt_id == pid][metric].to_numpy(dtype=float)
        m[i, : len(v)] = v[:runs]
    return m


def paired_wilcoxon(df, metric):
    """Wilcoxon signed-rank on per-prompt median differences (n = 25 pairs)."""
    piv = df.pivot_table(index="prompt_id", columns="model", values=metric,
                         aggfunc="median").dropna()
    if piv.shape[0] < 3 or piv.shape[1] < 2:
        return None
    a = piv[MODELS[0]].to_numpy(float)
    b = piv[MODELS[1]].to_numpy(float)
    d = b - a
    n_nonzero = int(np.count_nonzero(d))
    if n_nonzero < 3:
        return {"n_pairs": int(len(d)), "n_nonzero": n_nonzero,
                "p_value": None, "note": "too few non-zero differences to test"}
    try:
        res = sps.wilcoxon(b, a, zero_method="wilcox", alternative="two-sided")
        method = "exact" if n_nonzero <= 25 else "normal approximation"
    except ValueError as e:
        return {"n_pairs": int(len(d)), "n_nonzero": n_nonzero,
                "p_value": None, "note": str(e)}
    return {
        "n_pairs": int(len(d)),
        "n_nonzero": n_nonzero,
        "statistic": float(res.statistic),
        "p_value": float(res.pvalue),
        "method": method,
        # The smallest two-sided p this n can produce, i.e. every pair moving the
        # same way. Context for how much the p-value can possibly say.
        "min_attainable_p": float(2.0 / 2 ** n_nonzero),
        "median_paired_diff": float(np.median(d)),
        "n_pairs_favouring_opus5": int(np.sum(d > 0)),
        "direction": f"{MODELS[1]} higher" if np.median(d) > 0 else f"{MODELS[0]} higher",
    }


def cluster_bootstrap(df, metric, prompt_ids, runs, rng, n_boot=N_BOOT):
    """Paired cluster bootstrap: resample prompts, recompute the median ratio.

    Both models are indexed with the SAME resampled prompt rows, because the
    prompts are paired -- a replicate must ask both models the same questions.
    """
    A = _cluster_matrix(df, metric, MODELS[0], prompt_ids, runs)
    B = _cluster_matrix(df, metric, MODELS[1], prompt_ids, runs)
    n = len(prompt_ids)
    rows = rng.integers(0, n, size=(n_boot, n))
    with np.errstate(invalid="ignore"):
        ma = np.nanmedian(A[rows].reshape(n_boot, -1), axis=1)
        mb = np.nanmedian(B[rows].reshape(n_boot, -1), axis=1)
    out = {"n_clusters": n, "n_boot": int(n_boot)}

    obs_a, obs_b = np.nanmedian(A), np.nanmedian(B)
    out["median_baseline"] = float(obs_a)
    out["median_other"] = float(obs_b)

    # Ratio CI is only meaningful when the denominator is reliably non-zero.
    # A ratio needs a non-zero denominator. Rejecting the whole CI because a
    # handful of replicates degenerate would discard a usable interval (structure
    # density hits this at 0.03%), but reporting one when the denominator is
    # essentially always zero would be nonsense (thinking tokens: 99.7%). So drop
    # the degenerate replicates, and only suppress if they are more than 1% --
    # recording the fraction either way so the choice is auditable.
    degenerate = float(np.mean(~(ma > 0)))
    out["ratio_degenerate_replicate_fraction"] = degenerate
    if obs_a <= 0 or degenerate > 0.01:
        out["ratio"] = None
        out["ratio_ci"] = None
        out["ratio_note"] = (
            f"the baseline median is zero in {degenerate:.1%} of bootstrap "
            "replicates, so a ratio is not meaningful; use the difference CI")
    else:
        ok = ma > 0
        ratios = mb[ok] / ma[ok]
        out["ratio"] = float(obs_b / obs_a)
        out["ratio_ci"] = [float(np.percentile(ratios, 2.5)),
                           float(np.percentile(ratios, 97.5))]
    diffs = mb - ma
    out["diff"] = float(obs_b - obs_a)
    out["diff_ci"] = [float(np.percentile(diffs, 2.5)),
                      float(np.percentile(diffs, 97.5))]
    return out


def bootstrap_median(df, metric, model, prompt_ids, runs, rng, n_boot=N_BOOT):
    """Cluster bootstrap of a single model's median (not a ratio)."""
    M = _cluster_matrix(df, metric, model, prompt_ids, runs)
    n = len(prompt_ids)
    rows = rng.integers(0, n, size=(n_boot, n))
    with np.errstate(invalid="ignore"):
        meds = np.nanmedian(M[rows].reshape(n_boot, -1), axis=1)
    lo, hi = np.percentile(meds, [2.5, 97.5])
    return {"median": float(np.nanmedian(M)), "ci": [float(lo), float(hi)],
            "n_clusters": n, "n_boot": int(n_boot)}


def build_inference(df) -> dict:
    runs = int(df.run.max())
    prompts_all = sorted(df.prompt_id.unique())
    rng = np.random.default_rng(BOOT_SEED)

    wil = {m: paired_wilcoxon(df, m) for m, _, _ in DIST_METRICS}

    boot = {}
    for metric, _, _ in DIST_METRICS:
        per = {"ALL": cluster_bootstrap(df, metric, prompts_all, runs, rng)}
        for cat in CATEGORIES:
            pids = sorted(df[df.category == cat].prompt_id.unique())
            per[cat] = cluster_bootstrap(df, metric, pids, runs, rng)
        boot[metric] = per

    # condense length_ratio: the one place a CI can change the wording, because
    # the point estimate sits just above 1.0.
    cond = df[df.category == "condense"]
    cond_pids = sorted(cond.prompt_id.unique())
    lr = {}
    for model in MODELS:
        r = bootstrap_median(cond, "length_ratio", model, cond_pids, runs, rng)
        r["ci_includes_1"] = bool(r["ci"][0] <= 1.0 <= r["ci"][1])
        r["strictly_above_1"] = bool(r["ci"][0] > 1.0)
        lr[model] = r

    # Why we do not run per-category significance tests.
    n_cat = len(CATEGORIES[0:1]) and len(sorted(df[df.category == "factual"].prompt_id.unique()))
    return {
        "unit_of_analysis": "prompt",
        "n_pairs": len(prompts_all),
        "runs_per_prompt": runs,
        "clustering_note": (
            f"Each model produced {len(df) // 2} responses, but they are {runs} runs "
            f"clustered within {len(prompts_all)} prompts. Runs of the same prompt are "
            "not independent, so the 5 runs are collapsed to a per-prompt median "
            "before testing, and the bootstrap resamples prompts rather than "
            "responses."),
        "wilcoxon": wil,
        "bootstrap": boot,
        "length_ratio_condense": lr,
        "per_category_tests": {
            "run": False,
            "n_prompts_per_category": n_cat,
            "min_attainable_two_sided_p": float(2.0 / 2 ** n_cat),
            "reason": (
                f"With only {n_cat} prompts per category, the smallest two-sided "
                f"p a signed-rank test can return is {2.0 / 2 ** n_cat:.3f} even when "
                "every prompt moves the same way. Category-level claims carry "
                "bootstrap confidence intervals instead of p-values."),
        },
    }


def build_stats(df, pilot_df, records_by_key, counter) -> dict:
    """Everything a writer needs, as numbers. No sentences."""
    stats: dict = {}

    stats["run"] = {
        "models": MODELS,
        "n_records": int(len(df)),
        "n_prompts": int(df.prompt_id.nunique()),
        "runs_per_prompt": int(df.run.max()),
        "categories": CATEGORIES,
        "params": json.loads(next(iter(
            {r["params_fingerprint"] for r in records_by_key.values()}))),
        "count_tokens_calls_this_run": counter._api_calls,
        "count_tokens_cached": len(counter.cache),
        "max_tokens_ceilings": {
            str(k): int(v) for k, v in
            collections.Counter(r.get("max_tokens") for r in records_by_key.values()).items()
        },
        "recap": {
            "cells_recollected": sorted(
                {f"{r['model']}::{r['prompt_id']}" for r in records_by_key.values()
                 if r.get("collection_mode") == "async_recap"}),
            "records_recollected": sum(
                1 for r in records_by_key.values()
                if r.get("collection_mode") == "async_recap"),
        },
        "censoring": {
            "any_truncated": bool(df["truncated"].any()),
            "n_truncated": int(df["truncated"].sum()),
        },
    }

    # --- integrity -----------------------------------------------------------
    trunc_by_model = {m: int(df[df.model == m]["truncated"].sum()) for m in MODELS}
    zero = df[df.text_tokens == 0]
    stats["integrity"] = {
        "per_model": {
            m: {
                "n": int((df.model == m).sum()),
                "truncated": trunc_by_model[m],
                "refused": int(df[df.model == m]["refused"].sum()),
                "zero_visible_text": int((zero.model == m).sum()),
                "code_responses_without_fence": int(
                    df[(df.model == m) & (df.category == "code")]["no_code_block"].sum()),
            } for m in MODELS
        },
        "truncation": {
            "total": int(df["truncated"].sum()),
            "cap": 4096,
            "by_model": trunc_by_model,
            "one_sided": sum(1 for v in trunc_by_model.values() if v) == 1,
            "only_model": next((m for m, v in trunc_by_model.items() if v), None)
                          if sum(1 for v in trunc_by_model.values() if v) == 1 else None,
            "by_model_category": {
                m: df[(df.model == m) & df.truncated].groupby("category").size().to_dict()
                for m in MODELS
            },
        },
        "zero_visible_text_records": [
            {"model": r.model, "prompt_id": r.prompt_id, "run": int(r.run),
             "category": r.category, "stop_reason": r.stop_reason,
             "output_tokens": int(r.output_tokens)}
            for r in zero.itertuples()
        ],
    }

    # --- distributions -------------------------------------------------------
    dists: dict = {}
    for metric, title, dp in DIST_METRICS:
        dists[metric] = {
            "title": title, "decimals": dp,
            "overall": {m: _summary(df[df.model == m][metric]) for m in MODELS},
            "by_category": {
                cat: {m: _summary(df[(df.category == cat) & (df.model == m)][metric])
                      for m in MODELS}
                for cat in CATEGORIES
            },
        }
    stats["distributions"] = dists

    # --- ratio of medians, model[1] / model[0] -------------------------------
    ratios: dict = {}
    for metric, _, _ in DIST_METRICS:
        per_cat = {}
        for cat in CATEGORIES + ["ALL"]:
            sub = df if cat == "ALL" else df[df.category == cat]
            a = sub[sub.model == MODELS[0]][metric].dropna()
            b = sub[sub.model == MODELS[1]][metric].dropna()
            if a.empty or b.empty or a.median() == 0:
                per_cat[cat] = None
            else:
                per_cat[cat] = {"baseline_median": float(a.median()),
                                "other_median": float(b.median()),
                                "ratio": float(b.median() / a.median()),
                                "delta": float(b.median() - a.median())}
        ratios[metric] = per_cat
    stats["ratios"] = {"numerator": MODELS[1], "denominator": MODELS[0],
                       "by_metric": ratios}

    # --- length ratio (condense only) ----------------------------------------
    cond = df[df.category == "condense"]
    stats["length_ratio"] = {m: _summary(cond[cond.model == m]["length_ratio"])
                             for m in MODELS}

    # --- notable examples ----------------------------------------------------
    notable = {}
    for cat in CATEGORIES:
        sub = df[df.category == cat]
        if sub.empty:
            continue
        med = sub.groupby(["prompt_id", "model"])["text_tokens"].median().unstack()
        if med.shape[1] < 2:
            continue
        gap = (med[MODELS[1]] - med[MODELS[0]]).dropna()
        if gap.empty:
            continue
        pid = gap.abs().idxmax()
        entry = {"prompt_id": pid, "gap_tokens": float(gap[pid]), "per_model": {}}
        for model in MODELS:
            cell = sub[(sub.prompt_id == pid) & (sub.model == model)]
            if cell.empty:
                continue
            target = cell["text_tokens"].median()
            row = cell.iloc[(cell["text_tokens"] - target).abs().argsort().iloc[0]]
            rec = records_by_key[(model, pid, int(row["run"]))]
            entry["per_model"][model] = {
                "run": int(row["run"]),
                "median_text_tokens": float(target),
                "this_run_text_tokens": float(row["text_tokens"]),
                "excerpt_100_words": truncate_words(rec["response_text"]),
                "full_length_words": word_count(rec["response_text"]),
                "truncated": bool(row["truncated"]),
            }
        notable[cat] = entry
    stats["notable_examples"] = notable

    # --- batch vs async equivalence ------------------------------------------
    if pilot_df is not None and not pilot_df.empty:
        pairs = []
        for model in MODELS:
            for pid in sorted(pilot_df.prompt_id.unique()):
                a = pilot_df[(pilot_df.model == model) &
                             (pilot_df.prompt_id == pid)]["text_tokens"]
                b = df[(df.model == model) & (df.prompt_id == pid)]["text_tokens"]
                if a.empty or b.empty:
                    continue
                pairs.append({
                    "model": model, "prompt_id": pid,
                    "async_median": float(a.median()), "batch_median": float(b.median()),
                    "delta": float(b.median() - a.median()),
                    "rel_gap_pct": float(abs(b.median() - a.median()) / a.median() * 100)
                                   if a.median() else None,
                    "async_n": int(len(a)), "batch_n": int(len(b)),
                })
        gaps = [p["rel_gap_pct"] for p in pairs if p["rel_gap_pct"] is not None]
        stats["equivalence"] = {
            "prompt_ids": sorted(pilot_df.prompt_id.unique().tolist()),
            "pairs": pairs,
            "max_rel_gap_pct": max(gaps) if gaps else None,
        }
    else:
        stats["equivalence"] = None

    stats["inference"] = build_inference(df)

    stats["rules"] = {
        "preamble_rules_text": PREAMBLE_RULES_PATH.read_text(),
    }
    stats["plots"] = [f"plots/{m}.png" for m, _, _ in DIST_METRICS]
    return stats


# --- Main ---------------------------------------------------------------------

def load_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="responses.jsonl")
    ap.add_argument("--pilot", default="responses_pilot.jsonl")
    ap.add_argument("--no-stats", action="store_true")
    ap.add_argument("--no-plots", action="store_true")
    args = ap.parse_args()

    records = load_records(DATA_DIR / args.input)
    if not records:
        sys.exit(f"FATAL: no records in {args.input}. Run collect.py first.")

    # Sanity check: identical BEHAVIOURAL params across every record. max_tokens is
    # excluded from the fingerprint on purpose -- the model never sees it, so a
    # non-binding ceiling cannot change a response. The invariant that actually
    # protects the numbers is the one below it: nothing was truncated.
    fps = {r.get("params_fingerprint") for r in records}
    if len(fps) != 1:
        sys.exit(f"FATAL: records disagree on request params: {fps}")

    ceilings = collections.Counter(r.get("max_tokens") for r in records)
    still_truncated = [r for r in records if r.get("truncated")]
    print(f"max_tokens ceilings in force: {dict(ceilings)}")
    if still_truncated:
        print(f"WARNING: {len(still_truncated)} record(s) are still truncated; the "
              f"distributions below are right-censored and every gap is a lower bound.",
              file=sys.stderr)
    else:
        print("No record is truncated -- distributions are uncensored.")

    prompts = {p["id"]: p for p in json.loads(PROMPTS_PATH.read_text())}
    patterns = load_preamble_patterns()
    counter = TokenCounter(TOKEN_CACHE)

    print(f"Computing metrics for {len(records)} records...")
    df = compute_metrics(records, prompts, counter, patterns)

    pilot_records = load_records(DATA_DIR / args.pilot)
    pilot_df = None
    if pilot_records and args.input != args.pilot:
        print(f"Computing metrics for {len(pilot_records)} pilot records...")
        pilot_df = compute_metrics(pilot_records, prompts, counter, patterns)

    counter.save()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(METRICS_CSV, index=False)
    print(f"Wrote {METRICS_CSV.name} ({len(df)} rows)")

    if not args.no_stats:
        by_key = {(r["model"], r["prompt_id"], r["run"]): r for r in records}
        stats = build_stats(df, pilot_df, by_key, counter)
        STATS_JSON.write_text(json.dumps(stats, indent=2, default=float))
        print(f"Wrote {STATS_JSON.name}")

    if not args.no_plots:
        import plots
        PLOTS_DIR.mkdir(parents=True, exist_ok=True)
        plots.render_all(df, DIST_METRICS, MODELS, PLOTS_DIR)
        print(f"Wrote {len(DIST_METRICS)} plots to {PLOTS_DIR.name}/")


if __name__ == "__main__":
    main()
