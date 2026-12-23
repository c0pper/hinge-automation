from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from hinge_auto import location, openers
from hinge_auto import profile as profile_mod
from hinge_auto import ranker, runner
from tests.fixtures import (
    FakeRanker,
    opener_example,
    opener_examples,
    option_prompt_nodes,
    photo_prompt_nodes,
    scroll_snapshot,
    sender_persona,
    text_prompt_nodes,
    video_card_nodes,
    vitals_nodes,
)


def sample_profile() -> profile_mod.Profile:
    nodes = scroll_snapshot(
        [
            *vitals_nodes([("Age", "28"), ("Job", "Engineer")], y=600),
            *text_prompt_nodes(
                "Il mio posto preferito", "Sono curiosa e amo viaggiare.", y=800
            ),
            *option_prompt_nodes(
                "Due verità", ["Ho vissuto a Roma", "So suonare il piano"], y=1000
            ),
            *photo_prompt_nodes("La mia foto preferita", name="Sofia", y=1300),
            *video_card_nodes("Clip da escludere", name="Sofia", y=1600),
        ],
        name="Sofia",
    )
    extracted = profile_mod.extract_profile(nodes)
    prompts = tuple(
        prompt.__class__(
            kind=prompt.kind,
            topic=prompt.topic,
            answer=prompt.answer,
            options=prompt.options,
            anchor=prompt.anchor,
            photo_index=prompt.photo_index,
            screenshot_path="/tmp/photo-1.png" if prompt.kind == "photo" else "",
        )
        for prompt in extracted.prompts
    )
    return profile_mod.Profile(
        name=extracted.name,
        topic=extracted.topic,
        detail=extracted.detail,
        visible_text=extracted.visible_text,
        prompts=prompts,
        vitals=extracted.vitals,
    )


