# Hinge Discover Automation

## Quick start

From the repository root, with Hinge open on Discover and `adb` + `opencode`
available (`ANDROID_SERIAL=<serial>` if multiple devices are connected):

```sh
# Read-only inspection of the current profile
python3 -m hinge_auto --inspect-profile --config config.json

# Dry run: extract, rank, generate opener, no taps/sends
python3 -m hinge_auto --dry-run --config config.json

# Live run: continues until Hinge's like/subscription limit (default no cap)
python3 -m hinge_auto --config config.json

# Live run with an explicit small cap (use --dry-run first)
python3 -m hinge_auto --config config.json --max 1

# Live run with extra diagnostic screenshots/node snapshots/event log
python3 -m hinge_auto --debug --config config.json
```

See [Requirements](#requirements) and [Usage](#usage) below.

A small Python 3 command-line tool that drives Hinge Discover on an
adb-connected Android phone. It scrolls through each profile, extracts text
prompts, option prompts, photo prompts, and vitals, qualifies profiles by current
Campania residence (the Naples area) using a bundled Campania gazetteer and
model adjudication for ambiguous cues, evaluates a hybrid profile compatibility
gate (deterministic substance-use hard rule followed by a text-only model fit
verdict using the profile data, sender persona, and configured soft criteria),
ranks eligible prompts and generates a fresh Italian opener with a
vision-capable model through the local OpenCode service for the selected
prompt, sends one like with that model-generated opener comment targeting the
selected prompt's own like control, and stops cleanly at the out-of-likes /
subscription boundary or an unexpected screen. If Hinge shows a pre-send Rose
upsell sheet, the tool taps only `Send Like anyway`.

> **Risk warning:** automated activity violates Hinge's Terms of Service and
> can lead to account restriction or loss. The tool sends real likes and
> comments to real people. Use `--dry-run` first, add `--max N` when you want
> a supervised cap, and accept this risk yourself. The tool has no evasion or
> anti-detection behaviour.

## Requirements

- Python 3 standard library only for the core CLI (no pip dependencies; the
  optional web dashboard uses `uv` and an optional `web` extra in
  `pyproject.toml`).
- `adb` on `PATH` (or `ADB=/path/to/adb`), with Android platform-tools.
- One online Android device with Hinge (`co.hinge.app`) open on Discover.
  If more than one device is online, set `ANDROID_SERIAL=<serial>`.
- `opencode` on `PATH` with a working local OpenCode service and an active
  OpenCode Go subscription for `opencode-go/deepseek-v4.1-flash` (text and
  image input). Ambiguous profiles use the configured qualification model
  through OpenCode for text-only Campania residence adjudication; profiles
  passing location qualification and the deterministic compatibility hard rule
  use the configured compatibility model for a text-only fit verdict; allowed
  profiles additionally use the model for prompt ranking and opener generation.
  Deterministically clear location profiles require no qualification model
  call, and hard-rule compatibility skips require no compatibility model call.
  No API key is stored in the repository or read from config; the local
  OpenCode service uses the existing OpenCode Go auth. `--inspect-profile` uses
  the same location qualifier (including model adjudication for ambiguous
  profiles) and does not call compatibility evaluation, the ranker, or opener
  writer.
- The phone must have ADBKeyboard installed and enabled
  (`com.android.adbkeyboard/.AdbIME`). All typed text (ASCII and non-ASCII) is
  sent through ADBKeyboard: the tool verifies the IME switch became active
  before typing and keeps the invisible ADBKeyboard active through the run so
  the usual soft keyboard cannot cover Hinge controls or be dismissed with a
  navigation-risk Back key; the previous IME is restored in run cleanup. The
  emulator lifecycle scripts also enable ADBKeyboard and set it as the device
  default IME before launching Hinge, persisted in the AVD data volume.
- Disable or force-stop other accessibility automation during a run if
  `uiautomator dump` fails with `ERROR: null root node returned by
  UiTestAutomationBridge` (for example, SD Maid SE's automation service was
  observed to interfere on the connected phone).

## Setup

```sh
# Show the CLI help
python3 -m hinge_auto --help

# Optional read-only smoke check of the adb UI layer (prints node labels)
python3 -m hinge_auto.ui texts

# Run the unit test suite (no phone needed)
python3 -m unittest discover -s tests
```

No installation or environment setup is required; run commands from this
repository root.

### Web stats dashboard (optional)

The dashboard is optional and keeps the core CLI dependency-free. Python web
dependencies live in the `web` extra and are managed with `uv`; the React
frontend lives under `web/` and is built with npm.

```sh
# Install Python web dependencies
uv sync --extra web

# Build the React frontend
cd web
npm install
npm run build
cd ..

# Run locally only (bound to loopback). The dashboard requires both
# credentials; replace the placeholder values with a strong password and a
# random signing secret.
HINGE_DASHBOARD_PASSWORD='placeholder-strong-password' \
HINGE_DASHBOARD_SECRET='placeholder-random-signing-secret' \
uv run uvicorn hinge_auto.web.app:app --host 127.0.0.1 --port 8000

# Local opt-in deletion mode (still bound to loopback)
HINGE_DASHBOARD_PASSWORD='placeholder-strong-password' \
HINGE_DASHBOARD_SECRET='placeholder-random-signing-secret' \
HINGE_ALLOW_RUN_DELETE=1 uv run uvicorn hinge_auto.web.app:app --host 127.0.0.1 --port 8000
```

For frontend development, run the API on `127.0.0.1:8000` as above and start
Vite in another terminal:

```sh
cd web
npm run dev
```

Vite serves the dev UI on `127.0.0.1:5173` and proxies `/api` requests to the
FastAPI server. Open `http://127.0.0.1:8000` (built app) or
`http://127.0.0.1:5173` (dev).

The dashboard reads runs and profiles from the SQLite artifact database at
`<artifacts_dir>/hinge.db` (artifact directory default `artifacts/`, override
with `HINGE_ARTIFACTS_DIR`; database override with `HINGE_DB_PATH`; point the
frontend build at another directory with `HINGE_WEB_DIST_DIR`). The database is
the canonical store for live-run audit records and model-result cache entries.
Import existing legacy `run-*.jsonl` logs and `model-cache` JSON files once
with `python3 -m hinge_auto migrate-artifacts --config config.json` before
serving. Read routes never modify stored records or assets. When started with
`HINGE_ALLOW_RUN_DELETE=1` (still local-only), the Runs table and run detail
expose a delete action for completed runs; it requires explicit confirmation
naming the run and permanently removes the run's database record and profile
records, its safely resolved stop screenshot, and its
`profile-photos/<run_id>/` directory. Legacy `run-*.jsonl` files, shared
model-cache entries in the database, `debug`, and `timer` content, other runs,
and unrelated files are never removed; in-progress runs are refused.
Selecting a run keeps the URL in sync via `?run=<run_id>`, so a direct link
such as `https://hinge.lainchan.cc/?run=run-20261224-200000-000000` opens that
run's detail view; `?redact=1` or `?redact=true` is preserved, and unknown run
IDs show the unable-to-load-run state with a working Back to overview action.
End-of-run ntfy summaries link to this form. Rebuild `web/dist` and redeploy
the dashboard container or service after frontend changes so deep links are
served by the new SPA bundle.

Overview and Profile Vitals cards use locally bundled Apache ECharts
visualizations instead of one shared horizontal bar style: donuts and stacked
composition bars for outcome mixes, lollipop rankings for categories, vertical
histograms for age and height, a value funnel, a co-occurrence heatmap,
treemaps for jobs, drift trend charts, sender age-gap and gauge comparisons, a
radial coverage chart, a run comparison bubble scatter, and a completion
gauge. Each chart follows the light/dark theme, respects reduced-motion
preferences, and offers an expandable exact-value table. Vital chart marks
with profile filters keep the same click-through and keyboard links as the
previous lists; scope switching still reuses the already loaded stats. No
chart data is fetched from external services.

The dashboard also has section navigation. On screens at least `1024px` wide,
a sticky sidebar beside the content lists the Overview sections (KPIs, Metric
Breakdowns, Extraction, Run comparison, Profile Vitals, nested Profile Vitals
groups, and Runs); on run detail it lists the run header/meta, summary comparison,
Standout rose, and Profiles sections. Below `1024px`, a floating burger button stays fixed on
screen while scrolling (bottom-right) and opens an off-canvas drawer with a
backdrop; it closes on item selection, backdrop click, Escape, or the close
button, and Escape returns focus to the burger. Navigation is
hidden while loading, on error, and in the no-runs empty state; unavailable
Profile Vitals groups are omitted. Clicking an entry smooth-scrolls to the
section, scroll-spy highlights the active entry with `aria-current`, and the
URL hash updates while preserving `?run=` and `?redact=`. Section hashes are
shareable, for example `?redact=1#vitals-lifestyle` or
`?run=<run_id>#run-profiles`, and switching between overview and run detail
clears incompatible hashes. Rebuild and redeploy the dashboard after frontend
changes so the navigation bundle is served.

The **Profiles** page lives at `/profiles`, reached from the Overview /
Profiles switch in the header (which also updates browser history and keeps
`?redact` in the URL). Existing run detail stays at `/?run=<run_id>`; **Go to
run** on a profile card or in its details sheet opens that URL with redaction
preserved, and browser Back returns to the Profiles URL including its active
search, sort, and filters. The section sidebar/drawer is hidden on Profiles.
Search, sort, direction, and filter controls are synchronized into the
`/profiles` query string with `replaceState`, so reloading or sharing a URL such
as `/profiles?q=Maria&sort=vital&vital=Age&dir=desc&status=sent` restores the
same controls and results. Invalid sort/direction/filter values in the URL are
sanitized back to defaults. Clicking a vital distribution bucket or funnel row
on the Overview opens `/profiles` pre-filtered to that vital value (for example
`?vital_filter=Drinking&vital_value=Sometimes`), carrying the active
All/Qualified/Sent scope and redaction mode across as profile filters.

Profiles are fetched server-side in 50-row pages: the toolbar has search (name
or run ID), a grouped Sort select (newest, run, name, status, extraction
completeness, vitals count, and vital dimensions including age, height,
drinking, smoking, education, children, family plans, languages, zodiac,
gender, relationship type, dating intentions, sexuality, religion, ethnicity,
politics, job, school, location, hometown, and pets), an ascending/descending
toggle, and a Filters panel for run, status, qualification verdict,
compatibility verdict, compatibility source, gender, minimum/maximum age, and
extraction completeness. Active filters appear as removable chips and have a
**Clear all** action that leaves search, sort, and direction untouched. When
filters are active, profile cards move matching pills into a promoted matched
row above the remaining pills, deduplicated and ordered like the active filter
chips, and highlight them with the active-filter primary palette plus a filter
icon and screen-reader text. Filter-target vitals are always shown even outside
the default headline vitals, with vital label aliases normalized to canonical
filter labels, band filters showing the profile's actual value, and active
`not_reached` verdicts shown as a pill; compatibility verdict/source pills
follow the same matched-pill promotion and highlight behavior. Unfiltered cards
and run-detail cards are unchanged aside from compatibility pills on Profiles
cards. Loading, initial error with retry, no-profiles-yet, and no-match states
are distinct, and compact cards show sequence, name, run/date, status,
qualification and compatibility pills, headline vitals, **Go to run**, and
**Details**. **Load more** appends the next 50 rows with a `Showing X of Y`
counter until the end; cards use `content-visibility` so only the loaded range
is rendered.

**Details** opens an accessible modal sheet that lazily requests
`GET /api/profiles/{run_id}/{sequence}` the first time a profile is opened and
caches the result by profile identity, revision, and redaction mode until the
next refresh. The sheet slides in from the right on viewports at least `768px`
wide and up from the bottom on narrower screens, with internal scrolling,
loading/error/retry states, run context, **Go to run**, and the full vitals,
qualification, compatibility (source, verdict, reason, and collapsible
evidence; "Compatibility not reached" for legacy records), selected prompt,
ranking, and opener. Compatibility-skipped profiles retain status `skipped`
with the compatibility reason explaining the skip. In redacted mode the sheet
keeps compatibility source and verdict visible while hiding evidence and
reason with a hidden-details note. It uses
`role="dialog"`/`aria-modal`, locks background scroll, traps focus and returns
focus to the triggering Details button, closes on Escape, backdrop click, or
the close button, and disables animation under `prefers-reduced-motion`.
Automatic 5-second refresh (plus focus/visibility refreshes) detects
`revision`/`total` changes, refetches the already loaded range by cursor chain,
and preserves loaded pages, controls, scroll position, and an open details
sheet; on refresh failure the previous rows and banner stay visible, with a
Retry action. Only summary rows are returned for the list, keeping paginated
payloads bounded for thousands of profiles.

Auto-refresh works without restarting anything: each API request revalidates
the directory using file mtime/size, reparsing only new or changed logs and
dropping deleted ones. The React UI fetches on load, on window focus, and every
5 seconds while the tab is visible (paused while hidden). Stored runs with
profile records but no final `run` record appear as **in progress** with
elapsed time measured from the run start timestamp; committed records appear as
they land, and the final `run` record switches the run to completed with its
stop timestamp and summary. Run details show both profile-record totals and the final run
summary, flagging any mismatch instead of hiding it.

API endpoints (local JSON; interactive docs at `/docs`):

- `GET /api/health`
- `GET /api/stats` — totals (including `roses_sent` and `summary_roses_sent`),
  extraction stats, profile-vitals analytics, breakdowns (including
  `compatibility_verdicts`, `compatibility_sources`, and `rose_statuses`), run
  summaries
- `GET /api/runs` — run index, including per-run `roses_sent`, `rose_status`,
  `rose_remaining`, `rose_candidates_scanned`, and `rose_candidates_eligible`
- `GET /api/runs/{run_id}` — run detail and profile records, including the
  normalized `compatibility` object or null per profile, a `photo_url` for each
  profile whose saved thumbnail exists (otherwise `null`), and an optional
  `rose` object for the selected Standout rose record (`profile_name`,
  `card_index`, `status`, `extraction`, `vitals`, `prompts`, `qualification`,
  `selection`, `ranking`, `selected_prompt`, `opener`) or null when none was
  selected
- `DELETE /api/runs/{run_id}` — hard-delete one completed run and its safe
  associated artifacts when deletion is enabled (`HINGE_ALLOW_RUN_DELETE=1`);
  returns `204` on success, `403` when deletion is disabled, `404` for
  unknown/malformed run IDs, `409` for in-progress runs, and `500` when
  artifact deletion fails
- `GET /api/runs/{run_id}/profiles/{sequence}/photo` — saved profile thumbnail
  PNG for one run/profile occurrence (404 when the run/profile is unknown, the
  file is missing, or the recorded path is unsafe)
- `GET /api/profiles` — cross-run profile summaries with search,
  compatibility-verdict/source and other filters, sorting, cursor pagination,
  and a `photo_url` when a saved thumbnail exists (omitted as `null` when
  redacted)
- `GET /api/profiles/{run_id}/{sequence}` — full profile detail for one
  profile occurrence, including `photo_url` when available (404 when unknown)
- `GET /` and non-API paths — built React SPA from `web/dist`

`GET /api/stats` includes a `delete_enabled` boolean. It is `false` unless the
server was started with `HINGE_ALLOW_RUN_DELETE=1`; read routes never modify
stored records or assets. When enabled, `DELETE /api/runs/{run_id}` removes only
that completed run's database record, profile records, and rose record (via
cascade), its safely resolved stop screenshot, and its
`profile-photos/<run_id>/` directory. In-progress
runs, unknown or malformed IDs, unsafe recorded paths, and failures follow the
status contract above, and legacy `run-*.jsonl` files, shared model-cache
entries in the database, `debug`, `timer`, other runs, and unrelated files are
preserved.

