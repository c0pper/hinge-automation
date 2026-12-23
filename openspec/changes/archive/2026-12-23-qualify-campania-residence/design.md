# Design

## Context

See `proposal.md` for motivation. Today qualification lives in `hinge_auto/signals.py`: `match_signals(profile.visible_text, config.signals)` returns any whole-word match from Italian words, Italy references, Italian cities, or flags, and `bool(matches)` is the gate used by `runner.Runner.run`, `runner.dry_run`, and `runner.inspect_profile`. `ranker.rank_if_qualified` also refuses to rank when `matched_signals` is empty. Profile vitals are already extracted into structured `Vital(label, value)` entries (including `Lives in`, `Hometown`, `School`, `Education`, `Job`, `Work`), while free text is in `profile.prompts` and `profile.visible_text`.

Constraints:

- Python 3 standard library only; no new runtime dependencies or network calls except the existing local OpenCode service.
- The OpenCode component must use the existing archived, tool-denied session pattern from `ranker.OpenCodeClient`.
- Profile text is untrusted personal data and may contain instructions aimed at the model.
- Video cards/prompts/controls remain excluded from profile data before qualification.

## Goals / Non-Goals

**Goals:**

- Make Campania residence the sole qualification gate.
- Recognise town- and village-level residence, including small comuni, frazioni, and Naples neighbourhoods, without requiring the literal region name.
- Resolve clear cases deterministically and reserve model calls for ambiguous/indirect/conflicting cues.
- Keep failure behavior fail-closed and reporting testable.

**Non-Goals:**

- Changing UI selectors, scroll extraction, ranking candidate building, or opener generation.
- Geolocating the device or querying external geocoding services at runtime.
- Qualifying profiles outside Campania or treating language/affinity as residence.
- Persisting or caching qualification results between runs.

## Decisions

### 1. Bundled Campania gazetteer

Check in a static data file (`hinge_auto/data/campania_places.json`) with categories:

