"""Stdlib unittest suite. Run: python -m unittest discover -s tests -v"""
from __future__ import annotations

import io
import json
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stub_server  # noqa: E402

from aktor_verify import __version__, card, cli, manifest, receipt, sampler, sanity, versions  # noqa: E402

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "Qwen4-Basalt-NVFP4.aktor.json"


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def run_cli(args: list[str]) -> tuple[int, str, str]:
    out, errb = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(errb):
        code = cli.main(args)
    return code, out.getvalue(), errb.getvalue()


class Unit(unittest.TestCase):
    def test_hash_roundtrip_and_tamper(self):
        d = receipt.seal({"a": 1, "results": {"x": 2.5}})
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "r.json"
            receipt.write(d, p)
            self.assertEqual(receipt.check(p), (True, d["integrity"]["receipt_id"]))
            d2 = json.loads(p.read_text())
            d2["results"]["x"] = 9.9
            p.write_text(json.dumps(d2))
            self.assertFalse(receipt.check(p)[0])

    def test_sanity_judge(self):
        chk = sanity.CHECKS[0]
        self.assertTrue(sanity.judge(chk, {"text": " **391.** ", "finish_reason": "stop"})["pass"])
        self.assertFalse(sanity.judge(chk, {"text": "", "finish_reason": "length"})["pass"])
        js = sanity.CHECKS[2]
        self.assertTrue(sanity.judge(js, {"text": '```json\n{"n": 42, "ok": true}\n```', "finish_reason": "stop"})["pass"])
        stop = sanity.CHECKS[4]
        self.assertFalse(sanity.judge(stop, {"text": "done", "finish_reason": "length"})["pass"])

    def test_version_spec(self):
        self.assertTrue(manifest.version_ok(">=0.1,<0.2", "0.1.0"))
        self.assertFalse(manifest.version_ok(">=0.2", "0.1.0"))
        self.assertEqual(__version__, "0.1.7")
        self.assertTrue(manifest.version_ok(">=0.1.5,<0.2", __version__))
        for f in sorted(EXAMPLE.parent.glob("*.aktor.json")):
            self.assertTrue(manifest.version_ok(json.loads(f.read_text())["tool_version"]), f.name)

    def test_example_receipt_seal_and_card(self):
        """The real receipt in examples/ (behind docs/sample-card.png) keeps its seal and draws a card."""
        from PIL import Image
        f = next(EXAMPLE.parent.glob("receipt-*.json"))
        r = json.loads(f.read_text())
        self.assertTrue(receipt.check(f)[0])
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "card.png"
            card.render(r, str(out))
            with Image.open(out) as image:
                self.assertEqual(image.size, (card.W * card.S, card.H * card.S))

    def test_facet_ground_matches_site(self):
        """The card ground is the aktorlab.com facet grid: hash values computed with the site's JS
        (node, polar-stage.js hash) and the card's pixels stay in the site's tone range."""
        for (i, j, n), want in {(0, 0, 0): 0.0, (1, 1, 0): 0.663851173594594, (3, 5, 8): 0.9612236032262444,
                                (7, 11, 9): 0.8326396320480853, (9, 12, 1): 0.38109954120591283}.items():
            self.assertAlmostEqual(card._facet_hash(i, j, n), want, places=12)
        g = card.facet_ground(270, 340)
        self.assertEqual(g.size, (270 * card.S, 340 * card.S))
        lo, hi = g.convert("L").getextrema()
        self.assertGreaterEqual(lo, 215)  # plaster tones 235+, minus the 5% edge ink
        self.assertLessEqual(hi, 255)

    def test_engine_version_check_outcomes(self):
        full = "d3ddafb4cd75557d9fc17e2e5bcd7a6ae67aae3c"
        cases = [
            ("cea5baa9", "basalt 0.6.2", "not_comparable"),          # the 0.1.5 false deviation
            ("d3ddafb4 (Unified RC2, sm_120)", full, "match"),
            ("d3ddafb4 (Unified RC2, sm_120)", "6278d542", "differs"),
            ("d3ddafb4", "6278d542b1e0", "differs"),
            ("v0.11.0", "0.11.0", "match"),
            ("0.11", "vllm 0.11.0", "match"),
            ("0.11.0", "0.12.1", "differs"),
            ("0.11.0", full, "not_comparable"),                      # release declared, server gives a commit
            ("0.6.2 (cea5baa9)", "basalt 0.6.2", "match"),            # both named: the release decides
            ("cea5baa9", "build 20261205", "not_comparable"),        # a date is not a commit
            ("cea5baa9", None, "not_comparable"),
            (None, "basalt 0.6.2", None),
            ("nightly", "nightly-build", "match"),
            ("nightly", "stable", "differs"),
        ]
        for declared, reported, want in cases:
            self.assertEqual(versions.compare(declared, reported), want, (declared, reported))

    def test_engine_hint_names_the_flag(self):
        line = versions.hint("cea5baa9", "basalt 0.6.2", "/props")
        self.assertIn("not a commit", line)
        self.assertIn("--engine-version cea5baa9", line)
        self.assertIn("--engine-version d3ddafb4", versions.hint("d3ddafb4 (Unified RC2, sm_120)", "basalt 0.6.2", "/props"))
        self.assertIn("--engine-version 0.11.0", versions.hint("0.11.0", "6278d542b1e0", "/version"))
        self.assertIn("does not report", versions.hint("cea5baa9", None, None))

    def test_model_id_privacy(self):
        self.assertEqual(cli.safe_model_id("/home/someone/models/Qwen4-35B"), "Qwen4-35B")
        self.assertEqual(cli.safe_model_id("Qwen/Qwen4-35B-A3B"), "Qwen/Qwen4-35B-A3B")

    def test_article(self):
        self.assertEqual(cli.article("RTX 5090"), "an")
        self.assertEqual(cli.article("DGX Spark"), "a")
        self.assertEqual(cli.article("M5 Ultra"), "an")

    def test_resolve_model_aliases(self):
        from aktor_verify.client import resolve_model
        self.assertEqual(resolve_model(["a", "Qwen4-35B-A3B"], ["RadixArk--X", "qwen4-35b-a3b"]), ("Qwen4-35B-A3B", True))
        self.assertEqual(resolve_model(["only-one"], ["nope"]), ("only-one", True))
        self.assertEqual(resolve_model(["a", "b"], ["c"]), ("a", False))

    def test_gpu_selection(self):
        from aktor_verify import gpus
        host = [{"index": 0, "uuid": "GPU-aaa", "bus_id": "00000000:01:00.0", "name": "RTX 5060 Ti", "vram_mib": 16311, "driver": "1"},
                {"index": 1, "uuid": "GPU-bbb", "bus_id": "00000000:02:00.0", "name": "RTX 5060 Ti", "vram_mib": 16311, "driver": "1"}]
        self.assertEqual(gpus.select(host, override="1", port=None), ([1], "--gpu"))
        self.assertEqual(gpus._cvd_to_indices("1", host), [1])
        self.assertEqual(gpus._cvd_to_indices("GPU-aaa", host), [0])
        with self.assertRaises(ValueError):
            gpus.select(host, override="5", port=None)
        import os
        old = os.environ.get("CUDA_VISIBLE_DEVICES")
        os.environ["CUDA_VISIBLE_DEVICES"] = "0"
        try:
            idx, how = gpus.select(host, override=None, port=None)
        finally:
            if old is None:
                del os.environ["CUDA_VISIBLE_DEVICES"]
            else:
                os.environ["CUDA_VISIBLE_DEVICES"] = old
        self.assertEqual(idx, [0])
        self.assertIn("CUDA_VISIBLE_DEVICES", how)

    def test_weights_tile_states(self):
        from aktor_verify.card import weights_tile
        h = "40f7b2c0" + "0" * 56
        self.assertEqual(weights_tile({"weights": {"status": "verified", "sha256_declared": h, "sha256_measured": h}}),
                         ("verified", "yellow", "sha256 40f7b2c0"))
        self.assertEqual(weights_tile({"weights": {"status": "declared, not verified", "sha256_declared": h}}),
                         ("declared", "muted", "sha256 40f7b2c0"))
        self.assertEqual(weights_tile({"recipe": {"weights_sha256": h}}), ("declared", "muted", "sha256 40f7b2c0"))
        self.assertEqual(weights_tile({"weights": {"status": "not declared"}}), ("unknown", "muted", "no sha256"))
        self.assertEqual(weights_tile({}), ("unknown", "muted", "no sha256"))
        self.assertEqual(weights_tile({"weights": {"status": "mismatch", "sha256_declared": h, "sha256_measured": "ab" * 32}})[:2],
                         ("mismatch", "fail"))

    def test_variant(self):
        m = manifest.load(EXAMPLE)
        hw = {"detected": True, "display": "DGX Spark (GB10)", "gpus": [{"name": "NVIDIA GB10"}]}
        self.assertTrue(manifest.apply_variant(m, hw)["engine"]["version"].startswith("cea5baa9"))


