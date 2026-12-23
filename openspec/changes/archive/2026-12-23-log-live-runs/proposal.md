# Proposal

## Why

Live runs currently keep extracted profiles, qualification results, rankings,
selected prompts, and generated openers only in memory and print just final
counters. After a run there is no way to audit why a profile was skipped or
failed, which prompt was selected, or what opener was generated and sent. A
best-effort per-run audit log makes live runs debuggable without changing any
outreach behavior.

## What Changes

- Live runs write an append-only JSONL audit log under `artifacts_dir`, one
  `run-<timestamp>.jsonl` file per run. `--dry-run` and `--inspect-profile`
  write no audit log.
- Each profile seen gets one record written when it reaches a terminal outcome
  (`sent`, `skipped`, or the stop reason that ended the run on that profile).
  The record includes sequence, profile name, vitals, qualification fields,
  extraction completeness, selected prompt (kind, topic, answer/options, or
  validated photo description), ranking order and reason, generated opener, and
  status, as far as each stage was reached.
- A final run record contains counts, stop reason, stop screenshot path, and
  log path. Stops before any profile is processed still write the run record.
- Logging is best effort: open/write/flush failures are swallowed, logging is
  disabled after the first failure, and no run decision or stop reason changes.
  A single warning may be printed to stderr on failure.
- The live-run stdout summary adds a `Log: <path>` line when logging is active.
- No new configuration keys; `artifacts_dir` and `--max` behave as today.

## Capabilities

### New Capabilities

### Modified Capabilities

- `discover-outreach`: add a live-run audit log requirement covering record
  scope, contents, terminal-outcome writing, best-effort behavior, and
  exclusion of dry-run/inspection modes; extend the run summary to report the
  audit log path.

## Impact

- `hinge_auto/runner.py`: record building, audit-log writer lifecycle, profile
  terminal-outcome hooks, and run summary.
- `hinge_auto/cli.py`: pass a live-run logger/summary path if needed.
- New audit-log module or helper plus unit tests for record contents, failure
  stops, best-effort write failures, and dry-run/inspect exclusion.
- `README.md`: document the log file, fields, retention/gitignore note, and
  best-effort behavior.
- No changes to device interaction, selectors, extraction, qualification,
  ranking, opener generation, like sending, or `config.json` schema.
