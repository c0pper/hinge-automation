#!/usr/bin/env bash
# Start the Dockerized Android emulator, run one Hinge Discover pass, then stop it.
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="${HINGE_CONFIG:-$REPO_DIR/config.json}"
MAX_LIKES="${HINGE_MAX_LIKES:-}"

# shellcheck source=scripts/emulator_lib.sh
source "$REPO_DIR/scripts/emulator_lib.sh"

emulator_init_logs "run"
emulator_set_traps

emulator_remove_stale
emulator_start_container || exit 1
emulator_wait_for_device || exit 1
emulator_wait_for_boot || exit 1
emulator_prepare_device
emulator_launch_hinge || exit 1

emulator_log "Waiting for Hinge Discover"
ready=0
discover_started="$(date +%s)"
discover_deadline=$((discover_started + 240))
next_discover_progress=$((discover_started + 30))
while [ "$(date +%s)" -lt "$discover_deadline" ]; do
    dump_out="$(timeout 25 "$ADB" -s "$SERIAL" shell uiautomator dump /sdcard/ui.xml 2>/dev/null || true)"
    if printf '%s' "$dump_out" | grep -q 'UI hierchary dumped to:'; then
        ui_xml="$(timeout 15 "$ADB" -s "$SERIAL" exec-out cat /sdcard/ui.xml 2>/dev/null || true)"
        classification="$(printf '%s' "$ui_xml" | PYTHONPATH="$REPO_DIR${PYTHONPATH:+:$PYTHONPATH}" python3 -m hinge_auto.login_detect --config "$CONFIG" 2>>"$LOG_FILE" || echo other)"
        case "$classification" in
            discover)
                ready=1
                break
                ;;
            anr:*)
                emulator_dismiss_anr "$classification"
                ;;
            limit_prompt)
                emulator_log "Hinge limit prompt already visible (limit_reached)"
                if ! "$ADB" -s "$SERIAL" exec-out screencap -p > "$LOG_DIR/limit-reached-$STAMP.png" 2>/dev/null; then
                    rm -f "$LOG_DIR/limit-reached-$STAMP.png" >/dev/null 2>&1 || true
                    emulator_log "Warning: failed to save limit-reached screenshot"
                fi
                exit 0
                ;;
            login_required:*)
                stage="${classification#login_required:}"
                emulator_log "Login required (stage: $stage)"
                if ! "$ADB" -s "$SERIAL" exec-out screencap -p > "$LOG_DIR/login-required-$STAMP.png" 2>/dev/null; then
                    rm -f "$LOG_DIR/login-required-$STAMP.png" >/dev/null 2>&1 || true
                    emulator_log "Warning: failed to save login-required screenshot"
                fi
                (
                    cd "$REPO_DIR" || exit 1
                    python3 -m hinge_auto.ntfy --stage "$stage"
                ) >>"$LOG_FILE" 2>&1 || emulator_log "Warning: login-required notification failed"
                exit 3
                ;;
            other)
                ;;
            *)
                ;;
        esac
    fi
    now="$(date +%s)"
    if [ "$now" -ge "$next_discover_progress" ]; then
        emulator_log "Still waiting for Hinge Discover ($((now - discover_started))s)"
        next_discover_progress=$((now + 30))
    fi
    sleep 2
done
if [ "$ready" -ne 1 ]; then
    emulator_log "Hinge Discover screen did not appear (login may have expired or app state changed)"
    "$ADB" -s "$SERIAL" exec-out screencap -p > "$LOG_DIR/failure-$STAMP.png" 2>/dev/null || true
    exit 1
fi
emulator_log "Hinge Discover ready"

OPENCODE_BIN="$(command -v opencode 2>/dev/null || true)"
if [ -z "$OPENCODE_BIN" ] && [ -x "$HOME/.local/bin/opencode" ]; then
    OPENCODE_BIN="$HOME/.local/bin/opencode"
fi
if [ -n "$OPENCODE_BIN" ]; then
    # Hinge model calls are pure text/vision completions with all tools
    # denied. Disable configured MCP servers for this service instance so a
    # slow or unreachable remote MCP server cannot block the first prompt.
    OPENCODE_CONFIG_CONTENT="$(python3 - <<'PY'
import json
from pathlib import Path

try:
    data = json.loads(
        (Path.home() / ".config/opencode/opencode.json").read_text(
            encoding="utf-8"
        )
    )
except Exception:
    data = {}
servers = data.get("mcp", {}).get("servers") if isinstance(data, dict) else {}
disabled = {}
if isinstance(servers, dict):
    for name, config in servers.items():
        if isinstance(config, dict):
            disabled[name] = {**config, "disabled": True}
        elif isinstance(name, str):
            disabled[name] = {"disabled": True}
print(json.dumps({"mcp": {"servers": disabled}}))
PY
)"
    export OPENCODE_CONFIG_CONTENT
    emulator_log "Ensuring OpenCode service is running"
    "$OPENCODE_BIN" service start >>"$LOG_FILE" 2>&1 || true
else
    emulator_log "Warning: opencode CLI not found; model calls may fail"
fi

cd "$REPO_DIR"
if [ "${HINGE_DRY_RUN:-0}" = "1" ]; then
    emulator_log "Running hinge_auto --dry-run (read-only)"
    python3 -m hinge_auto --dry-run --config "$CONFIG" >>"$LOG_FILE" 2>&1
elif [ -n "$MAX_LIKES" ]; then
    emulator_log "Running hinge_auto --max $MAX_LIKES"
    python3 -m hinge_auto --config "$CONFIG" --max "$MAX_LIKES" >>"$LOG_FILE" 2>&1
else
    emulator_log "Running hinge_auto (continue until limit)"
    python3 -m hinge_auto --config "$CONFIG" >>"$LOG_FILE" 2>&1
fi
code=$?
if [ "$code" -ne 0 ]; then
    "$ADB" -s "$SERIAL" exec-out screencap -p > "$LOG_DIR/failure-$STAMP.png" 2>/dev/null || true
fi
emulator_log "hinge_auto exited $code"
exit "$code"
