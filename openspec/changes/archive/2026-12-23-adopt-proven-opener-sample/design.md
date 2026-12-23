# Design

## Context

See `proposal.md` - Why. The base change stores openers in `config.json` and implements placeholder eligibility, rendering, and cursor rotation in `hinge_auto/openers.py`. The only deferred item is the wording of the pool itself.

## Goals / Non-Goals

**Goals:**
- Make the proven sample the canonical opener and derive a few same-voice variants.
- Keep the pool valid under the existing placeholder rules and keep context-free fallbacks.

**Non-Goals:**
- No changes to selection/rotation logic, placeholder semantics, or specs.
- No language or tone rewrite beyond what the sample implies.

## Decisions

### Config-only pool replacement
- The opener list in `config.json` is the single source of truth; `hinge_auto/openers.py` is not touched unless a config validation test reveals a need.
- Put the proven sample verbatim in the pool as the first opener, then variants that reuse its structure with `{name}`, `{detail}`, or `{topic}` where they read naturally. Do not force placeholders into a fixed-wording sample.
- Keep at least two context-free openers so profiles with no extractable prompt detail still get a complete comment (the base pool currently has openers 4 and 7 for this).
- Language follows the sample; mixed Italian/English variants are acceptable if the sample is mixed.

### Config tests instead of behavior tests
- Existing opener behavior tests use their own fixtures and stay unchanged.
- Add a config-level test that loads `config.json`, verifies every opener only uses whitelisted placeholders (`name`, `detail`, `topic`), verifies at least two openers have no placeholders, and checks rotation across the configured pool produces distinct consecutive openers.

## Risks / Trade-offs

- **[Sample wording may sound copied if sent verbatim repeatedly]** → rotation across variants means the same opener is not reused until the pool cycles.
- **[Sample could reference a field not available on a profile]** → keep context-free fallbacks and the existing eligibility skip; validate placeholders in tests.
- **[Tone may not fit every profile language]** → preserve the sample's language and note in README how to add or remove openers.

## Migration Plan

1. Capture the sample from the user.
2. Replace `config.json` openers, update tests and README.
3. Verify with unit tests and a phone `--dry-run`.

Rollback: restore the previous `config.json` openers and README section; no data or device state involved.
