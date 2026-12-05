"""receipt.json (schema 1.0): build, seal with SHA-256, check."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

HASH_SCOPE = "sha256 over the canonical JSON of every field except 'integrity' (UTF-8, sorted keys, separators ',' ':')"


def canonical(d: dict[str, Any]) -> bytes:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def digest(d: dict[str, Any]) -> str:
    return hashlib.sha256(canonical({k: v for k, v in d.items() if k != "integrity"})).hexdigest()


def seal(d: dict[str, Any]) -> dict[str, Any]:
    h = digest(d)
    d["integrity"] = {"algorithm": "sha256", "scope": HASH_SCOPE, "sha256": h, "receipt_id": h[:8]}
    return d


def check(path: str | Path) -> tuple[bool, str]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    integ = d.get("integrity") or {}
    h = digest(d)
    ok = integ.get("sha256") == h and integ.get("receipt_id") == h[:8]
    return ok, h[:8]


def write(d: dict[str, Any], path: str | Path) -> None:
    Path(path).write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