The profiles list endpoint accepts `sort` (`recent`, `run`, `name`, `status`,
`extraction`, `vitals_count`, or `vital` with `vital=<canonical label>`),
`dir` (`asc` or `desc`), `q` (case-insensitive substring over profile name and
run ID), and AND-combined filters `run_id`, `status`, `verdict` (including
`not_reached`), `compatibility_verdict` and `compatibility_source` (accepting
observed values or `not_reached` for legacy/unreached compatibility), `gender`,
`min_age`, `max_age`, `extraction` (`complete` or `incomplete`), and
`vital_filter` plus `vital_value` (both required together; `vital_filter`
accepts canonical or aliased vital labels and `vital_value` matches normalized
category values, multi-select options, or age/height bands/`unknown` buckets as
shown in Profile Vitals). `limit` defaults to 50 and is clamped to 1–100;
`cursor` continues from `next_cursor`. Responses include `total`, `revision`
(the artifact database revision for the current stored state), data-derived filter
`options` (including compatibility verdict/source values plus `not_reached`),
and lightweight summaries (run context, name, status, qualification verdict,
compatibility verdict/source or null, extraction, and vitals, without ranking,
qualification detail, compatibility prose, selected prompt, or opener). `sort=vital` uses vital-aware comparators: numeric age and height;
ordered frequency scales for drinking, smoking, drugs, and marijuana; ordered
education, children, and family-plans scales; language count then alphabetical;
zodiac calendar order; and alphabetical grouping for other vitals. Unknown
values sort after known ones and missing values last regardless of direction,
with run start time and sequence as deterministic tie-breakers. Invalid sort,
vital, direction, range, extraction filter, or cursor values return HTTP 400.
`redact=true` applies run-detail masking before search, sorting, cursor
generation, and detail responses, so real names and openers are absent from
redacted payloads and matching. `GET /api/profiles/{run_id}/{sequence}` returns
the run summary, the revision, and the full normalized profile record.

The Overview metric breakdowns include compatibility verdicts (`compatible`,
`incompatible`, `unclear`, and `not_reached` for legacy/missing records) and
compatibility sources (`model`, `hard_rule`, and `not_reached`), alongside a
**Compatibility Allowed** KPI computed from compatible plus unclear verdicts
over reached profiles (excluding `not_reached`; shown as `—` when no profiles
have reached compatibility). Run-detail profile cards show a compatibility
badge beside the qualification badge.

Rose activity is additive to the existing Discover metrics: legacy runs with
no stored rose fields report `roses_sent` 0, `rose_status` `not_attempted`,
`rose_remaining` null, zero scanned/eligible counts, and `rose: null` in run
detail. `summary_roses_sent` comes from final run summaries while
`totals.roses_sent` counts sent rose records, so an in-progress run's
successfully sent rose is visible before its final run record is written. Run
summaries never include the selected standalone's name or opener; those appear
only in run-detail `rose` data (and are redacted when requested).

The Overview includes a **Roses Sent** KPI using the rose total with a
comparison hint when summed run summaries differ (`Run summaries: N`) and an
empty/default context of `Sent from Standouts`, plus a **Rose outcomes**
breakdown card from `breakdowns.rose_statuses` (empty text `No rose activity
yet.`). The Runs table has a **Roses** numeric column, and run detail shows
rose metadata (`Roses sent`, `Rose status`, `Rose remaining` when recorded, and
`Rose candidates` scanned/eligible). Run detail includes a **Standout rose**
section: with a rose record it renders the selected profile card with card
number, status, extraction, vitals, qualification, compatibility selection
reason/evidence/order, prompts, ranking, selected prompt, and opener; without a
record it shows a status-specific empty message (or `No standout rose record
for this run.` for legacy runs). In redacted mode the rose name is masked,
opener and selection prose are hidden with an explicit `Rose prose hidden
(redacted)` / `Evidence and reason hidden (redacted).` note, while counts,
statuses, card number, and non-identifying details remain visible.

The Overview also includes a **Profile Vitals** section aggregated read-only from
the `vitals` already recorded in profile audit records: age and height
histograms with summaries, gender, sexuality, relationship type, dating
intentions, lifestyle, religion, ethnicity, languages, pets, zodiac, and top
job values/keywords. Heights recorded in imperial form (`5 feet 4 inches`,
`5'4"`, `64 inches`, or `1.68 m`) are parsed and converted to whole centimeters
at read time, so historical audit records automatically move out of the
`unknown` height bucket without modifying the logs. `Location` and `Hometown`
values are canonicalized at read time using the Campania gazetteer aliases
(for example `Naples` and `Royal Naples` consolidate under `Napoli`) for
dashboard buckets, profile filtering/sorting, and profile displays while the
raw audit records remain unchanged. Buckets track `seen`, `qualified`, and `sent` counts, so
the All / Qualified / Sent scope selector updates distributions and funnel
rates locally without an extra request. Vital distribution buckets, histogram bands, job values, sender-overlap
options, and funnel rows are clickable links into the matching filtered
Profiles view (middle-click or open-in-new-tab preserves the URL). The section
also shows vital coverage and data-quality diagnostics (raw/unmapped labels, invalid values,
completeness, per-run coverage), co-occurrence grids, per-run drift, and
low-sample indicators. Multi-select vitals such as dating intentions and
languages are counted per option; percentages use profiles with that vital
present, while coverage reports the share of all profiles.

When `sender` context is configured in the dashboard's config file
(`HINGE_CONFIG`, default `config.json`), the vitals response also includes
age-gap, shared-language, and intent-overlap comparisons using only the
sender age (`sender.age` or derived from `sender.birth_year`),
`sender.languages`, and `sender.looking_for`; other sender fields
are never exposed. A missing or invalid config is ignored and those cards show
an unavailable state without failing `/api/stats`.

Add `?redact=true` to run/stats API requests (or use the **Redact names &
openers** toggle in the UI) to replace profile names with `Profile <sequence>`
and remove opener text while keeping counts and other stats intact. Redacted
profile compatibility objects keep `source` and `verdict` but omit
`evidence` and `reason`, and the UI shows compatibility source/verdict while
hiding those prose details with a hidden note. Redacted run detail also masks
the rose record's name to `Rose profile`, sets its `opener` to null, and omits
`selection.evidence` and `selection.reason` while retaining rose counts,
statuses, card index, selection order/candidate count, and non-identifying
profile details. For run detail, redaction also
clears the profile `photo` reference and `photo_url` and the dashboard hides
profile thumbnails instead of requesting them. For `/api/stats`, redaction also
omits sensitive vital dimensions (sexuality, ethnicity, religion, politics) and
hides vital buckets with fewer than three profiles, reporting which dimensions
and bucket counts were suppressed while keeping coverage diagnostics
available.

Privacy: the artifact database and logs contain plaintext names, profile
details (including sensitive vitals), saved profile thumbnails, and generated
openers. Aggregated vitals and
thumbnails are still personal data; keep the service bound to `127.0.0.1`,
avoid sharing unredacted screenshots or API output, do not expose it publicly,
and do not commit or share `artifacts/` or generated build/stat files. The
dashboard makes no external network requests. Deleting a run is irreversible
and removes that run's database records, stop screenshot, and saved profile
thumbnails; deletion is off by default and requires confirmation in the UI.

Run the web tests with the extra installed (`uv run python -m unittest
discover -s tests`); without the `web` extra the FastAPI tests are skipped and
the core CLI remains dependency-free.

#### Dashboard login and runtime secrets

The dashboard requires signing in with a single operator password (no
username). Over HTTPS, login sets a signed `__Host-hinge_session` cookie that
is `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`, and valid for 30 days; the
browser is shown a login screen whenever the cookie is missing, expired, or
tampered, and a sign-out control clears it. After signing in, the originally
requested URL (including `?run=`, `/profiles`, `?redact=`, and section hashes)
loads as expected.

To sign in from a plain-HTTP LAN address such as
`http://192.168.1.4:5535`, set `HINGE_DASHBOARD_ALLOW_HTTP=1`. Plain HTTP then
uses a non-`Secure` `hinge_session` cookie with the same `HttpOnly`,
`SameSite=Lax`, `Path=/`, and 30-day lifetime, while requests identified as
HTTPS through Cloudflare or `X-Forwarded-Proto` still receive the `Secure`
`__Host-hinge_session` cookie. This opt-in trades transport security for LAN
convenience (the password and cookie cross the LAN in clear text); prefer the
HTTPS tunnel when possible. If the browser rejects the cookie, the login
screen reports that the session cookie was not stored instead of failing
silently.

Credentials are supplied only at runtime through
`HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET` (a random signing
secret). Each is read from the environment first, then from the same mode-600
env file used for ntfy, `~/.config/hinge-autoamation/ntfy.env`; environment
values take precedence per variable. Never put these values in `config.json`,
the repository, logs, or command-line arguments in docs. Placeholder example
for the VM env file:

```sh
# Add to the existing private env file (see the ntfy section):
# HINGE_DASHBOARD_PASSWORD=<strong-password>
# HINGE_DASHBOARD_SECRET=<long-random-signing-secret>
# Optional: allow non-Secure login cookies on plain HTTP LAN addresses:
# HINGE_DASHBOARD_ALLOW_HTTP=1
chmod 600 ~/.config/hinge-autoamation/ntfy.env
```

Generate a signing secret locally with `openssl rand -hex 32`. The dashboard
fails closed: if either value is missing or blank, `GET /api/session` reports
`configured: false` with the missing variable names, the UI shows a
configuration message instead of dashboard data, and protected API requests
return `401`. `GET /api/health` stays unauthenticated for container
healthchecks, as do the SPA assets needed to render the login screen.

All other `/api/` routes require a valid session: stats, runs, run detail,
profiles, profile details, profile photos, and run deletion. State-changing
requests (`POST`, `PUT`, `PATCH`, `DELETE`) with an `Origin` header that does
not match the dashboard host are rejected with `403` and have no effect.
Failed logins are throttled in memory per client IP (using
`CF-Connecting-IP` when present, otherwise the peer address): 5 failures in 15
minutes lock that IP for 15 minutes and return `429` with `Retry-After`;
successful login clears the count. The throttle resets on process restart and
assumes a single server worker; use a strong password and keep Cloudflare
rate limiting/WAF as backup.

Changing `HINGE_DASHBOARD_SECRET` invalidates all existing sessions (changing
only the password does not). Restart the dashboard after changing either
value. When exposing the dashboard through Cloudflare Tunnel, terminate TLS
at Cloudflare, keep the app's published port bound to loopback/local tunnel
only, and do not route arbitrary origins to it; the trusted client-IP header
assumes tunnel HTTPS. Because the cookie is `Secure` by default, plain-IP LAN
HTTP will not persist a login unless `HINGE_DASHBOARD_ALLOW_HTTP=1` is set;
`localhost` and the tunnel hostname work without that opt-in. Rebuild
`web/dist` and redeploy the dashboard after frontend changes so the login
screen bundle is served.

#### Docker

Run the dashboard container with the artifacts directory mounted writable (so
SQLite can coordinate WAL/SHM companion files) and the published port bound to
host loopback. Use a container user that can write the mounted artifacts:

```sh
docker build -f docker/dashboard/Dockerfile -t hinge-stats-dashboard .
docker run --rm \
  --user "$(id -u):$(id -g)" \
  -p 127.0.0.1:8000:8000 \
  -e HINGE_DASHBOARD_PASSWORD -e HINGE_DASHBOARD_SECRET \
  -v "$PWD/artifacts:/artifacts:rw" \
  hinge-stats-dashboard
```

Or use Compose (same image, port, and writable artifacts mount); Compose
passes `HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET` through from the
host environment (for example by exporting them from the mode-600 env file
before `docker compose up`, or using a private `--env-file`):

```sh
docker compose -f docker/dashboard/compose.yaml up --build
# stop with: docker compose -f docker/dashboard/compose.yaml down
```

The container does not read the host's `~/.config/hinge-autoamation/ntfy.env`
unless you pass it explicitly (for example with `--env-file`); without both
dashboard credentials it fails closed and only shows the configuration
message. Keep the published port bound to `127.0.0.1` and expose the dashboard
only through Cloudflare Tunnel (or another TLS-terminating local tunnel); do
not publish it on a public interface.

Compose mounts `../../artifacts:/artifacts:rw` and runs as
`${HINGE_DASHBOARD_UID:-1000}:${HINGE_DASHBOARD_GID:-1000}`; set
`HINGE_DASHBOARD_UID`/`HINGE_DASHBOARD_GID` (or override `user:`) to match the
owner of the artifacts directory so the database and SQLite companion files can
be written. The writable mount does not enable deletion: read routes remain
read-only, and deletion is refused unless `HINGE_ALLOW_RUN_DELETE: "1"` is set
in the service environment. To opt into deletion from the Docker dashboard,
set that flag and keep the container user matching the host artifacts owner:

```sh
docker run --rm \
  --user "$(id -u):$(id -g)" \
  -p 127.0.0.1:8000:8000 \
  -e HINGE_DASHBOARD_PASSWORD -e HINGE_DASHBOARD_SECRET \
  -e HINGE_ALLOW_RUN_DELETE=1 \
  -v "$PWD/artifacts:/artifacts:rw" \
  hinge-stats-dashboard
```

Read routes still never modify stored records or assets; only the delete
endpoint removes a run's database records and safe associated artifacts, and
only when `HINGE_ALLOW_RUN_DELETE=1` is set.

