# prompt-ranking Specification

## Purpose

Rank a qualified profile's eligible prompts and photo prompts using a vision-capable model, validate the result, and map the chosen prompt to the opener and like target.

## Requirements

### Requirement: Ranking candidate set
The system SHALL build ranking candidates from the profile's text prompts, including option prompts with their options, and photo prompts, and SHALL exclude videos and plain media without prompts.

#### Scenario: Option prompt is a candidate
- **WHEN** a profile contains a Two truths and a lie style prompt with options
- **THEN** that prompt and its option texts are included as one ranking candidate

#### Scenario: Photo prompt is a candidate
- **WHEN** a profile contains a photo prompt card
- **THEN** that photo prompt is included as a candidate and its card screenshot is available for ranking

#### Scenario: Video card is not a candidate
- **WHEN** a profile contains a video prompt or video card
- **THEN** it does not appear in the ranking input or candidate list

### Requirement: Ranker invocation through OpenCode
The system SHALL invoke the configured vision-capable model through the local OpenCode service using the existing OpenCode Go subscription, and SHALL send structured profile data plus screenshots of photo-prompt cards, unless a validated cached ranking result exists for the same profile content and ranker configuration, in which case it SHALL reuse that cached result without invoking the model.

#### Scenario: Ranker selects a prompt
- **WHEN** a qualified profile has eligible text or photo prompts and no valid cached ranking exists for its content and configuration
- **THEN** the ranker receives the structured candidate list and photo screenshots and returns a ranked choice

#### Scenario: Unqualified profile does not call the ranker
- **WHEN** a profile is not qualified by the Campania residence qualifier
- **THEN** no ranking request is made for that profile and no cached ranking is applied

#### Scenario: Cached ranking skips the model call
- **WHEN** a qualified profile matches a valid cached ranking for its profile content and ranker configuration
- **THEN** the cached ranking result is used and no model request is made for ranking

### Requirement: Strict ranking result validation
The system SHALL require the ranker result to identify one eligible candidate and SHALL reject missing, unknown, ambiguous, or malformed results.

#### Scenario: Unknown candidate is rejected
- **WHEN** the ranker returns a prompt identifier not present in the candidate list
- **THEN** the result is rejected and no like is sent

#### Scenario: Malformed output is rejected
- **WHEN** the ranker returns invalid JSON or lacks a selected candidate
- **THEN** the result is rejected and the run stops with a ranking failure reason

### Requirement: Ranking failure is fail-closed
The system SHALL stop the run with a distinct ranking failure stop reason when the OpenCode service is unavailable, times out, or returns an invalid result, and SHALL NOT send a like without a validated selection.

#### Scenario: OpenCode service unavailable
- **WHEN** the configured OpenCode service cannot be reached during ranking
- **THEN** the run stops with a ranking failure reason and sends no like

#### Scenario: Default failure policy
- **WHEN** ranking fails and no fallback is configured
- **THEN** the run does not fall back to an unranked prompt and sends no like

### Requirement: Chosen prompt drives opener and target
The system SHALL use the selected prompt's topic, answer or options, and any validated photo visual description as the input for generating the opener, and SHALL target the like control belonging to that selected prompt card.

#### Scenario: Opener uses chosen prompt
- **WHEN** the ranker selects a prompt with a topic and answer or options
- **THEN** the generated opener is based on that selected prompt rather than the first prompt on the profile

#### Scenario: Like control targets chosen card
- **WHEN** the selected prompt card is a text prompt or photo prompt
- **THEN** the like action uses that card's like control rather than the first visible like control on the profile

### Requirement: Photo prompt visual detail
The system SHALL allow the ranker's validated result to provide a short description of a selected photo prompt's visual answer for use as opener generation input when textual answer fields are absent.

#### Scenario: Photo prompt selected
- **WHEN** the ranker selects a photo prompt card whose answer exists only in the photo
- **THEN** the ranker-provided short visual description is passed to opener generation as the prompt detail
