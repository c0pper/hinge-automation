# Design

## Context

See `proposal.md` for motivation and `specs/profile-result-cache/spec.md` plus
the deltas in `specs/prompt-ranking/spec.md` and
`specs/opener-generation/spec.md` for required behavior.

Current flow:

- `runner.rank_profile_selection()` calls
  `ranker.rank_if_qualified()` -> `ProfileRanker.rank(profile, screenshots)`.
  `ProfileRanker` builds candidates with `build_candidates()`, builds the
  structured ranking prompt, calls `CompletionClient.complete()`, and parses
  via `parse_ranking_result()`.
- Both `Runner._run()` and `runner.dry_run()` then call
  `ProfileRanker.write_opener(profile, prompt, photo_description=..., inspiration=..., sender=..., ranking_reason=..., photo_path=...)`,
  which builds the opener prompt and parses via `openers.parse_opener_response()`.
- `default_ranker(config)` constructs the production `ProfileRanker` backed by
  OpenCode. Injected rankers (tests, `--dry-run` factories) follow the same
  `rank()` / `write_opener()` method shape.
- `config.artifacts_dir` already holds audit logs and stop screenshots and is
  git-ignored. Temporary photo-prompt screenshots are created under `/tmp` and
  deleted after each profile.

## Goals / Non-Goals

**Goals:**

- Cache validated ranking results and validated opener text by content, with
  independent files so a ranking result survives an opener failure and vice
  versa.
- Reuse cached values transparently across live runs and dry-run with no
  change to runner flow, audit records, stop reasons, or fail-closed behavior.
- Keep cache access best effort and atomic; corrupted or invalid files behave
  exactly like a miss.
- Clean entries after a confirmed send so future encounters generate fresh
  output.

**Non-Goals:**

- Caching qualification verdicts, extraction dumps, or skipped profiles.
- Changing model prompts, model configuration parsing, or adding new config
  keys/CLI flags.
- Adding a cache-dump command or cache size limit in this change.
- Guaranteeing cache hits for photo-prompt visual changes that do not alter
  extracted text.

## Decisions

### New `hinge_auto/result_cache.py` owning keys, storage, and a ranker wrapper

Add a new module with:

- `CACHE_SCHEMA_VERSION = 1` and a prompt-template version constant included
  in every key. Bump either when cache payload format or model prompts change
  in a way that invalidates old results.
- `canonical_profile_fingerprint(profile, screenshots)` building a canonical
  JSON-serializable dict:
  - normalized (whitespace-collapsed, casefolded) `name`;
  - ordered normalized vitals `(label, value)`;
  - ordered profile prompts with normalized `kind`, `topic`, `answer`,
    `options`, and, for eligible photo prompts, a boolean indicating whether a
    screenshot is attached (never the screenshot path or bytes).
  Hashing is SHA-256 over canonical JSON (`sort_keys=True`,
  `separators=(",", ":")`).
- `ranking_key(profile, model, screenshots)` = hash of version + `model` +
  profile fingerprint.
- `opener_key(profile, prompt, *, model, photo_description, ranking_reason,
  sender, inspiration, screenshots)` = hash of version + `model` + profile
  fingerprint + normalized selected prompt (`kind`, `topic`, `answer`,
  `options`) + normalized `photo_description` + trimmed `ranking_reason` +
  `sender.to_payload()` + `[example.to_payload() for example in inspiration]`.
- `ModelResultCache(artifacts_dir, warn=None)` with
  `load_ranking(key, candidate_ids) -> RankingResult | None`,
  `store_ranking(key, result)`, `load_opener(key) -> str | None`,
  `store_opener(key, opener)`, `delete_ranking(key)`, `delete_opener(key)`.

Store entry payloads in the model's own response shape so read validation
reuses the existing strict validators:

- ranking JSON: `{"order": [...], "selected": "...", "reason": "...",
  "photo_description": "..."}` (omitting empty `photo_description`);
  `load_ranking` calls `ranker.parse_ranking_result(json.dumps(payload), candidate_ids)`.
- opener JSON: `{"opener": "..."}`;
  `load_opener` calls `openers.parse_opener_response(json.dumps(payload))`.

This avoids a second validation implementation and guarantees cached entries
cannot bypass existing candidate-id, ambiguity, length, or placeholder checks.

### Per-entry files under `artifacts_dir/model-cache/v1/`

Use one file per artifact:

- `artifacts_dir/model-cache/v1/ranking/<sha256>.json`
- `artifacts_dir/model-cache/v1/opener/<sha256>.json`

Per-entry files avoid read-modify-write races between ranking and opener
writes and avoid a single large cache file that can be lost to one bad write.
Write each file with a temp file in the same directory, flush/close, then
`os.replace` to the final path; clean up temp files on failure. Each key is
already a content hash, so filenames leak no profile text; file contents are
small JSON artifacts in the same trusted local directory as existing audit
logs.

Storage methods catch `OSError`, serialization, and permission failures,
returning miss/False and warning at most once per cache instance. Clients
treat warnings as non-fatal.

