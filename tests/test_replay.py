from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from hinge_auto import ranker, replay, runner
from hinge_auto.profile import Profile, Prompt, Vital
from tests import db_fixtures
from tests.fixtures import (
    opener_examples_payload,
    sender_persona_payload,
)


def make_config(artifacts_dir: Path) -> runner.Config:
    data = {
        "qualification": {
            "model": "test-model",
            "timeout_sec": 20.0,
        },
        "compatibility": {
            "model": "test-model",
            "timeout_sec": 20.0,
            "soft": [],
        },
        "openers": opener_examples_payload(),
        "sender": sender_persona_payload(
            hooks=[
                "Ho quasi perso la coincidenza tra due voli per il poco tempo tra l'arrivo e la partenza."
            ]
        ),
        "artifacts_dir": str(artifacts_dir),
        "ranker_model": "test-model",
        "ranker_timeout_sec": 12.0,
    }
    return runner.config_from_dict(data)


def make_profile_record(
    sequence: int,
    name: str,
    *,
    status: str = "sent",
    opener: str | None = "Vecchio opener inviato",
    prompts: list[dict] | None = None,
    selected_prompt: dict | None = None,
    vitals: list[dict[str, str]] | None = None,
    ranking_reason: str = "Motivo del ranking",
) -> dict:
    if prompts is None:
        prompts = [
            {
                "kind": "text",
                "topic": "Il mio posto preferito",
                "answer": "Napoli",
            },
            {
                "kind": "text",
                "topic": "La mia domenica",
                "answer": "Dormire fino a tardi",
            },
        ]
    if selected_prompt is None:
        selected_prompt = {
            "kind": "text",
            "topic": "Il mio posto preferito",
            "answer": "Napoli",
            "options": [],
        }
    return {
        "record": "profile",
        "sequence": sequence,
        "profile_name": name,
        "vitals": vitals
        if vitals is not None
        else [
            {"label": "Age", "value": "30"},
            {"label": "Location", "value": "Napoli"},
        ],
        "prompts": prompts,
        "extraction": {"complete": True, "scrolls": 4},
        "qualification": {
            "source": "deterministic",
            "verdict": "in_campania",
            "cues": ["Location: Napoli"],
            "evidence": ["Location: Napoli"],
            "reason": "fixture",
        },
        "ranking": {
            "order": [
                {"id": "p1", "kind": "text", "topic": "Il mio posto preferito"}
            ],
            "reason": ranking_reason,
        },
        "selected_prompt": selected_prompt,
        "opener": opener,
        "status": status,
    }


def seed_db(tmp_path: Path, runs: list[tuple[str, list[dict]]]) -> tuple[Path, Path]:
    artifacts = tmp_path / "artifacts"
    for stamp, records in runs:
        db_fixtures.seed_records(artifacts, stamp, records)
    return artifacts, db_fixtures.database_path(artifacts)


def make_prompt() -> Prompt:
    return Prompt(
        kind="text",
        topic="Il mio posto preferito",
        answer="Napoli",
        options=(),
    )


def make_profile(name: str) -> Profile:
    prompt = make_prompt()
    return Profile(
        name=name,
        prompts=(prompt,),
        vitals=(Vital("Age", "30"), Vital("Location", "Napoli")),
        selected_prompt=prompt,
    ).with_selected_prompt(prompt)


def seed_single_snapshot(artifacts: Path, records: list[dict]) -> Path:
    db_fixtures.seed_records(artifacts, "20261224-100000-000000", records)
    return db_fixtures.database_path(artifacts)


class RecordingClient:
    def __init__(self, response: str) -> None:
        self.response = response
        self.calls: list[dict] = []

    def complete(
        self,
        prompt: str,
        *,
        images=(),
        model=ranker.DEFAULT_MODEL,
        timeout_sec=ranker.DEFAULT_TIMEOUT_SEC,
    ) -> str:
        self.calls.append(
            {
                "prompt": prompt,
                "images": list(images),
                "model": model,
                "timeout_sec": timeout_sec,
            }
        )
        return self.response


class FakeWriter:
    def __init__(self, openers: list[str] | None = None, error=None) -> None:
        self.openers = list(openers or [])
        self.error = error
        self.calls: list[dict] = []

    def write_opener(
        self,
        profile,
        prompt=None,
        photo_description: str = "",
        inspiration=(),
        *,
        sender=None,
        ranking_reason: str = "",
        photo_path: str = "",
    ) -> str:
        self.calls.append(
            {
                "profile": profile,
                "prompt": prompt,
                "photo_description": photo_description,
                "inspiration": list(inspiration),
                "sender": sender,
                "ranking_reason": ranking_reason,
                "photo_path": photo_path,
            }
        )
        if self.error is not None:
            raise self.error
        if self.openers:
            return self.openers.pop(0)
        return "Challenger opener"


class ReplaySelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)

    def test_selects_latest_seven_complete_sent_profiles(self):
        older_records = [
            make_profile_record(1, "OldA"),
            make_profile_record(2, "OldB"),
        ]
        newer_records = [
            make_profile_record(1, "New1"),
            make_profile_record(2, "New2"),
            make_profile_record(3, "New3"),
            make_profile_record(
                4,
                "Unresolvable",
                selected_prompt={
                    "kind": "text",
                    "topic": "Topic assente",
                    "answer": "x",
                    "options": [],
                },
            ),
            make_profile_record(5, "New5"),
            make_profile_record(6, "Incomplete", prompts=[]),
            make_profile_record(7, "New7"),
            make_profile_record(8, "Skipped", status="skipped"),
            make_profile_record(9, "New9"),
            make_profile_record(10, "Unsent", status="limit_reached"),
        ]
        _, db_path = seed_db(
            self.tmp_path,
            [
                ("20261223-100000-000000", older_records),
                ("20261224-100000-000000", newer_records),
            ],
        )
        before = db_path.read_bytes()
        conn = replay.open_snapshot(db_path)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM profiles")
            selected = replay.select_replay_profiles(conn, count=7)
        finally:
            conn.close()
        self.assertEqual(
            [record.profile_name for record in selected],
            ["New9", "New7", "New5", "New3", "New2", "New1", "OldB"],
        )
        self.assertEqual(db_path.read_bytes(), before)

    def test_fewer_than_requested_reports_shortfall_and_no_source_write(self):
        artifacts, db_path = seed_db(
            self.tmp_path,
            [("20261224-100000-000000", [make_profile_record(1, "Only")])],
        )
        config = make_config(artifacts)
        before = db_path.read_bytes()
        writer = FakeWriter(["Challenger solo"])
        result = replay.run_replay(
            db_path,
            config,
            count=7,
            writer=writer,
            timestamp="20261228-120000-000000",
        )
        self.assertEqual(result.selected_count, 1)
        self.assertEqual(result.shortfall, 6)
        self.assertTrue(result.review_path.is_file())
        self.assertTrue(result.key_path.is_file())
        self.assertTrue(result.review_path.is_relative_to(artifacts.resolve()))
        self.assertEqual(db_path.read_bytes(), before)
        self.assertEqual(len(writer.calls), 1)

    def test_no_eligible_profiles_fails_before_model_call(self):
        artifacts, db_path = seed_db(
            self.tmp_path,
            [
                (
                    "20261224-100000-000000",
                    [
                        make_profile_record(1, "Skipped", status="skipped"),
                        make_profile_record(
                            2, "No prompts", prompts=[]
                        ),
                    ],
                )
            ],
        )
        config = make_config(artifacts)

        class ExplodingWriter:
            def write_opener(self, *args, **kwargs):
                raise AssertionError("writer must not be called")

        with self.assertRaisesRegex(replay.ReplayError, "no eligible"):
            replay.run_replay(
                db_path,
                config,
                writer=ExplodingWriter(),
                output_dir=artifacts / "replay",
            )
        self.assertFalse((artifacts / "replay").exists())


class ReplayChallengerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)

    def test_challenger_receives_full_context_hooks_and_no_old_opener(self):
        record = make_profile_record(
            1,
            "Sofia",
            opener="Vecchio opener da non mostrare",
            ranking_reason="Motivo molto specifico",
            vitals=[
                {"label": "Age", "value": "29"},
                {"label": "Location", "value": "Napoli"},
            ],
        )
        artifacts, db_path = seed_db(
            self.tmp_path, [("20261224-100000-000000", [record])]
        )
        config = make_config(artifacts)
        client = RecordingClient(json.dumps({"opener": "Nuovo opener"}))
        writer = ranker.ProfileRanker(
            client, model="test-model", timeout_sec=12.0
        )
        result = replay.run_replay(
            db_path,
            config,
            writer=writer,
            rng=lambda: 0,
            timestamp="20261228-120000-000000",
        )
        self.assertEqual(result.pairs[0].challenger_opener, "Nuovo opener")
        self.assertEqual(len(client.calls), 1)
        call = client.calls[0]
        self.assertEqual(call["images"], [])
        self.assertEqual(call["model"], "test-model")
        self.assertEqual(call["timeout_sec"], 12.0)
        prompt = call["prompt"]
        self.assertIn("Sofia", prompt)
        self.assertIn("La mia domenica", prompt)
        self.assertIn("Dormire fino a tardi", prompt)
        self.assertIn("Motivo molto specifico", prompt)
        self.assertIn(
            "Ho quasi perso la coincidenza tra due voli per il poco tempo "
            "tra l'arrivo e la partenza.",
            prompt,
        )
        self.assertIn("Bel maglione bro", prompt)
        self.assertIn('"selected": true', prompt)
        self.assertNotIn("Vecchio opener da non mostrare", prompt)

    def test_photo_prompt_uses_recorded_description_without_screenshot(self):
        record = make_profile_record(
            1,
            "PhotoProfile",
            prompts=[
                {
                    "kind": "photo",
                    "topic": "La mia uniforme",
                    "answer": "",
                    "options": [],
                }
            ],
            selected_prompt={
                "kind": "photo",
                "topic": "La mia uniforme",
                "photo_description": "Foto al supermercato con cappello nero.",
            },
        )
        artifacts, db_path = seed_db(
            self.tmp_path, [("20261224-100000-000000", [record])]
        )
        config = make_config(artifacts)
        client = RecordingClient(json.dumps({"opener": "Che cappello"}))
        writer = ranker.ProfileRanker(client)
        replay.run_replay(
            db_path,
            config,
            writer=writer,
            rng=lambda: 0,
            timestamp="20261228-120000-000000",
        )
        self.assertEqual(client.calls[0]["images"], [])
        self.assertIn(
            "Foto al supermercato con cappello nero.",
            client.calls[0]["prompt"],
        )

    def test_invalid_challenger_fails_without_output_or_fallback(self):
        artifacts, db_path = seed_db(
            self.tmp_path,
            [("20261224-100000-000000", [make_profile_record(1, "Sofia")])],
        )
        config = make_config(artifacts)
        for response in (
            json.dumps({"opener": ""}),
            json.dumps({"opener": "a" * 256}),
            json.dumps({"opener": "Ciao {name}"}),
        ):
            with self.subTest(response=response):
                client = RecordingClient(response)
                writer = ranker.ProfileRanker(client)
                output_dir = artifacts / "replay-invalid"
                with self.assertRaises(replay.ReplayError):
                    replay.run_replay(
                        db_path,
                        config,
                        writer=writer,
                        output_dir=output_dir,
                    )
                self.assertFalse(output_dir.exists())

    def test_default_writer_is_uncached_profile_ranker(self):
        artifacts, _ = seed_db(
            self.tmp_path,
            [("20261224-100000-000000", [make_profile_record(1, "Sofia")])],
        )
        config = make_config(artifacts)
        writer = replay._writer_for_config(config)
        self.assertIsInstance(writer, ranker.ProfileRanker)
        self.assertEqual(writer.model, "test-model")
        self.assertEqual(writer.timeout_sec, 12.0)
        self.assertNotIn("result_cache", replay.__dict__)


class ReplayOutputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)
        self.record_a = replay.ReplayProfile(
            run_id="run-20261224-100000-000000",
            sequence=1,
            profile_name="Sofia",
            profile=make_profile("Sofia"),
            selected_prompt=make_prompt(),
            selected_prompt_payload={
                "kind": "text",
                "topic": "Il mio posto preferito",
                "answer": "Napoli",
                "options": [],
            },
            ranking_reason="Motivo",
            photo_description="",
            historical_opener="Vecchio A",
        )
        self.record_b = replay.ReplayProfile(
            run_id="run-20261224-100000-000000",
            sequence=2,
            profile_name="Giulia",
            profile=make_profile("Giulia"),
            selected_prompt=make_prompt(),
            selected_prompt_payload={
                "kind": "text",
                "topic": "Il mio posto preferito",
                "answer": "Napoli",
                "options": [],
            },
            ranking_reason="Motivo",
            photo_description="",
            historical_opener="Vecchio B",
        )

    def test_blind_pairs_randomized_and_key_maps_sides(self):
        writer = FakeWriter(["Nuovo A", "Nuovo B"])
        config = make_config(self.tmp_path / "artifacts")
        choices = iter([0, 1])
        pairs = replay.build_replay_pairs(
            [self.record_a, self.record_b],
            config,
            writer,
            rng=lambda: next(choices),
        )
        self.assertEqual(pairs[0].historical_side, "A")
        self.assertEqual(pairs[0].challenger_side, "B")
        self.assertEqual(pairs[1].historical_side, "B")
        self.assertEqual(pairs[1].challenger_side, "A")
        self.assertFalse(pairs[0].hook_copy_flagged)
        self.assertFalse(pairs[1].hook_copy_flagged)
        review = replay.render_review_sheet(pairs)
        self.assertIn("**A:** Vecchio A", review)
        self.assertIn("**B:** Nuovo A", review)
        self.assertIn("**A:** Nuovo B", review)
        self.assertIn("**B:** Vecchio B", review)
        self.assertEqual(review.count("Scelta (A/B):"), 2)
        self.assertEqual(review.count("Nota:"), 2)
        self.assertNotIn("historical", review.casefold())
        self.assertNotIn("challenger", review.casefold())
        self.assertNotIn("winner", review.casefold())
        self.assertNotIn("threshold", review.casefold())
        key_payload = json.loads(
            replay.render_answer_key(
                pairs, generated_at="2026-12-28T12:00:00", ranker_model="m"
            )
        )
        self.assertEqual(key_payload["pairs"][0]["run_id"], self.record_a.run_id)
        self.assertEqual(key_payload["pairs"][0]["sequence"], 1)
        self.assertEqual(key_payload["pairs"][0]["historical_side"], "A")
        self.assertEqual(
            key_payload["pairs"][0]["challenger_side"], "B"
        )
        self.assertEqual(
            key_payload["pairs"][0]["historical_opener"], "Vecchio A"
        )
        self.assertEqual(
            key_payload["pairs"][0]["challenger_opener"], "Nuovo A"
        )
        self.assertEqual(key_payload["pairs"][1]["historical_side"], "B")
        self.assertEqual(
            key_payload["pairs"][1]["challenger_opener"], "Nuovo B"
        )

    def test_hook_overlap_flags_verbatim_and_near_verbatim(self):
        hook = (
            "Il mio modo di staccare dal lavoro passa spesso dalla cucina. "
            "Almeno lì i sistemi li assaggio."
        )
        exact = replay.measure_hook_overlap(hook, [hook])
        self.assertTrue(exact["flagged"])
        self.assertEqual(exact["score"], 1.0)
        near = replay.measure_hook_overlap(
            hook.replace(".", ","), [hook]
        )
        self.assertTrue(near["flagged"])
        self.assertEqual(near["score"], 1.0)
        rewritten = replay.measure_hook_overlap(
            "Vacanza con orologio lasciato a tavola: io però il riposo lo "
            "misuro in cucina, dove i sistemi si assaggiano.",
            [hook],
        )
        self.assertFalse(rewritten["flagged"])
        self.assertLess(rewritten["score"], replay.HOOK_COPY_THRESHOLD)
        unrelated = replay.measure_hook_overlap("Bel maglione bro", [hook])
        self.assertFalse(unrelated["flagged"])
        self.assertEqual(unrelated["score"], 0.0)

    def test_answer_key_summary_counts_hook_copy_flags(self):
        config = make_config(self.tmp_path / "artifacts")
        hook = config.sender.hooks[0]
        writer = FakeWriter([hook])
        pairs = replay.build_replay_pairs(
            [self.record_a], config, writer, rng=lambda: 0
        )
        self.assertTrue(pairs[0].hook_copy_flagged)
        self.assertGreaterEqual(
            pairs[0].hook_overlap_score, replay.HOOK_COPY_THRESHOLD
        )
        key_payload = json.loads(
            replay.render_answer_key(
                pairs, generated_at="2026-12-28T12:00:00", ranker_model="m"
            )
        )
        self.assertEqual(key_payload["summary"]["pairs"], 1)
        self.assertEqual(key_payload["summary"]["hook_copy_flags"], 1)
        self.assertTrue(key_payload["pairs"][0]["hook_copy_flagged"])
        self.assertEqual(
            key_payload["pairs"][0]["hook_overlap_hook"], hook
        )

    def test_output_dir_defaults_inside_artifacts_and_rejects_outside(self):
        artifacts = self.tmp_path / "artifacts"
        default = replay.resolve_output_dir(
            artifacts, timestamp="20261228-120000-000000"
        )
        self.assertEqual(
            default,
            artifacts.resolve() / "opener-replay" / "20261228-120000-000000",
        )
        with self.assertRaisesRegex(replay.ReplayError, "inside artifacts"):
            replay.resolve_output_dir(
                artifacts, self.tmp_path / "outside"
            )
        inside = replay.resolve_output_dir(
            artifacts, artifacts / "custom"
        )
        self.assertEqual(inside, (artifacts / "custom").resolve())
        writer = FakeWriter(["Challenger"])
        config = make_config(artifacts)
        result = replay.run_replay(
            seed_single_snapshot(
                artifacts, [make_profile_record(1, "Sofia")]
            ),
            config,
            count=1,
            writer=writer,
            output_dir=artifacts / "custom",
        )
        self.assertTrue(result.review_path.is_file())
        self.assertTrue(result.key_path.is_file())
        self.assertTrue(result.review_path.is_relative_to(artifacts.resolve()))


if __name__ == "__main__":
    unittest.main()
