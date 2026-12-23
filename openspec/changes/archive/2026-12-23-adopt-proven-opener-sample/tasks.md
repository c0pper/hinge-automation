# Tasks

## 1. Capture the proven opener sample

- [x] 1.1 Record the user's proven opener sample verbatim with its context (language, whether it references a profile field) in `README.md`; verify the recorded text matches the user's message character-for-character

## 2. Replace the opener pool and tests

- [x] 2.1 Replace the invented openers in `config.json` with the proven sample plus same-voice variants using only `{name}`, `{detail}`, and `{topic}`, keeping at least two context-free openers; verify the pool loads via `python3 -c "import json; json.load(open('config.json'))"` and `hinge_auto.openers` eligibility/render tests pass
- [x] 2.2 Add config-level tests that every configured opener uses only supported placeholders, at least two openers have no placeholders, and consecutive rotation over the configured pool yields distinct openers; verify `python3 -m unittest discover -s tests` passes

## 3. Documentation and device dry-run

- [x] 3.1 Update the `README.md` opener section with the sample, its variants, and placeholder usage guidance; verify every example in the README matches an entry in `config.json`
- [x] 3.2 Run `--dry-run` with Hinge on Discover on the connected phone and verify the reported opener comes from the new pool while no tap/type input is issued and the phone stays on the same profile (reported opener `Ma sei mio padre` from `config.json`; exit 0; phone stayed on Dalila's Discover profile)

## Workflow follow-up

- Archive this change after the sample is adopted and the dry-run result is accepted.
