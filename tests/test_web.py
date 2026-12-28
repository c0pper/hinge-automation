from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import db_fixtures

try:
    from fastapi.testclient import TestClient

    from hinge_auto.web.app import create_app
    from hinge_auto.web.auth import (
        INSECURE_SESSION_COOKIE_NAME,
        SESSION_COOKIE_NAME,
        SESSION_TTL_SECONDS,
        DashboardAuthConfig,
        create_session_token,
    )

    HAVE_WEB_EXTRA = True
except ModuleNotFoundError:  # pragma: no cover - exercised without uv extra
    HAVE_WEB_EXTRA = False

TEST_PASSWORD = "test-dashboard-password"
TEST_SECRET = "test-dashboard-signing-secret"
TEST_AUTH = DashboardAuthConfig(password=TEST_PASSWORD, secret=TEST_SECRET)


def authenticated_client(app):
    client = TestClient(app, base_url="https://testserver")
    response = client.post("/api/login", json={"password": TEST_PASSWORD})
    if response.status_code != 200:
        raise AssertionError(
            f"test login failed: {response.status_code} {response.text}"
        )
    return client


def _profile(
    sequence: int = 1,
    name: str = "Sofia",
    *,
    vitals: list[dict[str, str]] | None = None,
    compatibility: dict | None = None,
) -> dict:
    record = {
        "record": "profile",
        "sequence": sequence,
        "profile_name": name,
        "vitals": vitals
        if vitals is not None
        else [{"label": "Age", "value": "30"}],
        "extraction": {"complete": True, "scrolls": 8},
        "qualification": {
            "source": "deterministic",
            "verdict": "in_campania",
            "cues": ["Location: Napoli"],
            "evidence": [],
            "reason": "fixture",
        },
        "ranking": {
            "order": [
                {
                    "id": "p1",
                    "kind": "text",
                    "topic": "Prompt",
                    "answer": "Answer",
                    "options": [],
                }
            ],
            "reason": "fixture",
        },
        "selected_prompt": {
            "kind": "text",
            "topic": "Prompt",
            "answer": "Answer",
            "options": [],
        },
        "opener": "Ciao!",
        "status": "sent",
    }
    if compatibility is not None:
        record["compatibility"] = compatibility
    return record


def _run(stamp: str = "20261223-120000-000000") -> dict:
    return {
        "record": "run",
        "profiles_seen": 1,
        "qualified": 1,
        "skipped": 0,
        "likes_sent": 1,
        "stop_reason": "max_likes_reached",
        "screenshot_path": f"artifacts/stop-max_likes_reached-{stamp}.png",
        "log_path": f"artifacts/run-{stamp}.jsonl",
    }


def _rose(name: str = "Ilaria", opener: str = "Ciao rose!") -> dict:
    return {
        "record": "rose",
        "sequence": 1,
        "profile_name": name,
        "card_index": 1,
        "status": "sent",
        "extraction": {"complete": True, "scrolls": 3},
        "vitals": [{"label": "Lives in", "value": "Napoli"}],
        "prompts": [
            {
                "kind": "text",
                "topic": "First round is on me if",
                "answer": "Fingi di farmi una proposta.",
            }
        ],
        "qualification": {
            "source": "deterministic",
            "verdict": "in_campania",
            "cues": ["Lives in: Napoli"],
            "evidence": [],
            "reason": "fixture",
        },
        "selection": {
            "selected_id": "c2",
            "order": ["c2", "c1"],
            "evidence": ["Shared humor"],
            "reason": "Most compatible.",
            "candidate_count": 2,
        },
        "ranking": {
            "order": [
                {
                    "id": "p1",
                    "kind": "text",
                    "topic": "First round is on me if",
                    "answer": "Fingi di farmi una proposta.",
                }
            ],
            "reason": "fixture",
        },
        "selected_prompt": {
            "kind": "text",
            "topic": "First round is on me if",
            "answer": "Fingi di farmi una proposta.",
            "options": [],
        },
        "opener": opener,
    }


def _write_log(directory: Path, stamp: str, records: list[dict]) -> Path:
    from hinge_auto import importer

    path = directory / f"run-{stamp}.jsonl"
    path.write_text(
        "\n".join(json.dumps(record) for record in records) + "\n",
        encoding="utf-8",
    )
    importer.import_artifacts(directory)
    return path