The runtime image contains the prebuilt React frontend and only the `web`
Python extra; `uv` installs dependencies during the image build. The build
context excludes `artifacts/`, `.git/`, `.venv/`, and `web/node_modules/` via
`.dockerignore`, so personal logs are never copied into the image. Rebuild the
image after frontend or backend changes. The container binds to `0.0.0.0`
internally so Docker port publishing works, while the published host port is
bound to `127.0.0.1`; do not publish it on a public interface.

## Configuration (`config.json`)

`--config PATH` defaults to `config.json`. All keys are validated at startup.

| Field | Meaning |
| --- | --- |
| `qualification` | Required object configuring Campania residence qualification. Missing or invalid settings fail startup before any device interaction; legacy `signals` entries are ignored. |
| `qualification.model` | Required non-empty OpenCode model identifier used for ambiguous-profile text adjudication (example: `opencode-go/deepseek-v4.1-flash`). |
| `qualification.timeout_sec` | Required positive timeout in seconds for the qualification model call (example: `60.0`; shipped config uses `60.0`). |
| `qualification.extra_places` | Optional list of non-empty strings extending the bundled Campania gazetteer/cue set as Campania places. |
| `qualification.extra_institutions` | Optional list of non-empty strings extending Campania institution/employer cues. |
| `qualification.extra_tie_only_cues` | Optional list of non-empty strings extending tie-only affinity cues (never qualifying on their own). |
| `compatibility` | Required object configuring the hybrid profile compatibility gate evaluated after location qualification and before ranking. Missing, malformed, or unknown settings fail startup before any device interaction. |
| `compatibility.model` | Required non-empty OpenCode model identifier used for the text-only compatibility fit verdict (example: `opencode-go/deepseek-v4.1-flash`). |
| `compatibility.timeout_sec` | Required positive timeout in seconds for the compatibility model call (example: `180.0`; shipped config uses `180.0` to allow for slower model reasoning under emulator load). |
| `compatibility.soft` | Required list of non-empty soft compatibility criteria strings sent to the compatibility model; the list may be empty. Missing or non-string/empty entries fail startup. |
| `openers` | Non-empty list of structured proven opener examples used only as style inspiration for the model-generated opener: each object has `kind` (`text` or `photo`), a non-empty `opener`, and for `text` a non-empty `prompt` plus optional `answer`. Extra/missing fields or unsupported kinds fail startup. Examples are all included in the writer prompt and are never sent directly as comments; no placeholder or template substitution is performed. |
| `sender` | Required object with the sender's persona and voice context: `gender`, either `age` or `birth_year`, `city_or_neighbourhood`, `languages`, `job_or_study`, `looking_for`, `interests`, `bio`, `hooks`, `tone`, `emoji`, `use_my_details`, and `never_mention`. Missing/unknown keys, both or neither age fields, and invalid types fail startup. When `birth_year` is configured, sender age is computed as the current calendar year minus the birth year. |
| `max_likes` | Optional non-negative integer run cap; `null` or omitted means no cap, so the run continues until Hinge's free-like/subscription limit. `--max N` overrides it for a single run; `0` stops before processing any profile. |
| `prioritize_standout_rose` | Optional boolean (default `false`; the shipped `config.json` sets it to `true`). When `true`, before the Discover loop the live run opens Standouts, checks the remaining rose count, scans all Standout profiles, asks the compatibility model to pick the most compatible qualified one, replies to its selected prompt with a rose, and then continues the normal Discover run. When no rose is available or selection fails, the rose is not spent and the run continues with Discover. |
| `enable_dnd` | Optional boolean (default `true`). When `true`, temporarily enables total-silence Do Not Disturb after preflight and restores the previous interruption filter when the mode exits; `false` issues no Do Not Disturb commands. |
| `settle_delay_sec` | Pause after taps/typing before polling for the next screen (default `0.5`). |
| `timeout_sec` | Maximum wait for an expected screen or profile change (default `10.0`). |
| `poll_interval_sec` | Interval between UI dumps while waiting (default `0.5`). |
| `limit_markers` | Case-insensitive substrings identifying the out-of-likes / subscription prompt (checked before every action, and passed to the Dockerized runner's startup UI classifier). The observed prompt is the Hinge+ subscription paywall (`Set more preferences to see people your type`, `Send unlimited likes*`, and fine print containing `subscription`), which the default markers match. |
| `artifacts_dir` | Directory where stop screenshots, profile photo thumbnails (`profile-photos/`), the artifact database (`hinge.db`, override with `HINGE_DB_PATH`; live-run audit records and cached model results live in this database), and optional `--debug` captures (`debug/`) are written (default `artifacts`). Legacy `run-*.jsonl` and `model-cache/` files are kept as import/backup material. |
| `max_scrolls` | Non-negative integer cap on vertical extraction scroll gestures (default `8`). Reaching the cap before stable content runs out marks extraction incomplete. |
| `max_horizontal_scrolls` | Non-negative integer cap on horizontal vitals-strip swipe gestures per extraction (default `16`). Reaching the cap before both strip edges stabilize marks extraction incomplete. |
| `max_standout_profiles` | Non-negative integer cap on how many Standout profiles are opened, extracted, qualified, and compared for the rose phase (default `4`). Remaining carousel cards are only traversed to reach the end/`Back to start` when needed. |
| `ranker_model` | Vision-capable OpenCode model identifier for prompt ranking (default `opencode-go/deepseek-v4.1-flash`). |
| `ranker_timeout_sec` | Positive timeout in seconds for the OpenCode ranking/opener invocations (default `60.0`; shipped config uses `180.0`). |
| `standout_timeout_sec` | Positive timeout in seconds for the one-shot Standouts compatibility comparison model call (default `180.0`; the 4-profile comparison can spend ~90s in model reasoning). |

Shipped `config.json` qualification example:

```json
"qualification": {
  "model": "opencode-go/deepseek-v4.1-flash",
  "timeout_sec": 60.0,
  "extra_places": [],
  "extra_institutions": [],
  "extra_tie_only_cues": []
}
```

Shipped `config.json` compatibility example:

```json
"compatibility": {
  "model": "opencode-go/deepseek-v4.1-flash",
  "timeout_sec": 180.0,
  "soft": [
    "Looking for a genuine connection and getting to know new people.",
    "Values curiosity, passion for their own interests, and good conversation.",
    "Nerdy/geeky interests (gaming, board games, anime, tech, comics) are a plus, not a requirement.",
    "Enjoys playful banter and dry humor; dislikes scripted small talk and cheesy lines."
  ]
}
```

`compatibility` is required and validated with exact keys (`model`,
`timeout_sec`, `soft`); missing, extra, or malformed values fail startup with a
configuration error before any device interaction. Empty `soft` is valid and
means persona-only compatibility judging.

`sender` is required and validated with exact keys (no missing or extra keys):

- `gender`: non-empty string; used for first-person Italian agreement.
- `age`: non-negative integer, or `birth_year`: integer calendar year (1900 through the current year). Provide exactly one of `age` or `birth_year`; `birth_year` derives age as current calendar year minus birth year.
- `city_or_neighbourhood`, `job_or_study`, `looking_for`, `bio`, `emoji`, `use_my_details`: non-empty strings.
- `languages`, `interests`, `hooks`, `tone`: non-empty lists of non-empty strings.
- `never_mention`: list of non-empty strings (may be empty).

`hooks` are concrete, true, non-sensitive sender self-signals (micro-stories, opinions, or preferences); they are optional material and at most one may be used when it naturally improves an opener.

The configured `sender` persona is passed to the local OpenCode model as trusted background and voice context with every opener prompt; it is not an API key and contains no device credentials.

### Campania residence qualification

Qualification requires current residence in Campania (the Naples area) only.
Italian words, Italy references, other Italian city names, and flags never
qualify on their own.

The bundled gazetteer (`hinge_auto/data/campania_places.json`) covers all 550
Campania comuni across the five provinces (Avellino, Benevento, Caserta, Napoli,
Salerno), curated frazioni and small villages (for example Somma Vesuviana,
Sant'Anastasia, Pollena Trocchia), Naples quartieri/neighbourhoods (for example
Vomero, Posillipo, Chiaia, Fuorigrotta), province and region names/aliases,
Campania institutions and employers, and landmarks. Matching is case- and
accent-insensitive, punctuation/apostrophe-insensitive, and whole-word/phrase
with longest-first matching so place names do not match inside unrelated longer
words. `Lives in` values are resolved as full localities, optionally stripping
known country/province suffixes (`Napoli, Italia`, `Vomero, Napoli`, `Naples`).
Naples aliases include `Royal Naples` (with or without a `Naples`/`Napoli`
suffix).

Deterministic verdict rules:

- `Lives in` naming a Campania place, or explicit current-residence phrasing
  (for example `I live in Naples`, `vivo a Napoli`, `abito al Vomero`) with a
  Campania place and no conflicting outside residence, qualifies without a
  model call.
- `Lives in` naming a recognised outside place, no Campania residence cues, or
  only tie-only cues does not qualify without a model call.
- Tie-only cues — hometown/origin, team or cultural affinity (`SSC Napoli`,
  `Napoli calcio`, `Maradona`), visit/travel intent, past residence, and past
  study/graduation — never qualify on their own and are ambiguous only when
  combined with indirect cues or conflicting residence information.
- Ambiguous/indirect/conflicting cues (Campania institution, employer, landmark,
  or neighbourhood mention without explicit residence; unknown `Lives in`
  locality; mixed Campania/non-Campania residence cues) use text-only model
  adjudication through the configured OpenCode model with the profile data
  framed as untrusted data. The response must be strict JSON with exactly
  `verdict` (`in_campania`, `not_campania`, or `unclear`), a non-empty
  `evidence` list of non-empty strings, and a non-empty `reason`. `in_campania`
  qualifies; `not_campania` and `unclear` skip normally. Unavailable service,
  timeout, malformed JSON, extra/missing keys, invalid values, or empty fields
  stop fail-closed with `qualification_failed` (non-clean exit, no like sent).

Qualification is fail-closed: model failures produce `qualification_failed`
without tapping, ranking, typing, or sending. Deterministically clear profiles
never call the qualification model. Profile text for ambiguous profiles
(including ones ultimately skipped) is sent to the configured OpenCode service;
deterministically clear profiles are not sent for qualification.

### Profile compatibility gate

After Campania location qualification and before prompt ranking, profiles pass
through a hybrid compatibility gate configured by the required `compatibility`
object:

- **Hard rule (no model call):** a profile whose `Drugs` or `Marijuana` vital
  is exactly `Yes` (case/whitespace-insensitive), or whose parsed `Age` vital
  is more than 2 years above the configured sender age (for example sender age
  33 allows up to 35 and skips 36), is skipped immediately with source
  `hard_rule` and verdict `incompatible`, without calling any compatibility,
  ranking, or opener model. `No`, `Sometimes`, missing or invalid substances or
  age, and ages within the limit are not hard-skips and proceed to the model.
- **Model fit verdict:** the configured `compatibility.model` receives one
  text-only OpenCode request containing the profile name, all extracted
  vitals (sensitive vitals are included and may be considered), non-video
  prompt topics/answers/options, the configured `sender` persona payload, and
  the configured `compatibility.soft` criteria, with profile data framed as
  untrusted data. The prompt also requires Italian answers/options only:
  profiles whose prompt answers or poll options are written primarily in
  English (or another non-Italian language) are judged incompatible; English
  prompt questions/titles and app labels do not count against a profile.
  Photo screenshots and temporary paths are never sent. The
  response must be strict JSON with exactly `verdict`, `evidence`, and
  `reason`: `verdict` is `compatible`, `incompatible`, or `unclear`; `evidence`
  is a non-empty list of non-empty strings; `reason` is a non-empty string.
- **Decision policy:** `compatible` continues to prompt ranking and the like
  flow; `incompatible` skips through the normal Skip flow without ranking,
  opener generation, or a like; `unclear` allows the profile to proceed to
  ranking and the like flow. If the compatibility model is unavailable, times
  out, or returns a malformed or invalid response, the run logs a sanitized
  failure category, continues to prompt ranking and the normal like flow, and
  records the failure in the end-of-run summary notification; no compatibility
  verdict is recorded or cached.
- **Audit and cache:** reached decisions are recorded in the profile audit
  record as `compatibility` (`source`, `verdict`, `evidence`, `reason`);
  compatibility-skipped profiles use status `skipped`. Validated model verdicts
  (including `incompatible`/`unclear`) are cached independently by profile
  content and compatibility configuration; hard-rule skips and failed model
  calls are not cached. See `### Model result cache` and `### Live-run audit
  log` below.

Compatibility evaluation is fail-open on model/service errors: the run
continues to ranking and the like flow and reports the failure in the run
summary notification, while a valid `unclear` verdict is deliberately
permissive and allows the like to proceed. A valid `incompatible` verdict still
skips the profile.

### Standouts rose priority

When `prioritize_standout_rose` is enabled, a live run first checks the
**Standouts** tab before processing Discover. Standouts availability is read
from the recorded remaining-rose count in the Standouts header (`N rose(s)
remaining`). If no positive count is visible (including `0`/`No roses`), the
run logs that no rose is available, returns to Discover, and continues the
normal Discover run without spending anything.

When at least one rose is available, the runner moves through the horizontal
Standouts carousel one card at a time, evaluating at most
`max_standout_profiles` profiles (default `4`). Opening a card at a safe
photo-area point shows the full Standout profile using the same scroll-only
extraction, Campania qualification, and video exclusion as Discover (the
top-left `Back` control returns to the carousel at the same card). The plain Standouts `Skip`
control is excluded as chrome and the profile title supplies the name. Only
qualified candidates are sent together to the configured compatibility model
(`compatibility.model`, timeout, sender persona, and `compatibility.soft`) in
one strict-JSON comparison request that must return a complete candidate order,
the selected id matching the first entry, non-empty evidence, and a reason.
Hard-rule incompatible profiles are still excluded by the compatibility rules
when they are qualified; model/service failures, invalid responses, or an
empty candidate set skip the rose phase without sending a rose.

At the end of the carousel the runner taps `Back to start` (or re-reads the live
carousel and reverse-swipes to the first card if Hinge snapped back to a card
during the model call), verifies the first card, advances to the selected
card's original position, and opens it. It then runs prompt ranking and opener
generation on the selected Standout. Option/poll prompts are supported too:
Hinge renders each option as its own tappable row (no standalone Like button),
so the runner selects the option whose text best matches the generated opener
(falling back to the first option) and taps that option row to open the inline
composer. It taps the selected prompt's own Like control (or option row) to
open the inline composer, types the generated opener, scrolls the clipped
composer controls into view, and submits with the Standout `Send a Rose` /
`Send a Rose with message` control (never the normal
Discover `Send like` control and never the paid `Send a Rose instead?` upsell).
A confirmed send is logged and counted separately as `Roses sent` in the run
summary; after the composer closes, if Hinge shows the post-send “Sent! Your
next free rose arrives…” modal, the runner taps only `Not now` (never `Buy
more roses`) and counts the rose as sent, then taps the Discover navigation
button and proceeds with the normal Discover run, including its audit records
and like cap. Missing target verification, unconfirmed sends, or unexpected
screens during the rose phase stop fail-closed using the existing or
`standout_target_not_found` stop reasons.

Profile text extraction first scrolls the current Discover profile back to the top
with quick fling-style downward swipe gestures in the central content-safe zone,
using shorter-duration swipes so each gesture covers more distance and fewer
settle/dump cycles are needed to confirm a stable top. Every gesture is still
followed by a settle wait, fresh UI dump, and overlay/state classification, and
the top is accepted only when stable content stops changing; if the top cannot
be confirmed, the run stops with `profile_top_failed` without ranking. This
keeps a profile left scrolled down by an earlier run or manual browsing fully
readable from the beginning while preserving the read-only swipe-only
guarantee (no taps, keys, or typed input during inspection/dry-run scrolling,
and safe abort on overlays). Downward full-profile extraction and horizontal
vitals scanning still use their existing smaller controlled swipe increments.
It then scrolls the whole Discover profile with safe vertical swipes and
stitches overlapping snapshots into ordered cards: text prompts
with answers, option prompts (`Option:` lines), photo prompts (title plus
attached photo card), and structured vitals. Video prompts, video cards, and
volatile media labels (elapsed time, mute/play controls) are excluded from
extracted data and profile text. Persistent Discover chrome (tabs, filters,
navigation, action buttons such as `Like photo`, `Like photo prompt`,
`Like video prompt`, `Skip <Name>`, save, undo, `More`) is also excluded.
Scrolling stops after two consecutive vertical scrolls that add no new stable
content, so a trailing playing video whose elapsed-time label changes does not
loop forever, or when `max_scrolls` is reached (reported as incomplete
extraction). When the Age-row vitals strip is visible and unobstructed by
floating action buttons, extraction also sweeps that horizontally scrollable
strip in both directions and merges every page's vitals (`Height`, `Location`,
`Pets`, `Zodiac Sign`, `Drinking`, `Smoking`, `Marijuana`, and any other
recognised fields). The strip is left at its left edge so vertical stitching
stays consistent, horizontal pages never enter the vertical prompt-stitching
snapshots, and a strip blocked by floating controls is retried on a later
vertical snapshot. Horizontal exploration uses only swipes and stops at an
edge after two matching signatures or when `max_horizontal_scrolls` is reached
(reported as incomplete extraction).
`{detail}` is the first short clause/sentence of the answer (capped at 80
characters), `{topic}` is the prompt title, and `{name}` is the profile name.
Those compatibility fields remain available on `Profile.fields()` for tests and
inspection, but opener generation now uses the selected prompt's full topic,
answer/options, and validated photo visual description directly.

