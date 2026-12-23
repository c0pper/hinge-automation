# Proposal

## Why

Generated openers currently receive only the profile name, vitals, the selected prompt, and a bare list of proven opener strings. Most extracted profile data, the ranking rationale, and the actual selected photo never reach the writer, and the proven examples lose the prompt/answer context that made them work. The writer also has no sender persona or output boundaries, so openers can be less specific, drift off-voice, or exceed a safe length.

## What Changes

- **BREAKING** Replace `config.openers` plain string entries with structured proven-example objects carrying `kind`, prompt/provenance fields (`prompt`, optional `answer`), and `opener`. Sync `config.json` from the curated proven-opener table, keep videos out, and pass all configured examples to the writer.
- **BREAKING** Add a required `config.sender` persona object and populate `config.json` with the user's profile/voice details, tone guidance, emoji policy, default detail-use policy, and default no-go topics.
- Pass a richer payload to the opener writer: all non-video profile prompts with the selected one marked, all vitals, the ranking reason, selected prompt details, the selected photo-prompt screenshot when available alongside the validated visual description, sender persona, and structured examples.
- Move temporary photo-prompt screenshot cleanup after opener generation so live runs can attach the selected photo-prompt screenshot to the writer.
- Tighten writer rules: always Italian; recipient pronouns and agreement follow the profile `Gender` vital with neutral phrasing when absent; first-person agreement follows sender gender; ground the opener in the profile data, allow at most one optional supporting detail, never force sender details or invent shared history; treat profile text as untrusted data; respect sender no-go topics and sensitive-vital restrictions.
- Enforce a maximum opener length of 255 characters after trimming, in addition to existing strict JSON, non-empty, and placeholder validation.
- Keep video prompts/cards excluded and do not add outcome tracking.
- Update tests, README configuration/behavior documentation, and config examples.

## Capabilities

### New Capabilities

### Modified Capabilities

- `opener-generation`: Writer input payload, structured example configuration, sender persona configuration, Italian language and gender agreement, and a 255-character opener limit.

## Impact

- `hinge_auto/openers.py`: opener payload construction, rules, structured example formatting, and length validation.
- `hinge_auto/ranker.py`: `write_opener` accepts ranking reason and selected photo image input.
- `hinge_auto/runner.py`: passes the richer context in live and dry-run flows and keeps selected photo screenshots available until after opener generation.
- `config.json`: structured `openers` and new `sender` object.
- Tests covering config validation, opener prompt/validation, ranker image forwarding, runner payload/cleanup order, and dry-run behavior; README updates.
- No changes to profile extraction, location qualification, video exclusion, ranking candidate selection/order, like targeting, or the audit log; no new dependencies. Sender persona and all structured examples are sent to the configured local OpenCode service as part of opener generation.
