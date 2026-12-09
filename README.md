<div align="center">
  <a href="https://aktorlab.com"><img src="https://img.shields.io/badge/aktorlab.com-0A0A0C?style=for-the-badge" alt="aktorlab.com" /></a>
  <a href="https://github.com/aktor-lab"><img src="https://img.shields.io/badge/GitHub-aktor--lab-FF4D00?style=for-the-badge&logo=github&logoColor=white" alt="GitHub aktor-lab" /></a>
  <a href="https://huggingface.co/aktor-lab"><img src="https://img.shields.io/badge/Hugging_Face-Open_Weights-0A0A0C?style=for-the-badge&logo=huggingface&logoColor=white" alt="Hugging Face" /></a>
  <a href="https://x.com/AktorLab"><img src="https://img.shields.io/badge/@AktorLab-F4F4F6?style=for-the-badge&logo=x&logoColor=0A0A0C" alt="@AktorLab" /></a>
  <a href="https://x.com/lasse_ai"><img src="https://img.shields.io/badge/@lasse__ai-F4F4F6?style=for-the-badge&logo=x&logoColor=0A0A0C" alt="@lasse_ai" /></a>
  <a href="https://x.com/niklaslenz_ai"><img src="https://img.shields.io/badge/@niklaslenz__ai-F4F4F6?style=for-the-badge&logo=x&logoColor=0A0A0C" alt="@niklaslenz_ai" /></a>
</div>

<br />

# aktor-verify

One command that measures a local OpenAI-compatible LLM server and writes a SHA-256 sealed receipt (`receipt.json` + `receipt.png` card). Takes 1–2 minutes, runs fully offline, and uploads nothing.

<p align="center">
  <img src="docs/sample-card.png" alt="Sample receipt card: RTX 5090, Qwen4-35B-A3B on Basalt, 521 tok/s decode" width="420" />
</p>

## Run It

Start your server, wait until `/v1/models` answers, then run inside your recipe folder (needs [uv](https://docs.astral.sh/uv/) and Python 3.9+):

```bash
uvx --from git+https://github.com/aktor-lab/aktor-verify@v0.1.6 aktor-verify --recipe ./aktor.json --yes
```

Pass `--weights <path>` to hash and verify your loaded weights file (`.basalt` or `model.fitq`). Without `--url`, it auto-detects local servers (`8080`, `8000`, `30000`, `1234`, `11434`, `10240`, `5000`, `8001`). Results land in `./aktor-receipt-<date>-<id>/`.

<details>
<summary>Without uv (pipx or plain venv)</summary>

```bash
# pipx
pipx run --spec git+https://github.com/aktor-lab/aktor-verify@v0.1.6 aktor-verify --recipe ./aktor.json --yes

# plain venv
python3 -m venv .aktor-verify
.aktor-verify/bin/pip install git+https://github.com/aktor-lab/aktor-verify@v0.1.6
.aktor-verify/bin/aktor-verify --recipe ./aktor.json --yes
```

</details>

## What One Run Measures (AVP-1)

| Step | What |
|---|---|
| **Detect** | GPU, VRAM, driver, CPU, OS / Apple chip, and served model ID (no hostnames, paths, or clocks stored) |
| **Decode** | `c=1`, greedy, 256 tokens — code and prose separately (1 warm-up + median of 3) |
| **Prefill** | Cold 8,192-token prompt with random 16-digit prefix — TTFT and prefill tok/s (median of 2) |
| **Sanity** | 8 exact-answer checks (arithmetic, fixed JSON, copy sentence, clean stop, no loop) |
| **Telemetry & Weights** | Background peak VRAM/power (`nvidia-smi`), plus optional SHA-256 check via `--weights` |

**Exit codes:** `0` pass · `2` sanity failed · `3` below recipe's expected range · `1` tool error.

## Key Options

```text
--url URL              Server base URL (default: auto-detect localhost)
--model ID             Served model ID (auto-selected when unambiguous)
--recipe FILE          Recipe aktor.json manifest
--weights PATH         Hash loaded weights file to mark tile 07 "verified"
--engine-version TEXT  Override reported engine commit/version
--thinking on|off      Send chat_template_kwargs.enable_thinking
--out DIR              Output directory (default: .)
--check FILE           Verify a receipt.json SHA-256 seal and exit
render FILE [--out]    Redraw receipt.png from an existing receipt.json
```

## Documentation & License

- **[`docs/SCHEMA.md`](docs/SCHEMA.md)** — Card tile definitions, what *"Self-reported"* means, `aktor.json` manifest spec, `receipt.json` schema 1.2, and development/release notes.
- **[`examples/`](examples/)** — Sample `aktor.json` manifests.
- **License:** Apache-2.0 · [Aktor Lab](https://github.com/aktor-lab) ([aktorlab.com](https://aktorlab.com)).