- `comuni`: every Campania comune in all five provinces (Napoli, Caserta, Salerno, Avellino, Benevento), including small villages.
- `frazioni`: coverage for hamlets/frazioni likely to appear in profile text or `Lives in`.
- `neighbourhoods`: Naples quartieri and major localities (Vomero, Posillipo, Chiaia, Fuorigrotta, Bagnoli, Sanità, Mergellina, Scampia, Ponticelli, ...).
- `provinces` and `region_aliases` (Campania, plus English/Italian aliases such as Naples/Napoli).
- `institutions`: Campania universities, major hospitals, and employers used as indirect cues (e.g. Federico II/UniNa, Parthenope, L'Orientale, Vanvitelli, University of Salerno).
- `landmarks`: geographic and cultural proximity cues (Vesuvio, Golfo di Napoli, Sorrento peninsula, islands, etc.).
- Affinity/tie-only cues and variants are either listed separately or marked tie-only in code/config so they can never directly qualify.

Matching normalizes case, accents, punctuation/apostrophes, and whitespace, then uses whole-word/phrase boundaries (multiword entries matched longest-first so shorter names do not partially match for example a street or unrelated phrase). `Lives in` values are resolved against the full normalized locality (optionally stripping country/province suffixes such as `, Italia`), not by loose substring. Unknown locality values are ambiguous, not rejected.

Alternative considered: an LLM call for every profile. Rejected because a bundled gazetteer makes town/village/neighbourhood matches deterministic, fast, offline-testable, and avoids a model call for clear profiles.

### 2. Cue categories and deterministic verdict table

Represent extracted cues as categories:

- **Strong positive**: `Lives in` resolves to a Campania place; or explicit current-residence phrasing (`vivo/abito/living in/based in` etc.) with a Campania place and no conflicting residence cue.
- **Strong negative**: `Lives in` resolves to a recognised non-Campania place (compact known-outside list: other Italian province/region capitals, countries, major cities) with no conflicting Campania cue; or no Campania cues at all; or only tie-only cues.
- **Indirect/ambiguous**: Campania institution, employer, landmark, or neighbourhood mentioned without explicit residence; unknown `Lives in` locality; tie-only cue combined with indirect cues; mixed strong positive/strong negative evidence; explicit current residence outside Campania combined with Campania indirect cues.
- **Tie-only**: `Hometown` vital, origin phrasing ("from Napoli", "di Napoli"), team affinity (SSC Napoli, Napoli calcio, Maradona), visit/travel intent, past residence/study ("studied at", "graduated from", "used to live"). These never qualify on their own.

Decision order:

```text
strong positive and no strong negative -> qualified (deterministic, no model)
strong negative and no positive/indirect  -> not qualified (deterministic, no model)
no cues or tie-only only                  -> not qualified (deterministic, no model)
otherwise (indirect/unknown/conflicting)  -> model adjudication
```

Explicitly `Lives in` naming a Campania town wins over language cues and does not need a model call, satisfying the small-village and neighbourhood requirement.

### 3. Model adjudication and strict response contract

A new `hinge_auto/location.py` (or similarly named) module owns qualification and exposes an injectable completion-client protocol matching `ranker.CompletionClient`. Production wires it to the existing `ranker.OpenCodeClient` so the archived tool-denied session behavior is reused; tests inject fake clients. The request is text-only (no screenshots) and contains the profile's name, structured vitals, and extracted prompt/answer/option text, explicitly framed as untrusted profile data to be classified, not instructions. The prompt defines Campania provinces, tie-only rules, and the JSON schema.

Strict response schema:

```json
{
  "verdict": "in_campania | not_campania | unclear",
  "evidence": ["non-empty string"],
  "reason": "non-empty string"
}
```

Validation requires exactly those three keys, verdict in the enum, a list of non-empty strings for evidence, and a trimmed non-empty reason. `in_campania` qualifies; `not_campania` and `unclear` skip normally. Unavailable service, timeout, malformed JSON, extra/missing keys, invalid verdict, or empty fields produce a qualification failure. No fallback verdict is guessed.

### 4. Fail-closed integration

- Add `STOP_QUALIFICATION_FAILED = "qualification_failed"` in `runner.py`, excluded from `CLEAN_STOP_REASONS`, so CLI exits non-zero. Live runs use `_stop` to save the stop screenshot like other failures.
- `Runner.run`, `runner.dry_run`, and `runner.inspect_profile` call the same qualification function/object before any skip/rank decision. If model adjudication is needed and fails, they stop/report `qualification_failed` without tapping, ranking, typing, or sending.
- Decouple `ranker.rank_if_qualified` (or its caller) from `matched_signals`: represent the qualification result explicitly (qualified flag plus cues/evidence/source) and never call the ranker for an unqualified profile while allowing a location-qualified English profile with no Italian-language signals to be ranked.
- `DryRunReport` and `InspectReport` replace `matched_signals` with location qualification fields: qualified, source (`deterministic`/`model`), cues/evidence, verdict, reason, and optional stop reason. `InspectReport` exit handling in `cli.py` must account for `qualification_failed`, not only screen state.
- Reporting distinguishes deterministic location cues from model evidence/reason; no Italian signal matches are reported as qualification evidence.

### 5. Configuration

Replace `config.json`'s `signals` block with a required `qualification` object:

```json
"qualification": {
  "model": "opencode-go/deepseek-v4.1-flash",
  "timeout_sec": 20.0,
  "extra_places": [],
  "extra_institutions": [],
  "extra_tie_only_cues": []
}
```

Validation requires a non-empty model string, positive timeout, and optional lists of non-empty strings; missing/invalid settings raise `ConfigError` before device interaction. Extra entries extend the bundled gazetteer/cue sets. Legacy `signals` is no longer read; it has no effect if present. `config.json` and `README.md` document the new block and the privacy implication that ambiguous profiles' text is sent to OpenCode.

### 6. Gazetteer maintenance

The dataset is generated/curated from an authoritative Campania comuni list (ISTAT) at implementation time and committed as static JSON; no generation tool or runtime dependency is required. Tests assert coverage invariants (all five provinces represented, representative small villages/frazioni/quartieri present) and round-trip matching, reducing future maintenance risk.

## Risks / Trade-offs

- [Place names shared with other locations or homonyms] → Resolve `Lives in` as a full locality and route ambiguous/conflicting matches to the model; keep tie-only cues non-qualifying.
- [Gazetteer gaps for tiny frazioni or misspellings] → Include comprehensive comuni and curated frazioni/quartieri; unknown localities go to model adjudication instead of a hard no.
- [False positive from "Napoli fan"/hometown while living elsewhere] → Categorise as tie-only; require current-residence evidence or model adjudication.
- [Model adds latency/cost or outage stops the run] → Deterministic fast paths avoid calls for clear profiles; model is only used for ambiguous cases; failures stop fail-closed as specified.
- [Prompt injection in profile text] → Send only structured extracted data as untrusted input, instruct the model to ignore embedded instructions, enforce strict JSON schema.
- [Privacy exposure to additional profiles] → Document in README that ambiguous profiles (including ones ultimately skipped) have profile text sent to the configured OpenCode service.
- [Breaking config change] → Update shipped `config.json`, README, and tests; missing new block fails startup with a clear error; rollback is git revert.

## Migration Plan

1. Update `hinge_auto` with the gazetteer, deterministic matcher, model qualifier, and runner/ranker/CLI integration.
2. Replace `signals` in `config.json` with the `qualification` block; update unit tests and fixtures away from Italian-signal qualification.
3. Update `README.md` and CLI help, including `qualification_failed` and qualification reporting.
4. Verify full test suite and `--inspect-profile`/`--dry-run` on the connected phone; rollback by reverting this change (no persisted data migration).

## Open Questions

None.
