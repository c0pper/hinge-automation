from __future__ import annotations

import json
import os
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
RUNNER = REPO_DIR / "scripts" / "run_hinge_emulator.sh"
LOGIN_HELPER = REPO_DIR / "scripts" / "login_hinge_emulator.sh"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def marker_xml(label: str) -> str:
    return (
        "<?xml version='1.0' encoding='UTF-8'?><hierarchy>"
        f'<node text="{label}" content-desc="" bounds="[100,500][900,600]" />'
        "</hierarchy>"
    )


class FakeEmulatorEnvironment:
    """Temporary PATH/state harness with fake docker, adb, sleep, opencode."""

    def __init__(self, tmp: Path, ui_xml: str) -> None:
        self.tmp = tmp
        self.state = tmp / "state"
        self.state.mkdir()
        self.home = tmp / "home"
        self.home.mkdir()
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.log_dir = tmp / "logs"
        (self.state / "ui.xml").write_text(ui_xml, encoding="utf-8")

        write_executable(self.bin / "sleep", "#!/bin/sh\nexit 0\n")
        write_executable(
            self.bin / "docker",
            """#!/usr/bin/env bash
if [ "$1" = "run" ]; then
    for arg in "$@"; do
        if [ "$arg" = "-d" ]; then
            touch "$STATE/started"
            echo container-id
            exit 0
        fi
    done
    exit 0
fi
if [ "$1" = "inspect" ]; then
    container="${!#}"
    if [ -f "$STATE/running_containers" ] && grep -Fxq "$container" "$STATE/running_containers"; then
        echo true
    else
        echo false
    fi
    exit 0
fi
if [ "$1" = "stop" ]; then
    container="${!#}"
    echo "$container" >> "$STATE/docker_stop.log"
    if [ -f "$STATE/failing_stop" ] && grep -Fxq "$container" "$STATE/failing_stop"; then
        exit 1
    fi
    exit 0
fi
if [ "$1" = "start" ]; then
    container="${!#}"
    echo "$container" >> "$STATE/docker_start.log"
    exit 0
fi
if [ "$1" = "ps" ]; then
    if [ -f "$STATE/started" ]; then echo container-id; fi
    exit 0
fi
if [ "$1" = "rm" ]; then
    rm -f "$STATE/started"
    exit 0
fi
exit 0
""",
        )
        write_executable(
            self.bin / "adb",
            r"""#!/usr/bin/env bash
if [ "$1" = "devices" ]; then
    echo "List of devices attached"
    if [ -f "$STATE/started" ]; then printf 'emulator-5554\tdevice\n'; fi
    exit 0
fi
if [ "$1" = "-s" ]; then shift 2; fi
case "$1" in
    shell)
        shift
        cmd="$*"
        case "$cmd" in
            "getprop sys.boot_completed") echo 1 ;;
            "uiautomator dump /sdcard/ui.xml") echo "UI hierchary dumped to: /sdcard/ui.xml" ;;
            "am start -n co.hinge.app/.ui.AppActivity") echo "Starting: Intent { cmp=co.hinge.app/.ui.AppActivity }" ;;
            "input tap "*) echo "$cmd" >> "$STATE/adb.log" ;;
            "ime enable "*) echo "$cmd" >> "$STATE/adb.log" ;;
            "ime set "*) echo "$cmd" >> "$STATE/adb.log"; echo "${cmd#ime set }" > "$STATE/default_ime" ;;
            "wm size") echo "Physical size: 540x1200" ;;
            "wm density") echo "Physical density: 210" ;;
            "settings put global "*) echo "$cmd" >> "$STATE/adb.log" ;;
            "svc "*) echo "$cmd" >> "$STATE/adb.log" ;;
            "am kill-all") echo "$cmd" >> "$STATE/adb.log" ;;
            "sync") echo "shell sync" >> "$STATE/adb.log" ;;
            "settings get secure default_input_method")
                if [ -f "$STATE/default_ime" ]; then cat "$STATE/default_ime"; else echo ""; fi
                ;;
        esac
        if [ "${FAKE_TRIM_FAIL:-0}" = "1" ] && [ "$cmd" = "settings put global wifi_scan_always_enabled 0" ]; then
            echo "trim failed" >&2
            exit 1
        fi
        ;;
    exec-out)
        shift
        case "$1" in
            cat) cat "$STATE/ui.xml" ;;
            screencap) printf '\211PNG\r\n' ;;
        esac
        ;;
    emu)
        if [ "$2" = "kill" ]; then echo "emu kill" >> "$STATE/adb.log"; fi
        ;;
esac
exit 0
""",
        )
        write_executable(
            self.bin / "opencode",
            '#!/usr/bin/env bash\ntouch "$STATE/opencode-called"\n'
            'printf "%s\n" "$OPENCODE_CONFIG_CONTENT" > "$STATE/opencode-config-content"\n'
            'exit 0\n',
        )
        write_executable(
            self.bin / "systemctl",
            """#!/usr/bin/env bash
if [ "$1" = "--user" ] && [ "$2" = "is-active" ]; then
    if [ "${FAKE_SERVICE_ACTIVE:-0}" = "1" ]; then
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
            self.bin / "python3",
            f"""#!/usr/bin/env bash
args=("$@")
for ((i = 0; i < ${{#args[@]}} - 1; i++)); do
    if [ "${{args[$i]}}" = "-m" ] && [ "${{args[$((i + 1))]}}" = "hinge_auto" ]; then
        printf '%s\\n' "$*" >> "$STATE/hinge_auto_called"
        exit 0
    fi
    if [ "${{args[$i]}}" = "-m" ] && [ "${{args[$((i + 1))]}}" = "hinge_auto.relogin" ] && [ "${{FAKE_RELOGIN_WAIT:-0}}" = "1" ]; then
        touch "$STATE/relogin-started"
        trap 'exit 130' INT TERM
        while true; do /bin/sleep 0.2; done
    fi
done
exec {shlex.quote(sys.executable)} "$@"
""",
        )

    def env(self) -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key
            not in (
                "HINGE_NTFY_URL",
                "ADB",
                "ANDROID_SERIAL",
                "HINGE_PAUSE_CONTAINERS",
            )
        }
        env.update(
            {
                "HOME": str(self.home),
                "PATH": f"{self.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
                "STATE": str(self.state),
                "HINGE_LOG_DIR": str(self.log_dir),
                "HINGE_AVD_VOLUME": "test-avd",
                "HINGE_SETTLE_AFTER_BOOT": "0",
                "HINGE_KILL_WAIT_SEC": "0",
                "HINGE_MAX_LIKES": "0",
            }
        )
        return env


class RunnerLoginDetectionTests(unittest.TestCase):
    def test_login_required_exits_3_saves_screenshot_and_skips_hinge_auto(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(
                Path(tmp), marker_xml("What's your phone number?")
            )
            result = subprocess.run(
                [str(RUNNER)],
                cwd=REPO_DIR,
                env=fake.env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode,
                3,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            logs = list(fake.log_dir.glob("run-*.log"))
            self.assertEqual(len(logs), 1)
            log_text = logs[0].read_text(encoding="utf-8")
            self.assertIn("Login required (stage: phone_entry)", log_text)
            screenshots = list(fake.log_dir.glob("login-required-*.png"))
            self.assertEqual(len(screenshots), 1)
            self.assertEqual(screenshots[0].read_bytes(), b"\x89PNG\r\n")
            self.assertFalse((fake.state / "hinge_auto_called").exists())
            self.assertFalse((fake.state / "opencode-called").exists())
            self.assertTrue((fake.state / "adb.log").exists())
            self.assertIn("emu kill", (fake.state / "adb.log").read_text())
            self.assertNotIn("secretpass", log_text)

    def test_limit_prompt_exits_0_cleanly_and_skips_hinge_auto(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(
                Path(tmp), marker_xml("You are out of likes for today")
            )
            result = subprocess.run(
                [str(RUNNER)],
                cwd=REPO_DIR,
                env=fake.env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode,
                0,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            logs = list(fake.log_dir.glob("run-*.log"))
            self.assertEqual(len(logs), 1)
            log_text = logs[0].read_text(encoding="utf-8")
            self.assertIn("limit_reached", log_text)
            screenshots = list(fake.log_dir.glob("limit-reached-*.png"))
            self.assertEqual(len(screenshots), 1)
            self.assertEqual(screenshots[0].read_bytes(), b"\x89PNG\r\n")
            self.assertFalse((fake.state / "hinge_auto_called").exists())
            self.assertFalse((fake.state / "opencode-called").exists())
            self.assertTrue((fake.state / "adb.log").exists())
            self.assertIn("emu kill", (fake.state / "adb.log").read_text())

    def test_discover_flow_runs_hinge_auto_and_exits_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(Path(tmp), marker_xml("Like photo"))
            result = subprocess.run(
                [str(RUNNER)],
                cwd=REPO_DIR,
                env=fake.env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode,
                0,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            logs = list(fake.log_dir.glob("run-*.log"))
            self.assertEqual(len(logs), 1)
            log_text = logs[0].read_text(encoding="utf-8")
            self.assertIn("Hinge Discover ready", log_text)
            self.assertFalse(list(fake.log_dir.glob("login-required-*.png")))
            called = (fake.state / "hinge_auto_called").read_text(encoding="utf-8")
            self.assertIn("-m hinge_auto --config", called)
            self.assertIn("--max 0", called)
            self.assertTrue((fake.state / "opencode-called").exists())
            adb_log = (fake.state / "adb.log").read_text(encoding="utf-8")
            self.assertIn("shell sync", adb_log)
            self.assertLess(adb_log.index("shell sync"), adb_log.index("emu kill"))

    def test_discover_flow_without_max_likes_uses_config_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(
                Path(tmp), marker_xml("Like photo")
            )
            env = fake.env()
            env.pop("HINGE_MAX_LIKES", None)
            result = subprocess.run(
                [str(RUNNER)],
                cwd=REPO_DIR,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode,
                0,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            called = (fake.state / "hinge_auto_called").read_text(
                encoding="utf-8"
            )
            self.assertIn("-m hinge_auto --config", called)
            self.assertNotIn("--max", called)
            log_text = next(fake.log_dir.glob("run-*.log")).read_text(
                encoding="utf-8"
            )
            self.assertIn("Running hinge_auto (continue until limit)", log_text)

    def test_prepare_sets_adb_keyboard_as_default_ime(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(Path(tmp), marker_xml("Like photo"))
            result = subprocess.run(
                [str(RUNNER)],
                cwd=REPO_DIR,
                env=fake.env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode,
                0,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            self.assertEqual(
                (fake.state / "default_ime").read_text(encoding="utf-8").strip(),
                "com.android.adbkeyboard/.AdbIME",
            )
            adb_log = (fake.state / "adb.log").read_text(encoding="utf-8")
            self.assertIn(
                "ime enable com.android.adbkeyboard/.AdbIME", adb_log
            )
            self.assertIn(
                "ime set com.android.adbkeyboard/.AdbIME", adb_log
            )
            logs = list(fake.log_dir.glob("run-*.log"))
            log_text = logs[0].read_text(encoding="utf-8")
            self.assertIn(
                "Default IME: com.android.adbkeyboard/.AdbIME", log_text
            )
            self.assertIn(
                "Display: Physical size: 540x1200 | Physical density: 210",
                log_text,
            )
            self.assertIn("Idle trim: Wi-Fi/BLE background scanning off", log_text)
            adb_log = (fake.state / "adb.log").read_text(encoding="utf-8")
            self.assertIn("settings put global wifi_scan_always_enabled 0", adb_log)
            self.assertIn("settings put global ble_scan_always_enabled 0", adb_log)
            self.assertIn("am kill-all", adb_log)

    def test_idle_trim_failure_warns_without_failing_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(Path(tmp), marker_xml("Like photo"))
            env = fake.env()
            env["FAKE_TRIM_FAIL"] = "1"
            result = subprocess.run(
                [str(RUNNER)],
                cwd=REPO_DIR,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            logs = list(fake.log_dir.glob("run-*.log"))
            log_text = logs[0].read_text(encoding="utf-8")
            self.assertIn("Warning: failed to disable Wi-Fi background scanning", log_text)
            self.assertIn("Idle trim completed with 1 warning(s)", log_text)


class LoginHelperScriptTests(unittest.TestCase):
    def test_already_logged_in_reports_success_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(Path(tmp), marker_xml("Like photo"))
            result = subprocess.run(
                [str(LOGIN_HELPER)],
                cwd=REPO_DIR,
                env=fake.env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode,
                0,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            logs = list(fake.log_dir.glob("login-*.log"))
            self.assertEqual(len(logs), 1)
            log_text = logs[0].read_text(encoding="utf-8")
            self.assertIn("Already logged in", log_text)
            self.assertIn("Guided login helper exited 0", log_text)
            self.assertIn("Idle trim: Wi-Fi/BLE background scanning off", log_text)
            self.assertFalse((fake.state / "started").exists())
            adb_log = (fake.state / "adb.log").read_text(encoding="utf-8")
            self.assertIn("emu kill", adb_log)
            self.assertIn("am kill-all", adb_log)

    def test_refuses_while_scheduled_service_is_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(Path(tmp), marker_xml("Like photo"))
            env = fake.env()
            env["FAKE_SERVICE_ACTIVE"] = "1"
            result = subprocess.run(
                [str(LOGIN_HELPER)],
                cwd=REPO_DIR,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 2)
            logs = list(fake.log_dir.glob("login-*.log"))
            self.assertEqual(len(logs), 1)
            self.assertIn(
                "Refusing to run while hinge-emulator.service is active",
                logs[0].read_text(encoding="utf-8"),
            )
            self.assertFalse((fake.state / "started").exists())
            self.assertFalse((fake.state / "adb.log").exists())

    def test_cleanup_runs_after_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(Path(tmp), marker_xml("Like photo"))
            env = fake.env()
            env["FAKE_RELOGIN_WAIT"] = "1"
            proc = subprocess.Popen(
                [str(LOGIN_HELPER)],
                cwd=REPO_DIR,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            try:
                deadline = time.time() + 10
                while not (fake.state / "relogin-started").exists():
                    if proc.poll() is not None:
                        self.fail("login helper exited before relogin started")
                    if time.time() > deadline:
                        self.fail("relogin did not start in time")
                    time.sleep(0.05)
                os.killpg(proc.pid, signal.SIGINT)
                proc.communicate(timeout=10)
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((fake.state / "started").exists())
            adb_log = fake.state / "adb.log"
            self.assertTrue(adb_log.exists())
            self.assertIn("emu kill", adb_log.read_text(encoding="utf-8"))

    def test_runner_disables_configured_mcp_servers_for_opencode(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(Path(tmp), marker_xml("Like photo"))
            cfg = fake.home / ".config" / "opencode"
            cfg.mkdir(parents=True)
            (cfg / "opencode.json").write_text(
                json.dumps(
                    {
                        "mcp": {
                            "servers": {
                                "ha-mcp": {
                                    "type": "remote",
                                    "url": "http://example.invalid/mcp",
                                },
                                "other": {"type": "local", "command": ["x"]},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [str(RUNNER)],
                cwd=REPO_DIR,
                env=fake.env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            content = json.loads(
                (fake.state / "opencode-config-content").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(
                content,
                {
                    "mcp": {
                        "servers": {
                            "ha-mcp": {
                                "type": "remote",
                                "url": "http://example.invalid/mcp",
                                "disabled": True,
                            },
                            "other": {
                                "type": "local",
                                "command": ["x"],
                                "disabled": True,
                            },
                        }
                    }
                },
            )

    def test_runner_pauses_and_restores_running_heavy_containers(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeEmulatorEnvironment(Path(tmp), marker_xml("Like photo"))
            (fake.state / "running_containers").write_text(
                "immich_server\nimmich_postgres\nnextcloud-aio-nextcloud\n"
                "hinge-stats-dashboard\n",
                encoding="utf-8",
            )
            (fake.state / "failing_stop").write_text(
                "immich_postgres\n", encoding="utf-8"
            )
            env = fake.env()
            env["HINGE_PAUSE_CONTAINERS"] = (
                "immich_server immich_postgres nextcloud-aio-nextcloud "
                "absent-container"
            )
            result = subprocess.run(
                [str(RUNNER)],
                cwd=REPO_DIR,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertEqual(
                (fake.state / "docker_stop.log").read_text(
                    encoding="utf-8"
                ).splitlines(),
                ["immich_server", "immich_postgres", "nextcloud-aio-nextcloud"],
            )
            self.assertEqual(
                (fake.state / "docker_start.log").read_text(
                    encoding="utf-8"
                ).splitlines(),
                ["immich_server", "nextcloud-aio-nextcloud"],
            )
            logs = list(fake.log_dir.glob("run-*.log"))
            log_text = logs[0].read_text(encoding="utf-8")
            self.assertIn("Paused heavy container: immich_server", log_text)
            self.assertIn(
                "Warning: failed to pause container: immich_postgres", log_text
            )
            self.assertIn("Restored paused container: immich_server", log_text)
            self.assertIn(
                "Pause skipped (not running): absent-container", log_text
            )


if __name__ == "__main__":
    unittest.main()
