# Tasks

## 1. Snapshot fixtures and pure parsing

- [x] 1.1 Extend `tests/fixtures.py` with scroll-snapshot builders covering text prompts, option prompts, photo prompts, vitals, split cards, repeated labels, and a trailing video with changing elapsed-time labels; verify baseline `python3 -m unittest discover -s tests` passes.
- [x] 1.2 Implement ordered stable-label extraction and chrome/volatile-media filtering with unit tests verifying video controls and persistent chrome are excluded while content order is preserved.
- [x] 1.3 Implement overlap-stitching with occurrence indexes and unit tests verifying overlapping snapshots, split cards, repeated labels, and video gaps are stitched correctly.
- [x] 1.4 Implement card/data-model parsing for text prompts, option prompts, photo prompts, vitals, and excluded video cards with unit tests verifying classification, ordering, photo association, and video exclusion.

## 2. Scroll-aware extraction loop

- [x] 2.1 Add scroll-aware profile-page classification and overlay-precedence tests verifying vitals-only and mid-scroll screens are accepted while limit, composer, and confirmation states still win.
- [x] 2.2 Add a safe scroll/swipe primitive to `ui.AdbDriver` and record scroll gestures in `FakeDriver`; verify unit tests distinguish scroll gestures from tap/key/text actions.
- [x] 2.3 Implement the extraction scroll loop with overlay checks before each scroll, configured `max_scrolls`, stable-signature bottom detection, and incomplete-extraction reporting; verify tests for trailing-video stop, scroll cap, overlay abort, and zero action taps during extraction.
- [x] 2.4 Document full-profile extraction, video exclusion, and scroll bottom behavior in `README.md` and verify documented commands/examples match the CLI.

## 3. Qualification and read-only inspection slice

- [x] 3.1 Update profile text assembly to include text prompts, options, vitals, and photo-prompt titles while excluding videos and chrome; verify signal qualification tests for option/vitals/photo-prompt matches and video-only non-matches.
- [x] 3.2 Add `--inspect-profile` outputting name, prompts with kinds/options/answers, photo prompts with screenshot paths, vitals, matched signals, and qualification; verify CLI tests assert scroll-only input, correct output, and zero taps/keys/text/sends.
- [x] 3.3 Align dry-run read-only behavior with the scroll-only contract and verify existing dry-run/CLI tests still pass with explicit scroll/tap accounting.
- [x] 3.4 Update `README.md` inspection and dry-run documentation and verify the described commands run as written offline/unit-tested.

## 4. DeepSeek ranking through OpenCode

- [x] 4.1 Add validated ranker/extraction config fields (model default `opencode-go/deepseek-v4.1-flash`, timeout, `max_scrolls`) with config tests verifying defaults, overrides, and rejection of invalid values; document them in `README.md`.
- [x] 4.2 Implement the injectable ranker module with strict JSON result validation for valid selection, unknown id, duplicate/ambiguous id, malformed JSON, timeout, and unavailable service; verify unit tests cover all rejection paths and no API keys are read from the repo.
- [x] 4.3 Implement OpenCode service client/session invocation with archived no-tool session, structured prompt, and photo screenshot attachments; verify fake-transport tests assert request contents and that only qualified profiles trigger a call.
- [x] 4.4 Implement photo-prompt screenshot capture during extraction under temp/gitignored storage and cleanup after ranking; verify tests cover capture association and cleanup without persisted artifacts.

## 5. Selected-prompt actions and live integration

- [x] 5.1 Update selected-profile fields so `{name}`, `{topic}`, and `{detail}` come from the ranked prompt, including options and validated photo-prompt visual descriptions; verify opener rendering tests for each prompt kind.
- [x] 5.2 Wire ranking into dry-run and live flow after qualification with a distinct fail-closed stop reason when ranking fails; verify runner/CLI tests assert no like/send occurs on ranking failure and valid selection renders from the chosen prompt.
- [x] 5.3 Target the selected card's own like control by scrolling to its anchor and verify tests prove the chosen card's control is tapped rather than the first visible like control, with fail-closed behavior when the card/control cannot be located.
- [x] 5.4 Update `README.md` ranking configuration, OpenCode Go requirement, privacy/screenshot handling, and failure behavior; verify documented commands match the implementation.

## 6. Integration verification

- [x] 6.1 Run `python3 -m unittest discover -s tests` and `openspec validate extract-and-rank-profile-prompts --strict`; verify both pass with no warnings.
- [x] 6.2 When a device is available, run `--inspect-profile` on a multi-prompt profile and verify it prints all prompts/photo prompts/vitals and issues no taps, keys, text, or sends.
- [x] 6.3 When a device is available, run `--dry-run` and verify the selected opener comes from the ranked prompt without any send action.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived specs and updated `discover-outreach` delta apply cleanly.
