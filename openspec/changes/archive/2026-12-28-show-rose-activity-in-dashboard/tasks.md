# Tasks

## 1. Database schema v2 and storage

- [x] 1.1 Add schema migration v2 in `hinge_auto/db.py` extending `runs` with nullable `roses_sent`, `rose_status`, `rose_remaining`, `rose_candidates_scanned`, and `rose_candidates_eligible` columns and adding the `roses` table with `ON DELETE CASCADE`; verify tests cover fresh creation at v2, upgrading a populated v1 database without data loss, and refusing a newer schema.
- [x] 1.2 Extend `hinge_auto/storage.py` run row fetch/insert helpers and add rose fetch/insert/delete-cascade helpers; verify tests cover run rose summary persistence, rose record round-trip with selection/ranking/opener JSON, legacy-null defaults, and cascade deletion of rose rows when a run is deleted.

## 2. Rose audit records and runner persistence

- [x] 2.1 Add `RoseAuditRecord`, `build_rose_record`, rose normalization, and `record: "rose"` write handling in `hinge_auto/audit_log.py`, `hinge_auto/stats.py`, and `hinge_auto/storage.py`; verify tests cover sent and failure stop serialization, malformed/missing JSON normalization, and best-effort audit disable/warn behavior without raising.
- [x] 2.2 Extend `RunResult`, `build_run_record`, and `Runner` rose phase tracking with `rose_status`, observed remaining count, scanned/eligible counts, and `roses_sent`; verify runner tests cover `unavailable`, `no_candidates`, `selection_failed`, `sent`, and post-selection failure (`failed`) run records with correct counts/statuses and unchanged profile/like counts.
- [x] 2.3 Create/populate one `RoseAuditRecord` for the selected standout and write it once at `sent` or the applicable stop reason while keeping audit failures isolated; verify tests cover sent standout fields (card index, profile data, qualification, selection order/evidence/reason/candidate count, ranking, selected prompt, opener), failure stop status/fields, no record when no candidate is selected, and write failure leaving device actions/counts/stop reason/exit code unchanged.
- [x] 2.4 Update README audit/runner documentation with rose audit record fields, run-level rose status/counts, terminal outcome behavior, and legacy defaults; verify documented field names/statuses match the implemented record dicts and runner tests.

## 3. Stats scanner, redaction, and API

- [x] 3.1 Update `hinge_auto/stats.py` scanner loading to expose run summary rose fields and optional `rose` detail with legacy defaults and in-progress rose visibility; verify tests cover sent, unavailable, failed, legacy-absent, and in-progress runs plus unchanged profile counts/summary mismatch.
- [x] 3.2 Add rose totals (`roses_sent`, `summary_roses_sent`) and `breakdowns.rose_statuses` to `get_stats`; verify tests cover mixed sent/unavailable/not_attempted/legacy runs and legacy-only stats reporting zero roses and `not_attempted` counts.
- [x] 3.3 Add `redact_rose`/redacted run handling and Pydantic models/endpoints for rose summary fields and optional rose detail in `hinge_auto/web/models.py` and `hinge_auto/web/app.py`; verify tests cover API responses, redacted omission of name/opener/selection evidence/reason while retaining counts/status/non-identifying details, and run deletion removing rose detail/data.
- [x] 3.4 Update README dashboard/API documentation for rose stats, run fields, redaction, run detail, and legacy behavior; verify the documented endpoint fields and defaults match the implemented API and tests.

## 4. Dashboard frontend presentation

- [x] 4.1 Add the Overview `Roses Sent` KPI and `Rose outcomes` breakdown card using stats totals/breakdowns with summary comparison hints and legacy/empty states; verify frontend tests/rendering cover present and empty rose data.
- [x] 4.2 Add the Runs table `Roses` column and run-detail rose meta fields plus a Standout rose section showing profile details, selection reason/evidence, selected prompt, ranking, opener, redacted hidden indicators, and no-rose empty state; verify frontend tests cover sent, legacy/empty, and redacted display without changing existing profile cards.
- [x] 4.3 Wire any new run-detail section/navigation id and styling without breaking existing Overview/RunDetail/Profiles views; verify the web test suite and production build succeed.
- [x] 4.4 Update README dashboard UI documentation describing the rose KPI, outcomes breakdown, Runs column, run-detail Standout rose section, and redaction behavior; verify the documented UI labels/empty states match the frontend.

## 5. Integration verification

- [x] 5.1 Run the relevant Python test suite (including new migration/audit/stats/web tests; note any pre-existing environment-only dependency failures explicitly) and the web test/build suite, fixing all regressions from this change.
- [x] 5.2 Exercise an end-to-end database fixture with sent, unavailable, selection-failed, and legacy runs through `StatsScanner`, API models, and run deletion; verify totals/breakdowns/run detail/redaction/cascade results and that Discover profile metrics remain unchanged.

## Workflow follow-up

- Archive the change after implementation and review are complete.
- Verify the archived specs include the new rose dashboard requirements without stale JSONL-only wording.
