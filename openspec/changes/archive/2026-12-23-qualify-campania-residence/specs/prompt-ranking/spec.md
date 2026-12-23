# Spec Delta

## MODIFIED Requirements

### Requirement: Ranker invocation through OpenCode
The system SHALL invoke the configured vision-capable model through the local OpenCode service using the existing OpenCode Go subscription, and SHALL send structured profile data plus screenshots of photo-prompt cards.

#### Scenario: Ranker selects a prompt
- **WHEN** a qualified profile has eligible text or photo prompts
- **THEN** the ranker receives the structured candidate list and photo screenshots and returns a ranked choice

#### Scenario: Unqualified profile does not call the ranker
- **WHEN** a profile is not qualified by the Campania residence qualifier
- **THEN** no ranking request is made for that profile
