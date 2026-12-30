# opener-generation Specification

## Purpose

Generate a fresh, ready-to-send Italian opener for each qualified profile's selected prompt using the configured OpenCode Go model and configured proven opener examples as style inspiration.

## Requirements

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

### Requirement: Opener inspiration configuration
The system SHALL read opener examples from a non-empty configured list of structured objects, each with a non-empty `opener`, a `kind` of `text` or `photo`, and for `text` examples a non-empty `prompt` and optional `answer`. It SHALL reject missing or empty lists, missing or empty required fields, unsupported kinds, and extra fields. Examples SHALL be style references only and SHALL never be sent as comments directly.

#### Scenario: Missing or empty inspiration config is rejected
- **WHEN** the configuration omits the opener inspiration list or contains an empty list or entry
- **THEN** startup validation fails with a configuration error

#### Scenario: Malformed structured example is rejected
- **WHEN** an opener example lacks its opener text, uses an unsupported kind, omits a required prompt on a text example, or contains an extra field
- **THEN** startup validation fails with a configuration error

#### Scenario: Examples retain provenance and are all included
- **WHEN** the model request is built from configured examples
- **THEN** every configured example is sent with its kind, prompt and answer when present, and opener text

#### Scenario: Examples are not sent directly
- **WHEN** the model request is built from configured examples
- **THEN** the examples are sent only as inspiration and the outgoing comment is the model's generated opener

### Requirement: Strict opener result validation
The system SHALL require the model opener response to be strict JSON containing a single non-empty string field `opener`, SHALL trim surrounding whitespace, and SHALL reject malformed JSON, missing or empty values, unresolved placeholder syntax, and trimmed openers longer than 255 characters.

#### Scenario: Valid opener is accepted
- **WHEN** the model returns strict JSON with a non-empty `opener` string of at most 255 characters
- **THEN** the trimmed opener is used as the comment text

#### Scenario: Malformed or empty response is rejected
- **WHEN** the model returns invalid JSON or a missing or empty `opener` value
- **THEN** the opener result is rejected

#### Scenario: Placeholder syntax is rejected
- **WHEN** the model returns an opener containing unresolved placeholder syntax such as `{name}`
- **THEN** the opener result is rejected

#### Scenario: Overlong opener is rejected
- **WHEN** the model returns an opener whose trimmed text is longer than 255 characters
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

### Requirement: Sender persona configuration
The system SHALL require a `sender` persona object in configuration with gender, age or birth_year (exactly one, deriving age from the current calendar year when birth_year is configured), city or neighbourhood, languages, job or study, looking_for, interests, bio, hooks, tone, emoji policy, detail-use policy, and no-go topics, and SHALL reject missing or malformed values at startup. The persona, including hooks, SHALL be passed to the opener writer as background voice context with the resolved age.

#### Scenario: Missing or malformed sender persona is rejected
- **WHEN** the configuration omits the sender persona or provides invalid field types or values
- **THEN** startup validation fails with a configuration error

#### Scenario: Missing or malformed sender hooks are rejected
- **WHEN** the sender persona omits `hooks` or provides an empty list or an empty/non-string hook entry
- **THEN** startup validation fails with a configuration error

#### Scenario: Sender persona reaches the writer
- **WHEN** a qualified profile's opener is generated
- **THEN** the configured sender persona fields, including all configured hooks, are included in the model prompt as trusted voice context

### Requirement: Profile and ranking context payload
The opener writer SHALL receive the full non-video profile context: every eligible prompt with the selected prompt marked, all extracted vitals, the selected prompt details, and the ranking reason. For a selected photo prompt, the writer SHALL receive the selected photo-prompt screenshot when available together with the validated visual description; videos SHALL remain excluded.

#### Scenario: Writer sees other prompts and ranking reason
- **WHEN** an opener is generated for a qualified profile
- **THEN** the model prompt includes all non-video prompts, the selected prompt marker, all vitals, and the ranking reason

#### Scenario: Selected photo screenshot is attached
- **WHEN** a photo prompt is selected and its screenshot was captured
- **THEN** the screenshot is still available after ranking and is attached to the opener generation request along with the validated photo description

#### Scenario: Photo description remains the fallback
- **WHEN** a photo prompt is selected but no screenshot is available
- **THEN** opener generation proceeds with the validated photo visual description

#### Scenario: Videos stay excluded
- **WHEN** a profile contains video prompts or video cards
- **THEN** they are absent from the opener writer's prompt context

### Requirement: Opener language and gender agreement
Generated openers SHALL always be in Italian. Recipient pronouns, adjectives, and participles SHALL follow the profile's `Gender` vital; when that vital is absent the writer SHALL use neutral phrasing rather than infer gender from the name. First-person agreement SHALL follow the sender's configured gender.

#### Scenario: Opener is always Italian
- **WHEN** an opener is generated from a profile containing English or other non-Italian text
- **THEN** the generated opener is in Italian

#### Scenario: Recipient gender drives agreement
- **WHEN** the selected profile's `Gender` vital is present
- **THEN** the prompt instructs the model to use that gender for second-person pronouns and agreement

#### Scenario: Missing gender uses neutral phrasing
- **WHEN** the selected profile has no `Gender` vital
- **THEN** the prompt instructs the model to use neutral phrasing and not infer gender from the name

#### Scenario: Sender gender drives first-person agreement
- **WHEN** the sender persona has a configured gender
- **THEN** the prompt instructs the model to use that gender for first-person agreement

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
