"""receipt.png: Aktor Lab card, Swiss hairline grid, yellow accent.

Pillow, 4:5, 1080x1350 logical at 2x. Inter and JetBrains Mono are bundled (SIL OFL 1.1).
Never shows a clock or frequency field.
"""
from __future__ import annotations

from importlib import resources
from typing import Any

S = 2
W, H = 1080, 1350
GROUND = (5, 5, 6)
GRID = (80, 82, 86)
INK = (242, 243, 244)
MUTED = (163, 168, 174)
YELLOW = (255, 210, 63)
FAIL = (255, 91, 91)


def _font_path(name: str) -> str:
    return str(resources.files("aktor_verify") / "fonts" / name)


class _Fonts:
    def __init__(self) -> None:
        from PIL import ImageFont
        self.IF = ImageFont
        self.cache: dict[Any, Any] = {}

    def inter(self, size: float, wght: int = 900):
        k = ("i", int(size), wght)
        if k not in self.cache:
            f = self.IF.truetype(_font_path("Inter-var.ttf"), int(size * S))
            try:
                f.set_variation_by_axes([wght])
            except Exception:
                pass
            self.cache[k] = f
        return self.cache[k]

    def mono(self, size: float):
        k = ("m", int(size))
        if k not in self.cache:
            self.cache[k] = self.IF.truetype(_font_path("JetBrainsMono-500.ttf"), int(size * S))
        return self.cache[k]


def _p(v: float) -> int:
    return int(round(v * S))


def fmt_tps(v: float | None) -> str:
    if v is None:
        return "n/a"
    return f"{v:,.0f}" if v >= 100 else f"{v:.1f}"


def weights_tile(r: dict[str, Any]) -> tuple[str, str, str]:
    """(word, colour key, small line) for tile 07. verified = yellow, declared/unknown = grey,
    mismatch = red. Receipts before schema 1.1 only carry recipe.weights_sha256 (declared)."""
    wb = r.get("weights") or {}
    st = wb.get("status") or ""
    declared = wb.get("sha256_declared") or (r.get("recipe") or {}).get("weights_sha256")
    measured = wb.get("sha256_measured")
    if st == "verified" and measured:
        return "verified", "yellow", f"sha256 {measured[:8]}"
    if st == "mismatch" and measured:
        return "mismatch", "fail", f"sha256 {measured[:8]}"
    if declared:
        return "declared", "muted", f"sha256 {declared[:8]}"
    return "unknown", "muted", "no sha256"


def _short(v: str) -> str:
    """A declared engine version for the card: its commit cut to 8, else the value up to 16."""
    from .versions import _pin, commits
    return _pin(v)[:8] if commits(v) else v[:16]


def engine_check(r: dict[str, Any]) -> str | None:
    """'match', 'differs', 'not_comparable' or None. Receipts from 0.1.6 on carry
    recipe.engine.version_check; for older ones it is worked out again from the declared and
    reported versions (0.1.5 counted a commit against a release version as a deviation)."""
    eng = (r.get("recipe") or {}).get("engine") or {}
    if "version_check" in eng:
        return eng["version_check"]
    from .versions import compare
    declared = eng.get("declared_version") or eng.get("version")
    if any(d.get("field") == "engine.version" for d in r.get("deviations") or []):
        return compare(declared, eng.get("reported_version"))
    return "match" if declared and eng.get("reported_version") else None


