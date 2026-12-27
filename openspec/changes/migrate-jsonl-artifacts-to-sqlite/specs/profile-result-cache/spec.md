# Spec Delta

## MODIFIED Requirements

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

### Requirement: Cache storage is best effort
Cache reads, writes, and cleanup SHALL be best effort. If the artifact database or a cache entry cannot be opened, created, read, written, or removed, the system SHALL continue the run, fall back to calling the model as on a miss where needed, emit at most a warning, and SHALL NOT change stop reasons, like counts, or device actions. Cache writes SHALL be atomic so an interrupted write cannot corrupt an existing valid entry.

#### Scenario: Unwritable cache directory does not alter the run
- **WHEN** the artifact database location cannot be written during a live run
- **THEN** the run still ranks, generates the opener, performs the normal device flow, and reports its normal stop reason and counts

#### Scenario: Interrupted write does not corrupt an existing entry
- **WHEN** a cache write is interrupted before completion
- **THEN** any previously valid entry for that key remains readable and the partial write is not returned as a result
