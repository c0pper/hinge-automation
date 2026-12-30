from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from hinge_auto import compatibility, openers, profile as profile_mod, ranker, result_cache
from tests.fixtures import (
    FakeRanker,
    opener_examples,
    option_prompt_nodes,
    photo_prompt_nodes,
    scroll_snapshot,
    sender_persona,
    text_prompt_nodes,
    vitals_nodes,
)


from hinge_auto import db as db_mod, storage


def _connect(artifacts: Path):
    conn = db_mod.open_database(
        db_mod.resolve_db_path(artifacts), create=False, readonly=False
    )
    return conn


def _cache_keys(artifacts: Path, kind: str) -> list[str]:
    conn = _connect(artifacts)
    if conn is None:
        return []
    try:
        rows = conn.execute(
            "SELECT key FROM model_cache WHERE kind = ? ORDER BY key", (kind,)
        ).fetchall()
        return [row[0] for row in rows]
    finally:
        conn.close()


def _cache_payload(artifacts: Path, kind: str, key: str):
    conn = _connect(artifacts)
    if conn is None:
        return None
    try:
        return storage.cache_payload(conn, kind, key)
    finally:
        conn.close()


def _seed_db_payload(artifacts: Path, kind: str, key: str, payload) -> None:
    artifacts.mkdir(parents=True, exist_ok=True)
    conn = db_mod.open_database(db_mod.resolve_db_path(artifacts), create=True)
    assert conn is not None
    try:
        with db_mod.transaction(conn):
            storage.store_cache_entry(conn, kind, key, payload)
    finally:
        conn.close()


def _overwrite_payload_raw(artifacts: Path, kind: str, key: str, raw: str) -> None:
    conn = _connect(artifacts)
    assert conn is not None
    try:
        with db_mod.transaction(conn):
            conn.execute(
                "UPDATE model_cache SET payload_json = ? WHERE kind = ? AND key = ?",
                (raw, kind, key),
            )
    finally:
        conn.close()


def sample_profile(photo_path: str = "/tmp/photo-1.png") -> profile_mod.Profile:
    nodes = scroll_snapshot(
        [
            *vitals_nodes([("Age", "28"), ("Job", "Engineer")], y=600),
            *text_prompt_nodes(
                "Il mio posto preferito",
                "Sono curiosa e amo viaggiare.",
                y=800,
            ),
            *option_prompt_nodes(
                "Due verità",
                ["Ho vissuto a Roma", "So suonare il piano"],
                y=1000,
            ),
            *photo_prompt_nodes("La mia foto preferita", name="Sofia", y=1300),
        ],
        name="Sofia",
    )
    extracted = profile_mod.extract_profile(nodes)
    prompts = tuple(
        replace(
            prompt,
            screenshot_path=photo_path if prompt.kind == "photo" else "",
        )
        for prompt in extracted.prompts
    )
    return replace(extracted, prompts=prompts)


