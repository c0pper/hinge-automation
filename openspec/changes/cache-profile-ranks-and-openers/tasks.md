# Tasks

## 1. Cache keys and storage module

- [x] 1.1 Add `hinge_auto/result_cache.py` with version constants and canonical profile/opener key helpers; verify `tests/test_result_cache.py` shows identical profile content yields the same key regardless of screenshot paths and that changed prompt topic/answer/options/order, vitals, name, model, sender persona, or inspiration changes the key.
- [x] 1.2 Implement `ModelResultCache` load/store/delete using ranking and opener payloads in the model response shape, revalidating on read with `ranker.parse_ranking_result()` and `openers.parse_opener_response()`; verify tests cover round-trips, rejection of invalid candidate ids/ambiguous orders/invalid openers as misses, corrupt JSON or unreadable files as misses, and no screenshot paths stored.
- [x] 1.3 Make cache I/O best effort and atomic with same-directory temp files plus `os.replace`; verify tests for an unwritable cache directory and a failed replace never raise, return miss/False, preserve any previously valid entry, and emit at most one warning per cache instance.
- [x] 1.4 Verify `python3 -m unittest tests.test_result_cache` passes before moving to the wrapper.

## 2. Cached ranker wrapper

- [x] 2.1 Implement `CachedRanker` with `rank()`, `write_opener()`, and `forget()` matching `ProfileRanker`'s interfaces, including cache hit/miss logging not required and pass-through of empty-candidate and missing-prompt errors; verify tests in `tests/test_result_cache.py` show a second call uses zero model calls and returns identical results while model exceptions write no cache entries.
- [x] 2.2 Verify partial caching behavior in wrapper tests: caching ranking before opener failure allows a rerun to skip only the ranking call, and `forget()` removes both entries.
- [x] 2.3 Verify `python3 -m unittest tests.test_ranking tests.test_result_cache` passes; existing `ProfileRanker` and validation tests remain green.

## 3. Runner, dry-run, cleanup, and documentation

- [x] 3.1 Wrap the production ranker in `default_ranker(config)` with `CachedRanker` and `ModelResultCache(config.artifacts_dir)`; verify tests confirm the default ranker uses the configured artifacts directory and a dry-run followed by a live run on the same profile makes no second ranking/opener model calls.
- [x] 3.2 Call the active ranker's optional `forget()` after a like is confirmed sent, leaving cache entries on `unconfirmed_send` and other failure stops; verify tests with a temp `artifacts_dir` show retry after `unconfirmed_send` reuses cached ranking and opener, while a confirmed send removes both entries and a later encounter calls the model again.
- [x] 3.3 Add integration tests in `tests/test_runner.py` / `tests/test_cli.py` for a rerun stopped at `opener_generation_failed`, `ranking_failed`, and `unconfirmed_send`, asserting selected prompt, opener text, audit log ranking/selected/opener fields, and stop reasons match uncached behavior; verify all new tests pass.
- [x] 3.4 Update `README.md` to document the `artifacts_dir/model-cache/` location, content-based reuse across live runs and dry-run, confirmed-send cleanup, best-effort/corruption behavior, and that qualification and failed model results are not cached; verify the documented path matches code and existing test command still passes.
- [x] 3.5 Verify the full suite with `python3 -m unittest discover -s tests` and confirm tests create no repository-root `artifacts/model-cache/` directory.

## Workflow follow-up

- Archive the change after review and implementation are complete, syncing specs into `openspec/specs/`.
