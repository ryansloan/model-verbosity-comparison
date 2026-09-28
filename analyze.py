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
import zlib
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

# Arm definitions live in collect.py, the only place that can actually produce an
# arm. They are imported rather than re-declared: this file used to keep its own
# copy of the model list, which is exactly the kind of duplication that drifts.
from collect import (ARMS, ARM_BY_ID, ARM_IDS, BASELINE_ARM,  # noqa: E402
                     MAX_TOKENS, arm_id, record_arm)

ARM_LABEL = {a["id"]: a["label"] for a in ARMS}

OPUS_4_8 = arm_id("claude-opus-4-8", "high")
OPUS_5 = arm_id("claude-opus-5", "high")
OPUS_5_5 = arm_id("claude-opus-5-5", "high")
OPUS_5_5_DEFAULT = arm_id("claude-opus-5-5", "medium")
OPUS_5_SEP2026 = arm_id("claude-opus-5", "high", "sep2026")


def comparison_id(baseline: str, other: str) -> str:
    return f"{other}__vs__{baseline}"


# Every inference is a (baseline, other) pair reported as other/baseline. Opus 4.8
# stays the denominator for the headline numbers so the published ratios keep their
# meaning; the other three pairs answer questions the baseline alone cannot.
COMPARISONS = [
    {"baseline": OPUS_4_8, "other": OPUS_5,
     "question": "the original published result, which must reproduce unchanged"},
    {"baseline": OPUS_4_8, "other": OPUS_5_5,
     "question": "generational change from 4.8 to 5.5 at matched effort"},
    {"baseline": OPUS_5, "other": OPUS_5_5,
     "question": "whether the newest release reversed the trend, at matched effort"},
    {"baseline": OPUS_5_5, "other": OPUS_5_5_DEFAULT,
     "question": "the pure effort effect inside one model, high vs its medium default"},
    {"baseline": OPUS_4_8, "other": OPUS_5_5_DEFAULT,
     "question": "what a caller who sets no effort receives today, against 4.8"},
    # Appended, not inserted: NOTABLE_COMPARISON_IDS takes the first three, and
    # Holm adjusts within each metric over every comparison present, so adding
    # these two tightens the published adjusted p-values slightly (7 tests per
    # metric instead of 5). Raw p-values are unaffected.
    {"baseline": OPUS_5, "other": OPUS_5_SEP2026,
     "question": "drift: the same model at the same effort, August vs September 2026"},
    {"baseline": OPUS_5_SEP2026, "other": OPUS_5_5,
     "question": "the headline 5.5-vs-5 comparison against a contemporaneous Opus 5 baseline"},
]
for _c in COMPARISONS:
    _c["id"] = comparison_id(_c["baseline"], _c["other"])
    _c["label"] = f"{ARM_LABEL[_c['other']]} vs {ARM_LABEL[_c['baseline']]}"

# Notable examples embed full response text, so they are built only for the three
# comparisons a reader actually needs excerpts for, not all five.
NOTABLE_COMPARISON_IDS = [c["id"] for c in COMPARISONS[:3]]

FENCE = "```"


# --- Token counting (cached) --------------------------------------------------

# Probes for calibrating the framing overhead. Deliberately spread across length
# and content type: if the offset were content-dependent these would disagree.
FRAMING_PROBES = ("x", "Hello world.", "## Heading\n\n- **bold** item\n",
                  "```python\ndef f(xs):\n    return sum(xs)\n```")