### Proven opener sample (2026-12-23)

Captured read-only from the Hidden chats list on the connected Android phone
(23 hidden chats; scrolled to the top of each chat to read the liked prompt,
photo, or video prompt and the opener sent with the like). The recorded
openers are the user's proven wording, mostly Italian with occasional English,
typically a playful or curious reaction that references the prompt, answer, or
profile detail. Two openers were clipped by the UI dump at 225 characters and
one chat's start was not reached before wrapping up; those rows are marked and
were not used as inspiration examples.

| # | Chat | Prompt | Answer | My opener |
| --- | --- | --- | --- | --- |
| 1 | Lula | Apparently, my life's soundtrack is | pino daniele, enzo avitabile, beatles, rino gaetano, james senese, FABIO CONCATOtoquinho, lucio dalla, battiato, strokes ecc ecc | Ma sei mio padre |
| 4 | Mary | Don't hate me if I | Sono una trentenne campana. Cerco solo appassionati di anime/manga over 28 con cui andare alle fiere o commentare l'ultimo episodio di qualche anime. Cercasi amici per organizzare serate giochi da tavolo! | Guardi il diario della speziale? |
| 7 | allison (allie) !! | (photo like) | — | Bel maglione bro |
| 8 | Djibril | Il mio libro LGBTQIA+ preferito è | Chiamami col tuo nome (duh) | Duh, un classico! Chi non vorrebbe essere chiamato da qualcuno con cosi tanto fascino? Hai mai pensato a chi vorresti dedicargli una serata in stile Elio? |
| 9 | Martina | Una cosa inutile che ricordo è | Numeri particolari che mi piacciono, alcune date storiche e altri che non hanno alcun senso ad essere nel mio cervello ma ci sono | Quali numeri preferisci tra: 36, 5055 e 256? |
| 10 | Laura | Mi vanterò di te con gli amici se | Hai un sorriso che riscalda il cuore | Il cuore lo riscalda, ma poi come la mettiamo con la bolletta del gas? |
| 12 | g | Insieme potremmo | andare a un concerto (anche a caso, di chiunque, l’importante è la musica) | Musica come scusa per stare vicini nello stesso spazio vibrazionale... sei più da palco lontano o prima fila col sudore del cantante addosso? |
| 17 | Martina | Cose da nerd: la mia preferita è | Giochi da tavolo e di ruolo<br>Dicono che non so perdere per questo vinco sempre 🙊 | Ecco perché mi piaci già, vedo che giochi sporco. Qual è stato il tuo colpo basso migliore? |
| 18 | Molka | La mia domenica tipo | Giocare a pathfinder | Se potessi giocare a Pathfinder in qualsiasi luogo del mondo, dove sarebbe la tua ambientazione ideale? |
| 19 | Giusi | My proudest moment | — | Che fortuna la laurea a palazzo di mesnil! Ciao ex collega di uni |
| 20 | Buccia | Le cose che cerco | Di solito non le trovo | In genere sono o nell'armadio o nel frigorifero |
| 21 | Maria Chiara | I go crazy for | Fumetti, Anime e Manga, Cosplay, Fiere, Movies (soprattutto Sci-Fi, Thriller, Horror), serie TV e Giochi! (Adesso in fissa con Baldur's Gate 3, FFXIV e Once Human. Adesso persa nel mondo di Elden Ring) | Ciao, cosa ne pensi di steins;gate. Ciao |
| 23 | Diletta | A random fact I love is | L'ordine dei pianeti 🪐 | Plutone pianeta o Plutone non pianeta? |

`config.json` uses the 13 curated captured openers as structured inspiration
examples only (videos and removed low-quality rows are excluded); the model
writes a fresh, prompt-specific Italian opener in that voice for every
qualified profile. Each entry is an object with `kind` (`text` or `photo`), a
non-empty `opener`, and for `text` a non-empty `prompt` plus optional `answer`;
the retained photo-like row (`Bel maglione bro`) is `kind: "photo"`. Every
configured example is sent to the model as a style reference, with its
prompt/answer provenance when present, and is never sent as a comment itself.
A missing or empty list, empty required field, unsupported kind, or extra field
is a startup configuration error.

Current `config.json` opener inspiration examples:

```json
[
  {
    "kind": "text",
    "prompt": "Apparently, my life's soundtrack is",
    "answer": "pino daniele, enzo avitabile, beatles, rino gaetano, james senese, FABIO CONCATOtoquinho, lucio dalla, battiato, strokes ecc ecc",
    "opener": "Ma sei mio padre"
  },
  {
    "kind": "text",
    "prompt": "Don't hate me if I",
    "answer": "Sono una trentenne campana. Cerco solo appassionati di anime/manga over 28 con cui andare alle fiere o commentare l'ultimo episodio di qualche anime. Cercasi amici per organizzare serate giochi da tavolo!",
    "opener": "Guardi il diario della speziale?"
  },
  {
    "kind": "photo",
    "opener": "Bel maglione bro"
  },
  {
    "kind": "text",
    "prompt": "Il mio libro LGBTQIA+ preferito è",
    "answer": "Chiamami col tuo nome (duh)",
    "opener": "Duh, un classico! Chi non vorrebbe essere chiamato da qualcuno con cosi tanto fascino? Hai mai pensato a chi vorresti dedicargli una serata in stile Elio?"
  },
  {
    "kind": "text",
    "prompt": "Una cosa inutile che ricordo è",
    "answer": "Numeri particolari che mi piacciono, alcune date storiche e altri che non hanno alcun senso ad essere nel mio cervello ma ci sono",
    "opener": "Quali numeri preferisci tra: 36, 5055 e 256?"
  },
  {
    "kind": "text",
    "prompt": "Mi vanterò di te con gli amici se",
    "answer": "Hai un sorriso che riscalda il cuore",
    "opener": "Il cuore lo riscalda, ma poi come la mettiamo con la bolletta del gas?"
  },
  {
    "kind": "text",
    "prompt": "Insieme potremmo",
    "answer": "andare a un concerto (anche a caso, di chiunque, l’importante è la musica)",
    "opener": "Musica come scusa per stare vicini nello stesso spazio vibrazionale... sei più da palco lontano o prima fila col sudore del cantante addosso?"
  },
  {
    "kind": "text",
    "prompt": "Cose da nerd: la mia preferita è",
    "answer": "Giochi da tavolo e di ruolo<br>Dicono che non so perdere per questo vinco sempre 🙊",
    "opener": "Ecco perché mi piaci già, vedo che giochi sporco. Qual è stato il tuo colpo basso migliore?"
  },
  {
    "kind": "text",
    "prompt": "La mia domenica tipo",
    "answer": "Giocare a pathfinder",
    "opener": "Se potessi giocare a Pathfinder in qualsiasi luogo del mondo, dove sarebbe la tua ambientazione ideale?"
  },
  {
    "kind": "text",
    "prompt": "My proudest moment",
    "opener": "Che fortuna la laurea a palazzo di mesnil! Ciao ex collega di uni"
  },
  {
    "kind": "text",
    "prompt": "Le cose che cerco",
    "answer": "Di solito non le trovo",
    "opener": "In genere sono o nell'armadio o nel frigorifero"
  },
  {
    "kind": "text",
    "prompt": "I go crazy for",
    "answer": "Fumetti, Anime e Manga, Cosplay, Fiere, Movies (soprattutto Sci-Fi, Thriller, Horror), serie TV e Giochi! (Adesso in fissa con Baldur's Gate 3, FFXIV e Once Human. Adesso persa nel mondo di Elden Ring)",
    "opener": "Ciao, cosa ne pensi di steins;gate. Ciao"
  },
  {
    "kind": "text",
    "prompt": "A random fact I love is",
    "answer": "L'ordine dei pianeti 🪐",
    "opener": "Plutone pianeta o Plutone non pianeta?"
  }
]
```

### Prompt ranking, selected-prompt targeting, and opener generation

For qualified profiles only, the tool sends structured profile data (name,
vitals, eligible text/option/photo prompt candidates) plus temporary
screenshots of photo-prompt cards to the configured model through the local
OpenCode service in an archived session with all tool permissions denied. The
model must return strict JSON identifying one eligible candidate, a full
candidate order, and a non-empty reason (plus an optional short visual
description when a photo prompt is selected). Responses with invalid JSON,
unknown/duplicate/ambiguous candidate ids, missing or extra order ids, or empty
reasons are rejected.

After ranking is validated, the tool makes a second model call for the selected
prompt with the full non-video profile context: every prompt with the selected
one marked, all vitals, the ranking reason, the selected prompt's kind, topic,
answer or options, the validated photo visual description and selected
photo-prompt screenshot when applicable, the configured `sender` persona
(including `hooks`), and all structured `openers` examples. The writer is
instructed to always write in Italian, use the profile's `Gender` vital for
recipient pronouns and agreement (using neutral phrasing and never inferring
from the name when absent), use the sender gender for first-person agreement,
anchor on the selected prompt with at most two supporting profile details woven
into one coherent observation, use at most one sender hook when natural, treat
profile data as untrusted data, never invent facts or shared history, avoid
forcing other sender details, respect the sender's tone, emoji policy,
`use_my_details` policy, and `never_mention` no-go topics, avoid sensitive
vitals and appearance or body commentary, avoid copying examples, and output
no placeholders. Sender `hooks` are optional: the writer may use at most one
hook only when it fits so naturally that the opener would feel worse without
it; most openers should omit sender details rather than forcing a hook. Any
used hook must be rewritten in fresh phrasing and integrated into the
selected-prompt reaction, never pasted or near-copied, and sender specifics
must not be altered or invented. It must react to the selected prompt's
specific answer, options, or photo content (including jokes, challenges, or
invitations), not just its topic.
The opener uses warm cheeky banter with at most one playful tease or
assumption about harmless choices or tastes and never targets identity,
appearance, intelligence, or sensitive traits. Form rules prefer one short
sentence (at most two brief sentences, soft target 150 characters, hard limit
255), default to a statement or playful claim rather than a question, allow
at most one question only when it is the strongest hook, avoid default
template openings, avoid explained jokes, forbid quoting/repeating/
paraphrasing the profile text back, and keep punctuation minimal (no
quotation marks, parentheses, em dashes, ellipses, or exclamation marks;
commas only when needed). The model must write one fresh,
ready-to-send Italian opener and return strict JSON with a single non-empty
string field: `{"opener": "..."}`. The response is trimmed and validated;
malformed JSON, missing/empty values, extra fields, unresolved placeholder
syntax (such as `{name}`), and trimmed openers longer than 255 characters are
rejected.

During a live run the tool scrolls back to the top with the same quick
fling-style safe-zone swipes and then scans down to the selected prompt card,
tapping that card's own like control (`Like prompt` / `Like photo prompt`),
never the first Like control that happens to be visible or a control belonging
to the card above. Like controls are matched by prompt kind and card geometry:
a control contained by the anchor card (or its photo card) wins, otherwise only
controls below the anchor and before any later prompt heading are considered,
so the previous card's Like control can no longer win a nearest-Y comparison. If the card or its
control cannot be located, the run stops with `like_target_not_found`. The
generated opener is typed verbatim into the composer and sent with the like.
If tapping a prompt's like control opens the inline comment composer below the
fold so its input or send controls are clipped by the bottom navigation, the
runner scrolls the profile content in the safe central zone until both controls
are fully tappable before typing and sending.

Qualification, ranking, and opener generation are fail-closed. If model
adjudication of an ambiguous profile is unavailable, times out, or returns an
invalid verdict, the run stops with `qualification_failed`, sends no like, and
never guesses a fallback verdict; deterministic profiles need no qualification
model call. If the compatibility model is unavailable, times out, or returns
an invalid compatibility response, the run logs a sanitized failure category
(timeout, service unavailable, invalid response, or error), continues to
ranking and the like flow anyway, and includes the failure in the run summary
notification; a valid `unclear` compatibility verdict also allows the profile
to continue, while a valid `incompatible` verdict still skips it. If the
OpenCode service is unavailable,
times out, or returns an invalid result for ranking or opener generation, the
run stops with `ranking_failed` or `opener_generation_failed` respectively,
sends no like, and never falls back to an unranked prompt or a configured
example/template. Temporary photo-prompt screenshots are captured under a
system temporary directory and removed after opener generation (or when
`--inspect-profile` exits), never committed, and their paths are never recorded
in the audit log. For a selected photo prompt, the selected screenshot is
attached to the opener request alongside the validated visual description and
remains on disk only until generation finishes; the selected prompt's validated
description is the fallback when no screenshot is available. The repository and
config hold no API keys. Profile text for ambiguous profiles (including
profiles ultimately skipped) is sent to the configured qualification model;
profile text for every profile passing location qualification and the
deterministic hard rule (including profiles later skipped as semantically
`incompatible`) is sent to the configured compatibility model along with the
sender persona and soft criteria; the full non-video profile context (all
prompts, vitals, ranking reason, selected prompt details), the configured
`sender` persona, the structured `openers` examples, and photo-prompt
screenshots are sent to the configured OpenCode Go model for ranking and opener
generation, so avoid running on profiles you do not want processed by that
service. Stop screenshots under `artifacts_dir` are gitignored and may contain
personal profile data.

## Usage

```sh
# Inspect the full profile read-only: prints every prompt (text, option,
# photo with screenshot path), vitals, location qualification verdict, source,
# cues/evidence, and reason. Uses the same qualifier as live runs, including
# model adjudication for ambiguous profiles (deterministically clear profiles
# make no OpenCode call). Scroll gestures are used to read below the fold; no
# taps, keys, typed input, or sends are issued.
python3 -m hinge_auto --inspect-profile --config config.json

# Dry run: scroll the full profile read-only, report location qualification
# (verdict, source, cues/evidence, reason) and compatibility decision
# (source/verdict/evidence/reason), rank allowed profiles through OpenCode,
# generate the opener for the selected prompt, and print it. Does not tap,
# type, press keys, or send; only scroll gestures are issued to Hinge (Do Not
# Disturb is temporarily toggled when enable_dnd is true). Qualification,
# ranking, or opener failures exit non-zero with no fallback; compatibility
# failures are reported and the read-only preview continues.
python3 -m hinge_auto --dry-run --config config.json

# Dry run with an explicit run cap override (dry-run remains read-only)
python3 -m hinge_auto --dry-run --config config.json --max 1

# Live run: continues until the free-like/subscription boundary by default
python3 -m hinge_auto --config config.json

# Live run with an explicit cap override (use --dry-run first)
python3 -m hinge_auto --config config.json --max 1

# Live run with diagnostic capture (extra screenshots, node snapshots, events)
python3 -m hinge_auto --debug --config config.json
```

Both read-only modes use the full-profile scroll extraction described above.
`--inspect-profile` reports extraction completeness (a scroll cap hit prints
`Extraction: incomplete` and itemizes the prompts/vitals found), reports the
location qualification verdict/source/cues/evidence/reason, may call the
qualification model for ambiguous profiles, and never calls the ranker or
opener writer. Deterministically clear profiles make no OpenCode call; if
inspection qualification model adjudication fails it reports
`Stop reason: qualification_failed` and exits non-zero without action input.
`--dry-run` evaluates the same compatibility gate for location-qualified
profiles, reports the compatibility decision, and ranks/generates an opener
only for profiles the gate allows (`compatible` or `unclear`); rejected
profiles are reported without calling ranking or opener generation. When the
compatibility model fails, it prints `Compatibility failure: <category>` and
continues to the read-only ranking/opener preview like a live run. It prints
the location qualification, compatibility decision or failure, selected
prompt, and model-generated opener when allowed; if qualification adjudication
fails it prints `Stop reason: qualification_failed`, if ranking fails it prints
`Stop reason: ranking_failed`, if opener generation fails it prints
`Stop reason: opener_generation_failed`, and those failures exit non-zero with
no fallback. Both modes stop without action input if a limit prompt, composer, or
confirmation overlay appears during scrolling and report that overlay state.
Temporary photo-prompt screenshots captured during extraction are removed after
opener generation (or when inspection exits).

Preflight runs before any action and exits non-zero without tapping if no
single online device can be resolved, Hinge is not the foreground package, or
Discover controls are not visible. A limit prompt at startup is treated as
"Discover controls not visible" rather than guessing. On a manually driven
phone, a run stopped with `limit_reached` leaves Hinge open on the paywall, so
an immediate rerun without manual input fails preflight with
`screen classified as limit_prompt`; force-stop/reopen Hinge or navigate back to
Discover before rerunning (or let the daily limit reset). The Dockerized
emulator runner handles the equivalent cold-launch edge case as a clean
startup-limit no-op (see the Dockerized deployment section). The UI dump command
is verified before parsing, so a failed `uiautomator dump` raises an error
instead of reusing stale XML.

While running from the terminal, the tool always prints live timestamped
progress lines to stderr (the final report/summary remains on stdout): config
and preflight, Do Not Disturb state, profile extraction findings (name, vitals,
prompts, completeness, scroll count, duration), qualification verdict/source/
cues/evidence/reason, compatibility source/verdict/evidence/reason and
failure, ranking model choice/prompt/reason/order, generated
opener, composer/submit/confirmation stages, stop condition, and stage/run
durations. Live runs also report action counters (`dumps`, `taps`, `swipes`,
`typed`, `keys`) and total run time. `--dry-run` and `--inspect-profile` print
the same style of read-only stage/profile/model timing logs without any device
input.

At the end of every live run the tool prints a summary with profiles seen,
qualified, skipped, likes sent, roses sent when greater than zero, stop reason,
and the screenshot path, plus a `Compatibility failure`/`Compatibility
failures` line when compatibility model evaluation failed during the run. When live-run audit records were persisted it
also prints `Run ID: <run-id>` and `Audit DB: <database-path>`; if no record
could be written, those lines are omitted. Legacy `log_path` summaries, when
present, still print `Log: <path>`.
Stop reasons include `limit_reached`, `max_likes_reached`, `unknown_screen`,
`profile_top_failed`, `qualification_failed`, `opener_generation_failed`,
`ranking_failed`, `like_target_not_found`, `standout_target_not_found`,
`unconfirmed_send`, `skip_unconfirmed`, and `like_flow_failed`. Clean stops (`limit_reached`,
`max_likes_reached`) exit `0`; unexpected or failed stops (including
qualification failures, ranking failures, opener generation failures, and
missing like targets) exit non-zero. Compatibility model failures do not
change the stop reason or exit code.
Every live stop saves a PNG under `artifacts/` named
`stop-<reason>-<timestamp>.png` (gitignored, and may contain personal profile
data — do not commit it).

### Live-run audit log

Every live run that passes preflight persists profile and run audit records in
the SQLite artifact database at `<artifacts_dir>/hinge.db` (override with
`HINGE_DB_PATH`), keyed by a unique run ID in the same `run-<timestamp>` format
as stop screenshots (for example `run-20261223-152536-712620`, using
microsecond-resolution local timestamps). Each profile or run record is
committed transactionally as it is written so partial runs stay readable.
`--dry-run` and `--inspect-profile` write no audit records, and new live runs
do not create `run-*.jsonl` files.

Each processed profile gets exactly one record when it reaches a terminal
outcome: `sent` after a confirmed like advance, `skipped` after a confirmed
skip, or the applicable stop reason when the run stops on that profile (for
example `skip_unconfirmed`, `ranking_failed`, `opener_generation_failed`,
`unconfirmed_send`, `qualification_failed`, or `profile_top_failed`). When
compatibility model evaluation fails and the run continues, `compatibility` is
`null` for that profile; the terminal status reflects the later outcome (for
example `sent`). The
record has these fixed fields:

- `record`: `"profile"`; `sequence`: 1-based profile number in the run;
  `profile_name`; `vitals`: list of `{"label", "value"}` objects;
  `prompts`: list of extracted non-video profile prompts
  (`{"kind", "topic", "answer"?, "options"?}`) recorded for every profile
  regardless of compatibility or later outcome; and
  `extraction`: `{"complete": bool, "scrolls": int}`. Temporary photo-prompt
  screenshot paths are never included in `prompts`.
- `qualification`: `null` if not reached, otherwise
  `{"source", "verdict", "cues", "evidence", "reason"}`.
- `compatibility`: `null` if not reached, otherwise
  `{"source": "hard_rule" | "model", "verdict": "compatible" |
  "incompatible" | "unclear", "evidence": [...], "reason": "..."}`. Older
  imported logs without this field are treated as unreached/null.
- `ranking`: `null` if not reached, otherwise
  `{"order": [{"id", "kind", "topic", "answer"?, "options"?,
  "photo_description"?}, ...], "reason": "..."}` with candidates in ranked
  order. Text and option candidates include their answer text or options;
  photo candidates include a validated description when selected. Older
  imported logs may contain only `id`, `kind`, and `topic` for non-selected
  candidates.
- `selected_prompt`: `null` if not reached, otherwise
  `{"kind", "topic", "answer", "options"}` for text/option prompts, or
  `{"kind": "photo", "topic", "photo_description"}` for photo prompts using
  the validated model description. Temporary photo-prompt screenshot paths
  (including the selected screenshot sent to the opener writer) are never
  recorded.
- `opener`: generated opener text, or `null` if not reached.
- `status`: terminal outcome (`sent`, `skipped`, or the stop reason).
- `photo`: omitted unless a thumbnail was saved for the profile, in which case
  it is the path relative to `artifacts_dir` such as
  `profile-photos/run-20261224-120000-000000/2.png`. No absolute or temporary
  screenshot paths are recorded.

The final run record also carries the rose-phase summary: `roses_sent` (0 or
1), `rose_status` (`not_attempted`, `unavailable`, `no_candidates`,
`selection_failed`, `sent`, or `failed`), `rose_remaining` (observed remaining
count when checked, otherwise `null`), `rose_candidates_scanned`, and
`rose_candidates_eligible`. Legacy records without these fields are read as
`roses_sent` 0, `rose_status` `not_attempted`, `rose_remaining` `null`, and
scanned/eligible counts 0.

When the Standouts rose phase selects a standout profile, one optional
terminal rose profile record is written best-effort at a terminal outcome:
`status` is `sent` after a confirmed rose or the applicable run stop reason
(for example `ranking_failed`, `opener_generation_failed`,
`like_target_not_found`, `unconfirmed_send`, `like_flow_failed`, or
`standout_target_not_found`). Runs with no selected standout (disabled rose
phase, unavailable rose, no eligible candidate, or selection failure) write no
rose profile record. Its fields are:

- `record`: `"rose"`; `sequence`: 1; `profile_name`; `card_index`: zero-based
  Standouts carousel position; `status`: terminal outcome; `vitals`; `prompts`;
  `extraction`: `{"complete": bool, "scrolls": int}`.
- `qualification`: normalized qualification object as for profiles.
- `selection`: `{"selected_id", "order": [...], "evidence": [...],
  "reason": "...", "candidate_count": int}` from the compatibility selector.
- `ranking`, `selected_prompt`, and `opener`: reached ranking/opener fields,
  or `null` when the run stopped before those stages.
- No photos or temporary screenshot paths are stored on rose records.

A final run record is persisted for every logged live run that reaches a stop
condition, including stops before any profile is processed:

```json
{"record": "run", "profiles_seen": 1, "qualified": 1, "skipped": 0,
 "likes_sent": 1, "roses_sent": 0, "rose_status": "not_attempted",
 "rose_remaining": null, "rose_candidates_scanned": 0,
 "rose_candidates_eligible": 0, "stop_reason": "max_likes_reached",
 "screenshot_path": "artifacts/stop-max_likes_reached-20261223-152536-712620.png"}
```

Logging is best effort: the database schema and file are created lazily on the
first write, and any open, schema, serialization, or transaction failure is
swallowed. After the first failure the writer disables itself, emits at most
one warning to stderr, and leaves counts, device actions, stop reasons, and
exit codes unchanged. The database and stop screenshots live in the gitignored
`artifacts/` directory and contain plaintext personal profile data and
generated openers — do not commit, share, or publish them.

### Migrating legacy artifacts

Existing installations can import legacy `run-*.jsonl` audit logs and
`model-cache/v1/{ranking,opener,compatibility}/*.json` files into the artifact
database without modifying the source files:

```sh
python3 -m hinge_auto migrate-artifacts --config config.json
# or explicitly:
python3 -m hinge_auto migrate-artifacts --artifacts-dir artifacts --db-path artifacts/hinge.db
```

The command creates or upgrades the database, derives run IDs and start/stop
metadata from the legacy files, skips malformed lines or invalid cache entries
with warnings and counts, and reports imported run/profile/cache totals. It is
idempotent, so running it again does not duplicate records and keeps source
mtime/content unchanged. Legacy files remain in place as backup material.

### Offline opener replay

Compare the current opener policy against previously sent openers without
touching adb, the VM, or the source artifact database. Supply a local read-only
copy of the artifact SQLite snapshot and a config with `sender.hooks`:

```sh
python3 -m hinge_auto replay-openers --config config.json \
  --db-path /path/to/local-artifacts-snapshot.db
```

The command reads the snapshot in SQLite read-only mode, selects the newest
complete confirmed-sent profiles (default `7`, `--count N` to change), and
generates one fresh challenger opener per profile from the recorded full
profile context, selected prompt, ranking reason, current `sender` hooks, and
configured `openers` examples. The historical sent opener is withheld from the
model and only used afterward in the blind pair. Missing or incomplete records
are skipped; if fewer than requested are eligible the shortfall is reported,
and if none are eligible the command fails before calling the model.

It writes two local files under
`<artifacts_dir>/opener-replay/<timestamp>/` (or `--output-dir DIR`, which must
remain inside `artifacts_dir`):

- `review.md` — profile context plus randomized neutral `A`/`B` pairs with one
  forced-choice field and optional note per pair, and no indication of which
  side is historical or challenger.
- `key.json` — the separate mapping with run/sequence IDs, side assignments,
  both opener texts, and generation metadata.

Replay performs no device input, sends no likes, and writes no audit or model
cache records to the source snapshot. It computes no win threshold and makes no
automatic promotion decision. Both output files contain personal profile data
and openers: keep them in the gitignored `artifacts/` tree and do not commit or
share them. Do not sync or read the VM database while a live run is active;
wait until the run is safely finished before taking a local snapshot.

### Profile photo thumbnails

Live runs save one representative thumbnail per processed profile for the
local dashboard. The runner uses the existing accessibility label on the first
top-down `"<Name>'s photo"` card (including a photo attached to a photo prompt)
and skips `"<Name>'s video"` cards; it does not run face detection, person
classification, or any model call. The card ordering is Hinge's, so if the top
photo is a meme or landscape that is what gets saved.

When that card is visible after the profile top is confirmed, extraction takes
one screenshot, crops the full card bounds (including the Hinge like-heart
overlay), downscales it to a square PNG no larger than 256×256 using only the
Python standard library, and the runner writes it best-effort to
`<artifacts_dir>/profile-photos/<run-id>/<sequence>.png`. The matching profile
audit record includes the relative `photo` reference described above. The
temporary screenshot file and directory are removed immediately.

Thumbnail capture is entirely best effort: no photo card, an adb screenshot
failure, an unsupported/corrupt PNG, or a crop/encode/write failure simply
omits the `photo` field (at most one warning to stderr) and leaves device
actions, profile outcomes, counts, stop reasons, and audit records unchanged.
`--dry-run` and `--inspect-profile` never persist profile thumbnails or create
the `profile-photos/` directory. Saved thumbnails are gitignored personal
profile images under `artifacts/`; do not commit, share, or publish them.

Run-detail and profile-list/detail responses expose `photo_url` (for example
`/api/runs/<run-id>/profiles/<sequence>/photo`) only when the audit-recorded
`photo` path resolves to an existing file inside `artifacts_dir`; the route
rejects absolute, `..`, and symlink-escaping references with `404`, and older
records without `photo` simply report `photo_url: null`. The profile details view also lists every recorded profile prompt with its
answer or options, including profiles skipped by the compatibility gate that
never reached ranking or prompt selection. The dashboard renders
the small square thumbnail next to the profile identity on run-detail cards,
`/profiles` cards, and the profile details sheet, hides thumbnails in redacted
mode, and opens a larger photo lightbox when a displayed thumbnail is clicked
(closed with Escape, backdrop click, or its close button). It omits
`photo`/`photo_url` from redacted run detail responses (and returns
`photo_url: null` on redacted profile list/detail responses).

### Model result cache

Validated compatibility verdicts, validated prompt-ranking results, and
validated generated openers are cached in the `model_cache` table of the
artifact database at `<artifacts_dir>/hinge.db` (override with
`HINGE_DB_PATH`), keyed by kind and content-addressed hash. Compatibility cache
keys use a compatibility prompt template version, the configured compatibility
model, normalized profile content (name, vitals, and ordered non-video prompts
with kind, topic, answer, and options), the sender persona payload, and the
configured `compatibility.soft` criteria; they never depend on temporary
screenshot paths or timeout settings. Ranking keys use normalized profile
content, the ranker model, and the ranking prompt-template version; opener keys
also include an opener-specific prompt-template version, the selected prompt
content, validated photo description, ranking reason, sender persona including
hooks, and configured opener examples; keys never depend on temporary
screenshot paths. Changing the opener policy or sender hooks therefore
invalidates cached openers without forcing valid cached rankings to miss.
Rerunning or dry-running the same profile content and configuration reuses
cached results without calling the model for the cached stage. Compatibility,
ranking, and opener entries are stored independently as each stage succeeds,
so a later stop (for example `ranking_failed` or
`opener_generation_failed`) still reuses earlier cached stages on retry.
`--dry-run` and live runs share the cache, so a dry-run previewed verdict/opener
is reused by the following live run on the same profile. Legacy cache files
under `model-cache/v1/` are not written by new runs; import them once with
`migrate-artifacts` to reuse them.

Cache entries are re-validated on read using the normal compatibility verdict,
ranking, and opener rules. Missing, corrupt, unreadable, or invalid entries are
treated as misses and regenerated. Cache reads, writes (transactional upserts),
and cleanup are best effort: they emit at most one warning to stderr and never
change stop reasons, like counts, device actions, or live-run audit records.
Location qualification verdicts, deterministic hard-rule skips,
location-unqualified profiles, and failed model calls are not cached; validated
model compatibility verdicts (including `incompatible` and `unclear`) are
cached. Confirmed sends remove that profile's cached compatibility, ranking,
and opener entries so a later encounter evaluates fresh; `unconfirmed_send` and
other failure stops keep the entries for retry. Cache rows contain plaintext
verdict/ranking/opener data but no screenshot paths or images, and live in the
gitignored `artifacts/` database — do not commit, share, or publish it.

### Debug capture (`--debug`)

Pass `--debug` to save extra diagnostic artifacts in every device mode without
changing taps, sends, stop reasons, or exit codes. Each debug session creates a
directory under `artifacts_dir/debug/<timestamp>/` containing:

- `events.jsonl`: one JSON line per captured event with its event name,
  timestamp, screenshot/nodes/annotation paths, and metadata. Swipes are logged
  as metadata-only events.
- `<seq>-<event>.png`: screenshots captured around every tap (before and after
  the settled screen dump), before typing and after the following dump, at
  preflight, and for stop screenshots.
- `<seq>-<event>.nodes.json`: the full labelled UI node list at that moment
  (text/desc/labels, center, bounds, clickable, scrollable). Tap events also
  include the tapped node, all visible Like controls, and `tapped_like_index`.
- `<seq>-<event>.svg`: when the PNG dimensions are readable, an annotated
  overlay highlighting the tapped node in red and other visible Like controls
  in orange with their labels.

Capture is best effort: screenshot, node-snapshot, or SVG failures never stop
or alter a run; a persistent write failure warns once on stderr and disables
debug capture. Debug artifacts live inside the gitignored `artifacts/`
directory and contain personal profile data and typed openers — do not commit
or share them. Use `--debug` when diagnosing issues such as a wrong Like
control: open the `before-tap-*.svg` overlay and nearby `.nodes.json` files.

### Do Not Disturb during runs

When `enable_dnd` is `true` (the default), the tool enables total-silence Do
Not Disturb after preflight succeeds and before the first scroll or Hinge
action in every device mode (live run, `--dry-run`, and `--inspect-profile`).
It reads and saves the phone's current interruption filter from
`adb shell settings get global zen_mode`, then switches to total silence
(`none`) with `adb shell cmd notification set_dnd none`. When the mode exits,
including normal stops, classified failures, model failures, and exceptions,
the saved interruption filter is restored. If the phone was already in
total-silence Do Not Disturb, it is left enabled and no restore command is
issued. Preflight failures never touch Do Not Disturb.

If the current filter cannot be read, reports an unsupported value, or Do Not
Disturb cannot be enabled, the run stops with an error and non-zero exit
before any scroll or Hinge action. If restoring the filter fails, the tool
prints a restore error to stderr and exits non-zero; the phone may remain in
Do Not Disturb. A hard-killed process, crash, or power loss cannot run restore
code, so restore manually if needed:

```sh
# Normal (off) filter:
adb -s <serial> shell cmd notification set_dnd off
# Or restore priority/alarms if that was the prior filter:
adb -s <serial> shell cmd notification set_dnd priority
adb -s <serial> shell cmd notification set_dnd alarms
```

Set `"enable_dnd": false` in `config.json` to disable all Do Not Disturb reads
and changes.

## Supervised capture outcome and selector notes (2026-12-23)

The supervised selector-finalization pass on the connected phone produced:

- **Dry-run verification:** `--dry-run` reported `Qualified: yes` with
  location qualification verdict/source/cues/evidence and a generated opener
  while issuing no device input. The connected phone stayed on the same
  profile.
- **Supervised `--max 1` run:** sent exactly one like with the non-ASCII
  opener (`più?`), printed `Likes sent: 1` with stop reason
  `max_likes_reached`, and exited `0`. Gitignored screenshots and XML dumps
  under `artifacts/capture/` cover the empty and typed composer, the Rose
  confirmation sheet, and the post-send Discover profile.
- **End-to-end limit run (`--max 20`):** stopped on the out-of-likes /
  subscription prompt with summary counts `Profiles seen: 13`,
  `Qualified: 1`, `Skipped: 12`, `Likes sent: 1`, stop reason
  `limit_reached`, and screenshot path
  `artifacts/stop-limit_reached-<timestamp>.png` (exit `0`). An action log
  confirmed `post_limit_inputs: 0` — no tap, type, or key input occurred after
  the limit prompt was classified, only the stop screenshot.

Observed UI states and final selector notes:

- **Discover profile:** observed action labels include `Like photo`,
  `Like photo prompt`, `Like video prompt`, `Skip <Name>`,
  `Save <Name>'s profile for later`, `Undo last skip`, and `More`. The like
  button matches all three photo/video/prompt variants. Video cards may also
  show `Video prompt: ...`, `Unmute video`, and `Elapsed time: ...` labels;
  media controls are excluded from profile text.
- **Like/comment composer:** the comment field is `Edit comment`, with
  `Send a Rose` and `Send like` beside it. After typing, the buttons become
  `Send a Rose with message` and `Send like with message`. Only the like/send
  labels match the send patterns; `Send a Rose` is never treated as a like
  send control. A `Send like`/`Send Like` label alone also classifies as
  `like_composer` so a stale composer from an interrupted previous run cannot
  be mistaken for a normal Discover profile.
- **Send-confirmation upsell sheet:** when Hinge shows it, the sheet contains
  `Send a Rose instead?`, `Send a Rose`, `Close sheet`, and `Send Like
  anyway`. It classifies as `send_confirmation`; the runner taps only
  `Send Like anyway`, then waits for a new Discover profile before counting
  the like. A missing confirm control or a confirmation sheet that does not
  clear stops with `like_flow_failed`; a timeout without a new profile stops
  with `unconfirmed_send`. When Hinge skips the upsell, Send advances directly
  to the next profile and is counted after that advance.
- **Limit prompt:** the observed boundary screen is the Hinge+ subscription
  paywall (`HingeOne` / `Hinge+` / `HingeX`, `Send unlimited likes*`, and
  subscription fine print). It is classified before every action using the
  configured `limit_markers`; the run stops with `limit_reached` and saves a
  screenshot without further input.
- **Text input:** all opener text (ASCII and non-ASCII) uses ADBKeyboard
  instead of `adb shell input text`, so the phone's usual keyboard never
  receives stray taps from synthetic key events. The tool switches to
  ADBKeyboard, polls until that IME is actually active, dumps again and taps
  the field's current position (the layout can shift as the soft keyboard
  hides), and sends base64 UTF-8 via `ADB_INPUT_B64`. ADBKeyboard stays active
  through the like/send flow so the normal soft keyboard never covers the Send
  control; a Back-key dismissal is never used because a stale IME state or
  slower keyboard app can let Back exit Hinge to the Android home screen. The
  previous IME is restored in run cleanup (and after the guided login helper),
  and type/switch failures roll back to it immediately. Missing/unknown IME
  information, a switch that does not become active, or a disappeared tapped
  field fails closed with an `AdbError`.
