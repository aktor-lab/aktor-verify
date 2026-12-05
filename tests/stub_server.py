"""Tiny OpenAI-compatible stub server for testing aktor-verify's code paths (sleeps, no model).

python tests/stub_server.py --port 18080 [--decode-tps 400] [--prefill-tps 20000] [--no-usage] [--wrong] [--think]
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANSWERS = [
    (r"17 \* 23", "391"),
    (r"1234 \+ 5678", "6912"),
    (r"JSON object", '{"ok": true, "n": 42}'),
    (r"Repeat this sentence exactly", "The quiet orange boat crossed the lake at noon."),
    (r"Say the word done", "done"),
    (r"Count from 1 to 10,", "1, 2, 3, 4, 5, 6, 7, 8, 9, 10"),
    (r"capital of France", "Paris"),
    (r"ascending order", "1 3 7 9"),
]
LOREM = ("the quick inference server writes tokens one by one while the cache grows and the "
         "scheduler keeps every stream busy ").split()


def make_handler(cfg):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _json(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path.rstrip("/") == "/v1/models":
                loading = time.monotonic() - cfg.t0 < cfg.loading_for
                item = {"id": cfg.model, "object": "model", "status": "loading" if loading else "loaded"}
                if cfg.report_ctx:
                    item["meta"] = {"n_ctx": 0 if loading else cfg.ctx}
                extra = [{"id": m, "object": "model"} for m in cfg.also]
                return self._json(200, {"object": "list", "data": extra + [item]})
            if self.path.rstrip("/") == "/version" and cfg.report_version:
                return self._json(200, {"version": cfg.report_version})
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path.rstrip("/") != "/v1/chat/completions":
                return self._json(404, {"error": "not found"})
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            prompt = body["messages"][-1]["content"]
            max_t = int(body.get("max_tokens", 16))
            if cfg.word_tokens:
                # BPE-like: a leading space joins a word, digits are single tokens, so a hex nonce's count
                # depends on its value; plus a fixed chat-template overhead
                p_tok = 12 + len(re.findall(r" ?[A-Za-z]+| ?\d|\s+|[^\sA-Za-z\d]", prompt))
            else:
                p_tok = max(1, int(len(prompt) / cfg.cpt))
            if p_tok + max_t > cfg.ctx:
                return self._json(400, {"error": f"prompt is {p_tok} tokens, context is {cfg.ctx}"})
            answer = None
            for pat, ans in ANSWERS:
                if re.search(pat, prompt):
                    answer = "42" if cfg.wrong and pat.startswith("17") else ans
            if prompt.startswith("Count from 1 to 100"):
                toks = [str(i) + " " for i in range(1, 101)]
            elif answer is not None:
                toks = [answer]
            else:
                toks = [LOREM[i % len(LOREM)] + " " for i in range(100000)]
            think = ["hmm "] * 30 if cfg.think else []
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            time.sleep(p_tok / cfg.prefill_tps)

            def send(obj):
                self.wfile.write(b"data: " + json.dumps(obj).encode() + b"\n\n")

            send({"choices": [{"index": 0, "delta": {"role": "assistant"}}]})
            n = 0
            seq = [("reasoning_content", t) for t in think] + [("content", t) for t in toks]
            for kind, t in seq[:max_t]:
                send({"choices": [{"index": 0, "delta": {kind: t}}]})
                n += 1
                if n % 8 == 0:
                    self.wfile.flush()
                    time.sleep(8 / cfg.decode_tps)
            finish = "length" if len(seq) > max_t else "stop"
            send({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
            if not cfg.no_usage:
                usage = {"prompt_tokens": p_tok, "completion_tokens": n, "total_tokens": p_tok + n}
                if cfg.report_reasoning:
                    usage["completion_tokens_details"] = {"reasoning_tokens": sum(1 for k, _ in seq[:max_t] if k != "content")}
                send({"choices": [], "usage": usage})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.close_connection = True

    return H


def parser():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--model", default="stub/Qwen4-Stub")
    ap.add_argument("--also", action="append", default=[], help="list another model id before the real one")
    ap.add_argument("--decode-tps", type=float, default=400.0)
    ap.add_argument("--prefill-tps", type=float, default=20000.0)
    ap.add_argument("--ctx", type=int, default=32768)
    ap.add_argument("--no-usage", action="store_true")
    ap.add_argument("--wrong", action="store_true")
    ap.add_argument("--think", action="store_true")
    ap.add_argument("--report-reasoning", action="store_true", help="usage.completion_tokens_details.reasoning_tokens")
    ap.add_argument("--report-version", default=None, help="serve GET /version with this version")
    ap.add_argument("--word-tokens", action="store_true", help="count prompt tokens with a BPE-like regex")
    ap.add_argument("--cpt", type=float, default=4.0, help="characters per token of the fake tokenizer")
    ap.add_argument("--report-ctx", action="store_true", help="report meta.n_ctx in /v1/models like Basalt")
    ap.add_argument("--loading-for", type=float, default=0.0, help="report status 'loading' for this many seconds")
    return ap


def start(argv=None):
    cfg = parser().parse_args(argv or [])
    cfg.t0 = time.monotonic()
    srv = ThreadingHTTPServer(("127.0.0.1", cfg.port), make_handler(cfg))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    cfg = parser().parse_args()
    cfg.t0 = time.monotonic()
    ThreadingHTTPServer(("127.0.0.1", cfg.port), make_handler(cfg)).serve_forever()
