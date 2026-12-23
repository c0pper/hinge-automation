# Design

## Context

The project is a greenfield OpenSpec root with no application code yet. See `proposal.md` for motivation.

Environment facts observed on the connected phone:
- OnePlus 9 Pro (`LE2123`), 1080×2412, online via adb; Hinge `co.hinge.app` foreground on Discover.
- Discover exposes accessibility nodes with text and content-desc: profile name (`Mariana`), prompt content (`Prompt: … Answer: …`), and controls (`Like photo`, `Skip Mariana`, `Save Mariana's profile for later`, `Undo last skip`, `More`, filter and tab labels).
- The like → comment → send sheet and the out-of-likes/subscription screen have not been observed yet.
- `events-app/.agents/skills/android-visual-pass/scripts/ui.py` already proves `uiautomator dump` + label-based tap works on this device; its approach is adapted, not imported, so this project stands alone.

## Goals / Non-Goals

**Goals:**
- Deterministic, inspectable run loop driven only by visible UI state.
- Pure, offline-testable logic for qualification, opener rendering/rotation, and screen-state recognition.
- Fail closed: any screen or state the driver does not recognize stops the run without speculative taps.

**Non-Goals:**
- No OCR or image recognition; accessibility text/content-desc is the only input.
- No account login, preference changes, notification handling, or device unlocking.
- No LLM or network calls.
- No match/chat screens.

## Decisions

### Python 3 standard library only
- Use `argparse`, `json`, `re`, `unicodedata`, `subprocess`, `unittest`. Avoids dependency setup on a fresh project and keeps the adb layer transparent.
- Config in `config.json` rather than YAML/TOML to stay within the standard library (for example `json` with no extra parser dependency).

### Label-based UI driving, not coordinates
- Parse the `uiautomator dump` XML into visible nodes (text, content-desc, bounds centre), same model as `ui.py`.
- Tap nodes by label/content-desc patterns, never hard-coded coordinates. Screen dimensions and profile layouts vary, and content-descs already identify profile actions.
- Poll for expected state changes with a timeout instead of fixed sleeps; keep a short configurable settle delay between actions.

### Run as an explicit state machine
- States: `preflight` → `discover-profile` → `stop-check` → classify → (`skip` | compose → send → verify) → repeat.
- Stop checks run first on every dump: out-of-likes/subscription prompt, run cap, unknown screen.
- Unknown state or unexpected dialog → save screenshot and exit non-zero; no dismissal attempts.
- Screenshots on stop saved under `artifacts/` (created on demand).

### Qualification and configurable signal set
- Normalize visible profile text with Unicode NFKD, strip combining marks, casefold.
- Word/phrase signals match as whole tokens (`(?<!\w)…(?!\w)`); emoji match directly.
- Signal lists live in `config.json` as separate groups (`italian_words`, `italy_references`, `italian_cities`, `flags`). Default Italian word list avoids ambiguous English-colliding words such as `per`, `con`, `non`, `e` to reduce false positives.
- Profile text extraction excludes known chrome labels (tabs, filters, nav, action buttons); only profile content (name, prompt question/answer text, bio fields) is classified. The profile name itself counts as visible text.

### Opener rendering and rotation
- Openers are strings in `config.json` with optional `{name}`, `{detail}`, `{topic}`.
- Profile fields: `name` from the visible profile name; `topic` from the prompt title before "Answer:"; `detail` from a short trim of the prompt answer (first sentence/clause, capped length).
- A template is eligible only if every placeholder it uses has a non-empty value. Selection walks the pool from a persistent cursor, picks the next eligible template, and leaves the cursor after it. If none are eligible the run stops rather than sending an empty/incomplete comment.
- Initial pool: the eight invented openers to be replaced later by the user's sample.

### Module layout and seams

```
hinge_auto/
  ui.py        adb wrapper + uiautomator XML → nodes, tap/type/screenshot
  states.py    classify current screen + stop conditions from nodes
  signals.py   normalization + Italian-signal match
  openers.py   template eligibility, render, cursor rotation
  runner.py    loop, counters, stop reason, summary
  cli.py       `python -m hinge_auto [--dry-run] [--max N] --config config.json`
config.json
tests/         unittest suites with recorded/synthetic node fixtures
```

- `ui.py` is side-effecting; `states.py`, `signals.py`, `openers.py`, and loop decisions in `runner.py` are pure functions over node lists/results so tests need no phone.
- UI selectors for the unobserved like/comment/send/limit screens are centralised as named pattern sets in `states.py`, derived from a real screenshot/dump before the first live send.

### Dry run and gated live rollout
- `--dry-run` runs preflight + observe + classify + opener selection and prints the report; it issues no `input` calls.
- This change ends at device dry-run verification. Live rollout (supervised `--max 1` run, selector finalization from real dumps, full run) is tracked in the follow-up change `finalize-hinge-discover-selectors`.

## Risks / Trade-offs

- **[Unknown comment-sheet/paywall labels]** → Map them from a real device dump before any live send; keep selectors in one module with tests updated from that dump; unknown screen stops the run.
- **[Tapping Like might commit immediately]** → Verify the like/comment flow in a supervised `--max 1` session with the user present; never send unattended before that.
- **[English false positives from broad OR-list]** → Whole-word matching and an Italian word list chosen to exclude English-homograph words; keep lists configurable; dry-run makes classifications visible for tuning.
- **[Hinge ToS / account restriction]** → Explicit documented risk accepted by the user; dry-run default for first runs, configurable cap, no evasion or anti-detection behaviour.
- **[Stale/duplicate uiautomator dumps or animations]** → Poll until expected labels appear, fail closed on timeout; re-dump before every action.
- **[Screens with personal data in dumps/screenshots]** → Screenshots are written only on stop under `artifacts/` and not committed; tests use synthetic fixtures.

## Migration Plan

No existing code or data to migrate. Rollout for this change:
1. Implement modules and tests with synthetic nodes.
2. Run `--dry-run` on the phone; tune the Italian signal lists on real Discover profiles.

Follow-up changes (not part of this change):
- `finalize-hinge-discover-selectors`: supervised `--max 1` run, real selector capture, full run to the limit boundary.
- `adopt-proven-opener-sample`: replace the invented opener pool with the user's sample.

Rollback: nothing is deployed or persisted besides local files and `artifacts/`; remove the new project files to roll back. Account-side actions already sent cannot be undone by the tool.
