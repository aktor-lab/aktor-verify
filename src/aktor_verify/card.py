"""receipt.png: Aktor Lab card in the Polar Studio look (brand kit, post design of 14 Dec 2026)
with the low-poly facet ground of aktorlab.com.

Pillow, 4:5, 1080x1350 logical at 2x. Light ground, white tiles with a hairline border, one accent
(Signal Orange). Space Grotesk (display), Inter (body) and JetBrains Mono (labels) are bundled
(SIL OFL 1.1), and so is the faceted A mark. Never shows a clock or frequency field.
"""
from __future__ import annotations

from importlib import resources
from typing import Any

S = 2
W, H = 1080, 1350
# Polar Studio tokens (brand kit BRAND.md; muted ink as in the post design)
GROUND = (244, 244, 246)    # #F4F4F6 canvas
SURFACE = (255, 255, 255)   # #FFFFFF tile
BORDER = (228, 229, 233)    # #E4E5E9 tile border
HAIR = (209, 211, 217)      # #D1D3D9
INK = (10, 10, 12)          # #0A0A0C
INK2 = (74, 77, 85)         # #4A4D55
MUTED = (118, 122, 132)     # #767A84
ACCENT = (255, 77, 0)       # #FF4D00 Signal Orange, the only accent
FAIL = (196, 22, 28)        # not in the brand kit: a failed check must not look like a pass


def _res_path(folder: str, name: str) -> str:
    return str(resources.files("aktor_verify") / folder / name)


class _Fonts:
    def __init__(self) -> None:
        from PIL import ImageFont
        self.IF = ImageFont
        self.cache: dict[Any, Any] = {}

    def grotesk(self, size: float, bold: bool = True):
        """Space Grotesk Bold (numbers, headline) or Medium."""
        k = ("g", int(size), bold)
        if k not in self.cache:
            name = "SpaceGrotesk-Bold.ttf" if bold else "SpaceGrotesk-Medium.ttf"
            self.cache[k] = self.IF.truetype(_res_path("fonts", name), int(size * S))
        return self.cache[k]

    def inter(self, size: float, wght: int = 600):
        k = ("i", int(size), wght)
        if k not in self.cache:
            f = self.IF.truetype(_res_path("fonts", "Inter-var.ttf"), int(size * S))
            try:
                f.set_variation_by_axes([wght])
            except Exception:
                pass
            self.cache[k] = f
        return self.cache[k]

    def mono(self, size: float):
        k = ("m", int(size))
        if k not in self.cache:
            self.cache[k] = self.IF.truetype(_res_path("fonts", "JetBrainsMono-500.ttf"), int(size * S))
        return self.cache[k]


def _i32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def _facet_hash(i: int, j: int, n: int) -> float:
    """The site's hash (aktorlab.com, polar-stage.js) with its 32-bit integer arithmetic."""
    h = _i32(i * 374761393 + j * 668265263 + n * 1442695041)
    h = _i32(_i32(h ^ ((h & 0xFFFFFFFF) >> 13)) * 1274126177)
    return ((h ^ ((h & 0xFFFFFFFF) >> 16)) & 0xFFFFFFFF) / 4294967296


