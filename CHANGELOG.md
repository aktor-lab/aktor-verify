# Changelog

## 0.1.5

Protocol AVP-1, prefill step: the prompt rule changes, so this is an AVP-1 protocol change (the name
stays AVP-1, as in 0.1.4). Decode and sanity are unchanged.

- Prefill prompt: exactly 8,192 prompt tokens as the server counts them (chat template included), or
  the closest count below it, and the same count on every run. Until 0.1.4 the prompt was sized to
  about 8K (within 2%), and the random hex prefix changed the token count from run to run. An engine
  with a step near 8K (Basalt on an RTX 5060 Ti: about 3,400 tok/s at 8,193 tokens, about 2,600 tok/s at 8,194)
  could then flip between two results by chance. The prefix is now 16 random digits, unique per
  request (still no prompt-cache hit) and of fixed token length; the filler is whole sections plus
  one-token tail words, sized with up to 6 short probes.
- The receipt records `prefill_8k.prompt_tokens` (the fixed count), `prompt_tokens_runs`,
  `sized_prompt_tokens` and `sizing_probes`, and warns if the count varied between runs. A count
  above the target marks the run non-standard.
- Prefill numbers from 0.1.4 stay comparable on engines without a step at 8K; on engines with one,
  0.1.4 could land on either side.

Other changes:

- Card: tile 05 says `PEAK UNIFIED MEMORY` on Apple silicon (it said `PEAK VRAM`). Peak memory on
  macOS is still not measured.
- Card: when the running engine differs from the recipe's version, the meta line names the running
  version and the footer says `ENGINE DIFFERS FROM RECIPE` (before, only the receipt's warnings said so).
- Reproducible wheel: `scripts/build-wheel.sh` builds a clean export of a commit with
  `SOURCE_DATE_EPOCH` from that commit and a pinned setuptools; the same tag gives the same sha256.

## 0.1.4

Protocol AVP-1 details changed in this release, so decode numbers from 0.1.3 and earlier are not
directly comparable:

- Decode: fixed length of 256 tokens (128 on boxes below 30 tok/s) instead of a length derived from
  the warm-up speed, so speculative decoding settles. One discarded run per workload before the
  timed runs (the first run carried cold-start cost); median of 3 as before. Receipt `settings` gains
  `decode_discarded_per_workload`.
- Prefill: one warm-up prefill of the final prompt length (fresh random prefix, not counted) runs
  before the two timed runs. "Cold" means no prompt-cache hit, not a cold engine. Receipt `settings`
  gains `prefill_warmup`.
- Sanity `copy_string`: the string to copy is now a plain sentence ("The quiet orange boat crossed
  the lake at noon"). A random-looking token read like a secret key, and some models refused to
  repeat it. Still an exact match.

Other changes:

- `reasoning_tokens` is read from `usage.completion_tokens_details`, `usage.output_tokens_details`
  or `usage` itself; a reported 0 stays 0 instead of becoming null.
- With several served models and no match for the manifest's `model_id` or `model_aliases`, the
  error lists the served ids and asks for `--model <id>`.
- `--weights PATH`: help text and README show that it takes the path to the weights file.
- Manifest `expected` also takes `decode_prose_tok_s_min`; exit 3 when code decode, prose decode
  or 8K prefill is below its floor.
- DGX Spark power is marked `partial` in the receipt (`power.partial`, `power.scope`): GB10's
  nvidia-smi reading covers only part of the chip, so it is never shown as system power.

## 0.1.3

First release prepared for publishing: card tile 07 shows the weights check, `aktor-verify render`,
accepted weights hash lists, optional `model_id`.
