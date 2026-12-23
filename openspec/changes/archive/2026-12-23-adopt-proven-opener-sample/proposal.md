# Proposal

## Why

The base automation ships with eight invented placeholder openers because the user's proven opener sample was not available during planning. Replacing them with wording that has actually worked on Hinge gives the automation a proven voice instead of generic lines.

## What Changes

- Record the user's proven opener sample verbatim once provided.
- Replace the invented default openers in `config.json` with the proven sample plus a small set of variants in the same voice, using only the supported `{name}`, `{detail}`, and `{topic}` placeholders, and keeping at least two context-free openers as fallbacks.
- Add config-level tests that every configured opener uses only supported placeholders, that at least two context-free openers exist, and that rotation works across the new pool.
- Update `README.md` with the opener section, provenance of the sample, and placeholder guidance.

No change to opener rendering, eligibility, rotation behavior, or the `discover-outreach` spec (`skip_specs: true`).

## Capabilities

### New Capabilities

None. This is a content/config replacement against existing `discover-outreach` behavior.

### Modified Capabilities

None.

## Impact

- Requires `add-hinge-discover-automation` to be implemented (specifically `config.json` and the opener tests).
- Touches `config.json`, opener config tests, and `README.md`.
- Blocked on receiving the user's opener sample; no code or device behavior change is expected.
- Independent of `finalize-hinge-discover-selectors`.
