"""Protocol AVP-1 (about 75 s on a fast box).

1. Warm-up: one short request, not counted.
2. Decode: 1 request, greedy, 256 tokens (128 on boxes under 30 tok/s), code and prose separately;
   per workload one discarded run, then median of 3, so speculative decoding has settled.
3. Prefill: a prompt of exactly 8192 prompt tokens as the server counts them (or the closest count below),
   with a random 16-digit prefix (no prompt-cache hit). Sizing probes, one warm-up prefill of the final
   length (not counted), then two timed runs with the same count: "cold" means no cache hit, not a cold engine.
4. Sanity: 8 exact-answer prompts.
Peak memory and power are sampled in the background by the caller.
Prompts and timing follow the recipe repos' speed_receipt.py.
"""
from __future__ import annotations

import secrets
import statistics
from typing import Any, Callable

from . import client, sanity

PROMPTS = {
    "code": (
        "Implement a lock-free multi-producer single-consumer ring buffer in C++20 with cache-line padding, "
        "acquire-release memory ordering, batch dequeue, and unit tests using std::jthread. Keep explanations terse."
    ),
    "prose": (
        "Write a detailed engineering field report analyzing why hybrid linear-attention plus sparse-attention "
        "transformers dramatically alter long-context KV cache scaling compared to pure dense grouped-query attention."
    ),
}
_FILLER = (
    "[Section {idx:04d}] A local inference server reads the prompt, fills its key-value cache layer by layer, "
    "and only then starts to write the first token, so long documents cost time before any answer appears.\n"
)
PREFILL_TARGET = 8192    # exact prompt-token count aimed at; never above it
PREFILL_PROBES = 6       # sizing requests (max_tokens 1, fresh nonce each) to hit the count
NONCE_DIGITS = 16
_TAIL = " data"
PREFILL_RESERVE = 256  # tokens kept free for chat template and output when n_ctx is small
REPS = 3
DISCARD = 1             # discarded decode runs per workload
DECODE_TOKENS = 256     # long enough for speculative decoding to settle
DECODE_TOKENS_SLOW = 128
SLOW_TOK_S = 30.0       # below this warm-up speed the shorter length keeps a run near 2.5 min


def new_nonce() -> str:
    """16 random decimal digits: unique per request (no prompt-cache hit), and unlike hex its token
    count does not depend on the value, because tokenizers split digit runs by length only."""
    return "".join(str(secrets.randbelow(10)) for _ in range(NONCE_DIGITS))


def padded_prompt(sections: int, tail: int, nonce: str) -> str:
    """Fixed filler: whole sections for coarse size, `tail` short words (one token each in common
    tokenizers) for the last few tokens. Same sections and tail give the same token count on every run."""
    parts = [f"[Run {nonce}]\n"] + [_FILLER.format(idx=i) for i in range(1, sections + 1)]
    if tail > 0:
        parts.append(_TAIL * tail + "\n")
    return "".join(parts) + "\nIn one sentence, what is this document about?"


def _sections_for(target: int, chars_per_token: float = 4.0) -> int:
    return max(1, int(target * chars_per_token / len(_FILLER.format(idx=1))))