- **Dump failure:** `uiautomator dump` can print `ERROR: ...` while exiting
  `0`; the tool checks the output before reading `/sdcard/ui.xml` and raises
  an `AdbError` rather than acting on stale XML.

Selectors are now verified against real Hinge screens, so live runs can use
the normal commands above. Use `--dry-run` first and pass `--max N` when you
want a supervised cap; the Terms of Service / account-restriction risk still
applies.

## Dockerized emulator deployment on the Proxmox docker VM

The scheduled deployment runs without an attached phone on Proxmox VM 101
(`docker`, `192.168.1.4`, Ubuntu 24.04, user `simo`). The Proxmox host
(`homelab`, `192.168.1.3`) manages it. Credentials are intentionally omitted
from this document; deploy/SSH access uses the existing `simo` accounts and
password-protected sudo.

### VM configuration

Proxmox VM 101 (`docker`) currently has:

- `cpu: host` — exposes nested VT-x; required for `/dev/kvm` inside the VM.
  The Proxmox host already has `/sys/module/kvm_intel/parameters/nested` set to
  `Y`.
- `cores: 4`, `memory: 8192 MB`, `machine: q35`, `bios: ovmf`.
- Docker is the Ubuntu snap (`/snap/bin/docker`); `simo` is in the `docker`
  group. Snap confinement allows host bind mounts only from allowed paths such
  as `/home/simo`.
