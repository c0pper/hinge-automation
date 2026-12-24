# Proposal

## Why

Before inspecting or extracting a Discover profile, the tool scrolls back to the
top with repeated short, slow swipe steps, dumping and waiting after each one.
On the slow nested emulator this adds many seconds to every profile and to
read-only inspection. When the starting position is far down a profile, most of
that time is spent repeating small scroll increments instead of covering
distance quickly.

## What Changes

- Replace the repeated small top-reset swipes with quick, higher-travel
  fling-style swipe gestures in the safe content zone when ensuring a Discover
  profile is scrolled to the top before extraction/inspection.
- Use the same quick top-reset behavior when a live run scrolls back to the top
  before locating the selected prompt's Like control.
- Keep confirming stable top content before extraction, keep checking for
  limit/composer/confirmation overlays around every gesture, and keep using
  only safe swipe gestures (no taps, keys, or text input).
- Keep downward full-profile extraction and horizontal vitals-strip scanning
  unchanged so content is still captured at readable scroll increments.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `profile-extraction`: Scroll-to-top preparation uses quick fling-style swipe
  gestures to reach a confirmed stable top with fewer gestures, while preserving
  overlay checks, read-only gesture guarantees, and `profile_top_failed`
  reporting.

## Impact

- `hinge_auto/runner.py`: `scroll_to_top`, the shared top-reset gesture
  constants, and the Like-target top-reset loop.
- `README.md`: document quick top-reset scrolling behavior.
- `tests/test_extraction.py` and `tests/test_runner.py`: cover quick gesture
  parameters, fewer top-reset steps, stable-top confirmation, overlay aborts,
  and unchanged read-only input guarantees.
- No config schema, CLI, ranking, qualification, opener, login-recovery, or
  notification behavior changes.
