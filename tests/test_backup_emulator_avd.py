from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
BACKUP = REPO_DIR / "scripts" / "backup_emulator_avd.sh"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class BackupEnvironment:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.state = tmp / "state"
        self.state.mkdir()
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.avd = tmp / "avd"
        (self.avd / "hinge_pixel.avd").mkdir(parents=True)
        (self.avd / "hinge_pixel.avd" / "config.ini").write_text(
            "hw.lcd.width=1080\n", encoding="utf-8"
        )
        (self.avd / "hinge_pixel.ini").write_text("path=/avd\n", encoding="utf-8")
        self.backups = tmp / "backups"
        self.backups.mkdir()

        write_executable(
            self.bin / "systemctl",
            """#!/usr/bin/env bash
if [ "$1" = "--user" ] && [ "$2" = "show" ]; then
    echo "${FAKE_SERVICE_STATE:-inactive}"
    exit 0
fi
if [ "$1" = "--user" ] && [ "$2" = "is-active" ]; then
    if [ "${FAKE_SERVICE_STATE:-inactive}" = "active" ]; then
        echo active
        exit 0
    fi
    echo inactive
    exit 3
fi
exit 0
""",
        )
        write_executable(
            self.bin / "docker",
            r"""#!/usr/bin/env bash
echo "$*" >> "$STATE/docker.log"
if [ "$1" = "ps" ]; then
    if [ "${FAKE_CONTAINER_RUNNING:-0}" = "1" ]; then
        echo hinge-emulator
    fi
    exit 0
fi
if [ "$1" != "run" ]; then
    exit 0
fi
shift
declare -A mounts
envargs=()
while [ "$#" -gt 0 ]; do
    case "$1" in
        --rm) shift ;;
        --entrypoint) shift 2 ;;
        -v)
            spec="$2"; shift 2
            host="${spec%%:*}"
            rest="${spec#*:}"
            container="${rest%%:*}"
            mounts["$container"]="$host"
            ;;
        -e)
            envargs+=("$2"); shift 2
            ;;
        *) break ;;
    esac
done
image="$1"; shift
if [ "$1" = "-c" ]; then
    script="$2"
    for container in /avd /backup; do
        if [ -n "${mounts[$container]:-}" ]; then
            script="${script//$container/${mounts[$container]}}"
        fi
    done
    for kv in "${envargs[@]}"; do
        export "$kv"
    done
    exec bash -c "$script"
fi
exit 0
""",
        )

    def env(self, **overrides: str) -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key
            not in (
                "HINGE_AVD_VOLUME",
                "HINGE_EMULATOR_IMAGE",
                "HINGE_AVD_BACKUP_DIR",
                "HINGE_EMULATOR_SERVICE",
                "FAKE_SERVICE_STATE",
                "FAKE_CONTAINER_RUNNING",
            )
        }
        env.update(
            {
                "HOME": str(self.tmp / "home"),
                "PATH": f"{self.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
                "STATE": str(self.state),
                "HINGE_AVD_VOLUME": str(self.avd),
                "HINGE_EMULATOR_IMAGE": "fake-emulator:latest",
                "HINGE_AVD_BACKUP_DIR": str(self.backups),
            }
        )
        env.update(overrides)
        return env


class BackupEmulatorAvdTests(unittest.TestCase):
    def run_script(self, fake: BackupEnvironment, *args: str, **env: str):
        return subprocess.run(
            [str(BACKUP), *args],
            cwd=REPO_DIR,
            env=fake.env(**env),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_backup_creates_timestamped_archive_checksum_and_restore_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = BackupEnvironment(Path(tmp))
            result = self.run_script(fake)
            self.assertEqual(result.returncode, 0, result.stderr)
            archives = list(fake.backups.glob("hinge_pixel-*.tar.gz"))
            self.assertEqual(len(archives), 1)
            archive = archives[0]
            checksum = archive.with_name(archive.name + ".sha256")
            self.assertTrue(checksum.exists())
            listing = subprocess.run(
                ["tar", "-tzf", str(archive)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("hinge_pixel.avd/config.ini", listing.stdout)
            self.assertIn("Archive:", result.stdout)
            self.assertIn("SHA256:", result.stdout)
            self.assertIn(
                f"Restore command: {BACKUP} --restore {archive}", result.stdout
            )

    def test_backup_refuses_active_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = BackupEnvironment(Path(tmp))
            result = self.run_script(fake, FAKE_SERVICE_STATE="activating")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Refusing AVD backup", result.stdout + result.stderr)
            self.assertEqual(list(fake.backups.glob("*.tar.gz")), [])
            self.assertFalse((fake.state / "docker.log").exists())

    def test_backup_refuses_running_container(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = BackupEnvironment(Path(tmp))
            result = self.run_script(fake, FAKE_CONTAINER_RUNNING="1")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Refusing AVD backup", result.stdout + result.stderr)
            self.assertEqual(list(fake.backups.glob("*.tar.gz")), [])

    def test_restore_replaces_volume_contents_from_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = BackupEnvironment(Path(tmp))
            backup = self.run_script(fake)
            self.assertEqual(backup.returncode, 0, backup.stderr)
            archive = next(fake.backups.glob("hinge_pixel-*.tar.gz"))
            config = fake.avd / "hinge_pixel.avd" / "config.ini"
            config.write_text("tampered\n", encoding="utf-8")
            (fake.avd / "stale.txt").write_text("remove me\n", encoding="utf-8")
            result = self.run_script(fake, "--restore", str(archive))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(config.read_text(encoding="utf-8"), "hw.lcd.width=1080\n")
            self.assertFalse((fake.avd / "stale.txt").exists())

    def test_restore_refuses_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = BackupEnvironment(Path(tmp))
            result = self.run_script(fake)
            self.assertEqual(result.returncode, 0, result.stderr)
            archive = next(fake.backups.glob("hinge_pixel-*.tar.gz"))
            checksum = archive.with_name(archive.name + ".sha256")
            checksum.write_text("0" * 64 + f"  {archive.name}\n", encoding="utf-8")
            restore = self.run_script(fake, "--restore", str(archive))
            self.assertNotEqual(restore.returncode, 0)
            self.assertIn("FAILED", restore.stdout + restore.stderr)


if __name__ == "__main__":
    unittest.main()
