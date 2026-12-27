# Spec Delta

## MODIFIED Requirements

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
