# aktor-verify — Card Tiles, Manifest (`aktor.json`) & Receipt Schema

← Back to [`README.md`](../README.md) · Example manifests: [`examples/`](../examples/)

## The card

| Tile | Shows |
|---|---|
| 01 | decode tok/s, 1 request, code prompt (the headline number), plus hardware, model, engine, quant. When the running engine differs from the recipe's, the card names the running version and the footer says `ENGINE DIFFERS FROM RECIPE`. When the two can't be compared (the recipe pins a commit and the server reports only a release version, or the other way round), the card names the recipe's engine and adds a small line with what the server reports, with no warning |
| 02, 03 | prefill tok/s and time to first token on the cold 8K prompt |
| 04 | decode tok/s on a prose prompt |
| 05 | peak VRAM (peak system memory on DGX Spark, peak unified memory on Apple silicon, where it is not measured yet) |
| 06 | sanity checks passed, `8/8` |
| 07 | weights: `verified` (orange) when `--weights` hashed the file and it matches a hash the recipe accepts, `declared` (grey) when only the recipe's hash is known, `unknown` without any hash, `mismatch` (red) when the hash differs. The first 8 hex characters of the hash stand below |
| 08 | comparison with the recipe's reference, or the protocol line |

The footer carries the receipt ID (first 8 characters of the receipt's SHA-256), the protocol,
the label "Self-reported" and the date. A run that broke the protocol says `NON-STANDARD`.

Redraw a card from an existing receipt (no server, no measuring; a modified receipt is refused):

```bash
aktor-verify render ./aktor-receipt-2026-12-05-e29230dc/receipt.json [--out card.png]
```

## What "Self-reported" means

The person who ran the command produced the receipt on their own machine. Aktor Lab did not
watch the run. Check the SHA-256 seal with `aktor-verify --check receipt.json`. Anyone can
edit a receipt and recompute its checksum. The seal cannot authenticate the person who ran
the test, the hardware, the server or the numbers. A `verified` weights tile means the file that was hashed matches the recipe's
published hash, not that the server loaded that file. Treat a receipt like a screenshot with a
checksum: good for comparing your setup with a recipe, not an independent benchmark.


---

## The recipe manifest (`aktor.json`)

Declares what the API can't tell reliably. See [`examples/`](../examples/).

```json
{
  "aktor_manifest": 1,
  "recipe": "Qwen4-Basalt-NVFP4",
  "recipe_commit": "40f30766",
  "tool_version": ">=0.1.5,<0.2",
  "model": "Qwen4-35B-A3B",
  "model_aliases": ["Qwen4-35B-A3B", "Qwen4-35B-A3B-NVFP4", "RadixArk--Qwen4-35B-A3B-NVFP4"],
  "engine": {"name": "Basalt", "version": "d3ddafb4"},
  "quant": {"name": "NVFP4", "bpw": 4.5},
  "weights_sha256": ["40f7b2c0449eef1bc0d4002776a88d307df57a3ed9e11b0bddf198e9a153dee9",
                     "1352133c16477d26e690421ec57fecb3e5a9423b1348fe4e3b1a36448e41d625"],
  "thinking": "on",
  "request": {},
  "variants": [{"match": "GB10", "engine": {"name": "Basalt", "version": "cea5baa9"}}],
  "expected": [{"match": "RTX 5090", "decode_tok_s_min": 387.9, "decode_prose_tok_s_min": 480.3,
                "prefill_tok_s_min": 14504}],
  "reference": [{"match": "RTX 5090", "label": "RTX 5090", "decode_tok_s": 484.93,
                 "decode_prose_tok_s": 600.44, "prefill_tok_s": 18130}]
}
```

`model_id` is optional: with one served model, that model is measured; with several, the
served id matching `model_id` or one of `model_aliases` is picked, and without a match the run
stops and asks for `--model`. `weights_sha256` is one hash or a list of accepted hashes (for example two official packs of the
same recipe); `--weights` reports `verified` when the file matches any of them. `match` is a
case-insensitive substring of the detected hardware name; the first matching variant overrides
engine, weights or request. `request` is merged into every chat request (for
example `{"chat_template_kwargs": {"enable_thinking": false}}`); `thinking` is the label the
receipt records for it. `expected` drives exit code 3: the run is below range when code decode,
prose decode or 8K prefill falls under `decode_tok_s_min`, `decode_prose_tok_s_min` or
`prefill_tok_s_min`. `reference` feeds the card's comparison line (code decode). Both should only
hold numbers measured with this tool; a card without a measured reference simply has no entry.
A model that hides its thinking from `usage` (no `reasoning_tokens`) is counted on every generated
token, thinking included.

### Optional looped model declaration

For `Hy4.1-Flash`, `Dory2.0` or `GLM-5.4`, a manifest can declare how many times the
model visits a shared group of layers. This synthetic example shows the format only.

```json
{
  "recipe": "Example",
  "model": "Hy4.1-Flash",
  "looped": {
    "physical_layers": 8,
    "loop_layers": 2,
    "loop_count": 3,
    "effective_layers": 12
  }
}
```

Use the exact model name above in `model` and put server-specific names in `model_aliases`.
`physical_layers` counts distinct layers. A group of `loop_layers` layers runs `loop_count`
times, including the first pass. A single pass gives the baseline depth. The group must fit
within `physical_layers`. The total number of layer visits must satisfy
`effective_layers = physical_layers + (loop_count - 1) * loop_layers`.
All four fields are required. Each must be an integer from 1 through 9007199254740991
for exact interchange with JSON readers that use double precision. Extra fields are rejected.

A variant can replace the whole `looped` object. The tool checks the base declaration and each
variant with its inherited fields before contacting the server. It copies the selected declaration
to `receipt.json` as `recipe.looped` and checks it again when sealing, checking or rendering.
These counts are self-reported. The tool neither infers them from a server ID nor sends them as
request parameters. Omitting `looped` preserves the previous receipt format for any model.

## receipt.json (schema 1.2)

`schema_version`, `tool`, `protocol` ("AVP-1"), `timestamp_utc`, `label` ("Self-reported"),
`handle`, `hardware` (with `gpu_selection`), `server` (with `engine_reported_version`), `recipe`
(engine `declared_version`, `reported_version`, `reported_source`, `version_check`), `settings`, `results`
(decode code and prose, prefill and time to first token at 8K, peak memory, power, raw timing
per request), `sanity` (each check's pass or fail), `weights` (declared and measured hash,
status), `comparison`, `expected`, `deviations`, `non_standard` with reasons, `warnings` (every
warning printed in the terminal), `exit_code`, `submission` (empty, reserved) and `integrity`:
SHA-256 over the canonical JSON of every other field (UTF-8, sorted keys, compact separators,
unescaped non-ASCII text). Only the top-level `integrity` object is excluded. It must contain
exactly the algorithm `sha256`, the tool's scope string, the full lowercase hex digest in
`sha256` and its first eight characters in `receipt_id`. Duplicate keys and non-finite numbers
are rejected in both manifests and receipts.

`recipe.engine.version_check` (new in schema 1.2, aktor-verify 0.1.6) is one of:

- `"match"`: the same commit (one may be a prefix of the other) or the same release version
  (`v0.11.0` and `0.11.0` match).
- `"differs"`: a commit against a different commit, or a release version against a different one.
  Only this outcome adds an `engine.version` entry to `deviations` and a warning.
- `"not_comparable"`: one side names a commit (7 to 40 hex characters) and the other only a release
  version, or the server reports no version at all. No deviation, no warning; the terminal prints
  one line saying so and how to pass the running commit with `--engine-version`.
- `null`: the recipe declares no engine version.

Schema 1.1 receipts (0.1.5 and earlier) have no `version_check`. `--check` is unchanged and still
accepts them, since the hash covers whatever fields a receipt has. `render` works the outcome out
again from the declared and reported versions for them, so a 0.1.5 receipt whose only deviation was a
commit against a release version is drawn without `ENGINE DIFFERS FROM RECIPE`; the sealed
`deviations` and `warnings` in that receipt stay as they were written.

## Protocol AVP-1, details

Token counts come from the server's `usage` field. Without it, counts are estimated from text
length and the receipt says so (`token_counts: "estimated"`, `non_standard: true`). If the
server's context is shorter than 8K, the prefill prompt shrinks to fit and the card says so
(for example `PREFILL, 7K`).

- Decode: 1 request, greedy, 256 tokens (128 on boxes under 30 tok/s), code and prose separately:
  one discarded run each, then median of 3.
- Prefill: a prompt of exactly 8,192 tokens as the server counts them (or the closest count below)
  with a random 16-digit prefix (no prompt-cache hit), after one warm-up prefill of the same length:
  time to first token and prefill tok/s, median of 2. Every run gets the same token count, and the
  receipt records it.
- Sampling: peak memory and power draw in the background (NVIDIA via nvidia-smi; DGX Spark system
  memory, and its nvidia-smi power is marked `partial`, a partial GB10 sensor, not system power;
  Mac: not measured yet).
- Weights: with `--weights PATH`, the weights file at PATH is hashed after the run and compared
  with the recipe (a 40 GB file takes a minute or two).

Clock settings are never read, printed or stored. The receipt holds no hostname, username,
paths or addresses; a model id that is a local path is cut to its last part.

## All options

```
--url URL              server base URL (default: autodetect on localhost: 8080, 8000, 30000, 1234,
                       11434, 10240, 5000, 8001)
--model ID             model id on the server (default: the only one served, else the one
                       matching the manifest's model_id or model_aliases)
--recipe FILE          the recipe's aktor.json manifest
--handle NAME          your handle, stored in the receipt (optional)
--hardware TEXT        hardware label when it can't be detected (remote server)
--thinking on|off      send chat_template_kwargs.enable_thinking
--gpu IDX[,IDX]        GPU index(es) serving the model (default: found from the server process,
                       then CUDA_VISIBLE_DEVICES in PCI bus order, else all GPUs with a warning)
--engine-version TEXT  engine version or commit actually running, when the server doesn't report it
                       (or reports only a release version while the recipe pins a commit); wins over
                       the server's report
--weights PATH         path to the weights file the server loaded (e.g. ./models/x.basalt or
                       <model folder>/model.fitq); hashed after the run, only then the card says "verified"
--out DIR              where the aktor-receipt-<date>-<id>/ folder goes (default: .)
--no-card              skip receipt.png (the terminal text card is always printed)
--check FILE           verify the receipt seal and any looped declaration, then exit
render FILE [--out]    redraw receipt.png from an existing receipt.json
```

An API key, if the server needs one, comes from `AKTOR_API_KEY` or `OPENAI_API_KEY`.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m unittest discover -s tests -v   # full AVP-1 passes against a stub server
python3 tests/stub_server.py --port 18080            # OpenAI-compatible stub for manual runs
```

Measuring uses only the Python standard library; Pillow draws the card. If the card fails,
the JSON and the terminal card still come out; the run never fails because of the picture.

## Release files

Each release wheel is built with `scripts/build-wheel.sh <tag>`: it builds a clean export of the
tag, sets `SOURCE_DATE_EPOCH` to the tag commit's time and uses the pinned setuptools, so a rebuild
of the same tag gives the same bytes and the same sha256. A plain `pip wheel .` stamps the current
file times into the zip and gives a different hash. The sha256 in a release note is the hash of
that release's wheel file. Releases up to 0.1.4 were built without this script, so their hash
belongs to the released file only.

## License

MIT, see [`LICENSE`](../LICENSE). Fonts: Space Grotesk, Inter and JetBrains Mono, SIL Open Font License 1.1
([`OFL-SpaceGrotesk.txt`](../src/aktor_verify/fonts/OFL-SpaceGrotesk.txt),
[`OFL.txt`](../src/aktor_verify/fonts/OFL.txt)). The faceted A mark in the card footer is the Aktor Lab logo.
