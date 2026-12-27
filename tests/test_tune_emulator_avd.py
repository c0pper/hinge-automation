from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
TUNE = REPO_DIR / "scripts" / "tune_emulator_avd.sh"
POLICY = REPO_DIR / "scripts" / "emulator_trim_packages.txt"

LAUNCHER_COMPONENT = "com.hingeauto.minimallauncher/.LauncherActivity"
LAUNCHER_PACKAGE = "com.hingeauto.minimallauncher"
PIXEL_COMPONENT = (
    "com.google.android.apps.nexuslauncher/.NexusLauncherActivity"
)


def parse_policy(path: Path = POLICY) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    active = ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            active = line[1:-1]
            sections.setdefault(active, [])
            continue
        if active:
            sections[active].append(line.split()[0])
    return sections


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class TuneEnvironment:
    def __init__(self, tmp: Path, *, installed: list[str] | None = None) -> None:
        self.tmp = tmp
        self.state = tmp / "state"
        self.state.mkdir()
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.avd = tmp / "avd"
        avd_dir = self.avd / "hinge_pixel.avd"
        avd_dir.mkdir(parents=True)
        self.config = avd_dir / "config.ini"
        self.config.write_text(
            "\n".join(
                [
                    "PlayStore.enabled = yes",
                    "hw.lcd.width=1080",
                    "hw.lcd.height=2400",
                    "hw.lcd.density=420",
                    "hw.camera.back=emulated",
                    "hw.camera.front=none",
                    "hw.audioInput=yes",
                    "hw.audioOutput=yes",
                    "hw.accelerometer=yes",
                    "hw.accelerometer_uncalibrated=yes",
                    "hw.gyroscope=yes",
                    "hw.sensors.gyroscope_uncalibrated=yes",
                    "hw.sensors.orientation=yes",
                    "hw.sensors.light=yes",
                    "hw.sensors.proximity=yes",
                    "hw.sensors.pressure=yes",
                    "hw.sensors.humidity=yes",
                    "hw.sensors.temperature=yes",
                    "hw.sensors.magnetic_field=yes",
                    "hw.sensors.magnetic_field_uncalibrated=yes",
                    "hw.gps=yes",
                    "hw.gsmModem=yes",
                    "hw.sdCard=yes",
                    "hw.screen=multi-touch",
                    "hw.ramSize = 3072M",
                    "hw.cpu.ncore=4",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        self.launcher_apk = tmp / "minimal-launcher.apk"
        self.launcher_apk.write_bytes(b"PK-fake-apk")

        if installed is None:
            policy = parse_policy()
            installed = sorted(
                set(policy["uninstall"] + policy["disable"] + policy["disable_after_launcher"])
                | {
                    "com.google.android.gms",
                    "com.google.android.gsf",
                    "com.android.vending",
                    "co.hinge.app",
                    "com.android.adbkeyboard",
                }
            )
        self.write_list("installed_packages", installed)
        self.write_list("disabled_packages", [])
        self.write_list("uninstall_fail", [])
        (self.state / "ime").write_text(
            "com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME\n"
        )
        (self.state / "home_component").write_text(PIXEL_COMPONENT + "\n")
        (self.state / "display_size").write_text("Physical size: 1080x2400\n")
        (self.state / "display_density").write_text("Physical density: 420\n")

        write_executable(
            self.bin / "sleep",
            "#!/bin/sh\nexit 0\n",
        )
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
    if [ "${FAKE_CONTAINER_RUNNING:-0}" = "1" ] || [ -f "$STATE/started" ]; then
        echo hinge-emulator
    fi
    exit 0
fi
if [ "$1" = "rm" ]; then
    rm -f "$STATE/started"
    exit 0
fi
if [ "$1" = "logs" ]; then
    exit 0
fi
if [ "$1" != "run" ]; then
    exit 0
fi
shift
for arg in "$@"; do
    if [ "$arg" = "-d" ]; then
        touch "$STATE/started"
        echo container-id
        exit 0
    fi
done
declare -A mounts
envargs=()
entrypoint=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --rm) shift ;;
        --entrypoint)
            entrypoint="$2"; shift 2 ;;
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
if [ "$entrypoint" = "cat" ]; then
    if [ -n "${FAKE_LAUNCHER_APK_HOST:-}" ] && [ -f "$FAKE_LAUNCHER_APK_HOST" ]; then
        cat "$FAKE_LAUNCHER_APK_HOST"
        exit 0
    fi
    exit 1
fi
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
        write_executable(
            self.bin / "adb",
            r"""#!/usr/bin/env bash
echo "$*" >> "$STATE/adb.log"
if [ "$1" = "devices" ]; then
    echo "List of devices attached"
    if [ -f "$STATE/started" ]; then printf 'emulator-5554\tdevice\n'; fi
    exit 0
fi
if [ "$1" = "-s" ]; then shift 2; fi
if [ "$1" = "emu" ]; then
    if [ "${2:-}" = "kill" ]; then rm -f "$STATE/started"; fi
    exit 0
fi
if [ "$1" = "install" ]; then
    if [ "${FAKE_INSTALL_FAIL:-0}" = "1" ]; then
        echo "Failure [INSTALL_FAILED_INVALID_APK]"
        exit 1
    fi
    if ! grep -Fxq "com.hingeauto.minimallauncher" "$STATE/installed_packages"; then
        echo "com.hingeauto.minimallauncher" >> "$STATE/installed_packages"
    fi
    echo "Success"
    exit 0
fi
if [ "$1" = "exec-out" ]; then
    exit 0
fi
if [ "$1" = "logcat" ]; then
    exit 0
fi
if [ "$1" != "shell" ]; then
    exit 0
fi
shift
cmd="$*"
case "$cmd" in
    "getprop sys.boot_completed") echo 1 ;;
    "settings get secure default_input_method") cat "$STATE/ime" ;;
    "ime enable "*|"ime set "*)
        if [[ "$cmd" == "ime set "* ]]; then
            echo "${cmd#ime set }" > "$STATE/ime"
        fi
        ;;
    "ime set "*|"settings put "*|"svc "*|"am kill-all"|"input keyevent KEYCODE_WAKEUP"|"wm dismiss-keyguard")
        ;;
    "input keyevent KEYCODE_HOME") ;;
    "wm size") cat "$STATE/display_size" 2>/dev/null || echo "Physical size: 1080x2400" ;;
    "wm density") cat "$STATE/display_density" 2>/dev/null || echo "Physical density: 420" ;;
    "pm list packages --user 0")
        if [ -f "$STATE/installed_packages" ]; then
            sed 's/^/package:/' "$STATE/installed_packages"
        fi
        ;;
    "pm list packages -d --user 0")
        if [ -f "$STATE/disabled_packages" ]; then
            sed 's/^/package:/' "$STATE/disabled_packages"
        fi
        ;;
    "pm uninstall --user 0 "*)
        pkg="${cmd#pm uninstall --user 0 }"
        if grep -Fxq "$pkg" "$STATE/uninstall_fail"; then
            echo "Failure [DELETE_FAILED_INTERNAL_ERROR]"
        elif grep -Fxq "$pkg" "$STATE/installed_packages"; then
            grep -Fxv "$pkg" "$STATE/installed_packages" > "$STATE/installed_packages.tmp" || true
            mv "$STATE/installed_packages.tmp" "$STATE/installed_packages"
            echo "Success"
        else
            echo "Failure [not installed for 0]"
        fi
        ;;
    "pm disable-user --user 0 "*)
        pkg="${cmd#pm disable-user --user 0 }"
        if grep -Fxq "$pkg" "$STATE/installed_packages"; then
            if ! grep -Fxq "$pkg" "$STATE/disabled_packages"; then
                echo "$pkg" >> "$STATE/disabled_packages"
            fi
            echo "Package $pkg new state: disabled"
        else
            echo "Error: Unknown package: $pkg"
            exit 1
        fi
        ;;
    "pm enable --user 0 "*)
        pkg="${cmd#pm enable --user 0 }"
        grep -Fxv "$pkg" "$STATE/disabled_packages" > "$STATE/disabled_packages.tmp" || true
        mv "$STATE/disabled_packages.tmp" "$STATE/disabled_packages"
        echo "Package $pkg new state: enabled"
        ;;
    "cmd package set-home-activity --user 0 "*)
        comp="${cmd#cmd package set-home-activity --user 0 }"
        if [ "${FAKE_SET_HOME_NOOP:-0}" != "1" ] && [ "${FAKE_SET_HOME_FAIL:-0}" != "1" ]; then
            echo "$comp" > "$STATE/home_component"
        fi
        if [ "${FAKE_SET_HOME_FAIL:-0}" = "1" ]; then exit 1; fi
        ;;
    "cmd package resolve-activity --brief --user 0 -a android.intent.action.MAIN -c android.intent.category.HOME")
        cat "$STATE/home_component"
        ;;
    "dumpsys activity activities")
        comp="$(cat "$STATE/home_component")"
        if [ "${FAKE_FOREGROUND_COMPONENT:-}" != "" ]; then
            comp="$FAKE_FOREGROUND_COMPONENT"
        fi
        echo "ResumedActivity: ActivityRecord{abcd u0 $comp t1}"
        ;;
    "pm list packages"*)
        ;;
    *)
        ;;
esac
exit 0
""",
        )

    def write_list(self, name: str, values: list[str]) -> None:
        (self.state / name).write_text(
            "".join(value + "\n" for value in values), encoding="utf-8"
        )

    def read_list(self, name: str) -> list[str]:
        path = self.state / name
        if not path.exists():
            return []
        return [line for line in path.read_text(encoding="utf-8").splitlines() if line]

    def env(self, **overrides: str) -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key
            not in (
                "HINGE_AVD_VOLUME",
                "HINGE_EMULATOR_IMAGE",
                "HINGE_EMULATOR_POLICY_FILE",
                "HINGE_LAUNCHER_APK",
                "HINGE_LAUNCHER_APK_CONTAINER",
                "HINGE_MINIMAL_LAUNCHER_PACKAGE",
                "HINGE_MINIMAL_LAUNCHER_ACTIVITY",
                "FAKE_SERVICE_STATE",
                "FAKE_CONTAINER_RUNNING",
                "FAKE_INSTALL_FAIL",
                "FAKE_SET_HOME_NOOP",
                "FAKE_SET_HOME_FAIL",
                "FAKE_FOREGROUND_COMPONENT",
                "FAKE_LAUNCHER_APK_HOST",
                "HINGE_SETTLE_AFTER_BOOT",
                "HINGE_KILL_WAIT_SEC",
            )
        }
        env.update(
            {
                "HOME": str(self.tmp / "home"),
                "PATH": f"{self.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
                "STATE": str(self.state),
                "HINGE_AVD_VOLUME": str(self.avd),
                "HINGE_EMULATOR_IMAGE": "fake-emulator:latest",
                "HINGE_LAUNCHER_APK": str(self.launcher_apk),
                "HINGE_SETTLE_AFTER_BOOT": "0",
                "HINGE_KILL_WAIT_SEC": "0",
            }
        )
        env.update(overrides)
        return env