class TokenCounter:
    """count_tokens with a disk cache keyed by sha256(model, text).

    NOTE ON MEASUREMENT: count_tokens wraps `text` in a user message, so every
    count includes a CONSTANT framing overhead K. K cancels inside a single model,
    which is why preamble_tokens (a DIFFERENCE of two counts on one model) is
    exact either way.

    K is NOT the same on every model. Opus 4.8 and Opus 5 share a value; Opus 5.5
    frames a user message with 2 more tokens. The models share a content tokenizer
    -- the offset is exactly +2 whether the text is 7 tokens or 3,674 -- so counts
    are comparable once each model is normalised to the reference model's framing.
    That normalisation is what this class applies, and `framing_offset` re-derives
    it from the API rather than trusting a constant written down here.

    Leaving it uncorrected would have inflated every Opus 5.5 text_tokens by 2 and
    deflated its thinking_tokens_approx by the same, systematically and silently.
    """

    def __init__(self, cache_path: Path, reference_model: str):
        self.cache_path = cache_path
        self.cache: dict[str, int] = (
            json.loads(cache_path.read_text()) if cache_path.exists() else {}
        )
        self.reference_model = reference_model
        self._offsets: dict[str, int] = {}
        self._client = None
        self._api_calls = 0

    @property
    def client(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(max_retries=5)
        return self._client

    def _raw(self, model: str, text: str) -> int:
        """Cached count_tokens, framing included. The cache stores RAW counts, so
        it stays valid if the normalisation below is ever revised."""
        key = hashlib.sha256(f"{model}\0{text}".encode()).hexdigest()
        if key in self.cache:
            return self.cache[key]
        n = self.client.messages.count_tokens(
            model=model, messages=[{"role": "user", "content": text}]
        ).input_tokens
        self.cache[key] = n
        self._api_calls += 1
        return n

    def framing_offset(self, model: str) -> int:
        """This model's framing overhead minus the reference model's.

        Measured, not assumed. If the probes disagree the difference is
        content-dependent, which would mean a genuinely different content
        tokenizer -- at which point text-token comparisons across models are
        invalid and the run must stop rather than quietly report a biased ratio.
        """
        if model not in self._offsets:
            if model == self.reference_model:
                self._offsets[model] = 0
            else:
                deltas = {self._raw(model, p) - self._raw(self.reference_model, p)
                          for p in FRAMING_PROBES}
                if len(deltas) != 1:
                    sys.exit(
                        f"FATAL: {model} differs from {self.reference_model} by a "
                        f"CONTENT-DEPENDENT number of tokens {sorted(deltas)}. That is a "
                        "different content tokenizer, not a framing constant, so "
                        "text_tokens is not comparable across these models. Report word "
                        "counts instead, or drop the model.")
                self._offsets[model] = deltas.pop()
        return self._offsets[model]

    def count(self, model: str, text: str) -> int:
        """Content tokens, normalised to the reference model's framing."""
        if not text.strip():
            return 0
        return self._raw(model, text) - self.framing_offset(model)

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
        # Tokens are counted per MODEL, not per arm: the tokenizer is a property of
        # the model, so the two Opus 5.5 arms share cache entries rather than
        # re-counting identical strings.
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
            "arm": record_arm(r),
            "model": model,
            "effort": r.get("effort", "high"),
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
# Each arm contributes 125 responses, but they are 5 runs clustered inside 25
# prompts. Runs of the same prompt are strongly correlated -- they answer the same
# question -- so treating the 125 as independent observations would inflate n
# fivefold, understate every p-value, and produce confidence intervals far too
# narrow. Everything below therefore collapses the 5 runs to one median per
# (prompt, arm) before testing, and the bootstrap resamples PROMPTS rather than
# responses so the cluster structure is preserved.

N_BOOT = 20000
BOOT_SEED = 20260804          # fixed: the CIs must be reproducible


def _rng(*key) -> np.random.Generator:
    """Deterministic generator for ONE bootstrap, seeded from that bootstrap's identity.

    This used to be a single generator created once and threaded through every
    call, which made the draws a given interval received depend on how many other
    intervals were computed before it. Adding an arm would then shift already
    published CIs for no reason other than ordering. Seeding per
    (comparison, metric, category) makes each interval reproducible on its own and
    independent of what else the run computes.

    zlib.crc32 rather than hash(): hash() is salted per process, so it would give
    different CIs on every run.
    """
    tag = "|".join(str(k) for k in key)
    return np.random.default_rng([BOOT_SEED, zlib.crc32(tag.encode())])


def holm(pvalues: dict) -> dict:
    """Holm-Bonferroni adjusted p-values. Keys with a None p are passed through.

    Holm rather than Bonferroni because it is uniformly more powerful at the same
    familywise error rate, and step-down rather than raw because this run makes
    several comparisons per metric where the original made one.
    """
    items = [(k, v) for k, v in pvalues.items() if v is not None]
    out = {k: None for k in pvalues}
    if not items:
        return out
    items.sort(key=lambda kv: kv[1])
    m = len(items)
    running = 0.0
    for i, (k, p) in enumerate(items):
        running = max(running, (m - i) * p)
        out[k] = float(min(1.0, running))
    return out


def _cluster_matrix(df, metric, arm, prompt_ids, runs):
    """(n_prompts, runs) values for one arm, NaN-padded. Row order = prompt_ids."""
    m = np.full((len(prompt_ids), runs), np.nan)
    sub = df[df.arm == arm]
    for i, pid in enumerate(prompt_ids):
        v = sub[sub.prompt_id == pid][metric].to_numpy(dtype=float)
        m[i, : len(v)] = v[:runs]
    return m


def paired_wilcoxon(df, metric, a_arm, b_arm):
    """Wilcoxon signed-rank on per-prompt median differences (n = 25 pairs).

    Pairs are formed on the PROMPT: a replicate asks both arms the same question,
    which is what makes the signed-rank test applicable at all.
    """
    piv = df[df.arm.isin([a_arm, b_arm])].pivot_table(
        index="prompt_id", columns="arm", values=metric, aggfunc="median").dropna()
    if piv.shape[0] < 3 or a_arm not in piv.columns or b_arm not in piv.columns:
        return None
    a = piv[a_arm].to_numpy(float)
    b = piv[b_arm].to_numpy(float)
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
        # Named for its role, not for a specific model: the old name hardcoded
        # "opus5" as the other arm and would have silently mislabelled every
        # comparison that does not involve it.
        "n_pairs_favouring_other": int(np.sum(d > 0)),
        "direction": f"{b_arm} higher" if np.median(d) > 0 else f"{a_arm} higher",
    }


