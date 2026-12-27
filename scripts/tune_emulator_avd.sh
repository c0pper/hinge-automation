#!/usr/bin/env bash
# Tune the persistent Dockerized Android AVD for a lean Hinge runtime.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/emulator_lib.sh
source "$REPO_DIR/scripts/emulator_lib.sh"

POLICY_FILE="${HINGE_EMULATOR_POLICY_FILE:-$REPO_DIR/scripts/emulator_trim_packages.txt}"
AVD_NAME="${AVD_NAME:-hinge_pixel}"
LAUNCHER_APK_HOST="${HINGE_LAUNCHER_APK:-}"
LAUNCHER_APK_CONTAINER="${HINGE_LAUNCHER_APK_CONTAINER:-/usr/local/share/hinge-minimal-launcher.apk}"
LAUNCHER_PACKAGE="${HINGE_MINIMAL_LAUNCHER_PACKAGE:-com.hingeauto.minimallauncher}"
LAUNCHER_ACTIVITY="${HINGE_MINIMAL_LAUNCHER_ACTIVITY:-$LAUNCHER_PACKAGE/.LauncherActivity}"
LAUNCHER_COMPONENT="$LAUNCHER_ACTIVITY"
PROFILE="aggressive"
STAGE="all"
APPLY=0
EMULATOR_BOOTED=0
LAUNCHER_TMP=""

usage() {
    cat <<'EOF'
Usage: scripts/tune_emulator_avd.sh [--profile PROFILE] [--stage STAGE] [--apply] [--dry-run] [--help]

Profiles: aggressive (540x1200@210, default), fallback (720x1600@280),
          original (1080x2400@420 plus original hardware flags).
Stages:   config (offline config.ini edits), software (boot and apply IME/package
          policy), launcher (install minimal launcher and disable Pixel Launcher),
          all (all stages, default).

Default is a side-effect-free preview. Pass --apply to make changes. The script
refuses to run while hinge-emulator.service is active/activating or while the
hinge-emulator container is running.

Environment:
  HINGE_AVD_VOLUME          Docker volume (default: hinge_emulator_avd)
  HINGE_EMULATOR_IMAGE      Emulator image (default: hinge-emulator:latest)
  HINGE_EMULATOR_POLICY_FILE Package policy file
  HINGE_LAUNCHER_APK        Host path to minimal launcher APK (otherwise copied
                            from the emulator image at /usr/local/share/hinge-minimal-launcher.apk)
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --profile)
            [ "$#" -ge 2 ] || { echo "Error: --profile requires a value" >&2; exit 2; }
            PROFILE="$2"; shift 2 ;;
        --stage)
            [ "$#" -ge 2 ] || { echo "Error: --stage requires a value" >&2; exit 2; }
            STAGE="$2"; shift 2 ;;
        --apply)
            APPLY=1; shift ;;
        --dry-run)
            APPLY=0; shift ;;
        --help|-h)
            usage; exit 0 ;;
        *)
            echo "Error: unknown argument: $1" >&2
            usage >&2
            exit 2 ;;
    esac
done

case "$PROFILE" in
    aggressive|fallback|original) ;;
    *) echo "Error: unsupported profile: $PROFILE" >&2; exit 2 ;;
esac
case "$STAGE" in
    config|software|launcher|all) ;;
    *) echo "Error: unsupported stage: $STAGE" >&2; exit 2 ;;
esac

cleanup_tune() {
    if [ -n "$LAUNCHER_TMP" ]; then
        rm -f "$LAUNCHER_TMP"
        LAUNCHER_TMP=""
    fi
    emulator_cleanup
}

profile_updates() {
    local profile="$1" width height density camera_back audio_input audio_output
    local accelerometer accelerometer_uncal gyroscope gyroscope_uncal orientation
    local light proximity pressure humidity temperature magnetic_uncal magnetic
    case "$profile" in
        aggressive) width=540; height=1200; density=210 ;;
        fallback) width=720; height=1600; density=280 ;;
        original) width=1080; height=2400; density=420 ;;
        *) echo "Error: unsupported profile: $profile" >&2; return 1 ;;
    esac
    if [ "$profile" = "original" ]; then
        camera_back=emulated
        audio_input=yes; audio_output=yes
        accelerometer=yes; accelerometer_uncal=yes
        gyroscope=yes; gyroscope_uncal=yes
        orientation=yes; light=yes; proximity=yes; pressure=yes
        humidity=yes; temperature=yes
        magnetic_uncal=yes; magnetic=yes
    else
        camera_back=none
        audio_input=no; audio_output=no
        accelerometer=no; accelerometer_uncal=no
        gyroscope=no; gyroscope_uncal=no
        orientation=no; light=no; proximity=no; pressure=no
        humidity=no; temperature=no
        magnetic_uncal=no; magnetic=no
    fi
    cat <<VALUES
