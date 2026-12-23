# Proposal

## Why

The current extractor only reads the first visible screen, captures a single mismatched prompt, and cannot see option prompts, photo prompts, or vitals below the fold. It also has no way to choose the most interesting prompt to answer, so every qualified profile uses whichever like control happens to be first. Extending extraction to the whole profile and adding a vision-capable ranker lets the automation target a specific, relevant prompt instead of a generic opener.

## What Changes

- Add a full-profile extraction pass that scrolls the Discover profile vertically, stitches overlapping snapshots into ordered cards, and parses:
  - text prompts with answers
  - option prompts (`Option:` lines)
  - photo prompts (title plus photo card)
  - vitals
- Exclude video cards and volatile video labels from extracted profile data and ranking candidates.
- Include option answers, vital fields, and photo-prompt titles in the profile text used for Italian-signal qualification.
- Make scroll bottom detection robust to playing or trailing video cards by comparing stable content only, ignoring volatile media labels, with a scroll cap.
- Add a read-only profile inspection command that prints all extracted prompts, photo prompts, vitals, and qualification without taps, keys, text input, or sends.
- Add a prompt-ranking step using DeepSeek (`opencode-go/deepseek-v4.1-flash`) through the local OpenCode service with the Go subscription. It receives structured profile data plus screenshots of photo-prompt cards and selects the most interesting eligible prompt.
- Feed the chosen prompt's fields into the existing opener pool and target that prompt card's own like control during a live run.
- Fail closed with a distinct stop reason if ranking fails or returns invalid output; dry-run now permits scroll-only gestures while still forbidding taps, typing, keys, and sends.

## Capabilities

### New Capabilities

- `profile-extraction`: Full-profile scroll extraction, card stitching, card parsing, video exclusion, vitals/options support, robust bottom detection, and read-only inspection output.
- `prompt-ranking`: Candidate construction, DeepSeek/OpenCode vision ranking, strict result validation, failure handling, and mapping the chosen prompt to opener fields and like control.

### Modified Capabilities

- `discover-outreach`: Qualification runs over the full non-video profile text including options, vitals, and photo-prompt titles; dry-run allows scroll-only extraction while still issuing no taps/keys/text; live delivery acts on the selected prompt card instead of the first visible like control.

## Impact

- Affects `hinge_auto/ui.py` (safe scroll primitive), `hinge_auto/states.py` (card parsing, stable-chrome filtering, profile page classification during scroll), `hinge_auto/runner.py` (inspection pass, scroll-aware flow, target selection, failure stops), `hinge_auto/cli.py` (inspection command), and new pure ranking/OpenCode integration modules.
- Requires config entries for ranker model/settings and possibly ranking failure behavior; adds an optional runtime dependency on the local `opencode` service and the user's OpenCode Go subscription.
- Adds offline tests with synthetic scroll snapshots and a fake ranker/driver; no phone required for tests.
- Changes `openspec/specs/discover-outreach/spec.md` behavior for qualification and dry-run constraints.