- The VM has Intel GPU passthrough (`/dev/dri`, `i915` driver), but emulator
  `-gpu host` fails headless in the container: Vulkan finds the Intel GPU
  (`Intel(R) Graphics (ADL-N)`) via ANV, then GLES/EGL/GLX initialization fails
  because there is no X/Wayland display. The runner therefore uses
  `EMULATOR_GPU=swiftshader_indirect` and relies on the 4 vCPUs.
- Container `geopulse-ui` publishes host port `5555`, so the emulator
  console/adb pair comes up as `5556`/`5557` (`emulator-5556`). The runner
  detects the new emulator serial dynamically rather than hardcoding
  `emulator-5554`.

Changing CPU type, memory, or core count requires stopping and starting VM
101 (`qm shutdown 101`, `qm start 101` on the Proxmox host), which briefly
restarts its Docker containers. Nested KVM and 8 GB RAM were enabled on
2026-12-23; 4 vCPUs were added after software-rendered Hinge startup saturated
2 vCPUs and triggered Android system ANR dialogs.

### Files and persisted state on the VM

- Repo checkout: `/home/simo/hinge-autoamation`
- ADB platform-tools: `/home/simo/Applications/platform-tools` (copied from the
  dev host so `adb` matches the emulator/console tools)
- Container image: `hinge-emulator:latest` (built from
  `docker/emulator/Dockerfile` on the dev host with
  `docker build -t hinge-emulator:latest docker/emulator`, then transferred
  with `docker save | zstd | docker load`). The image builds and bundles the
  minimal HOME launcher APK from `docker/emulator/minimal-launcher/` at
  `/usr/local/share/hinge-minimal-launcher.apk` and removes the Android
  build-tools/platform packages from the final image layer. Changes to the
  launcher source or Dockerfile require rebuilding and reloading the image.
  Example transfer to the VM:

  ```sh
  docker build -t hinge-emulator:latest docker/emulator
  docker save hinge-emulator:latest | zstd -T0 -3 \
    | ssh simo@192.168.1.4 'zstd -d | docker load'
  ```
