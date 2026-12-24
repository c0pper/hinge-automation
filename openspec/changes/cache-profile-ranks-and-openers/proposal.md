# Proposal

## Why

When a live run stops partway through a qualified profile (for example after
generating an opener but before the like is confirmed, or after ranking but
during opener generation), the user reruns the automation on the same profile.
Today every stage runs the models again, costing time and tokens and producing
a different ranking/opener than the one already reviewed or partially sent.

Persisting each validated model result by profile content lets a rerun of the
same profile reuse the existing rank choice and opener instead of calling the
ranking and opener models again.

## What Changes

- Add a local, best-effort cache under the configured `artifacts_dir` for
  validated prompt-ranking results and validated generated openers.
- Key ranking entries by the normalized profile content (name, vitals, ordered
  eligible prompts with their kind, topic, answer, and options), the ranker
  model, and a cache/prompt schema version; key opener entries by the same
  profile content plus the selected prompt, photo description, ranking reason,
  sender persona, configured opener examples, and ranker model.
- Save each result as soon as it is validated (ranking independently from
  opener generation), so a run that stops after ranking still reuses that
  choice on the next run.
- On a cache hit, return the stored ranking selection or opener after
  re-validating it against the current candidates or opener rules, without
  calling the model. Invalid, stale, corrupt, or unreadable entries are
  treated as misses and regenerated.
- Apply the cache to live runs and dry-run, so a dry-run previewed opener is
  reused by the following live run on the same profile. Profile inspection and
  qualification are unchanged: qualification verdicts and failed model results
  are not cached.
- Clear a profile's cached entries after its like is confirmed sent, so a later
  encounter of the same profile generates fresh results. Cache reads, writes,
  and cleanup are best effort and never change a run's stop reason, action
  sequence, or audit log contents.

## Capabilities

### New Capabilities

- `profile-result-cache`: Persistent content-addressed cache of validated
  profile ranking selections and generated openers, including keying,
  validation on read, partial-result persistence, corruption handling,
  confirmed-send cleanup, and best-effort storage behavior.

### Modified Capabilities

- `prompt-ranking`: Ranking may reuse a validated cached selection for the same
  profile and ranker configuration instead of invoking the model.
- `opener-generation`: Opener generation may reuse a validated cached opener
  for the same profile, selected prompt, and generation configuration instead
  of invoking the model.

## Impact

- Affects `hinge_auto/ranker.py` or a new cache module, `hinge_auto/runner.py`,
  and possibly `hinge_auto/openers.py`; artifacts under `artifacts_dir` gain a
  `model-cache` directory.
- Adds no new config keys or external dependencies; cache files are local JSON
  written atomically.
- Tests need temp artifact directories or an in-memory/no-op cache so cache
  hits do not leak across test cases; an unused/malformed cache never sends a
  like or replaces fail-closed model failure handling.
