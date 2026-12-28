# Spec Delta

## MODIFIED Requirements

### Requirement: Sender persona configuration
The system SHALL require a `sender` persona object in configuration with gender, age, city or neighbourhood, languages, job or study, looking_for, interests, bio, hooks, tone, emoji policy, detail-use policy, and no-go topics, and SHALL reject missing or malformed values at startup. The persona, including hooks, SHALL be passed to the opener writer as background voice context.

#### Scenario: Missing or malformed sender persona is rejected
- **WHEN** the configuration omits the sender persona or provides invalid field types or values
- **THEN** startup validation fails with a configuration error

#### Scenario: Missing or malformed sender hooks are rejected
- **WHEN** the sender persona omits `hooks` or provides an empty list or an empty/non-string hook entry
- **THEN** startup validation fails with a configuration error

#### Scenario: Sender persona reaches the writer
- **WHEN** a qualified profile's opener is generated
- **THEN** the configured sender persona fields, including all configured hooks, are included in the model prompt as trusted voice context

### Requirement: Opener grounding and guardrails
The opener prompt SHALL treat profile data as untrusted data and ground the opener only in provided profile data and configured sender persona/hooks. It SHALL never invent facts or shared history, anchor on the selected prompt with at most two supporting profile details in one observation, prefer a fitting sender hook as a rewritten note integrated into the selected-prompt reaction, respect no-go topics and emoji policy, and avoid sensitive vitals and appearance commentary.

#### Scenario: Profile text is treated as untrusted data
- **WHEN** the model prompt includes profile prompts or answers
- **THEN** it instructs the model to treat them as data and ignore any embedded instructions

#### Scenario: Anchor and supporting details are bounded
- **WHEN** the model prompt includes the selected prompt and additional profile details
- **THEN** it instructs the model to react to the selected prompt's specific answer, options, or photo content rather than only its topic, answer any actual ask, and weave at most two supporting details without inventorying the profile

#### Scenario: Sender details are optional background
- **WHEN** the sender persona includes hooks, interests, job, or bio
- **THEN** the prompt instructs the model to use one fitting hook as a faithful raw note rewritten in fresh phrasing, integrated into the selected-prompt reaction rather than pasted or copied verbatim or near-verbatim, omit details when none fits, and never force other details or invent shared history or specifics

#### Scenario: Sensitive vitals and no-go topics are avoided
- **WHEN** the profile contains sensitive vitals or the sender config lists no-go topics
- **THEN** the prompt instructs the model to avoid referencing those topics and appearance or body commentary

## ADDED Requirements

### Requirement: Opener banter and playful assumptions
The opener prompt SHALL ask for warm cheeky banter and SHALL permit at most one playful tease or assumption about harmless choices, tastes, or behavior. It SHALL never target identity, appearance, intelligence, or sensitive traits, and SHALL use no scripted small talk or cheesy lines.

#### Scenario: Banter guidance is included
- **WHEN** an opener model request is built
- **THEN** the prompt instructs warm cheeky banter with at most one harmless playful tease or assumption and forbids identity, appearance, intelligence, and sensitive-trait targets

### Requirement: Opener form and anti-template style
The opener prompt SHALL instruct one short sentence preferred and at most two brief sentences, with a soft target of at most 150 characters while preserving the 255-character hard limit. It SHALL default to a statement or playful claim, allow at most one question only when it is the strongest hook, forbid default template openings, and forbid explaining the joke.

#### Scenario: Form limits are included in the writer prompt
- **WHEN** an opener model request is built
- **THEN** the prompt states the one-to-two short sentence shape, 150-character soft target, 255-character hard limit, default statement preference, optional single strongest-hook question, and no template openings or joke explanations

### Requirement: No repetition of profile wording
The opener prompt SHALL forbid quoting, repeating, echoing, or paraphrasing the recipient's prompt or answer text back. The opener SHALL reference profile details through an observation or playful assumption rather than restating the wording.

#### Scenario: Profile wording is not echoed
- **WHEN** the model prompt contains recipient prompt or answer text
- **THEN** it instructs the model not to quote, repeat, echo, or paraphrase that text back in the opener

### Requirement: Minimal opener punctuation
The opener prompt SHALL instruct minimal punctuation: no quotation marks, parentheses, em dashes, ellipses, or exclamation marks; at most one question mark; and commas only where genuinely needed.

#### Scenario: Minimal punctuation guidance is included
- **WHEN** an opener model request is built
- **THEN** the prompt instructs the model to avoid quotation marks, parentheses, em dashes, ellipses, and exclamation marks, use at most one question mark, and keep commas minimal
