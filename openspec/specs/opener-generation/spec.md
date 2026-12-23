# opener-generation Specification

## Purpose

Generate a fresh, ready-to-send Italian opener for each qualified profile's selected prompt using the configured OpenCode Go model and configured proven opener examples as style inspiration.

## Requirements

### Requirement: Model-generated opener for selected prompt
For every qualified profile, the system SHALL generate exactly one fresh Italian opener with the configured OpenCode Go model from the selected prompt's topic, answer/options (or validated photo description), and the profile context, using configured proven opener examples as style inspiration. It SHALL send the generated opener verbatim and SHALL NOT render placeholders or select from a static opener pool.

#### Scenario: Opener reacts to selected prompt
- **WHEN** a qualified profile has a selected prompt with a topic and answer or options
- **THEN** the generated opener is created from that selected prompt and profile context

#### Scenario: Proven examples guide style only
- **WHEN** configured opener examples are provided
- **THEN** they are included in the model prompt as style inspiration and the model is instructed not to copy them verbatim or output placeholders

#### Scenario: Unqualified profile does not generate opener
- **WHEN** a profile has no matched qualification signals
- **THEN** no opener generation request is made for that profile

### Requirement: Opener inspiration configuration
The system SHALL read opener inspiration examples from a non-empty configured list of non-empty strings and SHALL reject a configuration with a missing or empty list or with empty entries. The examples SHALL be style references only and SHALL never be sent as comments directly.

#### Scenario: Missing or empty inspiration config is rejected
- **WHEN** the configuration omits the opener inspiration list or contains an empty entry
- **THEN** startup validation fails with a configuration error

#### Scenario: Examples are not sent directly
- **WHEN** the model request is built from configured examples
- **THEN** the examples are sent only as inspiration and the outgoing comment is the model's generated opener

### Requirement: Strict opener result validation
The system SHALL require the model opener response to be strict JSON containing a single non-empty string field `opener`, SHALL trim surrounding whitespace, and SHALL reject malformed JSON, missing or empty values, and unresolved placeholder syntax.

#### Scenario: Valid opener is accepted
- **WHEN** the model returns strict JSON with a non-empty `opener` string
- **THEN** the trimmed opener is used as the comment text

#### Scenario: Malformed or empty response is rejected
- **WHEN** the model returns invalid JSON or a missing or empty `opener` value
- **THEN** the opener result is rejected

#### Scenario: Placeholder syntax is rejected
- **WHEN** the model returns an opener containing unresolved placeholder syntax such as `{name}`
- **THEN** the opener result is rejected

### Requirement: Opener generation failure is fail-closed
When the OpenCode service is unavailable, times out, or returns an invalid opener, the system SHALL stop with the `opener_generation_failed` stop reason, SHALL NOT send a like, and SHALL NOT fall back to a static opener.

#### Scenario: Service unavailable stops without sending
- **WHEN** opener generation fails because the OpenCode service cannot be reached
- **THEN** the run stops with `opener_generation_failed` and sends no like

#### Scenario: No static fallback
- **WHEN** opener generation fails
- **THEN** the system does not substitute a configured example or template

### Requirement: Dry-run reports generated opener
In dry-run mode the system SHALL generate and print the opener for the selected prompt without tap, key, text, or send input, and SHALL report `opener_generation_failed` without action input when generation fails.

#### Scenario: Dry-run prints generated opener
- **WHEN** dry-run processes a qualified profile and opener generation succeeds
- **THEN** it prints the generated opener and issues no tap, key, text, or send input

#### Scenario: Dry-run generation failure fails closed
- **WHEN** opener generation fails during dry-run
- **THEN** it prints `Stop reason: opener_generation_failed`, exits non-zero, and issues no action input
