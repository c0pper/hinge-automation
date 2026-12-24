#!/usr/bin/env bash
# Seed the Docker AVD volume from an existing local AVD (preserves Hinge login).
set -euo pipefail

SOURCE_AVD="${1:-$HOME/.android/avd/hinge_pixel.avd}"
AVD_NAME="${AVD_NAME:-hinge_pixel}"
VOLUME="${HINGE_AVD_VOLUME:-hinge_emulator_avd}"
IMAGE="${HINGE_EMULATOR_IMAGE:-hinge-emulator:latest}"

if [ ! -d "$SOURCE_AVD" ]; then
    echo "source AVD not found: $SOURCE_AVD" >&2
    exit 1
fi

docker volume inspect "$VOLUME" >/dev/null 2>&1 || docker volume create "$VOLUME" >/dev/null

# Make sure the destination layout matches the container's /avd mount.
docker run --rm --entrypoint /bin/bash \
    -e AVD_NAME="$AVD_NAME" \
    -v "$VOLUME:/avd" \
    -v "$SOURCE_AVD:/seed:ro" \
    "$IMAGE" -c '
        set -euo pipefail
        rm -rf "/avd/$AVD_NAME.avd"
        mkdir -p "/avd/$AVD_NAME.avd"
        cp -a /seed/. "/avd/$AVD_NAME.avd/"
        cat > "/avd/$AVD_NAME.ini" <<EOF
avd.ini.encoding=UTF-8
path=/avd/$AVD_NAME.avd
path.rel=avd/$AVD_NAME.avd
target=android-36
EOF
    '

echo "Seeded volume '$VOLUME' with '$SOURCE_AVD' as AVD '$AVD_NAME'."