hw.lcd.width=$width
hw.lcd.height=$height
hw.lcd.density=$density
hw.camera.back=$camera_back
hw.camera.front=none
hw.audioInput=$audio_input
hw.audioOutput=$audio_output
hw.accelerometer=$accelerometer
hw.accelerometer_uncalibrated=$accelerometer_uncal
hw.gyroscope=$gyroscope
hw.sensors.gyroscope_uncalibrated=$gyroscope_uncal
hw.sensors.orientation=$orientation
hw.sensors.light=$light
hw.sensors.proximity=$proximity
hw.sensors.pressure=$pressure
hw.sensors.humidity=$humidity
hw.sensors.temperature=$temperature
hw.sensors.magnetic_field=$magnetic
hw.sensors.magnetic_field_uncalibrated=$magnetic_uncal
hw.gps=yes
hw.gsmModem=yes
hw.sdCard=yes
hw.screen=multi-touch
VALUES
}

policy_section() {
    local section="$1"
    [ -f "$POLICY_FILE" ] || { echo "Error: policy file not found: $POLICY_FILE" >&2; return 1; }
    awk -v wanted="[$section]" '
        /^[[:space:]]*#/ || /^[[:space:]]*$/ { next }
        /^[[:space:]]*\[/ {
            line=$0
            sub(/^[[:space:]]*/, "", line)
            sub(/[[:space:]]*$/, "", line)
            active=(line == wanted)
            next
        }
        active { print $1 }
    ' "$POLICY_FILE"
}

validate_policy() {
    [ -f "$POLICY_FILE" ] || { echo "Error: policy file not found: $POLICY_FILE" >&2; return 1; }
    local dupes
    dupes="$(
        for section in uninstall disable disable_after_launcher protected; do
            policy_section "$section" | sed "s|^|$section |"
        done | awk '{print $2}' | sort | uniq -d
    )"
    if [ -n "$dupes" ]; then
        echo "Error: package appears in multiple policy sections: $(echo "$dupes" | tr '\n' ' ')" >&2
        return 1
    fi
    for section in uninstall disable disable_after_launcher protected; do
        if ! policy_section "$section" | grep . >/dev/null; then
            echo "Error: policy section [$section] is empty" >&2
            return 1
        fi
    done
    return 0
}

preview_plan() {
    echo "Preview only (pass --apply to make changes)"
    if [ "$STAGE" = "config" ] || [ "$STAGE" = "all" ]; then
        echo "Stage: config (profile=$PROFILE)"
        profile_updates "$PROFILE" | while IFS='=' read -r key value; do
            echo "  set $key=$value"
        done
    fi
    if [ "$STAGE" = "software" ] || [ "$STAGE" = "all" ]; then
        echo "Stage: software"
        for section in uninstall disable; do
            echo "  [$section]"
            policy_section "$section" | sed 's/^/    /'
        done
        echo "  ensure default IME $ADB_KEYBOARD_IME, disable Bluetooth/NFC services"
    fi
    if [ "$STAGE" = "launcher" ] || [ "$STAGE" = "all" ]; then
        echo "Stage: launcher"
        echo "  install minimal launcher $LAUNCHER_COMPONENT"
        echo "  verify HOME resolution and HOME key"
        echo "  disable after verification:"
        policy_section disable_after_launcher | sed 's/^/    /'
    fi
}

apply_config_profile() {
    emulator_assert_idle "AVD config tuning" || return 1
    local updates
    updates="$(profile_updates "$PROFILE")"
    emulator_log "Applying config profile '$PROFILE' to volume $AVD_VOLUME"
    docker run --rm --entrypoint /bin/bash \
        -v "$AVD_VOLUME:/avd" \
        -e "AVD_NAME=$AVD_NAME" \
        -e "CONFIG_UPDATES=$updates" \
        "$IMAGE" -c '
            set -euo pipefail
            config="/avd/${AVD_NAME}.avd/config.ini"
            if [ ! -f "$config" ]; then
                echo "Error: AVD config not found: $config" >&2
                exit 1
            fi
            changed=0
            while IFS="=" read -r key value; do
                [ -n "$key" ] || continue
                key_re="${key//./\\.}"
                if grep -qE "^[[:space:]]*${key_re}[[:space:]]*=" "$config"; then
                    current="$(sed -nE "s|^[[:space:]]*${key_re}[[:space:]]*=[[:space:]]*(.*)$|\\1|p" "$config" | head -1 | sed -E "s/[[:space:]]+$//")"
                    if [ "$current" != "$value" ]; then
                        sed -i -E "s|^[[:space:]]*${key_re}[[:space:]]*=[[:space:]]*.*$|${key}=${value}|" "$config"
                        echo "  updated ${key}: ${current} -> ${value}"
                        changed=$((changed + 1))
                    fi
                else
                    printf "%s=%s\n" "$key" "$value" >> "$config"
                    echo "  added ${key}=${value}"
                    changed=$((changed + 1))
                fi
            done <<< "$CONFIG_UPDATES"
            echo "config_changes=$changed"
        '
}

