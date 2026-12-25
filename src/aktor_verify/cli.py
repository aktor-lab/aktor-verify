"""aktor-verify command line.

Exit codes: 0 all good · 2 sanity failed · 3 below the recipe's expected range · 1 tool error.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import PROTOCOL, SCHEMA_VERSION, __version__, avp1, client, detect, manifest, receipt, versions
from .sampler import Sampler

EXIT_OK, EXIT_TOOL, EXIT_SANITY, EXIT_SLOW = 0, 1, 2, 3


def err(msg: str) -> None:
    print(f"aktor-verify: {msg}", file=sys.stderr, flush=True)


def safe_model_id(mid: str) -> str:
    """Server model ids are sometimes local paths; keep only the last part then."""
    if mid.startswith(("/", "~", "./", "../")) or re.match(r"^[A-Za-z]:[\\/]", mid) or "/home/" in mid or "/Users/" in mid:
        return re.split(r"[\\/]", mid.rstrip("/\\"))[-1]
    return mid


def clean_handle(h: str | None) -> str | None:
    if not h:
        return None
    h = h.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,40}", h):
        raise SystemExit("aktor-verify: --handle may only use letters, digits, _ . - (max 40)")
    return "@" + h


def article(label: str) -> str:
    first = label.split()[0] if label.split() else label
    if re.fullmatch(r"[A-Z0-9\-]+", first):  # acronym: read letter by letter
        return "an" if first[0] in "AEFHILMNORSX8" else "a"
    return "an" if first[:1].lower() in "aeiou" else "a"


def weights_block(declared: Any, path: str | None) -> dict[str, Any]:
    """Never presents a declared hash as verified: 'verified' only after hashing the file here.
    `declared` is one sha256 or a list of accepted ones (e.g. two packs of the same recipe)."""
    accepted = [declared] if isinstance(declared, str) else list(declared or [])
    accepted = [h.lower() for h in accepted if h]
    b: dict[str, Any] = {"sha256_declared": accepted[0] if accepted else None, "sha256_accepted": accepted,
                         "sha256_measured": None, "size_bytes": None,
                         "status": "declared, not verified" if accepted else "not declared"}
    if not path:
        return b
    import hashlib
    p = Path(path)
    if not p.is_file():
        b["status"] = "file not found, not verified"
        return b
    print(f"  hashing weights ({p.stat().st_size / 2**30:.1f} GiB) ...", file=sys.stderr, flush=True)
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(16 << 20), b""):
            h.update(chunk)
    b["sha256_measured"] = h.hexdigest()
    b["size_bytes"] = p.stat().st_size
    if not accepted:
        b["status"] = "measured, nothing declared to compare"
    elif b["sha256_measured"] in accepted:
        b["status"] = "verified"
        b["sha256_declared"] = b["sha256_measured"]  # the accepted hash that matched
    else:
        b["status"] = "mismatch"
    return b


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="aktor-verify",
        description="Measure a local OpenAI-compatible LLM server with protocol AVP-1 (about 75 s) and "
                    "write receipt.json plus a receipt.png card. Fully local and offline.",
    )
    ap.add_argument("--url", help="server base URL, e.g. http://127.0.0.1:8080/v1 (default: try the usual local ports)")
    ap.add_argument("--model", help="model id on the server (default: the only one served, else the one matching manifest model_id or model_aliases)")
    ap.add_argument("--recipe", help="path to the recipe's aktor.json manifest")
    ap.add_argument("--handle", help="your handle for the card, e.g. @you (optional)")
    ap.add_argument("--hardware", help="hardware label when it can't be detected (e.g. remote server)")
    ap.add_argument("--thinking", choices=["on", "off"], help="send chat_template_kwargs.enable_thinking (default: manifest, else server default)")
    ap.add_argument("--weights", metavar="PATH",
                    help="path to the weights file the server loaded (e.g. ./models/x.basalt or <model folder>/model.fitq); "
                         "it is hashed after the run and only then the card says 'verified'")
    ap.add_argument("--gpu", help="GPU index(es) that serve the model, e.g. 0 or 0,1 (default: found from the server process)")
    ap.add_argument("--engine-version", help="engine version/commit actually running, when the server doesn't report it")
    ap.add_argument("--out", default=".", help="folder for the receipt folder (default: current folder)")
    ap.add_argument("--no-card", action="store_true", help="skip receipt.png")
    ap.add_argument("--yes", "-y", action="store_true", help="don't ask before starting")
    ap.add_argument("--check", metavar="RECEIPT_JSON", help="verify the SHA-256 seal and any looped declaration, then exit")
    ap.add_argument("--version", action="version", version=f"aktor-verify {__version__} ({PROTOCOL})")
    return ap


def render_main(argv: list[str]) -> int:
    """aktor-verify render <receipt.json> [--out PNG]: redraw the card from a sealed receipt."""
    ap = argparse.ArgumentParser(prog="aktor-verify render",
                                 description="Redraw receipt.png from an existing receipt.json. No server, no measuring.")
    ap.add_argument("receipt", help="path to receipt.json")
    ap.add_argument("--out", help="PNG path (default: receipt.png next to the receipt)")
    a = ap.parse_args(argv)
    src = Path(a.receipt)
    try:
        r, rid = receipt.read_checked(src)
    except (OSError, receipt.ReceiptError) as e:
        err(f"can't read receipt: {e}")
        return EXIT_TOOL
    if r is None:
        err(f"receipt {rid}: invalid seal, refusing to draw a card for a modified receipt")
        return EXIT_TOOL
    out = Path(a.out) if a.out else src.with_name("receipt.png")
    tmp = out.with_name(f".{out.name}.tmp.png")
    try:
        from .card import render
        render(r, str(tmp))
        os.replace(tmp, out)
    except Exception as e:  # noqa: BLE001
        err(f"card not drawn ({type(e).__name__}: {e})")
        return EXIT_TOOL
    print(f"card:    {out}  (receipt {rid})")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["render"]:
        return render_main(argv[1:])
    a = build_parser().parse_args(argv)
    try:
        return _main(a)
    except KeyboardInterrupt:
        err("stopped")
        return EXIT_TOOL
    except (client.ServerError, manifest.ManifestError, receipt.ReceiptError) as e:
        err(str(e))
        return EXIT_TOOL
    except OSError as e:
        err(f"server or file error: {e}")
        return EXIT_TOOL


def _main(a: argparse.Namespace) -> int:
    if a.check:
        checked, rid = receipt.read_checked(a.check)
        ok = checked is not None
        print(f"receipt {rid}: {'OK, hash matches' if ok else 'MODIFIED, invalid seal'}")
        return EXIT_OK if ok else EXIT_TOOL

    warnings: list[str] = []

    def warn(msg: str) -> None:
        """Every warning goes to the terminal and into receipt.warnings."""
        warnings.append(msg)
        err(f"warning: {msg}")

    def say(msg: str) -> None:
        print(f"  {msg}", file=sys.stderr, flush=True)

    man = manifest.load(a.recipe) if a.recipe else None
    if man and not manifest.version_ok(man.get("tool_version")):
        warn(f'recipe asks for tool version {man["tool_version"]}, this is {__version__}')

    base = client.normalize_base(a.url) if a.url else client.autodetect()
    if not base:
        err("no server found on the usual local ports (8080, 8000, 30000, 1234, 11434, 10240, 5000, 8001); pass --url")
        return EXIT_TOOL
    client.wait_loaded(base, None, emit=say)
    served = client.list_models(base, timeout=10)
    if a.model:
        model, matched = client.resolve_model(served, [a.model])
        if not matched:
            model = a.model
            warn(f"--model {a.model!r} is not in the served list {served}, sending it anyway")
    else:
        # model_id is optional; it and model_aliases are only hints for a server that serves several models
        wanted = [w for w in [(man or {}).get("model_id")] + list((man or {}).get("model_aliases") or []) if w]
        model, matched = client.resolve_model(served, wanted)
        if not matched and len(served) > 1:
            if wanted:
                err(f"the server lists {len(served)} models {served} and none matches the manifest's model_id or "
                    f"model_aliases {wanted}; pass --model <id> with the one to measure")
                return EXIT_TOOL
            warn(f"the server lists {len(served)} models, using the first one {model!r}; pass --model to choose")
    if not model:
        err("server lists no models; pass --model")
        return EXIT_TOOL
    n_ctx = client.model_info(base, model).get("n_ctx")
    local = client.is_local(base)
    port = urlparse(base).port or (443 if base.startswith("https") else 80)
    try:
        hw = detect.detect(local=local, label=a.hardware, gpu_override=a.gpu, port=port if local else None)
    except ValueError as e:
        err(str(e))
        return EXIT_TOOL
    sel = hw.get("gpu_selection") or {}
    if sel.get("method", "").startswith("all GPUs") and sel.get("gpus_on_host", 0) > 1:
        warn("could not tell which GPU serves the model, sampling all of them; pass --gpu")
    if man:
        man = manifest.apply_variant(man, hw)

    reported, reported_src = (a.engine_version, "--engine-version") if a.engine_version else client.engine_version(base, model)

    thinking = a.thinking or (man or {}).get("thinking") or "server default"
    extra: dict[str, Any] = dict((man or {}).get("request") or {})
    if a.thinking:
        extra.setdefault("chat_template_kwargs", {})["enable_thinking"] = a.thinking == "on"

    print(f"aktor-verify {__version__} · {PROTOCOL} · {safe_model_id(model)} · {hw['display']}", file=sys.stderr)
    if not a.yes and sys.stdin.isatty():
        ans = input("Run the 75 s test now? It sends about 20 requests to the server. [y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            return EXIT_TOOL

    with Sampler(hw["kind"] if local else "none", indices=sel.get("indices")) as smp:
        run = avp1.run(base, model, extra=extra or None, thinking=thinking, n_ctx=n_ctx, emit=say)
    sampled = smp.summary()
    for w in run["warnings"]:
        warn(w)

    res = {
        "decode_code_tok_s": run["decode"]["code"]["median_tok_s"],
        "decode_prose_tok_s": run["decode"]["prose"]["median_tok_s"],
        "decode_runs": run["decode"],
        "prefill_8k": run["prefill"],
        "peak_memory_gib": sampled["peak_memory_gib"],
        "peak_memory_kind": sampled["memory_kind"],
        "power": sampled["power"],
        "token_counts": run["token_counts"],
        "requests": run["requests"],
    }

    nonstd = list(run["non_standard_reasons"])
    if run["token_counts"] == "estimated":
        nonstd.append("server did not report token usage, counts estimated from text length")

    comparison = None
    ref = manifest.match_entry((man or {}).get("reference"), hw)
    if ref and ref.get("decode_tok_s"):
        pct = round(100 * res["decode_code_tok_s"] / float(ref["decode_tok_s"]))
        label = ref.get("label") or ref["match"]
        comparison = {"reference_label": label, "reference_decode_tok_s": ref["decode_tok_s"], "pct": pct,
                      "line": f"{pct}% of Aktor Lab's reference on {article(label)} {label}"}

    expected = {"status": "not set"}
    exp = manifest.match_entry((man or {}).get("expected"), hw)
    if exp:
        expected = {"match": exp["match"], "status": "ok"}
        for key, val in (("decode_tok_s_min", res["decode_code_tok_s"]),
                         ("decode_prose_tok_s_min", res["decode_prose_tok_s"]),
                         ("prefill_tok_s_min", run["prefill"].get("prefill_tok_s"))):
            if key in exp:
                expected[key] = exp[key]
                if val is None or val < float(exp[key]):
                    expected["status"] = "below"

    sanity_ok = run["sanity"]["passed"] == run["sanity"]["total"]
    code = EXIT_SANITY if not sanity_ok else EXIT_SLOW if expected["status"] == "below" else EXIT_OK

    weights = weights_block((man or {}).get("weights_sha256"), a.weights)
    if weights["status"] == "mismatch":
        nonstd.append("weights file matches none of the recipe's declared sha256 values")
        warn("weights file matches none of the recipe's declared sha256 values")

    deviations: list[dict[str, Any]] = []
    recipe = None
    engine_note = None  # not a warning: printed once on stdout when the engine can't be checked
    if man:
        recipe = {k: man.get(k) for k in ("recipe", "recipe_commit", "model", "model_aliases", "quant")}
        if "looped" in man:
            recipe["looped"] = man["looped"]
        eng = dict(man.get("engine") or {})
        declared = eng.pop("version", None)
        check = versions.compare(declared, reported)
        recipe["engine"] = {**eng, "version": declared, "declared_version": declared,
                            "reported_version": reported, "reported_source": reported_src,
                            "version_check": check}
        recipe["manifest_sha256"] = man["_sha256"]
        recipe["variant"] = man.get("_variant")
        if check == versions.DIFFERS:
            deviations.append({"field": "engine.version", "declared": declared, "reported": reported,
                               "source": reported_src})
            warn(f"engine version differs: recipe declares {declared!r}, server/flag reports {reported!r}")
        elif check == versions.NOT_COMPARABLE:
            engine_note = versions.hint(str(declared), reported, reported_src)

    r: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "aktor-verify", "version": __version__},
        "protocol": PROTOCOL,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "label": "Self-reported",
        "handle": clean_handle(a.handle),
        "hardware": hw,
        "server": {"api": "openai-compatible", "local": local, "model_id": safe_model_id(model),
                   "engine_reported_version": reported},
        "recipe": recipe,
        "weights": weights,
        "settings": {"temperature": 0.0, "seed": 42, "thinking": thinking,
                     "decode_max_tokens": run["decode_max_tokens"], "decode_reps": avp1.REPS,
                     "decode_discarded_per_workload": avp1.DISCARD, "prefill_warmup": True,
                     "prefill_target_tokens": avp1.PREFILL_TARGET, "sanity_max_tokens": run["sanity"]["max_tokens"],
                     "request_extra_keys": sorted(extra)},
        "results": res,
        "sanity": run["sanity"],
        "comparison": comparison,
        "expected": expected,
        "non_standard": bool(nonstd),
        "non_standard_reasons": nonstd,
        "deviations": deviations,
        "warnings": warnings,
        "exit_code": code,
        "submission": None,
    }
    receipt.seal(r)

    # draw the card first; if it fails, the warning goes into the receipt before it is written
    tmp_png = None
    if not a.no_card:
        import tempfile
        fd, tmp_png = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            from .card import render
            render(r, tmp_png)
        except Exception as e:  # the run never fails because of the picture
            os.unlink(tmp_png)
            tmp_png = None
            warn(f"card not drawn ({type(e).__name__}: {e}); receipt.json is complete")
            r.pop("integrity", None)
            receipt.seal(r)
    rid = r["integrity"]["receipt_id"]
    out_dir = Path(a.out) / f"aktor-receipt-{r['timestamp_utc'][:10]}-{rid}"
    out_dir.mkdir(parents=True, exist_ok=True)
    receipt.write(r, out_dir / "receipt.json")

    from .card import text_card
    if engine_note:
        print(engine_note)
    print(text_card(r))
    if tmp_png:
        import shutil
        shutil.move(tmp_png, out_dir / "receipt.png")
        print(f"card:    {out_dir / 'receipt.png'}")
    print(f"receipt: {out_dir / 'receipt.json'}")
    if code == EXIT_SANITY:
        failed = [c["id"] for c in run["sanity"]["checks"] if not c["pass"]]
        err(f"sanity failed: {', '.join(failed)} (exit 2)")
    elif code == EXIT_SLOW:
        err(f"below the recipe's expected range for {expected['match']} (exit 3)")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
