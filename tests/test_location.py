from __future__ import annotations

import unittest

from hinge_auto import location
from hinge_auto import profile as profile_mod


def make_profile(
    *,
    name: str = "Sofia",
    lives_in: str | None = None,
    hometown: str | None = None,
    school: str | None = None,
    prompts: tuple[tuple[str, str], ...] = (),
) -> profile_mod.Profile:
    vitals: list[profile_mod.Vital] = []
    if lives_in is not None:
        vitals.append(profile_mod.Vital("Lives in", lives_in))
    if hometown is not None:
        vitals.append(profile_mod.Vital("Hometown", hometown))
    if school is not None:
        vitals.append(profile_mod.Vital("School", school))
    prompt_objects = tuple(
        profile_mod.Prompt(kind="text", topic=topic, answer=answer)
        for topic, answer in prompts
    )
    visible_parts = [name]
    for vital in vitals:
        visible_parts.extend([vital.label, vital.value])
    for prompt in prompt_objects:
        visible_parts.extend([prompt.topic, prompt.answer])
    return profile_mod.Profile(
        name=name,
        visible_text="\n".join(visible_parts),
        vitals=tuple(vitals),
        prompts=prompt_objects,
    )


class LocationQualificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gazetteer = location.build_gazetteer()
        cls.qualifier = location.ProfileQualifier(None)

    def qualify(self, profile):
        return self.qualifier.qualify(profile)

    def test_small_village_lives_in_qualifies_deterministically(self):
        for village in (
            "Somma Vesuviana",
            "Sant'Anastasia",
            "Pollena Trocchia",
        ):
            with self.subTest(village=village):
                result = self.qualify(make_profile(lives_in=village))
                self.assertTrue(result.qualified)
                self.assertEqual(result.source, "deterministic")
                self.assertEqual(result.verdict, "in_campania")
                self.assertIn(f"Lives in: {village}", result.evidence)

    def test_naples_neighbourhood_lives_in_qualifies_deterministically(self):
        for neighbourhood in ("Vomero", "Posillipo", "Chiaia", "Fuorigrotta"):
            with self.subTest(neighbourhood=neighbourhood):
                result = self.qualify(
                    make_profile(lives_in=f"{neighbourhood}, Napoli")
                )
                self.assertTrue(result.qualified)
                self.assertEqual(result.source, "deterministic")
                self.assertIn(
                    f"Lives in: {neighbourhood}, Napoli", result.evidence
                )

    def test_royal_naples_lives_in_qualifies_deterministically(self):
        for value in (
            "Royal Naples",
            "royal naples",
            "Royal Naples, Naples",
            "Royal Naples, Napoli",
        ):
            with self.subTest(value=value):
                result = self.qualify(make_profile(lives_in=value))
                self.assertTrue(result.qualified)
                self.assertEqual(result.source, "deterministic")
                self.assertEqual(result.verdict, "in_campania")
                self.assertIn(f"Lives in: {value}", result.evidence)

    def test_location_vital_qualifies_like_lives_in(self):
        profile = make_profile(
            prompts=(("Weekend", "I love hiking."),)
        )
        profile = profile_mod.Profile(
            name=profile.name,
            visible_text=profile.visible_text,
            vitals=(profile_mod.Vital("Location", "Napoli"),),
            prompts=profile.prompts,
        )
        result = self.qualify(profile)
        self.assertTrue(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertIn("Location: Napoli", result.evidence)

    def test_english_only_profile_with_campania_lives_in_qualifies(self):
        result = self.qualify(
            make_profile(
                lives_in="Somma Vesuviana",
                prompts=(("Weekend plans", "I love hiking and coffee."),),
            )
        )
        self.assertTrue(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertEqual(result.verdict, "in_campania")

    def test_explicit_residence_phrasing_qualifies_deterministically(self):
        for text in (
            "I live in Naples with my dog.",
            "Currently based in Salerno.",
            "Vivo a Napoli da sempre.",
            "Abito al Vomero.",
        ):
            with self.subTest(text=text):
                result = self.qualify(
                    make_profile(prompts=(("Where I live", text),))
                )
                self.assertTrue(result.qualified)
                self.assertEqual(result.source, "deterministic")
                self.assertEqual(result.verdict, "in_campania")

    def test_recognised_outside_location_does_not_qualify(self):
        for value in ("Milan", "Berlin", "Rome, Italy"):
            with self.subTest(value=value):
                result = self.qualify(make_profile(lives_in=value))
                self.assertFalse(result.qualified)
                self.assertEqual(result.source, "deterministic")
                self.assertEqual(result.verdict, "not_campania")
                self.assertIn(f"Lives in: {value}", result.evidence)

    def test_italian_language_italy_and_flag_do_not_qualify(self):
        result = self.qualify(
            make_profile(
                prompts=(
                    (
                        "Il mio posto preferito",
                        "Sono italiana e amo l'Italia 🇮🇹, la pizza e Roma.",
                    ),
                )
            )
        )
        self.assertFalse(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertEqual(result.verdict, "not_campania")

    def test_no_cues_does_not_qualify_deterministically(self):
        result = self.qualify(
            make_profile(
                prompts=(("Weekend plans", "I love hiking and coffee."),)
            )
        )
        self.assertFalse(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertEqual(result.verdict, "not_campania")
        self.assertEqual(result.cues, ())
        self.assertIn("No Campania residence cues", result.reason)

    def test_tie_only_cues_alone_do_not_qualify(self):
        cases = (
            make_profile(hometown="Napoli"),
            make_profile(prompts=(("Origin", "I am from Napoli."),)),
            make_profile(prompts=(("Teams", "SSC Napoli fan forever."),)),
            make_profile(prompts=(("Travel", "I would love to visit Napoli."),)),
            make_profile(
                prompts=(("Past", "I used to live in Posillipo."),)
            ),
            make_profile(
                prompts=(("School", "Graduated from Federico II."),)
            ),
            make_profile(school="Università Federico II"),
        )
        for profile in cases:
            with self.subTest(profile=profile):
                cues = location.extract_cues(profile, self.gazetteer)
                self.assertTrue(cues, profile)
                self.assertTrue(
                    all(cue.category == "tie_only" for cue in cues), cues
                )
                result = self.qualify(profile)
                self.assertFalse(result.qualified)
                self.assertEqual(result.source, "deterministic")
                self.assertEqual(result.verdict, "not_campania")

    def test_place_name_inside_longer_word_is_not_matched(self):
        # "Meta" is a Campania comune; "metadata"/"metaphor" must not match.
        profile = make_profile(
            prompts=(
                (
                    "My job",
                    "I work with metadata and write about metaphors.",
                ),
            )
        )
        cues = location.extract_cues(profile, self.gazetteer)
        self.assertEqual(cues, [])
        result = self.qualify(profile)
        self.assertFalse(result.qualified)
        self.assertEqual(result.source, "deterministic")

    def test_accent_and_punctuation_insensitive_place_matching(self):
        result = self.qualify(
            make_profile(prompts=(("Home", "Abito a Sant’Anastasia."),))
        )
        self.assertTrue(result.qualified)
        self.assertEqual(result.source, "deterministic")

    def test_conflicting_cues_require_model_adjudication(self):
        profile = make_profile(
            lives_in="Napoli",
            prompts=(("Where I live", "I live in Milan."),),
        )
        cues = location.extract_cues(profile, self.gazetteer)
        categories = {cue.category for cue in cues}
        self.assertIn("strong_positive", categories)
        self.assertIn("strong_negative", categories)
        self.assertIsNone(location.deterministic_verdict(cues))

    def test_indirect_cues_require_model_adjudication(self):
        for text in (
            "I work at Federico II.",
            "I love the Amalfi Coast.",
            "I hang out in Vomero.",
            "I study at Parthenope.",
        ):
            with self.subTest(text=text):
                profile = make_profile(
                    prompts=(("About me", text),)
                )
                cues = location.extract_cues(profile, self.gazetteer)
                self.assertIn(
                    "indirect", {cue.category for cue in cues}
                )
                self.assertIsNone(location.deterministic_verdict(cues))

    def test_landmark_phrase_containing_di_is_indirect_not_origin(self):
        profile = make_profile(
            prompts=(("Places", "I love the Golfo di Napoli and Isola di Capri."),)
        )
        cues = location.extract_cues(profile, self.gazetteer)
        self.assertTrue(cues)
        self.assertTrue(all(cue.category == "indirect" for cue in cues), cues)
        self.assertIsNone(location.deterministic_verdict(cues))

    def test_unknown_lives_in_requires_model_adjudication(self):
        profile = make_profile(lives_in="Atlantis")
        cues = location.extract_cues(profile, self.gazetteer)
        self.assertEqual(cues[0].category, "unknown")
        self.assertIsNone(location.deterministic_verdict(cues))

    def test_tie_only_plus_indirect_is_ambiguous(self):
        profile = make_profile(
            hometown="Napoli",
            prompts=(("Work", "I work at Federico II."),),
        )
        cues = location.extract_cues(profile, self.gazetteer)
        self.assertIsNone(location.deterministic_verdict(cues))

    def test_province_and_region_names_qualify_as_lives_in(self):
        for value in (
            "Campania",
            "Napoli",
            "Caserta",
            "Salerno",
            "Avellino",
            "Benevento",
        ):
            with self.subTest(value=value):
                result = self.qualify(make_profile(lives_in=value))
                self.assertTrue(result.qualified)
                self.assertEqual(result.source, "deterministic")

    def test_extra_config_places_institutions_and_tie_only_cues_extend_sets(self):
        qualifier = location.ProfileQualifier(
            None,
            extra_places=["Borgo Fittizio"],
            extra_institutions=["Azienda Fittizia"],
            extra_tie_only_cues=["Forza Fittizia"],
        )
        live = qualifier.qualify(make_profile(lives_in="Borgo Fittizio"))
        self.assertTrue(live.qualified)
        self.assertEqual(live.source, "deterministic")

        tie = qualifier.qualify(
            make_profile(prompts=(("About", "Forza Fittizia"),))
        )
        self.assertFalse(tie.qualified)
        self.assertEqual(tie.source, "deterministic")

        institution_cues = location.extract_cues(
            make_profile(prompts=(("Work", "Azienda Fittizia"),)),
            qualifier.gazetteer,
        )
        self.assertTrue(
            any(cue.kind == "institution" for cue in institution_cues)
        )


if __name__ == "__main__":
    unittest.main()
