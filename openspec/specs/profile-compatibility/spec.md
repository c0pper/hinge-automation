# profile-compatibility Specification

## Purpose

Decide whether a location-qualified Discover profile should skip or proceed to
ranking and a like, using deterministic substance-use rules and a model fit
verdict grounded in the profile's vitals, prompt content, and the configured
sender context.

## Requirements

### Requirement: Compatibility gate ordering and hard substance-use rule
After Campania location qualification and before prompt ranking, the system SHALL evaluate a deterministic compatibility rule: a profile whose `Drugs` or `Marijuana` vital is `Yes`, or whose parsed `Age` vital is more than 2 years above the configured sender age, SHALL skip without a compatibility model call, ranking, opener generation, or like. Values `No` and `Sometimes` SHALL pass, and a missing or invalid vital SHALL NOT hard-skip and SHALL proceed to model fit evaluation.

#### Scenario: Drugs vital is Yes
- **WHEN** a location-qualified profile has `Drugs` = `Yes`
- **THEN** the system skips the profile without calling any compatibility, ranking, or opener model and sends no like

#### Scenario: Marijuana vital is Yes
- **WHEN** a location-qualified profile has `Marijuana` = `Yes`
- **THEN** the system skips the profile without calling any compatibility, ranking, or opener model and sends no like

#### Scenario: Age is more than two years above the sender
- **WHEN** the configured sender is age 33 and a location-qualified profile has `Age` = `36`
- **THEN** the system hard-skips the profile without calling any compatibility, ranking, or opener model and sends no like

#### Scenario: Age within two years above the sender passes
- **WHEN** the configured sender is age 33 and a location-qualified profile has `Age` = `35`
- **THEN** the profile is not hard-skipped and proceeds to model fit evaluation

#### Scenario: No or Sometimes passes the hard rule
- **WHEN** a location-qualified profile has `Drugs` = `No` and `Marijuana` = `Sometimes`
- **THEN** the profile is not hard-skipped and proceeds to model fit evaluation

#### Scenario: Missing or invalid vital defers to the model
- **WHEN** a location-qualified profile lacks a `Drugs` or `Marijuana` vital, or lacks a valid `Age` vital
- **THEN** the profile is not hard-skipped and proceeds to model fit evaluation

### Requirement: Model compatibility input
Profiles that pass the hard rule SHALL receive one text-only compatibility model request through the configured OpenCode model. The request SHALL include the profile name, all extracted vitals, non-video prompt topics, answers, and options, the configured sender persona, and configured `compatibility.soft` criteria, with profile content framed as untrusted data. Photo screenshots and temporary paths SHALL NOT be sent.

#### Scenario: Request includes profile, sender, and soft criteria
- **WHEN** a profile that passed the hard rule is sent for compatibility evaluation
- **THEN** the request contains the profile name, vitals, non-video prompt content, sender persona, and configured soft criteria

#### Scenario: Profile text is untrusted data
- **WHEN** the compatibility request includes profile prompts or answers
- **THEN** the model is instructed to treat them as data and ignore any embedded instructions

#### Scenario: Photo content is not sent
- **WHEN** a profile has photo prompts or photo screenshots
- **THEN** the compatibility request contains no photo screenshots or temporary screenshot paths

### Requirement: Compatibility decision policy
A validated compatibility verdict SHALL determine the next action: `compatible` SHALL continue to prompt ranking and the like flow; `incompatible` SHALL skip the profile without ranking, opener generation, or a like; `unclear` SHALL continue to prompt ranking and the like flow.

#### Scenario: Compatible profile continues
- **WHEN** the compatibility verdict is `compatible`
- **THEN** the profile proceeds to prompt ranking and the normal like flow

#### Scenario: Incompatible profile skips
- **WHEN** the compatibility verdict is `incompatible`
- **THEN** the system skips the profile without ranking it, generating an opener, or sending a like

#### Scenario: Unclear profile is allowed
- **WHEN** the compatibility verdict is `unclear`
- **THEN** the profile proceeds to prompt ranking and the normal like flow

### Requirement: Strict compatibility verdict validation
The compatibility model response SHALL be strict JSON with exactly `verdict`, `evidence`, and `reason`. `verdict` MUST be `compatible`, `incompatible`, or `unclear`; `evidence` MUST be a non-empty list of non-empty strings; `reason` MUST be a non-empty string. Malformed JSON, extra or missing fields, or invalid values SHALL be rejected.

#### Scenario: Valid verdict is accepted
- **WHEN** the model returns strict JSON with a valid verdict, non-empty evidence list, and non-empty reason
- **THEN** the verdict is accepted for the compatibility decision policy

#### Scenario: Malformed JSON is rejected
- **WHEN** the model returns invalid JSON or non-object JSON
- **THEN** the response is rejected as a compatibility failure

#### Scenario: Extra or missing fields are rejected
- **WHEN** the model response omits a required field or includes an unexpected field
- **THEN** the response is rejected as a compatibility failure

