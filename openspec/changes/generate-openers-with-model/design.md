# Design

## Context

See `proposal.md` - Why. The current pipeline ranks eligible prompts through `OpenCodeClient` / `ProfileRanker` in `hinge_auto/ranker.py`, then renders a static template chosen by `OpenerPool` in `hinge_auto/openers.py`. The runner and dry-run both reuse the validated ranking result, and the like flow expects a single comment string. The proven wording already exists in `README.md` and `config.json`; the exploratory DeepSeek call showed the configured OpenCode Go model can produce a fitting, prompt-specific Italian opener from those examples.

## Goals / Non-Goals

**Goals:**
- Produce one fresh model-generated opener per qualified profile after the prompt selection is validated.
- Reuse the existing OpenCode client, archived tool-denied session, model, and timeout configuration.
- Remove static placeholder rendering and rotation from the runtime path.

**Non-Goals:**
- No changes to ranking, extraction, selectors, like-flow UI automation, or the ADB typing path.
- No automatic language classifier or manual-approval step for generated openers.
- No new model provider or API-key handling; the configured `ranker_model` is used for both calls.

## Decisions

### Separate opener-generation model call after ranking
- Add opener generation as a second call on `ProfileRanker` (`write_opener`) using the same `CompletionClient`, model, and timeout, rather than folding an `opener` field into the ranking response.
- Rationale: the opener prompt stays focused on the selected prompt and style examples; ranking validation remains unchanged; failures get a distinct reason; and `--dry-run` can exercise the exact generation path.
- Alternative considered: one combined ranking+opener call. Rejected because it mixes concerns, complicates photo-description handling, and would make an opener error indistinguishable from a ranking error.

### Repurpose `config.openers` as inspiration examples
- Keep the existing config key to avoid a schema-key migration, but redefine it as a non-empty list of non-empty proven opener strings used only as style inspiration. Populate `config.json` with complete proven lines from the README table (excluding truncated captures).
- Remove placeholder-template validation and rotation semantics; no `{name}`/`{detail}`/`{topic}` substitution happens at runtime.
- Alternative considered: add a new `opener_inspiration` key. Rejected for a small single-user tool where a clear README/config update is enough; revisit if backward compatibility becomes important.

### Opener prompt carries selected prompt and profile context
- Build a dedicated prompt containing the profile name, selected prompt kind/topic/answer/options (and validated photo visual description where applicable), and the configured inspiration examples.
- Instruct the model to write one concise Italian opener in the same voice as the examples, reference the selected prompt, avoid copying examples verbatim, output ready-to-send text with no placeholders, and return strict JSON `{"opener": "..."}`.
- Require a single trimmed non-empty string; reject malformed JSON, missing/empty values, and unresolved `{placeholder}` syntax. No arbitrary length cap is imposed beyond the prompt's conciseness guidance.

### Fail closed with a dedicated stop reason
- Replace `no_eligible_opener` with `opener_generation_failed`. Any OpenCode timeout/unavailability or invalid opener response stops the run (and fails `--dry-run` non-zero) with no like sent and no fallback to configured examples.
- Implement prompt building and response parsing in `hinge_auto/openers.py` (replacing template/rotation code); `ProfileRanker.write_opener` orchestrates the model call. Runner and dry-run call the writer after validated ranking.

## Risks / Trade-offs

- **Model copies examples or outputs placeholder text** → Prompt explicitly forbids copying/placeholders; validation rejects unresolved placeholder syntax; tests cover malformed/placeholder responses.
- **Extra latency/cost per qualified profile** → Only qualified profiles trigger it; reuse the existing model/timeout; the run's like cap still limits volume and failures fail closed.
- **Model produces off-tone or wrong-language text** → Prompt supplies voice examples and Italian instruction; the user can verify with `--dry-run` before live runs.
- **Config semantics change is surprising** → Update `config.json`, `README.md`, and config tests; clearly document that `openers` are style examples only.

## Migration Plan

1. Update `config.json` opener entries to complete proven opener examples.
2. Replace template/rotation opener code with model prompt/validation and wire runner/dry-run to the writer; add `opener_generation_failed`.
3. Update tests, CLI help, and `README.md`; verify with unit tests and a phone `--dry-run`.

Rollback: restore previous `config.json` openers and the template-pool code path; no persistent device state is involved.
