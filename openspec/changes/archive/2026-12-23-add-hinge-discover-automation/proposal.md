# Proposal

## Why

The Hinge account on the connected OnePlus 9 Pro currently requires manually reviewing each Discover profile, deciding whether it shows an Italian signal, and crafting a like with a comment until the free-like limit is reached. Automating that loop makes the process repeatable and testable, and stops cleanly at Hinge's subscription prompt instead of hitting an unexplained wall.

## What Changes

- New standalone Python 3 CLI in this project that drives Hinge Discover on an adb-connected Android phone through UI dumps and taps adapted from `events-app/.agents/skills/android-visual-pass/scripts/ui.py`.
- Configurable Italian-signal text filter using a broad OR-list of whole-word Italian stopwords, Italy/Italian references, Italian city names, and the Italian flag.
- Configurable opener pool with `{name}`, `{detail}`, and `{topic}` placeholders, rotating per qualifying profile; initial pool is invented and designed to be replaced with the user's proven opener sample.
- For each qualifying profile: tap Like, attach the selected comment, send, verify the profile advanced, and continue. Non-qualifying profiles are skipped without sending.
- Stop on the out-of-likes / subscription state, an unexpected screen, or a configured maximum; capture a screenshot and print run stats on stop.
- `--dry-run` mode that reads and classifies the current profile and selects an opener without tapping.
- Unit tests for the text filter, opener rendering/rotation, and stop-condition detection.

Out of scope: login/account handling, Hinge preferences management, match/chat messaging, LLM-generated openers, and any non-Discover screen.

## Capabilities

### New Capabilities

- `discover-outreach`: selecting Discover profiles by Italian text signals, composing comments from a rotating opener pool, sending like-with-comment actions, and ending the run safely at the free-like or subscription boundary.

### Modified Capabilities

None.

## Impact

- New files only in `/media/simo/DATA_SSD/code/hinge-autoamation`; no existing application code to migrate and no existing specs to modify.
- Runtime dependency: Python 3 standard library and `adb` with the OnePlus 9 Pro (`LE2123`) connected and Hinge (`co.hinge.app`) open on Discover.
- Reference-only reuse of the `events-app` adb helper approach; that repository is not modified.
- Operational risk: automated activity violates Hinge's Terms of Service and can lead to account restriction. The run also sends real messages to real people, so `--dry-run` and an explicit maximum are part of the first implementation.