class TuneConfigTests(unittest.TestCase):
    def run_tune(self, fake: TuneEnvironment, *args: str, **env: str):
        return subprocess.run(
            [str(TUNE), *args],
            cwd=REPO_DIR,
            env=fake.env(**env),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_policy_sections_are_disjoint_and_cover_spec_candidates(self):
        sections = parse_policy()
        all_packages: list[str] = []
        for section in (
            "uninstall",
            "disable",
            "disable_after_launcher",
            "protected",
        ):
            self.assertTrue(sections[section], section)
            all_packages.extend(sections[section])
        self.assertEqual(
            len(all_packages), len(set(all_packages)),
            msg="package appears in more than one policy section",
        )
        required_uninstall = {
            "com.google.android.googlequicksearchbox",
            "com.google.android.apps.wellbeing",
            "com.google.android.apps.photos",
            "com.google.android.youtube",
            "com.google.android.youtube.music",
            "com.google.android.gm",
            "com.google.android.apps.maps",
            "com.google.android.apps.docs",
            "com.google.android.calendar",
            "com.google.android.contacts",
            "com.google.android.dialer",
            "com.google.android.apps.messaging",
            "com.google.android.apps.safetyhub",
            "com.google.android.projection.gearhead",
            "com.google.android.marvin.talkback",
            "com.google.android.accessibility.switchaccess",
            "com.google.android.apps.accessibility.voiceaccess",
            "com.android.chrome",
            "com.android.camera2",
            "com.android.printspooler",
            "com.android.bips",
            "com.google.android.printservice.recommendation",
            "com.android.egg",
            "com.android.traceur",
            "com.android.dreams.basic",
            "com.google.android.feedback",
        }
        self.assertTrue(required_uninstall.issubset(set(sections["uninstall"])))
        self.assertIn("com.google.android.inputmethod.latin", sections["disable"])
        for fallback in (
            "com.google.android.partnersetup",
            "com.google.android.tts",
            "com.google.android.apps.restore",
            "com.google.android.onetimeinitializer",
        ):
            self.assertIn(fallback, sections["disable"])
        self.assertIn("com.google.android.apps.nexuslauncher", sections["disable_after_launcher"])
        protected = set(sections["protected"])
        for core in (
            "co.hinge.app",
            "com.android.adbkeyboard",
            "com.google.android.gms",
            "com.google.android.gsf",
            "com.android.vending",
            "gr.nikolasspyr.integritycheck",
            "com.google.android.webview",
            "com.google.android.networkstack",
            "com.android.permissioncontroller",
            "com.android.phone",
            "com.android.systemui",
        ):
            self.assertIn(core, protected)

    def test_config_preview_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            before = fake.config.read_text(encoding="utf-8")
            result = self.run_tune(
                fake, "--profile", "aggressive", "--stage", "config"
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Preview only", result.stdout)
            self.assertIn("set hw.lcd.width=540", result.stdout)
            self.assertIn("set hw.lcd.height=1200", result.stdout)
            self.assertIn("set hw.lcd.density=210", result.stdout)
            self.assertEqual(fake.config.read_text(encoding="utf-8"), before)
            self.assertFalse((fake.state / "docker.log").exists())

    def test_config_apply_aggressive_is_idempotent_and_preserves_floor(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            result = self.run_tune(
                fake, "--profile", "aggressive", "--stage", "config", "--apply"
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            content = fake.config.read_text(encoding="utf-8")
            for line in (
                "hw.lcd.width=540",
                "hw.lcd.height=1200",
                "hw.lcd.density=210",
                "hw.camera.back=none",
                "hw.camera.front=none",
                "hw.audioInput=no",
                "hw.audioOutput=no",
                "hw.accelerometer=no",
                "hw.accelerometer_uncalibrated=no",
                "hw.gyroscope=no",
                "hw.sensors.gyroscope_uncalibrated=no",
                "hw.sensors.orientation=no",
                "hw.sensors.light=no",
                "hw.sensors.proximity=no",
                "hw.sensors.pressure=no",
                "hw.sensors.humidity=no",
                "hw.sensors.temperature=no",
                "hw.sensors.magnetic_field=no",
                "hw.sensors.magnetic_field_uncalibrated=no",
                "hw.gps=yes",
                "hw.gsmModem=yes",
                "hw.sdCard=yes",
                "hw.screen=multi-touch",
            ):
                self.assertIn(line, content)
            self.assertIn("hw.ramSize = 3072M", content)
            self.assertIn("hw.cpu.ncore=4", content)
            self.assertIn("config_changes=18", result.stdout)
            before_second = fake.config.read_text(encoding="utf-8")
            again = self.run_tune(
                fake, "--profile", "aggressive", "--stage", "config", "--apply"
            )
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertIn("config_changes=0", again.stdout)
            self.assertEqual(fake.config.read_text(encoding="utf-8"), before_second)

    def test_config_profiles_fallback_and_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            fallback = self.run_tune(
                fake, "--profile", "fallback", "--stage", "config", "--apply"
            )
            self.assertEqual(fallback.returncode, 0, fallback.stderr)
            content = fake.config.read_text(encoding="utf-8")
            self.assertIn("hw.lcd.width=720", content)
            self.assertIn("hw.lcd.height=1600", content)
            self.assertIn("hw.lcd.density=280", content)
            original = self.run_tune(
                fake, "--profile", "original", "--stage", "config", "--apply"
            )
            self.assertEqual(original.returncode, 0, original.stderr)
            content = fake.config.read_text(encoding="utf-8")
            for line in (
                "hw.lcd.width=1080",
                "hw.lcd.height=2400",
                "hw.lcd.density=420",
                "hw.camera.back=emulated",
                "hw.audioInput=yes",
                "hw.audioOutput=yes",
                "hw.accelerometer=yes",
                "hw.sensors.light=yes",
                "hw.gps=yes",
                "hw.gsmModem=yes",
                "hw.sdCard=yes",
            ):
                self.assertIn(line, content)

    def test_config_refuses_active_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            before = fake.config.read_text(encoding="utf-8")
            result = self.run_tune(
                fake,
                "--profile",
                "aggressive",
                "--stage",
                "config",
                "--apply",
                FAKE_SERVICE_STATE="activating",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Refusing AVD config tuning", result.stdout + result.stderr)
            self.assertEqual(fake.config.read_text(encoding="utf-8"), before)

    def test_policy_overlap_is_rejected_before_touching_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            bad_policy = Path(tmp) / "bad-policy.txt"
            bad_policy.write_text(
                "[uninstall]\nco.hinge.app\n"
                "[disable]\ncom.google.android.inputmethod.latin\n"
                "[disable_after_launcher]\ncom.google.android.apps.nexuslauncher\n"
                "[protected]\nco.hinge.app\n",
                encoding="utf-8",
            )
            result = self.run_tune(
                fake,
                "--stage",
                "software",
                "--apply",
                HINGE_EMULATOR_POLICY_FILE=str(bad_policy),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("multiple policy sections", result.stderr)
            self.assertFalse((fake.state / "adb.log").exists())


class TuneSoftwareTests(unittest.TestCase):
    def run_tune(self, fake: TuneEnvironment, *args: str, **env: str):
        return subprocess.run(
            [str(TUNE), *args],
            cwd=REPO_DIR,
            env=fake.env(**env),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_software_stage_uninstalls_disables_fallback_and_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy = parse_policy()
            installed = sorted(
                set(policy["uninstall"] + policy["disable"] + policy["disable_after_launcher"])
            )
            installed.append("co.hinge.app")
            fake = TuneEnvironment(Path(tmp), installed=installed)
            # One package fails uninstall and must fall back to disable-user.
            fake.write_list("uninstall_fail", [policy["uninstall"][0]])
            # One uninstall candidate is already disabled and one already absent.
            already_disabled = policy["uninstall"][1]
            already_absent = policy["uninstall"][2]
            fake.write_list(
                "installed_packages",
                [
                    pkg
                    for pkg in fake.read_list("installed_packages")
                    if pkg != already_absent
                ],
            )
            fake.write_list("disabled_packages", [already_disabled])

            result = self.run_tune(fake, "--stage", "software", "--apply")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("disabled-fallback " + policy["uninstall"][0], result.stdout)
            self.assertIn("already-disabled " + already_disabled, result.stdout)
            self.assertIn("already-uninstalled " + already_absent, result.stdout)
            self.assertIn("Package policy completed successfully", result.stdout)

            disabled = set(fake.read_list("disabled_packages"))
            installed_now = set(fake.read_list("installed_packages"))
            for pkg in policy["disable"]:
                self.assertIn(pkg, disabled)
            self.assertIn("com.google.android.inputmethod.latin", disabled)
            self.assertNotIn(
                "com.google.android.apps.nexuslauncher", disabled
            )  # launcher stage owns it
            self.assertEqual(
                (fake.state / "ime").read_text(encoding="utf-8").strip(),
                "com.android.adbkeyboard/.AdbIME",
            )
            for pkg in policy["uninstall"]:
                if pkg in (policy["uninstall"][0], already_disabled):
                    self.assertIn(pkg, disabled)
                else:
                    self.assertNotIn(pkg, installed_now)

            adb_log = (fake.state / "adb.log").read_text(encoding="utf-8")
            self.assertLess(
                adb_log.index("pm disable-user --user 0 com.google.android.inputmethod.latin"),
                adb_log.index("pm uninstall --user 0 " + policy["uninstall"][0]),
            )
            self.assertLess(
                adb_log.index("ime set com.android.adbkeyboard/.AdbIME"),
                adb_log.index("pm disable-user --user 0 com.google.android.inputmethod.latin"),
            )

            second = self.run_tune(fake, "--stage", "software", "--apply")
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            self.assertIn("already-disabled " + policy["disable"][0], second.stdout)
            self.assertFalse(
                any(
                    line.strip().startswith("uninstalled ")
                    for line in second.stdout.splitlines()
                )
            )

    def test_software_stage_rejects_policy_protected_core_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            policy = Path(tmp) / "policy.txt"
            policy.write_text(
                "[uninstall]\ncom.google.android.gms\n"
                "[disable]\ncom.google.android.inputmethod.latin\n"
                "[disable_after_launcher]\ncom.google.android.apps.nexuslauncher\n"
                "[protected]\ncom.google.android.gms\n",
                encoding="utf-8",
            )
            result = self.run_tune(
                fake,
                "--stage",
                "software",
                "--apply",
                HINGE_EMULATOR_POLICY_FILE=str(policy),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((fake.state / "adb.log").exists())


class TuneLauncherTests(unittest.TestCase):
    def run_tune(self, fake: TuneEnvironment, *args: str, **env: str):
        return subprocess.run(
            [str(TUNE), *args],
            cwd=REPO_DIR,
            env=fake.env(**env),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_launcher_stage_installs_sets_home_checks_home_then_disables_pixel(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            result = self.run_tune(fake, "--stage", "launcher", "--apply")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("Launcher stage completed successfully", result.stdout)
            self.assertEqual(
                (fake.state / "home_component").read_text(encoding="utf-8").strip(),
                LAUNCHER_COMPONENT,
            )
            self.assertIn(
                "com.google.android.apps.nexuslauncher",
                fake.read_list("disabled_packages"),
            )
            adb_log = (fake.state / "adb.log").read_text(encoding="utf-8")
            install_at = adb_log.index("install -r ")
            set_home_at = adb_log.index(f"cmd package set-home-activity --user 0 {LAUNCHER_COMPONENT}")
            home_at = adb_log.index("input keyevent KEYCODE_HOME")
            disable_at = adb_log.index(
                "pm disable-user --user 0 com.google.android.apps.nexuslauncher"
            )
            self.assertLess(install_at, set_home_at)
            self.assertLess(set_home_at, home_at)
            self.assertLess(home_at, disable_at)

    def test_launcher_install_failure_leaves_pixel_enabled_and_home_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            result = self.run_tune(
                fake,
                "--stage",
                "launcher",
                "--apply",
                FAKE_INSTALL_FAIL="1",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("install failed", result.stdout + result.stderr)
            self.assertNotIn(
                "com.google.android.apps.nexuslauncher",
                fake.read_list("disabled_packages"),
            )
            self.assertEqual(
                (fake.state / "home_component").read_text(encoding="utf-8").strip(),
                PIXEL_COMPONENT,
            )

    def test_launcher_resolution_failure_restores_previous_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            result = self.run_tune(
                fake,
                "--stage",
                "launcher",
                "--apply",
                FAKE_SET_HOME_NOOP="1",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("HOME resolved to", result.stdout + result.stderr)
            self.assertNotIn(
                "com.google.android.apps.nexuslauncher",
                fake.read_list("disabled_packages"),
            )
            adb_log = (fake.state / "adb.log").read_text(encoding="utf-8")
            self.assertIn(
                f"cmd package set-home-activity --user 0 {PIXEL_COMPONENT}",
                adb_log,
            )

    def test_launcher_home_key_failure_restores_previous_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = TuneEnvironment(Path(tmp))
            result = self.run_tune(
                fake,
                "--stage",
                "launcher",
                "--apply",
                FAKE_FOREGROUND_COMPONENT="co.hinge.app/.ui.AppActivity",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("did not handle HOME", result.stdout + result.stderr)
            self.assertNotIn(
                "com.google.android.apps.nexuslauncher",
                fake.read_list("disabled_packages"),
            )
            self.assertEqual(
                (fake.state / "home_component").read_text(encoding="utf-8").strip(),
                PIXEL_COMPONENT,
            )


if __name__ == "__main__":
    unittest.main()
