# Design

## Context

See `proposal.md` - Why. Today `states.extract_profile()` parses one accessibility dump, keeps a single `topic`/`detail`, and mispairs prompts across cards. `classify_screen()` requires a visible `Like ...` control, so scrolled positions such as the vitals block classify as unknown. `ui.AdbDriver` has no gesture primitive, and the runner taps the first like control it finds. There is no ranking step.

The phone exposes Hinge profile cards as a single vertically scrollable page. Captured labels include:

- `Prompt: <topic> Answer: <answer>`
- `Prompt: <topic>` followed by `Option: ...` lines
- `Photo prompt: <title>` above a photo, with `Like photo prompt`
- `Video prompt: <title>` / video cards with volatile labels such as elapsed time
- vitals as `Age`, `Gender`, `Job`, etc. with values
- persistent chrome: `Save <Name>'s profile for later`, `Skip <Name>`, nav tabs, filter pills

The existing project is Python 3 standard library only and must stay runnable without phone access for tests. OpenCode Go exposes `opencode-go/deepseek-v4.1-flash` with text and image input through the local OpenCode service.

## Goals / Non-Goals

**Goals:**
- Pure, offline-testable parsing/stitching over ordered snapshots.
- Scroll extraction that is safe, bounded, and resilient to trailing or playing videos.
- Structured profile model that preserves existing opener placeholder behavior.
- Strictly validated DeepSeek/OpenCode ranking with fail-closed live behavior.
- Read-only inspection slice that ships and verifies extraction before ranking is wired into live actions.

**Non-Goals:**
- No video transcription, frame extraction, or video prompt ranking.
- No automatic opener generation from the ranker; existing opener templates remain the comment source.
- No general Hinge profile editing, swipe-left/right queue actions, or multi-profile batch extraction.
- No replacement of the existing Italian-signal qualification logic or opener rotation.

## Decisions

### Layered extraction

Add pure functions (new profile module or `states.py` additions) for snapshot normalization, stitching, and card parsing; keep device interaction in `ui.AdbDriver` and the scroll loop in `runner.py` or a thin extractor module.

- `ui.AdbDriver.swipe(start, end, duration_ms)` is the only new device primitive. The scroll loop calls it in a central content-safe zone away from heart, save, and skip controls.
- Before each scroll, classify the current dump for limit, composer, and send-confirmation overlays; abort extraction on any overlay without tapping action controls.
- Add a scroll-aware profile-page classification that accepts the page while a `Skip <Name>` or save/header marker is present even when no like control is visible (e.g. vitals section). Overlay states still take precedence.

Alternative rejected: reusing `classify_screen()` unchanged; it cannot pass through the vitals screen and would falsely stop mid-extraction.

### Card model and stitched profile

Represent a profile as ordered cards plus vitals:

- text prompt: topic, answer
- option prompt: topic, ordered options
- photo prompt: topic, associated photo card, screenshot reference
- video prompt/video: recognized for stitching/anchoring, excluded from extracted profile data and candidates
- vital fields: ordered key/value pairs

Parsing rules are driven by observed labels, not internal view hierarchy; cards are ordered by vertical bounds within each snapshot.

Stitching consecutive snapshots:
- Build an ordered token list per snapshot sorted by vertical position.
- Filter persistent chrome and volatile media labels from the stable content stream.
- Keep stable video labels only as internal overlap anchors if needed, then drop video cards before building `Profile`.
- Merge snapshots by overlapping sequence alignment, preserving duplicate occurrences with occurrence indexes; cards split across viewport edges complete across adjacent snapshots.

Alternative rejected: set-union of all seen labels; it loses order and breaks card grouping and split cards.

### Robust bottom detection

After each scroll, compute a stable-content signature that excludes chrome, media controls, and any volatile labels (elapsed time, mute/unmute, playback state). Stop when two consecutive scrolls add no new stable token, with a configured `max_scrolls` hard cap. Because trailing video playback changes only volatile labels, the stable signature repeats and extraction ends. If the cap is reached, report incomplete extraction rather than guessing.

Alternative rejected: raw dump equality; a playing video changes labels and prevents termination.

### Qualification over full non-video text

Build the qualification text from:
- profile name
- all text prompt topics, answers, and option texts
- all photo prompt titles
- vitals values and labels
- exclude chrome and all video-derived text

