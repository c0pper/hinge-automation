#!/usr/bin/env bash
# Back up or restore the persistent Android AVD volume for the Dockerized emulator.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/emulator_lib.sh
source "$REPO_DIR/scripts/emulator_lib.sh"

BACKUP_DIR="${HINGE_AVD_BACKUP_DIR:-$HOME/hinge-emulator-backups}"
AVD_NAME="${AVD_NAME:-hinge_pixel}"

usage() {
    cat <<'EOF'
Usage: scripts/backup_emulator_avd.sh [--backup] [--restore ARCHIVE] [--help]

Back up the configured AVD volume to a timestamped gzip tar archive outside the
volume, or restore an archive into the configured volume.

Environment:
  HINGE_AVD_VOLUME     Docker volume (default: hinge_emulator_avd)
  HINGE_EMULATOR_IMAGE Emulator image (default: hinge-emulator:latest)
  HINGE_AVD_BACKUP_DIR Backup directory (default: ~/hinge-emulator-backups)
  AVD_NAME             AVD name (default: hinge_pixel)

The script refuses to run while hinge-emulator.service is active or the
hinge-emulator container is running. Restore requires the matching .sha256
file next to the archive when present.
EOF
}

mode="backup"
archive=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --backup)
            mode="backup"
            shift
            ;;
        --restore)
            if [ "$#" -lt 2 ] || [ -z "${2:-}" ]; then
                echo "Error: --restore requires an archive path" >&2
                usage >&2
                exit 2
            fi
            mode="restore"
            archive="$2"
            shift 2
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            echo "Error: unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [ "$mode" = "backup" ]; then
    emulator_assert_idle "AVD backup" || exit 1
    mkdir -p "$BACKUP_DIR"
    stamp="$(date +%Y%m%d-%H%M%S)"
    archive_name="${AVD_NAME}-${stamp}.tar.gz"
    archive_path="$BACKUP_DIR/$archive_name"
    host_uid="$(id -u)"
    host_gid="$(id -g)"
    emulator_log "Backing up volume $AVD_VOLUME to $archive_path"
    docker run --rm --entrypoint /bin/bash \
        -v "$AVD_VOLUME:/avd:ro" \
        -v "$BACKUP_DIR:/backup" \
        -e "ARCHIVE_NAME=$archive_name" \
        -e "HOST_UID=$host_uid" \
        -e "HOST_GID=$host_gid" \
        "$IMAGE" -c '
            set -euo pipefail
            tar -C /avd -czf "/backup/$ARCHIVE_NAME" .
            chown "$HOST_UID:$HOST_GID" "/backup/$ARCHIVE_NAME"
        '
    if [ ! -f "$archive_path" ]; then
        echo "Error: backup archive was not created: $archive_path" >&2
        exit 1
    fi
    tar -tzf "$archive_path" >/dev/null
    (cd "$BACKUP_DIR" && sha256sum "$archive_name" > "$archive_name.sha256")
    checksum="$(awk '{print $1}' "$archive_path.sha256")"
    size="$(wc -c < "$archive_path" | tr -d ' ')"
    emulator_log "Backup complete: $archive_path"
    echo "Archive: $archive_path"
    echo "Size: $size bytes"
    echo "SHA256: $checksum"
    echo "Checksum file: $archive_path.sha256"
    echo "Restore command: $0 --restore $archive_path"
    exit 0
fi

if [ ! -f "$archive" ]; then
    echo "Error: archive not found: $archive" >&2
    exit 1
fi
archive_dir="$(cd "$(dirname "$archive")" && pwd)"
archive_name="$(basename "$archive")"
if [ -f "$archive.sha256" ]; then
    (cd "$archive_dir" && sha256sum -c "$archive_name.sha256")
fi
emulator_assert_idle "AVD restore" || exit 1
emulator_log "Restoring $archive into volume $AVD_VOLUME"
docker run --rm --entrypoint /bin/bash \
    -v "$AVD_VOLUME:/avd" \
    -v "$archive_dir:/backup:ro" \
    -e "ARCHIVE_NAME=$archive_name" \
    "$IMAGE" -c '
        set -euo pipefail
        find /avd -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
        tar -C /avd -xzf "/backup/$ARCHIVE_NAME"
    '
emulator_log "Restore complete: $archive"