ensure_emulator_booted() {
    if [ "$EMULATOR_BOOTED" -eq 1 ]; then
        return 0
    fi
    trap cleanup_tune EXIT
    trap 'exit 143' TERM INT
    emulator_remove_stale
    emulator_start_container || return 1
    emulator_wait_for_device || return 1
    emulator_wait_for_boot || return 1
    emulator_prepare_device
    EMULATOR_BOOTED=1
}

package_installed_for_user() {
    local pkg="$1"
    "$ADB" -s "$SERIAL" shell pm list packages --user 0 2>/dev/null \
        | tr -d '\r' | grep -Fx "package:$pkg" >/dev/null
}

package_disabled_for_user() {
    local pkg="$1"
    "$ADB" -s "$SERIAL" shell pm list packages -d --user 0 2>/dev/null \
        | tr -d '\r' | grep -Fx "package:$pkg" >/dev/null
}

disable_package() {
    local pkg="$1" out
    if package_disabled_for_user "$pkg"; then
        echo "  already-disabled $pkg"
        return 0
    fi
    if ! package_installed_for_user "$pkg"; then
        echo "  absent $pkg"
        return 0
    fi
    out="$("$ADB" -s "$SERIAL" shell pm disable-user --user 0 "$pkg" 2>&1 || true)"
    if package_disabled_for_user "$pkg" || printf '%s' "$out" | grep -iE 'new state: disabled|already disabled' >/dev/null; then
        echo "  disabled $pkg"
        return 0
    fi
    echo "  FAILED disable $pkg: $out"
    return 1
}

uninstall_or_disable_package() {
    local pkg="$1" out
    if ! package_installed_for_user "$pkg"; then
        echo "  already-uninstalled $pkg"
        return 0
    fi
    if package_disabled_for_user "$pkg"; then
        echo "  already-disabled $pkg"
        return 0
    fi
    out="$("$ADB" -s "$SERIAL" shell pm uninstall --user 0 "$pkg" 2>&1 || true)"
    if ! package_installed_for_user "$pkg"; then
        echo "  uninstalled $pkg"
        return 0
    fi
    out="$("$ADB" -s "$SERIAL" shell pm disable-user --user 0 "$pkg" 2>&1 || true)"
    if package_disabled_for_user "$pkg" || printf '%s' "$out" | grep -iE 'new state: disabled|already disabled' >/dev/null; then
        echo "  disabled-fallback $pkg"
        return 0
    fi
    echo "  FAILED remove $pkg: $out"
    return 1
}

apply_package_policy() {
    validate_policy || return 1
    ensure_emulator_booted || return 1
    if ! emulator_set_default_ime; then
        echo "Error: refusing to disable Gboard without verified ADBKeyboard default" >&2
        return 1
    fi
    emulator_log "Applying package policy from $POLICY_FILE"
    "$ADB" -s "$SERIAL" shell svc bluetooth disable >/dev/null 2>&1 || true
    "$ADB" -s "$SERIAL" shell svc nfc disable >/dev/null 2>&1 || true
    local failures=0 pkg
    echo "Package policy:"
    while IFS= read -r pkg <&3; do
        [ -n "$pkg" ] || continue
        disable_package "$pkg" || failures=$((failures + 1))
    done 3< <(policy_section disable)
    while IFS= read -r pkg <&3; do
        [ -n "$pkg" ] || continue
        uninstall_or_disable_package "$pkg" || failures=$((failures + 1))
    done 3< <(policy_section uninstall)
    if [ "$failures" -ne 0 ]; then
        echo "Package policy completed with $failures failure(s)" >&2
        return 1
    fi
    "$ADB" -s "$SERIAL" shell sync >/dev/null 2>&1 || true
    sleep 1
    echo "Package policy completed successfully"
}