@unittest.skipUnless(HAVE_WEB_EXTRA, "web extra not installed")
class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        self.dist = self.root / "dist"
        self.dist.mkdir()
        (self.dist / "index.html").write_text(
            "<html><body>dashboard</body></html>", encoding="utf-8"
        )
        (self.dist / "assets").mkdir()
        (self.dist / "assets" / "app.js").write_text(
            "console.log('ok');", encoding="utf-8"
        )
        self.app = create_app(
            artifacts_dir=self.artifacts,
            dist_dir=self.dist,
            allow_delete=False,
            auth_config=TEST_AUTH,
        )
        self.client = authenticated_client(self.app)

    def _delete_client(self, *, allow_delete: bool = True) -> TestClient:
        app = create_app(
            artifacts_dir=self.artifacts,
            dist_dir=self.dist,
            allow_delete=allow_delete,
            auth_config=TEST_AUTH,
        )
        return authenticated_client(app)

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_stats_and_runs_endpoints(self):
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [_profile(), _run("20261223-120130-000000")],
        )

        stats_response = self.client.get("/api/stats")
        self.assertEqual(stats_response.status_code, 200)
        stats_data = stats_response.json()
        self.assertEqual(stats_data["totals"]["runs"], 1)
        self.assertEqual(stats_data["totals"]["likes_sent"], 1)
        self.assertEqual(len(stats_data["runs"]), 1)

        runs_response = self.client.get("/api/runs")
        self.assertEqual(runs_response.status_code, 200)
        runs_data = runs_response.json()
        self.assertEqual(len(runs_data["runs"]), 1)
        self.assertEqual(
            runs_data["runs"][0]["run_id"], "run-20261223-120000-000000"
        )

    def test_empty_artifacts_stats(self):
        response = self.client.get("/api/stats")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["totals"]["runs"], 0)
        self.assertEqual(data["breakdowns"]["profile_statuses"], {})
        self.assertFalse(data["vitals"]["available"])
        self.assertEqual(data["vitals"]["distributions"], {})

    def test_stats_includes_vitals_and_sender_fallback(self):
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                _profile(
                    1,
                    "Vitals",
                    vitals=[
                        {"label": "Age", "value": "30"},
                        {"label": "Gender", "value": "Woman"},
                        {"label": "Sexuality", "value": "Straight"},
                        {"label": "Dating intentions", "value": "Long-term relationship, open to short"},
                        {"label": "Languages Spoken", "value": "English, Italian"},
                    ],
                ),
                _run(),
            ],
        )
        missing_config = self.root / "missing-config.json"
        with mock.patch.dict(
            os.environ, {"HINGE_CONFIG": str(missing_config)}
        ):
            response = self.client.get("/api/stats")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        vitals = data["vitals"]
        self.assertTrue(vitals["available"])
        self.assertEqual(vitals["profile_count"], 1)
        self.assertEqual(vitals["outcome_counts"]["seen"], 1)
        age_buckets = {
            bucket["value"]: bucket["seen"]
            for bucket in vitals["distributions"]["Age"]["buckets"]
        }
        self.assertEqual(age_buckets, {"30-34": 1})
        self.assertEqual(vitals["age_summary"]["median"], 30.0)
        self.assertEqual(vitals["coverage"]["Age"]["count"], 1)
        self.assertEqual(vitals["distributions"]["Dating intentions"]["total"], 1)
        self.assertEqual(vitals["jobs"]["values"], [])
        self.assertFalse(vitals["sender"]["available"])
        self.assertIsNone(vitals["sender"]["age_gap"])
        self.assertFalse(vitals["redaction"]["redacted"])

    def test_stats_redact_suppresses_sensitive_and_small_vitals(self):
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                _profile(
                    1,
                    "Sofia",
                    vitals=[
                        {"label": "Age", "value": "30"},
                        {"label": "Sexuality", "value": "Straight"},
                        {"label": "Politics", "value": "Liberal"},
                    ],
                ),
                _run(),
            ],
        )
        plain = self.client.get("/api/stats").json()
        self.assertIn("Sexuality", plain["vitals"]["distributions"])
        self.assertIn("Politics", plain["vitals"]["distributions"])

        response = self.client.get("/api/stats?redact=true")
        self.assertEqual(response.status_code, 200)
        redacted = response.json()
        self.assertEqual(redacted["totals"], plain["totals"])
        vitals = redacted["vitals"]
        self.assertTrue(vitals["redaction"]["redacted"])
        self.assertEqual(
            vitals["redaction"]["omitted_dimensions"],
            ["Politics", "Sexuality"],
        )
        self.assertNotIn("Sexuality", vitals["distributions"])
        self.assertNotIn("Politics", vitals["distributions"])
        self.assertGreater(vitals["redaction"]["hidden_buckets"], 0)
        self.assertEqual(vitals["distributions"]["Age"]["buckets"], [])
        self.assertEqual(vitals["coverage"]["Age"]["count"], 1)

    def test_stats_sender_comparisons_from_config_with_fallback(self):
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                _profile(
                    1,
                    "Sofia",
                    vitals=[
                        {"label": "Age", "value": "30"},
                        {"label": "Languages Spoken", "value": "English, Italian"},
                        {"label": "Dating intentions", "value": "Long-term relationship"},
                    ],
                )
            ],
        )
        config_path = self.root / "config.json"
        config_path.write_text(
            json.dumps(
                {
                    "sender": {
                        "age": 32,
                        "languages": ["English", "Italian"],
                        "looking_for": "Long-term relationship",
                        "bio": "private bio",
                    }
                }
            ),
            encoding="utf-8",
        )
        with mock.patch.dict(
            os.environ, {"HINGE_CONFIG": str(config_path)}
        ):
            response = self.client.get("/api/stats")
        self.assertEqual(response.status_code, 200)
        sender = response.json()["vitals"]["sender"]
        self.assertTrue(sender["available"])
        self.assertEqual(sender["age_gap"]["sender_age"], 32)
        self.assertEqual(sender["shared_languages"]["matched_profiles"], 1)
        self.assertEqual(sender["intent_overlap"]["matched_profiles"], 1)
        self.assertNotIn("private bio", response.text)

        config_path.write_text("{not valid json", encoding="utf-8")
        with mock.patch.dict(
            os.environ, {"HINGE_CONFIG": str(config_path)}
        ):
            fallback = self.client.get("/api/stats")
        self.assertEqual(fallback.status_code, 200)
        self.assertFalse(fallback.json()["vitals"]["sender"]["available"])

    def test_run_detail_and_unknown_run(self):
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [_profile(2, "Second"), _profile(1, "First"), _run()],
        )

        response = self.client.get("/api/runs/run-20261223-120000-000000")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(
            [profile["profile_name"] for profile in data["profiles"]],
            ["First", "Second"],
        )
        self.assertEqual(
            data["profiles"][0]["ranking"]["order"][0]["answer"], "Answer"
        )

        missing = self.client.get("/api/runs/run-does-not-exist")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["detail"], "Run not found")

    def test_compatibility_run_detail_and_stats_breakdowns(self):
        compat = {
            "source": "model",
            "verdict": "compatible",
            "evidence": ["Shared city"],
            "reason": "Aligned enough.",
        }
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                _profile(1, "Compat", compatibility=compat),
                _profile(2, "Legacy"),
                _run(),
            ],
        )
        response = self.client.get("/api/runs/run-20261223-120000-000000")
        self.assertEqual(response.status_code, 200)
        profiles = response.json()["profiles"]
        self.assertEqual(profiles[0]["compatibility"], compat)
        self.assertIsNone(profiles[1]["compatibility"])

        stats_data = self.client.get("/api/stats").json()
        self.assertEqual(
            stats_data["breakdowns"]["compatibility_verdicts"],
            {"compatible": 1, "not_reached": 1},
        )
        self.assertEqual(
            stats_data["breakdowns"]["compatibility_sources"],
            {"model": 1, "not_reached": 1},
        )

    def test_run_detail_exposes_prompts_for_compatibility_skipped_profiles(self):
        skipped = _profile(
            1,
            "Skipped",
            compatibility={
                "source": "model",
                "verdict": "incompatible",
                "evidence": ["Mismatch"],
                "reason": "Not a fit.",
            },
        )
        skipped["status"] = "skipped"
        skipped["ranking"] = None
        skipped["selected_prompt"] = None
        skipped["opener"] = None
        skipped["prompts"] = [
            {
                "kind": "text",
                "topic": "Weekend plans",
                "answer": "Hiking and coffee.",
            },
            {
                "kind": "option",
                "topic": "Pick one",
                "options": ["A", "B"],
            },
        ]
        legacy = _profile(2, "Legacy")
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [skipped, legacy, _run()],
        )

        response = self.client.get("/api/runs/run-20261223-120000-000000")

        self.assertEqual(response.status_code, 200)
        profiles = response.json()["profiles"]
        self.assertEqual(
            profiles[0]["prompts"],
            [
                {
                    "kind": "text",
                    "topic": "Weekend plans",
                    "answer": "Hiking and coffee.",
                    "options": [],
                },
                {
                    "kind": "option",
                    "topic": "Pick one",
                    "answer": None,
                    "options": ["A", "B"],
                },
            ],
        )
        self.assertIsNone(profiles[0]["ranking"])
        self.assertIsNone(profiles[0]["selected_prompt"])
        self.assertEqual(profiles[1]["prompts"], [])

    def test_run_detail_serves_existing_profile_photo(self):
        stamp = "20261223-120000-000000"
        run_id = f"run-{stamp}"
        photo_relative = f"profile-photos/{run_id}/1.png"
        photo_bytes = b"\x89PNG\r\n\x1a\nprofile-photo"
        photo_path = self.artifacts / photo_relative
        photo_path.parent.mkdir(parents=True)
        photo_path.write_bytes(photo_bytes)
        profile = _profile(1, "Sofia")
        profile["photo"] = photo_relative
        _write_log(self.artifacts, stamp, [profile, _run(stamp)])

        response = self.client.get(f"/api/runs/{run_id}")
        self.assertEqual(response.status_code, 200)
        record = response.json()["profiles"][0]
        self.assertEqual(
            record["photo_url"],
            f"/api/runs/{run_id}/profiles/1/photo",
        )
        self.assertNotIn("photo", record)

        image = self.client.get(record["photo_url"])
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.content, photo_bytes)
        self.assertEqual(image.headers["content-type"], "image/png")

    def test_missing_or_unsafe_profile_photo_is_omitted_and_404(self):
        stamp = "20261223-120000-000000"
        run_id = f"run-{stamp}"
        outside = self.root / "outside.png"
        outside.write_bytes(b"secret")
        records = []
        for sequence, photo in (
            (1, f"profile-photos/{run_id}/1.png"),
            (2, "../outside.png"),
            (3, str(outside)),
            (4, None),
        ):
            profile = _profile(sequence, f"Profile {sequence}")
            if photo is None:
                profile.pop("photo", None)
            else:
                profile["photo"] = photo
            records.append(profile)
        _write_log(self.artifacts, stamp, [*records, _run(stamp)])

        response = self.client.get(f"/api/runs/{run_id}")
        self.assertEqual(response.status_code, 200)
        profiles = response.json()["profiles"]
        self.assertEqual(len(profiles), 4)
        for profile in profiles:
            self.assertIsNone(profile["photo_url"])
            self.assertNotIn("photo", profile)
            image = self.client.get(
                f"/api/runs/{run_id}/profiles/{profile['sequence']}/photo"
            )
            self.assertEqual(image.status_code, 404)
        self.assertEqual(
            self.client.get(f"/api/runs/{run_id}/profiles/99/photo").status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/api/runs/run-missing/profiles/1/photo").status_code,
            404,
        )

    def test_redaction_on_run_detail_and_stats(self):
        compat = {
            "source": "model",
            "verdict": "incompatible",
            "evidence": ["Private profile detail"],
            "reason": "Private compatibility reason",
        }
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                _profile(1, "Sofia", compatibility=compat),
                _profile(2, "Legacy"),
                _run(),
            ],
        )

        plain = self.client.get("/api/runs/run-20261223-120000-000000").json()
        self.assertEqual(plain["profiles"][0]["compatibility"], compat)
        self.assertIsNone(plain["profiles"][1]["compatibility"])
        redacted_response = self.client.get(
            "/api/runs/run-20261223-120000-000000?redact=true"
        )
        self.assertEqual(redacted_response.status_code, 200)
        redacted = redacted_response.json()

        self.assertEqual(redacted["profiles"][0]["profile_name"], "Profile 1")
        self.assertIsNone(redacted["profiles"][0]["opener"])
        self.assertEqual(
            redacted["profiles"][0]["compatibility"],
            {"source": "model", "verdict": "incompatible"},
        )
        self.assertEqual(redacted["profile_counts"], plain["profile_counts"])
        self.assertEqual(redacted["summary"], plain["summary"])
        serialized = json.dumps(redacted)
        self.assertNotIn("Private profile detail", serialized)
        self.assertNotIn("Private compatibility reason", serialized)

        plain_stats = self.client.get("/api/stats").json()
        redacted_stats = self.client.get("/api/stats?redact=true").json()
        self.assertEqual(redacted_stats["totals"], plain_stats["totals"])
        self.assertEqual(
            redacted_stats["breakdowns"]["compatibility_verdicts"],
            plain_stats["breakdowns"]["compatibility_verdicts"],
        )
        self.assertNotIn("Sofia", json.dumps(redacted_stats))
        self.assertNotIn("Ciao!", json.dumps(redacted_stats))

    def test_redacted_run_detail_omits_profile_photo(self):
        stamp = "20261223-120000-000000"
        run_id = f"run-{stamp}"
        photo_relative = f"profile-photos/{run_id}/1.png"
        photo_path = self.artifacts / photo_relative
        photo_path.parent.mkdir(parents=True)
        photo_path.write_bytes(b"\x89PNG\r\n\x1a\nprofile-photo")
        profile = _profile(1, "Sofia")
        profile["photo"] = photo_relative
        _write_log(self.artifacts, stamp, [profile, _run(stamp)])

        plain = self.client.get(f"/api/runs/{run_id}").json()
        self.assertEqual(
            plain["profiles"][0]["photo_url"],
            f"/api/runs/{run_id}/profiles/1/photo",
        )
        redacted_response = self.client.get(
            f"/api/runs/{run_id}?redact=true"
        )
        self.assertEqual(redacted_response.status_code, 200)
        redacted = redacted_response.json()["profiles"][0]
        self.assertIsNone(redacted["photo_url"])
        self.assertNotIn("photo", redacted)
        self.assertNotIn(photo_relative, json.dumps(redacted_response.json()))
        self.assertNotIn("photo_url\": \"/api/runs", redacted_response.text)

    def test_spa_serving_and_api_404(self):
        root = self.client.get("/")
        self.assertEqual(root.status_code, 200)
        self.assertIn("dashboard", root.text)

        route = self.client.get("/runs/run-123")
        self.assertEqual(route.status_code, 200)
        self.assertIn("dashboard", route.text)

        asset = self.client.get("/assets/app.js")
        self.assertEqual(asset.status_code, 200)
        self.assertIn("console.log", asset.text)

        api_missing = self.client.get("/api/unknown")
        self.assertEqual(api_missing.status_code, 404)
        self.assertEqual(api_missing.json()["detail"], "Not Found")

        self.assertEqual(self.client.get("/docs").status_code, 200)
        self.assertEqual(self.client.get("/openapi.json").status_code, 200)

    def test_missing_frontend_build_returns_clear_error_but_api_works(self):
        empty_dist = self.root / "empty-dist"
        empty_dist.mkdir()
        app = create_app(
            artifacts_dir=self.artifacts,
            dist_dir=empty_dist,
            auth_config=TEST_AUTH,
        )
        client = authenticated_client(app)

        ui = client.get("/")
        self.assertEqual(ui.status_code, 503)
        self.assertIn("npm run build", ui.json()["detail"])
        self.assertEqual(client.get("/api/health").status_code, 200)
        self.assertEqual(client.get("/api/stats").status_code, 200)
        self.assertEqual(client.get("/api/unknown").status_code, 404)

    def test_delete_mode_defaults_disabled_and_keeps_read_routes_read_only(self):
        stamp = "20261223-120000-000000"
        run_id = f"run-{stamp}"
        log_path = _write_log(
            self.artifacts, stamp, [_profile(), _run(stamp)]
        )
        original = log_path.read_bytes()
        original_mtime = log_path.stat().st_mtime_ns

        stats = self.client.get("/api/stats")
        self.assertEqual(stats.status_code, 200)
        self.assertIs(stats.json()["delete_enabled"], False)
        self.assertEqual(self.client.get("/api/runs").status_code, 200)
        self.assertEqual(self.client.get(f"/api/runs/{run_id}").status_code, 200)
        self.assertEqual(self.client.get("/api/profiles").status_code, 200)

        response = self.client.delete(f"/api/runs/{run_id}")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"],
            "Run deletion is disabled. Set HINGE_ALLOW_RUN_DELETE=1 to enable it.",
        )
        unknown = self.client.delete("/api/runs/run-20990101-000000-000000")
        self.assertEqual(unknown.status_code, 403)

        self.assertEqual(log_path.read_bytes(), original)
        self.assertEqual(log_path.stat().st_mtime_ns, original_mtime)

    def test_delete_mode_enabled_by_env_removes_run_everywhere(self):
        stamp = "20261223-120000-000000"
        run_id = f"run-{stamp}"
        photo_relative = f"profile-photos/{run_id}/1.png"
        photo_path = self.artifacts / photo_relative
        photo_path.parent.mkdir(parents=True)
        photo_path.write_bytes(b"\x89PNG\r\n\x1a\nprofile-photo")
        screenshot_path = self.artifacts / f"stop-max_likes_reached-{stamp}.png"
        screenshot_path.write_bytes(b"stop-png")
        profile = _profile(1, "Sofia")
        profile["photo"] = photo_relative
        log_path = _write_log(self.artifacts, stamp, [profile, _run(stamp)])

        with mock.patch.dict(os.environ, {"HINGE_ALLOW_RUN_DELETE": "1"}):
            app = create_app(
                artifacts_dir=self.artifacts,
                dist_dir=self.dist,
                auth_config=TEST_AUTH,
            )
        client = authenticated_client(app)

        stats = client.get("/api/stats").json()
        self.assertIs(stats["delete_enabled"], True)
        self.assertEqual(stats["totals"]["runs"], 1)
        self.assertEqual(client.get("/api/profiles").json()["total"], 1)
        self.assertEqual(
            client.get(f"/api/runs/{run_id}/profiles/1/photo").status_code,
            200,
        )

        response = client.delete(f"/api/runs/{run_id}")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertTrue(log_path.exists())
        self.assertFalse(screenshot_path.exists())
        self.assertFalse(photo_path.parent.exists())

        stats_after = client.get("/api/stats").json()
        self.assertIs(stats_after["delete_enabled"], True)
        self.assertEqual(stats_after["totals"]["runs"], 0)
        self.assertEqual(client.get("/api/runs").json()["runs"], [])
        self.assertEqual(client.get(f"/api/runs/{run_id}").status_code, 404)
        self.assertEqual(client.get("/api/profiles").json()["total"], 0)
        self.assertEqual(
            client.get(f"/api/runs/{run_id}/profiles/1/photo").status_code,
            404,
        )

    def test_enabled_delete_status_codes_for_in_progress_unknown_and_failure(self):
        client = self._delete_client(allow_delete=True)
        self.assertIs(client.get("/api/stats").json()["delete_enabled"], True)

        in_progress_stamp = "20261224-120000-000000"
        in_progress_id = f"run-{in_progress_stamp}"
        in_progress_log = _write_log(
            self.artifacts, in_progress_stamp, [_profile(1, "Live")]
        )
        in_progress_photo = (
            self.artifacts / "profile-photos" / in_progress_id / "1.png"
        )
        in_progress_photo.parent.mkdir(parents=True)
        in_progress_photo.write_bytes(b"png")

        for run_id in (
            "run-20990101-000000-000000",
            "not-a-run",
            "run-bad",
        ):
            with self.subTest(run_id=run_id):
                self.assertEqual(
                    client.delete(f"/api/runs/{run_id}").status_code, 404
                )
        self.assertEqual(
            client.delete(f"/api/runs/{in_progress_id}").status_code, 409
        )
        self.assertTrue(in_progress_log.exists())
        self.assertTrue(in_progress_photo.exists())

        completed_stamp = "20261223-120000-000000"
        completed_id = f"run-{completed_stamp}"
        completed_log = _write_log(
            self.artifacts,
            completed_stamp,
            [_profile(1, "Completed"), _run(completed_stamp)],
        )
        completed_photo = (
            self.artifacts / "profile-photos" / completed_id / "1.png"
        )
        completed_photo.parent.mkdir(parents=True)
        completed_photo.write_bytes(b"png")
        with mock.patch(
            "hinge_auto.stats.shutil.rmtree",
            side_effect=OSError("boom"),
        ):
            failure = client.delete(f"/api/runs/{completed_id}")
        self.assertEqual(failure.status_code, 500)
        self.assertIn("boom", failure.json()["detail"])
        self.assertTrue(completed_log.exists())
        self.assertEqual(
            len(client.get("/api/runs").json()["runs"]), 2
        )

    def test_new_and_appended_runs_are_visible_without_restart(self):
        self.assertEqual(self.client.get("/api/stats").json()["totals"]["runs"], 0)

        from tests import db_fixtures

        stamp = "20261224-120000-000000"
        _write_log(
            self.artifacts,
            stamp,
            [_profile(1, "Live")],
        )
        data = self.client.get("/api/stats").json()
        self.assertEqual(data["totals"]["runs"], 1)
        self.assertEqual(data["totals"]["in_progress_runs"], 1)
        self.assertEqual(data["totals"]["profiles_seen"], 1)

        db_fixtures.seed_records(
            self.artifacts,
            stamp,
            [_profile(2, "Live Two"), _run()],
        )
        data = self.client.get("/api/stats").json()
        self.assertEqual(data["totals"]["completed_runs"], 1)
        self.assertEqual(data["totals"]["profiles_seen"], 2)
        self.assertEqual(data["runs"][0]["state"], "completed")


    def test_rose_stats_run_detail_redaction_and_delete(self):
        stamp = "20261228-120000-000000"
        run_id = f"run-{stamp}"
        run = {
            **_run(stamp),
            "roses_sent": 1,
            "rose_status": "sent",
            "rose_remaining": 1,
            "rose_candidates_scanned": 2,
            "rose_candidates_eligible": 2,
        }
        db_fixtures.seed_records(
            self.artifacts, stamp, [_profile(), _rose(), run]
        )

        stats_data = self.client.get("/api/stats").json()
        self.assertEqual(stats_data["totals"]["roses_sent"], 1)
        self.assertEqual(stats_data["totals"]["summary_roses_sent"], 1)
        self.assertEqual(
            stats_data["breakdowns"]["rose_statuses"], {"sent": 1}
        )

        runs_data = self.client.get("/api/runs").json()
        summary = runs_data["runs"][0]
        self.assertEqual(summary["roses_sent"], 1)
        self.assertEqual(summary["rose_status"], "sent")
        self.assertEqual(summary["rose_remaining"], 1)
        self.assertEqual(summary["rose_candidates_scanned"], 2)
        self.assertEqual(summary["rose_candidates_eligible"], 2)
        self.assertNotIn("rose", summary)
        self.assertNotIn("Ilaria", json.dumps(runs_data))
        self.assertNotIn("Ciao rose!", json.dumps(runs_data))

        detail = self.client.get(f"/api/runs/{run_id}").json()
        rose = detail["rose"]
        self.assertEqual(rose["profile_name"], "Ilaria")
        self.assertEqual(rose["card_index"], 1)
        self.assertEqual(rose["status"], "sent")
        self.assertEqual(rose["selection"]["selected_id"], "c2")
        self.assertEqual(rose["selection"]["evidence"], ["Shared humor"])
        self.assertEqual(rose["selection"]["reason"], "Most compatible.")
        self.assertEqual(rose["opener"], "Ciao rose!")
        self.assertEqual(detail["rose_status"], "sent")

        redacted = self.client.get(
            f"/api/runs/{run_id}?redact=true"
        ).json()
        redacted_rose = redacted["rose"]
        self.assertEqual(redacted_rose["profile_name"], "Rose profile")
        self.assertIsNone(redacted_rose["opener"])
        self.assertEqual(
            redacted_rose["selection"],
            {
                "selected_id": "c2",
                "order": ["c2", "c1"],
                "candidate_count": 2,
            },
        )
        self.assertEqual(redacted_rose["card_index"], 1)
        self.assertEqual(redacted_rose["status"], "sent")
        self.assertEqual(redacted["roses_sent"], 1)
        self.assertEqual(redacted["rose_status"], "sent")
        serialized = json.dumps(redacted)
        self.assertNotIn("Ilaria", serialized)
        self.assertNotIn("Ciao rose!", serialized)
        self.assertNotIn("Shared humor", serialized)
        self.assertNotIn("Most compatible.", serialized)

        client = self._delete_client(allow_delete=True)
        response = client.delete(f"/api/runs/{run_id}")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(client.get(f"/api/runs/{run_id}").status_code, 404)
        after = self.client.get("/api/stats").json()
        self.assertEqual(after["totals"]["roses_sent"], 0)
        conn = db_fixtures.connect(self.artifacts)
        self.assertEqual(
            conn.execute("SELECT COUNT(*) FROM roses").fetchone()[0], 0
        )
        conn.close()

    def test_legacy_run_detail_has_default_rose_fields(self):
        _write_log(
            self.artifacts,
            "20261228-120000-000001",
            [_profile(), _run("20261228-120000-000001")],
        )
        detail = self.client.get(
            "/api/runs/run-20261228-120000-000001"
        ).json()
        self.assertEqual(detail["roses_sent"], 0)
        self.assertEqual(detail["rose_status"], "not_attempted")
        self.assertIsNone(detail["rose_remaining"])
        self.assertEqual(detail["rose_candidates_scanned"], 0)
        self.assertEqual(detail["rose_candidates_eligible"], 0)
        self.assertIsNone(detail["rose"])
    def test_rose_activity_end_to_end_mixed_runs_redaction_and_delete(self):
        sent_stamp = "20261228-120000-000100"
        sent_run = {
            **_run(sent_stamp),
            "roses_sent": 1,
            "rose_status": "sent",
            "rose_remaining": 1,
            "rose_candidates_scanned": 3,
            "rose_candidates_eligible": 2,
        }
        db_fixtures.seed_records(
            self.artifacts,
            sent_stamp,
            [_profile(1, "Sofia"), _rose("Ilaria"), sent_run],
        )
        unavailable_stamp = "20261228-120001-000100"
        db_fixtures.seed_records(
            self.artifacts,
            unavailable_stamp,
            [
                {
                    **_run(unavailable_stamp),
                    "profiles_seen": 0,
                    "qualified": 0,
                    "likes_sent": 0,
                    "roses_sent": 0,
                    "rose_status": "unavailable",
                    "rose_remaining": 0,
                    "rose_candidates_scanned": 0,
                    "rose_candidates_eligible": 0,
                }
            ],
        )
        failed_stamp = "20261228-120002-000100"
        db_fixtures.seed_records(
            self.artifacts,
            failed_stamp,
            [
                {
                    **_run(failed_stamp),
                    "profiles_seen": 0,
                    "qualified": 0,
                    "likes_sent": 0,
                    "roses_sent": 0,
                    "rose_status": "selection_failed",
                    "rose_remaining": 1,
                    "rose_candidates_scanned": 2,
                    "rose_candidates_eligible": 2,
                }
            ],
        )
        legacy_stamp = "20261228-120003-000100"
        _write_log(
            self.artifacts,
            legacy_stamp,
            [_profile(1, "Legacy"), _run(legacy_stamp)],
        )

        stats_data = self.client.get("/api/stats").json()
        self.assertEqual(stats_data["totals"]["runs"], 4)
        self.assertEqual(stats_data["totals"]["roses_sent"], 1)
        self.assertEqual(stats_data["totals"]["summary_roses_sent"], 1)
        self.assertEqual(stats_data["totals"]["profiles_seen"], 2)
        self.assertEqual(stats_data["totals"]["likes_sent"], 2)
        self.assertEqual(
            stats_data["breakdowns"]["rose_statuses"],
            {
                "not_attempted": 1,
                "selection_failed": 1,
                "sent": 1,
                "unavailable": 1,
            },
        )
        sent_id = f"run-{sent_stamp}"
        detail = self.client.get(f"/api/runs/{sent_id}").json()
        self.assertEqual(detail["rose"]["profile_name"], "Ilaria")
        self.assertEqual(detail["rose"]["selection"]["candidate_count"], 2)
        redacted = self.client.get(f"/api/runs/{sent_id}?redact=true").json()
        self.assertEqual(redacted["rose"]["profile_name"], "Rose profile")
        self.assertIsNone(redacted["rose"]["opener"])
        self.assertNotIn("evidence", redacted["rose"]["selection"])
        self.assertNotIn("reason", redacted["rose"]["selection"])
        failed_id = f"run-{failed_stamp}"
        failed_detail = self.client.get(f"/api/runs/{failed_id}").json()
        self.assertEqual(failed_detail["rose_status"], "selection_failed")
        self.assertIsNone(failed_detail["rose"])

        client = self._delete_client(allow_delete=True)
        self.assertEqual(client.delete(f"/api/runs/{sent_id}").status_code, 204)
        after = self.client.get("/api/stats").json()
        self.assertEqual(after["totals"]["roses_sent"], 0)
        self.assertEqual(after["totals"]["summary_roses_sent"], 0)
        self.assertEqual(
            after["breakdowns"]["rose_statuses"],
            {
                "not_attempted": 1,
                "selection_failed": 1,
                "unavailable": 1,
            },
        )
        self.assertEqual(client.get(f"/api/runs/{sent_id}").status_code, 404)

