"""Protocol AVP-1 (about 75 s on a fast box).

1. Warm-up: one short request, not counted.
2. Decode: 1 request, greedy, 256 tokens (128 on boxes under 30 tok/s), code and prose separately;
   per workload one discarded run, then median of 3, so speculative decoding has settled.
3. Prefill: 8K prompt with a random prefix (no prompt-cache hit). Sizing probes, one warm-up prefill
   of the final length (not counted), then two timed runs: "cold" means no cache hit, not a cold engine.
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
PREFILL_TARGET = 8192
PREFILL_RESERVE = 256  # tokens kept free for chat template and output when n_ctx is small
REPS = 3
DISCARD = 1             # discarded decode runs per workload
DECODE_TOKENS = 256     # long enough for speculative decoding to settle
DECODE_TOKENS_SLOW = 128
SLOW_TOK_S = 30.0       # below this warm-up speed the shorter length keeps a run near 2.5 min


def padded_prompt(target_tokens: int, chars_per_token: float, nonce: str) -> str:
    head = f"[Run {nonce}]\n"
    total = int(target_tokens * chars_per_token)
    parts, n, i = [head], len(head), 0
    while n < total:
        i += 1
        s = _FILLER.format(idx=i)
        parts.append(s)
        n += len(s)
    return "".join(parts) + "\nIn one sentence, what is this document about?"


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
        cpt = 4.0
        for i in range(3):
            emit(f"prefill sizing {i + 1} ...")
            cal = call(padded_prompt(target, cpt, secrets.token_hex(8)), 1)
            rows.append(_row("prefill_sizing", cal))
            if cal["tokens_estimated"] or cal["prompt_tokens"] <= 0:
                break
            drift = (cal["prompt_tokens"] - target) / target
            # chars per token actually seen = chars sent / tokens counted
            cpt = max(1.0, min(12.0, cpt * target / cal["prompt_tokens"]))
            if abs(drift) <= 0.02:
                break
        # warm-up prefill of the final length (fresh prefix, not counted): the engine's prompt path is warm,
        # so the timed runs measure a prompt without cache hit, not engine start-up
        emit("prefill warm-up ...")
        rows.append(_row("prefill_warmup", call(padded_prompt(target, cpt, secrets.token_hex(8)), 8)))
        ttft, ptps, ptoks = [], [], []
        for rep in range(2):
            emit(f"prefill cold {rep + 1}/2 ...")
            r = call(padded_prompt(target, cpt, secrets.token_hex(8)), 8)
            rows.append(_row("prefill", r, rep=rep + 1))
            ttft.append(r["ttft_s"]); ptps.append(r["prefill_tok_s"]); ptoks.append(r["prompt_tokens"])
        prefill.update(
            prompt_tokens=int(statistics.median(ptoks)),
            ttft_s=round(statistics.median(ttft), 3),
            prefill_tok_s=round(statistics.median(ptps), 1),
        )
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
