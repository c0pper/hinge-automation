# Spec Delta

## MODIFIED Requirements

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
