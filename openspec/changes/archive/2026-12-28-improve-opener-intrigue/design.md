# Design

## Context

See `proposal.md` for why this change is needed and the spec deltas for the
required behavior. The current opener path is:

1. `runner.config_from_dict` validates `openers` and `sender` through
   `openers.parse_opener_examples` and `openers.parse_sender_persona`.
2. `openers.build_opener_prompt` serializes the full non-video profile context,
   selected prompt, ranking reason, sender persona, and inspiration examples.
3. `ranker.ProfileRanker.write_opener` calls the local OpenCode service and
   validates strict JSON with one `opener` string up to 255 characters.
4. `result_cache.ModelResultCache` wraps live/dry-run calls with content-
   addressed cache keys; `result_cache.opener_key` includes the sender payload,
   inspiration examples, selected prompt, photo description, ranking reason,
   model, and prompt-template version.

Live-run profile records are stored in SQLite (`profiles` and `runs` tables)
with vitals, non-video prompts, selected prompt, ranking, and generated opener.
Recent records contain the full prompt list; historical JSONL-imported records
may lack it. The offline replay must run locally from a read-only snapshot and
must not interact with the VM or device while a run is active.

## Goals / Non-Goals

**Goals:**

- Change the opener generation policy without changing the device like/send
  flow or existing fail-closed response validation.
- Make sender hooks first-class, strictly validated configuration data.
- Invalidate stale opener cache entries without discarding valid ranking cache
  entries.
- Add a testable, read-only offline replay command that selects the latest seven
  complete confirmed-sent profiles from a supplied SQLite snapshot and writes
  blind single-choice pairs plus a separate answer key.

**Non-Goals:**

- Automating outcome capture from Hinge, live A/B experimentation, reply/match
  attribution, dashboard changes, or statistical thresholds.
- Reading the VM database automatically or modifying the VM while a run is
  active.
- Adding hard validation that rejects punctuation or soft length violations;
  those remain prompt-level style rules so a model style slip does not stop a
  live run with `opener_generation_failed`.
- Changing the compatibility gate, ranking prompt, profile extraction, or race
  conditions.

## Decisions

### `sender.hooks` is required, non-empty, and part of the sender payload

Add `hooks` to `SENDER_PERSONA_KEYS`, `SenderPersona`, validation, and
`to_payload()`. Require a non-empty list of non-empty strings using the same
strict list validation pattern as `interests` and `tone`. Because the sender
persona is already serialized into the opener prompt and `opener_key`, hooks
automatically reach the writer and automatically change opener cache keys.

Update `config.json` with the ten confirmed hooks and update the
`use_my_details` policy to say that at most one hook may be used when it
naturally connects, while other interests/bio remain optional background. The
new required key is a breaking configuration change; old configurations fail
startup until hooks are added.

Alternative considered: derive hooks from existing `interests`/`bio`. Rejected
because those fields are broad and would produce resume-like or generic
reveals; the user explicitly chose dedicated hooks.

Confirmed hooks to add to `config.json` (operator-approved drafts; keep exact
Italian wording):

1. `Ho studiato traduzione e ora lavoro nell'AI. In pratica passo le giornate a spiegare alle macchine cose che avevo giurato di spiegare agli umani.`
2. `Al lavoro costruisco sistemi che capiscono il linguaggio, a casa ricamo a mano. Non ho ancora deciso quale delle due cose mi renda più nerd.`
3. `Il mio problema con i progetti personali è che ne inizio sempre uno nuovo prima di finire quello che mi incuriosiva ieri.`
4. `Il mio modo di staccare dal lavoro passa spesso dalla cucina. Almeno lì i sistemi li assaggio.`
5. `A Guitar Hero in modalità esperto ci gioco così tanto che quando guardo fuori dallo schermo vedo tutto ondulato.`
6. `Le serate giochi con gli amici sono la mia idea di uscita riuscita. Se posso scegliere, scelgo quasi sempre quelle.`
7. `Studio giapponese a fasi alterne. Ci sono periodi in cui ci sto dentro, poi sparisco e faccio finta che riprenderò domani.`
8. `Il mio Netflix personale si chiama Jellyfin.`
9. `Ho quasi perso la coincidenza tra due voli per il poco tempo tra l'arrivo e la partenza.`
10. `Per lavoro sono arrivato fino al confine ucraino.`

