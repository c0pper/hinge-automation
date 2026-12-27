#!/usr/bin/env bash
# Build a tiny signed HOME launcher APK for the Hinge emulator image.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK_ROOT="${ANDROID_SDK_ROOT:?ANDROID_SDK_ROOT is required}"
BUILD_TOOLS_VERSION="${BUILD_TOOLS_VERSION:-36.0.0}"
BUILD_TOOLS="${ANDROID_SDK_ROOT}/build-tools/${BUILD_TOOLS_VERSION}"
PLATFORM_DIR="${PLATFORM_DIR:-${SDK_ROOT}/platforms/android-36}"
OUTPUT="${1:-/usr/local/share/hinge-minimal-launcher.apk}"

for tool in aapt2 d8 zipalign apksigner; do
    if [ ! -x "$BUILD_TOOLS/$tool" ]; then
        echo "Error: missing Android build tool: $BUILD_TOOLS/$tool" >&2
        exit 1
    fi
done
if [ ! -f "$PLATFORM_DIR/android.jar" ]; then
    echo "Error: missing Android platform jar: $PLATFORM_DIR/android.jar" >&2
    exit 1
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/hinge-minimal-launcher-XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/classes" "$WORK/dex" "$WORK/gen" "$(dirname "$OUTPUT")"

"$BUILD_TOOLS/aapt2" link \
    -I "$PLATFORM_DIR/android.jar" \
    --manifest "$HERE/AndroidManifest.xml" \
    --min-sdk-version 36 \
    --target-sdk-version 36 \
    -o "$WORK/unsigned.apk"

javac \
    -source 8 \
    -target 8 \
    -bootclasspath "$PLATFORM_DIR/android.jar" \
    -d "$WORK/classes" \
    "$HERE/src/com/hingeauto/minimallauncher/LauncherActivity.java"

"$BUILD_TOOLS/d8" \
    --lib "$PLATFORM_DIR/android.jar" \
    --output "$WORK/dex" \
    "$WORK/classes/com/hingeauto/minimallauncher/LauncherActivity.class"

(
    cd "$WORK/dex"
    zip -q "$WORK/unsigned.apk" classes.dex
)

"$BUILD_TOOLS/zipalign" -f 4 "$WORK/unsigned.apk" "$WORK/aligned.apk"
keytool -genkeypair -keystore "$WORK/launcher.keystore" \
    -storepass android -alias androiddebugkey -keypass android \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
"$BUILD_TOOLS/apksigner" sign \
    --ks "$WORK/launcher.keystore" \
    --ks-pass pass:android \
    --key-pass pass:android \
    --out "$OUTPUT" \
    "$WORK/aligned.apk"
"$BUILD_TOOLS/apksigner" verify "$OUTPUT"
echo "Built $OUTPUT"
