#!/usr/bin/env bash
# Start the Dockerized emulator, run the guided Hinge phone-login helper, and
# always stop the emulator/removes the container afterward (AVD volume stays).
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck source=scripts/emulator_lib.sh
source "$REPO_DIR/scripts/emulator_lib.sh"

emulator_init_logs "login"

if command -v systemctl >/dev/null 2>&1; then
    if systemctl --user is-active --quiet hinge-emulator.service 2>/dev/null; then
        emulator_log "Refusing to run while hinge-emulator.service is active; stop the scheduled service/timer first"
        exit 2
    fi
fi

emulator_set_traps
emulator_remove_stale
emulator_start_container || exit 1
emulator_wait_for_device || exit 1
emulator_wait_for_boot || exit 1
emulator_prepare_device
emulator_launch_hinge || exit 1

emulator_log "Starting guided Hinge login helper"
cd "$REPO_DIR" || exit 1
PYTHONPATH="$REPO_DIR${PYTHONPATH:+:$PYTHONPATH}" python3 -u -m hinge_auto.relogin 2>&1 | tee -a "$LOG_FILE"
code=${PIPESTATUS[0]}
if [ "$code" -eq 0 ]; then
    emulator_log "Guided login helper exited 0"
else
    emulator_log "Guided login helper exited $code"
fi
exit "$code"
