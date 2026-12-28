# Proposal

## Why

Generated openers demonstrate attention to the selected prompt but often read
like polished interview questions: they are longer than the captured proven
openers, almost always end with a question, and reveal almost nothing about the
sender. The current guardrails allow at most one supporting profile detail and
discourage using sender background, so adding more profile context alone cannot
fix the tone.

## What Changes

- Relax opener grounding from "selected prompt plus at most one supporting
  detail" to "selected prompt anchor plus up to two woven supporting profile
  details", while keeping sensitive-vital, no-go-topic, appearance, and
  anti-invention rules.
- Add warm cheeky banter guidance: at most one playful tease or assumption
  about harmless choices or tastes, never about identity, appearance, or
  intelligence.
- Add a required `sender.hooks` list of concrete, non-sensitive self-signals;
  the writer may use at most one hook per opener to create curiosity about the
  sender.
- Tighten opener form: one short sentence preferred, at most two brief
  sentences, soft target <= 150 characters with the existing 255-character hard
  limit, question optional and at most one, no repeating/quoting/paraphrasing
  the profile text back, minimal punctuation, no template openings, and no
  explaining the joke.
- Update the shipped sender configuration with the confirmed hooks and detail
  use policy, and invalidate cached openers for the old prompt template.
- Add a local read-only offline replay command that reads a supplied SQLite
  artifact snapshot, selects the latest confirmed-sent profiles with complete
  context (default seven), generates a fresh challenger opener for each, and
  writes randomized blind pairs plus a separate answer key for a single
  forced-choice review.
- **BREAKING**: `sender.hooks` is a required sender persona field; existing
  configurations without it fail startup validation.

## Capabilities

### New Capabilities

- `opener-replay`: Local offline replay of opener policy on stored profile
  records, producing blind historical-vs-challenger pairs without device input,
  sending likes, or modifying the source artifact database.

### Modified Capabilities

- `opener-generation`: Sender hooks configuration, relaxed profile-detail
  budget, banter and form rules, sender-hook usage, no repetition of profile
  text, and minimal punctuation.

## Impact

- Configuration and validation: `config.json`, `hinge_auto/openers.py`,
  `hinge_auto/runner.py`, README, and config/opener tests.
- Opener generation prompt and model payload building in
  `hinge_auto/openers.py`, plus opener cache template versioning in
  `hinge_auto/result_cache.py`.
- New local replay module and CLI subcommand in `hinge_auto/cli.py`; reads a
  local SQLite snapshot supplied by the operator and writes local review
  artifacts under `artifacts/` (personal data, gitignored). It performs no
  adb/VM interaction and never writes to the source database or model cache.
- No new third-party dependency; SQLite and standard library only.
