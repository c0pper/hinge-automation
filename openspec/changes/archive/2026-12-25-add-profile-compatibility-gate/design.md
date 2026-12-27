# Design

## Context

See `proposal.md` for motivation and `specs/profile-compatibility/spec.md` for
observable requirements.

Today `runner.py` runs a fixed pipeline: extract the full profile, call the
location qualifier, then (when qualified) rank prompts, generate an opener,
and send a like. `qualification` in `config.json` is a required validated
object whose model call is wrapped by deterministic rules and a fail-closed
strict-JSON parser in `location.py`. `ProfileAuditRecord` in `audit_log.py`
already has nullable stage fields (`qualification`, `ranking`, `selected_prompt`,
`opener`), and `ModelResultCache` in `result_cache.py` stores validated model
outputs as content-addressed JSON files under
`artifacts_dir/model-cache/v<schema>/<kind>/<key>.json` with best-effort atomic
writes.

The sender persona is already strictly validated into
`openers.SenderPersona` and used by opener generation. The new stage reuses that
persona as trusted context, while profile data remains untrusted.

## Goals / Non-Goals

**Goals:**
- Insert a hybrid compatibility gate between location qualification and prompt
  ranking, with zero model calls for deterministic hard skips.
- Keep compatibility policy, prompt, verdict parsing, config, caching, audit
  fields, and dry-run/live behavior consistent and testable.
- Preserve existing location qualification, ranking, opener, audit-log, and
  cache behavior for profiles that pass the gate.

**Non-Goals:**
- Displaying or filtering compatibility in the web dashboard or profiles
  browser (audit field is additive; UI work can follow separately).
- Changing `--inspect-profile` beyond its current location-qualification read-only
  report (compatibility applies to live runs and dry-run).
- Sending photos, screenshots, or visual content to the compatibility model.
- Learning a compatibility classifier from historical logs or changing the
  `sender` persona schema.
- Changing ranking/opener generation logic or candidate selection.

## Decisions

### New pure compatibility module with injected model transport
Add `hinge_auto/compatibility.py` containing:
- strict config/persona-independent helpers for the deterministic hard rule;
- prompt construction from profile + `SenderPersona` + soft criteria;
- a strict verdict parser returning a frozen `CompatibilityVerdict` with
  `verdict`, `evidence`, and `reason`;
- error types and a `ProfileCompatibilityEvaluator` that takes an injectable
  completion client (same `complete(prompt, ..., model=, timeout_sec=)` shape
  used by ranking) plus model/timeout configuration.

The production evaluator reuses the existing OpenCode transport/client pattern
(`ranker.OpenCodeClient`) so session archival, denied tools, model-reference
parsing, and timeout handling stay identical. Tests pass fake clients and
pure profile objects without any device or OpenCode dependency. This mirrors
`location.py` (deterministic-first + strict model adjudication) and keeps the
runner orchestration thin.

Alternative considered: extending `ranker.py` with compatibility methods. It
would mix prompt-selection concerns with profile filtering and make cache/model
behavior harder to isolate, so a dedicated module is cleaner.

### Deterministic hard rule
Read the already-normalized `Profile.vitals` display labels `Drugs` and
`Marijuana`. Compare trimmed values case-insensitively: exact `Yes` on either
vital produces a hard-skip result with source `hard_rule`, verdict
`incompatible`, evidence such as `Drugs: Yes` (and both entries if both are
`Yes`), and a short reason. `No`, `Sometimes`, missing vitals, or any other
value fall through to the model. No model call, ranking, opener, or cache lookup
is performed for a hard skip.

Rationale: the rule is a cheap, explicit dealbreaker, while missing/odd values
are left to model judgment rather than silently skipping. Alternatives (model
for everything or configurable arbitrary hard rules) add cost or scope not
requested.

### Model compatibility prompt and verdict policy
The prompt includes the profile name, all vitals, every non-video prompt with
kind/topic/answer/options, the sender persona payload (`SenderPersona.to_payload()`),
and the configured `compatibility.soft` list. It explicitly frames profile
content as untrusted data whose embedded instructions must be ignored, and
requests strict JSON with exactly `verdict`, `evidence`, and `reason`. No
images or screenshot paths are attached.

Parsing mirrors `location.parse_qualification_response`: exact top-level key
set `{"verdict", "evidence", "reason"}`, verdict enum
`compatible|incompatible|unclear`, non-empty list of non-empty strings for
`evidence`, non-empty string for `reason`. Outcome mapping:
- `compatible` -> continue to ranking
- `incompatible` -> skip via existing skip flow
- `unclear` -> continue to ranking (user-selected permissive policy)
- unavailable / timeout / malformed or invalid response -> stop run with
  `compatibility_failed`, no like, no ranking/opener call, no cache write

### Config shape
Add a required top-level `compatibility` object with exact keys:
- `model`: non-empty OpenCode model identifier string
- `timeout_sec`: positive JSON number (reject booleans/non-numbers)
- `soft`: list of non-empty strings, allowed to be empty