### `CachedRanker` wrapper around the existing ranker interface

Add `CachedRanker(inner, cache, *, model=None)` implementing the same
`rank()` / `write_opener()` signatures as `ProfileRanker`:

- `rank(profile, screenshots=...)` builds current candidates; if there are no
  candidates it delegates to `inner.rank(...)` so the existing
  `InvalidRankingResult` behavior is preserved. Otherwise compute
  `ranking_key`; on valid cached result return it; on miss call
  `inner.rank(...)`, store the validated result, and return it. Exceptions from
  `inner.rank` propagate unchanged and are never cached.
- `write_opener(...)` resolves the selected prompt (`prompt` or
  `profile.selected_prompt`). If absent, delegate to `inner.write_opener(...)`
  to preserve the existing error. Compute `opener_key`; on valid cached opener
  return it; on miss call `inner.write_opener(...)`, store the validated
  opener string, and return it. Exceptions propagate unchanged and are never
  cached.
- `forget(profile, prompt, *, screenshots=None, photo_description="",
  inspiration=(), sender, ranking_reason="")` computes both keys with the same
  model and deletes both files best effort.

`default_ranker(config)` returns
`CachedRanker(ProfileRanker(OpenCodeClient(), model=..., timeout_sec=...),
ModelResultCache(config.artifacts_dir))`. Injecting a fake ranker still
bypasses the cache unless a test explicitly wraps it in `CachedRanker` with a
temp directory, which keeps existing unit tests isolated. Production CLI paths
use `default_ranker` when no test factory is supplied, so both live runs and
dry-run get caching automatically.

Rationale: a decorator keeps `ProfileRanker` pure and keeps cache policy out
of `Runner._run()` and `dry_run()`, which share the same ranker calls. The
alternative of threading cache lookups through `rank_profile_selection()` and
adding a new opener helper duplicates logic and requires touching each call
site's error handling.

### Confirmed-send cleanup in the runner

After `self._write_profile(profile_record, "sent")` (the point where a like is
confirmed), `Runner._run()` calls an optional `forget` method on the active
ranker with the same profile/ranking/opener inputs used for generation. When
the ranker is a `CachedRanker`, this removes both entries; other injected
rankers are unaffected. Failure stops (`ranking_failed`,
`opener_generation_failed`, `unconfirmed_send`, etc.) do not call `forget`, so
retries reuse cached work. For dry-run, no cleanup occurs.

### Dry-run shares the cache

`dry_run()` already takes an optional ranker and builds `default_ranker(config)`
when none is supplied, so it writes and reads the same cache as live runs with
no separate code path. This makes a dry-run previewed opener the same opener
the subsequent live run sends. Qualification, inspection, and audit logging
are unchanged.

### Photo screenshots are not part of keys or payloads

Screenshot paths are temporary and cleaned after each profile, so paths cannot
identify a profile across runs. Full-screen PNG bytes include a changing status
bar clock, so hashing image bytes would cause photo-prompt cache misses on
almost every rerun. Keys therefore identify photo prompts by kind, topic,
ordering, and whether a screenshot was attached; the cached ranking's
`photo_description` supplies visual detail on hits. Store no screenshot path
in cache entries. Opener hits ignore the current `photo_path`; opener misses
pass the current screenshot to `inner.write_opener` exactly as today.

## Risks / Trade-offs

- **[Photo prompt image changes under the same title are not detected]** →
  Accepted trade-off to keep photo-prompt cache hits reliable; profile text or
  title/answer changes still bust the cache. If needed later, crop/hash only
  the card image instead of the full screenshot.
- **[Cached opener reused after the profile was already liked]** → Entries are
  deleted after confirmed sends; only interrupted/unconfirmed profiles remain
  cached, which is the intended retry behavior.
- **[Stale cached result after prompt or validation changes]** → Version
  constants are part of the key and must be bumped when prompts or validation
  semantics change; tests assert versioned keys differ.
- **[Cache directory grows with many interrupted profiles]** → One small file
  per ranked/opened profile in an already git-ignored artifacts directory;
  confirmed sends clean entries. Size limits can be added later without spec
  changes.
- **[Cache files duplicate profile/opener text on disk]** → Stored alongside
  existing audit logs with the same local trust boundary; filenames are hashes
  and no screenshots are stored.
- **[Cache errors could mask model failures]** → Cache operations swallow only
  their own I/O/parse errors as misses; model exceptions still propagate to
  existing fail-closed stop paths, and corrupt entries are simply not returned.
- **[Tests accidentally sharing a disk cache]** → Unit tests use temp
  directories; existing fake-ranker tests bypass `CachedRanker`; integration
  tests explicitly construct `CachedRanker` with temp `artifacts_dir`.

## Migration Plan

No data or config migration. New cache files are created on demand under
`artifacts_dir/model-cache/`. Rollback removes the wrapper/cleanup calls and
leaves the directory inert; deleting `artifacts/model-cache/` safely clears all
cached results.