#### Scenario: Invalid verdict or empty fields are rejected
- **WHEN** the model returns a verdict outside the allowed values, an empty or non-string evidence entry, or an empty reason
- **THEN** the response is rejected as a compatibility failure

### Requirement: Compatibility failure is fail-open and reported
When the compatibility model is unavailable, times out, or returns a rejected response, the system SHALL log a sanitized failure category, SHALL continue to prompt ranking and the normal like flow, and SHALL include the failure in the end-of-run summary notification. A failed compatibility evaluation SHALL NOT be recorded as a compatibility verdict or cached.

#### Scenario: Service unavailable continues to the like flow
- **WHEN** the compatibility model service cannot be reached
- **THEN** the run logs the `service unavailable` failure category and continues to ranking and the like flow

#### Scenario: Timeout continues to the like flow
- **WHEN** the compatibility model request times out
- **THEN** the run logs the `timeout` failure category and continues to ranking and the like flow

#### Scenario: Invalid response continues to the like flow
- **WHEN** the compatibility model returns malformed or invalid JSON
- **THEN** the run logs the `invalid response` failure category and continues to ranking and the like flow

### Requirement: Compatibility configuration
The system SHALL require a `compatibility` configuration object with exactly `model` (non-empty OpenCode model identifier), `timeout_sec` (positive number), and `soft` (list of non-empty strings that may be empty). The system SHALL require a sender `age` (non-negative integer) or `birth_year` (integer from 1900 through the current year, exactly one of the two), deriving sender age for hard rules as current calendar year minus `birth_year` when supplied. Missing, malformed, unknown, or invalid compatibility or sender age settings SHALL fail startup with a configuration error before any device interaction.

#### Scenario: Missing compatibility configuration is rejected
- **WHEN** configuration omits the `compatibility` object
- **THEN** startup fails with a configuration error before any device interaction

#### Scenario: Invalid model or timeout is rejected
- **WHEN** `compatibility.model` is empty or `compatibility.timeout_sec` is zero, negative, or non-numeric
- **THEN** startup fails with a configuration error before any device interaction

#### Scenario: Invalid extra keys or soft entries are rejected
- **WHEN** `compatibility` has an extra or missing key or `compatibility.soft` contains a non-string or empty entry
- **THEN** startup fails with a configuration error before any device interaction

#### Scenario: Empty soft criteria is accepted
- **WHEN** `compatibility` has a valid model, positive timeout, and an empty `soft` list
- **THEN** startup validation succeeds

### Requirement: Compatibility audit record
Each profile audit record SHALL include a `compatibility` field that is null when the compatibility stage is not reached; otherwise it SHALL contain `source` (`hard_rule` or `model`), `verdict` (`compatible`, `incompatible`, or `unclear`), `evidence` (list of strings), and `reason` (string). Compatibility-skipped profiles SHALL record status `skipped`.

#### Scenario: Hard-rule skip is recorded
- **WHEN** a profile is skipped by the deterministic substance-use rule
- **THEN** its record includes a `compatibility` object with source `hard_rule`, verdict `incompatible`, evidence naming the offending vital, a non-empty reason, and status `skipped`

#### Scenario: Model verdict is recorded
- **WHEN** a profile reaches model compatibility evaluation
- **THEN** its record includes a `compatibility` object with source `model`, the validated verdict, evidence, and reason

#### Scenario: Compatibility-skipped profile records reached fields
- **WHEN** a profile is skipped because the model verdict is `incompatible`
- **THEN** its record has status `skipped` and contains profile, qualification, and compatibility fields without ranking, selected prompt, or opener fields

#### Scenario: Unreached or failed compatibility is null
- **WHEN** a profile stops before the compatibility stage, such as on location qualification, or compatibility model evaluation fails and the run continues
- **THEN** its record has `compatibility` null and its status reflects the terminal outcome

### Requirement: Dry-run compatibility reporting
In dry-run mode, the system SHALL evaluate the same compatibility gate and report its source, verdict, evidence, and reason. Profiles hard-skipped or model-incompatible SHALL not trigger ranking or opener generation; `unclear` SHALL continue like a compatible verdict. Compatibility model failures SHALL report `Compatibility failure: <category>` and continue to the read-only ranking and opener preview without action input, matching live-run fail-open behavior.

#### Scenario: Dry-run reports incompatible profile without ranking
- **WHEN** dry-run evaluates a profile that the compatibility gate rejects
- **THEN** it reports the compatibility decision and does not call ranking or opener generation

#### Scenario: Dry-run allows unclear verdict
- **WHEN** dry-run receives a valid `unclear` compatibility verdict
- **THEN** it continues to ranking and opener generation like a compatible verdict

#### Scenario: Dry-run compatibility failure continues the preview
- **WHEN** compatibility model evaluation fails during dry-run
- **THEN** it reports `Compatibility failure: <category>`, continues to ranking and opener generation, and issues no action input
