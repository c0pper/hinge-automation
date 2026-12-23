# Proposal

## Why

The current qualification gate passes any profile containing an Italian word, Italy reference, Italian city, or flag, so an Italian speaker in Berlin qualifies while a profile in Naples with English-only text depends on incidental token matches. The user wants likes sent only to profiles whose current residence is in the Naples area (Campania-wide), using town, village, neighbourhood, university, job, or other location cues rather than language alone.

## What Changes

- **BREAKING** Replace Italian-signal qualification with a sole Campania residence gate. Italian words, Italy references, Italian cities, and flags no longer qualify a profile.
- Add deterministic location qualification using a bundled Campania gazetteer covering all Campania comuni (including small villages), frazioni, Naples neighbourhoods/quartieri, province and region names, aliases, and Campania institution/landmark cues. Recognise `Lives in` values naming any Campania town or neighbourhood, explicit residence/proximity phrasing, and clearly non-Campania locations.
- Treat tie-only cues (hometown, origin, team affinity, visits, past study) as non-qualifying on their own.
- Add a small text-only LLM adjudication path for ambiguous/indirect/mixed cues (university, job, landmark, neighbourhood mention, conflicting locations) using the existing OpenCode service, strict JSON validation, and fail-closed `qualification_failed` handling. Valid "not Campania" or "unclear" verdicts skip normally.
- Replace the `signals` block in `config.json` with location-qualification configuration and update reporting from matched signals to location cues/verdict/evidence. `--inspect-profile` uses the same qualifier, including model adjudication when ambiguous.
- Decouple ranking invocation from non-empty Italian signal matches so any location-qualified profile can be ranked even with no Italian-language cues.
- Update `config.json`, `README.md`, CLI help, and tests.

## Capabilities

### New Capabilities

- `location-qualification`: Deterministic Campania residence qualification, gazetteer coverage for towns/villages/neighbourhoods, tie-only handling, ambiguous-cue model adjudication with strict validation, fail-closed errors, configuration, and reporting.

### Modified Capabilities

- `discover-outreach`: Italian-signal qualification requirement removed; dry-run reports location qualification evidence and `qualification_failed` failures.
- `prompt-ranking`: Ranker invocation is gated on location qualification rather than non-empty Italian signal matches.
- `profile-extraction`: Read-only inspection reports location qualification/evidence and may invoke ambiguous-path model adjudication.

## Impact

- Replaces `config.signals` with location-qualification settings and updates `config.json`; existing signal-based configs become obsolete.
- Adds a bundled Campania gazetteer data set and qualification/model-adjudication code; `hinge_auto/signals.py` matching is replaced or retired.
- Touches `hinge_auto/runner.py`, `hinge_auto/ranker.py` (or a new qualifier module), `hinge_auto/cli.py`, `README.md`, and tests/fixtures.
- Adds a non-clean `qualification_failed` stop reason; profile text for ambiguous profiles may be sent to the existing OpenCode service even when the profile is ultimately skipped.
- No change to UI selectors, profile extraction mechanics, prompt ranking logic, or opener generation logic.