class CacheKeyTests(unittest.TestCase):
    def setUp(self):
        self.profile = sample_profile()
        self.ranking_ids = [
            candidate.id
            for candidate in ranker.build_candidates(self.profile)
        ]

    def test_identical_profile_content_has_same_keys(self):
        copy_profile = sample_profile(photo_path="/tmp/other-photo.png")
        self.assertEqual(
            result_cache.ranking_key(self.profile, "model-a"),
            result_cache.ranking_key(copy_profile, "model-a"),
        )
        self.assertEqual(
            result_cache.opener_key(
                self.profile,
                self.profile.prompts[0],
                model="model-a",
                sender=sender_persona(),
                inspiration=opener_examples(),
            ),
            result_cache.opener_key(
                copy_profile,
                copy_profile.prompts[0],
                model="model-a",
                sender=sender_persona(),
                inspiration=opener_examples(),
            ),
        )

    def test_screenshot_paths_are_not_in_keys_or_fingerprint(self):
        key_without_mapping = result_cache.ranking_key(
            self.profile, "model-a"
        )
        key_with_mapping = result_cache.ranking_key(
            self.profile,
            "model-a",
            screenshots={"La mia foto preferita": "/tmp/other.png"},
        )
        self.assertEqual(key_without_mapping, key_with_mapping)
        fingerprint_json = json.dumps(
            result_cache.canonical_profile_fingerprint(self.profile)
        )
        self.assertNotIn("/tmp/", fingerprint_json)

    def test_profile_content_changes_ranking_key(self):
        base_key = result_cache.ranking_key(self.profile, "model-a")
        first_prompt = self.profile.prompts[0]
        second_prompt = self.profile.prompts[1]
        variants = {
            "name": replace(self.profile, name="Giulia"),
            "vital value": replace(
                self.profile,
                vitals=(self.profile.vitals[0], replace(self.profile.vitals[1], value="Doctor")),
            ),
            "vital label": replace(
                self.profile,
                vitals=(self.profile.vitals[0], replace(self.profile.vitals[1], label="Work")),
            ),
            "topic": replace(
                self.profile,
                prompts=(
                    replace(first_prompt, topic="Altro argomento"),
                    *self.profile.prompts[1:],
                ),
            ),
            "answer": replace(
                self.profile,
                prompts=(
                    replace(first_prompt, answer="Risposta diversa."),
                    *self.profile.prompts[1:],
                ),
            ),
            "options": replace(
                self.profile,
                prompts=(
                    first_prompt,
                    replace(second_prompt, options=("Ho vissuto a Roma", "Altro")),
                    *self.profile.prompts[2:],
                ),
            ),
            "order": replace(
                self.profile,
                prompts=(
                    second_prompt,
                    first_prompt,
                    *self.profile.prompts[2:],
                ),
            ),
        }
        for label, variant in variants.items():
            with self.subTest(label=label):
                self.assertNotEqual(
                    result_cache.ranking_key(variant, "model-a"), base_key
                )

    def test_model_and_version_changes_ranking_key(self):
        base_key = result_cache.ranking_key(self.profile, "model-a")
        self.assertNotEqual(
            result_cache.ranking_key(self.profile, "model-b"), base_key
        )
        with mock.patch.object(result_cache, "CACHE_SCHEMA_VERSION", 2):
            self.assertNotEqual(
                result_cache.ranking_key(self.profile, "model-a"), base_key
            )
        with mock.patch.object(result_cache, "PROMPT_TEMPLATE_VERSION", "v2"):
            self.assertNotEqual(
                result_cache.ranking_key(self.profile, "model-a"), base_key
            )

    def test_opener_configuration_changes_key(self):
        prompt = self.profile.prompts[0]
        base = result_cache.opener_key(
            self.profile,
            prompt,
            model="model-a",
            photo_description="Descrizione",
            ranking_reason="Motivo",
            sender=sender_persona(),
            inspiration=opener_examples(),
        )
        variants = {
            "model": lambda: result_cache.opener_key(
                self.profile,
                prompt,
                model="model-b",
                photo_description="Descrizione",
                ranking_reason="Motivo",
                sender=sender_persona(),
                inspiration=opener_examples(),
            ),
            "photo description": lambda: result_cache.opener_key(
                self.profile,
                prompt,
                model="model-a",
                photo_description="Altra descrizione",
                ranking_reason="Motivo",
                sender=sender_persona(),
                inspiration=opener_examples(),
            ),
            "ranking reason": lambda: result_cache.opener_key(
                self.profile,
                prompt,
                model="model-a",
                photo_description="Descrizione",
                ranking_reason="Altro motivo",
                sender=sender_persona(),
                inspiration=opener_examples(),
            ),
            "sender persona": lambda: result_cache.opener_key(
                self.profile,
                prompt,
                model="model-a",
                photo_description="Descrizione",
                ranking_reason="Motivo",
                sender=sender_persona(age=34),
                inspiration=opener_examples(),
            ),
            "sender hooks": lambda: result_cache.opener_key(
                self.profile,
                prompt,
                model="model-a",
                photo_description="Descrizione",
                ranking_reason="Motivo",
                sender=sender_persona(
                    hooks=["Un hook completamente diverso."]
                ),
                inspiration=opener_examples(),
            ),
            "inspiration": lambda: result_cache.opener_key(
                self.profile,
                prompt,
                model="model-a",
                photo_description="Descrizione",
                ranking_reason="Motivo",
                sender=sender_persona(),
                inspiration=opener_examples()[:1],
            ),
            "selected prompt": lambda: result_cache.opener_key(
                self.profile,
                replace(prompt, topic="Altro"),
                model="model-a",
                photo_description="Descrizione",
                ranking_reason="Motivo",
                sender=sender_persona(),
                inspiration=opener_examples(),
            ),
        }
        for label, build_variant in variants.items():
            with self.subTest(label=label):
                self.assertNotEqual(build_variant(), base)

    def test_opener_version_changes_only_opener_key(self):
        prompt = self.profile.prompts[0]
        opener_base = result_cache.opener_key(
            self.profile,
            prompt,
            model="model-a",
            sender=sender_persona(),
            inspiration=opener_examples(),
        )
        ranking_base = result_cache.ranking_key(self.profile, "model-a")
        with mock.patch.object(
            result_cache, "OPENER_PROMPT_TEMPLATE_VERSION", "v2"
        ):
            self.assertNotEqual(
                result_cache.opener_key(
                    self.profile,
                    prompt,
                    model="model-a",
                    sender=sender_persona(),
                    inspiration=opener_examples(),
                ),
                opener_base,
            )
            self.assertEqual(
                result_cache.ranking_key(self.profile, "model-a"),
                ranking_base,
            )


class ModelResultCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.warnings: list[str] = []
        self.cache = result_cache.ModelResultCache(
            self.artifacts, warn=self.warnings.append
        )
        self.profile = sample_profile()
        self.candidates = ranker.build_candidates(self.profile)
        self.ids = [candidate.id for candidate in self.candidates]
        self.ranking_key = result_cache.ranking_key(
            self.profile, "model-a"
        )
        self.opener_key = result_cache.opener_key(
            self.profile,
            self.profile.prompts[2],
            model="model-a",
            photo_description="Una spiaggia al tramonto.",
            sender=sender_persona(),
            inspiration=opener_examples(),
            ranking_reason="Photo looks fun.",
        )

    def _ranking_result(self):
        return ranker.RankingResult(
            selected_id="p2",
            order=("p2", "p1", "p3"),
            reason="Fun and easy to answer.",
            photo_description="Una foto al mare.",
        )

    def test_ranking_round_trip_and_payload(self):
        result = self._ranking_result()
        self.assertTrue(self.cache.store_ranking(self.ranking_key, result))
        loaded = self.cache.load_ranking(self.ranking_key, self.ids)
        self.assertEqual(loaded, result)
        payload = _cache_payload(self.artifacts, "ranking", self.ranking_key)
        self.assertEqual(
            payload,
            {
                "order": ["p2", "p1", "p3"],
                "selected": "p2",
                "reason": "Fun and easy to answer.",
                "photo_description": "Una foto al mare.",
            },
        )
        self.assertNotIn("/tmp/", json.dumps(payload))
        self.assertEqual(list(self.artifacts.glob("model-cache/**/*.json")), [])
        self.assertEqual(self.warnings, [])

    def test_opener_round_trip_and_delete(self):
        self.assertTrue(
            self.cache.store_opener(self.opener_key, "Che bel tramonto!")
        )
        self.assertEqual(
            self.cache.load_opener(self.opener_key), "Che bel tramonto!"
        )
        self.assertEqual(
            _cache_payload(self.artifacts, "opener", self.opener_key),
            {"opener": "Che bel tramonto!"},
        )
        self.assertTrue(self.cache.delete_opener(self.opener_key))
        self.assertIsNone(self.cache.load_opener(self.opener_key))
        self.assertFalse(self.cache.delete_opener(self.opener_key))
        self.assertTrue(
            self.cache.store_ranking(self.ranking_key, self._ranking_result())
        )
        self.assertTrue(self.cache.delete_ranking(self.ranking_key))
        self.assertIsNone(
            self.cache.load_ranking(self.ranking_key, self.ids)
        )

    def test_invalid_cached_ranking_is_a_miss(self):
        self.cache.store_ranking(self.ranking_key, self._ranking_result())
        self.assertIsNone(
            self.cache.load_ranking(self.ranking_key, ["p1", "p2"])
        )
        _seed_db_payload(
            self.artifacts,
            "ranking",
            self.ranking_key,
            {
                "order": ["p1", "p1", "p2", "p3"],
                "selected": "p1",
                "reason": "Duplicate.",
            },
        )
        self.assertIsNone(
            self.cache.load_ranking(self.ranking_key, self.ids)
        )
        _seed_db_payload(
            self.artifacts,
            "ranking",
            self.ranking_key,
            {
                "order": ["p1", "p2", "p3"],
                "selected": "p2",
                "reason": "Ambiguous.",
            },
        )
        self.assertIsNone(
            self.cache.load_ranking(self.ranking_key, self.ids)
        )
        self.assertLessEqual(len(self.warnings), 1)

    def test_invalid_cached_opener_is_a_miss(self):
        for payload in (
            {"opener": ""},
            {"opener": "Ciao {name}"},
            {"opener": "a" * 256},
            {"opener": "Ciao", "extra": "x"},
        ):
            with self.subTest(payload=payload):
                _seed_db_payload(
                    self.artifacts, "opener", self.opener_key, payload
                )
                self.assertIsNone(self.cache.load_opener(self.opener_key))
        self.assertLessEqual(len(self.warnings), 1)

    def test_corrupt_and_unreadable_cache_entries_are_misses(self):
        _seed_db_payload(
            self.artifacts, "ranking", self.ranking_key, {"order": []}
        )
        _overwrite_payload_raw(
            self.artifacts, "ranking", self.ranking_key, "{not json"
        )
        self.assertIsNone(
            self.cache.load_ranking(self.ranking_key, self.ids)
        )
        _seed_db_payload(
            self.artifacts, "opener", self.opener_key, {"opener": "x"}
        )
        _overwrite_payload_raw(
            self.artifacts, "opener", self.opener_key, "not json"
        )
        self.assertIsNone(self.cache.load_opener(self.opener_key))
        with mock.patch.object(
            result_cache.db_mod,
            "open_database",
            side_effect=OSError("unreadable"),
        ):
            self.assertIsNone(
                self.cache.load_ranking(self.ranking_key, self.ids)
            )
        self.assertLessEqual(len(self.warnings), 1)

    def test_unwritable_cache_is_best_effort_and_warns_once(self):
        blocked = Path(self.tmp.name) / "blocked"
        blocked.write_text("not a directory", encoding="utf-8")
        warnings: list[str] = []
        cache = result_cache.ModelResultCache(
            blocked, warn=warnings.append
        )
        self.assertFalse(
            cache.store_ranking(self.ranking_key, self._ranking_result())
        )
        self.assertFalse(cache.store_opener(self.opener_key, "Ciao!"))
        self.assertFalse(cache.delete_ranking(self.ranking_key))
        self.assertFalse(cache.delete_opener(self.opener_key))
        self.assertIsNone(cache.load_opener(self.opener_key))
        self.assertEqual(len(warnings), 1)

    def test_failed_store_preserves_existing_entry(self):
        self.assertTrue(
            self.cache.store_opener(self.opener_key, "Prima versione")
        )
        with mock.patch.object(
            result_cache.storage,
            "store_cache_entry",
            side_effect=OSError("replace failed"),
        ):
            self.assertFalse(
                self.cache.store_opener(self.opener_key, "Seconda versione")
            )
        self.assertEqual(
            self.cache.load_opener(self.opener_key), "Prima versione"
        )
        self.assertEqual(list(self.artifacts.glob("model-cache/**/*.json")), [])
        self.assertEqual(len(self.warnings), 1)