Pass the combined text through the existing `signals.match_signals()` unchanged.

### Inspect command and staged rollout

Add `--inspect-profile` to the CLI as slice 1: perform scroll extraction and print name, every prompt with kind/topic/answers/options, photo prompts with titles and screenshot paths, vitals, matched signals, and qualified yes/no. It uses scroll-only gestures and issues no taps, keys, typed input, or sends. It can optionally render the candidate fields for verification without calling the ranker.

Slice 2 connects the ranker to dry-run and live selection. This keeps extraction testable and usable on the phone before introducing network/LLM behavior into the send path.

### DeepSeek ranking through OpenCode

Create a ranker module with a small injectable interface so tests use a fake and production uses the local OpenCode service:

- Default model string: `opencode-go/deepseek-v4.1-flash` (configured in `config.json`).
- Discover the local service via the `opencode` CLI/service endpoint; call the OpenCode client/API to create an archived session with no tools and the configured model.
- Send one prompt containing: profile name, vitals, text prompts with options, and photo prompt cards with their titles and attached screenshot images. Ask for strict JSON with a candidate id order, selected id, reasons, and optional short visual description for photo prompts.
- Screenshots are captured during the extraction pass when each photo prompt card is most fully visible, stored under a temporary/gitignored directory, and removed after ranking.
- Validate the response strictly: JSON object shape, selected id exists in candidates, no duplicate/unknown ids, non-empty reason. Invalid or missing response aborts with a distinct ranking failure stop reason.
- No API key is stored in the repo; the local OpenCode service uses the user's existing Go subscription.
- Ranking is invoked only for profiles that already passed signal qualification.

Alternative rejected: direct DeepSeek HTTP calls with a separate API key; the user requested the OpenCode Go subscription path, and reuse of local auth avoids secret handling.

### Chosen prompt drives opener and target

`Profile.fields()` (or a selected-profile view) returns `{name, topic, detail}` from the chosen prompt only:
- topic = prompt title
- detail = shortened answer, first option / prompt summary for option prompts, or the ranker's validated short visual description for photo prompts

Like targeting records each card's own control type (`Like prompt`, `Like photo prompt`) and anchor label. During a live run the runner scrolls from the top of the profile until the selected card and its control are visible, then taps that control. If the card or its control cannot be located, stop with a fail-closed reason rather than using the first like control.

### Dry-run contract

Update the spec contract so read-only flows may use scroll-only gestures to reach content, while still forbidding taps, keys, text input, sends, and profile-data changes. Tests distinguish scroll gestures from action inputs in the fake driver.

## Risks / Trade-offs

- **[LLM latency/cost per qualified profile]** -> Only call ranker after qualification; one request per qualified profile; configure model and timeout.
- **[OpenCode service/API changes or outage]** -> Isolate behind injectable ranker interface; fail closed with distinct stop reason; slice 1 has no OpenCode dependency.
- **[Scrolling over video or interactive content triggers unwanted UI]** -> Swipe in safe central zone; check overlays/state after every scroll; abort on unexpected state.
- **[Stitching duplicates or misses repeated labels]** -> Preserve occurrence indexes and test overlapping, split, repeated-label, and trailing-video snapshots offline.
- **[Photo prompt card not fully visible in one viewport]** -> Capture screenshot when the card is most visible; ranker sees heading plus image; document limitation and add capture test fixture.
- **[Privacy: profile text and screenshots sent to OpenCode Go]** -> Use temp/gitignored storage, delete screenshots after ranking, never commit artifacts; documented in README.
- **[Scroll gestures violate old dry-run promise]** -> Amend spec and docs to distinguish scroll-only from action input; tests assert zero taps/keys/text and only allowed scroll calls.

## Migration Plan

1. Slice 1: add swipe primitive, pure snapshot/stitch/card parser, robust scroll loop, `--inspect-profile`, tests, README. No live action behavior change.
2. Slice 2: add ranker module/OpenCode integration, config validation, selected-prompt fields and target control handling, dry-run/live wiring, fail-closed stop reason, tests.
3. Verify with unit tests, phone `--inspect-profile` on a multi-prompt profile (including photo prompts and a video if available), then `--dry-run` without sending.
4. Rollback is code/config revert; no persistent data or device state schema changes are introduced.
