from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from hinge_auto import audit_log, location, profile as profile_mod, ranker as ranker_mod


class AuditLogWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts_dir = Path(self.tmp.name) / "artifacts"

    @staticmethod
    def profile_payload(status: str = "sent") -> dict:
        return {
            "record": "profile",
            "sequence": 1,
            "profile_name": "Sofia",
            "vitals": [{"label": "Age", "value": "28"}],
            "prompts": [],
            "extraction": {"complete": True, "scrolls": 2},
            "qualification": None,
            "compatibility": None,
            "ranking": None,
            "selected_prompt": None,
            "opener": "perché",
            "status": status,
        }

    @staticmethod
    def rose_payload(status: str = "sent") -> dict:
        return {
            "record": "rose",
            "sequence": 1,
            "profile_name": "Ilaria",
            "card_index": 2,
            "status": status,
            "extraction": {"complete": True, "scrolls": 3},
            "vitals": [{"label": "Lives in", "value": "Napoli"}],
            "prompts": [
                {
                    "kind": "text",
                    "topic": "First round is on me if",
                    "answer": "Fingi di farmi una proposta.",
                }
            ],
            "qualification": None,
            "selection": {
                "selected_id": "c2",
                "order": ["c2", "c1"],
                "evidence": ["Shared humor"],
                "reason": "Most compatible.",
                "candidate_count": 2,
            },
            "ranking": None,
            "selected_prompt": None,
            "opener": "Ciao!",
        }

    @staticmethod
    def run_payload() -> dict:
        return {
            "record": "run",
            "profiles_seen": 1,
            "qualified": 1,
            "skipped": 0,
            "likes_sent": 1,
            "stop_reason": "max_likes_reached",
            "screenshot_path": None,
        }

    def test_writes_profile_and_run_records_to_database_atomically(self):
        writer = audit_log.AuditLogWriter(
            self.artifacts_dir, timestamp="20261223-120000-123456"
        )
        self.assertEqual(
            writer.run_id, "run-20261223-120000-123456"
        )
        self.assertEqual(
            writer.database_path, str(self.artifacts_dir / "hinge.db")
        )
        self.assertFalse(self.artifacts_dir.exists())
        self.assertFalse(writer.written)

        self.assertTrue(writer.write(self.profile_payload()))
        self.assertTrue(writer.write(self.rose_payload()))
        self.assertTrue(writer.write(self.run_payload()))
        writer.close()

        self.assertTrue(writer.written)
        self.assertEqual(list(self.artifacts_dir.glob("run-*.jsonl")), [])
        self.assertTrue((self.artifacts_dir / "hinge.db").exists())
        from hinge_auto import stats

        run = stats.StatsScanner(self.artifacts_dir).get_run(
            "run-20261223-120000-123456",
            now=datetime(2026, 12, 23, 12, 1, 0),
        )
        self.assertIsNotNone(run)
        assert run is not None
        self.assertEqual(run["state"], "completed")
        self.assertEqual(run["summary"]["likes_sent"], 1)
        self.assertEqual(run["profiles"][0]["profile_name"], "Sofia")
        self.assertEqual(run["profiles"][0]["opener"], "perché")
        from hinge_auto import db as db_mod, storage

        conn = db_mod.open_database(
            self.artifacts_dir / "hinge.db", create=False, readonly=True
        )
        assert conn is not None
        roses = storage.fetch_roses_by_run(conn)["run-20261223-120000-123456"]
        conn.close()
        self.assertEqual(roses[0]["profile_name"], "Ilaria")
        self.assertEqual(roses[0]["selection"]["reason"], "Most compatible.")
        self.assertEqual(roses[0]["status"], "sent")

    def test_written_is_exposed_only_after_first_successful_write(self):
        writer = audit_log.AuditLogWriter(
            self.artifacts_dir, timestamp="20261223-120000-000001"
        )
        self.assertFalse(writer.written)
        self.assertFalse(self.artifacts_dir.exists())

        self.assertTrue(writer.write(self.run_payload()))
        self.assertTrue(writer.written)
        self.assertTrue(
            Path(writer.database_path).exists()
        )
        writer.close()

    def test_failure_warns_to_stderr_at_most_once_without_raising(self):
        self.artifacts_dir.write_text("not a directory", encoding="utf-8")
        stderr = io.StringIO()
        writer = audit_log.AuditLogWriter(
            self.artifacts_dir, timestamp="20261223-120000-000002"
        )
        with contextlib.redirect_stderr(stderr):
            self.assertFalse(writer.write(self.profile_payload()))
            self.assertFalse(writer.write(self.run_payload()))
        self.assertEqual(stderr.getvalue().count("warning:"), 1)
        self.assertFalse(writer.written)

    def test_open_failure_warns_once_and_stops_further_attempts(self):
        warnings: list[str] = []
        calls: list[tuple] = []

        def failing_open(*args, **kwargs):
            calls.append(args)
            raise OSError("disk full")

        writer = audit_log.AuditLogWriter(
            self.artifacts_dir,
            timestamp="20261223-120000-000003",
            warn=warnings.append,
        )
        with mock.patch("builtins.open", side_effect=failing_open):
            with mock.patch(
                "hinge_auto.db.open_database",
                side_effect=OSError("disk full"),
            ) as open_database:
                self.assertFalse(writer.write(self.profile_payload()))
                self.assertFalse(writer.write(self.run_payload()))
        self.assertEqual(open_database.call_count, 1)
        self.assertEqual(len(warnings), 1)
        self.assertFalse(writer.written)
        self.assertFalse(self.artifacts_dir.exists())

    def test_serialization_failure_disables_before_creating_file(self):
        warnings: list[str] = []
        writer = audit_log.AuditLogWriter(
            self.artifacts_dir,
            timestamp="20261223-120000-000004",
            warn=warnings.append,
        )
        self.assertFalse(writer.write({"record": "bad", "value": object()}))
        self.assertFalse(writer.write(self.profile_payload()))
        self.assertEqual(len(warnings), 1)
        self.assertFalse(writer.written)
        self.assertFalse(self.artifacts_dir.exists())


