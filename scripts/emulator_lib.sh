#!/usr/bin/env bash
# Shared Dockerized emulator/AVD lifecycle helpers for the scheduled runner
# and the interactive login helper.

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
AVD_VOLUME="${HINGE_AVD_VOLUME:-hinge_emulator_avd}"
IMAGE="${HINGE_EMULATOR_IMAGE:-hinge-emulator:latest}"
CONTAINER_NAME="${HINGE_EMULATOR_CONTAINER:-hinge-emulator}"
LOG_DIR="${HINGE_LOG_DIR:-$REPO_DIR/artifacts/timer}"
ADB="${ADB:-$(command -v adb || echo "$HOME/Applications/platform-tools/adb")}"
export PATH="$HOME/.local/bin:$HOME/Applications/platform-tools:$PATH"
SERIAL=""
LOG_FILE="${LOG_FILE:-}"
STAMP="${STAMP:-}"
EXISTING_DEVICES="${EXISTING_DEVICES:-}"

emulator_init_logs() {
    local prefix="${1:-run}"
    mkdir -p "$LOG_DIR"
    if [ -z "$STAMP" ]; then
        STAMP="$(date +%Y%m%d-%H%M%S)"
    fi
    if [ -z "$LOG_FILE" ]; then
        LOG_FILE="$LOG_DIR/$prefix-$STAMP.log"
    fi
    export STAMP LOG_FILE
}

emulator_log() {
    if [ -n "$LOG_FILE" ]; then
        echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG_FILE"
    else
        echo "[$(date +%H:%M:%S)] $*"
    fi
}

emulator_cleanup() {
    if [ -n "${SERIAL:-}" ]; then
        "$ADB" -s "$SERIAL" emu kill >/dev/null 2>&1 || true
        sleep "${HINGE_KILL_WAIT_SEC:-3}"
        SERIAL=""
    fi
    docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
}

emulator_set_traps() {
    trap emulator_cleanup EXIT
    trap 'exit 143' TERM INT
}

emulator_remove_stale() {
    docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
    # Remove stale AVD lock files left by an interrupted emulator run.
    docker run --rm --entrypoint /bin/bash -v "$AVD_VOLUME:/avd" "$IMAGE" \
        -c 'rm -f /avd/*.avd/*.lock' >/dev/null 2>&1 || true
}

emulator_start_container() {
    EXISTING_DEVICES="$("$ADB" devices 2>/dev/null | awk '$2 == "device" {print $1}')"

    local device_args=(--device /dev/kvm)
    local dev
    if [ -d /dev/dri ]; then
        for dev in /dev/dri/card* /dev/dri/renderD*; do
            if [ -e "$dev" ]; then
                device_args+=(--device "$dev")
            fi
        done
    fi

    emulator_log "Starting emulator container from $IMAGE (gpu=${EMULATOR_GPU:-swiftshader_indirect})"
    local start_code
    docker run -d --name "$CONTAINER_NAME" \
        --network host \
        "${device_args[@]}" \
        -e EMULATOR_GPU="${EMULATOR_GPU:-swiftshader_indirect}" \
        -e EMULATOR_MEMORY="${EMULATOR_MEMORY:-3072}" \
        -e EMULATOR_CORES="${EMULATOR_CORES:-4}" \
        -v "$AVD_VOLUME:/avd" \
        -v "$REPO_DIR/docker/emulator/entrypoint.sh:/usr/local/bin/entrypoint.sh:ro" \
        -v "$HOME/.android/adbkey:/root/.android/adbkey:ro" \
        -v "$HOME/.android/adbkey.pub:/root/.android/adbkey.pub:ro" \
        -v "$HOME/.emulator_console_auth_token:/root/.emulator_console_auth_token:ro" \
        "$IMAGE" >>"${LOG_FILE:-/dev/null}" 2>&1
    start_code=$?
    if [ "$start_code" -ne 0 ]; then
        emulator_log "Failed to start emulator container (exit $start_code)"
        return 1
    fi
    return 0
}

