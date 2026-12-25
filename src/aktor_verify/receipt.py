"""Validate, seal and check self-reported AVP-1 receipts."""
from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

from . import _json

HASH_SCOPE = "sha256 over the canonical JSON of every field except 'integrity' (UTF-8, sorted keys, separators ',' ':')"
LOOPED_MODELS = ("Hy4.1-Flash", "Dory2.0", "GLM-5.4")
LOOPED_FIELDS = ("physical_layers", "loop_layers", "loop_count", "effective_layers")
MAX_SAFE_INTEGER = 2**53 - 1  # exact even in JSON readers using binary64


class ReceiptError(ValueError):
    pass


def validate_looped(recipe: dict[str, Any]) -> None:
    """Validate an optional declaration, shared by manifests and sealed recipes."""
    if "looped" not in recipe:
        return
    if recipe.get("model") not in LOOPED_MODELS:
        raise ReceiptError("looped requires model to be one of " + ", ".join(LOOPED_MODELS))
    loop = recipe["looped"]
    if not isinstance(loop, dict) or loop.keys() != set(LOOPED_FIELDS):
        raise ReceiptError("looped must be an object with exactly " + ", ".join(LOOPED_FIELDS))
    for key in LOOPED_FIELDS:
        if type(loop[key]) is not int or not 1 <= loop[key] <= MAX_SAFE_INTEGER:
            raise ReceiptError(f"looped.{key} must be an integer from 1 to {MAX_SAFE_INTEGER}")
    if loop["loop_layers"] > loop["physical_layers"]:
        raise ReceiptError("looped.loop_layers exceeds physical_layers")
    # The first visit to the shared layers is already included in physical_layers.
    depth = loop["physical_layers"] + (loop["loop_count"] - 1) * loop["loop_layers"]
    if loop["effective_layers"] != depth:
        raise ReceiptError("looped.effective_layers disagrees with the layer and loop counts")


def validate(d: dict[str, Any]) -> None:
    """Check the extension without imposing newer fields on older receipts."""
    if not isinstance(d, dict):
        raise ReceiptError("receipt must be a JSON object")
    if "looped" in d:
        raise ReceiptError("looped belongs in receipt.recipe")
    recipe = d.get("recipe")
    if recipe is not None:
        if not isinstance(recipe, dict):
            raise ReceiptError("receipt.recipe must be an object or null")
        validate_looped(recipe)


def _check_keys(value: Any) -> None:
    # json.dumps silently stringifies numeric keys, which can create duplicate names.
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ReceiptError("JSON object keys must be strings")
            _check_keys(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _check_keys(child)


def canonical(d: dict[str, Any]) -> bytes:
    try:
        _check_keys(d)
        return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as e:
        raise ReceiptError(f"invalid receipt JSON: {e}") from e


def digest(d: dict[str, Any]) -> str:
    return hashlib.sha256(canonical({k: v for k, v in d.items() if k != "integrity"})).hexdigest()


def seal(d: dict[str, Any]) -> dict[str, Any]:
    validate(d)
    h = digest(d)
    d["integrity"] = {"algorithm": "sha256", "scope": HASH_SCOPE, "sha256": h, "receipt_id": h[:8]}
    return d


def read_checked(path: str | Path) -> tuple[dict[str, Any] | None, str]:
    """Return only the verified snapshot so render never reopens an unchecked file."""
    try:
        d = _json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as e:
        raise ReceiptError(f"invalid receipt JSON: {e}") from e
    validate(d)
    h = digest(d)
    integ = d.get("integrity")
    if not isinstance(integ, dict) or len(integ) != 4:
        return None, h[:8]
    claimed = integ.get("sha256")
    ok = (integ.get("algorithm") == "sha256" and integ.get("scope") == HASH_SCOPE
          and isinstance(claimed, str) and len(claimed) == len(h) and claimed.isascii()
          and hmac.compare_digest(claimed, h)
          and integ.get("receipt_id") == h[:8])
    return (d if ok else None), h[:8]


def check(path: str | Path) -> tuple[bool, str]:
    """Return success and the computed ID, or an empty ID for malformed input."""
    try:
        d, rid = read_checked(path)
    except ReceiptError:
        return False, ""
    return d is not None, rid


def write(d: dict[str, Any], path: str | Path) -> None:
    Path(path).write_text(json.dumps(d, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