resolve_home_component() {
    "$ADB" -s "$SERIAL" shell cmd package resolve-activity --brief --user 0 \
        -a android.intent.action.MAIN -c android.intent.category.HOME 2>/dev/null \
        | tr -d '\r' | grep -E '^[A-Za-z0-9_.]+/[A-Za-z0-9_.$]+$' | tail -1 || true
}

foreground_activity_line() {
    "$ADB" -s "$SERIAL" shell dumpsys activity activities 2>/dev/null \
        | tr -d '\r' | grep -m1 -E 'ResumedActivity' || true
}

launcher_home_visible() {
    local line
    line="$(foreground_activity_line)"
    printf '%s' "$line" | grep -F "$LAUNCHER_PACKAGE/" >/dev/null
}

restore_home_component() {
    local previous="$1"
    if [ -n "$previous" ]; then
        "$ADB" -s "$SERIAL" shell cmd package set-home-activity --user 0 "$previous" >/dev/null 2>&1 || true
    fi
}

apply_launcher_stage() {
    validate_policy || return 1
    ensure_emulator_booted || return 1
    local apk_path="$LAUNCHER_APK_HOST" out previous_home resolved
    if [ -z "$apk_path" ]; then
        LAUNCHER_TMP="$(mktemp "${TMPDIR:-/tmp}/hinge-launcher-XXXXXX.apk")"
        if ! docker run --rm --entrypoint cat "$IMAGE" "$LAUNCHER_APK_CONTAINER" > "$LAUNCHER_TMP"; then
            echo "Error: could not extract minimal launcher APK from image" >&2
            return 1
        fi
        apk_path="$LAUNCHER_TMP"
    fi
    if [ ! -s "$apk_path" ]; then
        echo "Error: minimal launcher APK not found or empty: $apk_path" >&2
        return 1
    fi
    previous_home="$(resolve_home_component)"
    emulator_log "Installing minimal launcher from $apk_path"
    out="$("$ADB" -s "$SERIAL" install -r "$apk_path" 2>&1 || true)"
    if ! printf '%s' "$out" | grep 'Success' >/dev/null; then
        echo "Error: minimal launcher install failed: $out" >&2
        return 1
    fi
    if ! "$ADB" -s "$SERIAL" shell cmd package set-home-activity --user 0 "$LAUNCHER_COMPONENT" >/dev/null 2>&1; then
        echo "Error: failed to set minimal launcher as HOME activity" >&2
        return 1
    fi
    resolved="$(resolve_home_component)"
    if [ "$resolved" != "$LAUNCHER_COMPONENT" ]; then
        echo "Error: HOME resolved to '$resolved', expected '$LAUNCHER_COMPONENT'" >&2
        restore_home_component "$previous_home"
        return 1
    fi
    "$ADB" -s "$SERIAL" shell input keyevent KEYCODE_HOME >/dev/null 2>&1 || true
    local tries=0
    while [ "$tries" -lt 5 ]; do
        if launcher_home_visible; then
            break
        fi
        sleep 1
        tries=$((tries + 1))
    done
    if ! launcher_home_visible; then
        echo "Error: minimal launcher did not handle HOME key" >&2
        restore_home_component "$previous_home"
        return 1
    fi
    local pkg failures=0
    while IFS= read -r pkg <&3; do
        [ -n "$pkg" ] || continue
        disable_package "$pkg" || failures=$((failures + 1))
    done 3< <(policy_section disable_after_launcher)
    if [ "$failures" -ne 0 ]; then
        echo "Error: failed to disable previous launcher package(s)" >&2
        return 1
    fi
    resolved="$(resolve_home_component)"
    if [ "$resolved" != "$LAUNCHER_COMPONENT" ]; then
        echo "Error: HOME resolution changed to '$resolved' after disabling previous launcher" >&2
        while IFS= read -r pkg <&3; do
            [ -n "$pkg" ] || continue
            "$ADB" -s "$SERIAL" shell pm enable --user 0 "$pkg" >/dev/null 2>&1 || true
        done 3< <(policy_section disable_after_launcher)
        restore_home_component "$previous_home"
        return 1
    fi
    "$ADB" -s "$SERIAL" shell sync >/dev/null 2>&1 || true
    sleep 3
    echo "Launcher stage completed successfully"
}

if [ "$APPLY" -eq 0 ]; then
    validate_policy
    preview_plan
    exit 0
fi

case "$STAGE" in
    config)
        validate_policy
        apply_config_profile
        ;;
    software)
        validate_policy
        apply_package_policy
        ;;
    launcher)
        validate_policy
        apply_launcher_stage
        ;;
    all)
        validate_policy
        apply_config_profile
        apply_package_policy
        apply_launcher_stage
        ;;
esac
