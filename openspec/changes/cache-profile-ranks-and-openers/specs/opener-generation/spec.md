# Spec Delta

## MODIFIED Requirements

### Requirement: Model-generated opener for selected prompt
For every qualified profile, the system SHALL use one valid Italian opener for the selected prompt: either reuse a validated cached opener for the same profile content, selected prompt, and generation configuration, or generate a fresh one with the configured OpenCode Go model from the profile, sender, and configured example style context. The chosen opener SHALL be sent verbatim with no placeholders or static fallback pool.

#### Scenario: Opener reacts to selected prompt
- **WHEN** a qualified profile has a selected prompt with a topic and answer or options and no valid cached opener exists for its content and generation configuration
- **THEN** the generated opener is created from that selected prompt and profile context

#### Scenario: Cached opener skips the model call
- **WHEN** a qualified profile with its selected prompt and generation configuration matches a valid cached opener
- **THEN** the cached opener is returned and sent verbatim without calling the opener model again

#### Scenario: Proven examples guide style only
- **WHEN** configured structured opener examples are provided
- **THEN** they are included in the model prompt with their provenance as style inspiration and the model is instructed not to copy them verbatim or output placeholders

#### Scenario: Unqualified profile does not generate opener
- **WHEN** a profile has no matched qualification signals
- **THEN** no opener generation request is made for that profile and no cached opener is applied
