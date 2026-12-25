<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/aktor-lab/.github/main/assets/hero-org-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/aktor-lab/.github/main/assets/hero-org-light.jpg" />
    <img alt="Aktor Lab: Software that runs AI on your own computer. Every number with a receipt." src="https://raw.githubusercontent.com/aktor-lab/.github/main/assets/hero-org-light.jpg" width="100%" />
  </picture>

  <br /><br />

  <a href="https://aktorlab.com"><img src="https://img.shields.io/badge/aktorlab.com-0A0A0C?style=for-the-badge" alt="aktorlab.com" /></a>
  <a href="https://huggingface.co/aktor-lab"><img src="https://img.shields.io/badge/Hugging_Face-Open_Weights-FF4D00?style=for-the-badge&logo=huggingface&logoColor=white" alt="Hugging Face" /></a>
  <a href="https://x.com/AktorLab"><img src="https://img.shields.io/badge/@AktorLab-F4F4F6?style=for-the-badge&logo=x&logoColor=0A0A0C" alt="@AktorLab" /></a>
  <a href="https://x.com/lasse_ai"><img src="https://img.shields.io/badge/@lasse__ai-F4F4F6?style=for-the-badge&logo=x&logoColor=0A0A0C" alt="@lasse_ai" /></a>
  <a href="https://x.com/niklaslenz_ai"><img src="https://img.shields.io/badge/@niklaslenz__ai-F4F4F6?style=for-the-badge&logo=x&logoColor=0A0A0C" alt="@niklaslenz_ai" /></a>
  <a href="https://github.com/aktor-lab/aktor-verify"><img src="https://img.shields.io/badge/aktor--verify-Receipts-0A0A0C?style=for-the-badge" alt="aktor-verify" /></a>
</div>

<br />

# aktor-verify

One command that measures a local OpenAI-compatible LLM server and writes a receipt: `receipt.json` (SHA-256 sealed) and a `receipt.png` card. It takes 1 to 2 minutes, runs fully offline and uploads nothing. It works with any server that answers `/v1/models`, on NVIDIA GPUs, DGX Spark and Apple silicon.

<p align="center">
  <img src="docs/sample-card.png" alt="Sample receipt card: RTX 5090, Qwen4-35B-A3B on TensorFold FITQ, 293 tok/s decode" width="420" />
</p>

<a id="quick-start"></a>
## Run it

Start your server, wait until `/v1/models` answers, then run this in the recipe folder (needs [uv](https://docs.astral.sh/uv/) and Python 3.9+):

```bash
uvx --from git+https://github.com/aktor-lab/aktor-verify@v0.1.7 aktor-verify --recipe ./aktor.json --yes
```

The result lands in `./aktor-receipt-<date>-<id>/` with `receipt.json` and `receipt.png`; the same card is printed as text in the terminal. Add `--weights <path to the file the server loaded>` to also hash the weights (`verified` on tile 07). Without `--url` it looks for a server on the usual local ports.

<details>
<summary>Without uv (pipx or plain venv)</summary>

```bash
# pipx
pipx run --spec git+https://github.com/aktor-lab/aktor-verify@v0.1.7 aktor-verify --recipe ./aktor.json --yes

# plain venv
python3 -m venv .aktor-verify
.aktor-verify/bin/pip install git+https://github.com/aktor-lab/aktor-verify@v0.1.7
.aktor-verify/bin/aktor-verify --recipe ./aktor.json --yes
```

</details>

**Coding agents** (Claude Code, Codex, Cursor, OpenCode): paste this.

> When /v1/models answers, run the aktor-verify command from the README. Exit 0: report success and show receipt.png. Exit 2 or 3: do not report success; show the receipt and the failing check.

Redraw a card from an existing receipt (no server, no measuring; a modified receipt is refused). The receipt behind the sample card is in [`examples/`](examples/):

```bash
aktor-verify render examples/receipt-RTX5090-Qwen4-TensorFold-FITQ-5.00bpw.json --out card.png
```

## What One Run Measures (AVP-1)

| Step | What |
|---|---|
| Detect | GPU, VRAM, driver, CPU, OS or Apple chip, served model id (no hostname, paths or clocks stored) |
| Decode | 1 request, greedy, 256 tokens, code and prose separately: one discarded run, then median of 3 |
| Prefill | a cold prompt of exactly 8,192 tokens with a random prefix: time to first token and prefill tok/s, median of 2 |
| Sanity | 8 exact-answer checks: arithmetic, fixed JSON, copy a sentence, stops by itself, no loop |
| Memory and weights | peak memory and power in the background; optional SHA-256 of the weights file |

The card has eight tiles: decode (the headline number), prefill, first token, prose decode, peak memory, sanity, weights, and the comparison with the recipe's reference or the protocol line. The footer carries the receipt ID, the protocol, the label **Self-reported** and the date.

**Self-reported** means you produced the receipt on your own machine and Aktor Lab did not watch the run. The seal detects changes to the data covered by the checksum. Anyone can recompute it after editing a receipt. Treat a receipt like a screenshot with a checksum.

## Documentation

Everything else is one click away, nothing was dropped: [`docs/SCHEMA.md`](docs/SCHEMA.md) has the card tiles, the protocol details, all options, the `aktor.json` manifest, the `receipt.json` schema 1.2 and the release notes. Example manifests and a real receipt are in [`examples/`](examples/). Changes per release: [`CHANGELOG.md`](CHANGELOG.md).

## License & Credits

MIT, see [`LICENSE`](LICENSE). Made by **Niklas Lenz** ([Nipale-ai](https://github.com/Nipale-ai), [@niklaslenz_ai](https://x.com/niklaslenz_ai)) and **Lasse** ([Maxrio9](https://github.com/Maxrio9), [@lasse_ai](https://x.com/lasse_ai)) at [Aktor Lab](https://github.com/aktor-lab).

Third-party notices: the card uses Space Grotesk, Inter and JetBrains Mono, SIL Open Font License 1.1 ([`OFL-SpaceGrotesk.txt`](src/aktor_verify/fonts/OFL-SpaceGrotesk.txt), [`OFL.txt`](src/aktor_verify/fonts/OFL.txt)). The only runtime dependency is [Pillow](https://python-pillow.org/), for the card.

## For Coding Agents & Automation

- **Exit codes:** `0` all good · `2` sanity failed · `3` below the recipe's expected range · `1` tool error.
- Run `aktor-verify --check receipt.json` to verify the SHA-256 seal and any [looped model declaration](docs/SCHEMA.md#optional-looped-model-declaration). It exits 0 on success.
- **Manifest:** the recipe's `aktor.json` declares model, engine pin, quant, accepted weights hashes, `expected` floors and `reference` numbers; see [`docs/SCHEMA.md`](docs/SCHEMA.md#the-recipe-manifest-aktorjson).
- **Pin the tag** in every command (`@v0.1.7`); a branch name is not a reproducible receipt.
- **Server selection:** `--url`, `--model`, `--gpu`, `--thinking on|off`, `--engine-version` when the server can't report the running commit. An API key comes from `AKTOR_API_KEY` or `OPENAI_API_KEY`.
- **Development:** `python3 -m venv .venv && .venv/bin/pip install -e .`, then `.venv/bin/python -m unittest discover -s tests -v` (a full AVP-1 run against a stub server). Releases are built with `scripts/build-wheel.sh <tag>` (same tag, same wheel bytes).