class NoCallClient:
    def complete(self, *args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("model client must not be called")


class CachedRankerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.warnings: list[str] = []
        self.cache = result_cache.ModelResultCache(
            self.artifacts, warn=self.warnings.append
        )
        self.profile = sample_profile()
        self.sender = sender_persona()
        self.inspiration = opener_examples()

    def _wrapped(self, inner):
        return result_cache.CachedRanker(
            inner, self.cache, model="opencode-go/test-model"
        )

    def test_second_rank_and_opener_calls_use_cache(self):
        inner = FakeRanker(selected_id="p2", opener="Opener in cache")
        wrapped = self._wrapped(inner)
        first = wrapped.rank(self.profile)
        second = wrapped.rank(self.profile)
        self.assertEqual(first, second)
        self.assertEqual(len(inner.calls), 1)
        opener_first = wrapped.write_opener(
            self.profile,
            self.profile.prompts[1],
            inspiration=self.inspiration,
            sender=self.sender,
            ranking_reason="Test reason.",
        )
        opener_second = wrapped.write_opener(
            self.profile,
            self.profile.prompts[1],
            inspiration=self.inspiration,
            sender=self.sender,
            ranking_reason="Test reason.",
        )
        self.assertEqual(opener_first, "Opener in cache")
        self.assertEqual(opener_second, opener_first)
        self.assertEqual(len(inner.opener_calls), 1)

    def test_selected_prompt_default_uses_profile_selected_prompt(self):
        inner = FakeRanker(opener="Ciao!")
        wrapped = self._wrapped(inner)
        selected_profile = self.profile.with_selected_prompt(
            self.profile.prompts[1]
        )
        first = wrapped.write_opener(
            selected_profile, sender=self.sender
        )
        second = wrapped.write_opener(
            selected_profile, sender=self.sender
        )
        self.assertEqual(first, "Ciao!")
        self.assertEqual(second, first)
        self.assertEqual(len(inner.opener_calls), 1)

    def test_model_exceptions_are_not_cached(self):
        rank_failure = ranker.RankerUnavailable("ranking down")
        inner = FakeRanker(error=rank_failure)
        wrapped = self._wrapped(inner)
        with self.assertRaises(ranker.RankerUnavailable):
            wrapped.rank(self.profile)
        self.assertFalse(self.artifacts.exists())
        inner.error = None
        wrapped.rank(self.profile)
        self.assertEqual(len(inner.calls), 2)
        self.assertEqual(_cache_keys(self.artifacts, "opener"), [])
        inner.opener_error = ranker.RankerUnavailable("opener down")
        with self.assertRaises(ranker.RankerUnavailable):
            wrapped.write_opener(
                self.profile,
                self.profile.prompts[0],
                sender=self.sender,
            )
        self.assertEqual(_cache_keys(self.artifacts, "opener"), [])

    def test_empty_candidates_and_missing_prompt_errors_pass_through(self):
        empty_profile = profile_mod.Profile(name="Sofia")
        inner = FakeRanker()
        wrapped = self._wrapped(inner)
        with self.assertRaises(ranker.InvalidRankingResult):
            wrapped.rank(empty_profile)
        self.assertEqual(len(inner.calls), 1)
        profile_ranker = ranker.ProfileRanker(NoCallClient())
        wrapped_profile = self._wrapped(profile_ranker)
        with self.assertRaises(ranker.InvalidRankingResult):
            wrapped_profile.write_opener(
                self.profile, sender=self.sender
            )

    def test_partial_ranking_survives_opener_failure(self):
        inner = FakeRanker(
            selected_id="p2",
            opener_error=ranker.RankerUnavailable("opener down"),
        )
        wrapped = self._wrapped(inner)
        ranked = wrapped.rank(self.profile)
        self.assertEqual(ranked.selected_id, "p2")
        with self.assertRaises(ranker.RankerUnavailable):
            wrapped.write_opener(
                self.profile,
                self.profile.prompts[1],
                inspiration=self.inspiration,
                sender=self.sender,
                ranking_reason="Test reason.",
            )
        self.assertEqual(len(_cache_keys(self.artifacts, "ranking")), 1)
        self.assertEqual(_cache_keys(self.artifacts, "opener"), [])
        inner.opener_error = None
        again = wrapped.rank(self.profile)
        self.assertEqual(again, ranked)
        self.assertEqual(len(inner.calls), 1)
        opener = wrapped.write_opener(
            self.profile,
            self.profile.prompts[1],
            inspiration=self.inspiration,
            sender=self.sender,
            ranking_reason="Test reason.",
        )
        self.assertEqual(
            opener, "Opener generato per Sofia: Due verità"
        )
        self.assertEqual(len(inner.opener_calls), 2)

    def test_forget_removes_ranking_and_opener_entries(self):
        inner = FakeRanker(selected_id="p2", opener="Ciao!")
        wrapped = self._wrapped(inner)
        wrapped.rank(self.profile)
        wrapped.write_opener(
            self.profile,
            self.profile.prompts[1],
            inspiration=self.inspiration,
            sender=self.sender,
            ranking_reason="Test reason.",
        )
        wrapped.forget(
            self.profile,
            self.profile.prompts[1],
            inspiration=self.inspiration,
            sender=self.sender,
            ranking_reason="Test reason.",
        )
        self.assertEqual(_cache_keys(self.artifacts, "ranking"), [])
        self.assertEqual(_cache_keys(self.artifacts, "opener"), [])
        wrapped.rank(self.profile)
        wrapped.write_opener(
            self.profile,
            self.profile.prompts[1],
            inspiration=self.inspiration,
            sender=self.sender,
            ranking_reason="Test reason.",
        )
        self.assertEqual(len(inner.calls), 2)
        self.assertEqual(len(inner.opener_calls), 2)

    def test_invalid_cached_result_is_regenerated(self):
        inner = FakeRanker(opener="Valid opener")
        wrapped = self._wrapped(inner)
        wrapped.write_opener(
            self.profile,
            self.profile.prompts[0],
            sender=self.sender,
        )
        keys = _cache_keys(self.artifacts, "opener")
        self.assertEqual(len(keys), 1)
        _seed_db_payload(
            self.artifacts,
            "opener",
            keys[0],
            {"opener": "Bad {placeholder}"},
        )
        opener = wrapped.write_opener(
            self.profile,
            self.profile.prompts[0],
            sender=self.sender,
        )
        self.assertEqual(opener, "Valid opener")
        self.assertEqual(len(inner.opener_calls), 2)

    def test_forget_without_selected_prompt_still_removes_ranking(self):
        inner = FakeRanker(selected_id="p2")
        wrapped = self._wrapped(inner)
        wrapped.rank(self.profile)
        wrapped.forget(self.profile, None, sender=self.sender)
        self.assertEqual(_cache_keys(self.artifacts, "ranking"), [])


class CompatibilityCacheKeyTests(unittest.TestCase):
    def setUp(self):
        self.profile = sample_profile()
        self.sender = sender_persona()
        self.soft = ("Genuine connection", "Values curiosity")

    def _key(self, profile=None, **kwargs):
        values = {
            "sender": self.sender,
            "soft": self.soft,
        }
        values.update(kwargs)
        return result_cache.compatibility_key(
            profile or self.profile, "model-a", **values
        )

    def test_identical_profile_and_config_have_same_key(self):
        copy_profile = sample_profile(photo_path="/tmp/other-photo.png")
        self.assertEqual(
            self._key(self.profile), self._key(copy_profile)
        )

    def test_screenshot_paths_and_video_prompts_do_not_change_key(self):
        video_profile = replace(
            self.profile,
            prompts=(
                *self.profile.prompts,
                profile_mod.Prompt(kind="video", topic="Video segreto"),
            ),
        )
        self.assertEqual(
            self._key(self.profile), self._key(video_profile)
        )
        self.assertNotIn(
            "/tmp/photo-1.png",
            json.dumps(
                result_cache.compatibility_profile_fingerprint(
                    self.profile
                )
            ),
        )

    def test_changed_model_template_schema_sender_soft_or_content_misses(self):
        base = self._key()
        first_prompt = self.profile.prompts[0]
        variants = {
            "model": lambda: result_cache.compatibility_key(
                self.profile,
                "model-b",
                sender=self.sender,
                soft=self.soft,
            ),
            "sender": lambda: self._key(sender=sender_persona(age=34)),
            "soft": lambda: self._key(soft=("Different criterion",)),
            "name": lambda: self._key(
                replace(self.profile, name="Giulia")
            ),
            "vital": lambda: self._key(
                replace(
                    self.profile,
                    vitals=(
                        replace(self.profile.vitals[0], value="29"),
                        *self.profile.vitals[1:],
                    ),
                )
            ),
            "prompt": lambda: self._key(
                replace(
                    self.profile,
                    prompts=(
                        replace(first_prompt, topic="Altro"),
                        *self.profile.prompts[1:],
                    ),
                )
            ),
        }
        for label, build in variants.items():
            with self.subTest(label=label):
                self.assertNotEqual(build(), base)
        with mock.patch.object(
            result_cache, "COMPATIBILITY_PROMPT_TEMPLATE_VERSION", "v2"
        ):
            self.assertNotEqual(self._key(), base)
        with mock.patch.object(result_cache, "CACHE_SCHEMA_VERSION", 2):
            self.assertNotEqual(self._key(), base)


class CompatibilityCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.warnings: list[str] = []
        self.cache = result_cache.ModelResultCache(
            self.artifacts, warn=self.warnings.append
        )
        self.profile = sample_profile()
        self.sender = sender_persona()
        self.key = result_cache.compatibility_key(
            self.profile,
            "model-a",
            sender=self.sender,
            soft=("soft",),
        )
        self.result = compatibility.CompatibilityResult(
            source="model",
            verdict="unclear",
            evidence=("Nearby", "Shared language"),
            reason="Not enough prompt data.",
        )

    def test_round_trip_payload_and_delete(self):
        self.assertTrue(
            self.cache.store_compatibility(self.key, self.result)
        )
        self.assertEqual(
            self.cache.load_compatibility(self.key), self.result
        )
        self.assertEqual(
            _cache_payload(self.artifacts, "compatibility", self.key),
            {
                "verdict": "unclear",
                "evidence": ["Nearby", "Shared language"],
                "reason": "Not enough prompt data.",
            },
        )
        self.assertTrue(self.cache.delete_compatibility(self.key))
        self.assertIsNone(self.cache.load_compatibility(self.key))
        self.assertFalse(self.cache.delete_compatibility(self.key))

    def test_invalid_or_non_model_entries_are_misses_and_not_stored(self):
        for payload in (
            {},
            {"verdict": "maybe", "evidence": ["x"], "reason": "r"},
            {"verdict": "compatible", "evidence": [], "reason": "r"},
            {"verdict": "compatible", "evidence": ["x"], "reason": ""},
            {"verdict": "compatible", "evidence": ["x"], "reason": "r", "extra": 1},
        ):
            with self.subTest(payload=payload):
                _seed_db_payload(
                    self.artifacts, "compatibility", self.key, payload
                )
                self.assertIsNone(self.cache.load_compatibility(self.key))
        _overwrite_payload_raw(
            self.artifacts, "compatibility", self.key, "{not json"
        )
        self.assertIsNone(self.cache.load_compatibility(self.key))
        self.assertLessEqual(len(self.warnings), 1)
        hard = compatibility.CompatibilityResult(
            source="hard_rule",
            verdict="incompatible",
            evidence=("Drugs: Yes",),
            reason="Hard rule.",
        )
        self.assertFalse(
            self.cache.store_compatibility(self.key, hard)
        )
        broken = replace(self.result, reason="")
        self.assertFalse(
            self.cache.store_compatibility(self.key, broken)
        )

    def test_unwritable_cache_and_failed_replace_are_best_effort(self):
        self.assertTrue(
            self.cache.store_compatibility(self.key, self.result)
        )
        with mock.patch.object(
            result_cache.storage,
            "store_cache_entry",
            side_effect=OSError("replace failed"),
        ):
            newer = replace(self.result, verdict="compatible")
            self.assertFalse(
                self.cache.store_compatibility(self.key, newer)
            )
        self.assertEqual(
            self.cache.load_compatibility(self.key), self.result
        )
        blocked = Path(self.tmp.name) / "blocked"
        blocked.write_text("not a directory", encoding="utf-8")
        warnings: list[str] = []
        cache = result_cache.ModelResultCache(
            blocked, warn=warnings.append
        )
        self.assertFalse(
            cache.store_compatibility(self.key, self.result)
        )
        self.assertFalse(cache.delete_compatibility(self.key))
        self.assertIsNone(cache.load_compatibility(self.key))
        self.assertEqual(len(warnings), 1)


class FakeCompatibilityInner:
    def __init__(self, result=None, *, error=None):
        self.result = result or compatibility.CompatibilityResult(
            source="model",
            verdict="compatible",
            evidence=("Aligned",),
            reason="Good fit.",
        )
        self.error = error
        self.calls: list[dict] = []

    def evaluate(self, profile, *, sender):
        self.calls.append({"profile": profile, "sender": sender})
        if self.error is not None:
            raise self.error
        return self.result


class CachedCompatibilityEvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.warnings: list[str] = []
        self.cache = result_cache.ModelResultCache(
            self.artifacts, warn=self.warnings.append
        )
        self.profile = sample_profile()
        self.sender = sender_persona()
        self.soft = ("Genuine connection",)

    def _wrapped(self, inner):
        return result_cache.CachedCompatibilityEvaluator(
            inner,
            self.cache,
            model="model-a",
            soft=self.soft,
        )

    def test_second_evaluate_uses_cache(self):
        inner = FakeCompatibilityInner()
        wrapped = self._wrapped(inner)
        first = wrapped.evaluate(self.profile, sender=self.sender)
        second = wrapped.evaluate(self.profile, sender=self.sender)
        self.assertEqual(first, second)
        self.assertEqual(len(inner.calls), 1)

    def test_hard_rule_bypasses_cache_and_model(self):
        inner = FakeCompatibilityInner()
        wrapped = self._wrapped(inner)
        for vitals in (
            (profile_mod.Vital("Drugs", "Yes"),),
            (profile_mod.Vital("Age", "36"),),
        ):
            with self.subTest(vitals=vitals):
                profile = replace(self.profile, vitals=vitals)
                result = wrapped.evaluate(profile, sender=self.sender)
                self.assertEqual(result.source, "hard_rule")
                self.assertEqual(result.verdict, "incompatible")
        self.assertEqual(inner.calls, [])
        self.assertEqual(_cache_keys(self.artifacts, "compatibility"), [])

    def test_model_failure_is_not_cached(self):
        inner = FakeCompatibilityInner(
            error=compatibility.CompatibilityUnavailable("down")
        )
        wrapped = self._wrapped(inner)
        with self.assertRaises(compatibility.CompatibilityUnavailable):
            wrapped.evaluate(self.profile, sender=self.sender)
        self.assertEqual(_cache_keys(self.artifacts, "compatibility"), [])
        inner.error = None
        wrapped.evaluate(self.profile, sender=self.sender)
        wrapped.evaluate(self.profile, sender=self.sender)
        self.assertEqual(len(inner.calls), 2)

    def test_invalid_cached_verdict_is_regenerated(self):
        inner = FakeCompatibilityInner()
        wrapped = self._wrapped(inner)
        wrapped.evaluate(self.profile, sender=self.sender)
        keys = _cache_keys(self.artifacts, "compatibility")
        self.assertEqual(len(keys), 1)
        _seed_db_payload(
            self.artifacts,
            "compatibility",
            keys[0],
            {"verdict": "invalid", "evidence": [], "reason": ""},
        )
        result = wrapped.evaluate(self.profile, sender=self.sender)
        self.assertEqual(result.verdict, "compatible")
        self.assertEqual(len(inner.calls), 2)

    def test_forget_removes_compatibility_entry(self):
        inner = FakeCompatibilityInner()
        wrapped = self._wrapped(inner)
        wrapped.evaluate(self.profile, sender=self.sender)
        self.assertTrue(
            wrapped.forget(self.profile, sender=self.sender)
        )
        wrapped.evaluate(self.profile, sender=self.sender)
        self.assertEqual(len(inner.calls), 2)