- Persistent Docker volume: `hinge_emulator_avd`. Seeded from the logged-in
  host AVD `~/.android/avd/hinge_pixel.avd` with
  `scripts/seed_emulator_avd.sh`; it holds Android 16
  (`google_apis_playstore`, x86_64), Hinge 10.16.0 with the logged-in session,
  ADBKeyboard 2.5-dev (the API 36 fix; v2.0 does not work on Android 16), and
  the Play Integrity checker. The host AVD remains as a backup.
- `~/.android/adbkey`, `~/.android/adbkey.pub`, and
  `~/.emulator_console_auth_token`: mounted read-only into the container so the
  VM's `adb` and `adb emu geo fix` are authorized.
- OpenCode CLI at `/home/simo/.local/bin/opencode`; copied from the dev host
  with `~/.local/share/opencode/account.json`, `auth.json`,
  `~/.cache/opencode/models.json`, and the `opencode` credential row imported
  into VM `~/.local/share/opencode/opencode.db`. The credential is required
  for `opencode-go/deepseek-v4.1-flash`; without it OpenCode starts but reports
  `Model unavailable`. The runner prepends `~/.local/bin` to `PATH` and runs
  `opencode service start` before invoking `hinge_auto`. It also sets
  `OPENCODE_CONFIG_CONTENT` with every configured MCP server marked
  `disabled: true`: Hinge completion calls deny all tools, and an unreachable
  remote MCP server (observed with `ha-mcp`) can otherwise block the first
  prompt for 3–5 minutes until the model timeout expires.

### Docker image and entrypoint

`docker/emulator/Dockerfile` builds Ubuntu 24.04 with Android SDK
cmdline-tools, `platform-tools`, `emulator` (37.3.10), and
`system-images;android-36;google_apis_playstore;x86_64`, plus Mesa GL/EGL/GBM
and Vulkan loader libraries. The container runs as root and uses:

```sh
emulator -avd hinge_pixel \
  -no-window \
  -gpu "${EMULATOR_GPU:-swiftshader_indirect}" \
  -no-audio -no-boot-anim -no-snapshot -no-metrics -accel on \
  -memory "${EMULATOR_MEMORY:-3072}" -cores "${EMULATOR_CORES:-4}"
```

The AVD lives at `/avd` (`ANDROID_AVD_HOME=/avd`) inside the container. The
entrypoint refuses to start if `/avd/hinge_pixel.ini` is missing; seed the
volume first. To update the image after changing the entrypoint, rebuild it on
the dev host and reload it onto the VM (the runner also bind-mounts
`docker/emulator/entrypoint.sh` over `/usr/local/bin/entrypoint.sh` so the
current repo script is used without rebuilding during iterations).

### Trimmed AVD profile and tuning (`scripts/tune_emulator_avd.sh`)

The persistent AVD is tuned to the lean Hinge runtime described by the
`emulator-runtime` spec. The tuning script previews by default and only writes
with `--apply`; it refuses to run while `hinge-emulator.service` is active or
the `hinge-emulator` container is running.

```sh
# Preview the planned changes
./scripts/tune_emulator_avd.sh --profile aggressive --stage config

# Apply stages independently during rollout
./scripts/tune_emulator_avd.sh --profile aggressive --stage config --apply
./scripts/tune_emulator_avd.sh --stage software --apply
./scripts/tune_emulator_avd.sh --stage launcher --apply
```

Display profiles (same ~411×914 dp logical layout):

- `aggressive` (default): `540×1200 @ 210dpi`
- `fallback`: `720×1600 @ 280dpi`, used if validation finds unreadable
  screenshots, layout failures, or vision-ranking regressions
- `original`: `1080×2400 @ 420dpi` plus original hardware flags

The config stage disables camera, audio input/output, accelerometer,
gyroscope, and the orientation/light/proximity/pressure/humidity/temperature/
magnetic-field sensors, while preserving GPS, touch/display, emulated
storage (`/sdcard`), networking, telephony/SMS, and `hw.gsmModem`. Bluetooth
and NFC have no supported AVD config keys in this emulator build, so the
software stage disables their guest packages (`com.google.android.bluetooth`,
`com.android.bluetooth`, `com.android.nfc`, `com.google.android.nfc`) and
issues best-effort `svc bluetooth/nfc disable` commands.

The software stage is driven by `scripts/emulator_trim_packages.txt`:

- `[uninstall]`: nonessential user-facing Google/system apps are removed with
  `pm uninstall --user 0`; if uninstall fails, `pm disable-user --user 0` is the
  fallback.
- `[disable]`: Gboard (`com.google.android.inputmethod.latin`), Bluetooth/NFC,
  and system helper packages that return after cold boot when uninstalled are
  disabled with `pm disable-user --user 0`.
- `[disable_after_launcher]`: Pixel Launcher is disabled only after the
  minimal launcher is installed and verified.
- `[protected]`: core packages that must stay installed/enabled (Hinge,
  ADBKeyboard, GMS/GSF, Play Store, Play Integrity checker, WebView,
  network/Wi-Fi, permission controller, providers, telephony/core system
  packages). Policy validation refuses overlapping sections and protected
  package removal.

Restore a removed/disabled package without recreating the AVD with
`adb shell cmd package install-existing --user 0 <package>` (for uninstalled
system packages) or `adb shell pm enable --user 0 <package>` (for disabled
packages). Runtime preparation logs `Default IME: …`, `Display: …`, and
`Idle trim: …` lines on every boot; `emulator_lib.sh` also runs a guest
`sync` before `adb emu kill` so package/launcher/IME changes persist across
cold boots.

The launcher stage extracts or uses
`/usr/local/share/hinge-minimal-launcher.apk` (from the emulator image),
installs it, requires HOME resolution to `com.hingeauto.minimallauncher/
.LauncherActivity`, verifies the HOME key keeps that launcher foreground, and
only then disables Pixel Launcher. On any failure it restores the previous
HOME component and leaves Pixel Launcher enabled.

### Backing up and restoring the AVD volume

Before changing the AVD configuration, packages, or launcher, create a
restorable backup of the persistent `hinge_emulator_avd` volume with:

```sh
./scripts/backup_emulator_avd.sh
```

The script refuses to run while `hinge-emulator.service` is active/activating
or the `hinge-emulator` container is running. It writes a timestamped
`hinge_pixel-<timestamp>.tar.gz` archive to
`~/hinge-emulator-backups/` (override with `HINGE_AVD_BACKUP_DIR`), verifies the
tar listing, writes a matching `.sha256` checksum file, and prints the exact
restore command. It uses `HINGE_AVD_VOLUME` and `HINGE_EMULATOR_IMAGE` (defaults
`hinge_emulator_avd` and `hinge-emulator:latest`).

Restore with:

```sh
./scripts/backup_emulator_avd.sh --restore ~/hinge-emulator-backups/hinge_pixel-<timestamp>.tar.gz
```

Restore verifies the `.sha256` file when present, refuses while the emulator is
active, then replaces the volume contents from the archive. Keep the backup
until rollout validation is complete.

### Syncing development changes to the VM (`scripts/sync_to_vm.sh`)

The VM's `/home/simo/hinge-autoamation` directory is a plain copied snapshot,
not a Git checkout. Sync local working-tree changes with the repository script:

```sh
./scripts/sync_to_vm.sh           # preview (rsync --dry-run); writes nothing
./scripts/sync_to_vm.sh --apply   # copy changes to the VM
```

- Defaults: `HINGE_VM_HOST=simo@192.168.1.4` and
  `HINGE_VM_PATH=/home/simo/hinge-autoamation`; override them to target another
  host or path. `--dry-run` selects preview explicitly, and unknown flags exit
  `2`. SSH or rsync failures exit non-zero.
- Apply uses rsync `--delete` within synced paths so removed/renamed local files
  do not linger on the VM. `.git/`, `artifacts/`, `__pycache__/`, `*.py[cod]`,
  `.agents/`, `openspec/`, `.venv/`, `web/node_modules/`, and `web/dist/` are
  excluded and preserved on the VM. VM-local
  secrets and runtime state such as `~/.config/hinge-autoamation/ntfy.env` and
  `artifacts/` are outside the transfer and are never read, logged, or modified.
- Before any rsync call (preview or apply), the script refuses to run when
  `hinge-emulator.service` is active or the `hinge-emulator` container is
  running. Stop the scheduled service or wait for the emulator to finish before
  syncing.
- Authentication uses standard SSH configuration/agent/askpass; no credentials
  are stored in the repository or script.
- The project-scoped skill `.agents/skills/sync-docker-vm/SKILL.md`
  (`sync-docker-vm`) wraps this workflow for agent invocations: verify local
  tests, inspect the change set, preview, apply, stop on active-run refusal,
  check the image caveat, and report the synced changes. It does not start live
  runs or manage credentials.
- The script syncs repository files only. `docker/emulator/entrypoint.sh` is
  bind-mounted by the runner, so entrypoint edits take effect after sync with no
  image rebuild. Changes to `docker/emulator/Dockerfile` still require
  rebuilding `hinge-emulator:latest` on the dev host and reloading it onto the
  VM with `docker save | zstd | docker load`.

### Scheduled runner (`scripts/run_hinge_emulator.sh`)

The runner is used both manually and by systemd. Before starting the emulator
it pauses the configured heavy containers that are currently running, and it
restores exactly those containers in the cleanup trap on every exit (success,
failure, or signal). By default it pauses the Immich stack
(`immich_server`, `immich_machine_learning`, `immich_postgres`,
`immich_redis`), the Nextcloud AIO stack (`nextcloud-aio-*`), the Paperless
stack (`paperless-ngx-*`), and `open-webui`; override the list with
`HINGE_PAUSE_CONTAINERS`, or set it to an empty string to disable pausing.

It:

1. Pauses running heavy containers (logged as `Paused heavy container:` /
   `Restored paused container:`; missing or already-stopped containers are
   skipped, stop failures warn and continue).
2. Removes any stale container and stale AVD `*.lock` files from the volume
   (an interrupted emulator leaves a lock that causes
   `Running multiple emulators with the same AVD is an experimental feature`).
3. Starts the emulator container with `--network host`, `--device /dev/kvm`,
   optional `/dev/dri` devices, the AVD volume, bind-mounted adb
   keys/console token, and the repo entrypoint.
4. Detects the newly appeared `emulator-*` adb serial.
5. Waits up to 420s for `sys.boot_completed`, then waits 30s for Android to
   settle.
6. Applies the Naples GPS fix (`adb emu geo fix 14.2681 40.8518`), disables
   animations, keeps the screen awake, unlocks, enables and sets ADBKeyboard
   (`com.android.adbkeyboard/.AdbIME`) as the default IME, logs the active
   display and IME, applies the best-effort idle trim (Wi-Fi/BLE background
   scanning off, Bluetooth/NFC service disable, cached background apps
   cleared), flushes guest writes before shutdown, and launches
   `co.hinge.app/.ui.AppActivity` with retries.
7. Waits up to 240s for Hinge Discover controls. Each fresh UI dump is
   classified with `python3 -m hinge_auto.login_detect --config <config>`
   (including the configured `limit_markers`); if Android shows an
   “isn’t responding” ANR dialog it taps `Wait` and continues. If a known
   login/verification screen appears (and Discover controls are not visible)
   it stops immediately instead of waiting out the timeout: it logs
   `Login required (stage: <stage>)`, writes
   `artifacts/timer/login-required-<timestamp>.png`, sends one best-effort
   authenticated ntfy notification, skips OpenCode/`hinge_auto`, and exits
   **3** after the normal container cleanup. If a configured limit/subscription
   prompt is already showing at startup, it logs `limit_reached`, writes
   `artifacts/timer/limit-reached-<timestamp>.png`, skips OpenCode/`hinge_auto`,
   and exits **0** as a clean no-op. This covers the edge case where Hinge
   cold-launches onto the paywall; normally the previous run's paywall screen is
   gone because the container/emulator is shut down and cold-booted each day.
8. Ensures `opencode service start` is running, then executes
   `python3 -m hinge_auto --config ...` (adding `--max ...` only when
   `HINGE_MAX_LIKES` is explicitly set). With the default unset environment, the
   live run continues until Hinge's limit prompt.
9. On exit, gracefully kills the emulator (`adb emu kill`), removes the
   container, and restarts the paused heavy containers. Failure and
   login-required screenshots and run logs are written to `artifacts/timer/`.

Exit statuses from the runner are `0` for a completed run (including the
startup-limit no-op), `1` for generic failure/Discover timeout, `2` for
CLI/preflight usage errors, and `3` when login expiry was detected
(`login_required`). A `login_required` stop happens before `hinge_auto` runs and
issues no likes, comments, skips, or other Hinge actions beyond dismissing an
Android system ANR dialog. A startup `limit_prompt` stop similarly runs no Hinge
actions and sends no notification.

The runner's container is stopped and removed after every run, and the
emulator boots with `-no-snapshot` on the next run, so a `limit_reached` stop
left on screen by a live run does not persist as the same open activity into
the next scheduled run. The AVD userdata volume persists login/session state;
cold launch normally returns to Discover, and the startup `limit_prompt` guard
is the fail-safe if Hinge re-shows the paywall at launch.

#### Login expiry detection and ntfy notifications

Detected login stages are `welcome`, `sign_in_options`, `phone_entry`,
`sms_code`, `new_device_notice`, `email_code`, and `privacy_consent`. The
classifier also recognizes Android ANR dialogs (`anr:<x> <y>`) and keeps the
existing Wait-tap handling, and Discover controls take precedence over login
markers so profile text is never mistaken for login expiry.

When `login_required` is detected, the runner invokes
`python3 -m hinge_auto.ntfy --stage <stage>` once, best-effort. The notifier
posts over HTTPS with Basic auth to the configured ntfy URL, sends generic
headers (`Title: Hinge login required`, high priority, warning tags), and a
body containing only the detected stage, the VM hostname, “No likes were
sent”, and the login-helper command. It never includes phone numbers, email
addresses, verification codes, profile data, openers, the configured URL, or
credentials. Missing/invalid configuration or delivery failures are logged
as sanitized messages without the URL/password and do not change exit code
`3`. A login-required stop does not also send an end-of-run summary. A
login-required screenshot failure is logged but still stops with exit code
`3`.

#### End-of-run summary notifications

