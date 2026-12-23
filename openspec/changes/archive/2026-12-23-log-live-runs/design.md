# Design

## Context

See `proposal.md` for the motivation and `specs/discover-outreach/spec.md`
for the required behavior. Today `Runner.run` processes each profile through
extraction, qualification, ranking, opener generation, and sending while
holding all per-profile data in local variables. `RunResult` retains only
counts, the stop reason, and the stop screenshot path. Classified stops and
model/send failures go through `Runner._stop`; unexpected `AdbError`/`OSError`
exceptions propagate out of `run()` to the CLI. Photo-prompt screenshots live
in a temporary directory and are deleted before the next action, while stop
screenshots stay under the already-gitignored `artifacts_dir`. The codebase
does not currently use a logging facility.

## Goals / Non-Goals

**Goals:**

- Record every processed profile at its terminal outcome and one run summary
  per logged live run in a JSONL file under `artifacts_dir`.
- Keep audit logging strictly observational: no effect on qualification,
  ranking, opener text, device input, stop reasons, or counts.
- Keep the live-run summary as the human entry point by adding the log path.
- Make the writer injectable so tests never touch the repository's artifacts.

**Non-Goals:**

- Logging in `--dry-run` or `--inspect-profile`.
- Per-stage/event records, streaming progress output, or timestamps per record.
- Storing photo-prompt screenshots, model prompts/responses, or error text.
- Log rotation, retention policy, redaction, or encryption.
- Recording preflight failures that occur before the runner starts.

## Decisions

### Per-run JSONL file under `artifacts_dir`

Each live run uses one append-only file named `run-<timestamp>.jsonl` under
`config.artifacts_dir`, with a microsecond-resolution local timestamp matching
the stop screenshot naming convention. This fits the existing gitignored
artifact location, keeps a partial run readable after an early stop, and avoids
a shared mutable log across concurrent runs. A single shared log or database was
rejected as unnecessary for local audit/debug use; stdout-only output would not
survive the terminal.

### One profile record at terminal outcome plus one run record

A small record builder collects fields as the profile moves through stages.
The runner writes the profile record exactly once at the first terminal outcome:

- `sent` immediately after `likes_sent` is incremented (confirmed advance),
- `skipped` after the skip is confirmed and the next profile is pending,
- the applicable stop reason when returning through `_stop` for that profile
  (`skip_unconfirmed`, `unknown_screen`, `ranking_failed`,
  `opener_generation_failed`, `like_target_not_found`, `like_flow_failed`,
  `unconfirmed_send`, `qualification_failed`, `profile_top_failed`, etc.).

The run record is written at every `_stop` return, including stops with no
current profile (for example `limit_reached` or `max_likes_reached` before
processing a profile). This keeps normal failure paths complete without
the complexity of an event log. An unexpected adb/driver exception still
bypasses both records for the in-flight profile; that limitation was accepted
when choosing outcome-only records.

Fields for stages not reached are `null` (fixed keys make records predictable
for consumers): `qualification`, `ranking`, `selected_prompt`, and `opener`
are `null` until that stage is reached; `status` is always a string.
Ranking order entries are `{id, kind, topic}` so the order is readable without
the original candidate payload. A selected photo prompt carries the validated
`photo_description`; temporary screenshot paths are never recorded. Vitals and
extraction (`complete`, `scrolls`) are always recorded.

### Dedicated best-effort writer, lazily opened

A dedicated writer wraps the file handle and serialization. It creates the
`artifacts_dir` directory on first write, opens the file lazily in append mode
with UTF-8, writes one JSON object per line (`ensure_ascii=False`), and flushes
each line so partial runs remain inspectable. Any open, serialization, write,
or flush exception is caught, disables the writer for the remainder of the run,
and optionally emits one warning to stderr; the run continues unchanged. The
writer exposes its path only after a successful write, and the CLI/summary uses
that to decide whether to print the `Log:` line. The writer is injected into
`Runner`/`run()` (defaulting to a file writer built from `config.artifacts_dir`)
so tests can pass a fake or point `artifacts_dir` at a temporary directory.

### Summary integration

`RunResult` gains an optional `log_path`; `format_summary` appends
`Log: <path>` only when it is set. Existing summary lines and exit codes stay
unchanged. Dry-run and inspect do not construct a live-run writer.

## Risks / Trade-offs

- [Unexpected adb error mid-profile leaves no record] → Accepted; normal
  classified stops and handled model/send failures are fully covered. A later
  change could add stage records if crash forensics become important.
- [Plaintext profile data persists on disk] → User accepted this; files live
  under gitignored `artifacts_dir`, and the README will warn not to commit or
  share them.
- [Log write failures are silent or noisy] → Writer disables itself after the
  first failure and emits at most one stderr warning, so runs and terminal
  output are not flooded.
- [Tests writing into repo artifacts] → Inject a fake writer or temporary
  `artifacts_dir` in tests; assert no real log files are created by dry-run and
  inspect modes.
- [Unbounded log accumulation] → One small file per run under `artifacts/`;
  cleanup remains manual alongside existing artifacts.

## Migration Plan

No configuration or data migration. The feature is additive to live runs; roll
back by removing the writer calls and the `log_path` summary line.

## Open Questions

None.
