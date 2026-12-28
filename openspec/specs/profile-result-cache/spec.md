# profile-result-cache Specification

## Purpose

Persist validated profile ranking selections and generated openers so reruns
of an interrupted profile reuse them instead of calling the model again.

## Requirements

### Requirement: Persistent validated result cache
The system SHALL persist validated prompt-ranking results, validated compatibility verdicts, and validated generated openers in the artifact database under the configured `artifacts_dir` and SHALL reuse them for the same profile on subsequent live runs and dry-runs without calling the model for the cached stage. Cache entries SHALL hold only validated model outputs and SHALL NOT contain temporary photo screenshot paths.

#### Scenario: First run saves ranking and opener
- **WHEN** a qualified profile is ranked and its opener is generated successfully
- **THEN** the validated ranking result and the validated opener are saved as cache entries in the artifact database under `artifacts_dir`

#### Scenario: First run saves compatibility verdict
- **WHEN** a profile passing the hard rule receives a validated compatibility verdict
- **THEN** the validated compatibility verdict is saved as a cache entry in the artifact database under `artifacts_dir`

#### Scenario: Rerun reuses ranking and opener
- **WHEN** a run processes the same qualified profile content and configuration after a previous run cached its ranking and opener
- **THEN** the system returns the cached ranking selection and cached opener without invoking the ranker model and the selected prompt and opener match the cached values

#### Scenario: Rerun reuses compatibility verdict
- **WHEN** a run processes the same profile content and compatibility configuration after a previous run cached a valid compatibility verdict
- **THEN** the system reuses the cached verdict without invoking the compatibility model and follows the same compatibility decision policy

#### Scenario: Dry-run and live run share the cache
- **WHEN** a dry-run caches a qualified profile's ranking and opener and a live run later processes the same profile content and configuration
- **THEN** the live run reuses those cached results without calling the model again

### Requirement: Ranking cache key
Ranking cache keys SHALL include a cache schema version, a prompt-template version, the configured ranker model, and a canonical fingerprint of normalized profile content: name, ordered vitals, and ordered eligible prompts with kind, topic, answer, and options. Keys SHALL NOT include or depend on temporary screenshot paths.

#### Scenario: Same prompt and answer hits the cache
- **WHEN** a rerun extracts the same profile name, vitals, and eligible prompt topics, answers, and options in the same order with the same model and template version
- **THEN** the ranking cache key matches and the cached ranking result is reused

#### Scenario: Changed prompt, answer, or profile data misses the cache
- **WHEN** any eligible prompt topic, answer, option, prompt order, vital, or profile name differs from the cached profile content
- **THEN** the ranking cache key differs and ranking calls the model again

#### Scenario: Changed model or version misses the cache
- **WHEN** the configured ranker model, cache schema version, or prompt template version changes
- **THEN** entries written for the previous version are not reused and new ranking results are generated

### Requirement: Opener cache key
Opener cache keys SHALL include the same profile fingerprint and ranking key inputs plus the selected prompt content, validated photo description, ranking reason, sender persona payload, and configured opener examples payload. Keys SHALL NOT depend on temporary screenshot paths.

#### Scenario: Same profile and configuration hits the cache
- **WHEN** a rerun has the same profile content, selected prompt, photo description, ranking reason, ranker model, sender persona, and configured opener examples
- **THEN** the opener cache key matches and the cached opener is reused

#### Scenario: Changed generation configuration misses the cache
- **WHEN** the configured ranker model, sender persona, configured opener examples, selected prompt content, photo description, or ranking reason differs from a cached entry
- **THEN** the opener cache key differs and opener generation calls the model again

#### Scenario: Temporary screenshot path does not change the key
- **WHEN** the same profile is captured again with a different temporary photo screenshot path
- **THEN** the ranking and opener cache keys remain the same

### Requirement: Compatibility cache key
The compatibility cache key SHALL include the cache schema version, compatibility prompt-template version, configured compatibility model, a canonical fingerprint of normalized profile content (name, ordered vitals, and ordered non-video prompts with kind, topic, answer, and options), the sender persona payload, and the configured `compatibility.soft` criteria. Keys SHALL NOT include temporary screenshot paths or timeout settings.

#### Scenario: Same profile and compatibility configuration hits the cache
- **WHEN** a rerun has the same profile content, compatibility model, template version, sender persona, and soft criteria
- **THEN** the compatibility cache key matches and a cached valid verdict is reused

#### Scenario: Changed compatibility configuration or profile content misses the cache
- **WHEN** the compatibility model, template version, sender persona, soft criteria, or any profile name, vital, or non-video prompt content differs from a cached entry
- **THEN** the compatibility cache key differs and the compatibility model is called again

#### Scenario: Temporary screenshot path does not change the compatibility key
- **WHEN** the same profile is captured again with a different temporary photo screenshot path
- **THEN** the compatibility cache key remains the same

### Requirement: Independent partial result persistence
The system SHALL save a validated compatibility verdict as soon as compatibility evaluation succeeds, a validated ranking result as soon as ranking succeeds before opener generation starts, and a validated opener as soon as opener generation succeeds before any device action. Compatibility, ranking, and opener entries SHALL be stored independently so one stage's cached result can be reused when another stage has not yet succeeded.

