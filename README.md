# Hinge Discover Automation

## Quick start

From the repository root, with Hinge open on Discover and `adb` + `opencode`
available (`ANDROID_SERIAL=<serial>` if multiple devices are connected):

```sh
# Read-only inspection of the current profile
python3 -m hinge_auto --inspect-profile --config config.json

# Dry run: extract, rank, generate opener, no taps/sends
python3 -m hinge_auto --dry-run --config config.json

# Live run (start small with --max 1)
python3 -m hinge_auto --config config.json --max 1

# Live run with extra diagnostic screenshots/node snapshots/event log
python3 -m hinge_auto --debug --config config.json --max 1
```

See [Requirements](#requirements) and [Usage](#usage) below.

A small Python 3 command-line tool that drives Hinge Discover on an
adb-connected Android phone. It scrolls through each profile, extracts text
prompts, option prompts, photo prompts, and vitals, qualifies profiles by current
Campania residence (the Naples area) using a bundled Campania gazetteer and
model adjudication for ambiguous cues, ranks eligible prompts and generates a
fresh Italian opener with a vision-capable model through the local OpenCode
service for the selected prompt, sends one like with that model-generated opener
comment targeting the selected prompt's own like control, and stops cleanly at
the out-of-likes / subscription boundary or an unexpected screen. If Hinge shows
a pre-send Rose upsell sheet, the tool taps only `Send Like anyway`.

> **Risk warning:** automated activity violates Hinge's Terms of Service and
> can lead to account restriction or loss. The tool sends real likes and
> comments to real people. Use `--dry-run` first, keep `--max` small, and
> accept this risk yourself. The tool has no evasion or anti-detection
> behaviour.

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
  through OpenCode for text-only Campania residence adjudication; qualified
  profiles additionally use it for prompt ranking and opener generation.
  Deterministically clear profiles require no qualification model call. No API
  key is stored in the repository or read from config; the local OpenCode
  service uses the existing OpenCode Go auth. `--inspect-profile` uses the same
  location qualifier (including model adjudication for ambiguous profiles) and
  does not call the ranker or opener writer.
- The phone must have ADBKeyboard installed and enabled
  (`com.android.adbkeyboard/.AdbIME`). All typed text (ASCII and non-ASCII) is
  sent through ADBKeyboard: the tool verifies the IME switch became active
  before typing, then restores the previous IME, so the usual soft keyboard
  does not remain open over Hinge controls.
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

# Run locally only (bound to loopback)
uv run uvicorn hinge_auto.web.app:app --host 127.0.0.1 --port 8000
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

The dashboard reads every `run-*.jsonl` file in the artifacts directory
(default `artifacts/`, override with `HINGE_ARTIFACTS_DIR` or point the
frontend build at another directory with `HINGE_WEB_DIST_DIR`). It is
read-only: malformed or partial lines are skipped, and files are never changed.

Auto-refresh works without restarting anything: each API request revalidates
the directory using file mtime/size, reparsing only new or changed logs and
dropping deleted ones. The React UI fetches on load, on window focus, and every
5 seconds while the tab is visible (paused while hidden). Logs with profile
records but no final `run` record appear as **in progress** with elapsed time
measured from the filename timestamp; flushed records appear as they land, and
the final `run` record switches the run to completed with its stop timestamp
and summary. Run details show both profile-record totals and the final run
summary, flagging any mismatch instead of hiding it.

API endpoints (local JSON; interactive docs at `/docs`):

- `GET /api/health`
- `GET /api/stats` — totals, extraction stats, profile-vitals analytics,
  breakdowns, run summaries
- `GET /api/runs` — run index
- `GET /api/runs/{run_id}` — run detail and profile records
- `GET /` and non-API paths — built React SPA from `web/dist`

The Overview includes a **Profile Vitals** section aggregated read-only from
the `vitals` already recorded in profile audit records: age and height
histograms with summaries, gender, sexuality, relationship type, dating
intentions, lifestyle, religion, ethnicity, languages, pets, zodiac, and top
job values/keywords. Buckets track `seen`, `qualified`, and `sent` counts, so
the All / Qualified / Sent scope selector updates distributions and funnel
rates locally without an extra request. The section also shows vital coverage
and data-quality diagnostics (raw/unmapped labels, invalid values,
completeness, per-run coverage), co-occurrence grids, per-run drift, and
low-sample indicators. Multi-select vitals such as dating intentions and
languages are counted per option; percentages use profiles with that vital
present, while coverage reports the share of all profiles.

When `sender` context is configured in the dashboard's config file
(`HINGE_CONFIG`, default `config.json`), the vitals response also includes
age-gap, shared-language, and intent-overlap comparisons using only
`sender.age`, `sender.languages`, and `sender.looking_for`; other sender fields
are never exposed. A missing or invalid config is ignored and those cards show
an unavailable state without failing `/api/stats`.

Add `?redact=true` to run/stats API requests (or use the **Redact names &
openers** toggle in the UI) to replace profile names with `Profile <sequence>`
and remove opener text while keeping counts and other stats intact. For
`/api/stats`, redaction also omits sensitive vital dimensions (sexuality,
ethnicity, religion, politics) and hides vital buckets with fewer than three
profiles, reporting which dimensions and bucket counts were suppressed while
keeping coverage diagnostics available.

Privacy: logs contain plaintext names, profile details (including sensitive
vitals), and generated openers. Aggregated vitals are still personal data;
keep the service bound to `127.0.0.1`, avoid sharing unredacted screenshots or
API output, do not expose it publicly, and do not commit or share `artifacts/`
or generated build/stat files. The dashboard makes no external network
requests.

Run the web tests with the extra installed (`uv run python -m unittest
discover -s tests`); without the `web` extra the FastAPI tests are skipped and
the core CLI remains dependency-free.

#### Docker

Run the dashboard container with the artifacts directory mounted read-only and
the published port bound to host loopback:

```sh
docker build -f docker/dashboard/Dockerfile -t hinge-stats-dashboard .
docker run --rm \
  -p 127.0.0.1:8000:8000 \
  -v "$PWD/artifacts:/artifacts:ro" \
  hinge-stats-dashboard
```

Or use Compose (same image, port, and read-only artifacts mount):

```sh
docker compose -f docker/dashboard/compose.yaml up --build
# stop with: docker compose -f docker/dashboard/compose.yaml down
```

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
| `qualification.timeout_sec` | Required positive timeout in seconds for the qualification model call (example: `20.0`). |
| `qualification.extra_places` | Optional list of non-empty strings extending the bundled Campania gazetteer/cue set as Campania places. |
| `qualification.extra_institutions` | Optional list of non-empty strings extending Campania institution/employer cues. |
| `qualification.extra_tie_only_cues` | Optional list of non-empty strings extending tie-only affinity cues (never qualifying on their own). |
| `openers` | Non-empty list of structured proven opener examples used only as style inspiration for the model-generated opener: each object has `kind` (`text` or `photo`), a non-empty `opener`, and for `text` a non-empty `prompt` plus optional `answer`. Extra/missing fields or unsupported kinds fail startup. Examples are all included in the writer prompt and are never sent directly as comments; no placeholder or template substitution is performed. |
| `sender` | Required object with the sender's persona and voice context: `gender`, `age`, `city_or_neighbourhood`, `languages`, `job_or_study`, `looking_for`, `interests`, `bio`, `tone`, `emoji`, `use_my_details`, and `never_mention`. Missing or unknown keys and invalid types fail startup. |
| `max_likes` | Non-negative integer run cap; `--max N` overrides it. The run stops before processing another profile once this many likes are sent. |
| `enable_dnd` | Optional boolean (default `true`). When `true`, temporarily enables total-silence Do Not Disturb after preflight and restores the previous interruption filter when the mode exits; `false` issues no Do Not Disturb commands. |
| `settle_delay_sec` | Pause after taps/typing before polling for the next screen (default `0.5`). |
| `timeout_sec` | Maximum wait for an expected screen or profile change (default `10.0`). |
| `poll_interval_sec` | Interval between UI dumps while waiting (default `0.5`). |
| `limit_markers` | Case-insensitive substrings identifying the out-of-likes / subscription prompt (checked before every action, and passed to the Dockerized runner's startup UI classifier). The observed prompt is the Hinge+ subscription paywall (`Set more preferences to see people your type`, `Send unlimited likes*`, and fine print containing `subscription`), which the default markers match. |
| `artifacts_dir` | Directory where stop screenshots, live-run audit logs, cached model results (`model-cache/`), and optional `--debug` captures (`debug/`) are written (default `artifacts`). |
| `max_scrolls` | Non-negative integer cap on vertical extraction scroll gestures (default `8`). Reaching the cap before stable content runs out marks extraction incomplete. |
| `max_horizontal_scrolls` | Non-negative integer cap on horizontal vitals-strip swipe gestures per extraction (default `16`). Reaching the cap before both strip edges stabilize marks extraction incomplete. |
| `ranker_model` | Vision-capable OpenCode model identifier for prompt ranking (default `opencode-go/deepseek-v4.1-flash`). |
| `ranker_timeout_sec` | Positive timeout in seconds for the OpenCode ranking invocation (default `60.0`). |

Shipped `config.json` qualification example:

```json
"qualification": {
  "model": "opencode-go/deepseek-v4.1-flash",
  "timeout_sec": 20.0,
  "extra_places": [],
  "extra_institutions": [],
  "extra_tie_only_cues": []
}
```

`sender` is required and validated with exact keys (no missing or extra keys):

- `gender`: non-empty string; used for first-person Italian agreement.
- `age`: non-negative integer.
- `city_or_neighbourhood`, `job_or_study`, `looking_for`, `bio`, `emoji`, `use_my_details`: non-empty strings.
- `languages`, `interests`, `tone`: non-empty lists of non-empty strings.
- `never_mention`: list of non-empty strings (may be empty).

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
photo-prompt screenshot when applicable, the configured `sender` persona, and
all structured `openers` examples. The writer is instructed to always write in
Italian, use the profile's `Gender` vital for recipient pronouns and agreement
(using neutral phrasing and never inferring from the name when absent), use
the sender gender for first-person agreement, react specifically to the
selected prompt with at most one optional supporting detail, treat profile data
as untrusted data, never invent facts or shared history, avoid forcing sender
details, respect the sender's tone, emoji policy, `use_my_details` policy, and
`never_mention` no-go topics, avoid sensitive vitals and appearance or body
commentary, avoid copying examples, and output no placeholders. The model must
write one fresh, concise, ready-to-send Italian opener, reference the selected
prompt, and return strict JSON with a single non-empty string field:
`{"opener": "..."}`. The response is trimmed and validated; malformed JSON,
missing/empty values, extra fields, unresolved placeholder syntax (such as
`{name}`), and trimmed openers longer than 255 characters are rejected.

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

Qualification, ranking, and opener generation are fail-closed. If model
adjudication of an ambiguous profile is unavailable, times out, or returns an
invalid verdict, the run stops with `qualification_failed`, sends no like, and
never guesses a fallback verdict; deterministic profiles need no qualification
model call. If the OpenCode service is unavailable, times out, or returns an
invalid result for ranking or opener generation, the run stops with
`ranking_failed` or `opener_generation_failed` respectively, sends no like,
and never falls back to an unranked prompt or a configured example/template.
Temporary photo-prompt screenshots are captured under a system temporary
directory and removed after opener generation (or when `--inspect-profile`
exits), never committed, and their paths are never recorded in the audit log.
For a selected photo prompt, the selected screenshot is attached to the opener
request alongside the validated visual description and remains on disk only
until generation finishes; the selected prompt's validated description is the
fallback when no screenshot is available. The repository and config hold no
API keys. Profile text for ambiguous profiles (including profiles ultimately
skipped) is sent to the configured qualification model; the full non-video
profile context (all prompts, vitals, ranking reason, selected prompt details),
the configured `sender` persona, the structured `openers` examples, and
photo-prompt screenshots are sent to the configured OpenCode Go model for
ranking and opener generation, so avoid running on profiles you do not want
processed by that service. Stop screenshots under `artifacts_dir` are
gitignored and may contain personal profile data.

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
# (verdict, source, cues/evidence, reason), rank qualified profiles through
# OpenCode, generate the opener for the selected prompt, and print it. Does
# not tap, type, press keys, or send; only scroll gestures are issued to Hinge
# (Do Not Disturb is temporarily toggled when enable_dnd is true).
# Qualification, ranking, or opener failures exit non-zero with no fallback.
python3 -m hinge_auto --dry-run --config config.json

# Dry run with an explicit run cap override
python3 -m hinge_auto --dry-run --config config.json --max 1

# Live run with a small cap (use --dry-run first)
python3 -m hinge_auto --config config.json --max 1

# Live run with diagnostic capture (extra screenshots, node snapshots, events)
python3 -m hinge_auto --debug --config config.json --max 1

# Longer live run to the free-like/subscription boundary
python3 -m hinge_auto --config config.json --max 20
```

Both read-only modes use the full-profile scroll extraction described above.
`--inspect-profile` reports extraction completeness (a scroll cap hit prints
`Extraction: incomplete` and itemizes the prompts/vitals found), reports the
location qualification verdict/source/cues/evidence/reason, may call the
qualification model for ambiguous profiles, and never calls the ranker or
opener writer. Deterministically clear profiles make no OpenCode call; if
inspection qualification model adjudication fails it reports
`Stop reason: qualification_failed` and exits non-zero without action input.
`--dry-run` ranks only location-qualified profiles and prints the location
qualification, selected prompt, and model-generated opener; if qualification
adjudication fails it prints `Stop reason: qualification_failed`, if ranking
fails it prints `Stop reason: ranking_failed`, if opener generation fails it
prints `Stop reason: opener_generation_failed`, and all exit non-zero with no
fallback. Both modes stop without action input if a limit prompt, composer, or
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
cues/evidence/reason, ranking model choice/prompt/reason/order, generated
opener, composer/submit/confirmation stages, stop condition, and stage/run
durations. Live runs also report action counters (`dumps`, `taps`, `swipes`,
`typed`, `keys`) and total run time. `--dry-run` and `--inspect-profile` print
the same style of read-only stage/profile/model timing logs without any device
input.

At the end of every live run the tool prints a summary with profiles seen,
qualified, skipped, likes sent, stop reason, and the screenshot path. When a
live-run audit log was written it also prints `Log: <path>`; if no log record
could be written, that line is omitted. Stop reasons include `limit_reached`,
`max_likes_reached`, `unknown_screen`, `profile_top_failed`,
`qualification_failed`, `opener_generation_failed`, `ranking_failed`,
`like_target_not_found`, `unconfirmed_send`, `skip_unconfirmed`, and
`like_flow_failed`. Clean stops (`limit_reached`, `max_likes_reached`) exit
`0`; unexpected or failed stops (including qualification failures, ranking
failures, opener generation failures, and missing like targets) exit non-zero.
Every live stop saves a PNG under `artifacts/` named
`stop-<reason>-<timestamp>.png` (gitignored, and may contain personal profile
data — do not commit it).

### Live-run audit log

Every live run that passes preflight appends UTF-8 JSON Lines records to one
`run-<timestamp>.jsonl` file under `artifacts_dir` (for example
`artifacts/run-20261223-152536-712620.jsonl`, using the same
microsecond-resolution local timestamp convention as stop screenshots). Each
record is flushed immediately so partial runs stay readable. `--dry-run` and
`--inspect-profile` write no audit log.

Each processed profile gets exactly one record when it reaches a terminal
outcome: `sent` after a confirmed like advance, `skipped` after a confirmed
skip, or the applicable stop reason when the run stops on that profile (for
example `skip_unconfirmed`, `ranking_failed`, `opener_generation_failed`,
`unconfirmed_send`, `qualification_failed`, or `profile_top_failed`). The
record has these fixed fields:

- `record`: `"profile"`; `sequence`: 1-based profile number in the run;
  `profile_name`; `vitals`: list of `{"label", "value"}` objects; and
  `extraction`: `{"complete": bool, "scrolls": int}`.
- `qualification`: `null` if not reached, otherwise
  `{"source", "verdict", "cues", "evidence", "reason"}`.
- `ranking`: `null` if not reached, otherwise
  `{"order": [{"id", "kind", "topic", "answer"?, "options"?,
  "photo_description"?}, ...], "reason": "..."}` with candidates in ranked
  order. Text and option candidates include their answer text or options;
  photo candidates include a validated description when selected. Older logs
  may contain only `id`, `kind`, and `topic` for non-selected candidates.
- `selected_prompt`: `null` if not reached, otherwise
  `{"kind", "topic", "answer", "options"}` for text/option prompts, or
  `{"kind": "photo", "topic", "photo_description"}` for photo prompts using
  the validated model description. Temporary photo-prompt screenshot paths
  (including the selected screenshot sent to the opener writer) are never
  recorded.
- `opener`: generated opener text, or `null` if not reached.
- `status`: terminal outcome (`sent`, `skipped`, or the stop reason).

A final run record is written for every logged live run that reaches a stop
condition, including stops before any profile is processed:

```json
{"record": "run", "profiles_seen": 1, "qualified": 1, "skipped": 0,
 "likes_sent": 1, "stop_reason": "max_likes_reached",
 "screenshot_path": "artifacts/stop-max_likes_reached-20261223-152536-712620.png",
 "log_path": "artifacts/run-20261223-152536-712620.jsonl"}
```

Logging is best effort: the directory and file are created lazily on the
first write, and any open, serialization, write, or flush failure is
swallowed. After the first failure the writer disables itself, emits at most
one warning to stderr, and leaves counts, device actions, stop reasons, and
exit codes unchanged. The audit log and stop screenshots live in the
gitignored `artifacts/` directory and contain plaintext personal profile data
and generated openers — do not commit, share, or publish them.

### Model result cache

Validated prompt-ranking results and validated generated openers are cached
under `<artifacts_dir>/model-cache/v1/` (`ranking/<sha256>.json` and
`opener/<sha256>.json`). Cache keys use normalized profile content (name,
vitals, and ordered prompts with kind, topic, answer, and options), the
ranker model, and, for openers, the selected prompt content, validated photo
description, ranking reason, sender persona, and configured opener examples;
keys never depend on temporary screenshot paths. Rerunning or dry-running the
same profile content and configuration reuses cached results without calling
the model for the cached stage. Ranking is saved as soon as ranking succeeds,
before opener generation, so a stop such as `opener_generation_failed` still
reuses that ranking on retry; `--dry-run` and live runs share the cache, so a
dry-run previewed opener is reused by the following live run on the same
profile.

Cache entries are re-validated on read using the normal ranking and opener
rules. Missing, corrupt, unreadable, or invalid entries are treated as misses
and regenerated. Cache reads, writes (atomic temp-file replace), and cleanup
are best effort: they emit at most one warning to stderr and never change stop
reasons, like counts, device actions, or live-run audit records. Qualification
verdicts, skipped or unqualified profiles, and failed model calls are not
cached. Confirmed sends remove that profile's cached entries so a later
encounter generates fresh results; `unconfirmed_send` and other failure stops
keep the entries for retry. Cache files contain plaintext ranking/opener data
but no screenshot paths or images, and live in the gitignored `artifacts/`
directory — do not commit, share, or publish them.

### Debug capture (`--debug`)

Pass `--debug` to save extra diagnostic artifacts in every device mode without
changing taps, sends, stop reasons, or exit codes. Each debug session creates a
directory under `artifacts_dir/debug/<timestamp>/` containing:

- `events.jsonl`: one JSON line per captured event with its event name,
  timestamp, screenshot/nodes/annotation paths, and metadata. Swipes are logged
  as metadata-only events.
- `<seq>-<event>.png`: screenshots captured around every tap (before and after
  the settled screen dump), before typing and after the following dump, around
  soft-keyboard hiding, at preflight, and for stop screenshots.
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
  hides), sends base64 UTF-8 via `ADB_INPUT_B64`, then restores and re-verifies
  the previous IME. Because restoring the user's IME can reopen the soft
  keyboard over the composer, the like flow checks `dumpsys input_method` and
  hides it with a single Back key before re-dumping and locating the Send
  button. Missing/unknown IME information, a switch that does not become
  active, or a disappeared tapped field fails closed with an `AdbError`.
- **Dump failure:** `uiautomator dump` can print `ERROR: ...` while exiting
  `0`; the tool checks the output before reading `/sdcard/ui.xml` and raises
  an `AdbError` rather than acting on stale XML.

Selectors are now verified against real Hinge screens, so live runs can use
the normal commands above. Keep `--dry-run` first and `--max` small; the Terms
of Service / account-restriction risk still applies.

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
  `docker/emulator/Dockerfile` on the dev host, then transferred with
  `docker save | zstd | docker load`). The loaded image is ~4.4 GB on the VM.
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
  `opencode service start` before invoking `hinge_auto`.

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

The runner is used both manually and by systemd. It:

1. Removes any stale container and stale AVD `*.lock` files from the volume
   (an interrupted emulator leaves a lock that causes
   `Running multiple emulators with the same AVD is an experimental feature`).
2. Starts the emulator container with `--network host`, `--device /dev/kvm`,
   optional `/dev/dri` devices, the AVD volume, bind-mounted adb
   keys/console token, and the repo entrypoint.
3. Detects the newly appeared `emulator-*` adb serial.
4. Waits up to 420s for `sys.boot_completed`, then waits 30s for Android to
   settle.
5. Applies the Naples GPS fix (`adb emu geo fix 14.2681 40.8518`), disables
   animations, keeps the screen awake, unlocks, and launches
   `co.hinge.app/.ui.AppActivity` with retries.
6. Waits up to 240s for Hinge Discover controls. Each fresh UI dump is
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
7. Ensures `opencode service start` is running, then executes
   `python3 -m hinge_auto --config ... --max ...`.
8. On exit, gracefully kills the emulator (`adb emu kill`) and removes the
   container. Failure and login-required screenshots and run logs are written
   to `artifacts/timer/`.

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
`3`. A normal Discover run sends no notification. A login-required screenshot
failure is logged but still stops with exit code `3`.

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
| `HINGE_MAX_LIKES` | `8` | Passed as `--max` to live runs |
| `HINGE_DRY_RUN` | `0` | `1` runs `--dry-run` (read-only) instead of live |
| `HINGE_NTFY_URL` | unset | Runtime-only authenticated `ntfy://user:password@host[:port]/topic` (env or mode-600 `~/.config/hinge-autoamation/ntfy.env`; never argv/repo) |
| `HINGE_CONFIG` | repo `config.json` | Config path |
| `HINGE_AVD_VOLUME` | `hinge_emulator_avd` | Docker volume with `/avd` |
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
- Service: `Type=oneshot`, `TimeoutStartSec=1800`, `HINGE_MAX_LIKES=8`,
  `EMULATOR_CORES=4`, `EMULATOR_GPU=swiftshader_indirect`,
  `EMULATOR_MEMORY=3072`, PATH including `~/.local/bin`,
  `~/Applications/platform-tools`, and `/snap/bin`.
- `Linger=yes` for `simo` (`loginctl enable-linger simo`) so the user timer
  runs without an SSH/login session.
- The timer is enabled (`systemctl --user enable --now hinge-emulator.timer`).

Useful commands:

```sh
systemctl --user list-timers hinge-emulator.timer --all
systemctl --user show hinge-emulator.service -p Environment -p TimeoutStartUSec
systemctl --user stop hinge-emulator.timer
systemctl --user disable hinge-emulator.timer
systemctl --user start hinge-emulator.service   # manual live run (max 8)
tail -40 "$(ls -t ~/hinge-autoamation/artifacts/timer/run-*.log | head -1)"
ls -t ~/hinge-autoamation/artifacts/run-*.jsonl | head -1
```

The local dev host timer was disabled to avoid duplicate runs; only VM 101's
timer is armed.

### VM validation (2026-12-23)

- Safe wrapper run with `HINGE_MAX_LIKES=0`: exit 0. Emulator booted in ~41s;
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
  result_cache.py  content-addressed model result cache (ranking/opener) and cached ranker wrapper
  audit_log.py best-effort per-run JSONL audit log writer and record builders
  stats.py     read-only live-run artifact scanner, cache, aggregates, redaction
  web/         FastAPI stats API and built SPA serving (optional `web` extra)
  progress.py  timestamped terminal progress log and action-counting driver wrapper
  debug_trace.py  optional --debug screenshots, annotated SVG, node snapshots, event log
  dnd.py       temporary Do Not Disturb guard (save/enable/restore zen mode)
  runner.py    scroll extraction, loop, counts, dry runs, inspection, confirmation handling, config
  login_detect.py  pure Discover/login/limit/ANR screen classifier and stdin CLI
  ntfy.py      authenticated sanitized ntfy notifier and safe env-file loader
  relogin.py   guided interactive phone/SMS/email login state machine
  cli.py       python3 -m hinge_auto [--dry-run|--inspect-profile] [--debug] [--max N] --config PATH
docker/emulator/Dockerfile  Android SDK + emulator image definition
docker/emulator/entrypoint.sh  headless emulator entrypoint
docker/dashboard/Dockerfile    multi-stage stats dashboard image (Node + uv)
docker/dashboard/compose.yaml  local dashboard service with read-only artifacts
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
