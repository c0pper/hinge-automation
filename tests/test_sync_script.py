from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
SCRIPT = REPO_DIR / "scripts" / "sync_to_vm.sh"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class FakeSyncEnvironment:
    """Temporary PATH with fake ssh/rsync that record calls and emulate failures."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.log = tmp / "calls.jsonl"

        write_executable(
            self.bin / "ssh",
            """#!/usr/bin/env python3
import json
import os
import sys

with open(os.environ["FAKE_SYNC_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps({"cmd": "ssh", "args": sys.argv[1:]}) + "\\n")

mode = os.environ.get("FAKE_SSH_MODE", "idle")
if mode == "service":
    print("active-service")
    sys.exit(10)
if mode == "container":
    print("active-container")
    sys.exit(11)
if mode == "fail":
    print("ssh preflight failure", file=sys.stderr)
    sys.exit(255)
print("idle")
""",
        )
        write_executable(
            self.bin / "rsync",
            """#!/usr/bin/env python3
import json
import os
import sys

with open(os.environ["FAKE_SYNC_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps({"cmd": "rsync", "args": sys.argv[1:]}) + "\\n")

if os.environ.get("FAKE_RSYNC_FAIL") == "1":
    print("rsync failed to connect", file=sys.stderr)
    sys.exit(23)
""",
        )

    def env(self, **overrides: str) -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in ("HINGE_VM_HOST", "HINGE_VM_PATH", "FAKE_SSH_MODE", "FAKE_RSYNC_FAIL")
        }
        env.update(
            {
                "PATH": f"{self.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
                "FAKE_SYNC_LOG": str(self.log),
            }
        )
        env.update(overrides)
        return env

    def calls(self) -> list[dict[str, object]]:
        if not self.log.exists():
            return []
        return [
            json.loads(line)
            for line in self.log.read_text(encoding="utf-8").splitlines()
            if line
        ]


class SyncScriptTests(unittest.TestCase):
    def run_script(
        self, fake: FakeSyncEnvironment, *args: str, **env: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(SCRIPT), *args],
            cwd=REPO_DIR,
            env=fake.env(**env),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_default_preview_uses_dry_run_delete_and_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeSyncEnvironment(Path(tmp))
            result = self.run_script(fake)
            self.assertEqual(
                result.returncode,
                0,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            self.assertIn("Preview sync", result.stdout)
            calls = fake.calls()
            self.assertEqual([call["cmd"] for call in calls], ["ssh", "rsync"])
            ssh_args = calls[0]["args"]
            self.assertEqual(ssh_args[0], "simo@192.168.1.4")
            self.assertIn("hinge-emulator.service", ssh_args[1])
            self.assertIn("hinge-emulator", ssh_args[1])
            rsync_args = calls[1]["args"]
            self.assertIn("--dry-run", rsync_args)
            self.assertIn("-az", rsync_args)
            self.assertIn("--delete", rsync_args)
            self.assertIn("--itemize-changes", rsync_args)
            self.assertNotIn("--delete-excluded", rsync_args)
            for excluded in (
                ".git/",
                "artifacts/",
                "__pycache__/",
                "*.py[cod]",
                ".agents/",
                "openspec/",
                ".venv/",
                "web/node_modules/",
                "web/dist/",
            ):
                self.assertIn(f"--exclude={excluded}", rsync_args)
            self.assertEqual(rsync_args[-2], f"{REPO_DIR}/")
            self.assertEqual(
                rsync_args[-1], "simo@192.168.1.4:/home/simo/hinge-autoamation/"
            )

    def test_dry_run_flag_is_accepted_and_apply_omits_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeSyncEnvironment(Path(tmp))
            preview = self.run_script(fake, "--dry-run")
            self.assertEqual(
                preview.returncode,
                0,
                msg=f"stdout={preview.stdout}\nstderr={preview.stderr}",
            )
            preview_rsync = fake.calls()[-1]
            self.assertIn("--dry-run", preview_rsync["args"])

            fake.log.unlink()
            applied = self.run_script(fake, "--apply")
            self.assertEqual(
                applied.returncode,
                0,
                msg=f"stdout={applied.stdout}\nstderr={applied.stderr}",
            )
            self.assertIn("Syncing to", applied.stdout)
            apply_rsync = fake.calls()[-1]
            self.assertNotIn("--dry-run", apply_rsync["args"])
            self.assertIn("--delete", apply_rsync["args"])
            self.assertNotIn("--delete-excluded", apply_rsync["args"])

    def test_active_service_and_container_refuse_before_rsync(self):
        cases = (
            ("service", "--dry-run"),
            ("service", "--apply"),
            ("container", "--dry-run"),
            ("container", "--apply"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeSyncEnvironment(Path(tmp))
            for mode, arg in cases:
                with self.subTest(mode=mode, arg=arg):
                    if fake.log.exists():
                        fake.log.unlink()
                    result = self.run_script(fake, arg, FAKE_SSH_MODE=mode)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("refusing to sync", result.stderr)
                    calls = fake.calls()
                    self.assertEqual([call["cmd"] for call in calls], ["ssh"])

    def test_ssh_preflight_failure_refuses_without_rsync(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeSyncEnvironment(Path(tmp))
            result = self.run_script(fake, FAKE_SSH_MODE="fail")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("SSH preflight", result.stderr)
            self.assertEqual([call["cmd"] for call in fake.calls()], ["ssh"])

    def test_rsync_failure_propagates_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeSyncEnvironment(Path(tmp))
            result = self.run_script(fake, "--apply", FAKE_RSYNC_FAIL="1")
            self.assertEqual(result.returncode, 23)
            self.assertIn("rsync failed", result.stderr)

    def test_host_and_path_overrides_reach_ssh_and_rsync(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeSyncEnvironment(Path(tmp))
            host = "simo@10.0.0.9"
            path = "/tmp/hinge-sync-target"
            result = self.run_script(
                fake, HINGE_VM_HOST=host, HINGE_VM_PATH=path
            )
            self.assertEqual(
                result.returncode,
                0,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            calls = fake.calls()
            self.assertEqual(calls[0]["args"][0], host)
            self.assertEqual(calls[1]["args"][-1], f"{host}:{path}/")
            self.assertIn(f"{host}:{path}", result.stdout)

    def test_help_and_unknown_option(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeSyncEnvironment(Path(tmp))
            help_result = self.run_script(fake, "--help")
            self.assertEqual(help_result.returncode, 0)
            self.assertIn("Usage: scripts/sync_to_vm.sh", help_result.stdout)
            self.assertEqual(fake.calls(), [])

            bogus_result = self.run_script(fake, "--bogus")
            self.assertEqual(bogus_result.returncode, 2)
            self.assertIn("Unknown option: --bogus", bogus_result.stderr)
            self.assertIn("Usage: scripts/sync_to_vm.sh", bogus_result.stderr)
            self.assertEqual(fake.calls(), [])

    def test_missing_required_tool_fails_clearly(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            bash = shutil.which("bash")
            dirname = shutil.which("dirname")
            self.assertIsNotNone(bash)
            self.assertIsNotNone(dirname)
            os.symlink(bash, bin_dir / "bash")
            os.symlink(dirname, bin_dir / "dirname")
            env = {
                key: value
                for key, value in os.environ.items()
                if key not in ("HINGE_VM_HOST", "HINGE_VM_PATH")
            }
            env["PATH"] = str(bin_dir)
            result = subprocess.run(
                [str(SCRIPT)],
                cwd=REPO_DIR,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("required tool 'ssh' not found", result.stderr)


class SyncSkillDocumentationTests(unittest.TestCase):
    SKILL = REPO_DIR / ".agents" / "skills" / "sync-docker-vm" / "SKILL.md"

    def test_skill_frontmatter_and_workflow(self):
        self.assertTrue(self.SKILL.is_file())
        text = self.SKILL.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertEqual(lines[0], "---")
        end = lines.index("---", 1)
        metadata = {}
        for line in lines[1:end]:
            key, separator, value = line.partition(":")
            if separator:
                metadata[key.strip()] = value.strip()
        self.assertEqual(metadata.get("name"), "sync-docker-vm")
        description = metadata.get("description", "").lower()
        for keyword in ("sync", "deploy", "docker", "vm", "192.168.1.4"):
            self.assertIn(keyword, description)
        body = "\n".join(lines[end + 1 :])
        self.assertIn("scripts/sync_to_vm.sh", body)
        self.assertIn("--apply", body)
        self.assertIn("dry-run", body.lower())
        self.assertIn("preview", body.lower())
        self.assertIn("hinge-emulator.service", body)
        self.assertIn("hinge-emulator", body)
        self.assertIn("refuses", body.lower())
        self.assertIn("entrypoint.sh", body)
        self.assertIn("Dockerfile", body)
        self.assertIn("bind mount", body)
        self.assertIn("rebuild", body.lower())
        self.assertIn("report", body.lower())
        self.assertIn("do not start a live run", body.lower())


class SyncReadmeDocumentationTests(unittest.TestCase):
    README = REPO_DIR / "README.md"
    SKILL = REPO_DIR / ".agents" / "skills" / "sync-docker-vm" / "SKILL.md"
    EXCLUDES = (
        ".git/",
        "artifacts/",
        "__pycache__/",
        "*.py[cod]",
        ".agents/",
        "openspec/",
        ".venv/",
        "web/node_modules/",
        "web/dist/",
    )

    def test_readme_documents_script_flags_exclusions_guards_and_skill(self):
        readme = self.README.read_text(encoding="utf-8")
        script = SCRIPT.read_text(encoding="utf-8")
        skill = self.SKILL.read_text(encoding="utf-8")

        self.assertIn("scripts/sync_to_vm.sh", readme)
        for flag in ("--apply", "--dry-run", "--help"):
            self.assertIn(flag, script)
            self.assertIn(flag, readme)
        self.assertIn("Preview sync", script)
        self.assertIn("writes nothing", readme)
        self.assertIn("HINGE_VM_HOST", readme)
        self.assertIn("HINGE_VM_PATH", readme)
        self.assertIn("simo@192.168.1.4", readme)
        self.assertIn("/home/simo/hinge-autoamation", readme)
        for excluded in self.EXCLUDES:
            self.assertIn(f"--exclude={excluded}", script)
            self.assertIn(excluded, readme)
        self.assertNotIn("--delete-excluded", script)
        self.assertIn("hinge-emulator.service", readme)
        self.assertIn("hinge-emulator", readme)
        self.assertIn("refuses to run", readme)
        self.assertIn("ntfy.env", readme)
        self.assertIn("never read", readme)
        self.assertIn(".agents/skills/sync-docker-vm/SKILL.md", readme)
        self.assertIn("sync-docker-vm", readme)
        self.assertIn("scripts/sync_to_vm.sh", skill)

    def test_readme_explains_entrypoint_bind_mount_and_dockerfile_caveat(self):
        readme = self.README.read_text(encoding="utf-8")
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("docker/emulator/entrypoint.sh", readme)
        self.assertIn("bind-mounted", readme)
        self.assertIn("docker/emulator/Dockerfile", readme)
        self.assertIn("hinge-emulator:latest", readme)
        self.assertIn("docker save | zstd | docker load", readme)
        self.assertIn("no\n  image rebuild", readme)
        # The sync script syncs both Docker files as normal repo content but
        # does not build or transfer the image itself.
        self.assertNotIn("docker save", script)
        self.assertNotIn("docker load", script)
        self.assertNotIn("docker build", script)


if __name__ == "__main__":
    unittest.main()
