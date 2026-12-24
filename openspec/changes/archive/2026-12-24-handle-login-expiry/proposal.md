# Proposal

## Why

Hinge can log out a device session at any time (including normal usage, and
more likely on an emulator whose Play Integrity verdicts fail). Today the
scheduled Docker VM runner treats that as generic failure: it waits up to four
minutes for Discover controls that will never appear, writes only a local
screenshot/log that nobody sees, and sends no notification. Recovering also
requires manually starting the emulator and driving the phone/SMS/email login
flow through adb.

## What Changes

- Detect Hinge login/verification/onboarding screens promptly during the
  Dockerized discover wait (instead of waiting out the Discover timeout), log
  `login_required` with the detected stage, save a clearly named screenshot,
  skip running `hinge_auto`, and exit with a distinct non-zero status.
- On `login_required`, send one authenticated notification to the configured
  ntfy endpoint (`ntfy.lainchan.cc`, topic `casa`) with a generic message and
  detected stage only — no phone number, email address, codes, profile data, or
  credentials. Notification failure is logged (without the URL/credentials) and
  does not change the `login_required` exit code.
- Store the authenticated ntfy URL only in a mode-600 VM-local secret
  environment file loaded by systemd/manual runs; never commit it to the repo,
  print it in logs, or pass it on a process command line.
- Add an interactive login helper for the Dockerized emulator/AVD volume that
  reuses the same container, boot/settle, GPS, and cleanup flow, then drives the
  known phone login screens (Sign in → Phone Number → SMS code → new-device
  email code → privacy consent confirmation) with terminal prompts for the
  operator, and stops the emulator after Discover is visible or on abort.
- Document the fast failure, ntfy secret setup, notification format, login
  helper usage, and VM recovery notes in `README.md`.

## Capabilities

### New Capabilities

- `login-recovery`: fast detection of Hinge login/session-expired screens in
  the Dockerized runner, best-effort authenticated ntfy notification, and an
  interactive emulator login helper that restores the persisted session.

### Modified Capabilities

## Impact

- New runner-side UI classification/notification modules or scripts (e.g.
  `hinge_auto/login_detect.py`, `hinge_auto/ntfy.py`) plus shared emulator
  shell helpers used by the scheduled runner and login helper.
- `scripts/run_hinge_emulator.sh`: classify UI dumps for login screens before
  Discover timeout, write `login-required-<timestamp>.png`, exit with distinct
  login-required status, and invoke ntfy notification.
- New `scripts/login_hinge_emulator.sh` and/or `hinge_auto/relogin.py`
  interactive helper, with unit tests using fake adb/terminal input.
- VM deployment state: create `~/.config/hinge-autoamation/ntfy.env` (mode 600)
  containing the authenticated ntfy URL; update `hinge-emulator.service`
  environment loading. No repository secret is added.
- `README.md`: document detection/exit code, ntfy setup and message content,
  login helper workflow, and recovery/rollback notes.
- No changes to Hinge qualification/ranking/opener extraction or like-sending
  behavior during a normal logged-in run.
