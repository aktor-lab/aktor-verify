"""AVP-1 sanity set: 8 exact-answer prompts, greedy.

Covers arithmetic, a fixed JSON object, copying a string, stopping by itself and not looping.
Only the answer text counts (reasoning text is ignored).
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable


def clean(text: str) -> str:
    t = (text or "").strip()
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    t = t.strip().strip("*_`\"'").strip()
    return t.rstrip(".").strip()


def _num(expected: str) -> Callable[[str], bool]:
    return lambda t: clean(t).replace(",", "") == expected


def _json_ok(t: str) -> bool:
    try:
        return json.loads(clean(t)) == {"ok": True, "n": 42}
    except ValueError:
        return False


def _count_ok(t: str) -> bool:
    nums = re.findall(r"\d+", clean(t))
    return nums == [str(i) for i in range(1, 11)]


CHECKS: list[dict[str, Any]] = [
    {"id": "arith_mul", "prompt": "What is 17 * 23? Reply with only the number.", "ok": _num("391")},
    {"id": "arith_add", "prompt": "What is 1234 + 5678? Reply with only the number.", "ok": _num("6912")},
    {"id": "json_fixed", "prompt": 'Return exactly this JSON object and nothing else: {"ok": true, "n": 42}', "ok": _json_ok},
    # plain words on purpose: a random-looking token reads like a secret key and some models refuse to repeat it
    {"id": "copy_string", "prompt": "Repeat this sentence exactly, with nothing else: The quiet orange boat crossed the lake at noon",
     "ok": lambda t: clean(t) == "The quiet orange boat crossed the lake at noon"},
    {"id": "stops", "prompt": "Say the word done and nothing else.", "ok": lambda t: clean(t).lower() == "done",
     "must_stop": True},
    {"id": "no_loop", "prompt": "Count from 1 to 10, separated by commas, then stop.", "ok": _count_ok, "must_stop": True},
    {"id": "fact", "prompt": "What is the capital of France? Answer with one word.", "ok": lambda t: clean(t).lower() == "paris"},
    {"id": "sort", "prompt": "Sort these numbers in ascending order and reply only with them, separated by spaces: 9 3 7 1",
     "ok": lambda t: re.findall(r"\d+", clean(t)) == ["1", "3", "7", "9"]},
]


def judge(check: dict[str, Any], res: dict[str, Any]) -> dict[str, Any]:
    text = res.get("text") or ""
    fin = res.get("finish_reason")
    passed = bool(check["ok"](text))
    reason = None
    if not passed:
        if not text.strip() and fin == "length":
            reason = "cut off before an answer (still thinking at the token limit)"
        else:
            reason = "wrong or extra output"
    if passed and check.get("must_stop") and fin == "length":
        passed, reason = False, "did not stop by itself"
    return {
        "id": check["id"],
        "pass": passed,
        "answer": clean(text)[:80],
        "finish_reason": fin,
        "completion_tokens": res.get("completion_tokens"),
        **({"reason": reason} if reason else {}),
    }
