---
name: launch-live-run
description: Launch the Hinge Discover live run on the Docker VM immediately instead of waiting for the 20:00 timer. Use when the user says to launch/start/trigger a live run now, run it on the VM now, or kick off today's run.
---

# Launch a live run now

The production live run lives on the Docker VM (`simo@192.168.1.4`,
`/home/simo/hinge-autoamation`). Only that VM has the armed timer and the
persisted logged-in AVD session; launch there, not locally.

Use the SSH wrapper for every remote command (it supplies password auth via
askpass and never prompts):

```sh
~/.config/opencode/skills/ssh-simo/scripts/ssh-simo.sh '<remote command>'
```

## 1. Check for an existing run

```sh
~/.config/opencode/skills/ssh-simo/scripts/ssh-simo.sh '
systemctl --user is-active hinge-emulator.service
docker ps --filter name=hinge-emulator --format "{{.Names}} {{.Status}}"
ls -t ~/hinge-autoamation/artifacts/timer/run-*.log | head -1
'
```

If `is-active` prints `active` or `activating`, or the `hinge-emulator`
container is running, report that a run is already in progress with its latest
log path and stop. Do not start a second run.

## 2. Start the service

```sh
~/.config/opencode/skills/ssh-simo/scripts/ssh-simo.sh '
systemctl --user start --no-block hinge-emulator.service && sleep 3 &&
systemctl --user is-active hinge-emulator.service &&
systemctl --user show hinge-emulator.service -p ActiveState -p SubState -p ExecMainStartTimestamp &&
ls -t ~/hinge-autoamation/artifacts/timer/run-*.log | head -1
'
```

`--no-block` is required: the unit is `Type=oneshot` and can run for up to 60
minutes, so plain `start` would wait for the whole live run. The service runs
live (real likes/comments), not a dry run, and with no `HINGE_MAX_LIKES` cap by
default, so it continues until Hinge's like/subscription limit.

## 3. Confirm startup

Wait about 60–90 seconds, then check the new log:

```sh
~/.config/opencode/skills/ssh-simo/scripts/ssh-simo.sh '
systemctl --user is-active hinge-emulator.service
log=$(ls -t ~/hinge-autoamation/artifacts/timer/run-*.log | head -1)
echo "$log"; tail -25 "$log"
'
```

Startup is confirmed when the log shows emulator boot/Discover (`Emulator
device is`, `Hinge Discover ready`) or `hinge_auto` running. The run continues
detached after that; report the start time, max likes (`8`), status, and log
path, and do not wait for the whole run to finish. Report the cap as unlimited
unless the service environment explicitly sets `HINGE_MAX_LIKES`.

If the log shows a startup failure (for example `Login required`, `hinge_auto
exited` non-zero, or an adb error), report the log tail and the VM's
`artifacts/timer/` failure screenshot/log; do not retry silently.

## Notes

- The runner pauses configured heavy media/AI containers before booting the emulator and restores the running ones on cleanup to reduce VM memory/swap pressure; `HINGE_PAUSE_CONTAINERS` overrides the list (empty disables it).
- The service runs whatever snapshot is on the VM. If local code changes must
  be live for this run, sync first with the `sync-docker-vm` skill (it refuses
  while the service or container is active).
- The VM's `hinge-emulator.timer` stays armed at 20:00 Europe/Rome; this manual
  launch does not change it.
- Run artifacts: logs in `~/hinge-autoamation/artifacts/timer/run-*.log`,
  audit records in the `~/hinge-autoamation/artifacts/hinge.db` artifact
  database (legacy `artifacts/run-*.jsonl` files are import/backup material).
