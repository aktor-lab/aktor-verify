#!/usr/bin/env bash
# Reproducible wheel: built from a clean `git archive` of the commit (no stale build/ files), file
# times in the zip come from the commit (SOURCE_DATE_EPOCH), and setuptools is pinned in
# pyproject.toml. Same commit, same bytes, same sha256.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
rev="${1:-HEAD}"
out="$(cd "${2:-$repo/dist}" 2>/dev/null && pwd || { mkdir -p "${2:-$repo/dist}" && cd "${2:-$repo/dist}" && pwd; })"
export SOURCE_DATE_EPOCH="$(git -C "$repo" log -1 --format=%ct "$rev")"
src="$(mktemp -d "${TMPDIR:-/tmp}/aktor-verify-build.XXXXXX")"
git -C "$repo" archive "$rev" | tar -x -C "$src"
(cd "$src" && python3 -m pip wheel --no-deps --no-cache-dir -q -w "$out" .)
echo "built $(git -C "$repo" rev-parse --short "$rev") in $src"
for f in "$out"/aktor_verify-*.whl; do shasum -a 256 "$f" 2>/dev/null || sha256sum "$f"; done