def cluster_bootstrap(df, metric, a_arm, b_arm, prompt_ids, runs, rng, n_boot=N_BOOT):
    """Paired cluster bootstrap: resample prompts, recompute the median ratio.

    Both arms are indexed with the SAME resampled prompt rows, because the
    prompts are paired -- a replicate must ask both arms the same questions.
    """
    A = _cluster_matrix(df, metric, a_arm, prompt_ids, runs)
    B = _cluster_matrix(df, metric, b_arm, prompt_ids, runs)
    n = len(prompt_ids)
    rows = rng.integers(0, n, size=(n_boot, n))
    with np.errstate(invalid="ignore"):
        ma = np.nanmedian(A[rows].reshape(n_boot, -1), axis=1)
        mb = np.nanmedian(B[rows].reshape(n_boot, -1), axis=1)
    out = {"n_clusters": n, "n_boot": int(n_boot),
           "baseline_arm": a_arm, "other_arm": b_arm}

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


def bootstrap_median(df, metric, arm, prompt_ids, runs, rng, n_boot=N_BOOT):
    """Cluster bootstrap of a single arm's median (not a ratio)."""
    M = _cluster_matrix(df, metric, arm, prompt_ids, runs)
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
    arms_present = [a for a in ARM_IDS if (df.arm == a).any()]

    comparisons: dict = {}
    for comp in COMPARISONS:
        cid, a, b = comp["id"], comp["baseline"], comp["other"]
        if a not in arms_present or b not in arms_present:
            continue

        wil = {m: paired_wilcoxon(df, m, a, b) for m, _, _ in DIST_METRICS}

        boot = {}
        for metric, _, _ in DIST_METRICS:
            per = {"ALL": cluster_bootstrap(df, metric, a, b, prompts_all, runs,
                                            _rng(cid, metric, "ALL"))}
            for cat in CATEGORIES:
                pids = sorted(df[df.category == cat].prompt_id.unique())
                per[cat] = cluster_bootstrap(df, metric, a, b, pids, runs,
                                             _rng(cid, metric, cat))
            boot[metric] = per

        comparisons[cid] = {
            "baseline_arm": a,
            "other_arm": b,
            "label": comp["label"],
            "question": comp["question"],
            "wilcoxon": wil,
            "bootstrap": boot,
        }

    # --- multiplicity --------------------------------------------------------
    # The original design made one comparison, so a raw p-value was the whole
    # story. This one makes several per metric, so raw p-values are reported
    # alongside a Holm adjustment rather than in place of it. The family is the
    # metric: "does <metric> differ" asked once per comparison.
    n_tests = 0
    for metric, _, _ in DIST_METRICS:
        raw = {cid: (c["wilcoxon"][metric] or {}).get("p_value")
               for cid, c in comparisons.items()}
        adj = holm(raw)
        n_tests += sum(1 for v in raw.values() if v is not None)
        for cid, c in comparisons.items():
            if c["wilcoxon"][metric] is not None:
                c["wilcoxon"][metric]["p_value_holm_within_metric"] = adj[cid]

    # condense length_ratio: the one place a CI can change the wording, because
    # the point estimate sits just above 1.0.
    cond = df[df.category == "condense"]
    cond_pids = sorted(cond.prompt_id.unique())
    lr = {}
    for arm in arms_present:
        r = bootstrap_median(cond, "length_ratio", arm, cond_pids, runs,
                             _rng("length_ratio", arm))
        r["ci_includes_1"] = bool(r["ci"][0] <= 1.0 <= r["ci"][1])
        r["strictly_above_1"] = bool(r["ci"][0] > 1.0)
        lr[arm] = r

    per_arm_n = {a: int((df.arm == a).sum()) for a in arms_present}

    # Why we do not run per-category significance tests.
    n_cat = len(CATEGORIES[0:1]) and len(sorted(df[df.category == "factual"].prompt_id.unique()))
    return {
        "unit_of_analysis": "prompt",
        "n_pairs": len(prompts_all),
        "runs_per_prompt": runs,
        "arms": arms_present,
        "n_per_arm": per_arm_n,
        "clustering_note": (
            f"Each arm produced {max(per_arm_n.values())} responses, but they are "
            f"{runs} runs clustered within {len(prompts_all)} prompts. Runs of the "
            "same prompt are not independent, so the 5 runs are collapsed to a "
            "per-prompt median before testing, and the bootstrap resamples prompts "
            "rather than responses."),
        "comparisons": comparisons,
        "multiplicity": {
            "n_comparisons": len(comparisons),
            "n_metrics": len(DIST_METRICS),
            "n_tests_total": n_tests,
            "correction": "Holm-Bonferroni within each metric",
            "note": (
                "Raw p-values are reported unchanged so they stay comparable with "
                "the original two-arm run; p_value_holm_within_metric adjusts each "
                "metric's family of comparisons. The bootstrap intervals are NOT "
                "multiplicity-adjusted and should be read as descriptive."),
        },
        "bootstrap_seeding": (
            "Each interval is seeded from its own (comparison, metric, category) "
            "identity rather than drawn from one shared stream, so an interval is "
            "reproducible independently of what else the run computes."),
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

    arms_present = [a for a in ARM_IDS if (df.arm == a).any()]
    stats["run"] = {
        "arms": [
            {"id": a, "model": ARM_BY_ID[a]["model"], "effort": ARM_BY_ID[a]["effort"],
             "label": ARM_LABEL[a], "n": int((df.arm == a).sum())}
            for a in arms_present
        ],
        "baseline_arm": BASELINE_ARM,
        "models": list(dict.fromkeys(ARM_BY_ID[a]["model"] for a in arms_present)),
        "n_records": int(len(df)),
        "n_prompts": int(df.prompt_id.nunique()),
        "runs_per_prompt": int(df.run.max()),
        "categories": CATEGORIES,
        # One entry per arm. main() has already asserted that these agree on
        # everything except effort, so the only difference visible here is the
        # one the experiment is deliberately varying.
        "params_by_arm": {
            a: json.loads(next(iter({
                r["params_fingerprint"] for r in records_by_key.values()
                if record_arm(r) == a})))
            for a in arms_present
        },
        "count_tokens_calls_this_run": counter._api_calls,
        "count_tokens_cached": len(counter.cache),
        # Message-framing overhead of each model relative to the baseline model,
        # subtracted from every text_tokens so the three models are on one scale.
        # Non-zero here is normal; it is only a problem if it varies with content,
        # which TokenCounter.framing_offset refuses to proceed past.
        "framing_offset_vs_baseline": {
            m: counter.framing_offset(m)
            for m in dict.fromkeys(ARM_BY_ID[a]["model"] for a in arms_present)
        },
        "max_tokens_ceilings": {
            str(k): int(v) for k, v in
            collections.Counter(r.get("max_tokens") for r in records_by_key.values()).items()
        },
        "recap": {
            "cells_recollected": sorted(
                {f"{record_arm(r)}::{r['prompt_id']}" for r in records_by_key.values()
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
    trunc_by_arm = {a: int(df[df.arm == a]["truncated"].sum()) for a in arms_present}
    arms_truncating = [a for a, v in trunc_by_arm.items() if v]
    zero = df[df.text_tokens == 0]
    stats["integrity"] = {
        "per_arm": {
            a: {
                "model": ARM_BY_ID[a]["model"],
                "effort": ARM_BY_ID[a]["effort"],
                "n": int((df.arm == a).sum()),
                "truncated": trunc_by_arm[a],
                "refused": int(df[df.arm == a]["refused"].sum()),
                "zero_visible_text": int((zero.arm == a).sum()),
                "code_responses_without_fence": int(
                    df[(df.arm == a) & (df.category == "code")]["no_code_block"].sum()),
            } for a in arms_present
        },
        "truncation": {
            "total": int(df["truncated"].sum()),
            "cap": MAX_TOKENS,
            "by_arm": trunc_by_arm,
            # With more than two arms "one-sided" is not a meaningful description,
            # so record which arms censored instead of whether exactly one did.
            "arms_truncating": arms_truncating,
            "n_arms_truncating": len(arms_truncating),
            "by_arm_category": {
                a: df[(df.arm == a) & df.truncated].groupby("category").size().to_dict()
                for a in arms_present
            },
        },
        "refusals": [
            {"arm": r.arm, "prompt_id": r.prompt_id, "run": int(r.run),
             "category": r.category, "stop_reason": r.stop_reason}
            for r in df[df.refused].itertuples()
        ],
        "zero_visible_text_records": [
            {"arm": r.arm, "model": r.model, "prompt_id": r.prompt_id, "run": int(r.run),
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
            "overall": {a: _summary(df[df.arm == a][metric]) for a in arms_present},
            "by_category": {
                cat: {a: _summary(df[(df.category == cat) & (df.arm == a)][metric])
                      for a in arms_present}
                for cat in CATEGORIES
            },
        }
    stats["distributions"] = dists

    # --- ratio of medians, other / baseline, one block per comparison --------
    # Keyed by comparison id rather than flat, because with four arms there is no
    # single "the ratio" any more. linkedin_chart.py reads this structure.
    all_ratios: dict = {}
    for comp in COMPARISONS:
        cid, base_arm, other_arm = comp["id"], comp["baseline"], comp["other"]
        if base_arm not in arms_present or other_arm not in arms_present:
            continue
        ratios: dict = {}
        for metric, _, _ in DIST_METRICS:
            per_cat = {}
            for cat in CATEGORIES + ["ALL"]:
                sub = df if cat == "ALL" else df[df.category == cat]
                a = sub[sub.arm == base_arm][metric].dropna()
                b = sub[sub.arm == other_arm][metric].dropna()
                if a.empty or b.empty or a.median() == 0:
                    per_cat[cat] = None
                else:
                    per_cat[cat] = {"baseline_median": float(a.median()),
                                    "other_median": float(b.median()),
                                    "ratio": float(b.median() / a.median()),
                                    "delta": float(b.median() - a.median())}
            ratios[metric] = per_cat
        all_ratios[cid] = {
            "numerator": other_arm,
            "denominator": base_arm,
            "label": comp["label"],
            "by_metric": ratios,
        }
    stats["ratios"] = all_ratios

    # --- length ratio (condense only) ----------------------------------------
    cond = df[df.category == "condense"]
    stats["length_ratio"] = {a: _summary(cond[cond.arm == a]["length_ratio"])
                             for a in arms_present}

    # --- notable examples ----------------------------------------------------
    # Each entry embeds a 100-word excerpt, so this is built only for the
    # comparisons in NOTABLE_COMPARISON_IDS. Building all five would roughly
    # double stats.json for excerpts nobody reads.
    notable = {}
    for comp in COMPARISONS:
        cid, base_arm, other_arm = comp["id"], comp["baseline"], comp["other"]
        if cid not in NOTABLE_COMPARISON_IDS:
            continue
        if base_arm not in arms_present or other_arm not in arms_present:
            continue
        per_cat = {}
        for cat in CATEGORIES:
            sub = df[df.category == cat]
            if sub.empty:
                continue
            med = sub.groupby(["prompt_id", "arm"])["text_tokens"].median().unstack()
            if base_arm not in med.columns or other_arm not in med.columns:
                continue
            gap = (med[other_arm] - med[base_arm]).dropna()
            if gap.empty:
                continue
            pid = gap.abs().idxmax()
            entry = {"prompt_id": pid, "gap_tokens": float(gap[pid]), "per_arm": {}}
            for arm in (base_arm, other_arm):
                cell = sub[(sub.prompt_id == pid) & (sub.arm == arm)]
                if cell.empty:
                    continue
                target = cell["text_tokens"].median()
                row = cell.iloc[(cell["text_tokens"] - target).abs().argsort().iloc[0]]
                rec = records_by_key[(arm, pid, int(row["run"]))]
                entry["per_arm"][arm] = {
                    "run": int(row["run"]),
                    "median_text_tokens": float(target),
                    "this_run_text_tokens": float(row["text_tokens"]),
                    "excerpt_100_words": truncate_words(rec["response_text"]),
                    "full_length_words": word_count(rec["response_text"]),
                    "truncated": bool(row["truncated"]),
                }
            per_cat[cat] = entry
        notable[cid] = {"label": comp["label"], "by_category": per_cat}
    stats["notable_examples"] = notable

    # --- batch vs async equivalence ------------------------------------------
    if pilot_df is not None and not pilot_df.empty:
        pairs = []
        for arm in arms_present:
            for pid in sorted(pilot_df.prompt_id.unique()):
                a = pilot_df[(pilot_df.arm == arm) &
                             (pilot_df.prompt_id == pid)]["text_tokens"]
                b = df[(df.arm == arm) & (df.prompt_id == pid)]["text_tokens"]
                if a.empty or b.empty:
                    continue
                pairs.append({
                    "arm": arm, "prompt_id": pid,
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

    # Sanity check on BEHAVIOURAL params. max_tokens is excluded from the
    # fingerprint on purpose -- the model never sees it, so a non-binding ceiling
    # cannot change a response. The invariant that actually protects the numbers
    # is the one below it: nothing was truncated.
    #
    # effort IS in the fingerprint, and the experiment varies it on purpose, so the
    # check is two-part rather than "everything matches": every record within an
    # arm must agree exactly, and every arm must agree once effort is removed. That
    # still hard-fails on a stray system prompt or a thinking-mode divergence, which
    # is what the original single-fingerprint assertion was protecting against.
    by_arm_fp: dict[str, set] = collections.defaultdict(set)
    for r in records:
        by_arm_fp[record_arm(r)].add(r.get("params_fingerprint"))
    for a, fps in sorted(by_arm_fp.items()):
        if len(fps) != 1:
            sys.exit(f"FATAL: records within arm {a} disagree on request params: {fps}")

    def _without_effort(fp: str) -> str:
        d = json.loads(fp)
        d.get("output_config", {}).pop("effort", None)
        return json.dumps(d, sort_keys=True)

    shared = {_without_effort(next(iter(v))) for v in by_arm_fp.values()}
    if len(shared) != 1:
        sys.exit("FATAL: arms disagree on request params beyond effort: "
                 + str({a: next(iter(v)) for a, v in by_arm_fp.items()}))

    efforts = {a: json.loads(next(iter(v)))["output_config"]["effort"]
               for a, v in by_arm_fp.items()}
    for a, e in sorted(efforts.items()):
        if a in ARM_BY_ID and ARM_BY_ID[a]["effort"] != e:
            sys.exit(f"FATAL: arm {a} holds records collected at effort={e!r}.")
    print(f"Arms in dataset: " + ", ".join(
        f"{a} (n={sum(1 for r in records if record_arm(r) == a)})"
        for a in sorted(by_arm_fp)))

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
    counter = TokenCounter(TOKEN_CACHE, ARM_BY_ID[BASELINE_ARM]["model"])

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
        by_key = {(record_arm(r), r["prompt_id"], r["run"]): r for r in records}
        stats = build_stats(df, pilot_df, by_key, counter)
        STATS_JSON.write_text(json.dumps(stats, indent=2, default=float))
        print(f"Wrote {STATS_JSON.name}")

    if not args.no_plots:
        import plots
        PLOTS_DIR.mkdir(parents=True, exist_ok=True)
        plots.render_all(df, DIST_METRICS,
                         [a for a in ARM_IDS if (df.arm == a).any()], PLOTS_DIR)
        print(f"Wrote {len(DIST_METRICS)} plots to {PLOTS_DIR.name}/")


if __name__ == "__main__":
    main()