def card_fields(r: dict[str, Any]) -> dict[str, Any]:
    """Pull everything the card shows out of a sealed receipt."""
    res = r["results"]
    hw = r["hardware"]
    rec = r.get("recipe") or {}
    est = res.get("token_counts") == "estimated"
    model = rec.get("model") or r["server"]["model_id"]
    eng = rec.get("engine") or {}
    engine = eng.get("name")
    check = engine_check(r)
    eng_differs = check == "differs"
    server_line = None
    # an engine that differs from the recipe is named on the card, not only in the receipt's warnings
    if engine and eng_differs and eng.get("reported_version"):
        engine = f'{engine} {str(eng["reported_version"])[:8]}'
    elif check == "not_comparable" and eng.get("reported_version"):
        # no warning: the declared engine, and small, what the server said about itself
        if engine and eng.get("declared_version"):
            engine = f'{engine} {_short(str(eng["declared_version"]))}'
        server_line = f'server reports {str(eng["reported_version"])[:48]}'
    quant = (rec.get("quant") or {}).get("name")
    meta = "  ·  ".join(x for x in (hw["display"], model, engine, quant) if x)
    mem = res.get("peak_memory_gib")
    mem_label = {"dgx_spark": "PEAK SYSTEM MEMORY", "apple": "PEAK UNIFIED MEMORY"}.get(hw.get("kind"), "PEAK VRAM")
    pre = res.get("prefill_8k") or {}
    ptok = pre.get("prompt_tokens") or pre.get("target_tokens") or 8192
    full = not pre.get("limited_by") and abs(ptok - 8192) <= 0.05 * 8192
    plab = "8K" if full else f"{max(1, ptok // 1024)}K"  # never round a short prompt up
    return {
        "num": fmt_tps(res.get("decode_code_tok_s")),
        "plab": plab,
        "meta": meta,
        "server_line": server_line,
        "cells": [
            (f"PREFILL, {plab}", fmt_tps(pre.get("prefill_tok_s")), "tok/s" + (" est." if est else "")),
            (f"FIRST TOKEN, {plab}", f'{pre["ttft_s"]:.2f}' if pre.get("ttft_s") is not None else "n/a", "s"),
            ("PROSE DECODE", fmt_tps(res.get("decode_prose_tok_s")), "tok/s" + (" est." if est else "")),
            (mem_label, f"{mem:.1f}" if isinstance(mem, (int, float)) else "n/a",
             "GiB" if isinstance(mem, (int, float)) else "not measured"),
        ],
        "sanity": f'{r["sanity"]["passed"]}/{r["sanity"]["total"]}',
        "sanity_ok": r["sanity"]["passed"] == r["sanity"]["total"],
        "handle": r.get("handle"),
        "weights": weights_tile(r),
        "compare": (r.get("comparison") or {}).get("line"),
        "footer": "  ·  ".join([r["integrity"]["receipt_id"], r["protocol"], r["label"],
                                r["timestamp_utc"][:10]]
                               + (["ENGINE DIFFERS FROM RECIPE"] if eng_differs else [])
                               + (["NON-STANDARD"] if r.get("non_standard") else [])),
    }


