"""Recipe manifest `aktor.json`: declares what the API cannot tell us reliably.

Example (all keys optional except "recipe"):
{
  "aktor_manifest": 1,
  "recipe": "Qwen4-Basalt-NVFP4",
  "recipe_commit": "40f30766",
  "tool_version": ">=0.1,<0.2",
  "model": "Qwen4-35B-A3B",
  "model_aliases": ["Qwen4-35B-A3B"],   (hints, only used when the server lists several models)
  "engine": {"name": "Basalt", "version": "d3ddafb4"},
  "quant": {"name": "NVFP4", "bpw": 4.5},
  "weights_sha256": "..."  (or a list of accepted hashes, e.g. two packs of one recipe),
  "thinking": "server default",
  "request": {},
  "expected": [{"match": "RTX 5090", "decode_tok_s_min": 450}],
  "reference": [{"match": "RTX 5090", "label": "RTX 5090", "decode_tok_s": 589.1}]
}
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from . import __version__, _json, receipt


class ManifestError(ValueError):
    pass


def load(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    try:
        raw = p.read_bytes()
        m = _json.loads(raw.decode("utf-8"))
    except FileNotFoundError:
        raise ManifestError(f"manifest not found: {p.name}") from None
    except ValueError as e:
        raise ManifestError(f"manifest is not valid JSON: {e}") from None
    if not isinstance(m, dict) or not m.get("recipe"):
        raise ManifestError('manifest needs at least a "recipe" name')
    for key in ("engine", "quant"):
        if key in m and not isinstance(m[key], dict):
            raise ManifestError(f'"{key}" must be an object')
    _check_hashes(m.get("weights_sha256"), "weights_sha256")
    variants = m.get("variants", [])
    if not isinstance(variants, list) or not all(isinstance(v, dict) for v in variants):
        raise ManifestError('"variants" must be a list of objects')
    try:
        receipt.validate_looped(m)
        for v in variants:
            _check_hashes(v.get("weights_sha256"), "variants[].weights_sha256")
            receipt.validate_looped({**m, **v})
    except receipt.ReceiptError as e:
        raise ManifestError(str(e)) from e
    if "request" in m and not isinstance(m["request"], dict):
        raise ManifestError('"request" must be an object')
    for key in ("expected", "reference"):
        if key in m and not isinstance(m[key], list):
            raise ManifestError(f'"{key}" must be a list')
    m["_sha256"] = hashlib.sha256(raw).hexdigest()
    return m


def _check_hashes(h: Any, where: str) -> None:
    """None, one sha256 hex string, or a non-empty list of them."""
    if h is None:
        return
    items = [h] if isinstance(h, str) else h
    if not isinstance(items, list) or not items or not all(
            isinstance(x, str) and re.fullmatch(r"[0-9a-fA-F]{64}", x) for x in items):
        raise ManifestError(f'"{where}" must be a sha256 hex string or a list of them')


def _ver(s: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3])


def version_ok(spec: str | None, version: str = __version__) -> bool:
    """Tiny matcher for specs like '>=0.1,<0.2' or '==0.1.0'."""
    if not spec:
        return True
    v = _ver(version)
    for part in spec.split(","):
        part = part.strip()
        m = re.match(r"(>=|<=|==|>|<)\s*([\d.]+)", part)
        if not m:
            continue
        op, want = m.group(1), _ver(m.group(2))
        n = max(len(v), len(want))
        a, b = v + (0,) * (n - len(v)), want + (0,) * (n - len(want))
        if not {">=": a >= b, "<=": a <= b, "==": a == b, ">": a > b, "<": a < b}[op]:
            return False
    return True


def apply_variant(m: dict[str, Any], hardware: dict[str, Any]) -> dict[str, Any]:
    """Merge the first matching "variants" entry (e.g. another engine build or weight file on GB10)."""
    v = match_entry(m.get("variants"), hardware)
    if not v:
        return m
    out = dict(m)
    out.update({k: val for k, val in v.items() if k != "match"})
    out["_variant"] = v["match"]
    return out


def match_entry(entries: list[dict[str, Any]] | None, hardware: dict[str, Any]) -> dict[str, Any] | None:
    """First entry whose "match" text appears in the detected hardware name (case-insensitive)."""
    if not entries or (not hardware.get("detected") and hardware.get("label_source") != "user"):
        return None
    hay = " ".join([hardware.get("display") or ""] + [g.get("name", "") for g in hardware.get("gpus", [])]).lower()
    for e in entries:
        if isinstance(e, dict) and e.get("match") and str(e["match"]).lower() in hay:
            return e
    return None
