# Tasks

## 1. Quick top-reset helper and gesture constants

- [x] 1.1 Add dedicated quick top-reset swipe constants in `hinge_auto/runner.py` using a substantially shorter duration than `SCROLL_DURATION_MS` (for example 80–100 ms) with the existing central-safe downward coordinates, and add unit tests in `tests/test_extraction.py` asserting the quick duration is shorter than the normal extraction swipe while start/end stay in the safe zone with clear downward displacement; run `python3 -m unittest tests.test_extraction` and verify they pass.
- [x] 1.2 Extract a shared quick top-reset helper (swipe, settle wait, dump, classify overlays, stable-signature tracking) and use it from `scroll_to_top()` and `Runner._locate_like_target()`, preserving `ScrollTopResult`, early Like-control detection, `profile_top_failed`, and zero action input; add fake-driver tests where a quick gesture advances multiple screens to assert fewer gestures/dumps than incremental steps, already-at-top confirmation, overlay abort after one quick gesture, non-stabilizing reset failure, and Like-target reset; run `python3 -m unittest tests.test_extraction tests.test_runner` and verify all pass.

## 2. Documentation

- [x] 2.1 Update `README.md` to describe quick fling-style scroll-to-top gestures before profile extraction/inspection and Like-target lookup, noting that top stability and overlay/read-only guarantees are unchanged and downward/vitals scroll behavior is unchanged; verify documented behavior matches the runner constants/flow and confirm no new config or CLI fields are documented.

## 3. Integration verification

- [x] 3.1 Run the full local suite `python3 -m unittest discover -s tests` and verify all pass.
- [x] 3.2 On a connected device or the nested emulator, compare a profile started mid/bottom in `--inspect-profile` before and after the change and verify top reset uses quick safe-zone swipes, reaches a confirmed top with fewer gestures/less time, issues no taps/keys/typed input or sends, and still stops safely on overlays; record observed gesture counts/timing in the review notes.

## Verification notes

- Device: OnePlus 9 Pro (`1b060eb4`), Hinge Discover profile “Acre” started at the bottom before each run.
- After (100 ms quick top reset): `Extraction: complete (17 scrolls)`; top reset took **3 quick safe-zone swipes** (`540 700 -> 540 1700`, 100 ms) and **~9.1 s** before extraction scrolling began.
- Baseline comparison (same flow with quick top-reset gestures rewritten to the prior 300 ms duration): **8 top-reset swipes** and **~26.4 s**, total `Extraction: complete (22 scrolls)`.
- ADB wrapper logs showed no `input tap`, `input text`, or `input keyevent` calls during either read-only inspection. Overlay abort behavior remains covered by the passing unit tests; no overlay occurred during the device runs.

## Workflow follow-up

- Archive the change after review and verification succeed.
