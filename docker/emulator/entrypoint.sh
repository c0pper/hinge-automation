#!/usr/bin/env bash
set -euo pipefail

AVD_NAME="${AVD_NAME:-hinge_pixel}"
AVD_HOME="${ANDROID_AVD_HOME:-/avd}"

mkdir -p "$HOME/.android"

if [ ! -f "$AVD_HOME/$AVD_NAME.ini" ]; then
    echo "AVD '$AVD_NAME' not found in '$AVD_HOME'." >&2
    echo "Seed the volume first (see scripts/seed_emulator_avd.sh)." >&2
    exit 1
fi

exec emulator -avd "$AVD_NAME" \
    -no-window \
    -gpu "${EMULATOR_GPU:-swiftshader_indirect}" \
    -no-audio \
    -no-boot-anim \
    -no-snapshot \
    -no-metrics \
    -accel on \
    -memory "${EMULATOR_MEMORY:-3072}" \
    -cores "${EMULATOR_CORES:-4}"
