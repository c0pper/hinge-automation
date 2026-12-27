# profile-vitals-stats Specification

## Purpose

Expose aggregated, normalization-aware insights from profile vitals recorded in
live-run audit logs, so operators can understand the profile pool, outcome
funnels, extraction coverage, and trends through the local dashboard without
modifying logs or the runner.

## Requirements

### Requirement: Vital normalization and value parsing

The stats aggregation SHALL canonicalize vital labels using the extraction
aliases (for example `Sexuality`/`Sexual orientation`, `Star sign`/`Zodiac
Sign`, `Location`/`Lives in`), parse `Age` as an integer and `Height` in
centimeters, converting historical and new metric or imperial values (for
example `168 cm`, `5 feet 4 inches`, `5'4"`, `64 inches`, `1.68 m`) to whole
centimeters at read time without rewriting audit logs, split comma-separated
values only for declared multi-select vitals
(`Dating intentions`, `Languages Spoken`, `Pets`, `Vices`), and leave free-text
vitals such as `Job` unsplit.

#### Scenario: Aliased labels merge
- **WHEN** two profile records label the same trait as `Sexuality` and `Sexual orientation`
- **THEN** their values are aggregated under one canonical vital dimension

#### Scenario: Malformed numeric values remain visible
- **WHEN** a profile has `Age` = `unknown` or `Height` = `tall`
- **THEN** the record is retained under an `unknown` bucket and counted as an invalid value

#### Scenario: Multi-select and free-text handling
- **WHEN** a profile has `Dating intentions` = `Long-term relationship, open to short` and a comma-containing `Job`
- **THEN** both intentions count as separate options while the job value stays intact

### Requirement: Pool distributions with outcome counts

The stats response SHALL include a `vitals` object with an age histogram and
summary statistics, categorical distributions for each canonical vital,
height distribution, top job values and job keyword counts, where every bucket
reports `seen`, `qualified`, and `sent` counts.

#### Scenario: Distribution counts by outcome
- **WHEN** profiles in the `30` age bucket include qualified and sent records
- **THEN** that bucket reports its total seen count plus qualified and sent counts

#### Scenario: Missing vitals are excluded from bucket percentages
- **WHEN** only half of the profiles have `Religion`
- **THEN** religion percentages use profiles with a recorded religion as the denominator while coverage reports the overall share

### Requirement: Coverage and data quality diagnostics

The `vitals` object SHALL report coverage for each canonical vital (count and
share of profiles with a non-empty value), raw labels observed, unmapped labels,
invalid age and height counts, vital completeness distribution, and per-run
coverage.

#### Scenario: Missing vital is shown in coverage
- **WHEN** only 1 of 12 profiles has a `Politics` vital
- **THEN** coverage reports `1` of `12` and the corresponding percentage

#### Scenario: Unknown raw label is surfaced
- **WHEN** a record contains a vital label not recognized as canonical
- **THEN** it appears in observed raw labels and unmapped labels without failing aggregation

### Requirement: Funnel view by vital scope

The dashboard SHALL let users view vital distributions for all profiles,
qualified profiles, or profiles with sent likes from one stats response,
displaying raw counts alongside qualification and send rates and indicating
when a denominator is a low sample.

#### Scenario: Switch scope without refetch
- **WHEN** a user switches the vitals scope from all profiles to sent
- **THEN** the charts update from the already loaded bucket counts without an additional API request

#### Scenario: Low sample indication
- **WHEN** a vital bucket or overall scope has a very small number of profiles
- **THEN** the dashboard marks it as a low sample rather than presenting the rate as definitive

### Requirement: Co-occurrence and per-run drift

The `vitals` object SHALL include pairwise co-occurrence counts for selected
low-cardinality vital pairs and per-run summaries containing profile count,
median age when available, top dating intention or relationship type, and
vital coverage.

#### Scenario: Co-occurrence pair counts
- **WHEN** multiple profiles have both `Relationship type` and `Dating intentions`
- **THEN** the response contains counts for each observed pair combination

#### Scenario: Per-run drift summary
- **WHEN** multiple runs contain profile records
- **THEN** each run appears in the drift summary with its profile count, median age, and coverage

### Requirement: Optional sender-relative comparisons

When valid sender configuration is available, the vitals stats SHALL include
an age-gap distribution against sender age, shared-language overlap against
sender languages, and intent overlap against sender looking-for intent. Missing
or invalid sender configuration SHALL NOT fail the stats request.

#### Scenario: Sender context available
- **WHEN** sender age, languages, and looking-for intent are configured validly
- **THEN** the response contains age-gap, shared-language, and intent-overlap comparisons

#### Scenario: Sender context unavailable
- **WHEN** the config file is missing or the sender section is invalid
- **THEN** the stats request succeeds and sender comparisons are marked unavailable

### Requirement: Redaction and small-sample privacy

By default the local dashboard SHALL show real aggregate counts; when
`redact=true` is requested, `/api/stats` SHALL omit sensitive vital dimensions
(`Sexuality`, `Ethnicity`, `Religion`, `Politics`) and hide buckets with fewer
than three profiles in remaining dimensions, reporting that suppression
occurred.

#### Scenario: Default local aggregates
- **WHEN** `/api/stats` is requested without redaction
- **THEN** all vital dimensions and bucket counts are returned

#### Scenario: Redacted aggregates
- **WHEN** `/api/stats?redact=true` is requested
- **THEN** sensitive dimensions are omitted, small buckets are hidden, and the response indicates redaction

### Requirement: Additive, resilient stats response

The existing `/api/stats` response fields and other endpoints SHALL remain
compatible, and malformed records, records without vitals, or an empty
artifacts directory SHALL produce empty or zero-value vitals statistics rather
than an error while preserving read-only scanning and caching.

#### Scenario: Logs without vitals
- **WHEN** all readable profile records lack vitals
- **THEN** `/api/stats` succeeds with empty distributions and zero coverage rather than failing

### Requirement: Dashboard vitals presentation

The Overview SHALL show a Profile Vitals section containing age and gender,
identity and intent, lifestyle, background and fun cards (including zodiac,
pets, languages, and top jobs), funnel by vital, data quality, co-occurrence,
per-run drift, and sender comparison cards when available, with scope toggle
and low-sample indicators and clear empty states.

#### Scenario: Vitals cards render populated data
- **WHEN** the stats response contains vitals data
- **THEN** the Overview renders the vitals cards with distributions, funnel rates, coverage, and fun metrics

#### Scenario: Empty vitals data
- **WHEN** the stats response has no vitals data
- **THEN** the vitals cards display empty states instead of errors