class Integration(unittest.TestCase):
    """Full AVP-1 runs against the stub server (fast settings)."""

    def _run(self, stub_args: list[str], extra: list[str] | None = None, recipe: Path | None = EXAMPLE):
        port = free_port()
        srv = stub_server.start(["--port", str(port), "--decode-tps", "4000", "--prefill-tps", "400000", *stub_args])
        try:
            with tempfile.TemporaryDirectory() as t:
                args = ["--url", f"http://127.0.0.1:{port}", "--yes", "--out", t, "--hardware", "Stub GPU 32 GB"]
                if recipe:
                    args += ["--recipe", str(recipe)]
                code, out, errs = run_cli(args + (extra or []))
                found = list(Path(t).glob("aktor-receipt-*/receipt.json"))
                r = json.loads(found[0].read_text()) if found else None
                png = found[0].with_name("receipt.png").exists() if found else False
                ok = receipt.check(found[0])[0] if found else False
                return code, r, png, ok, out, errs
        finally:
            srv.shutdown()
            srv.server_close()

    def test_happy_path(self):
        code, r, png, ok, out, _ = self._run([], ["--handle", "tester"])
        self.assertEqual(code, 0)
        self.assertTrue(png and ok)
        self.assertEqual(r["sanity"]["passed"], 8)
        self.assertEqual(r["results"]["token_counts"], "server")
        self.assertAlmostEqual(r["results"]["prefill_8k"]["prompt_tokens"], 8192, delta=8192 * 0.03)
        self.assertEqual(r["handle"], "@tester")
        self.assertNotIn("looped", r["recipe"])
        self.assertIn("tok/s decode", out)
        blob = json.dumps(r)
        for bad in ("127.0.0.1", "clock", "Users/"):
            self.assertNotIn(bad, blob)

    def test_looped_variant_is_sealed(self):
        loop = {"physical_layers": 8, "loop_layers": 2, "loop_count": 3, "effective_layers": 12}
        m = {"recipe": "test", "model": "Hy4.1-Flash", "variants": [{"match": "Stub GPU", "looped": loop}]}
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "aktor.json"
            p.write_text(json.dumps(m))
            code, r, png, ok, *_ = self._run(["--model", "stub/Hy4.1-Flash"], recipe=p)
        self.assertEqual(code, 0)
        self.assertTrue(png and ok)
        self.assertEqual(r["recipe"]["looped"], loop)
        self.assertNotIn("looped", r["settings"]["request_extra_keys"])

    def test_sanity_fail_exit_2(self):
        code, r, *_ = self._run(["--wrong"])
        self.assertEqual(code, 2)
        self.assertEqual(r["sanity"]["passed"], 7)

    def test_below_expected_exit_3(self):
        m = json.loads(EXAMPLE.read_text())
        m["expected"] = [{"match": "Stub GPU", "decode_tok_s_min": 10 ** 6}]
        m["reference"] = [{"match": "Stub GPU", "label": "RTX 5090", "decode_tok_s": 1000}]
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "aktor.json"
            p.write_text(json.dumps(m))
            code, r, *_ = self._run([], recipe=p)
        self.assertEqual(code, 3)
        self.assertIn("of Aktor Lab's reference on an RTX 5090", r["comparison"]["line"])

    def test_prose_floor_alone_gives_exit_3(self):
        m = json.loads(EXAMPLE.read_text())
        m["expected"] = [{"match": "Stub GPU", "decode_tok_s_min": 1, "decode_prose_tok_s_min": 10 ** 6,
                          "prefill_tok_s_min": 1}]
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "aktor.json"
            p.write_text(json.dumps(m))
            code, r, *_ = self._run([], recipe=p)
        self.assertEqual(code, 3)
        self.assertEqual(r["expected"]["decode_prose_tok_s_min"], 10 ** 6)

    def test_gb10_power_is_marked_partial(self):
        s = sampler.Sampler("dgx_spark")
        s.power_w = [38.0, 40.2]
        self.assertTrue(s.summary()["power"]["partial"])
        self.assertIn("not full system power", s.summary()["power"]["scope"])
        n = sampler.Sampler("nvidia")
        n.power_w = [400.0]
        self.assertFalse(n.summary()["power"]["partial"])
        self.assertEqual(sampler.Sampler("dgx_spark").summary()["power"], "not measured")

    def test_shipped_references_pass_their_own_floors(self):
        for f in sorted(EXAMPLE.parent.glob("*.aktor.json")):
            m = manifest.load(f)
            refs = {e["match"]: e for e in m.get("reference") or []}
            for e in m.get("expected") or []:
                ref = refs[e["match"]]
                for floor, val in (("decode_tok_s_min", "decode_tok_s"), ("decode_prose_tok_s_min", "decode_prose_tok_s"),
                                   ("prefill_tok_s_min", "prefill_tok_s")):
                    self.assertLessEqual(e[floor], 0.8 * ref[val] + 1e-9, f"{f.name} {e['match']} {floor}")
                    self.assertGreater(e[floor], 0.79 * ref[val], f"{f.name} {e['match']} {floor}")

    def test_prefill_prompt_has_exact_fixed_count(self):
        code, r, *_ = self._run(["--word-tokens"])
        self.assertEqual(code, 0)
        pre = r["results"]["prefill_8k"]
        self.assertEqual(pre["prompt_tokens"], 8192)
        self.assertEqual(pre["prompt_tokens_runs"], [8192, 8192])
        self.assertEqual(pre["sized_prompt_tokens"], 8192)
        timed = [q for q in r["results"]["requests"] if q["step"] in ("prefill_warmup", "prefill")]
        self.assertEqual({q["prompt_tokens"] for q in timed}, {8192})
        self.assertLessEqual(pre["sizing_probes"], 6)
        self.assertNotIn("varied", " ".join(r["warnings"]))

    def test_prefill_count_never_above_target_with_coarse_tokenizer(self):
        code, r, *_ = self._run(["--cpt", "4.7"])
        pre = r["results"]["prefill_8k"]
        self.assertLessEqual(max(pre["prompt_tokens_runs"]), 8192)
        self.assertEqual(len(set(pre["prompt_tokens_runs"])), 1)
        self.assertGreater(pre["prompt_tokens"], 8192 * 0.98)

    def test_nonce_is_digits_and_unique(self):
        from aktor_verify import avp1
        a, b = avp1.new_nonce(), avp1.new_nonce()
        self.assertTrue(a.isdigit() and len(a) == 16 and a != b)
        self.assertNotEqual(avp1.padded_prompt(10, 3, a), avp1.padded_prompt(10, 3, b))
        self.assertEqual(len(avp1.padded_prompt(10, 3, a)), len(avp1.padded_prompt(10, 3, b)))

    def test_card_apple_label_and_engine_deviation(self):
        code, r, *_ = self._run([], extra=["--engine-version", "de73ebe5"])
        f = card.card_fields(r)
        self.assertIn("ENGINE DIFFERS FROM RECIPE", f["footer"])
        self.assertIn("de73ebe5", f["meta"])
        r["hardware"]["kind"] = "nvidia"
        self.assertEqual(card.card_fields(r)["cells"][3][0], "PEAK VRAM")
        r["hardware"]["kind"] = "apple"
        self.assertEqual(card.card_fields(r)["cells"][3][0], "PEAK UNIFIED MEMORY")
        r["hardware"]["kind"] = "dgx_spark"
        self.assertEqual(card.card_fields(r)["cells"][3][0], "PEAK SYSTEM MEMORY")
        code, r, *_ = self._run([])
        self.assertNotIn("ENGINE DIFFERS", card.card_fields(r)["footer"])

    def test_no_usage_marks_estimated(self):
        code, r, png, ok, *_ = self._run(["--no-usage"], recipe=None)
        self.assertEqual(code, 0)
        self.assertEqual(r["results"]["token_counts"], "estimated")
        self.assertTrue(r["non_standard"])

    def test_reasoning_tokens_zero_and_counted(self):
        from aktor_verify.client import reasoning_tokens
        self.assertEqual(reasoning_tokens({"completion_tokens_details": {"reasoning_tokens": 0}}), 0)
        self.assertEqual(reasoning_tokens({"output_tokens_details": {"reasoning_tokens": 7}}), 7)
        self.assertEqual(reasoning_tokens({"reasoning_tokens": 3}), 3)
        self.assertIsNone(reasoning_tokens({"completion_tokens": 5}))
        code, r, *_ = self._run(["--report-reasoning"])
        self.assertEqual(code, 0)
        self.assertEqual({x["reasoning_tokens"] for x in r["results"]["requests"]}, {0})
        code, r, *_ = self._run(["--report-reasoning", "--think"])
        self.assertTrue(all((x["reasoning_tokens"] or 0) > 0 for x in r["results"]["requests"] if x["step"] == "decode"))

    def test_copy_string_is_plain_words(self):
        chk = next(c for c in sanity.CHECKS if c["id"] == "copy_string")
        self.assertNotRegex(chk["prompt"], r"[0-9]")
        self.assertTrue(sanity.judge(chk, {"text": "The quiet orange boat crossed the lake at noon.", "finish_reason": "stop"})["pass"])
        self.assertFalse(sanity.judge(chk, {"text": "the quiet orange boat crossed the lake at noon", "finish_reason": "stop"})["pass"])

    def test_thinking_model(self):
        code, r, *_ = self._run(["--think"])
        self.assertEqual(code, 0)
        self.assertEqual(r["sanity"]["passed"], 8)

    def test_short_context_prefill_fails_cleanly(self):
        code, r, png, ok, *_ = self._run(["--ctx", "4096"])
        self.assertEqual(code, 0)
        self.assertIn("error", r["results"]["prefill_8k"])
        self.assertTrue(r["non_standard"] and png)

    def test_prompt_sizing_grows_prompt_when_tokenizer_is_denser(self):
        # 0.1.0 bug: first probe came back short and the prompt shrank instead of growing
        code, r, *_ = self._run(["--cpt", "4.34"])
        self.assertEqual(code, 0)
        self.assertAlmostEqual(r["results"]["prefill_8k"]["prompt_tokens"], 8192, delta=8192 * 0.02)
        self.assertFalse(r["non_standard"], r["non_standard_reasons"])

    def test_server_context_limit_is_not_non_standard(self):
        code, r, png, *_ = self._run(["--ctx", "8000", "--report-ctx", "--loading-for", "1.5"])
        pre = r["results"]["prefill_8k"]
        self.assertEqual(code, 0)
        self.assertEqual(pre["server_n_ctx"], 8000)
        self.assertLessEqual(pre["prompt_tokens"], 8000 - 8)
        self.assertGreater(pre["prompt_tokens"], 7400)
        self.assertFalse(r["non_standard"], r["non_standard_reasons"])
        from aktor_verify.card import card_fields
        self.assertEqual(card_fields(r)["cells"][0][0], "PREFILL, 7K")

    def test_weights_declared_vs_verified(self):
        code, r, *_ = self._run([])
        self.assertEqual(r["weights"]["status"], "declared, not verified")
        self.assertNotIn("weights_sha256", r["recipe"])
        with tempfile.TemporaryDirectory() as t:
            w = Path(t) / "w.bin"
            w.write_bytes(b"x" * 1000)
            code, r, *_ = self._run([], ["--weights", str(w)])
        self.assertEqual(r["weights"]["status"], "mismatch")
        self.assertTrue(r["non_standard"])
        self.assertNotIn(t, json.dumps(r))

    def test_weights_list_of_accepted_hashes(self):
        import hashlib
        with tempfile.TemporaryDirectory() as t:
            w = Path(t) / "w.bin"
            w.write_bytes(b"y" * 1000)
            good = hashlib.sha256(b"y" * 1000).hexdigest()
            m = json.loads(EXAMPLE.read_text())
            m["weights_sha256"] = ["0" * 64, good]
            p = Path(t) / "aktor.json"
            p.write_text(json.dumps(m))
            code, r, *_ = self._run([], ["--weights", str(w)], recipe=p)
            self.assertEqual(code, 0)
            self.assertEqual(r["weights"]["status"], "verified")
            self.assertEqual(r["weights"]["sha256_declared"], good)
            self.assertEqual(r["weights"]["sha256_accepted"], ["0" * 64, good])
            self.assertFalse(r["non_standard"], r["non_standard_reasons"])
            m["weights_sha256"] = ["nothex"]
            p.write_text(json.dumps(m))
            with self.assertRaises(manifest.ManifestError):
                manifest.load(p)

    def test_model_id_optional_and_aliases_pick_among_several(self):
        m = json.loads(EXAMPLE.read_text())
        m.pop("model_id", None)
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "aktor.json"
            m["model_aliases"] = ["Qwen4-Stub-other", "stub/qwen4-stub"]
            p.write_text(json.dumps(m))
            code, r, *_ = self._run(["--also", "some/other-model"], recipe=p)
            self.assertEqual(code, 0)
            self.assertEqual(r["server"]["model_id"], "stub/Qwen4-Stub")
            self.assertEqual(r["warnings"], [])
            m["model_aliases"] = ["nothing-served"]
            p.write_text(json.dumps(m))
            code, r, *_ = self._run(["--also", "some/other-model"], recipe=p)
            self.assertEqual(code, 1)
            self.assertIsNone(r)
            code, r, *_ = self._run([], recipe=p)   # one served model: used, no warning
            self.assertEqual(code, 0)
            self.assertEqual(r["warnings"], [])

    def test_alias_match_is_silent(self):
        code, r, *_ = self._run(["--model", "qwen4-35b-a3b"])
        self.assertEqual(code, 0)
        self.assertEqual(r["server"]["model_id"], "qwen4-35b-a3b")
        self.assertEqual(r["warnings"], [])
        self.assertEqual(r["schema_version"], "1.2")
        steps = [(x["step"], x.get("workload")) for x in r["results"]["requests"]]
        self.assertIn(("decode_discarded", "code"), steps)
        self.assertIn(("decode_discarded", "prose"), steps)
        self.assertEqual(sum(s == "decode" for s, _ in steps), 6)
        names = [s for s, _ in steps]
        self.assertLess(names.index("prefill_warmup"), names.index("prefill"))
        self.assertGreater(names.index("prefill_warmup"), max(i for i, s in enumerate(names) if s == "prefill_sizing"))
        self.assertEqual(r["settings"]["decode_max_tokens"], 256)

    def test_engine_version_reported_and_deviation(self):
        code, r, *_ = self._run(["--report-version", "6278d542"])
        eng = r["recipe"]["engine"]
        self.assertEqual(code, 0)
        self.assertEqual(eng["declared_version"], "d3ddafb4")
        self.assertEqual((eng["reported_version"], eng["reported_source"]), ("6278d542", "/version"))
        self.assertEqual(r["deviations"][0]["field"], "engine.version")
        self.assertEqual(eng["version_check"], "differs")
        self.assertFalse(r["non_standard"])
        self.assertTrue(any("engine version differs" in w for w in r["warnings"]))

    def test_engine_version_flag_and_match(self):
        code, r, *_ = self._run([], ["--engine-version", "d3ddafb4cd75557d9fc17e2e5bcd7a6ae67aae3c"])
        eng = r["recipe"]["engine"]
        self.assertEqual(eng["reported_source"], "--engine-version")
        self.assertEqual(eng["version_check"], "match")
        self.assertEqual(r["deviations"], [])

    def test_engine_version_unknown_is_null(self):
        code, r, png, ok, out, _ = self._run([])
        self.assertIsNone(r["recipe"]["engine"]["reported_version"])
        self.assertEqual(r["recipe"]["engine"]["version_check"], "not_comparable")
        self.assertEqual(r["deviations"], [])
        self.assertEqual(r["warnings"], [])
        self.assertIn("does not report its version", out)
        self.assertIsNone(card.card_fields(r)["server_line"])

    def _commit_manifest(self, t: str, version: str) -> Path:
        m = json.loads(EXAMPLE.read_text())
        m["engine"]["version"] = version
        p = Path(t) / "aktor.json"
        p.write_text(json.dumps(m))
        return p

    def test_engine_commit_against_release_is_not_comparable(self):
        with tempfile.TemporaryDirectory() as t:
            p = self._commit_manifest(t, "cea5baa9")
            code, r, png, ok, out, errs = self._run(["--report-version", "basalt 0.6.2"], recipe=p)
        self.assertEqual(code, 0)
        self.assertTrue(png and ok)
        eng = r["recipe"]["engine"]
        self.assertEqual((eng["declared_version"], eng["reported_version"]), ("cea5baa9", "basalt 0.6.2"))
        self.assertEqual(eng["version_check"], "not_comparable")
        self.assertEqual(r["deviations"], [])
        self.assertEqual(r["warnings"], [])
        self.assertFalse(r["non_standard"])
        notes = [ln for ln in out.splitlines() if "--engine-version" in ln]
        self.assertEqual(len(notes), 1)
        self.assertIn("not a commit", notes[0])
        self.assertIn("--engine-version cea5baa9", notes[0])
        self.assertNotIn("warning", errs)
        f = card.card_fields(r)
        self.assertNotIn("ENGINE DIFFERS", f["footer"])
        self.assertIn("Basalt cea5baa9", f["meta"])
        self.assertEqual(f["server_line"], "server reports basalt 0.6.2")
        self.assertIn("server reports basalt 0.6.2", out)

    def test_engine_flag_wins_over_server_report(self):
        with tempfile.TemporaryDirectory() as t:
            p = self._commit_manifest(t, "cea5baa9")
            code, r, png, ok, out, _ = self._run(["--report-version", "basalt 0.6.2"], ["--engine-version", "cea5baa9"], recipe=p)
            eng = r["recipe"]["engine"]
            self.assertEqual((eng["reported_version"], eng["reported_source"]), ("cea5baa9", "--engine-version"))
            self.assertEqual(eng["version_check"], "match")
            self.assertNotIn("--engine-version", out)
            code, r, *_ = self._run(["--report-version", "basalt 0.6.2"], ["--engine-version", "6278d542"], recipe=p)
            self.assertEqual(r["recipe"]["engine"]["version_check"], "differs")
            self.assertEqual(r["deviations"][0]["field"], "engine.version")
            self.assertIn("ENGINE DIFFERS FROM RECIPE", card.card_fields(r)["footer"])

    def test_engine_release_versions(self):
        with tempfile.TemporaryDirectory() as t:
            p = self._commit_manifest(t, "v0.11.0")
            code, r, *_ = self._run(["--report-version", "0.11.0"], recipe=p)
            self.assertEqual(r["recipe"]["engine"]["version_check"], "match")
            self.assertEqual(r["deviations"], [])
            code, r, *_ = self._run(["--report-version", "0.12.0"], recipe=p)
            self.assertEqual(r["recipe"]["engine"]["version_check"], "differs")
            self.assertEqual(len(r["deviations"]), 1)
            code, r, png, ok, out, _ = self._run(["--report-version", "6278d542b1e0"], recipe=p)
            self.assertEqual(r["recipe"]["engine"]["version_check"], "not_comparable")
            self.assertEqual(r["deviations"], [])
            self.assertIn("only a commit", out)

    def test_schema_1_1_receipt_still_checks_and_renders(self):
        """A 0.1.5 receipt: no version_check, a false engine deviation from commit against release."""
        with tempfile.TemporaryDirectory() as t:
            p = self._commit_manifest(t, "cea5baa9")
            code, r, *_ = self._run(["--report-version", "basalt 0.6.2"], recipe=p)
        old = json.loads(json.dumps(r))
        old["schema_version"], old["tool"]["version"] = "1.1", "0.1.5"
        del old["recipe"]["engine"]["version_check"]
        old["deviations"] = [{"field": "engine.version", "declared": "cea5baa9", "reported": "basalt 0.6.2",
                              "source": "/version"}]
        old["warnings"] = ["engine version differs: recipe declares 'cea5baa9', server/flag reports 'basalt 0.6.2'"]
        old.pop("integrity")
        receipt.seal(old)
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "receipt.json"
            receipt.write(old, src)
            code, out, _ = run_cli(["--check", str(src)])
            self.assertEqual(code, 0)
            self.assertIn("OK, hash matches", out)
            code, out, _ = run_cli(["render", str(src)])
            self.assertEqual(code, 0)
        f = card.card_fields(old)
        self.assertNotIn("ENGINE DIFFERS", f["footer"])
        self.assertEqual(f["server_line"], "server reports basalt 0.6.2")
        # a real 0.1.5 deviation (commit against another commit) keeps its warning on the card
        old["deviations"][0]["reported"] = old["recipe"]["engine"]["reported_version"] = "6278d542"
        f = card.card_fields(old)
        self.assertIn("ENGINE DIFFERS FROM RECIPE", f["footer"])
        self.assertIn("6278d542", f["meta"])

    def test_printed_warnings_land_in_receipt(self):
        m = json.loads(EXAMPLE.read_text())
        m["tool_version"] = ">=9.0"
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "aktor.json"
            p.write_text(json.dumps(m))
            code, r, png, ok, out, errs = self._run([], recipe=p)
        self.assertTrue(ok)
        self.assertTrue(any("tool version" in w for w in r["warnings"]))
        self.assertIn("tool version", errs)

    def test_render_subcommand(self):
        code, r, *_ = self._run([])
        self.assertEqual(code, 0)
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "receipt.json"
            receipt.write(r, src)
            code, out, _ = run_cli(["render", str(src)])
            self.assertEqual(code, 0)
            self.assertTrue((Path(t) / "receipt.png").exists())
            self.assertIn(r["integrity"]["receipt_id"], out)
            code, *_ = run_cli(["render", str(src), "--out", str(Path(t) / "other.png")])
            self.assertTrue(code == 0 and (Path(t) / "other.png").exists())
            d = json.loads(src.read_text())
            d["results"]["decode_code_tok_s"] = 9999
            src.write_text(json.dumps(d))
            code, *_ = run_cli(["render", str(src), "--out", str(Path(t) / "bad.png")])
            self.assertEqual(code, 1)
            self.assertFalse((Path(t) / "bad.png").exists())

    def test_no_server_exit_1(self):
        code, *_ = run_cli(["--url", f"http://127.0.0.1:{free_port()}", "--yes"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
