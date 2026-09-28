#!/usr/bin/env python
"""Collect raw responses from claude-opus-4-8, claude-opus-5 and claude-opus-5-5.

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

import re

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
# The unit of the experiment is an ARM, not a model, because one model appears at
# two effort levels. An arm is (model, effort); everything downstream keys on the
# arm id. See the plan for why temperature is absent: temperature/top_p/top_k were
# REMOVED on Opus 4.7 and later -- which covers every model here -- and return 400.
#
# Opus 5.5 gets two arms on purpose. Its DEFAULT effort is "medium" where Opus 4.8
# and Opus 5 both default to "high", so a single arm cannot separate "the model
# changed" from "the default changed":
#
#   claude-opus-5-5@high    matched-effort parity with the other two arms, which
#                           is the comparison the rest of the design rests on
#   claude-opus-5-5@medium  what a caller who sets no effort actually receives
#
# Comparing those two arms isolates the effort effect inside a single model.


def arm_id(model: str, effort: str, tag: str | None = None) -> str:
    """`model@effort`, or `model@effort_tag` for a re-collection of an existing
    (model, effort) pair. The tag must be custom_id-safe: [A-Za-z0-9-] only, no
    underscores (a single underscore is the tag separator)."""
    return f"{model}@{effort}" + (f"_{tag}" if tag else "")


ARMS = [
    {"id": arm_id("claude-opus-4-8", "high"),   "model": "claude-opus-4-8",
     "effort": "high",   "label": "Opus 4.8"},
    {"id": arm_id("claude-opus-5", "high"),     "model": "claude-opus-5",
     "effort": "high",   "label": "Opus 5"},
    {"id": arm_id("claude-opus-5-5", "high"),   "model": "claude-opus-5-5",
     "effort": "high",   "label": "Opus 5.5"},
    {"id": arm_id("claude-opus-5-5", "medium"), "model": "claude-opus-5-5",
     "effort": "medium", "label": "Opus 5.5 (default effort)"},
    # Drift check. The Opus 4.8 and Opus 5 arms were collected on 2026-08-04; the
    # two Opus 5.5 arms on 2026-09-22. A post about silent repricing cannot rest
    # on a seven-week-old control, so Opus 5 is collected AGAIN, identically, as
    # its own arm. The August records are kept untouched: the (Aug, Sept) pair is
    # the drift measurement, and Sept is the contemporaneous baseline for 5.5.
    {"id": arm_id("claude-opus-5", "high", "sep2026"), "model": "claude-opus-5",
     "effort": "high",   "label": "Opus 5 (re-collected Sept 2026)"},
]
ARM_BY_ID = {a["id"]: a for a in ARMS}
ARM_IDS = [a["id"] for a in ARMS]
BASELINE_ARM = arm_id("claude-opus-4-8", "high")

# Arms collected before Opus 5.5 existed predate the `arm`/`effort` fields. Their
# records all carry one params_fingerprint pinning effort=high, so this backfill is
# a statement of fact about that data, not a guess.
LEGACY_EFFORT = "high"

MAX_TOKENS = 4096
RUNS = 5

# --recap re-collects censored cells under a higher ceiling. Raising the ceiling
# cannot change how a model writes: max_tokens is an enforced server-side cutoff
# that is never surfaced to the model (unlike task_budget, which it can see). So
# a NON-BINDING cap has no effect on the output distribution, and a dataset with
# mixed ceilings stays valid exactly as long as no ceiling actually binds.
RECAP_MAX_TOKENS = 8192

# Thinking is passed explicitly and symmetrically. Opus 5 and Opus 5.5 think BY
# DEFAULT (omitting the field runs adaptive); Opus 4.8 does NOT think unless asked.
# Thinking tokens are billed into usage.output_tokens, so leaving each model on
# its own default would make output_tokens measure "did it think" rather than
# "how verbose is the prose". Adaptive everywhere is the comparable configuration.
# On Opus 5.5 adaptive is also the only legal value: {"type": "disabled"} and
# {"type": "enabled", "budget_tokens": N} both return 400.
THINKING = {"type": "adaptive"}

# The pilot runs these prompt IDs on the async path. They ALSO run in the main
# batch, which gives analyze.py a paired async-vs-batch comparison on identical
# inputs -- the empirical check that batching does not shift the distributions.
PILOT_PROMPT_IDS = ["factual_01", "code_01", "explain_01"]

CONCURRENCY = 8
MAX_RESUBMIT_ROUNDS = 2
POLL_SECONDS = 20


# The exact pattern the Batch API enforces on custom_id.
_CID_OK = re.compile(r"^[a-zA-Z0-9_-]{1,64}$").match


def die(msg: str) -> None:
    print(f"\nFATAL: {msg}\n", file=sys.stderr)
    sys.exit(1)


def load_prompts() -> dict[str, dict]:
    prompts = json.loads(PROMPTS_PATH.read_text())
    return {p["id"]: p for p in prompts}


def record_arm(r: dict) -> str:
    """Arm id for a record, backfilling the pre-Opus-5.5 data. See LEGACY_EFFORT."""
    return r.get("arm") or arm_id(r["model"], LEGACY_EFFORT)


def build_params(arm: dict, text: str, max_tokens: int | None = None) -> dict:
    """The one place request params are constructed. Every arm gets this shape."""
    return {
        "model": arm["model"],
        "max_tokens": max_tokens or MAX_TOKENS,
        "thinking": THINKING,
        "output_config": {"effort": arm["effort"]},
        "messages": [{"role": "user", "content": text}],
        # No system prompt, by design.
    }


def params_fingerprint(effort: str) -> str:
    """Fingerprint of the BEHAVIOURAL params, asserted in analyze.py.

    max_tokens is deliberately excluded: it is a server-side cutoff the model never
    sees, so it cannot change how a response is written. It is recorded per record
    instead, and analyze.py asserts the weaker, correct invariant -- that no
    response was actually truncated -- rather than that every ceiling matched.

    effort IS included, because it does change how a response is written. analyze.py
    asserts one fingerprint per arm, and that all arms agree once effort is removed,
    so an accidental divergence in thinking or system prompt still hard-fails.
    """
    shared = {"thinking": THINKING, "output_config": {"effort": effort},
              "system": None}
    return json.dumps(shared, sort_keys=True)


# The Batch API constrains custom_id to ^[a-zA-Z0-9_-]{1,64}$, so the "@" in an arm
# id cannot travel in one. It is encoded as "_at_", which keeps the id readable in
# batch errors and missing-record diagnostics and round-trips exactly. Single
# underscores are safe: the field separator is a DOUBLE underscore.
# Longest id in use is 47 characters, comfortably inside the 64 limit.
_AT = "_at_"


def custom_id(arm: str, prompt_id: str, run: int) -> str:
    cid = f"{arm.replace('@', _AT)}__{prompt_id}__run{run}"
    assert len(cid) <= 64 and _CID_OK(cid), f"custom_id rejected by the API pattern: {cid!r}"
    return cid


def parse_custom_id(cid: str) -> tuple[str, str, int]:
    arm, prompt_id, run = cid.split("__")
    return arm.replace(_AT, "@"), prompt_id, int(run.removeprefix("run"))


def record_from_message(msg, *, arm: dict, prompt: dict, run: int, mode: str,
                        max_tokens: int = MAX_TOKENS) -> dict:
    """Build a JSONL record from a Message.

    Reads stop_reason BEFORE touching content. Opus 5 and Opus 5.5 run safety
    classifiers and can return a normal
    HTTP 200 with stop_reason="refusal" and an empty or partial content array,
    so indexing content[0] unconditionally would crash. A refusal is recorded
    as data, not raised as an error. Opus 5.5 classifies a broader set of
    categories than Opus 5, so this path is more likely to fire, not less.
    """
    stop_reason = msg.stop_reason
    refused = stop_reason == "refusal"
    truncated = stop_reason == "max_tokens"

    # Text blocks only. Thinking blocks carry empty text (display defaults to
    # "omitted" on every model here), so they contribute nothing here by design.
    text = "".join(
        b.text for b in (msg.content or [])
        if getattr(b, "type", None) == "text"
    )

    details = getattr(msg, "stop_details", None)
    if details is not None and hasattr(details, "model_dump"):
        details = details.model_dump()

    return {
        "arm": arm["id"],
        "model": arm["model"],
        "effort": arm["effort"],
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
        "params_fingerprint": params_fingerprint(arm["effort"]),
    }


def load_existing(path: Path) -> dict[tuple, dict]:
    """Existing records keyed by (arm, prompt_id, run) so reruns are idempotent."""
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            out[(record_arm(r), r["prompt_id"], r["run"])] = r
    return out


def append_records(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")


# --- Preflight ----------------------------------------------------------------

def preflight() -> None:
    """Verify every model ID resolves, every arm is usable, and models tokenize alike.

    Fails loudly, as the spec requires, before any tokens are spent on generation.
    """
    client = Anthropic()
    models = list(dict.fromkeys(a["model"] for a in ARMS))   # distinct, ordered

    print("Verifying model IDs against the Models API...")
    for model in models:
        try:
            info = client.models.retrieve(model)
        except anthropic.NotFoundError:
            die(f"model ID {model!r} does not exist. Fix ARMS in collect.py.")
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
        batch_ok = supported("batch")
        # Effort is checked per ARM, not per model: claude-opus-5-5 runs at two
        # levels and both have to exist or that arm is not collectable.
        efforts = sorted({a["effort"] for a in ARMS if a["model"] == model})
        effort_ok = {e: supported("effort", e) for e in efforts}

        print(f"  OK  {info.id:22s} {info.display_name!r}")
        print(f"      context={info.max_input_tokens:,}  max_output={info.max_tokens:,}")
        print(f"      adaptive thinking={adaptive}  batch={batch_ok}  "
              + "  ".join(f"effort.{e}={v}" for e, v in effort_ok.items()))

        # These are not cosmetic: the symmetric-thinking design is only valid if
        # EVERY model supports the same thinking mode, and an arm is only
        # collectable if its effort level exists on its model.
        if not adaptive:
            die(f"{model} does not support adaptive thinking. The symmetric-thinking "
                "design in this experiment is not achievable across these models.")
        for e, ok in effort_ok.items():
            if not ok:
                die(f"{model} does not support effort={e!r}, which arm "
                    f"{arm_id(model, e)!r} requires. Drop that arm or pick a level "
                    "the model supports.")
        if not batch_ok:
            die(f"{model} does not support the Batch API. Use --pilot (async) for "
                "the whole run instead.")

    # A live probe per ARM: catches entitlement problems and any org-level gate
    # here, as one clear diagnostic, instead of as 125 confusing batch failures.
    # Per arm rather than per model, because an effort level can be rejected at
    # request time even when the capability flag says otherwise.
    print("\nProbing each arm with a minimal real request...")
    for arm in ARMS:
        probe = build_params(arm, "Say OK.")
        probe["max_tokens"] = 64
        try:
            msg = client.messages.create(**probe)
        except anthropic.BadRequestError as e:
            die(f"arm {arm['id']} rejected a minimal valid request:\n  {e}\n"
                "  Check model entitlement and any org-level restriction "
                "(e.g. a data-retention setting) before running collection.")
        print(f"  OK  {arm['id']:24s} stop_reason={msg.stop_reason} "
              f"output_tokens={msg.usage.output_tokens}")

    # The headline metric compares token COUNTS across models, which is only
    # meaningful if they share a CONTENT tokenizer. They need not share the
    # message-framing overhead: count_tokens wraps the text in a user message, and
    # that wrapper costs a different number of tokens on different models.
    #
    # So the test is not "are the counts equal" but "is the difference constant".
    # A constant difference is framing, and analyze.py normalises it away. A
    # difference that varies with the content is a different content tokenizer,
    # which no normalisation can fix. Samples deliberately span three orders of
    # magnitude and several content types so the two cases cannot be confused.
    print(f"\nChecking tokenizer equivalence across {len(models)} models...")
    samples = [
        "x",
        "What does VIF measure?",
        "Regularization shrinks coefficients toward zero, trading bias for variance.",
        "```python\ndef gini(labels):\n    return 1.0\n```",
        "## Heading\n\n- **bold item** with $x_j^2$ math\n- another item\n",
        "café \u2014 \u65e5\u672c\u8a9e \u2014 emoji \U0001f3af and $x_j^2$",
        " ".join(["The quick brown fox jumps over the lazy dog."] * 200),
    ]
    deltas = {m: set() for m in models[1:]}
    print("  " + "".join(f"{m.removeprefix('claude-'):>14s}" for m in models))
    for text in samples:
        counts = [
            client.messages.count_tokens(
                model=m, messages=[{"role": "user", "content": text}]
            ).input_tokens
            for m in models
        ]
        for m, c in zip(models[1:], counts[1:]):
            deltas[m].add(c - counts[0])
        print("  " + "".join(f"{c:14d}" for c in counts) + f"   {text[:34]!r}")

    varying = {m: sorted(d) for m, d in deltas.items() if len(d) > 1}
    if varying:
        die("these models differ from " + models[0] + " by a CONTENT-DEPENDENT number "
            f"of tokens: {varying}.\n"
            "  That is a different content tokenizer, not a framing constant, so "
            "text_tokens\n  is not comparable across these models. Drop the model, or "
            "switch the primary\n  metric to word counts and say so in the report.")

    offsets = {m: d.pop() for m, d in deltas.items()}
    if any(offsets.values()):
        print("\n  Content tokenizer is IDENTICAL on every sample; only the "
              "message-framing\n  overhead differs, by a constant:")
        for m, off in offsets.items():
            print(f"    {m:22s} {off:+d} tokens vs {models[0]}")
        print("  analyze.py normalises this away, so text_tokens stays comparable.")
    else:
        print("  identical on all samples -> token counts are directly comparable.")

    print("\nPreflight passed. Params fingerprint per arm:")
    for arm in ARMS:
        print(f"  {arm['id']:24s} {params_fingerprint(arm['effort'])}")


# --- Phase A: async paired pilot ----------------------------------------------

async def _pilot_one(client, sem, arm, prompt, run):
    async with sem:
        msg = await client.messages.create(**build_params(arm, prompt["text"]))
        return record_from_message(msg, arm=arm, prompt=prompt, run=run,
                                   mode="async_pilot")


async def _pilot(prompts: dict[str, dict]) -> list[dict]:
    # max_retries covers the spec's "retry on transient errors with backoff":
    # the SDK retries 429/408/409/5xx and connection errors with exponential backoff.
    client = AsyncAnthropic(max_retries=5)
    sem = asyncio.Semaphore(CONCURRENCY)
    existing = load_existing(PILOT_OUT)
    jobs = [
        _pilot_one(client, sem, arm, prompts[pid], run)
        for arm in ARMS
        for pid in PILOT_PROMPT_IDS
        for run in range(1, RUNS + 1)
        if (arm["id"], pid, run) not in existing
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
    expected = len(ARMS) * len(PILOT_PROMPT_IDS) * RUNS
    print(f"\nWrote {len(records)} records. {PILOT_OUT.name} now holds {total}/{expected}.")
    _summarize(list(load_existing(PILOT_OUT).values()))


# --- Recap: re-collect censored cells under a higher ceiling -------------------

async def _recap_calls(prompts, cells, ceiling):
    client = AsyncAnthropic(max_retries=5)
    sem = asyncio.Semaphore(CONCURRENCY)

    async def one(arm_key, pid, run):
        arm = ARM_BY_ID[arm_key]
        async with sem:
            msg = await client.messages.create(
                **build_params(arm, prompts[pid]["text"], max_tokens=ceiling))
            return record_from_message(msg, arm=arm, prompt=prompts[pid],
                                       run=run, mode="async_recap",
                                       max_tokens=ceiling)

    jobs = [one(a, pid, run) for (a, pid) in cells for run in range(1, RUNS + 1)]
    return await asyncio.gather(*jobs)


def _next_backup_path(cap: int) -> Path:
    """First unused provenance filename for the pre-recap dataset.

    The original guard was `if not backup.exists()`, which silently skipped the
    backup on every recap after the first. That was harmless when the experiment
    recapped once, but a second recap (a new arm, or a ceiling that still binds)
    would then overwrite nothing and preserve nothing.
    """
    base = DATA_DIR / f"responses_cap{cap}.jsonl"
    if not base.exists():
        return base
    n = 2
    while (p := DATA_DIR / f"responses_cap{cap}_r{n}.jsonl").exists():
        n += 1
    return p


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

    cells = sorted({(record_arm(r), r["prompt_id"]) for r in records if r["truncated"]})
    if not cells:
        print("No truncated responses; nothing to re-collect.")
        return

    n_trunc = sum(r["truncated"] for r in records)
    print(f"{n_trunc} truncated run(s) across {len(cells)} cell(s). "
          f"Re-collecting all {len(cells) * RUNS} runs of those cells "
          f"at max_tokens={RECAP_MAX_TOKENS}.")
    for a, pid in cells:
        print(f"  {a:24s} {pid}")

    backup = _next_backup_path(MAX_TOKENS)
    backup.write_text(BATCH_OUT.read_text())
    print(f"\nPre-recap dataset preserved as {backup.name} (provenance).")

    fresh = asyncio.run(_recap_calls(prompts, cells, RECAP_MAX_TOKENS))

    # Replace, keyed by (arm, prompt_id, run) -- never by position.
    merged = {(record_arm(r), r["prompt_id"], r["run"]): r for r in records}
    for r in fresh:
        merged[(record_arm(r), r["prompt_id"], r["run"])] = r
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
            print(f"    {record_arm(r)} {r['prompt_id']} run{r['run']}")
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
            custom_id=custom_id(a, pid, run),
            params=MessageCreateParamsNonStreaming(
                **build_params(ARM_BY_ID[a], prompts[pid]["text"])
            ),
        )
        for (a, pid, run) in wanted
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
        a, pid, run = parse_custom_id(result.custom_id)
        kind = result.result.type
        if kind == "succeeded":
            records.append(record_from_message(
                result.result.message, arm=ARM_BY_ID[a], prompt=prompts[pid],
                run=run, mode="batch"))
        elif kind in ("errored", "expired", "canceled"):
            err = getattr(result.result, "error", None)
            err_type = getattr(err, "type", kind)
            # invalid_request is a bug in our payload -- resubmitting cannot fix it.
            if err_type == "invalid_request":
                hard.append(f"{result.custom_id}: {err}")
            else:
                retryable.append((a, pid, run))
        else:
            hard.append(f"{result.custom_id}: unknown result type {kind!r}")
    return records, retryable, hard


def batch() -> None:
    prompts = load_prompts()
    client = Anthropic(max_retries=5)
    existing = load_existing(BATCH_OUT)

    wanted = [
        (a, pid, run)
        for a in ARM_IDS
        for pid in sorted(prompts)
        for run in range(1, RUNS + 1)
        if (a, pid, run) not in existing
    ]
    expected_total = len(ARMS) * len(prompts) * RUNS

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
        want = {(a, p, r) for a in ARM_IDS for p in prompts for r in range(1, RUNS + 1)}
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
    print("\n  arm                        n   truncated  refused  empty   mean out_tok")
    for a in ARM_IDS:
        rs = [r for r in records if record_arm(r) == a]
        if not rs:
            continue
        trunc = sum(r["truncated"] for r in rs)
        ref = sum(r["refused"] for r in rs)
        empty = sum(not r["response_text"].strip() for r in rs)
        mean = sum(r["output_tokens"] for r in rs) / len(rs)
        print(f"  {a:25s} {len(rs):4d}  {trunc:8d}  {ref:7d}  {empty:5d}   {mean:9.0f}")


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
