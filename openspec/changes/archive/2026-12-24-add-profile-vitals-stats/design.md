# Design

## Context

See `proposal.md` for motivation and
`specs/profile-vitals-stats/spec.md` for required behavior. The existing
dashboard already reads profile records through `StatsScanner` in
`hinge_auto/stats.py`; each record contains free-form `vitals` pairs that were
extracted with `VITAL_DISPLAY` aliases in `hinge_auto/profile.py`. The backend
is stdlib-first with an optional FastAPI layer, artifacts are read-only, and
responses must tolerate malformed or partial logs.

## Goals / Non-Goals

**Goals:**
- Keep vitals normalization and aggregation pure stdlib and independently
  testable from FastAPI and React.
- Preserve compatibility of existing `/api/stats` fields and all endpoints.
- Return rich per-bucket outcome counts once so the frontend can switch
  scopes locally without extra requests.
- Degrade gracefully on missing/invalid sender config, malformed vitals, and
  empty artifacts.
- Make redaction meaningful for aggregate vitals without breaking local
  full-fidelity viewing.

**Non-Goals:**
- No changes to the runner, extraction selectors, or audit JSONL schema.
- No persistence, database, or historical backfill; aggregation happens over
  the logs scanned on each request.
- No machine learning, clustering, or NLP beyond simple keyword tokenization
  for job values.
- No multi-user or remote exposure changes; binding stays local-only.
- No edits to existing dashboard totals, run table, or per-run detail cards
  beyond additive vitals presentation on the Overview.

## Decisions

### Dedicated stdlib `hinge_auto/vitals.py` module

Put canonical label mapping, value parsing, multi-select rules, and the
`build_vitals_stats(profiles, sender=None)` aggregate in a new pure module.
`StatsScanner.get_stats()` calls it and embeds the result as `vitals`. This
keeps `stats.py` focused on file scanning/caching and makes parsing rules easy
to test without fixtures on disk.

Alternative: put everything in `stats.py`. Rejected because `stats.py` already
handles scanning, run timing, and normalization; a separate module allows
focused unit tests and future CLI reuse.

### Shared canonical label table for extraction and analytics

Analytics must group `Sexuality` and `Sexual orientation`, `Star sign` and
`Zodiac Sign`, and `Location` and `Lives in` together without drifting from
the extractor's alias table. Extract the existing label-to-display mapping into
a stdlib-only shared constant (for example `hinge_auto/vital_labels.py`) and
have `profile.py` and `vitals.py` both use it.

Alternative: duplicate the mapping in `vitals.py`. Rejected because aliases
would silently diverge when extraction adds new labels.

### Declarative value semantics per canonical vital

Aggregation treats each canonical label as one of three kinds:
- **numeric** (`Age`, `Height`): parse integers and `NNN cm`; invalid or
  missing values go into an `unknown` bucket and are counted as invalid, never
  dropped silently.
- **multi-select** (`Dating intentions`, `Languages Spoken`, `Pets`, `Vices`):
  split on commas, trim values, count each option separately, with
  single-select values still counting once.
- **categorical/free-text** (all others): group values case-insensitively with
  display casing preserved from the most frequent original form; `Job` is never
  comma-split and additionally produces top keyword counts after tokenization
  and stopword filtering.

Each dimension carries a total profile count and per-bucket
`{seen, qualified, sent}` counts. For multi-select dimensions percentages use
the number of profiles with that vital present as denominator and UI labels
note that option totals can exceed 100%. Coverage uses all profiles regardless
of whether a vital is present. Percentages for categorical distributions use
profiles that recorded that vital, so missing data is surfaced by coverage
rather than distorting bars.

### Single payload with outcome counts instead of server scope filters

All vitals aggregates are computed over all profiles in one response, with
each bucket carrying `seen`, `qualified`, and `sent`. The frontend scope
selector chooses which count drives bar lengths and funnel rates; no
`/api/stats?scope=` parameter or refetch is needed. A server-side scope
parameter was considered but would increase request/state complexity and make
scope switching flicker during polling.