def render(r: dict[str, Any], path: str) -> None:
    from PIL import Image, ImageDraw
    F = _Fonts()
    f = card_fields(r)
    im = Image.new("RGBA", (W * S, H * S), GROUND + (255,))

    def tw(s: str, font) -> float:
        return font.getlength(s) / S

    def T(d, xy, s, font, fill, anchor="ls"):
        d.text((_p(xy[0]), _p(xy[1])), s, font=font, fill=fill, anchor=anchor)

    def fit_mono(s: str, size: float, width: float):
        while size > 12 and tw(s, F.mono(size)) > width:
            size -= 1
        return F.mono(size)

    m = 48
    gx0, gx1 = m, W - m
    rows = [48, 470, 700, 930, 1160, 1262]
    cols = [gx0, (gx0 + gx1) / 2, gx1]
    pad = 28
    d = ImageDraw.Draw(im)
    for y in rows:
        d.line([(_p(gx0), _p(y)), (_p(gx1), _p(y))], fill=GRID, width=_p(1))
    for x in cols:
        y0 = rows[1] if x == cols[1] else rows[0]
        y1 = rows[4] if x == cols[1] else rows[-1]
        d.line([(_p(x), _p(y0)), (_p(x), _p(y1))], fill=GRID, width=_p(1))

    # 01 headline
    T(d, (gx0 + pad, rows[0] + 52), "01  DECODE, 1 REQUEST", F.mono(19), MUTED)
    T(d, (gx1 - pad, rows[0] + 52), "AKTOR-VERIFY", F.mono(19), MUTED, "rs")
    n = 300
    while n > 80 and tw(f["num"], F.inter(n)) + 20 + tw("decode", F.inter(n * 0.37)) > gx1 - gx0 - 2 * pad:
        n -= 6
    T(d, (gx0 + pad - 10, rows[0] + 330), f["num"], F.inter(n), YELLOW)
    xx = gx0 + pad + tw(f["num"], F.inter(n)) + 10
    T(d, (xx, rows[0] + 330 - n * 0.37), "tok/s", F.inter(int(n * 0.37)), INK)
    T(d, (xx, rows[0] + 330), "decode", F.inter(int(n * 0.37)), INK)
    if f["server_line"]:
        T(d, (gx0 + pad, rows[1] - 58), f["meta"], fit_mono(f["meta"], 21, gx1 - gx0 - 2 * pad), MUTED)
        T(d, (gx0 + pad, rows[1] - 24), f["server_line"], fit_mono(f["server_line"], 16, gx1 - gx0 - 2 * pad), MUTED)
    else:
        T(d, (gx0 + pad, rows[1] - 34), f["meta"], fit_mono(f["meta"], 21, gx1 - gx0 - 2 * pad), MUTED)

    # 02-05 small numbers
    for k, (lab, val, unit) in enumerate(f["cells"]):
        x, y = cols[k % 2], rows[1 + k // 2]
        T(d, (x + pad, y + 50), f"{k + 2:02d}  {lab}", F.mono(19), MUTED)
        vf = F.inter(84, 800)
        while tw(val, vf) + tw(unit, F.mono(24)) + 12 > (cols[1] - cols[0]) - 2 * pad and vf.size > 40 * S:
            vf = F.inter(vf.size / S - 4, 800)
        T(d, (x + pad, y + 190), val, vf, INK)
        T(d, (x + pad + tw(val, vf) + 10, y + 190), unit, F.mono(24), MUTED)

    # 06 sanity, 07 weights check
    x, y = cols[0], rows[3]
    T(d, (x + pad, y + 50), "06  SANITY", F.mono(19), MUTED)
    T(d, (x + pad, y + 190), f["sanity"], F.inter(84, 800), YELLOW if f["sanity_ok"] else FAIL)
    T(d, (x + pad + tw(f["sanity"], F.inter(84, 800)) + 10, y + 190), "pass" if f["sanity_ok"] else "FAILED",
      F.mono(24), MUTED if f["sanity_ok"] else FAIL)
    x = cols[1]
    word, ck, small = f["weights"]
    T(d, (x + pad, y + 50), "07  WEIGHTS", F.mono(19), MUTED)
    T(d, (x + pad, y + 172), word, F.inter(84, 800), {"yellow": YELLOW, "fail": FAIL}.get(ck, MUTED))
    T(d, (x + pad, y + 212), small, F.mono(22), MUTED)

    # 08 comparison (or protocol line)
    y = rows[4]
    if f["compare"]:
        T(d, (gx0 + pad, y + 52), "08  COMPARISON", F.mono(19), MUTED)
        cf = F.inter(32, 700)
        while tw(f["compare"], cf) > gx1 - gx0 - 2 * pad and cf.size > 18 * S:
            cf = F.inter(cf.size / S - 1, 700)
        T(d, (gx0 + pad, y + 96), f["compare"], cf, INK)
    else:
        T(d, (gx0 + pad, y + 52), "08  PROTOCOL", F.mono(19), MUTED)
        T(d, (gx0 + pad, y + 96), f'AVP-1: greedy, median of 3, cold {f["plab"]} prompt, 8 sanity checks',
          F.inter(28, 700), INK)

    # footer
    T(d, (gx0, rows[5] + 52), "@AktorLab", F.inter(26, 800), INK)
    T(d, (gx1, rows[5] + 52), f["footer"], fit_mono(f["footer"], 20, gx1 - gx0 - 220), MUTED, "rs")
    im.convert("RGB").save(path, optimize=True)


def _nice(label: str) -> str:
    import re
    s = label[:1] + label[1:].lower()
    return re.sub(r"(\d+)k\b", r"\1K", s.replace("vram", "VRAM"))


def text_card(r: dict[str, Any]) -> str:
    """Terminal fallback, always printed."""
    f = card_fields(r)
    lines = [
        f'  {f["num"]} tok/s decode',
        f'  {f["meta"]}',
        *([f'  {f["server_line"]}'] if f["server_line"] else []),
        "",
        *[f"  {_nice(lab):<22}{val + ' ' + unit if val != 'n/a' else 'not measured'}" for lab, val, unit in f["cells"]],
        f'  {"Sanity":<22}{f["sanity"]} {"pass" if f["sanity_ok"] else "FAILED"}',
        f'  {"Weights":<22}{f["weights"][0]}, {f["weights"][2]}',
    ]
    if f["handle"]:
        lines.append(f'  {"Run by":<22}{f["handle"]}')
    if f["compare"]:
        lines += ["", f'  {f["compare"]}']
    lines += ["", f'  @AktorLab  ·  {f["footer"]}']
    width = max(len(s) for s in lines) + 2
    bar = "+" + "-" * width + "+"
    return "\n".join([bar, *[f"|{s:<{width}}|" for s in lines], bar])