### Update the writer prompt in `build_opener_prompt`, not the transport or validation

Keep `ProfileRanker.write_opener`, `OpenCodeClient`, and
`parse_opener_response` behavior intact. Update the prompt instructions and
tests to cover:

- Warm cheeky banter ceiling, at most one harmless tease/assumption about
  choices, tastes, or behavior; never identity, appearance, intelligence, or
  sensitive traits.
- Anchor on the selected prompt plus up to two supporting profile details woven
  into one coherent observation; no inventory of the profile. React to the
  selected prompt's specific answer, options, or photo content, including its
  joke, challenge, or invitation, rather than only its topic; respond to any
  actual ask instead of changing the subject.
- Expose hooks prominently as `preferred_sender_hooks` in the trusted style
  payload. Prefer one fitting sender hook over generic interests/job/bio;
  treat hooks as raw notes to rewrite in fresh natural phrasing, never copy
  them verbatim or near-verbatim, and integrate the hook into the selected-
  prompt reaction rather than appending a separate sentence. Omit sender
  details if no hook fits, never force other sender details, never alter or
  invent hook specifics, and never invent shared history.
- One short sentence preferred, at most two brief sentences, soft target <= 150
  characters (existing 255 hard cap remains), default to a statement or
  playful claim rather than a question, allow at most one question only when it
  is the strongest hook, no default template openings, no joke explanations.
- No quoting, repeating, echoing, or paraphrasing the recipient's prompt/answer
  text back.
- Minimal punctuation: no quotation marks, parentheses, em dashes, ellipses, or
  exclamation marks; commas only when needed.

Keep existing language, gender agreement, untrusted-profile-data, sensitive-
vital, no-go-topic, emoji, and style-example rules.

Alternative considered: reject punctuation or >150-character openers in
`parse_opener_response`. Rejected for now because it turns a style preference
into a run-stopping failure and risks false positives on ordinary punctuation.
The 255-character limit and strict JSON validation stay as the hard contract.

### Version opener cache keys separately from ranking

Add `OPENER_PROMPT_TEMPLATE_VERSION` and use it in `opener_key` instead of the
shared `PROMPT_TEMPLATE_VERSION`. Bump the opener version whenever the prompt
rules change (including the follow-up hook preference, selected-prompt
engagement, and statement-default tuning). The sender payload change (hooks)
already invalidates old opener keys, but the prompt rules also changed;
ranking keys should not be forced to miss merely because opener wording
changed.

Alternative considered: bump the shared `PROMPT_TEMPLATE_VERSION`. Simpler, but
it discards valid cached rankings and causes unnecessary model calls.

### Offline replay as a local CLI subcommand backed by a read-only SQLite connection

Add `python3 -m hinge_auto replay-openers` as a subcommand dispatched before
device preflight in `cli.main`, alongside `migrate-artifacts`. Interface:

- `--config PATH` (default `config.json`), validated normally so hooks/policy
  are loaded.
- `--db-path PATH` required, pointing to a local SQLite snapshot; never open the
  default live database implicitly for replay.
- `--count N` optional, default 7, non-negative integer.
- `--output-dir DIR` optional; default under `<artifacts_dir>/opener-replay/`
  with a timestamp subdirectory.

Open the snapshot using a SQLite read-only URI (`mode=ro`) rather than the
normal migration-capable opener, so replay cannot alter its schema or contents.
Do not instantiate `ModelResultCache`, `AuditLogWriter`, or any adb driver. Use
`ProfileRanker(OpenCodeClient(), model=config.ranker_model,
timeout_sec=config.ranker_timeout_sec)` directly; no cache wrapper is used.

Selecting the latest eligible profiles:

- Query `profiles` joined to `runs`, ordered by run start time descending and
  profile sequence descending.
- Filter in Python for `status == "sent"`, non-empty `opener`, non-empty
  recorded prompts, and a selected prompt resolvable by kind and topic (with
  selected-prompt answer/options/photo description used to fill details when
  needed). Skip incomplete, skipped, unsent, or unresolvable records and keep
  scanning until `count` eligible profiles are found.