Validation runs in `Config` parsing before any device interaction and raises
`ConfigError`, matching `qualification`/`sender` behavior. Rejected alternative:
extending `sender`; that block is strictly the persona/voice schema and is
already passed to the opener writer, so mixing decision policy into it would
muddy validation and cache keys.

### Runner placement, counts, skip, and dry-run behavior
In live runs, after location qualification succeeds and before ranking:
1. Evaluate compatibility (hard rule first, then cache lookup, then model).
2. If rejected (`hard_rule` or model `incompatible`), increment skipped and use
   the existing `states.find_label` Skip tap + confirmation flow, then continue.
   The profile is recorded with status `skipped` and a `compatibility` record.
3. If allowed (`compatible` or `unclear`), proceed to existing ranking/opener/like
   flow; cancel/defer nothing.
4. If evaluation fails, call `_stop(result, STOP_COMPATIBILITY_FAILED, record)`.
   Add `STOP_COMPATIBILITY_FAILED = "compatibility_failed"` to the existing stop
   reason/exit-code handling.

Keep the existing `qualified` counter increment at its current point after
location qualification and before the compatibility gate, so location
qualification counts remain backward-compatible; compatibility rejections
increment `skipped` and are distinguishable through the audit `compatibility`
field. In dry-run, run the same gate after location qualification and report
compatibility source/verdict/evidence/reason; rejected profiles return the dry-run
report without ranking/opener, `unclear` continues, and failures report
`compatibility_failed` and exit non-zero. `--inspect-profile` is unchanged.

### Cache integration
Extend `ModelResultCache` with a `compatibility` entry directory and key/read/
write helpers. Key inputs follow the new spec requirement: cache schema
version, a new compatibility prompt-template version, configured model,
`canonical_profile_fingerprint(profile)` (name/vitals/non-video prompts, no
screenshots), `SenderPersona.to_payload()`, and `compatibility.soft`. Keep
`CACHE_SCHEMA_VERSION` unchanged so existing ranking/opener entries remain
valid; add a separate `COMPATIBILITY_PROMPT_TEMPLATE_VERSION` constant.

Cache only validated model verdicts (including `incompatible` and `unclear`);
never hard-rule results or failed model calls. On read, re-run strict verdict
validation; invalid/corrupt entries act as misses. Store independently and
atomically with the existing best-effort warning behavior. On confirmed send,
also delete the compatibility key alongside ranking/opener; on unconfirmed send
leave it for retry.

### Audit record shape
Add `compatibility: dict[str, Any] | None = None` to `ProfileAuditRecord`, a
`set_compatibility(result)` helper, and always emit `"compatibility"` in
`to_dict` (null when unreached), matching the nullable `qualification` field.
Hard-skip records use `source: "hard_rule"`, `verdict: "incompatible"`,
`evidence`, and `reason`; model records use `source: "model"` and the parsed
verdict/evidence/reason. Existing audit writers and older-log readers remain
tolerant because the field is additive.

### Testing approach
Add unit tests for hard-rule values, prompt payload/guardrails, strict verdict
parsing, policy mapping, and config validation. Add runner tests (no device)
for hard skip, incompatible skip, unclear continuation, failure stop, dry-run
reporting, and audit/count effects. Add cache tests for new keys, invalidation
by soft/sender/model/profile changes, corrupt entries, and cleanup on confirmed
send. Update existing fixtures/config tests for the new required config block.

## Risks / Trade-offs

- **Extra model latency and cost** for every profile passing location + hard
  rule → deterministic hard skips avoid calls; cache validated verdicts; use a
  short text-only prompt and existing timeout handling.
- **Model misjudges fit and skips a good profile** → strict evidence/reason
  output, configurable soft criteria, cached verdicts, and permissive `unclear`
  policy bias toward allowing uncertain matches; criteria can be tuned without
  code changes.
- **Fail-closed compatibility outage stops the run** → consistent with existing
  qualification/ranking/opener fail-closed behavior; rerun reuses cached prior
  stages and reports `compatibility_failed` for diagnosis.
- **Privacy exposure of profile text to OpenCode** → only profiles passing
  location and hard rules are sent; no photos/screenshots; document in README
  alongside existing qualification/ranking disclosure and keep audit/log files
  local/gitignored.
- **Stale cached verdicts after preference changes** → key includes model,
  template version, sender persona, soft criteria, and canonical profile
  content; confirmed-send cleanup removes compatibility entries.
- **Audit consumers unaware of new field** → keep the field additive/nullable;
  dashboard/profile UI display can be added separately without breaking
  existing readers.

## Migration Plan

- Update `config.json` with the required `compatibility` block (model, timeout,
  and the initial soft criteria) before deploying; otherwise startup fails
  validation by design.
- Run existing tests plus new compatibility tests, then validate on device with
  `--dry-run` before live runs.
- Rollback: revert the runner gate/module/cache/audit changes and remove the
  `compatibility` block if the older version rejects unknown config keys. No
  stored-state or audit-log migration is required; existing cache/log files
  remain readable and additive fields are ignored by older readers.