### Coverage, quality, co-occurrence, and drift built from the same profile set

Data-quality output reports per-canonical-vital coverage counts and shares,
raw labels observed, labels not recognized as canonical, invalid numeric
counts, profiles grouped by number of canonical vitals present, and coverage
per run. Co-occurrence computes occurrence counts for selected low-cardinality
pairs (Relationship type × Dating intentions, Children × Family plans) using
multi-select-expanded options. Per-run drift reuses each run's profiles and
includes run id, profile count, median age when available, top intent/type, and
coverage.

### Optional sender context injected by the web layer

`StatsScanner.get_stats(now=..., sender=...)` accepts an optional immutable
sender context (age, languages, looking_for). `web/app.py` loads minimal sender
fields lazily from `HINGE_CONFIG` or `config.json` using the existing config
validation where practical; missing, unreadable, or invalid config yields
`sender=None`. The vitals response then includes an explicit
`sender_available: false` marker, and the UI shows an unavailable state.
Sender-relative results include age-gap histogram/stats against sender age,
language overlap flags and counts against sender languages, and intent overlap
against sender looking-for text. No sender bio or other persona fields are
exposed in API responses.

Alternative: pass the whole parsed config to stats or read config inside
`vitals.py`. Rejected to keep the stats module pure and to minimize exposure of
sensitive config fields.

### Redaction and small-sample handling

Redaction is implemented in the pure stats layer with a `redact` flag on
`get_stats`, so it is unit-testable and independent of FastAPI. With
`redact=true`, sensitive categories (`Sexuality`, `Ethnicity`, `Religion`,
`Politics`) are omitted from dimensions and marked in an `omitted_dimensions`
list; remaining dimensions hide buckets with `seen < 3` and report hidden bucket
counts and profile counts. Coverage and quality diagnostics stay available but
also respect the minimum-bucket rule where individual small buckets would be
identifiable. Default local responses keep full counts; the frontend displays a
low-sample badge when the active scope denominator is below ten profiles.

Alternative: rely only on the frontend to hide sensitive values. Rejected
because redaction must protect API responses when `?redact=1` is shared.

### Additive API models and dedicated frontend component

Extend `StatsResponse` with a `vitals` model while keeping all existing fields
unchanged. Add a `web/src/Vitals.jsx` component imported by `Overview` to host
the scope toggle and vitals cards, reusing existing card/progress styles and
adding histogram, heatmap, and compact-list styles. Empty arrays/zero counts
render existing-style empty messages. Tests cover pure aggregation edge cases,
API response/redaction/sender behavior, and `npm run build`; no frontend test
framework is added.

Alternative: put all JSX into `App.jsx`. Rejected because `App.jsx` is already
large; a separate component keeps the vitals section isolated.

## Risks / Trade-offs

- [Alias table drift between extractor and analytics] → Share one stdlib
  mapping module and test alias coverage.
- [Free-text values create many thin buckets] → Keep job values top-N plus
  keyword counts, group case-insensitively, and cap long-tail display in the
  UI while retaining counts in the API.
- [Small-N aggregates can be identifying] → Low-sample badges by default and
  redaction mode suppressing sensitive dimensions and buckets under 3.
- [Payload growth with many dimensions and pairs] → Payload is computed from a
  small profile set and limited to selected co-occurrence pairs and top-N
  value lists; avoid unbounded raw value dumps beyond observed labels.
- [Config read exposes or breaks on bad config] → Load only sender age,
  languages, and looking-for, swallow config errors into `sender_available:
  false`, and never echo sender bio.
- [Polling recomputes aggregates every request] → Aggregation is O(profiles)
  over cached parsed logs; acceptable for dashboard scale, and can be memoized
  later if logs grow large.

## Migration Plan

Additive only: introduce the vitals module/response field and Overview section.
Existing logs work without changes; no schema migration. Rollback removes the
vitals response field, module, frontend section, and tests without affecting
audit artifacts or other dashboard views.
