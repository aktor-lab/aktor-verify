# Changelog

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
