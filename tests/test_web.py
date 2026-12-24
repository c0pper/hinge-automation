from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient

    from hinge_auto.web.app import create_app

    HAVE_WEB_EXTRA = True
except ModuleNotFoundError:  # pragma: no cover - exercised without uv extra
    HAVE_WEB_EXTRA = False


def _profile(sequence: int = 1, name: str = "Sofia") -> dict:
    return {
        "record": "profile",
        "sequence": sequence,
        "profile_name": name,
        "vitals": [{"label": "Age", "value": "30"}],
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


def _write_log(directory: Path, stamp: str, records: list[dict]) -> Path:
    path = directory / f"run-{stamp}.jsonl"
    path.write_text(
        "\n".join(json.dumps(record) for record in records) + "\n",
        encoding="utf-8",
    )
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
        self.app = create_app(artifacts_dir=self.artifacts, dist_dir=self.dist)
        self.client = TestClient(self.app)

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

    def test_redaction_on_run_detail_and_stats(self):
        _write_log(
            self.artifacts,
            "20261223-120000-000000",
            [_profile(1, "Sofia"), _run()],
        )

        plain = self.client.get("/api/runs/run-20261223-120000-000000").json()
        redacted_response = self.client.get(
            "/api/runs/run-20261223-120000-000000?redact=true"
        )
        self.assertEqual(redacted_response.status_code, 200)
        redacted = redacted_response.json()

        self.assertEqual(redacted["profiles"][0]["profile_name"], "Profile 1")
        self.assertIsNone(redacted["profiles"][0]["opener"])
        self.assertEqual(redacted["profile_counts"], plain["profile_counts"])
        self.assertEqual(redacted["summary"], plain["summary"])

        plain_stats = self.client.get("/api/stats").json()
        redacted_stats = self.client.get("/api/stats?redact=true").json()
        self.assertEqual(redacted_stats["totals"], plain_stats["totals"])
        self.assertNotIn("Sofia", json.dumps(redacted_stats))
        self.assertNotIn("Ciao!", json.dumps(redacted_stats))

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
        app = create_app(artifacts_dir=self.artifacts, dist_dir=empty_dist)
        client = TestClient(app)

        ui = client.get("/")
        self.assertEqual(ui.status_code, 503)
        self.assertIn("npm run build", ui.json()["detail"])
        self.assertEqual(client.get("/api/health").status_code, 200)
        self.assertEqual(client.get("/api/stats").status_code, 200)
        self.assertEqual(client.get("/api/unknown").status_code, 404)

    def test_new_and_appended_runs_are_visible_without_restart(self):
        self.assertEqual(self.client.get("/api/stats").json()["totals"]["runs"], 0)

        log = _write_log(
            self.artifacts,
            "20261224-120000-000000",
            [_profile(1, "Live")],
        )
        data = self.client.get("/api/stats").json()
        self.assertEqual(data["totals"]["runs"], 1)
        self.assertEqual(data["totals"]["in_progress_runs"], 1)
        self.assertEqual(data["totals"]["profiles_seen"], 1)

        with log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(_profile(2, "Live Two")) + "\n")
            handle.write(json.dumps(_run()) + "\n")
        data = self.client.get("/api/stats").json()
        self.assertEqual(data["totals"]["completed_runs"], 1)
        self.assertEqual(data["totals"]["profiles_seen"], 2)
        self.assertEqual(data["runs"][0]["state"], "completed")


if __name__ == "__main__":
    unittest.main()
