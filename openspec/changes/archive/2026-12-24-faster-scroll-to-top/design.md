# Design

## Context

See `proposal.md` for motivation and `specs/profile-extraction/spec.md` for
required behavior.

`hinge_auto/runner.py` currently resets a Discover profile to its top in two
places:

- `scroll_to_top()` swipes from `SCROLL_TOP_START = (540, 700)` to
  `SCROLL_TOP_END = (540, 1700)` for `SCROLL_DURATION_MS = 300`, waits
  `settle_delay_sec`, dumps the UI, classifies overlays, and compares stable
  content signatures until repeated.
- `Runner._locate_like_target()` duplicates the same 300 ms top-reset swipe and
  stability loop before scanning down for the selected prompt's Like control.

Each iteration costs one swipe plus a settle wait and a `uiautomator dump`,
which dominates runtime on the slow nested emulator. The 1000 px / 300 ms swipe
is a small controlled step, so a long profile requires many iterations. The
same coordinates are used for downward extraction and are deliberate: they keep
the gesture in the central content-safe zone away from Like/Save/Skip controls.
All gestures go through `ui.AdbDriver.swipe(start, end, duration_ms)`, which
executes `adb shell input swipe`.

## Goals / Non-Goals

**Goals:**

- Cover more profile distance per top-reset gesture by using a fast,
  fling-style swipe in the existing safe content zone, reducing the number of
  settle/dump/classify iterations before extraction and during Like-target
  lookup.
- Keep top confirmation and overlay checks unchanged so quick scrolling cannot
  bypass safe-stop behavior or issue action input.
- Remove the duplicated top-reset loop so extraction and Like-target lookup
  share one quick-reset implementation.

**Non-Goals:**

- Changing downward extraction or horizontal vitals scanning gestures.
- Changing `max_scrolls`, `max_horizontal_scrolls`, scroll counting, or adding
  config fields/CLI options.
- Skipping a UI dump, overlay classification, or settle wait between top-reset
  gestures.
- Using key events, accessibility scroll actions, taps, or any non-swipe input.

## Decisions

### Dedicated quick top-reset swipe constants

Add a dedicated quick top-reset gesture pair/duration rather than shortening the
shared `SCROLL_DURATION_MS` used by extraction and Like-target scanning. Keep
the proven central-safe coordinates and x-axis alignment, but use a
substantially shorter swipe duration (for example 80–100 ms instead of 300 ms)
so Android's `input swipe` imparts enough velocity for the view to fling
multiple viewports per gesture. Keep the duration as a named constant alongside
the existing scroll constants so it is easy to tune on the real emulator
without touching extraction gestures.

Alternative considered: issue several swipes between dumps. Rejected because
overlays must be checked after each gesture and a batch could hide an overlay
created mid-scroll.

Alternative considered: increase swipe travel far outside the current y-range.
Rejected because the existing 700–1700 px range avoids Hinge's action controls;
extra velocity from the short duration is the safer way to cover more distance.

### One shared quick top-reset helper

Extract the quick top-reset swipe/classify/stabilize loop into a shared helper
used by `scroll_to_top()` and `Runner._locate_like_target()`. The helper:

1. Optionally aborts immediately when the current screen is not
   `DISCOVER_PROFILE`.
2. Swipes downward with the quick top-reset constants.
3. Sleeps `settle_delay_sec` when configured, dumps fresh nodes, and classifies
   the screen.
4. Reports overlay/non-Discover states immediately without any tap/key/input.
5. Compares stable content signatures and only reports the top as reached after
   a gesture leaves the stable signature unchanged.

`scroll_to_top()` keeps its `ScrollTopResult` contract and attempt cap.
`_locate_like_target()` keeps its ability to stop as soon as the selected Like
control appears, while delegating the top-reset gesture and overlay handling to
the shared helper.

### Unchanged safety and reporting

Every quick gesture remains a `driver.swipe` call in the safe zone. The existing
`states.classify_screen()` check runs after each gesture; `LIMIT_PROMPT`,
`LIKE_COMPOSER`, `SEND_CONFIRMATION`, and other non-Discover states still abort
without action input. `scrolls` continues to count quick gestures, and a
top-reset that cannot stabilize still produces `profile_top_failed` before
ranking or actions.

## Risks / Trade-offs

- **[Short swipe may not fling reliably on the emulator]** → Keep the named
  duration tunable and verify on the nested emulator/device that top reset uses
  fewer iterations; fall back to the next-shortest duration that still reduces
  dumps without missing overlays.
- **[Fling animation could still be settling when dumped]** → Keep the
  `settle_delay_sec` wait before each dump and require an unchanged stable
  signature across successive gestures before accepting the top; if needed,
  confirm with a normal top-reset swipe once the quick fling stops changing
  content.
- **[Too-fast gesture could be interpreted as a tap or touch a control]** →
  Keep the proven central-safe start/end coordinates with a clear downward
  displacement, never use start == end, and never move coordinates into the
  Like/Save/Skip regions.
- **[Like-target lookup could scroll past the selected card]** → Existing
  behavior scans down from the top after reset, so overshooting to the top is
  safe; the target check still runs after each gesture to preserve early return.

## Migration Plan

No data, config, or deployment migration. Rollback is reverting the runner
gesture constants/helper and tests; no persisted state is affected.