emulator_wait_for_device() {
    SERIAL=""
    emulator_log "Waiting for emulator device"
    local _ candidate
    for _ in $(seq 1 60); do
        for candidate in $("$ADB" devices 2>/dev/null | awk '$2 == "device" {print $1}'); do
            case "$candidate" in
                emulator-*)
                    if ! printf '%s\n' "$EXISTING_DEVICES" | grep -qx "$candidate"; then
                        SERIAL="$candidate"
                        break
                    fi
                    ;;
            esac
        done
        if [ -n "$SERIAL" ]; then
            break
        fi
        if ! docker ps -q --filter "name=$CONTAINER_NAME" | grep -q .; then
            emulator_log "Emulator container exited during startup"
            docker logs "$CONTAINER_NAME" 2>&1 | tail -30 >>"${LOG_FILE:-/dev/null}" || true
            return 1
        fi
        sleep 2
    done
    if [ -z "$SERIAL" ]; then
        emulator_log "Emulator device did not appear in adb"
        docker logs "$CONTAINER_NAME" 2>&1 | tail -30 >>"${LOG_FILE:-/dev/null}" || true
        return 1
    fi
    export ANDROID_SERIAL="$SERIAL"
    emulator_log "Emulator device is $SERIAL"
    return 0
}

emulator_wait_for_boot() {
    emulator_log "Waiting for emulator boot"
    local booted=0 boot_started boot_deadline next_progress boot now
    boot_started="$(date +%s)"
    boot_deadline=$((boot_started + ${HINGE_BOOT_TIMEOUT_SEC:-420}))
    next_progress=$((boot_started + 30))
    while [ "$(date +%s)" -lt "$boot_deadline" ]; do
        boot="$("$ADB" -s "$SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')"
        if [ "$boot" = "1" ]; then
            booted=1
            break
        fi
        now="$(date +%s)"
        if [ "$now" -ge "$next_progress" ]; then
            emulator_log "Still booting ($((now - boot_started))s)"
            next_progress=$((now + 30))
        fi
        sleep 2
    done
    if [ "$booted" -ne 1 ]; then
        emulator_log "Emulator did not finish booting"
        docker logs "$CONTAINER_NAME" 2>&1 | tail -30 >>"${LOG_FILE:-/dev/null}" || true
        return 1
    fi
    emulator_log "Emulator booted in $(( $(date +%s) - boot_started ))s"
    emulator_log "Letting Android settle before launching Hinge"
    sleep "${HINGE_SETTLE_AFTER_BOOT:-30}"
    return 0
}

emulator_prepare_device() {
    "$ADB" -s "$SERIAL" emu geo fix 14.2681 40.8518 >/dev/null 2>&1 || emulator_log "Warning: geo fix failed"
    local setting
    for setting in window_animation_scale transition_animation_scale animator_duration_scale; do
        "$ADB" -s "$SERIAL" shell settings put global "$setting" 0 >/dev/null 2>&1 || true
    done
    "$ADB" -s "$SERIAL" shell settings put global stay_on_while_plugged_in 7 >/dev/null 2>&1 || true
    "$ADB" -s "$SERIAL" shell settings put system screen_off_timeout 2147483647 >/dev/null 2>&1 || true
    "$ADB" -s "$SERIAL" shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1 || true
    "$ADB" -s "$SERIAL" shell wm dismiss-keyguard >/dev/null 2>&1 || true
    "$ADB" -s "$SERIAL" logcat -c >/dev/null 2>&1 || true
}

emulator_launch_hinge() {
    local launch_ok=0 _ launch_out
    for _ in $(seq 1 15); do
        launch_out="$("$ADB" -s "$SERIAL" shell am start -n co.hinge.app/.ui.AppActivity 2>&1 || true)"
        printf '%s\n' "$launch_out" >>"${LOG_FILE:-/dev/null}"
        if printf '%s' "$launch_out" | grep -qE 'Starting:|Activity not started'; then
            launch_ok=1
            break
        fi
        sleep 2
    done
    if [ "$launch_ok" -ne 1 ]; then
        emulator_log "Failed to launch Hinge activity"
        return 1
    fi
    return 0
}

emulator_dismiss_anr() {
    local status="$1" wait_xy
    case "$status" in
        anr:*)
            wait_xy="${status#anr:}"
            if [ -n "$wait_xy" ]; then
                emulator_log "Dismissing Android ANR dialog (tapping Wait)"
                "$ADB" -s "$SERIAL" shell input tap $wait_xy >/dev/null 2>&1 || true
                sleep 3
                return 0
            fi
            ;;
    esac
    return 1
}
