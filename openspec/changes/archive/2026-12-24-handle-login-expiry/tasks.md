# Tasks

## 1. Login-screen classifier and CLI

- [x] 1.1 Implement `hinge_auto/login_detect.py` using `ui.parse_dump` to classify UI dumps as `discover`, `login_required:<stage>` (`welcome`, `sign_in_options`, `phone_entry`, `sms_code`, `new_device_notice`, `email_code`, `privacy_consent`), `anr:<x> <y>`, or `other`; Discover controls take precedence over login markers, and output never includes phone/email values. Add `python3 -m hinge_auto.login_detect` stdin CLI and unit tests in `tests/test_login_detect.py` for every stage, Discover precedence, ANR Wait coordinates, unknown screens, and PII-free output; run `python3 -m unittest tests.test_login_detect` and verify all pass.
- [x] 1.2 Extract the existing inline ANR `Wait` lookup from `scripts/run_hinge_emulator.sh` into the classifier and verify shell syntax with `bash -n` and classifier tests still cover the exact bounds parsing.

## 2. ntfy delivery and secret handling

- [x] 2.1 Implement `hinge_auto/ntfy.py` using standard-library `urllib` to parse `ntfy://user:password@host[:port]/topic`, POST over HTTPS with Basic auth, `Title`/`Priority`/`Tags` headers, sanitized stage/host/no-likes message body, and timeout; add `tests/test_ntfy.py` covering request URL/auth/headers/body, stage allowlisting, missing/invalid URL, HTTP/timeout failures, and that errors/logs never contain the URL or password; run `python3 -m unittest tests.test_ntfy` and verify all pass.
- [x] 2.2 Add safe manual-run `HINGE_NTFY_URL` loading from `~/.config/hinge-autoamation/ntfy.env` (regular file owned by current user; `HINGE_NTFY_URL` environment takes precedence) and verify with a temporary file/env test that the value is used without being echoed or passed in argv.

## 3. Runner fast-login integration and docs

- [x] 3.1 Extract shared container/device lifecycle helpers into `scripts/emulator_lib.sh` (stale locks/container cleanup, container start with volume/entrypoint/keys/devices, dynamic serial discovery, boot wait, settle, GPS/animations/wake/unlock, ANR handling, cleanup) and refactor `scripts/run_hinge_emulator.sh` to source it; verify with `bash -n scripts/emulator_lib.sh scripts/run_hinge_emulator.sh` and a VM `HINGE_MAX_LIKES=0` wrapper run that still exits 0.
- [x] 3.2 Integrate `hinge_auto.login_detect` into the Discover wait: on `login_required:<stage>` log `Login required (stage: <stage>)`, save `artifacts/timer/login-required-<timestamp>.png`, skip OpenCode/`hinge_auto`, invoke `python3 -m hinge_auto.ntfy --stage <stage>` best-effort, and exit `3`; keep ANR Wait handling unchanged and ensure Discover/splash screens still follow the normal path. Verify with classifier unit tests, shell syntax check, and a synthetic/fake-adb or controlled VM check that exit code is `3` and no `hinge_auto` runs.
- [x] 3.3 Update the VM deployment documentation in `README.md` with fast login detection, exit status `3`, login-required screenshot naming, ntfy message contents, `ntfy://` placeholder/secret file setup (`~/.config/hinge-autoamation/ntfy.env`, mode `600`), and `EnvironmentFile` service update; verify no real credential appears via `git grep` for the password/URL.

## 4. Interactive login helper

- [x] 4.1 Implement `hinge_auto/relogin.py` state machine using `ui.AdbDriver` and `login_detect` for already-logged-in, welcome, sign-in options (including GMS hint cancel), Italy +39 phone entry, SMS code, new-device email code, privacy-consent confirmation, unexpected-screen abort, and timeouts with hidden code input and no logging of phone/codes; add `tests/test_relogin.py` covering happy path, already logged in, wrong country, unexpected screen, prompt cancellation, and no sensitive input in output/logs; run `python3 -m unittest tests.test_relogin` and verify all pass.
- [x] 4.2 Add `scripts/login_hinge_emulator.sh` sourcing `scripts/emulator_lib.sh`, refusing while `hinge-emulator.service` is active, booting the same AVD volume/container, running `python3 -m hinge_auto.relogin`, and cleaning up emulator/container on all exit paths; verify with `bash -n`, a VM already-logged-in helper run that reports success and leaves no container/device, and a cleanup check after interrupt.
- [x] 4.3 Document the login helper in `README.md` (VM command, prompts/SMS/email flow, Italy +39 requirement, code privacy, cleanup, when to run it) and verify documented command/flags match the script and unit tests.

## 5. Integration verification on VM 101

- [x] 5.1 Run the full local unit suite `python3 -m unittest discover -s tests` and verify all pass.
- [x] 5.2 Sync the updated files to `/home/simo/hinge-autoamation` on VM 101, create the mode-600 `~/.config/hinge-autoamation/ntfy.env` with the user-supplied URL, update/daemon-reload the systemd unit `EnvironmentFile`, verify `systemctl --user cat hinge-emulator.service` shows the env file path without printing the secret, and confirm `git status` has no credential file.
- [x] 5.3 Send a real test notification with `python3 -m hinge_auto.ntfy --stage sms_code` on the VM and verify the ntfy topic receives a message containing the stage and no personal/credential data; run a VM wrapper dry-run/`--max 0` and verify normal logged-in behavior stays exit 0 with no login notification.
- [x] 5.4 Verify the scheduled timer remains enabled for 20:00 `Europe/Rome`, `Linger=yes`, and failure artifacts/logs are written under `artifacts/timer/` without exposing the ntfy URL or password.

## Workflow follow-up

- Archive the change after review and verification succeed.