Every live `python3 -m hinge_auto` run that returns a stop reason sends one
best-effort authenticated ntfy summary after the run finishes. This covers
clean stops (`max_likes_reached`, `limit_reached`) and classified failure
stops (`unknown_screen`, `qualification_failed`, `ranking_failed`,
`opener_generation_failed`, `like_flow_failed`, `profile_top_failed`,
`unconfirmed_send`, `skip_unconfirmed`, `like_target_not_found`). No summary
is sent for `--dry-run`, `--inspect-profile`, preflight failures, uncaught
exceptions, login expiry (the login notification above is sent instead), or
the startup limit-prompt no-op.

Clean summaries use the title `Hinge run complete: <N> likes sent`, normal
priority, and `white_check_mark,hinge` tags. Failure summaries use
`Hinge run failed: <stop_reason>`, high priority, and `warning,hinge` tags.
The body contains only the host, stop reason, profiles seen, qualified,
skipped, likes sent, any sanitized compatibility failure categories
(`timeout`, `service unavailable`, `invalid response`, or `error`), and the
dashboard link; it never contains profile names, openers, phone numbers, email
addresses, verification codes, the ntfy URL, or credentials. The link is sent
as both the ntfy `Click` header and a `Dashboard:` body line.

By default the link targets `https://hinge.lainchan.cc/?run=<run_id>` (the run
ID comes from the explicit run ID recorded for the finished run; a legacy
`log_path` fallback is accepted for old summaries, and if no run ID is
available the link falls back to the dashboard root). Override the base with `HINGE_DASHBOARD_URL`, read from
the environment or the same mode-600 ntfy env file with the environment
taking precedence. Invalid overrides are ignored with a sanitized warning and
the default is used. Missing/invalid ntfy configuration or delivery failures
are logged as sanitized warnings without the URL/password and do not change
the run exit code or suppress the normal stdout summary.

The ntfy URL is runtime-only configuration: use `HINGE_NTFY_URL` or the
VM-local mode-600 env file `~/.config/hinge-autoamation/ntfy.env`. The file is
read for manual runs/notifier CLI only when it is a regular file owned by the
current user; the environment variable takes precedence. Do not commit the
real URL, put it in `config.json` or docs, or pass it as a command-line
argument. Placeholder example only:

```sh
# On the VM (user simo): create the private env file without putting the
# real URL into shell history or the repository.
install -d -m 700 ~/.config/hinge-autoamation
install -m 600 /dev/null ~/.config/hinge-autoamation/ntfy.env
# Then edit the file and add a line using the placeholder format:
# HINGE_NTFY_URL=ntfy://user:password@ntfy.example/topic
# Optional override for the run-summary dashboard link:
# HINGE_DASHBOARD_URL=https://hinge.lainchan.cc/
chmod 600 ~/.config/hinge-autoamation/ntfy.env
```

For the scheduled service, add the env file to the user unit
`~/.config/systemd/user/hinge-emulator.service` under `[Service]`:

```ini
EnvironmentFile=-/home/simo/.config/hinge-autoamation/ntfy.env
```

Then reload and verify the path without printing the secret:

```sh
systemctl --user daemon-reload
systemctl --user cat hinge-emulator.service | grep EnvironmentFile
# Send one sanitized test notification (output never contains the URL):
python3 -m hinge_auto.ntfy --stage sms_code
```

Environment variables understood by the runner:

| Variable | Default | Purpose |
| --- | --- | --- |
| `HINGE_MAX_LIKES` | unset | Optional explicit `--max` cap passed to live runs; unset means continue until the Hinge limit prompt |
| `HINGE_DRY_RUN` | `0` | `1` runs `--dry-run` (read-only) instead of live |
| `HINGE_PAUSE_CONTAINERS` | Immich + Nextcloud AIO + Paperless stacks + `open-webui` | Space-separated container names to pause while the emulator runs; only running ones are stopped and restarted on cleanup; set empty to disable |
| `HINGE_NTFY_URL` | unset | Runtime-only authenticated `ntfy://user:password@host[:port]/topic` (env or mode-600 `~/.config/hinge-autoamation/ntfy.env`; never argv/repo) |
| `HINGE_DASHBOARD_URL` | `https://hinge.lainchan.cc/` | Base URL for run-summary dashboard links (env or mode-600 `~/.config/hinge-autoamation/ntfy.env`; environment takes precedence) |
| `HINGE_CONFIG` | repo `config.json` | Config path |
| `HINGE_AVD_VOLUME` | `hinge_emulator_avd` | Docker volume with `/avd` |
| `HINGE_ADB_KEYBOARD_IME` | `com.android.adbkeyboard/.AdbIME` | Default IME enabled/set on emulator boot |
| `HINGE_EMULATOR_IMAGE` | `hinge-emulator:latest` | Emulator image |
| `HINGE_LOG_DIR` | repo `artifacts/timer` | Runner/CLI log directory |
| `HINGE_SETTLE_AFTER_BOOT` | `30` | Seconds to wait after boot before Hinge launch |
| `EMULATOR_GPU` | `swiftshader_indirect` | Emulator GPU mode |
| `EMULATOR_CORES` | `4` | Emulator guest cores |
| `EMULATOR_MEMORY` | `3072` | Emulator guest RAM in MB |

Example manual read-only run on the VM:

```sh
cd ~/hinge-autoamation
HINGE_DRY_RUN=1 ./scripts/run_hinge_emulator.sh
```

### Interactive login helper (`scripts/login_hinge_emulator.sh`)

Run the login helper on the VM (user `simo`) after a `login_required` notice
(exit `3`) or before the next scheduled run, outside the 20:00 `Europe/Rome`
timer window:

```sh
cd ~/hinge-autoamation
./scripts/login_hinge_emulator.sh
```

The helper reuses the scheduled runner's shared container/AVD lifecycle
(`scripts/emulator_lib.sh`): it refuses to start while
`hinge-emulator.service` is active, removes stale containers/locks, starts the
same `hinge_emulator_avd` volume/container, waits for boot/settle, applies the
Naples GPS fix and wake/unlock settings, launches Hinge, and runs the
interactive state machine in `hinge_auto/relogin.py` (no extra flags; it uses
the exported `ANDROID_SERIAL`). On success, abort, error, or Ctrl-C it stops
the emulator and removes the container while preserving the AVD volume and the
refreshed Hinge session.

The guided flow handles only the known Hinge phone login screens:

- If Discover is already visible, it reports “Already logged in” and exits `0`
  with no input or login actions.
- `welcome` taps `Sign in`; `sign_in_options` taps `Sign in with Phone Number`
  (dismissing a Google Play Services phone-number hint with `Cancel` when it
  appears).
- `phone_entry` verifies the country selector shows `Italy +39` before doing
  anything else. If it does not, the helper aborts with a clear message and
  enters no digits. It prompts for a digits-only Italian phone number on the
  terminal (Python `input`, not shell history), types it, and taps `Continue`.
- `sms_code` prompts for the SMS code with hidden `getpass` input, types it,
  and taps `Verify`.
- `new_device_notice` taps `Enter email code`; `email_code` prompts for the
  email code with hidden input, types it, and taps `Next`.
- `privacy_consent` requires the operator to type `yes` before tapping
  `I accept`; any other answer aborts without tapping.

The phone number and verification codes are never logged, written to files, or
included in error messages (`getpass` hides code entry; terminal/VM access is
trusted-operator scope). The helper never taps arbitrary controls, sends no
likes/comments, does not start OpenCode or `hinge_auto`, and waits for Discover
after the last confirmation. On an unexpected screen, timeout, or cancelled
prompt it exits non-zero with a clear message and saves
`artifacts/timer/login-helper-failed-<timestamp>.png`. It also writes its
non-sensitive progress log under `artifacts/timer/login-<timestamp>.log`. After
a successful login, the next scheduled run resumes using the persisted session
in `hinge_emulator_avd`.

### Systemd user timer on the VM

Units are installed at `~/.config/systemd/user/hinge-emulator.service` and
`~/.config/systemd/user/hinge-emulator.timer` on the VM.

- Schedule: `OnCalendar=*-*-* 20:00:00 Europe/Rome` (19:00 UTC in winter),
  `Persistent=true`.
- Service: `Type=oneshot`, `TimeoutStartSec=3600`, no `HINGE_MAX_LIKES`
  (continues until Hinge's limit prompt by default), `EMULATOR_CORES=4`,
  `EMULATOR_GPU=swiftshader_indirect`, `EMULATOR_MEMORY=3072`, PATH including
  `~/.local/bin`, `~/Applications/platform-tools`, and `/snap/bin`.
- `Linger=yes` for `simo` (`loginctl enable-linger simo`) so the user timer
  runs without an SSH/login session.
- The timer is enabled (`systemctl --user enable --now hinge-emulator.timer`).

Useful commands:

```sh
systemctl --user list-timers hinge-emulator.timer --all
systemctl --user show hinge-emulator.service -p Environment -p TimeoutStartUSec
systemctl --user stop hinge-emulator.timer
systemctl --user disable hinge-emulator.timer
systemctl --user start hinge-emulator.service   # manual live run (until limit)
tail -40 "$(ls -t ~/hinge-autoamation/artifacts/timer/run-*.log | head -1)"
sqlite3 ~/hinge-autoamation/artifacts/hinge.db "select run_id, start_time, state, stop_reason from runs order by start_time desc limit 1"
```

The local dev host timer was disabled to avoid duplicate runs; only VM 101's
timer is armed.

### VM validation (2026-12-23)

- Safe wrapper run with explicit `HINGE_MAX_LIKES=0`: exit 0. Emulator booted in ~41s;
  auto-dismissed an Android System UI ANR; Hinge Discover ready; OpenCode
  started; clean `max_likes_reached` stop and container cleanup.
- Read-only `--dry-run` on the VM: exit 0. Profile “Marysia” qualified
  deterministically as `in_campania` (`Fuorigrotta`), prompt ranked, Italian
  opener generated. Extraction reported `incomplete (21 scrolls)` on the slow
  nested emulator; the tool still completed. No likes were sent during setup.
- At the time of writing the next scheduled live run is
  **2026-12-24 20:00 CET** (19:00 UTC) with up to 8 likes.
- **2026-12-24 startup limit-prompt guard:** `login_detect` now receives the
  configured `limit_markers` and classifies `limit_prompt` before Discover and
  login states; the runner treats a startup limit prompt as a clean exit-0
  no-op (`limit_reached`, `artifacts/timer/limit-reached-<timestamp>.png`, no
  OpenCode/`hinge_auto`/ntfy). Full unit suite (382 tests) passed locally and
  the 26 classifier/runner tests passed on VM 101 after sync.

Caveats:

- A live `limit_reached` stop leaves Hinge on the paywall. On a phone an
  immediate rerun fails preflight until the screen is dismissed or Hinge is
  force-stopped/reopened; Dockerized runs shut the container/emulator down and
  cold-boot with `-no-snapshot`, so the left-open screen does not persist, and
  the startup `limit_prompt` no-op guards the case where Hinge re-shows the
  paywall on cold launch.
- Hinge Play Integrity attestation and session expiry are still account risks.
  Login was completed once on the VM AVD via phone SMS + email verification;
  the session is persisted in `hinge_emulator_avd`. If Hinge returns to a login
  screen, the scheduled runner detects it promptly, logs
  `Login required (stage: <stage>)`, saves
  `artifacts/timer/login-required-<timestamp>.png`, sends one sanitized ntfy
  notification, and exits `3` without running `hinge_auto`; re-login on the VM
  with the interactive login helper (or re-seed the volume after logging in on
  the dev host AVD again).
- If OpenCode's OpenCode Go credential expires or is invalid, qualification /
  ranking / opener generation fail closed (`ranking_failed` /
  `qualification_failed`) with no like sent.
- The Proxmox host must stay awake at 20:00 (the VM itself is always on;
  `Persistent=true` catches up after a missed timer once the host/VM is running).

## Layout

```
hinge_auto/
  ui.py        adb wrapper + uiautomator XML -> nodes, ADBKeyboard text input, screenshot, swipe
  states.py    screen classification, scroll-aware profile detection, card like targeting
  profile.py   ordered stable labels, stitching, card/vitals parsing, selected fields
  location.py  normalization, Campania gazetteer matching, cues, model verdict validation
  data/campania_places.json  bundled Campania comuni/frazioni/neighbourhoods/cues
  openers.py   model opener prompt building and strict response validation
  ranker.py    strict JSON validation, OpenCode service client, photo attachments, opener writer
  result_cache.py  content-addressed model result cache (ranking/opener) backed by SQLite
  audit_log.py best-effort SQLite live-run audit writer and record builders
  db.py        artifact database schema, migrations, pragmas, transactions, revision
  storage.py   run/profile/cache row persistence and serialization helpers
  importer.py  idempotent legacy JSONL/model-cache importer
  stats.py     SQLite-backed live-run artifact scanner, aggregates, redaction, opt-in safe run deletion
  web/         FastAPI stats API and built SPA serving (optional `web` extra)
  progress.py  timestamped terminal progress log and action-counting driver wrapper
  debug_trace.py  optional --debug screenshots, annotated SVG, node snapshots, event log
  dnd.py       temporary Do Not Disturb guard (save/enable/restore zen mode)
  runner.py    scroll extraction, loop, counts, dry runs, inspection, confirmation handling, config
  login_detect.py  pure Discover/login/limit/ANR screen classifier and stdin CLI
  ntfy.py      authenticated sanitized ntfy notifier and safe env-file loader
  relogin.py   guided interactive phone/SMS/email login state machine
  cli.py       python3 -m hinge_auto [--dry-run|--inspect-profile] [--debug] [--max N] --config PATH; migrate-artifacts subcommand
docker/emulator/Dockerfile  Android SDK + emulator image definition
docker/emulator/entrypoint.sh  headless emulator entrypoint
docker/dashboard/Dockerfile    multi-stage stats dashboard image (Node + uv)
docker/dashboard/compose.yaml  local dashboard service with writable artifacts mount
scripts/emulator_lib.sh         shared emulator container/device lifecycle helpers
scripts/run_hinge_emulator.sh  start container, drive emulator, run hinge_auto, clean up
scripts/login_hinge_emulator.sh  interactive Hinge login helper on the same AVD
scripts/seed_emulator_avd.sh   seed Docker AVD volume from an existing local AVD
scripts/sync_to_vm.sh           preview/apply rsync sync of working tree to the Docker VM
config.json
web/           Vite + React stats dashboard frontend (optional)
pyproject.toml project metadata and optional `web` dependency extra
tests/         unittest suites with synthetic node fixtures (no phone needed)
```