class FakeClient:
    def __init__(self, response="", *, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def complete(self, prompt, *, images=(), model=ranker.DEFAULT_MODEL, timeout_sec=60.0):
        self.calls.append(
            {
                "prompt": prompt,
                "images": list(images),
                "model": model,
                "timeout_sec": timeout_sec,
            }
        )
        if self.error is not None:
            raise self.error
        return self.response


class CandidateTests(unittest.TestCase):
    def test_candidates_include_text_option_photo_and_exclude_video(self):
        candidates = ranker.build_candidates(sample_profile())
        self.assertEqual([c.id for c in candidates], ["p1", "p2", "p3"])
        self.assertEqual([c.kind for c in candidates], ["text", "option", "photo"])
        self.assertEqual(candidates[0].topic, "Il mio posto preferito")
        self.assertEqual(
            candidates[1].options, ("Ho vissuto a Roma", "So suonare il piano")
        )
        self.assertEqual(candidates[2].photo_path, "/tmp/photo-1.png")
        self.assertFalse(any("Clip da escludere" in c.topic for c in candidates))
        payload = [c.to_dict() for c in candidates]
        self.assertEqual(payload[1]["options"], ["Ho vissuto a Roma", "So suonare il piano"])
        self.assertTrue(payload[2]["photo_attached"])
        self.assertNotIn("photo_attached", payload[0])


class ResultValidationTests(unittest.TestCase):
    ids = ["p1", "p2", "p3"]

    def test_valid_selection_parses(self):
        raw = json.dumps(
            {
                "order": ["p2", "p1", "p3"],
                "selected": "p2",
                "reason": "Most personal and easy to answer.",
            }
        )
        result = ranker.parse_ranking_result(raw, self.ids)
        self.assertEqual(result.selected_id, "p2")
        self.assertEqual(result.order, ("p2", "p1", "p3"))
        self.assertEqual(result.reason, "Most personal and easy to answer.")
        self.assertEqual(result.photo_description, "")

    def test_valid_photo_selection_with_description(self):
        raw = json.dumps(
            {
                "order": ["p3", "p1", "p2"],
                "selected": "p3",
                "reason": "Photo is striking.",
                "photo_description": "Una spiaggia al tramonto",
            }
        )
        result = ranker.parse_ranking_result(raw, self.ids)
        self.assertEqual(result.selected_id, "p3")
        self.assertEqual(result.photo_description, "Una spiaggia al tramonto")

    def test_unknown_candidate_is_rejected(self):
        raw = json.dumps(
            {
                "order": ["p9", "p1", "p2", "p3"],
                "selected": "p9",
                "reason": "Unknown.",
            }
        )
        with self.assertRaises(ranker.InvalidRankingResult):
            ranker.parse_ranking_result(raw, self.ids)

    def test_duplicate_candidate_in_order_is_rejected(self):
        raw = json.dumps(
            {
                "order": ["p1", "p1", "p2", "p3"],
                "selected": "p1",
                "reason": "Duplicate.",
            }
        )
        with self.assertRaises(ranker.InvalidRankingResult):
            ranker.parse_ranking_result(raw, self.ids)

    def test_ambiguous_selected_not_matching_top_order_is_rejected(self):
        raw = json.dumps(
            {
                "order": ["p1", "p2", "p3"],
                "selected": "p2",
                "reason": "Ambiguous.",
            }
        )
        with self.assertRaises(ranker.InvalidRankingResult):
            ranker.parse_ranking_result(raw, self.ids)

    def test_missing_candidate_from_order_is_rejected(self):
        raw = json.dumps(
            {
                "order": ["p1", "p2"],
                "selected": "p1",
                "reason": "Missing one.",
            }
        )
        with self.assertRaises(ranker.InvalidRankingResult):
            ranker.parse_ranking_result(raw, self.ids)

    def test_malformed_json_and_shapes_are_rejected(self):
        bad_responses = [
            "",
            "not json",
            "{",
            "[]",
            json.dumps({"order": [], "selected": "p1", "reason": "x"}),
            json.dumps({"order": ["p1", "p2", "p3"], "reason": "x"}),
            json.dumps({"order": ["p1", "p2", "p3"], "selected": "p1"}),
            json.dumps(
                {"order": ["p1", "p2", "p3"], "selected": "p1", "reason": " "}
            ),
            json.dumps(
                {
                    "order": ["p1", "p2", "p3"],
                    "selected": "p1",
                    "reason": "x",
                    "photo_description": 12,
                }
            ),
        ]
        for raw in bad_responses:
            with self.subTest(raw=raw):
                with self.assertRaises(ranker.InvalidRankingResult):
                    ranker.parse_ranking_result(raw, self.ids)

    def test_no_candidates_is_rejected(self):
        with self.assertRaises(ranker.InvalidRankingResult):
            ranker.parse_ranking_result(
                json.dumps({"order": [], "selected": "p1", "reason": "x"}), []
            )


class ProfileRankerTests(unittest.TestCase):
    def valid_response(self):
        return json.dumps(
            {
                "order": ["p2", "p1", "p3"],
                "selected": "p2",
                "reason": "Fun and easy to answer.",
            }
        )

    def test_rank_sends_structured_prompt_and_photo_attachment(self):
        client = FakeClient(self.valid_response())
        ranker_obj = ranker.ProfileRanker(
            client, model="opencode-go/test-model", timeout_sec=12.0
        )
        result = ranker_obj.rank(sample_profile())

        self.assertEqual(result.selected_id, "p2")
        self.assertEqual(len(client.calls), 1)
        call = client.calls[0]
        self.assertEqual(call["model"], "opencode-go/test-model")
        self.assertEqual(call["timeout_sec"], 12.0)
        self.assertEqual(call["images"], ["/tmp/photo-1.png"])
        prompt = call["prompt"]
        self.assertIn("Sofia", prompt)
        self.assertIn("Age", prompt)
        self.assertIn("Il mio posto preferito", prompt)
        self.assertIn("Due verità", prompt)
        self.assertIn("Ho vissuto a Roma", prompt)
        self.assertIn("La mia foto preferita", prompt)
        self.assertNotIn("Clip da escludere", prompt)
        self.assertIn('"kind": "photo"', prompt)
        self.assertIn('"photo_attached": true', prompt)

    def test_rank_requires_candidates_without_calling_client(self):
        client = FakeClient(self.valid_response())
        empty_profile = profile_mod.Profile(name="Sofia", visible_text="Sofia\nSono")
        with self.assertRaises(ranker.InvalidRankingResult):
            ranker.ProfileRanker(client).rank(empty_profile)
        self.assertEqual(client.calls, [])

    def test_timeout_and_unavailable_propagate(self):
        for error in (
            ranker.RankerTimeout("timed out"),
            ranker.RankerUnavailable("service down"),
        ):
            with self.subTest(error=type(error).__name__):
                client = FakeClient(self.valid_response(), error=error)
                with self.assertRaises(type(error)):
                    ranker.ProfileRanker(client).rank(sample_profile())

    def test_write_opener_calls_configured_model_and_parses_response(self):
        client = FakeClient(json.dumps({"opener": "  Che bella domenica!  "}))
        ranker_obj = ranker.ProfileRanker(
            client, model="opencode-go/test-model", timeout_sec=12.0
        )
        profile = sample_profile()
        opener = ranker_obj.write_opener(
            profile,
            profile.prompts[1],
            inspiration=opener_examples(),
            sender=sender_persona(),
            ranking_reason="Second prompt is strongest.",
        )

        self.assertEqual(opener, "Che bella domenica!")
        self.assertEqual(len(client.calls), 1)
        call = client.calls[0]
        self.assertEqual(call["model"], "opencode-go/test-model")
        self.assertEqual(call["timeout_sec"], 12.0)
        self.assertEqual(call["images"], [])
        prompt = call["prompt"]
        self.assertIn("Sofia", prompt)
        self.assertIn("Due verità", prompt)
        self.assertIn("Ho vissuto a Roma", prompt)
        self.assertIn("So suonare il piano", prompt)
        self.assertIn("Ma sei mio padre", prompt)
        self.assertIn("Bel maglione bro", prompt)
        self.assertIn("Curious and direct.", prompt)
        self.assertIn("Second prompt is strongest.", prompt)
        self.assertIn('{"opener":', prompt)
        self.assertIn("strict JSON", prompt)

    def test_write_opener_attaches_only_selected_photo_screenshot(self):
        client = FakeClient(json.dumps({"opener": "Che tramonto!"}))
        ranker_obj = ranker.ProfileRanker(client)
        profile = sample_profile()
        ranker_obj.write_opener(
            profile,
            profile.prompts[2],
            photo_description="Una spiaggia al tramonto.",
            inspiration=opener_examples(),
            sender=sender_persona(),
            photo_path="/tmp/photo-1.png",
        )
        self.assertEqual(client.calls[0]["images"], ["/tmp/photo-1.png"])

        client.calls.clear()
        ranker_obj.write_opener(
            profile,
            profile.prompts[0],
            inspiration=opener_examples(),
            sender=sender_persona(),
            photo_path="/tmp/photo-1.png",
        )
        self.assertEqual(client.calls[0]["images"], [])

    def test_write_opener_uses_selected_photo_description_when_provided(self):
        client = FakeClient(json.dumps({"opener": "Che tramonto!"}))
        ranker_obj = ranker.ProfileRanker(client)
        profile = sample_profile()
        selected = profile.with_selected_prompt(
            profile.prompts[2], "Una spiaggia al tramonto."
        )
        opener = ranker_obj.write_opener(
            selected,
            profile.prompts[2],
            photo_description="Una spiaggia al tramonto.",
            inspiration=[opener_example("Ma sei mio padre")],
            sender=sender_persona(),
        )
        self.assertEqual(opener, "Che tramonto!")
        self.assertEqual(client.calls[0]["images"], [])
        prompt = client.calls[0]["prompt"]
        self.assertIn("La mia foto preferita", prompt)
        self.assertIn("Una spiaggia al tramonto.", prompt)

    def test_write_opener_propagates_timeout_and_unavailable(self):
        for error in (
            ranker.RankerTimeout("timed out"),
            ranker.RankerUnavailable("service down"),
        ):
            with self.subTest(error=type(error).__name__):
                client = FakeClient(
                    json.dumps({"opener": "Ciao"}), error=error
                )
                profile = sample_profile()
                with self.assertRaises(type(error)):
                    ranker.ProfileRanker(client).write_opener(
                        profile,
                        profile.prompts[0],
                        sender=sender_persona(),
                    )

    def test_write_opener_rejects_invalid_responses(self):
        bad_responses = [
            "",
            "not json",
            json.dumps({}),
            json.dumps({"opener": ""}),
            json.dumps({"opener": "Ciao {name}"}),
            json.dumps({"opener": "Ciao", "extra": "x"}),
            json.dumps({"opener": "a" * 256}),
        ]
        for raw in bad_responses:
            with self.subTest(raw=raw):
                client = FakeClient(raw)
                profile = sample_profile()
                with self.assertRaises(ranker.InvalidRankingResult):
                    ranker.ProfileRanker(client).write_opener(
                        profile,
                        profile.prompts[0],
                        sender=sender_persona(),
                    )

    def test_write_opener_other_client_failure_is_wrapped_as_unavailable(self):
        client = FakeClient(
            json.dumps({"opener": "Ciao"}), error=OSError("boom")
        )
        profile = sample_profile()
        with self.assertRaises(ranker.RankerUnavailable):
            ranker.ProfileRanker(client).write_opener(
                profile,
                profile.prompts[0],
                sender=sender_persona(),
            )

    def test_other_client_failure_is_wrapped_as_unavailable(self):
        client = FakeClient(self.valid_response(), error=OSError("boom"))
        with self.assertRaises(ranker.RankerUnavailable):
            ranker.ProfileRanker(client).rank(sample_profile())

    def test_ranker_source_reads_no_api_keys_or_environment_secrets(self):
        source = (
            Path(__file__).resolve().parents[1] / "hinge_auto" / "ranker.py"
        ).read_text(encoding="utf-8")
        for forbidden in (
            "API_KEY",
            "api_key",
            "getenv",
            "os.environ",
            "secrets.",
        ):
            self.assertNotIn(forbidden, source)
        config_text = (
            Path(__file__).resolve().parents[1] / "config.json"
        ).read_text(encoding="utf-8")
        self.assertNotIn("api_key", config_text.casefold())


def completed(stdout: str = "", stderr: str = "", code: int = 0):
    return subprocess.CompletedProcess(
        args=["opencode"], returncode=code, stdout=stdout, stderr=stderr
    )


class FakeTransport:
    def __init__(self, responses=None, *, error=None):
        self.responses = dict(responses or {})
        self.error = error
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append((list(args), dict(kwargs)))
        if self.error is not None:
            raise self.error
        method = args[2]
        path = args[3]
        response = self.responses.get((method, path), "{}")
        if isinstance(response, Exception):
            raise response
        if isinstance(response, str):
            return completed(stdout=response)
        return completed(stdout=json.dumps(response))


class OpenCodeClientTests(unittest.TestCase):
    def valid_response(self):
        return json.dumps(
            {
                "order": ["p1", "p2", "p3"],
                "selected": "p1",
                "reason": "Warm and specific.",
            }
        )

    def make_transport(self):
        raw = self.valid_response()
        return FakeTransport(
            {
                ("POST", "/api/session"): {"data": {"id": "ses_123"}},
                ("PATCH", "/api/session/ses_123"): {},
                ("POST", "/api/session/ses_123/prompt"): {},
                ("POST", "/api/experimental/session/ses_123/wait"): "",
                ("GET", "/api/session/ses_123/message"): {
                    "data": [
                        {
                            "id": "msg_1",
                            "type": "assistant",
                            "finish": "stop",
                            "content": [
                                {"type": "text", "text": raw}
                            ],
                        }
                    ]
                },
            }
        )

    def test_complete_creates_archived_no_tool_session_and_attaches_images(self):
        transport = self.make_transport()
        client = ranker.OpenCodeClient(runner=transport)
        raw = client.complete(
            "Rank these prompts",
            images=["/tmp/photo prompt.png"],
            model="opencode-go/deepseek-v4.1-flash",
            timeout_sec=5.0,
        )
        self.assertEqual(raw, self.valid_response())
        self.assertEqual(len(transport.calls), 5)

        def payload(call_args):
            return json.loads(call_args[call_args.index("--data") + 1])

        create_args = transport.calls[0][0]
        self.assertEqual(create_args[:4], ["opencode", "api", "POST", "/api/session"])
        create_payload = payload(create_args)
        self.assertEqual(
            create_payload["model"],
            {"providerID": "opencode-go", "id": "deepseek-v4.1-flash"},
        )
        self.assertEqual(
            create_payload["permissions"],
            [{"action": "*", "resource": "*", "effect": "deny"}],
        )

        patch_args = transport.calls[1][0]
        self.assertEqual(patch_args[:4], ["opencode", "api", "PATCH", "/api/session/ses_123"])
        self.assertEqual(payload(patch_args), {"archived": True})

        prompt_args = transport.calls[2][0]
        self.assertEqual(
            prompt_args[:4],
            ["opencode", "api", "POST", "/api/session/ses_123/prompt"],
        )
        prompt_payload = payload(prompt_args)
        self.assertEqual(prompt_payload["text"], "Rank these prompts")
        expected_uri = Path("/tmp/photo prompt.png").resolve().as_uri()
        self.assertEqual(
            prompt_payload["files"],
            [{"uri": expected_uri, "name": "photo prompt.png"}],
        )

        wait_args = transport.calls[3][0]
        self.assertEqual(
            wait_args[:4],
            [
                "opencode",
                "api",
                "POST",
                "/api/experimental/session/ses_123/wait",
            ],
        )

        message_args = transport.calls[4][0]
        self.assertEqual(message_args[:4], ["opencode", "api", "GET", "/api/session/ses_123/message"])
        self.assertIn("order=desc", message_args)
        self.assertIn("limit=20", message_args)

        for _, kwargs in transport.calls:
            self.assertIn("timeout", kwargs)
            self.assertGreater(kwargs["timeout"], 0)
            self.assertLessEqual(kwargs["timeout"], 5.0)

    def test_transport_failures_map_to_timeout_unavailable_or_invalid(self):
        client = ranker.OpenCodeClient(
            runner=FakeTransport(
                error=subprocess.TimeoutExpired(cmd=["opencode"], timeout=1.0)
            )
        )
        with self.assertRaises(ranker.RankerTimeout):
            client.complete("prompt", timeout_sec=1.0)

        for error in (OSError("no opencode"), FileNotFoundError("opencode")):
            with self.subTest(error=type(error).__name__):
                client = ranker.OpenCodeClient(
                    runner=FakeTransport(error=error)
                )
                with self.assertRaises(ranker.RankerUnavailable):
                    client.complete("prompt", timeout_sec=1.0)

        client = ranker.OpenCodeClient(
            runner=FakeTransport(
                responses={("POST", "/api/session"): ""},
            )
        )
        # Nonzero exit is unavailable.
        class FailingTransport(FakeTransport):
            def __call__(self, args, **kwargs):
                self.calls.append((list(args), dict(kwargs)))
                return completed(stderr="server down", code=1)

        client = ranker.OpenCodeClient(runner=FailingTransport())
        with self.assertRaises(ranker.RankerUnavailable):
            client.complete("prompt", timeout_sec=1.0)

        # Missing session id is unavailable.
        client = ranker.OpenCodeClient(
            runner=FakeTransport(responses={("POST", "/api/session"): {"data": {}}})
        )
        with self.assertRaises(ranker.RankerUnavailable):
            client.complete("prompt", timeout_sec=1.0)

        # Assistant error message is unavailable.
        client = ranker.OpenCodeClient(
            runner=FakeTransport(
                responses={
                    ("POST", "/api/session"): {"data": {"id": "ses_1"}},
                    ("PATCH", "/api/session/ses_1"): {},
                    ("POST", "/api/session/ses_1/prompt"): {},
                    ("POST", "/api/experimental/session/ses_1/wait"): "",
                    ("GET", "/api/session/ses_1/message"): {
                        "data": [
                            {
                                "type": "assistant",
                                "finish": "error",
                                "content": [],
                            }
                        ]
                    },
                }
            )
        )
        with self.assertRaises(ranker.RankerUnavailable):
            client.complete("prompt", timeout_sec=1.0)

        # Missing assistant text is an invalid ranking result.
        client = ranker.OpenCodeClient(
            runner=FakeTransport(
                responses={
                    ("POST", "/api/session"): {"data": {"id": "ses_1"}},
                    ("PATCH", "/api/session/ses_1"): {},
                    ("POST", "/api/session/ses_1/prompt"): {},
                    ("POST", "/api/experimental/session/ses_1/wait"): "",
                    ("GET", "/api/session/ses_1/message"): {"data": []},
                }
            )
        )
        with self.assertRaises(ranker.InvalidRankingResult):
            client.complete("prompt", timeout_sec=1.0)

    def test_profile_ranker_end_to_end_with_fake_transport(self):
        transport = self.make_transport()
        client = ranker.OpenCodeClient(runner=transport)
        result = ranker.ProfileRanker(client).rank(sample_profile())
        self.assertEqual(result.selected_id, "p1")

    def test_only_qualified_profiles_trigger_ranker_call(self):
        class SpyRanker:
            def __init__(self):
                self.calls = 0

            def rank(self, profile, *, screenshots=None):
                self.calls += 1
                return ranker.RankingResult(
                    selected_id="p1",
                    order=("p1", "p2", "p3"),
                    reason="Spy",
                )

        spy = SpyRanker()
        profile = sample_profile()
        self.assertIsNone(
            ranker.rank_if_qualified(profile, False, spy)
        )
        self.assertEqual(spy.calls, 0)
        unqualified = location.QualificationResult(
            qualified=False,
            source="deterministic",
            verdict="not_campania",
            reason="No campania cues.",
        )
        self.assertIsNone(
            ranker.rank_if_qualified(profile, unqualified, spy)
        )
        self.assertEqual(spy.calls, 0)
        qualified = location.QualificationResult(
            qualified=True,
            source="deterministic",
            verdict="in_campania",
            reason="Campania residence.",
        )
        self.assertIsNotNone(
            ranker.rank_if_qualified(profile, qualified, spy)
        )
        self.assertEqual(spy.calls, 1)
        self.assertIsNotNone(
            ranker.rank_if_qualified(profile, True, spy)
        )
        self.assertEqual(spy.calls, 2)


class SelectedProfileFieldTests(unittest.TestCase):
    inspiration = (opener_example("Ma sei mio padre"),)

    def test_text_prompt_drives_name_topic_and_detail_for_opener(self):
        profile = sample_profile()
        selected = profile.with_selected_prompt(profile.prompts[0])
        self.assertEqual(
            selected.fields(),
            {
                "name": "Sofia",
                "topic": "Il mio posto preferito",
                "detail": "Sono curiosa e amo viaggiare",
            },
        )
        prompt = openers.build_opener_prompt(
            selected,
            profile.prompts[0],
            inspiration=self.inspiration,
            sender=sender_persona(),
        )
        self.assertIn("Il mio posto preferito", prompt)
        self.assertIn("Sono curiosa e amo viaggiare.", prompt)
        self.assertIn("Ma sei mio padre", prompt)

    def test_option_prompt_detail_uses_first_option(self):
        profile = sample_profile()
        selected = profile.with_selected_prompt(profile.prompts[1])
        self.assertEqual(selected.topic, "Due verità")
        self.assertEqual(selected.detail, "Ho vissuto a Roma")
        prompt = openers.build_opener_prompt(
            selected,
            profile.prompts[1],
            inspiration=self.inspiration,
            sender=sender_persona(),
        )
        self.assertIn("Due verità", prompt)
        self.assertIn("Ho vissuto a Roma", prompt)
        self.assertIn("So suonare il piano", prompt)

    def test_photo_prompt_uses_validated_visual_description(self):
        profile = sample_profile()
        description = "Una spiaggia al tramonto con gli amici."
        selected = profile.with_selected_prompt(profile.prompts[2], description)
        self.assertEqual(selected.topic, "La mia foto preferita")
        self.assertEqual(
            selected.detail, "Una spiaggia al tramonto con gli amici"
        )
        prompt = openers.build_opener_prompt(
            selected,
            profile.prompts[2],
            photo_description=description,
            inspiration=self.inspiration,
            sender=sender_persona(),
        )
        self.assertIn("La mia foto preferita", prompt)
        self.assertIn(description, prompt)
        self.assertIn("Ma sei mio padre", prompt)

    def test_photo_prompt_without_description_leaves_detail_empty(self):
        profile = sample_profile()
        selected = profile.with_selected_prompt(profile.prompts[2])
        self.assertEqual(selected.topic, "La mia foto preferita")
        self.assertEqual(selected.detail, "")
        prompt = openers.build_opener_prompt(
            selected,
            profile.prompts[2],
            inspiration=self.inspiration,
            sender=sender_persona(),
        )
        self.assertIn("La mia foto preferita", prompt)

    def test_rank_profile_selection_resolves_photo_description(self):
        profile = sample_profile()
        fake = FakeRanker(selected_id="p3")
        qualified = location.QualificationResult(
            qualified=True,
            source="deterministic",
            verdict="in_campania",
            reason="Campania residence.",
        )
        ranked = runner.rank_profile_selection(profile, qualified, fake)
        self.assertIsNotNone(ranked)
        self.assertEqual(ranked.prompt.kind, "photo")
        self.assertEqual(ranked.profile.topic, "La mia foto preferita")
        self.assertEqual(ranked.profile.detail, "Una foto bellissima")
        self.assertEqual(ranked.result.photo_description, "Una foto bellissima")


if __name__ == "__main__":
    unittest.main()
