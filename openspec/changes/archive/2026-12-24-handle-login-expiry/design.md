# Design

## Context

See `proposal.md` for motivation and `specs/login-recovery/spec.md` for the
required behavior. The scheduled path is `scripts/run_hinge_emulator.sh` on the
Proxmox `docker` VM (101): it starts the `hinge-emulator:latest` container with
the `hinge_emulator_avd` volume, waits for boot and 30s settle, launches Hinge,
then polls `uiautomator dump` for Discover controls for up to 240s while
auto-tapping Android system ANR dialogs. When Discover is ready it starts the
OpenCode service and runs `hinge_auto`. On failure it writes
`artifacts/timer/failure-<timestamp>.png`, cleans up the container, and exits
non-zero.

Today a logged-out Hinge screen is indistinguishable from a slow load: the
runner waits the full Discover timeout before failing, sends no notification,
and does not offer a guided re-login path. Existing pure Python modules
(`ui.py`, `states.py`, `profile.py`) parse UI dumps and are unit tested against
synthetic nodes; shell orchestration remains in `scripts/`.

## Goals / Non-Goals

**Goals:**

- Classify Hinge login/verification screens from fresh UI dumps in one poll and
  stop with a distinct `login_required` outcome and exit status.
- Send one authenticated ntfy notification per detected login expiry without
  leaking the ntfy URL, password, or Hinge account identifiers.
- Provide an operator-driven interactive helper that reuses the same container
  and AVD lifecycle to complete the known phone/SMS/email login flow and leaves
  the refreshed session in the volume.
- Keep detection/notification logic unit-testable without an emulator, and keep
  normal logged-in runs unchanged.

**Non-Goals:**

- Preventing Hinge logouts, bypassing Play Integrity, or keeping sessions alive
  automatically.
- Automatically retrieving/forwarding SMS or email codes, or supporting
  Google/Apple/Facebook login in the helper.
- Notifying non-login failures (crash, `ranking_failed`, emulator boot error).
- Changing the scheduled time, max-like behavior, Hinge selectors, extraction,
  qualification, ranking, or opener generation.
- Storing any ntfy secret or Hinge credentials in the repository or
  `config.json`.

## Decisions

### Pure login-screen classifier with a tiny CLI

Add a pure Python module (for example `hinge_auto/login_detect.py`) that parses
a UI dump with the existing `ui.parse_dump` and returns one of:

- `discover` when Discover controls (`Like photo`, `Like prompt`,
  `Like video prompt`, `Skip ...`) are present;
- `login_required:<stage>` for recognized login/verification/onboarding
  screens, with stages `welcome`, `sign_in_options`, `phone_entry`, `sms_code`,
  `new_device_notice`, `email_code`, or `privacy_consent`;
- `anr:<x> <y>` when Android reports an “isn’t responding” dialog and a `Wait`
  control is found;
- `other` otherwise.

Recognition uses exact label matches from the observed Hinge flow (for example
`Sign in with Phone Number`, `What's your phone number?`,
`Enter your verification code`, `You're on a new device, let's get you
verified`, `We emailed you a verification code`, `We Value Your Privacy`).
Discover controls take precedence so profile text cannot be mistaken for a
login marker. The classifier returns only the enum stage, never raw phone
numbers or email addresses.

`python3 -m hinge_auto.login_detect` can classify XML from stdin and print one
machine-readable line for the bash runner; `relogin.py` reuses the same
functions. Unit tests feed synthetic UI XML/nodes for each stage, Discover
precedence, ANR detection, and unexpected screens. Moving the existing inline
ANR parser into this module removes duplicated UI parsing from the shell script.

### Fast stop, distinct exit status, and artifacts

`scripts/run_hinge_emulator.sh` keeps its current boot/settle/ANR loop but
replaces ad-hoc label greps with the classifier. On `login_required:<stage>` it
immediately writes `artifacts/timer/login-required-<timestamp>.png`, logs a
single `Login required (stage: <stage>)` line, skips OpenCode and `hinge_auto`,
and exits **3** (distinct from generic failure `1` and CLI/preflight `2`). The
existing cleanup trap still kills the emulator and removes the container. A
screenshot failure is logged but does not change the exit status. `other` and
temporary splash screens keep the existing wait loop.

### Secret-only ntfy configuration and safe delivery

Add a small `hinge_auto/ntfy.py` module using the Python standard library
(`urllib.parse`, `urllib.request`, `base64`) so the VM needs no curl/jq
dependency. It parses `ntfy://user:password@host[:port]/topic`
(URL-decoding userinfo, defaulting to HTTPS), rejects missing/invalid URL
parts, and POSTs the message to `https://host[:port]/topic` with a computed
`Authorization: Basic ...` header. Request headers include a generic title, a
high priority, and warning tags; the body contains the detected stage, the VM
hostname, and “no likes sent” plus the login-helper command name. It never
includes phone numbers, email addresses, codes, profile content, openers, or
the URL/password. Errors are logged as sanitized summaries only.

`ntfy.py` runs as a separate CLI invocation from the runner on login detection
(`python3 -m hinge_auto.ntfy --stage <stage>`) so it is best-effort and cannot
break cleanup or change the login exit code. It reads `HINGE_NTFY_URL` from the
environment; no credentials are passed as command-line arguments. The runner
logs success or a sanitized failure and continues exiting `3`.

Secret handling on the VM:

- Create `/home/simo/.config/hinge-autoamation/ntfy.env` with mode `600`
  containing `HINGE_NTFY_URL=...` (the value supplied by the user; not stored in
  git, `config.json`, README, or artifacts).