def _qualification(qualified: bool = True) -> location.QualificationResult:
    return location.QualificationResult(
        qualified=qualified,
        source="deterministic",
        verdict="in_campania" if qualified else "not_campania",
        cues=(
            location.Cue("strong_positive", "lives_in", "Lives in: Napoli"),
        )
        if qualified
        else (),
        evidence=("Lives in: Napoli",) if qualified else (),
        reason="Test qualifier reason.",
    )


class ProfileAuditRecordTests(unittest.TestCase):
    def test_sent_record_contains_all_reached_fields(self):
        text_prompt = profile_mod.Prompt(
            kind="text",
            topic="Il mio posto preferito",
            answer="Sono curiosa.",
        )
        option_prompt = profile_mod.Prompt(
            kind="option",
            topic="Due verità",
            options=("Amo la cucina", "Ho un gatto"),
        )
        profile = profile_mod.Profile(
            name="Sofia",
            prompts=(text_prompt, option_prompt),
            vitals=(
                profile_mod.Vital("Age", "28"),
                profile_mod.Vital("Lives in", "Napoli"),
            ),
        )
        record = audit_log.build_profile_record(
            sequence=2, profile=profile, complete=True, scrolls=3
        )
        record.set_qualification(_qualification())
        result = ranker_mod.RankingResult(
            selected_id="p1",
            order=("p1", "p2"),
            reason="Best conversation starter.",
        )
        record.set_ranking(
            result, ranker_mod.build_candidates(profile)
        )
        record.set_selected_prompt(text_prompt)
        record.opener = "Ma sei mio padre"
        self.assertEqual(
            record.to_dict("sent"),
            {
                "record": "profile",
                "sequence": 2,
                "profile_name": "Sofia",
                "vitals": [
                    {"label": "Age", "value": "28"},
                    {"label": "Lives in", "value": "Napoli"},
                ],
                "prompts": [
                    {
                        "kind": "text",
                        "topic": "Il mio posto preferito",
                        "answer": "Sono curiosa.",
                    },
                    {
                        "kind": "option",
                        "topic": "Due verità",
                        "options": ["Amo la cucina", "Ho un gatto"],
                    },
                ],
                "extraction": {"complete": True, "scrolls": 3},
                "qualification": {
                    "source": "deterministic",
                    "verdict": "in_campania",
                    "cues": ["Lives in: Napoli"],
                    "evidence": ["Lives in: Napoli"],
                    "reason": "Test qualifier reason.",
                },
                "compatibility": None,
                "ranking": {
                    "order": [
                        {
                            "id": "p1",
                            "kind": "text",
                            "topic": "Il mio posto preferito",
                            "answer": "Sono curiosa.",
                        },
                        {
                            "id": "p2",
                            "kind": "option",
                            "topic": "Due verità",
                            "options": ["Amo la cucina", "Ho un gatto"],
                        },
                    ],
                    "reason": "Best conversation starter.",
                },
                "selected_prompt": {
                    "kind": "text",
                    "topic": "Il mio posto preferito",
                    "answer": "Sono curiosa.",
                    "options": [],
                },
                "opener": "Ma sei mio padre",
                "status": "sent",
            },
        )

    def test_skipped_record_leaves_unreached_stages_null(self):
        first_prompt = profile_mod.Prompt(
            kind="option",
            topic="Due verità",
            options=("Amo la cucina", "Ho un gatto"),
        )
        profile = profile_mod.Profile(
            name="Alex",
            prompts=(first_prompt,),
            vitals=(profile_mod.Vital("Lives in", "Milano"),),
        )
        record = audit_log.build_profile_record(
            sequence=1, profile=profile, complete=False, scrolls=5
        )
        record.set_qualification(_qualification(qualified=False))
        data = record.to_dict("skipped")
        self.assertIsNone(data["compatibility"])
        self.assertIsNone(data["ranking"])
        self.assertIsNone(data["selected_prompt"])
        self.assertIsNone(data["opener"])
        self.assertEqual(data["status"], "skipped")
        self.assertEqual(data["profile_name"], "Alex")
        self.assertEqual(
            data["prompts"],
            [
                {
                    "kind": "option",
                    "topic": "Due verità",
                    "options": ["Amo la cucina", "Ho un gatto"],
                }
            ],
        )
        self.assertEqual(data["extraction"], {"complete": False, "scrolls": 5})
        self.assertEqual(data["qualification"]["verdict"], "not_campania")
        self.assertEqual(data["qualification"]["cues"], [])

    def test_compatibility_records_hard_rule_and_model_fields(self):
        from hinge_auto import compatibility

        profile = profile_mod.Profile(
            name="Sofia",
            prompts=(
                profile_mod.Prompt(
                    kind="text",
                    topic="Il mio posto preferito",
                    answer="Sono curiosa.",
                ),
            ),
            vitals=(profile_mod.Vital("Drugs", "Yes"),),
        )
        record = audit_log.build_profile_record(
            sequence=1, profile=profile, complete=True, scrolls=0
        )
        hard = compatibility.CompatibilityResult(
            source="hard_rule",
            verdict="incompatible",
            evidence=("Drugs: Yes",),
            reason="Substance-use hard rule rejected the profile: Drugs: Yes",
        )
        record.set_compatibility(hard)
        hard_data = record.to_dict("skipped")
        self.assertEqual(
            hard_data["compatibility"],
            {
                "source": "hard_rule",
                "verdict": "incompatible",
                "evidence": ["Drugs: Yes"],
                "reason": "Substance-use hard rule rejected the profile: Drugs: Yes",
            },
        )
        self.assertEqual(
            hard_data["prompts"],
            [
                {
                    "kind": "text",
                    "topic": "Il mio posto preferito",
                    "answer": "Sono curiosa.",
                }
            ],
        )
        self.assertIsNone(hard_data["ranking"])
        self.assertIsNone(hard_data["selected_prompt"])
        model = compatibility.CompatibilityResult(
            source="model",
            verdict="unclear",
            evidence=("Nearby", "Sparse prompts"),
            reason="Insufficient information.",
        )
        record.set_compatibility(model)
        model_data = record.to_dict("skipped")
        self.assertEqual(
            model_data["compatibility"],
            {
                "source": "model",
                "verdict": "unclear",
                "evidence": ["Nearby", "Sparse prompts"],
                "reason": "Insufficient information.",
            },
        )

    def test_failure_stop_record_preserves_only_reached_stages(self):
        prompt = profile_mod.Prompt(
            kind="text", topic="Weekend plans", answer="I love hiking."
        )
        profile = profile_mod.Profile(
            name="Sofia", prompts=(prompt,), vitals=()
        )
        record = audit_log.build_profile_record(
            sequence=1, profile=profile, complete=True, scrolls=0
        )
        record.set_qualification(_qualification())

        ranking_failed = record.to_dict("ranking_failed")
        self.assertIsNotNone(ranking_failed["qualification"])
        self.assertIsNone(ranking_failed["ranking"])
        self.assertIsNone(ranking_failed["selected_prompt"])
        self.assertIsNone(ranking_failed["opener"])
        self.assertEqual(ranking_failed["status"], "ranking_failed")

        result = ranker_mod.RankingResult(
            selected_id="p1", order=("p1",), reason="Reason."
        )
        record.set_ranking(result, ranker_mod.build_candidates(profile))
        record.set_selected_prompt(prompt)
        opener_failed = record.to_dict("opener_generation_failed")
        self.assertIsNotNone(opener_failed["ranking"])
        self.assertIsNotNone(opener_failed["selected_prompt"])
        self.assertIsNone(opener_failed["opener"])
        self.assertEqual(opener_failed["status"], "opener_generation_failed")

    def test_photo_prompt_record_uses_description_without_screenshot_path(
        self,
    ):
        photo_prompt = profile_mod.Prompt(
            kind="photo",
            topic="La mia foto",
            screenshot_path="/tmp/secret/photo-prompt-1.png",
        )
        profile = profile_mod.Profile(
            name="Sofia", prompts=(photo_prompt,), vitals=()
        )
        record = audit_log.build_profile_record(
            sequence=1, profile=profile, complete=True, scrolls=1
        )
        record.set_qualification(_qualification())
        result = ranker_mod.RankingResult(
            selected_id="p1",
            order=("p1",),
            reason="Only photo.",
            photo_description="Una spiaggia al tramonto.",
        )
        record.set_ranking(
            result,
            ranker_mod.build_candidates(
                profile, {"La mia foto": photo_prompt.screenshot_path}
            ),
        )
        record.set_selected_prompt(photo_prompt, result.photo_description)
        record.opener = "Bel tramonto"
        data = record.to_dict("sent")
        self.assertEqual(
            data["selected_prompt"],
            {
                "kind": "photo",
                "topic": "La mia foto",
                "photo_description": "Una spiaggia al tramonto.",
            },
        )
        self.assertEqual(
            data["ranking"]["order"][0]["photo_description"],
            "Una spiaggia al tramonto.",
        )
        self.assertEqual(
            data["prompts"],
            [{"kind": "photo", "topic": "La mia foto"}],
        )
        serialized = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("photo-prompt-1.png", serialized)
        self.assertNotIn("/tmp/secret", serialized)
        self.assertNotIn("screenshot_path", serialized)
        self.assertNotIn("screenshot_path", json.dumps(data["prompts"]))

    def test_photo_reference_serialized_only_when_saved(self):
        profile = profile_mod.Profile(
            name="Sofia",
            prompts=(profile_mod.Prompt(kind="text", topic="Topic"),),
            vitals=(profile_mod.Vital("Age", "28"),),
        )
        without = audit_log.build_profile_record(
            sequence=1, profile=profile, complete=True, scrolls=2
        ).to_dict("skipped")
        self.assertNotIn("photo", without)
        with_photo = audit_log.build_profile_record(
            sequence=1,
            profile=profile,
            complete=True,
            scrolls=2,
            photo="profile-photos/run-1/1.png",
        ).to_dict("skipped")
        self.assertEqual(
            with_photo["photo"], "profile-photos/run-1/1.png"
        )
        self.assertEqual(
            {key: value for key, value in with_photo.items() if key != "photo"},
            without,
        )


