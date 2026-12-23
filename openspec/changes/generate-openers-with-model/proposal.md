# Proposal

## Why

The current static opener pool can only produce prewritten templates and rotated lines, so comments are not tailored to the selected prompt. A model-generated opener in the user's proven voice produced a more specific, natural comment for the selected prompt (for example, reacting to a Shrek-themed surprise-party answer), and the user wants that behavior for every qualified profile.

## What Changes

- Generate every outgoing opener with the configured OpenCode Go model from the selected prompt's details and profile context, using the proven opener examples in `config.json` as style inspiration.
- Replace static opener rendering, placeholder eligibility, and opener rotation with strict model-response validation and a dedicated fail-closed stop reason when generation fails.
- Require the selected prompt generation input to include its topic, answer/options, and photo visual description when applicable.
- Add model-writer tests, update config-level tests, and update `README.md` for model-generated openers and the new opener inspiration config semantics.

## Capabilities

### New Capabilities

- `opener-generation`: Model-generated opener creation from the selected prompt and proven inspiration examples, including strict result validation, dry-run reporting, and fail-closed failure handling.

### Modified Capabilities

- `discover-outreach`: Static configurable opener pool and opener rotation requirements are removed; like delivery and dry-run now use a model-generated opener per qualified profile.
- `prompt-ranking`: The chosen prompt's fields and optional photo visual description feed opener generation instead of template placeholder rendering.

## Impact

- Requires existing `prompt-ranking` and `discover-outreach` implementation.
- Touches `config.json` (opener examples become inspiration only), `hinge_auto/openers.py`, `hinge_auto/ranker.py`, `hinge_auto/runner.py`, `hinge_auto/cli.py` help text, tests, and `README.md`.
- Adds an extra OpenCode model call per qualified profile after ranking; failures stop the run with `opener_generation_failed` and send no like.
- No change to profile extraction, ranking selection, UI selectors, or the `profile-extraction` spec.