def facet_ground(width: int = W, height: int = H):
    """The low-poly facet background of aktorlab.com (light theme), static: the same grid (cell 132,
    corner jitter 0.68 of a cell, two triangles per cell), plaster tones 235..251 on #F4F4F6, and a
    1 px edge of rgba(10,10,12,0.035), from the top-left corner. The site's moving lamp is not used.
    Drawn at 4x and reduced to the card's 2x."""
    import math
    from PIL import Image, ImageDraw
    cell, pad, k = 132, 160, 4
    cols = math.ceil(width / cell) + 1
    rows = math.ceil((height + pad) / cell) + 1

    def corner(i: int, j: int) -> tuple[float, float]:
        return (i * cell + ((_facet_hash(i, j, 0) - 0.5) * cell * 0.68 if i else 0),
                j * cell + ((_facet_hash(i, j, 1) - 0.5) * cell * 0.68 if j else 0))

    big = Image.new("RGB", (width * k * S // 2, height * k * S // 2), GROUND)
    d = ImageDraw.Draw(big)
    edges = Image.new("L", big.size, 0)
    ed = ImageDraw.Draw(edges)
    sc = k * S / 2  # logical px -> drawing px
    for j in range(rows):
        for i in range(cols):
            a, b, c, e = corner(i, j), corner(i + 1, j), corner(i, j + 1), corner(i + 1, j + 1)
            for tri, n in (((a, b, e), 8), ((a, e, c), 9)):
                v = min(254, 235 + round(16 * _facet_hash(i, j, n)))
                pts = [(x * sc, y * sc) for x, y in tri]
                d.polygon(pts, fill=(v, v, min(255, v + 2)))
                # a shared edge is stroked by both triangles; about 5% ink in the canvas original
                ed.line(pts + [pts[0]], fill=13, width=max(1, round(sc)), joint="curve")
    ink = Image.new("RGB", big.size, (10, 10, 12))
    big.paste(ink, (0, 0), edges)
    return big.resize((width * S, height * S), Image.LANCZOS)


def _p(v: float) -> int:
    return int(round(v * S))


def fmt_tps(v: float | None) -> str:
    if v is None:
        return "n/a"
    return f"{v:,.0f}" if v >= 100 else f"{v:.1f}"


def weights_tile(r: dict[str, Any]) -> tuple[str, str, str]:
    """(word, colour key, small line) for tile 07. verified = "yellow" (the key is old; drawn in the
    accent orange), declared/unknown = grey, mismatch = red. Receipts before schema 1.1 only carry recipe.weights_sha256 (declared)."""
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
    from PIL import Image, ImageDraw, ImageFilter
    F = _Fonts()
    f = card_fields(r)
    im = facet_ground().convert("RGBA")

    def tw(s: str, font) -> float:
        return font.getlength(s) / S

    def T(d, xy, s, font, fill, anchor="ls"):
        d.text((_p(xy[0]), _p(xy[1])), s, font=font, fill=fill, anchor=anchor)

    def track(d, xy, s, font, fill, em):
        """Text with letter spacing (Pillow has none): `em` is in units of the font size."""
        x = xy[0]
        for ch in s:
            T(d, (x, xy[1]), ch, font, fill)
            x += tw(ch, font) + em * font.size / S

    def tracked_w(s: str, font, em: float) -> float:
        return sum(tw(ch, font) for ch in s) + em * font.size / S * len(s)

    def fit_mono(s: str, size: float, width: float):
        while size > 12 and tw(s, F.mono(size)) > width:
            size -= 1
        return F.mono(size)

    m = 56
    gx0, gx1 = m, W - m
    gap = 20
    colw = (gx1 - gx0 - gap) / 2
    cols = [gx0, gx0 + colw + gap]
    hero = (100, 370)
    row_h = 190
    rows = [hero[0] + hero[1] + gap + k * (row_h + gap) for k in range(3)]
    t08 = (rows[2] + row_h + gap, 110)
    pad = 34

    tiles = [(gx0, hero[0], gx1 - gx0, hero[1])]
    for k in range(6):
        tiles.append((cols[k % 2], rows[k // 2], colw, row_h))
    tiles.append((gx0, t08[0], gx1 - gx0, t08[1]))
    # soft shadow under every tile, drawn once
    sh = Image.new("L", (W * S, H * S), 0)
    sd = ImageDraw.Draw(sh)
    for x, y, w, h in tiles:
        sd.rounded_rectangle([_p(x), _p(y + 10), _p(x + w), _p(y + h + 10)], radius=_p(22), fill=22)
    sh = sh.filter(ImageFilter.GaussianBlur(_p(14)))
    im.paste(Image.new("RGBA", im.size, INK + (255,)), (0, 0), sh)
    d = ImageDraw.Draw(im)
    for x, y, w, h in tiles:
        d.rounded_rectangle([_p(x), _p(y), _p(x + w), _p(y + h)], radius=_p(22), fill=SURFACE,
                            outline=BORDER, width=_p(1))

    def tick(x, y, colour):
        d.rectangle([_p(x + pad), _p(y), _p(x + pad + 46), _p(y + 5) - 1], fill=colour)

    # eyebrow: orange square, uppercase mono
    d.rectangle([_p(m), _p(55), _p(m + 18) - 1, _p(73) - 1], fill=ACCENT)
    track(d, (m + 34, 72), "AKTOR-LAB // AKTOR-VERIFY", F.mono(21), INK, 0.1)

    # 01 headline number
    x, y, w, h = tiles[0]
    tick(x, y, ACCENT)
    track(d, (x + pad, y + 56), "01  DECODE, 1 REQUEST", F.mono(19), MUTED, 0.06)
    n = 250
    while n > 80 and tw(f["num"], F.grotesk(n)) + 24 + tw("decode", F.grotesk(n * 0.3)) > w - 2 * pad:
        n -= 6
    base = y + 270
    T(d, (x + pad - 8, base), f["num"], F.grotesk(n), ACCENT)
    xx = x + pad - 8 + tw(f["num"], F.grotesk(n)) + 24
    T(d, (xx, base - n * 0.36), "tok/s", F.grotesk(int(n * 0.3)), INK)
    T(d, (xx, base), "decode", F.grotesk(int(n * 0.3)), INK)
    if f["server_line"]:
        T(d, (x + pad, y + h - 56), f["meta"], fit_mono(f["meta"], 21, w - 2 * pad), INK2)
        T(d, (x + pad, y + h - 28), f["server_line"], fit_mono(f["server_line"], 16, w - 2 * pad), MUTED)
    else:
        T(d, (x + pad, y + h - 36), f["meta"], fit_mono(f["meta"], 21, w - 2 * pad), INK2)

    # 02-05 small numbers
    for k, (lab, val, unit) in enumerate(f["cells"]):
        x, y, w, h = tiles[1 + k]
        tick(x, y, INK)
        track(d, (x + pad, y + 56), f"{k + 2:02d}  {lab}", F.mono(19), MUTED, 0.06)
        vf = F.grotesk(84)
        while tw(val, vf) + tw(unit, F.mono(24)) + 12 > w - 2 * pad and vf.size > 40 * S:
            vf = F.grotesk(vf.size / S - 4)
        T(d, (x + pad, y + 148), val, vf, INK)
        T(d, (x + pad + tw(val, vf) + 10, y + 148), unit, F.mono(24), MUTED)

    # 06 sanity, 07 weights check
    x, y, w, h = tiles[5]
    tick(x, y, ACCENT if f["sanity_ok"] else FAIL)
    track(d, (x + pad, y + 56), "06  SANITY", F.mono(19), MUTED, 0.06)
    T(d, (x + pad, y + 148), f["sanity"], F.grotesk(84), ACCENT if f["sanity_ok"] else FAIL)
    T(d, (x + pad + tw(f["sanity"], F.grotesk(84)) + 10, y + 148), "pass" if f["sanity_ok"] else "FAILED",
      F.mono(24), MUTED if f["sanity_ok"] else FAIL)
    x, y, w, h = tiles[6]
    word, ck, small = f["weights"]
    wcol = {"yellow": ACCENT, "fail": FAIL}.get(ck, MUTED)  # "yellow" is the old key for "verified"
    tick(x, y, wcol if ck != "muted" else INK)
    track(d, (x + pad, y + 56), "07  WEIGHTS", F.mono(19), MUTED, 0.06)
    wf = F.grotesk(76)
    while tw(word, wf) > w - 2 * pad and wf.size > 40 * S:
        wf = F.grotesk(wf.size / S - 4)
    T(d, (x + pad, y + 134), word, wf, wcol)
    T(d, (x + pad, y + 170), small, F.mono(22), MUTED)

    # 08 comparison (or protocol line)
    x, y, w, h = tiles[7]
    tick(x, y, INK)
    if f["compare"]:
        track(d, (x + pad, y + 52), "08  COMPARISON", F.mono(19), MUTED, 0.06)
        line, lab_font = f["compare"], 32
    else:
        track(d, (x + pad, y + 52), "08  PROTOCOL", F.mono(19), MUTED, 0.06)
        line, lab_font = f'AVP-1: greedy, median of 3, cold {f["plab"]} prompt, 8 sanity checks', 28
    cf = F.inter(lab_font, 600)
    while tw(line, cf) > w - 2 * pad and cf.size > 18 * S:
        cf = F.inter(cf.size / S - 1, 600)
    T(d, (x + pad, y + 92), line, cf, INK)

    # footer: the A mark, @AktorLab, receipt line
    lx, ly, ls = gx0, 1252, 56
    logo = Image.open(_res_path("assets", "logo-a.png")).convert("RGBA").resize((_p(ls), _p(ls)), Image.LANCZOS)
    mask = Image.new("L", logo.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, logo.size[0] - 1, logo.size[1] - 1], radius=_p(12), fill=255)
    im.paste(logo, (_p(lx), _p(ly)), mask)
    T(d, (lx + ls + 16, ly + 37), "@AktorLab", F.grotesk(28), INK)
    T(d, (gx1, ly + 36), f["footer"], fit_mono(f["footer"], 20, gx1 - gx0 - 260), INK2, "rs")
    im.convert("RGB").save(path, optimize=True)


def _nice(label: str) -> str:
    import re
    s = label[:1] + label[1:].lower()
    return re.sub(r"(\d+)k\b", r"\1K", s.replace("vram", "VRAM"))


def text_card(r: dict[str, Any]) -> str:
    """Terminal fallback, always printed."""
    f = card_fields(r)
    lines = [
        "  AKTOR-LAB // AKTOR-VERIFY",
        "",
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
