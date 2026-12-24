#!/usr/bin/env bash
# Sync the local development working tree to the Docker Proxmox VM.
# Previews by default; pass --apply to write changes on the VM.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_HOST="${HINGE_VM_HOST:-simo@192.168.1.4}"
VM_PATH="${HINGE_VM_PATH:-/home/simo/hinge-autoamation}"
APPLY=0

usage() {
    cat <<'EOF'
Usage: scripts/sync_to_vm.sh [--apply] [--dry-run] [--help]

Synchronize the local project working tree to the Docker Proxmox VM.

By default this script runs an rsync preview (--dry-run) and writes nothing.
Pass --apply to copy changes to the VM. It refuses to run while the VM's
hinge-emulator.service is active or the hinge-emulator container is running.

Environment:
  HINGE_VM_HOST   SSH target (default: simo@192.168.1.4)
  HINGE_VM_PATH   Remote repository path (default: /home/simo/hinge-autoamation)

Excluded paths (preserved on the VM): .git/, artifacts/, __pycache__/,
*.py[cod], .agents/, openspec/, .venv/, web/node_modules/, web/dist/
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --apply)
            APPLY=1
            ;;
        --dry-run)
            APPLY=0
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

for tool in ssh rsync; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "Error: required tool '$tool' not found on PATH" >&2
        exit 1
    fi
done

remote_guard='
if command -v systemctl >/dev/null 2>&1 && systemctl --user is-active --quiet hinge-emulator.service 2>/dev/null; then
    echo active-service
    exit 10
fi
if command -v docker >/dev/null 2>&1 && docker ps --format "{{.Names}}" 2>/dev/null | grep -qx "hinge-emulator"; then
    echo active-container
    exit 11
fi
echo idle
'

guard_rc=0
guard_out="$(ssh "$VM_HOST" "$remote_guard")" || guard_rc=$?
if [ "$guard_rc" -ne 0 ]; then
    case "$guard_rc" in
        10)
            echo "Error: refusing to sync while hinge-emulator.service is active on $VM_HOST" >&2
            ;;
        11)
            echo "Error: refusing to sync while the hinge-emulator container is running on $VM_HOST" >&2
            ;;
        *)
            echo "Error: SSH preflight to $VM_HOST failed (exit $guard_rc)" >&2
            ;;
    esac
    if [ -n "$guard_out" ]; then
        echo "$guard_out" >&2
    fi
    exit 1
fi
if [ "$guard_out" != "idle" ]; then
    echo "Error: unexpected remote preflight output from $VM_HOST: $guard_out" >&2
    exit 1
fi

rsync_args=(
    -az
    --delete
    --itemize-changes
    --exclude=.git/
    --exclude=artifacts/
    --exclude=__pycache__/
    --exclude=*.py[cod]
    --exclude=.agents/
    --exclude=openspec/
    --exclude=.venv/
    --exclude=web/node_modules/
    --exclude=web/dist/
)

if [ "$APPLY" -eq 1 ]; then
    echo "Syncing to $VM_HOST:$VM_PATH"
else
    echo "Preview sync to $VM_HOST:$VM_PATH (dry-run; pass --apply to write)"
    rsync_args+=(--dry-run)
fi

rsync_exit=0
rsync "${rsync_args[@]}" "$REPO_DIR/" "$VM_HOST:$VM_PATH/" || rsync_exit=$?
if [ "$rsync_exit" -ne 0 ]; then
    echo "Error: rsync failed (exit $rsync_exit)" >&2
    exit "$rsync_exit"
fi