@unittest.skipUnless(HAVE_WEB_EXTRA, "web extra not installed")
class DashboardAuthApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        self.dist = self.root / "dist"
        (self.dist / "assets").mkdir(parents=True)
        (self.dist / "index.html").write_text(
            "<html><body>dashboard</body></html>", encoding="utf-8"
        )
        (self.dist / "assets" / "app.js").write_text(
            "console.log('ok');", encoding="utf-8"
        )
        self.stamp = "20261223-120000-000000"
        self.run_id = f"run-{self.stamp}"
        photo_relative = f"profile-photos/{self.run_id}/1.png"
        photo_path = self.artifacts / photo_relative
        photo_path.parent.mkdir(parents=True)
        photo_path.write_bytes(b"\x89PNG\r\n\x1a\nprofile-photo")
        profile = _profile()
        profile["photo"] = photo_relative
        self.log_path = _write_log(
            self.artifacts, self.stamp, [profile, _run(self.stamp)]
        )
        self.app = create_app(
            artifacts_dir=self.artifacts,
            dist_dir=self.dist,
            allow_delete=True,
            auth_config=TEST_AUTH,
        )
        self.base_url = "https://testserver"

    def _client(self, app=None):
        return TestClient(
            self.app if app is None else app, base_url=self.base_url
        )

    def test_unauthenticated_requests_are_rejected_and_public_routes_load(self):
        client = self._client()
        protected = (
            ("GET", "/api/stats"),
            ("GET", "/api/runs"),
            ("GET", f"/api/runs/{self.run_id}"),
            ("GET", "/api/profiles"),
            ("GET", f"/api/profiles/{self.run_id}/1"),
            ("GET", f"/api/runs/{self.run_id}/profiles/1/photo"),
            ("DELETE", f"/api/runs/{self.run_id}"),
            ("GET", "/api/unknown"),
        )
        for method, path in protected:
            with self.subTest(method=method, path=path):
                response = client.request(method, path)
                self.assertEqual(response.status_code, 401)
                self.assertNotIn("profile", response.text)
                self.assertNotIn("Ciao", response.text)

        self.assertTrue(self.log_path.exists())
        self.assertTrue(
            (self.artifacts / f"profile-photos/{self.run_id}/1.png").exists()
        )

        health = client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})

        session = client.get("/api/session")
        self.assertEqual(session.status_code, 200)
        self.assertEqual(
            session.json(),
            {"authenticated": False, "configured": True, "missing": []},
        )

        for path in ("/", "/profiles", "/assets/app.js"):
            with self.subTest(path=path):
                self.assertEqual(client.get(path).status_code, 200)

    def test_login_cookie_attributes_and_logout_lifecycle(self):
        client = self._client()

        wrong = client.post(
            "/api/login", json={"password": "not-the-password"}
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.json()["detail"], "Incorrect password")
        self.assertNotIn("set-cookie", wrong.headers)
        self.assertNotIn(TEST_PASSWORD, wrong.text)

        login = client.post(
            "/api/login", json={"password": TEST_PASSWORD}
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(
            login.json(),
            {"authenticated": True, "configured": True, "missing": []},
        )
        cookie = login.headers["set-cookie"]
        lowered = cookie.lower()
        self.assertIn(f"{SESSION_COOKIE_NAME}=", cookie)
        for attribute in (
            "httponly",
            "secure",
            "samesite=lax",
            "path=/",
            f"max-age={SESSION_TTL_SECONDS}",
        ):
            self.assertIn(attribute, lowered)
        self.assertNotIn(TEST_PASSWORD, cookie)
        self.assertNotIn(TEST_SECRET, cookie)
        self.assertNotIn(TEST_PASSWORD, login.text)
        self.assertNotIn(TEST_SECRET, login.text)

        self.assertEqual(
            client.get("/api/session").json()["authenticated"], True
        )
        stats = client.get("/api/stats")
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.json()["totals"]["runs"], 1)
        self.assertNotIn(TEST_PASSWORD, stats.text)
        self.assertNotIn(TEST_SECRET, stats.text)

        logout = client.post("/api/logout")
        self.assertEqual(logout.status_code, 204)
        self.assertIn("max-age=0", logout.headers["set-cookie"].lower())
        self.assertFalse(client.get("/api/session").json()["authenticated"])
        self.assertEqual(client.get("/api/stats").status_code, 401)

    def test_expired_and_tampered_cookies_are_rejected(self):
        client = self._client()
        expired = create_session_token(
            TEST_SECRET,
            now=time.time() - SESSION_TTL_SECONDS - 100,
        )
        tampered_source = create_session_token(TEST_SECRET)
        replacement = "1" if tampered_source[-1] == "0" else "0"
        tampered = tampered_source[:-1] + replacement
        wrong_secret = create_session_token(
            "some-other-signing-secret"
        )
        for token in (expired, tampered, wrong_secret, "not-a-token"):
            with self.subTest(token=token):
                response = client.get(
                    "/api/stats",
                    headers={
                        "Cookie": f"{SESSION_COOKIE_NAME}={token}"
                    },
                )
                self.assertEqual(response.status_code, 401)

    def test_fail_closed_when_secrets_missing(self):
        configurations = (
            (
                DashboardAuthConfig(None, None),
                ["HINGE_DASHBOARD_PASSWORD", "HINGE_DASHBOARD_SECRET"],
            ),
            (
                DashboardAuthConfig(TEST_PASSWORD, None),
                ["HINGE_DASHBOARD_SECRET"],
            ),
        )
        for config, missing in configurations:
            with self.subTest(missing=missing):
                app = create_app(
                    artifacts_dir=self.artifacts,
                    dist_dir=self.dist,
                    auth_config=config,
                )
                client = self._client(app)
                session = client.get("/api/session")
                self.assertEqual(session.status_code, 200)
                self.assertEqual(
                    session.json(),
                    {
                        "authenticated": False,
                        "configured": False,
                        "missing": missing,
                    },
                )
                self.assertEqual(client.get("/api/stats").status_code, 401)
                self.assertEqual(client.get("/api/profiles").status_code, 401)
                self.assertEqual(client.get("/api/health").status_code, 200)
                login = client.post(
                    "/api/login", json={"password": TEST_PASSWORD}
                )
                self.assertEqual(login.status_code, 401)
                self.assertNotIn("set-cookie", login.headers)
                self.assertEqual(client.get("/").status_code, 200)

    def test_failed_login_throttle_and_ip_isolation(self):
        client = self._client()
        blocked_headers = {"CF-Connecting-IP": "203.0.113.9"}
        for _ in range(5):
            response = client.post(
                "/api/login",
                json={"password": "wrong"},
                headers=blocked_headers,
            )
            self.assertEqual(response.status_code, 401)

        locked = client.post(
            "/api/login",
            json={"password": TEST_PASSWORD},
            headers=blocked_headers,
        )
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(locked.headers.get("retry-after"), "900")
        self.assertNotIn("set-cookie", locked.headers)

        other_ip = client.post(
            "/api/login",
            json={"password": TEST_PASSWORD},
            headers={"CF-Connecting-IP": "203.0.113.10"},
        )
        self.assertEqual(other_ip.status_code, 200)
        self.assertIn("set-cookie", other_ip.headers)

        reset_headers = {"CF-Connecting-IP": "203.0.113.11"}
        for _ in range(4):
            client.post(
                "/api/login",
                json={"password": "wrong"},
                headers=reset_headers,
            )
        success = client.post(
            "/api/login",
            json={"password": TEST_PASSWORD},
            headers=reset_headers,
        )
        self.assertEqual(success.status_code, 200)
        for _ in range(5):
            self.assertEqual(
                client.post(
                    "/api/login",
                    json={"password": "wrong"},
                    headers=reset_headers,
                ).status_code,
                401,
            )
        self.assertEqual(
            client.post(
                "/api/login",
                json={"password": TEST_PASSWORD},
                headers=reset_headers,
            ).status_code,
            429,
        )

    def test_allow_http_mode_uses_non_secure_cookie_local_and_secure_via_proxy(self):
        config = DashboardAuthConfig(
            password=TEST_PASSWORD, secret=TEST_SECRET, allow_http=True
        )
        app = create_app(
            artifacts_dir=self.artifacts,
            dist_dir=self.dist,
            allow_delete=False,
            auth_config=config,
        )
        local = TestClient(app, base_url="http://192.168.1.4:5535")
        login = local.post(
            "/api/login", json={"password": TEST_PASSWORD}
        )
        self.assertEqual(login.status_code, 200)
        cookie = login.headers["set-cookie"]
        self.assertIn(f"{INSECURE_SESSION_COOKIE_NAME}=", cookie)
        self.assertNotIn(SESSION_COOKIE_NAME + "=", cookie)
        self.assertNotIn("secure", cookie.lower())
        self.assertIn("httponly", cookie.lower())
        self.assertIn("samesite=lax", cookie.lower())

        self.assertEqual(
            local.get("/api/session").json()["authenticated"], True
        )
        self.assertEqual(local.get("/api/stats").status_code, 200)

        proxied = TestClient(app, base_url="http://192.168.1.4:5535")
        proxied_login = proxied.post(
            "/api/login",
            json={"password": TEST_PASSWORD},
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertEqual(proxied_login.status_code, 200)
        proxy_cookie = proxied_login.headers["set-cookie"]
        self.assertIn(f"{SESSION_COOKIE_NAME}=", proxy_cookie)
        self.assertIn("secure", proxy_cookie.lower())

        logout = local.post("/api/logout")
        self.assertEqual(logout.status_code, 204)
        self.assertFalse(local.get("/api/session").json()["authenticated"])
        self.assertEqual(local.get("/api/stats").status_code, 401)

    def test_allow_http_disabled_keeps_secure_cookie_even_on_plain_http(self):
        client = TestClient(
            create_app(
                artifacts_dir=self.artifacts,
                dist_dir=self.dist,
                auth_config=TEST_AUTH,
            ),
            base_url="http://192.168.1.4:5535",
        )
        login = client.post(
            "/api/login", json={"password": TEST_PASSWORD}
        )
        self.assertEqual(login.status_code, 200)
        cookie = login.headers["set-cookie"]
        self.assertIn(f"{SESSION_COOKIE_NAME}=", cookie)
        self.assertIn("secure", cookie.lower())

    def test_cross_origin_state_changing_requests_rejected(self):
        client = authenticated_client(self.app)
        rejected = client.delete(
            f"/api/runs/{self.run_id}",
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(rejected.status_code, 403)
        self.assertTrue(self.log_path.exists())

        rejected_login = self._client().post(
            "/api/login",
            json={"password": TEST_PASSWORD},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(rejected_login.status_code, 403)
        self.assertNotIn("set-cookie", rejected_login.headers)

        allowed = client.delete(
            f"/api/runs/{self.run_id}",
            headers={"Origin": self.base_url},
        )
        self.assertEqual(allowed.status_code, 204)
        self.assertTrue(self.log_path.exists())
        self.assertEqual(
            client.get(f"/api/runs/{self.run_id}").status_code, 404
        )


if __name__ == "__main__":
    unittest.main()