- Add `EnvironmentFile=-/home/simo/.config/hinge-autoamation/ntfy.env` to
  `hinge-emulator.service`; manual wrapper runs read the same file only when
  `HINGE_NTFY_URL` is unset, checking it is a regular file owned by the current
  user before sourcing it.
- README shows only a placeholder such as
  `ntfy://user:password@ntfy.example/topic` and documents backing up/removing
  the env file; tests assert no secret is printed or included in request logs.

### Shared emulator shell lifecycle + Python interactive login flow

Extract the reusable container/device lifecycle from
`run_hinge_emulator.sh` into `scripts/emulator_lib.sh` (or equivalent sourced
helpers): stale-container/lock cleanup, container start with volume/entrypoint/
keys/devices, dynamic serial discovery, boot wait, settle, GPS/animations/wake/
unlock, ANR dismissal, and trap-based cleanup. The runner and new login helper
source it so device behavior stays consistent and the VM-only port-5555 conflict
(`emulator-5556`) remains handled dynamically.

Add `scripts/login_hinge_emulator.sh` as the operator entry point on the VM. It:

- Aborts if the scheduled `hinge-emulator.service` is currently active; removes
  any stale stopped container and locks; starts the same container/AVD volume
  with the same entrypoint/env; waits for boot/settle and launches Hinge.
- Invokes `python3 -m hinge_auto.relogin` with `ANDROID_SERIAL` set and cleans
  up the emulator/container on every exit path (success, abort, Ctrl-C).

`hinge_auto/relogin.py` uses `ui.AdbDriver` and `login_detect` to implement a
small state machine over the known screens:

1. If Discover is already visible: report “already logged in”, exit 0.
2. `welcome` → tap `Sign in`; `sign_in_options` → tap
   `Sign in with Phone Number`; if the GMS phone-number hint appears, tap
   `Cancel`.
3. `phone_entry` → verify the country control shows Italy +39 (otherwise abort
   with guidance, no digits entered); prompt for digits-only phone number via
   Python `input` (not shell history), type it, tap `Continue`.
4. `sms_code` → prompt for the SMS code with hidden input (`getpass`), type it,
   tap `Verify`.
5. `new_device_notice` → tap `Enter email code`; `email_code` → prompt for the
   email code with hidden input, type it, tap `Next`.
6. `privacy_consent` → ask the operator to confirm before tapping `I accept`.
7. Wait for `discover`; on timeout or an unexpected screen, abort with a clear
   message and an artifact screenshot, without tapping arbitrary controls.

Prompts and codes are never appended to timer logs or written to files. The
helper sends no likes/comments and does not start OpenCode or `hinge_auto`.
`tests/test_relogin.py` drives the state machine with the shared fake driver
and scripted prompt answers, covering happy path, already-logged-in,
unsupported country, unexpected screen, cancellation, and hidden-input/no-log
behavior.

### Why not extend `hinge_auto` preflight or auto-login?

Extending the core live runner would add account-recovery behavior to a tool
whose normal failure contract is already fail-closed, and still could not
complete OTP login without a human. Keeping login recovery in the emulator
orchestration layer preserves the core `discover-outreach` spec and allows
unit-testing the flow without changing Hinge interaction logic. Automatic OTP
retrieval or unattended re-login was rejected as out of scope and incompatible
with the SMS/email verification design.

## Risks / Trade-offs

- **Hinge UI label drift** → exact markers can miss a new login screen; the
  runner then falls back to the existing Discover timeout with a failure
  screenshot (still fail-closed, no likes), and markers/tests are updated from
  the screenshot. `other` screens are never auto-tapped.
- **Secret leakage via ntfy logging or env** → secret lives only in mode-600
  VM-local env file/systemd environment; never passed in argv; notifier logs
  sanitized errors only; logs and README contain no real URL/password.
- **Notification spam or missed notification** → notification is sent once per
  daily `login_required` run until login is restored; ntfy failures do not
  change the exit code or break cleanup. If the endpoint is down the run log
  still records sanitized failure.
- **Login helper collides with scheduled run** → helper aborts while the timer
  service is active and uses the same lock/cleanup patterns; operator runs it
  outside 20:00. Ctrl-C is handled by the trap to remove the container.
- **Phone/SMS codes visible in terminal** → codes use hidden Python input and
  are not logged; terminal/session access on the VM remains trusted-operator
  scope. If the SMS screen shows a masked number, the helper does not log it.
- **Non-Italy account or changed country selection** → helper verifies Italy
  +39 and aborts rather than entering a number under the wrong country.
- **Google/Apple login or automatic OTP** → explicitly out of scope; helper
  aborts clearly on screens it does not know.

## Migration Plan

1. Implement Python modules (`login_detect`, `ntfy`, `relogin`) and shell
   helpers/runner/login helper with unit tests; update `README.md` with the
   fast-failure contract, exit code `3`, secret setup, notification content,
   and operator login steps.
2. Sync changed repo files to `/home/simo/hinge-autoamation` on VM 101; create
   `~/.config/hinge-autoamation/ntfy.env` mode `600` with the real
   `HINGE_NTFY_URL` (value supplied out-of-band, not committed); add the
   `EnvironmentFile=-...` line to the VM user service and daemon-reload.
3. Validate: unit tests pass; `python3 -m hinge_auto.ntfy --stage sms_code`
   delivers a test notification (sanitized logs); normal scheduled/manual
   dry-run still reaches Discover and exits 0; a synthetic classifier run or
   temporarily logged-out test verifies `login_required` exit `3` and cleanup;
   run login helper only if a real logout/re-login is desired.
4. Rollback: remove `EnvironmentFile` line and VM secret file if disabling
   notifications; revert runner/delete new modules/helper. No AVD or Hinge data
   migration is needed; the `hinge_emulator_avd` volume and timer schedule stay
   intact.

## Open Questions

None.