- If fewer than `count` eligible profiles exist, proceed with the available
  records and report the shortfall. If none exist, fail before any model call.

Reconstruct `Profile` and selected `Prompt` from the recorded JSON; no screenshot
paths are available in audit records. For a selected photo prompt, use the
recorded validated `photo_description` as the fallback input and pass no image.
Use the historical opener only for the later comparison pair, never in the
challenger prompt. Use the recorded `ranking.reason` when present.

### Blind review artifacts

For each selected profile, call `write_opener` with the full recorded context,
the configured sender (including hooks), and configured inspiration examples.
Validate through the existing opener parser; any invalid/empty/overlong
response fails the replay run with a clear error and no fabricated opener.

Write two files in the local output directory:

- `review.md`: profile context and each pair with neutral labels A and B,
  randomized independently per pair. Include blank single-choice and optional
  note fields per pair. Do not display which side is historical/challenger and
  do not tally or decide a winner.
- `key.json`: mapping from pair number to run ID, sequence, side assignment,
  historical opener, challenger opener, selected prompt details, hook-overlap
  diagnostics (contiguous-token overlap score, matched hook, flag, and summary
  flagged count), and generation metadata. Hook overlap is reported only in
  the key, never on the blind review sheet. This file contains personal data
  and stays in the gitignored `artifacts/` tree unless the operator chooses
  another local path.

Inject the random side chooser in the replay module for deterministic tests;
use system randomness by default. The command never sends likes or opens a
device.

### Scope of files and tests

Likely affected modules: `hinge_auto/openers.py`,
`hinge_auto/result_cache.py`, `hinge_auto/cli.py`, new `hinge_auto/replay.py`,
`config.json`, `README.md`, and tests for config, openers, result cache, CLI,
and replay. Keep existing `ProfileAuditRecord` and live-run behavior unchanged;
offline replay reads existing schema without adding tables or columns.

## Risks / Trade-offs

- [Historical sent openers may be remembered by the reviewer] -> Review is a
  qualitative screen with randomized labels, not a blinded clinical trial; no
  automatic promotion threshold is claimed.
- [One challenger sample per profile has model variance] -> Treat the seven-pair
  review as directional screening; rerun or add samples only if results are
  ambiguous.
- [Banter or assumptions can land as rude/negging] -> Prompt limits to one
  playful tease about harmless choices/tastes and explicitly forbids identity,
  appearance, intelligence, and sensitive-trait targets; keep replay review
  manual.
- [Sender hooks can feel non-sequitur or braggy] -> At most one hook only when
  natural; existing grounding rule forbids forcing details or inventing shared
  history; hooks are true configured material.
- [More details can become a profile inventory] -> Hard prompt budget of anchor
  plus two supporting details in one observation, soft 150-character target.
- [Prompt-only punctuation/length rules may be ignored by the model] -> Replay
  surfaces violations before live use; avoid run-stopping hard rejection for
  soft style rules.
- [Old/importer profiles lack full prompts] -> Replay selects only recent
  records with complete context from the server snapshot; skips incomplete rows
  and reports if fewer than seven are available.
- [Replay output contains personal data] -> Default output lives under
  gitignored `artifacts/`, and source snapshots remain unchanged read-only; do
  not commit or share.
- [Breaking config schema] -> Update shipped `config.json` and docs in the same
  change; existing deployments need hooks added before restart.

## Migration Plan

1. Update code, config validation, shipped `config.json` hooks, cache template
   version, and tests while the active VM run remains untouched.
2. Do not deploy or sync to the VM until the operator confirms the running task
   is finished/safe; live behavior remains on the current version until then.
3. After the active run ends, take a read-only local copy of the server
   artifact database and run `replay-openers --db-path <snapshot> --config
   config.json`; review the generated `review.md` manually. No device or VM
   writes are needed for replay.
4. If the challenger is acceptable, deploy/sync when safe; stale opener cache
   entries miss via the new opener template version and hooks payload. Ranking
   cache entries remain reusable.
5. Rollback: restore the previous `config.json` without hooks and previous
   opener prompt/template version; old opener cache entries are not reused
   across the version change.
