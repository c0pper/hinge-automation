# Proposal

## Why

Today the runner decides skip versus like solely from Campania location
qualification. The profile's extracted vitals and prompt content, and the
sender's configured persona, never influence that decision, so profiles with
hard mismatches (for example drug use) or poor overall fit still consume
ranking/opener model calls and receive a like. Add a hybrid compatibility gate
between location qualification and ranking: cheap deterministic dealbreakers
first, then a focused model fit judgment for everything else.

## What Changes

- Add a profile compatibility gate after Campania location qualification and
  before prompt ranking/opener generation.
- Hard deterministic rule: skip a profile when its `Drugs` or `Marijuana` vital
  is `Yes`; `No` and `Sometimes` pass, and a missing vital is not a hard skip
  and defers to the model. Hard skips make no compatibility model call.
- Model fit verdict for profiles that pass the hard rule, using a text-only
  OpenCode call with the profile's vitals, non-video prompt text, the configured
  `sender` persona, and an optional `compatibility.soft` criteria list. Profile
  data is treated as untrusted data.
- Decision policy: `compatible` continues to ranking; `incompatible` skips;
  `unclear` allows the like to proceed; unavailable service, timeout, or
  malformed/invalid response stops the run fail-closed with a new
  `compatibility_failed` stop reason and sends no like.
- Add a required, strictly validated `compatibility` config object with
  `model`, `timeout_sec`, and `soft` (non-empty strings, list may be empty);
  missing or invalid settings fail startup before any device interaction.
- Cache validated compatibility verdicts in the existing local result cache,
  keyed by profile content and compatibility configuration, with the same
  best-effort and corruption-tolerant behavior as ranking/opener entries.
- Record compatibility decision details (`source`, `verdict`, `evidence`,
  `reason`) in live-run profile audit records; compatibility-skipped profiles
  use the existing `skipped` terminal status and Skip flow.
- Extend dry-run to evaluate and report compatibility before ranking/opener
  generation, and update config/README documentation.

## Capabilities

### New Capabilities
- `profile-compatibility`: hybrid profile compatibility gate (hard substance-use rule, model fit verdict, strict response validation, decision and failure policy, compatibility configuration, and audit reporting).

### Modified Capabilities
- `discover-outreach`: skipping also covers compatibility rejections; profile audit records include compatibility fields; add `compatibility_failed` stop reason.
- `profile-result-cache`: cache validated compatibility verdicts alongside ranking and opener results and adjust the cache-scope requirement.

## Impact

- `hinge_auto/runner.py`: config parsing/validation, compatibility gate in live
  runs and dry-run, stop reason, audit integration, counts.
- New pure compatibility module(s) for hard-rule evaluation, prompt building,
  strict verdict parsing, and decision policy.
- `hinge_auto/result_cache.py`: compatibility cache keys, read/write, cleanup.
- `hinge_auto/audit_log.py`: optional compatibility record fields.
- `hinge_auto/location.py` or shared model-client reuse for text-only OpenCode
  compatibility calls.
- `config.json` and `README.md`: new required `compatibility` block and initial
  `soft` criteria.
- Existing tests plus new unit/integration coverage for rules, verdict parsing,
  caching, audit logging, dry-run/live behavior, and fail-closed stops.
