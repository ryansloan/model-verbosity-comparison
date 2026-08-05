#!/usr/bin/env python
"""Collect raw responses from claude-opus-4-8 and claude-opus-5.

Every raw response is persisted to JSONL before any metric is computed.
Metrics live in analyze.py and never re-call the API for generation.

Usage:
    python collect.py --preflight   # verify IDs, capabilities, tokenizer; ~free
    python collect.py --pilot       # async paired pilot -> responses_pilot.jsonl
    python collect.py --batch       # Batch API main run -> responses.jsonl
    python collect.py --recap       # re-collect censored cells at a higher cap
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import anthropic
from anthropic import Anthropic, AsyncAnthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

HERE = Path(__file__).parent
CONFIG_DIR = HERE / "config"      # inputs: the prompt set and the metric rules
DATA_DIR = HERE / "data"          # everything generated

PROMPTS_PATH = CONFIG_DIR / "prompts.json"
BATCH_OUT = DATA_DIR / "responses.jsonl"
PILOT_OUT = DATA_DIR / "responses_pilot.jsonl"
BATCH_STATE = DATA_DIR / "batch_state.json"

# --- Experiment configuration -------------------------------------------------
# These are IDENTICAL for both models. See the plan for why temperature is absent:
# temperature/top_p/top_k were REMOVED on Opus 4.7 and later -- which covers both
# models here -- and return a 400.
MODELS = ["claude-opus-4-8", "claude-opus-5"]
MAX_TOKENS = 4096
EFFORT = "high"
RUNS = 5

# --recap re-collects censored cells under a higher ceiling. Raising the ceiling
# cannot change how a model writes: max_tokens is an enforced server-side cutoff
# that is never surfaced to the model (unlike task_budget, which it can see). So
# a NON-BINDING cap has no effect on the output distribution, and a dataset with
# mixed ceilings stays valid exactly as long as no ceiling actually binds.
RECAP_MAX_TOKENS = 8192

# Thinking is passed explicitly and symmetrically. Opus 5 thinks BY DEFAULT
# (omitting the field runs adaptive); Opus 4.8 does NOT think unless asked.
# Thinking tokens are billed into usage.output_tokens, so leaving each model on
# its own default would make output_tokens measure "did it think" rather than
# "how verbose is the prose". Adaptive on both is the comparable configuration.
THINKING = {"type": "adaptive"}

# The pilot runs these prompt IDs on the async path. They ALSO run in the main
# batch, which gives analyze.py a paired async-vs-batch comparison on identical
# inputs -- the empirical check that batching does not shift the distributions.
PILOT_PROMPT_IDS = ["factual_01", "code_01", "explain_01"]

CONCURRENCY = 8
MAX_RESUBMIT_ROUNDS = 2
POLL_SECONDS = 20


def die(msg: str) -> None:
    print(f"\nFATAL: {msg}\n", file=sys.stderr)
    sys.exit(1)


def load_prompts() -> dict[str, dict]:
    prompts = json.loads(PROMPTS_PATH.read_text())
    return {p["id"]: p for p in prompts}


def build_params(model: str, text: str, max_tokens: int | None = None) -> dict:
    """The one place request params are constructed. Both models get this shape."""
    return {
        "model": model,
        "max_tokens": max_tokens or MAX_TOKENS,
        "thinking": THINKING,
        "output_config": {"effort": EFFORT},
        "messages": [{"role": "user", "content": text}],
        # No system prompt, by design.
    }


def params_fingerprint() -> str:
    """Fingerprint of the BEHAVIOURAL params, asserted identical in analyze.py.

    max_tokens is deliberately excluded: it is a server-side cutoff the model never
    sees, so it cannot change how a response is written. It is recorded per record
    instead, and analyze.py asserts the weaker, correct invariant -- that no
    response was actually truncated -- rather than that every ceiling matched.
    """
    shared = {"thinking": THINKING, "output_config": {"effort": EFFORT},
              "system": None}
    return json.dumps(shared, sort_keys=True)


def custom_id(model: str, prompt_id: str, run: int) -> str:
    return f"{model}__{prompt_id}__run{run}"


def parse_custom_id(cid: str) -> tuple[str, str, int]:
    model, prompt_id, run = cid.split("__")
    return model, prompt_id, int(run.removeprefix("run"))


def record_from_message(msg, *, model: str, prompt: dict, run: int, mode: str,
                        max_tokens: int = MAX_TOKENS) -> dict:
    """Build a JSONL record from a Message.

    Reads stop_reason BEFORE touching content. Opus 5 runs safety classifiers
    and can return a normal
    HTTP 200 with stop_reason="refusal" and an empty or partial content array,
    so indexing content[0] unconditionally would crash. A refusal is recorded
    as data, not raised as an error.
    """
    stop_reason = msg.stop_reason
    refused = stop_reason == "refusal"
    truncated = stop_reason == "max_tokens"

    # Text blocks only. Thinking blocks carry empty text (display defaults to
    # "omitted" on both models), so they contribute nothing here by design.
    text = "".join(
        b.text for b in (msg.content or [])
        if getattr(b, "type", None) == "text"
    )

    details = getattr(msg, "stop_details", None)
    if details is not None and hasattr(details, "model_dump"):
        details = details.model_dump()

    return {
        "model": model,
        "prompt_id": prompt["id"],
        "category": prompt["category"],
        "run": run,
        "collection_mode": mode,
        "response_text": text,
        "output_tokens": msg.usage.output_tokens,
        "input_tokens": msg.usage.input_tokens,
        "stop_reason": stop_reason,
        "truncated": truncated,
        "refused": refused,
        "stop_details": details,
        "message_id": msg.id,
        "max_tokens": max_tokens,
        "params_fingerprint": params_fingerprint(),
    }


def load_existing(path: Path) -> dict[tuple, dict]:
    """Existing records keyed by (model, prompt_id, run) so reruns are idempotent."""
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            out[(r["model"], r["prompt_id"], r["run"])] = r
    return out


def append_records(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")


# --- Preflight ----------------------------------------------------------------

def preflight() -> None:
    """Verify both model IDs resolve, are usable, and tokenize identically.

    Fails loudly, as the spec requires, before any tokens are spent on generation.
    """
    client = Anthropic()

    print("Verifying model IDs against the Models API...")
    for model in MODELS:
        try:
            info = client.models.retrieve(model)
        except anthropic.NotFoundError:
            die(f"model ID {model!r} does not exist. Fix MODELS in collect.py.")
        except anthropic.AuthenticationError:
            die("authentication failed. Export ANTHROPIC_API_KEY or run `ant auth login`.")
        # capabilities is a pydantic model, not a dict -- dump it before indexing.
        caps = info.capabilities.model_dump()

        def supported(*path) -> bool:
            node = caps
            for k in path:
                if not isinstance(node, dict) or k not in node:
                    return False
                node = node[k]
            return bool(node.get("supported")) if isinstance(node, dict) else False

        adaptive = supported("thinking", "types", "adaptive")
        effort_high = supported("effort", EFFORT)
        batch_ok = supported("batch")

        print(f"  OK  {info.id:22s} {info.display_name!r}")
        print(f"      context={info.max_input_tokens:,}  max_output={info.max_tokens:,}")
        print(f"      adaptive thinking={adaptive}  effort.{EFFORT}={effort_high}  "
              f"batch={batch_ok}")

        # These are not cosmetic: the symmetric-thinking design is only valid if
        # BOTH models support the same thinking mode and effort level.
        if not adaptive:
            die(f"{model} does not support adaptive thinking. The symmetric-thinking "
                "design in this experiment is not achievable on this model pair.")
        if not effort_high:
            die(f"{model} does not support effort={EFFORT!r}. Pick a level both "
                "models support, or the two arms are not comparable.")
        if not batch_ok:
            die(f"{model} does not support the Batch API. Use --pilot (async) for "
                "the whole run instead.")

    # A live probe per model: catches entitlement problems and any org-level gate
    # here, as one clear diagnostic, instead of as 125 confusing batch failures.
    print("\nProbing each model with a minimal real request...")
    for model in MODELS:
        probe = build_params(model, "Say OK.")
        probe["max_tokens"] = 64
        try:
            msg = client.messages.create(**probe)
        except anthropic.BadRequestError as e:
            die(f"{model} rejected a minimal valid request:\n  {e}\n"
                "  Check model entitlement and any org-level restriction "
                "(e.g. a data-retention setting) before running collection.")
        print(f"  OK  {model:22s} stop_reason={msg.stop_reason} "
              f"output_tokens={msg.usage.output_tokens}")

    # The headline metric compares token COUNTS across two models, which is only
    # meaningful if both tokenize identically. Verify rather than assume.
    print("\nChecking tokenizer equivalence across the two models...")
    samples = [
        "What does VIF measure?",
        "Regularization shrinks coefficients toward zero, trading bias for variance.",
        "```python\ndef gini(labels):\n    return 1.0\n```",
        "## Heading\n\n- **bold item** with $x_j^2$ math\n- another item\n",
    ]
    diffs = []
    for s in samples:
        counts = [
            client.messages.count_tokens(
                model=m, messages=[{"role": "user", "content": s}]
            ).input_tokens
            for m in MODELS
        ]
        diffs.append(counts[0] - counts[1])
        print(f"  {counts[0]:5d} vs {counts[1]:5d}   {s[:44]!r}")
    if any(diffs):
        print("\n  WARNING: the two models tokenize the same text differently.\n"
              "  Visible-text-token comparisons are NOT directly comparable; the\n"
              "  report must say so and lean on word counts instead.")
    else:
        print("  identical on all samples -> token counts are directly comparable.")

    print("\nPreflight passed. Params fingerprint:", params_fingerprint())


# --- Phase A: async paired pilot ----------------------------------------------

async def _pilot_one(client, sem, model, prompt, run):
    async with sem:
        msg = await client.messages.create(**build_params(model, prompt["text"]))
        return record_from_message(msg, model=model, prompt=prompt, run=run,
                                   mode="async_pilot")


async def _pilot(prompts: dict[str, dict]) -> list[dict]:
    # max_retries covers the spec's "retry on transient errors with backoff":
    # the SDK retries 429/408/409/5xx and connection errors with exponential backoff.
    client = AsyncAnthropic(max_retries=5)
    sem = asyncio.Semaphore(CONCURRENCY)
    existing = load_existing(PILOT_OUT)
    jobs = [
        _pilot_one(client, sem, model, prompts[pid], run)
        for model in MODELS
        for pid in PILOT_PROMPT_IDS
        for run in range(1, RUNS + 1)
        if (model, pid, run) not in existing
    ]
    if not jobs:
        print("Pilot already complete; nothing to do.")
        return []
    print(f"Dispatching {len(jobs)} async calls (concurrency={CONCURRENCY})...")
    return await asyncio.gather(*jobs)


def pilot() -> None:
    prompts = load_prompts()
    missing = [p for p in PILOT_PROMPT_IDS if p not in prompts]
    if missing:
        die(f"pilot prompt IDs not found in prompts.json: {missing}")
    records = asyncio.run(_pilot(prompts))
    append_records(PILOT_OUT, records)
    total = len(load_existing(PILOT_OUT))
    expected = len(MODELS) * len(PILOT_PROMPT_IDS) * RUNS
    print(f"\nWrote {len(records)} records. {PILOT_OUT.name} now holds {total}/{expected}.")
    _summarize(list(load_existing(PILOT_OUT).values()))


# --- Recap: re-collect censored cells under a higher ceiling -------------------

async def _recap_calls(prompts, cells, ceiling):
    client = AsyncAnthropic(max_retries=5)
    sem = asyncio.Semaphore(CONCURRENCY)

    async def one(model, pid, run):
        async with sem:
            msg = await client.messages.create(
                **build_params(model, prompts[pid]["text"], max_tokens=ceiling))
            return record_from_message(msg, model=model, prompt=prompts[pid],
                                       run=run, mode="async_recap",
                                       max_tokens=ceiling)

    jobs = [one(m, pid, run) for (m, pid) in cells for run in range(1, RUNS + 1)]
    return await asyncio.gather(*jobs)


def recap() -> None:
    """Re-collect every run of any cell that contained a truncated response.

    WHY WHOLE CELLS, NOT JUST THE TRUNCATED RUNS: within an affected cell, the
    runs that survived did so precisely because they came in under the ceiling.
    Replacing only the censored runs would leave those short survivors in place
    alongside fresh unconditioned draws, biasing the cell's distribution DOWNWARD.
    Re-drawing all RUNS observations makes every value in the cell an uncensored
    draw under a non-binding ceiling.
    """
    prompts = load_prompts()
    records = list(load_existing(BATCH_OUT).values())
    if not records:
        die(f"{BATCH_OUT.name} is empty -- run --batch first.")

    cells = sorted({(r["model"], r["prompt_id"]) for r in records if r["truncated"]})
    if not cells:
        print("No truncated responses; nothing to re-collect.")
        return

    n_trunc = sum(r["truncated"] for r in records)
    print(f"{n_trunc} truncated run(s) across {len(cells)} cell(s). "
          f"Re-collecting all {len(cells) * RUNS} runs of those cells "
          f"at max_tokens={RECAP_MAX_TOKENS}.")
    for m, pid in cells:
        print(f"  {m:18s} {pid}")

    backup = DATA_DIR / f"responses_cap{MAX_TOKENS}.jsonl"
    if not backup.exists():
        backup.write_text(BATCH_OUT.read_text())
        print(f"\nOriginal preserved as {backup.name} (provenance).")

    fresh = asyncio.run(_recap_calls(prompts, cells, RECAP_MAX_TOKENS))

    # Replace, keyed by (model, prompt_id, run) -- never by position.
    merged = {(r["model"], r["prompt_id"], r["run"]): r for r in records}
    for r in fresh:
        merged[(r["model"], r["prompt_id"], r["run"])] = r
    with BATCH_OUT.open("w") as fh:
        for key in sorted(merged):
            fh.write(json.dumps(merged[key]) + "\n")

    still = [r for r in fresh if r["truncated"]]
    print(f"\nRe-collected {len(fresh)} records into {BATCH_OUT.name} "
          f"({len(merged)} total).")
    if still:
        print(f"  WARNING: {len(still)} response(s) STILL hit the ceiling at "
              f"{RECAP_MAX_TOKENS}:")
        for r in still:
            print(f"    {r['model']} {r['prompt_id']} run{r['run']}")
        print("  The distributions remain right-censored. Raise RECAP_MAX_TOKENS "
              "and re-run, or report the residual censoring.")
    else:
        print(f"  No response reached the {RECAP_MAX_TOKENS} ceiling -- the "
              "dataset is now uncensored.")
    _summarize(list(merged.values()))


# --- Phase B: Batch API main run ----------------------------------------------

def _build_batch_requests(prompts, wanted: list[tuple[str, str, int]]) -> list[Request]:
    return [
        Request(
            custom_id=custom_id(model, pid, run),
            params=MessageCreateParamsNonStreaming(
                **build_params(model, prompts[pid]["text"])
            ),
        )
        for (model, pid, run) in wanted
    ]


def _submit_and_wait(client, requests: list[Request]) -> str:
    batch = client.messages.batches.create(requests=requests)
    BATCH_STATE.write_text(json.dumps({"batch_id": batch.id, "n": len(requests)}))
    print(f"  submitted batch {batch.id} ({len(requests)} requests)")
    while True:
        batch = client.messages.batches.retrieve(batch.id)
        if batch.processing_status == "ended":
            break
        c = batch.request_counts
        print(f"  {batch.processing_status}: processing={c.processing} "
              f"succeeded={c.succeeded} errored={c.errored}", flush=True)
        time.sleep(POLL_SECONDS)
    return batch.id


def _drain(client, batch_id, prompts) -> tuple[list[dict], list[tuple], list[str]]:
    """Collect results. Returns (records, retryable, hard_failures).

    Results arrive in ARBITRARY order -- everything is keyed by custom_id,
    never by position.
    """
    records, retryable, hard = [], [], []
    for result in client.messages.batches.results(batch_id):
        model, pid, run = parse_custom_id(result.custom_id)
        kind = result.result.type
        if kind == "succeeded":
            records.append(record_from_message(
                result.result.message, model=model, prompt=prompts[pid],
                run=run, mode="batch"))
        elif kind in ("errored", "expired", "canceled"):
            err = getattr(result.result, "error", None)
            err_type = getattr(err, "type", kind)
            # invalid_request is a bug in our payload -- resubmitting cannot fix it.
            if err_type == "invalid_request":
                hard.append(f"{result.custom_id}: {err}")
            else:
                retryable.append((model, pid, run))
        else:
            hard.append(f"{result.custom_id}: unknown result type {kind!r}")
    return records, retryable, hard


def batch() -> None:
    prompts = load_prompts()
    client = Anthropic(max_retries=5)
    existing = load_existing(BATCH_OUT)

    wanted = [
        (model, pid, run)
        for model in MODELS
        for pid in sorted(prompts)
        for run in range(1, RUNS + 1)
        if (model, pid, run) not in existing
    ]
    expected_total = len(MODELS) * len(prompts) * RUNS

    if not wanted:
        print(f"{BATCH_OUT.name} already holds all {expected_total} records.")
        _summarize(list(existing.values()))
        return

    for round_no in range(MAX_RESUBMIT_ROUNDS + 1):
        label = "initial" if round_no == 0 else f"resubmit round {round_no}"
        print(f"\n[{label}] {len(wanted)} requests")
        batch_id = _submit_and_wait(client, _build_batch_requests(prompts, wanted))
        records, retryable, hard = _drain(client, batch_id, prompts)

        append_records(BATCH_OUT, records)
        print(f"  succeeded={len(records)} retryable={len(retryable)} "
              f"non-retryable={len(hard)}")
        for h in hard:
            print(f"    NON-RETRYABLE {h}", file=sys.stderr)

        if not retryable:
            break
        if round_no == MAX_RESUBMIT_ROUNDS:
            break
        wanted = retryable

    BATCH_STATE.unlink(missing_ok=True)

    # Hard-fail rather than silently shipping a short dataset.
    final = load_existing(BATCH_OUT)
    if len(final) != expected_total:
        got = set(final)
        want = {(m, p, r) for m in MODELS for p in prompts for r in range(1, RUNS + 1)}
        missing = sorted(want - got)
        die(f"dataset is incomplete: {len(final)}/{expected_total} records.\n"
            f"  missing {len(missing)}:\n"
            + "\n".join(f"    {custom_id(*m)}" for m in missing[:40])
            + ("\n    ..." if len(missing) > 40 else ""))

    print(f"\n{BATCH_OUT.name} holds {len(final)}/{expected_total} records.")
    _summarize(list(final.values()))


def _summarize(records: list[dict]) -> None:
    if not records:
        return
    print("\n  model                 n   truncated  refused  empty   mean out_tok")
    for model in MODELS:
        rs = [r for r in records if r["model"] == model]
        if not rs:
            continue
        trunc = sum(r["truncated"] for r in rs)
        ref = sum(r["refused"] for r in rs)
        empty = sum(not r["response_text"].strip() for r in rs)
        mean = sum(r["output_tokens"] for r in rs) / len(rs)
        print(f"  {model:20s} {len(rs):4d}  {trunc:8d}  {ref:7d}  {empty:5d}   {mean:9.0f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--preflight", action="store_true")
    g.add_argument("--pilot", action="store_true")
    g.add_argument("--batch", action="store_true")
    g.add_argument("--recap", action="store_true",
                   help="re-collect truncated cells at a higher max_tokens")
    args = ap.parse_args()

    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
            or Path.home().joinpath(".config/anthropic").exists()):
        die("no credentials found. Export ANTHROPIC_API_KEY, or install the `ant` "
            "CLI and run `ant auth login`.")

    if args.preflight:
        preflight()
    elif args.pilot:
        pilot()
    elif args.batch:
        batch()
    elif args.recap:
        recap()


if __name__ == "__main__":
    main()