class RoseAuditRecordTests(unittest.TestCase):
    def test_sent_rose_record_includes_selection_and_reached_fields(self):
        from hinge_auto import compatibility

        prompt = profile_mod.Prompt(
            kind="text",
            topic="First round is on me if",
            answer="Fingi di farmi una proposta.",
        )
        profile = profile_mod.Profile(
            name="Ilaria",
            prompts=(prompt,),
            vitals=(
                profile_mod.Vital("Age", "30"),
                profile_mod.Vital("Lives in", "Napoli"),
            ),
        )
        record = audit_log.build_rose_record(
            sequence=1,
            profile=profile,
            card_index=2,
            complete=True,
            scrolls=4,
        )
        record.set_qualification(_qualification())
        record.set_selection(
            compatibility.StandoutSelectionResult(
                selected_id="c2",
                order=("c2", "c1"),
                evidence=("Shared humor", "Local"),
                reason="Most compatible.",
            ),
            candidate_count=3,
        )
        result = ranker_mod.RankingResult(
            selected_id="p1",
            order=("p1",),
            reason="Best conversation starter.",
        )
        record.set_ranking(result, ranker_mod.build_candidates(profile))
        record.set_selected_prompt(prompt)
        record.opener = "Sei pronta per il bucaneve?"
        self.assertEqual(
            record.to_dict("sent"),
            {
                "record": "rose",
                "sequence": 1,
                "profile_name": "Ilaria",
                "card_index": 2,
                "status": "sent",
                "extraction": {"complete": True, "scrolls": 4},
                "vitals": [
                    {"label": "Age", "value": "30"},
                    {"label": "Lives in", "value": "Napoli"},
                ],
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
                    "evidence": ["Lives in: Napoli"],
                    "reason": "Test qualifier reason.",
                },
                "selection": {
                    "selected_id": "c2",
                    "order": ["c2", "c1"],
                    "evidence": ["Shared humor", "Local"],
                    "reason": "Most compatible.",
                    "candidate_count": 3,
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
                    "reason": "Best conversation starter.",
                },
                "selected_prompt": {
                    "kind": "text",
                    "topic": "First round is on me if",
                    "answer": "Fingi di farmi una proposta.",
                    "options": [],
                },
                "opener": "Sei pronta per il bucaneve?",
            },
        )

    def test_failed_rose_record_preserves_only_reached_fields(self):
        prompt = profile_mod.Prompt(
            kind="text", topic="First round", answer="Answer."
        )
        profile = profile_mod.Profile(
            name="Ilaria", prompts=(prompt,), vitals=()
        )
        record = audit_log.build_rose_record(
            profile=profile, card_index=0, complete=False, scrolls=2
        )
        record.set_qualification(_qualification())
        data = record.to_dict("ranking_failed")
        self.assertEqual(data["status"], "ranking_failed")
        self.assertIsNone(data["selection"])
        self.assertIsNone(data["ranking"])
        self.assertIsNone(data["selected_prompt"])
        self.assertIsNone(data["opener"])

    def test_malformed_rose_normalization_is_lenient(self):
        from hinge_auto import stats

        normalized = stats._normalize_rose_record(
            {
                "record": "rose",
                "profile_name": 123,
                "card_index": True,
                "selection": {"order": "bad", "evidence": [1, "ok"]},
                "extraction": "bad",
                "prompts": "bad",
                "vitals": [{"label": "Age", "value": 30}, "bad"],
                "ranking": "bad",
            }
        )
        self.assertEqual(normalized["sequence"], 1)
        self.assertEqual(normalized["profile_name"], "")
        self.assertIsNone(normalized["card_index"])
        self.assertEqual(normalized["selection"]["order"], [])
        self.assertEqual(normalized["selection"]["evidence"], ["ok"])
        self.assertEqual(normalized["extraction"], {"complete": False, "scrolls": 0})
        self.assertEqual(normalized["prompts"], [])
        self.assertEqual(normalized["vitals"], [{"label": "Age", "value": ""}])
        self.assertIsNone(normalized["ranking"])
        self.assertEqual(normalized["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