def _row(step: str, res: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {
        "step": step, **kw,
        "prompt_tokens": res["prompt_tokens"],
        "completion_tokens": res["completion_tokens"],
        "reasoning_tokens": res["reasoning_tokens"],
        "ttft_s": round(res["ttft_s"], 4),
        "wall_s": round(res["wall_s"], 4),
        "decode_tok_s": round(res["decode_tok_s"], 2),
        "finish_reason": res["finish_reason"],
        "tokens_estimated": res["tokens_estimated"],
    }


def run(
    base: str,
    model: str,
    *,
    extra: dict[str, Any] | None = None,
    thinking: str = "server default",
    n_ctx: int | None = None,
    emit: Callable[[str], None] = print,
    chat: Callable[..., dict[str, Any]] = client.chat,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    nonstd: list[str] = []
    estimated = False

    def call(prompt: str, max_tokens: int) -> dict[str, Any]:
        nonlocal estimated
        r = chat(base, model, prompt, max_tokens, extra=extra)
        estimated = estimated or r["tokens_estimated"]
        return r

    # 1. warm-up (not counted); only a very slow box gets the shorter decode length
    emit("warm-up ...")
    w = call("Count from 1 to 100, separated by spaces.", 64)
    rows.append(_row("warmup", w))
    est = w["decode_tok_s"] if w["completion_tokens"] >= 8 else 50.0
    n_tok = DECODE_TOKENS if est >= SLOW_TOK_S else DECODE_TOKENS_SLOW

    # 2. decode: per workload DISCARD runs (cold start, draft warm-up), then REPS timed runs
    decode: dict[str, Any] = {}
    for wl in ("code", "prose"):
        for k in range(DISCARD):
            emit(f"decode {wl} warm-up ...")
            rows.append(_row("decode_discarded", call(PROMPTS[wl], n_tok), workload=wl, rep=k + 1))
        tps, ttfts = [], []
        for rep in range(REPS):
            emit(f"decode {wl} {rep + 1}/{REPS} ...")
            r = call(PROMPTS[wl], n_tok)
            rows.append(_row("decode", r, workload=wl, rep=rep + 1))
            tps.append(r["decode_tok_s"])
            ttfts.append(r["ttft_s"])
            if r["completion_tokens"] < n_tok // 2:
                warnings.append(f"decode {wl} rep {rep + 1} stopped early ({r['completion_tokens']} of {n_tok} tokens)")
        decode[wl] = {"median_tok_s": round(statistics.median(tps), 2), "runs_tok_s": [round(x, 2) for x in tps]}

    # 3. prefill: target 8K, or the largest cold prompt that fits the server's own context
    #    (with room for template and output). Size the prompt with short probes, then two cold timed runs.
    target = PREFILL_TARGET
    limited_by = None
    if n_ctx and n_ctx - PREFILL_RESERVE < PREFILL_TARGET:
        target = max(512, n_ctx - PREFILL_RESERVE)
        limited_by = f"server context {n_ctx} tokens"
    prefill: dict[str, Any] = {"target_tokens": target, "server_n_ctx": n_ctx, "limited_by": limited_by}
    try:
        # Size the prompt to exactly `target` prompt tokens as the server counts them (chat template
        # included), or the closest count below it. Every probe uses a fresh nonce, so nothing is cached,
        # and the timed runs reuse the chosen sections and tail with fresh nonces: same count each run.
        secs, tail = _sections_for(target), 0
        per_sec = None   # tokens per filler section
        anchor = None    # first probe at the current section count, to measure tokens per tail word
        best = None      # (tokens, sections, tail): largest count at or under target
        last = None
        probes = 0
        for _ in range(PREFILL_PROBES):
            emit(f"prefill sizing {probes + 1} ...")
            cal = call(padded_prompt(secs, tail, new_nonce()), 1)
            probes += 1
            rows.append(_row("prefill_sizing", cal, sections=secs, tail=tail))
            got = cal["prompt_tokens"]
            if cal["tokens_estimated"] or got <= 0:
                best = best or (got, secs, tail)
                break
            if per_sec is None:
                per_sec = got / secs
            if anchor is None or anchor[1] != secs:
                anchor = (got, secs, tail)
            tcost = (got - anchor[0]) / (tail - anchor[2]) if tail != anchor[2] and got != anchor[0] else 1.0
            last = (got, secs, tail)
            if got <= target and (best is None or got > best[0]):
                best = (got, secs, tail)
            if got == target:
                break
            new_tail = tail + (target - got) / tcost
            if new_tail < 0 or new_tail * tcost > 2 * per_sec:  # out of the tail's range: move whole sections
                room = new_tail * tcost
                move = int(room // per_sec) if room >= 0 else -int(-room // per_sec) - 1
                secs = max(1, secs + move)
                new_tail = (room - move * per_sec) / tcost
            tail = max(0, int(new_tail))
            if (secs, tail) == last[1:]:
                break  # no further step possible
        if best is None:  # every probe overshot: drop sections until under target, unmeasured
            secs = max(1, secs - 1 - int(((last[0] - target) / (per_sec or 1.0))))
            best = (None, secs, 0)
        sized_tokens, secs, tail = best
        prefill.update(sizing_probes=probes, sized_prompt_tokens=sized_tokens)
        # warm-up prefill of the final length (fresh prefix, not counted): the engine's prompt path is warm,
        # so the timed runs measure a prompt without cache hit, not engine start-up
        emit("prefill warm-up ...")
        rows.append(_row("prefill_warmup", call(padded_prompt(secs, tail, new_nonce()), 8), sections=secs, tail=tail))
        ttft, ptps, ptoks = [], [], []
        for rep in range(2):
            emit(f"prefill cold {rep + 1}/2 ...")
            r = call(padded_prompt(secs, tail, new_nonce()), 8)
            rows.append(_row("prefill", r, rep=rep + 1, sections=secs, tail=tail))
            ttft.append(r["ttft_s"]); ptps.append(r["prefill_tok_s"]); ptoks.append(r["prompt_tokens"])
        prefill.update(
            prompt_tokens=int(statistics.median(ptoks)),
            prompt_tokens_runs=ptoks,
            ttft_s=round(statistics.median(ttft), 3),
            prefill_tok_s=round(statistics.median(ptps), 1),
        )
        if len(set(ptoks)) > 1 or (sized_tokens is not None and ptoks[0] != sized_tokens):
            warnings.append(f"prefill prompt-token count varied between runs: sized {sized_tokens}, timed {ptoks}")
        if max(ptoks) > target:
            nonstd.append(f"prefill prompt was {max(ptoks)} tokens, above the {target} limit")
        drift = abs(prefill["prompt_tokens"] - target) / target
        if drift > 0.05:
            nonstd.append(f"prefill prompt was {prefill['prompt_tokens']} tokens, aimed at {target}")
    except Exception as e:
        prefill["error"] = str(e)[:200]
        nonstd.append("prefill failed")

    # 4. sanity
    sanity_max = 64 if thinking == "off" else 2048
    checks = []
    for i, chk in enumerate(sanity.CHECKS):
        emit(f"sanity {i + 1}/{len(sanity.CHECKS)} ...")
        r = call(chk["prompt"], sanity_max)
        rows.append(_row("sanity", r, check=chk["id"]))
        checks.append(sanity.judge(chk, r))

    return {
        "decode_max_tokens": n_tok,
        "decode": decode,
        "prefill": prefill,
        "sanity": {"passed": sum(c["pass"] for c in checks), "total": len(checks),
                   "max_tokens": sanity_max, "checks": checks},
        "requests": rows,
        "token_counts": "estimated" if estimated else "server",
        "warnings": warnings,
        "non_standard_reasons": nonstd,
    }
