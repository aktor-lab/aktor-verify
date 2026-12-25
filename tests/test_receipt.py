"""Offline schema and seal properties with synthetic layer counts."""
from __future__ import annotations

import hashlib
import io
import itertools
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from aktor_verify import cli, manifest, receipt

MODELS = ("Hy4.1-Flash", "Dory2.0", "GLM-5.4")
LIMIT = 2**53 - 1
LOOP = {"physical_layers": 8, "loop_layers": 2, "loop_count": 3, "effective_layers": 12}


def with_checksum(payload):
    """Supply a matching checksum independently, even for invalid declarations."""
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    h = hashlib.sha256(data).hexdigest()
    return {**payload, "integrity": {"algorithm": "sha256", "scope": receipt.HASH_SCOPE,
                                     "sha256": h, "receipt_id": h[:8]}}


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "receipt.json"

    def test_depth_and_roundtrip_properties(self):
        for model, physical, passes in itertools.product(MODELS, (1, 2, 8), (1, 2, 7)):
            for shared in range(1, physical + 1):
                with self.subTest(model=model, physical=physical, shared=shared, passes=passes):
                    depth = physical - shared + sum([shared] * passes)
                    loop = dict(physical_layers=physical, loop_layers=shared, loop_count=passes, effective_layers=depth)
                    payload = {"recipe": {"model": model, "looped": loop}}
                    expected = with_checksum(payload)
                    self.assertEqual(receipt.seal(payload), expected)
                    receipt.write(payload, self.path)
                    self.assertEqual(receipt.read_checked(self.path), (expected, expected["integrity"]["receipt_id"]))
                    loop["effective_layers"] += 1
                    with self.assertRaises(receipt.ReceiptError):
                        receipt.seal(payload)

    def test_exact_integer_boundary(self):
        for size, shared, passes in ((LIMIT, LIMIT, 1), (LIMIT - 1, 1, 2), (1, 1, LIMIT)):
            loop = dict(physical_layers=size, loop_layers=shared, loop_count=passes, effective_layers=LIMIT)
            receipt.seal({"recipe": {"model": MODELS[0], "looped": loop}})
        for size, passes, depth in ((LIMIT, 2, LIMIT + 1), (1, LIMIT + 1, LIMIT + 1), (LIMIT, 2, LIMIT)):
            loop = dict(physical_layers=size, loop_layers=1, loop_count=passes, effective_layers=depth)
            with self.assertRaises(receipt.ReceiptError):
                receipt.seal({"recipe": {"model": MODELS[0], "looped": loop}})

    def assert_rejected(self, payload):
        with self.assertRaises(receipt.ReceiptError):
            receipt.seal(payload)
        self.assertNotIn("integrity", payload)
        self.path.write_text(json.dumps(with_checksum(payload)), encoding="utf-8")
        self.assertFalse(receipt.check(self.path)[0])

    def test_malformed_even_with_matching_hash(self):
        for model in (None, [], 1, "", "Other", "Hy4.1-Flash-extra", "Dory2.0 ", "GLM-5.4\n"):
            with self.subTest(model=model):
                self.assert_rejected({"recipe": {"model": model, "looped": LOOP}})
        self.assert_rejected({"recipe": {"looped": LOOP}})
        self.assert_rejected({"looped": LOOP})
        self.assert_rejected({"recipe": []})
        bad = [None, False, 1, [], "2", {}, dict(LOOP, other=1), dict(LOOP, loop_layers=9, effective_layers=26)]
        for field in LOOP:
            bad.append({k: v for k, v in LOOP.items() if k != field})
            bad.append({**dict.fromkeys(LOOP, 1), field: True})
            for value in (None, False, True, 0, -1, LIMIT + 1, "1", float(LOOP[field]), {}, []):
                bad.append({**LOOP, field: value})
        for model, loop in itertools.product(MODELS, bad):
            with self.subTest(model=model, loop=loop):
                self.assert_rejected({"recipe": {"model": model, "looped": loop}})

    def test_manifest_and_inherited_variant_checks(self):
        base = {"recipe": "test", "model": MODELS[1], "looped": LOOP}
        self.path.write_text(json.dumps(base))
        self.assertEqual(manifest.load(self.path)["looped"], LOOP)
        for variants in (1, {"looped": LOOP}, [None]):
            self.path.write_text(json.dumps(dict(base, variants=variants)))
            with self.assertRaises(manifest.ManifestError):
                manifest.load(self.path)
        for override in ({"looped": None}, {"looped": dict(LOOP, loop_count=False)}, {"model": "other"}):
            for m in ({**base, **override}, dict(base, variants=[{"match": "test", **override}])):
                self.path.write_text(json.dumps(m))
                with self.assertRaises(manifest.ManifestError):
                    manifest.load(self.path)
        self.path.write_text('{"recipe": "test", "looped": null, "looped": {}}')
        with self.assertRaisesRegex(manifest.ManifestError, "duplicate"):
            manifest.load(self.path)

    def test_legacy_and_unicode_canonicalization(self):
        for model in (*MODELS, "other"):
            for version in ("1.1", "1.2"):
                payload = {"schema_version": version, "recipe": {"model": model}, "extra": ["é", {"integrity": 1}]}
                expected = with_checksum(payload)
                reordered = dict(reversed(list(payload.items())))
                self.assertEqual(receipt.seal(reordered), expected)
                self.assertEqual(receipt.seal(reordered), expected)
                self.path.write_text(json.dumps(reordered, ensure_ascii=True, indent=4))
                self.assertTrue(receipt.check(self.path)[0])
                reordered["extra"][1]["integrity"] += 1
                self.assertNotEqual(receipt.digest(reordered), expected["integrity"]["sha256"])

    def test_integrity_fields_are_exact(self):
        sealed = receipt.seal({"value": 1})
        original = sealed["integrity"]
        bad = [None, True, 1, [], "sha256", {}, dict(original, unsigned="extra")]
        for key in original:
            bad.append({k: v for k, v in original.items() if k != key})
            for value in (None, True, [], {}, 1, "", "é", original[key].upper(), original[key] + "\n", original[key][:-1]):
                bad.append({**original, key: value})
        for integ in bad:
            with self.subTest(integrity=integ):
                self.path.write_text(json.dumps(dict(sealed, integrity=integ)))
                self.assertEqual(receipt.check(self.path), (False, original["receipt_id"]))

    def test_valid_loop_change_requires_resealing(self):
        r = receipt.seal({"recipe": {"model": MODELS[2], "looped": dict(LOOP)}})
        r["recipe"]["looped"].update(loop_count=4, effective_layers=14)
        self.path.write_text(json.dumps(r))
        self.assertFalse(receipt.check(self.path)[0])
        receipt.write(receipt.seal(r), self.path)
        self.assertTrue(receipt.check(self.path)[0])

    def test_ambiguous_or_malformed_json(self):
        valid = json.dumps(receipt.seal({"a": {"b": 1}}))
        duplicate = valid.replace('"b": 1', r'"b": 2, "\u0062": 1')
        duplicate_seal = valid.replace('"algorithm":', '"algorithm": "other", "algorithm":')
        for raw in (b"", b"\xff", b"{", b'"\x00"', b"null", b"[]", b"true", b"42",
                    b'{"a":"\\ud800"}', b"[" * 2000 + b"]" * 2000, duplicate.encode(), duplicate_seal.encode()):
            with self.subTest(raw=raw[:64]):
                self.path.write_bytes(raw)
                self.assertEqual(receipt.check(self.path), (False, ""))

    def test_non_json_values_and_keys(self):
        for value in (float("nan"), float("inf"), float("-inf"), "\ud800", {1: "x"}, {None: 2}, {1, 2}):
            with self.assertRaises(receipt.ReceiptError):
                receipt.seal({"nested": [value]})
        for token in ("NaN", "Infinity", "-Infinity", "1e9999"):
            self.path.write_text('{"recipe":"test","value":' + token + "}")
            with self.assertRaises(manifest.ManifestError):
                manifest.load(self.path)
            self.path.write_text('{"value":' + token + "}")
            self.assertEqual(receipt.check(self.path), (False, ""))

    def test_cli_fails_closed(self):
        invalid = with_checksum({"recipe": {"model": MODELS[0], "looped": dict(LOOP, loop_count=0)}})
        for raw in ("{", "[]", json.dumps(invalid), json.dumps({"integrity": 1})):
            self.path.write_text(raw)
            for cmd in ("--check", "render"):
                with self.subTest(cmd=cmd, raw=raw), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(cli.main([cmd, str(self.path)]), cli.EXIT_TOOL)
                    self.assertFalse(self.path.with_suffix(".png").exists())

    def test_render_uses_the_checked_snapshot(self):
        sealed = receipt.seal({"value": 1})
        with patch.object(Path, "read_text", side_effect=[json.dumps(sealed), '{"value": 2}']) as read, \
                patch("aktor_verify.card.render") as render, patch("aktor_verify.cli.os.replace"), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["render", str(self.path)]), cli.EXIT_OK)
        read.assert_called_once()
        self.assertEqual(render.call_args.args[0], sealed)
