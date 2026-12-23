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

- Python 3 standard library only (no pip dependencies).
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
- For non-ASCII opener text (Italian accents such as `ù`), the phone must have
  ADBKeyboard installed and enabled (`com.android.adbkeyboard/.AdbIME`).
  Android's built-in `input text` only handles ASCII text; the tool switches
  to ADBKeyboard temporarily for non-ASCII text and restores the previous IME.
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
| `limit_markers` | Case-insensitive substrings identifying the out-of-likes / subscription prompt (checked before every action). The observed prompt is the Hinge+ subscription paywall (`Set more preferences to see people your type`, `Send unlimited likes*`, and fine print containing `subscription`), which the default markers match. |
| `artifacts_dir` | Directory where stop screenshots and live-run audit logs are written (default `artifacts`). |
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
with safe downward swipe gestures until the content stabilizes, so a profile
left scrolled down by an earlier run or manual browsing is still read from the
beginning (if the top cannot be confirmed, the run stops with
`profile_top_failed` without ranking). It then scrolls the whole Discover
profile with safe vertical swipes and stitches overlapping snapshots into
ordered cards: text prompts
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

During a live run the tool scrolls to the selected prompt card and taps that
card's own like control (`Like prompt` / `Like photo prompt`), never the first
Like control that happens to be visible. If the card or its control cannot be
located, the run stops with `like_target_not_found`. The generated opener is
typed verbatim into the composer and sent with the like.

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
"Discover controls not visible" rather than guessing. The UI dump command is
verified before parsing, so a failed `uiautomator dump` raises an error
instead of reusing stale XML.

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
  `{"order": [{"id", "kind", "topic"}, ...], "reason": "..."}` with candidates
  in ranked order.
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
  send control.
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
- **Non-ASCII input:** ASCII opener text uses `adb shell input text`
  unchanged. For non-ASCII text, the tool temporarily switches to ADBKeyboard,
  dumps again and taps the field's current position (the layout can shift as
  the keyboard hides), sends base64 UTF-8 via `ADB_INPUT_B64`, then restores
  the previous IME. Missing IME/field information fails closed with an
  `AdbError`.
- **Dump failure:** `uiautomator dump` can print `ERROR: ...` while exiting
  `0`; the tool checks the output before reading `/sdcard/ui.xml` and raises
  an `AdbError` rather than acting on stale XML.

Selectors are now verified against real Hinge screens, so live runs can use
the normal commands above. Keep `--dry-run` first and `--max` small; the Terms
of Service / account-restriction risk still applies.

## Layout

```
hinge_auto/
  ui.py        adb wrapper + uiautomator XML -> nodes, ASCII/Unicode input, screenshot, swipe
  states.py    screen classification, scroll-aware profile detection, card like targeting
  profile.py   ordered stable labels, stitching, card/vitals parsing, selected fields
  location.py  normalization, Campania gazetteer matching, cues, model verdict validation
  data/campania_places.json  bundled Campania comuni/frazioni/neighbourhoods/cues
  openers.py   model opener prompt building and strict response validation
  ranker.py    strict JSON validation, OpenCode service client, photo attachments, opener writer
  audit_log.py best-effort per-run JSONL audit log writer and record builders
  dnd.py       temporary Do Not Disturb guard (save/enable/restore zen mode)
  runner.py    scroll extraction, loop, counts, dry runs, inspection, confirmation handling, config
  cli.py       python3 -m hinge_auto [--dry-run|--inspect-profile] [--max N] --config PATH
config.json
tests/         unittest suites with synthetic node fixtures (no phone needed)
```