#### Scenario: Run stops during ranking reuses cached compatibility verdict
- **WHEN** compatibility succeeds and is cached but ranking fails and stops with `ranking_failed`
- **THEN** a rerun of the same profile reuses the cached compatibility verdict without calling the compatibility model and only calls the ranking model

#### Scenario: Run stops during opener generation reuses cached ranking
- **WHEN** ranking succeeds and is cached but opener generation fails and stops with `opener_generation_failed`
- **THEN** a rerun of the same profile reuses the cached ranking without calling the ranking model and only calls the opener model

#### Scenario: Run stops after opener generation reuses both results
- **WHEN** ranking and opener generation succeed and a later device action stops the run before the like is confirmed sent, such as `unconfirmed_send`
- **THEN** a rerun of the same profile reuses both cached results without calling the ranking or opener model

#### Scenario: Failed model calls are not cached
- **WHEN** a compatibility, ranking, or opener model call raises a model unavailability, timeout, invalid response, or validation failure
- **THEN** no cache entry is written for that failed stage

### Requirement: Cache entry validation and corruption tolerance
Before returning any cached result, the system SHALL validate it against the current ranking candidate ids, current compatibility verdict validation rules, or current opener validation rules. Invalid, stale, incomplete, corrupt, or unreadable cache entries SHALL be treated as cache misses and the model result regenerated; cache read failures SHALL NOT stop the run or bypass model failure handling.

#### Scenario: Cached ranking references a candidate not in the current candidates
- **WHEN** a stored ranking entry contains a selected id or order that fails current candidate-id validation
- **THEN** the entry is ignored as a miss and the ranking model is called

#### Scenario: Cached compatibility verdict violates validation rules
- **WHEN** a stored compatibility entry is not strict JSON with a valid verdict, non-empty evidence list, and non-empty reason
- **THEN** the entry is ignored as a miss and the compatibility model is called

#### Scenario: Cached opener violates opener validation rules
- **WHEN** a stored opener entry is empty, over 255 characters, contains placeholder syntax, or otherwise fails opener validation
- **THEN** the entry is ignored as a miss and the opener model is called

#### Scenario: Corrupt or unreadable cache file is ignored
- **WHEN** a stored cache entry contains invalid JSON, has an unexpected shape, or cannot be read
- **THEN** the system treats it as a cache miss, regenerates the result, and the run outcome matches a normal cache miss

#### Scenario: Cache miss preserves model failure handling
- **WHEN** no valid cache entry exists and the compatibility model call fails or returns an invalid result
- **THEN** the failure is reported and the run continues to ranking and the like workflow

#### Scenario: Cache miss remains fail-closed for ranking and opener
- **WHEN** no valid cache entry exists and the ranking or opener model call fails or returns an invalid result
- **THEN** the run stops with the existing ranking or opener failure stop reason and sends no like

### Requirement: Confirmed-send cache cleanup
After a like is confirmed sent, the system SHALL remove the cached compatibility, ranking, and opener entries for that profile so any later encounter of the same profile content evaluates fresh. An unconfirmed send SHALL leave the cache entries in place for retry.

#### Scenario: Confirmed send clears the profile cache
- **WHEN** a like using cached or freshly generated results is confirmed sent
- **THEN** the cached compatibility, ranking, and opener entries for that profile content are removed

#### Scenario: Unconfirmed send keeps the cache for retry
- **WHEN** a like is not confirmed and the run stops with `unconfirmed_send`
- **THEN** the cached compatibility, ranking, and opener entries remain available for the next run

### Requirement: Cache storage is best effort
Cache reads, writes, and cleanup SHALL be best effort. If the artifact database or a cache entry cannot be opened, created, read, written, or removed, the system SHALL continue the run, fall back to calling the model as on a miss where needed, emit at most a warning, and SHALL NOT change stop reasons, like counts, or device actions. Cache writes SHALL be atomic so an interrupted write cannot corrupt an existing valid entry.

#### Scenario: Unwritable cache directory does not alter the run
- **WHEN** the artifact database location cannot be written during a live run
- **THEN** the run still ranks, generates the opener, performs the normal device flow, and reports its normal stop reason and counts

#### Scenario: Interrupted write does not corrupt an existing entry
- **WHEN** a cache write is interrupted before completion
- **THEN** any previously valid entry for that key remains readable and the partial write is not returned as a result

### Requirement: Cache does not cover qualification or alter audit records
The cache SHALL store only validated model compatibility verdicts, validated ranking selections, and validated openers. Location qualification verdicts and profiles skipped without reaching the compatibility model SHALL NOT be cached, and cache hits SHALL NOT change the fields recorded in the live-run audit log for compatibility, ranking, selected prompt, or opener.

#### Scenario: Ambiguous qualification still adjudicates through the model
- **WHEN** a profile requires model qualification and also has a cached compatibility verdict, ranking, or opener from an earlier run
- **THEN** location qualification still runs normally and only the compatibility, ranking, and opener stages may use cached results

#### Scenario: Validated compatibility verdict is cacheable
- **WHEN** a profile reaches a validated `compatible`, `incompatible`, or `unclear` compatibility verdict and is processed again with the same profile content and configuration
- **THEN** the cached verdict is reused without invoking the compatibility model again

#### Scenario: Audit log records the same fields on cache hit
- **WHEN** a qualified profile uses cached ranking and opener results and its like is confirmed sent
- **THEN** its profile audit record contains the ranking order and reason, selected prompt, opener, and status `sent` as with model-generated results
