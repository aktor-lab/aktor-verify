"""Compare the engine version a recipe declares with the one the server reports.

Three outcomes:
  "match"           the same commit (one a prefix of the other) or the same release version
  "differs"         a commit against a different commit, or a version against a different version
  "not_comparable"  one side names only a commit and the other only a release version (or the
                    server reports nothing), so neither a match nor a difference can be shown
"""
from __future__ import annotations

import re

MATCH, DIFFERS, NOT_COMPARABLE = "match", "differs", "not_comparable"

# 7 to 40 hex characters standing alone; at least one letter, so dates and build numbers are not commits
_HEX = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{7,40}(?![0-9A-Za-z])")
# release versions like 0.11.0, v0.6.2, 1.2.8rc1 (at least one dot)
_VER = re.compile(r"(?<![0-9A-Za-z.])[vV]?(\d+(?:\.\d+)+)([A-Za-z][A-Za-z0-9]*)?(?![0-9A-Za-z])")


def commits(s: str | None) -> set[str]:
    return {t.lower() for t in _HEX.findall(s or "") if re.search(r"[A-Fa-f]", t)}


def releases(s: str | None) -> set[tuple[tuple[int, ...], str]]:
    out = set()
    for num, suffix in _VER.findall(s or ""):
        parts = tuple(int(p) for p in num.split("."))
        while len(parts) > 1 and parts[-1] == 0:  # 0.11 == 0.11.0
            parts = parts[:-1]
        out.add((parts, (suffix or "").lower()))
    return out


def _tokens(s: str) -> set[str]:
    return {t.lower().lstrip("v") for t in re.findall(r"[A-Za-z0-9._-]{4,}", s)}


def compare(declared: str | None, reported: str | None) -> str | None:
    """None when the recipe declares no engine version (nothing to check)."""
    if not declared:
        return None
    if not reported:
        return NOT_COMPARABLE
    dc, rc = commits(declared), commits(reported)
    if dc and rc:
        return MATCH if any(x.startswith(y) or y.startswith(x) for x in dc for y in rc) else DIFFERS
    dv, rv = releases(declared), releases(reported)
    if dv and rv:
        return MATCH if dv & rv else DIFFERS
    if dc or rc or dv or rv:
        return NOT_COMPARABLE  # a commit on one side, only a release version on the other
    # neither side names a commit or a release version (e.g. "nightly"): plain word match
    d, r = _tokens(declared), _tokens(reported)
    return MATCH if any(x.startswith(y) or y.startswith(x) for x in d for y in r) else DIFFERS


def _pin(declared: str) -> str:
    """The part of the declared value to pass to --engine-version: its commit or release, else all of it."""
    for m in _HEX.finditer(declared):
        if re.search(r"[A-Fa-f]", m.group(0)):
            return m.group(0)
    m = _VER.search(declared)
    return m.group(0) if m else declared


def hint(declared: str, reported: str | None, source: str | None) -> str:
    """One plain line for stdout when the check is not comparable."""
    pin = _pin(declared)
    if not reported:
        return (f"engine: the server does not report its version; the recipe pins {pin}. "
                f"If that is what runs, pass --engine-version {pin}")
    if commits(declared) and not commits(reported):
        return (f"engine: the server reports {reported!r} ({source}), not a commit, so it can't be checked "
                f"against the recipe's commit {pin}. If you run that commit, pass --engine-version {pin}")
    return (f"engine: the server reports only a commit {reported!r} ({source}), so it can't be checked against "
            f"the recipe's release {pin}. If you run that release, pass --engine-version {pin}")
