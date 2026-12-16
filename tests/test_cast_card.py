# -*- coding: utf-8 -*-
"""M2 cast cards: voice as a bare asset or a {file, description} card, and the card's language."""

import unittest

from h3_editor.project import (add_cast, add_clip, clip_language, clip_prompt, clip_voice, new_project,
                               untranslated, update_cast, voice_asset, voice_text)

SOUND = {"file": "voice.wav", "subfolder": "h3take_projects/T/voices"}
PICTURE = {"file": "face.jpg", "subfolder": "h3take_projects/T/pics"}


def card(**member):
    project = new_project("T")
    add_cast(project, member)
    return project


class ShapeTest(unittest.TestCase):
    def test_bare_asset_stays_bare(self):
        project = card(name="Ana", voice=SOUND)
        self.assertEqual(voice_asset(project["cast"][0]), SOUND)
        self.assertEqual(voice_text(project["cast"][0]), "")

    def test_card_keeps_file_and_timbre(self):
        project = card(name="Ana", voice={"file": SOUND, "description": "low husky"})
        self.assertEqual(voice_asset(project["cast"][0]), SOUND)
        self.assertEqual(voice_text(project["cast"][0]), "low husky")

    def test_card_without_file(self):
        project = card(name="Ana", voice={"description": "low husky"})
        self.assertIsNone(voice_asset(project["cast"][0]))
        self.assertEqual(voice_text(project["cast"][0]), "low husky")

    def test_language_round_trips(self):
        project = card(name="Ana", file=PICTURE["file"], subfolder=PICTURE["subfolder"], language="Chinese")
        self.assertEqual(project["cast"][0]["language"], "Chinese")
        update_cast(project, project["cast"][0]["id"], {"language": "Japanese"})
        self.assertEqual(project["cast"][0]["language"], "Japanese")

    def test_a_broken_voice_is_refused(self):
        with self.assertRaises(ValueError):
            card(name="Ana", voice=42)


class SpeakTest(unittest.TestCase):
    def speaking(self, project, **extra):
        base = {"action": "She looks out.", "speaker": "@Ana", "seconds": 5,
                "dialogue": "I liked you for a long time."}
        base.update(extra)
        add_clip(project, base)
        return project["clips"][0]

    def test_written_timbre_counts_as_a_voice(self):
        project = card(name="Ana", voice={"description": "low husky"})
        self.assertEqual(clip_voice(project, self.speaking(project))["name"], "Ana")

    def test_no_voice_no_reference(self):
        project = card(name="Ana", file=PICTURE["file"], subfolder=PICTURE["subfolder"])
        self.assertIsNone(clip_voice(project, self.speaking(project)))

    def test_language_follows_the_named_cast_member(self):
        project = card(name="Ana", file=PICTURE["file"], subfolder=PICTURE["subfolder"], language="Chinese")
        self.assertEqual(clip_language(project, self.speaking(project, language="English")), "Chinese")

    def test_clip_language_when_the_member_says_nothing(self):
        project = card(name="Ana", file=PICTURE["file"], subfolder=PICTURE["subfolder"])
        self.assertEqual(clip_language(project, self.speaking(project, language="English")), "English")
        self.assertEqual(clip_language(project, self.speaking(project, language="", speaker="A keeper")), "English")


class PromptTest(unittest.TestCase):
    def prompt(self, project, **extra):
        base = {"action": "She looks out.", "speaker": "@Ana", "seconds": 5,
                "dialogue": "I liked you for a long time."}
        base.update(extra)
        add_clip(project, base)
        return clip_prompt(project, project["clips"][0])

    def test_written_timbre_reaches_the_prompt_without_an_audio_tag(self):
        project = card(name="Ana", voice={"description": "low husky"})
        prompt = self.prompt(project)
        self.assertIn("with a low husky voice,", prompt)
        self.assertNotIn("<Audio 1>", prompt)

    def test_a_reference_file_still_names_audio_one(self):
        project = card(name="Ana", voice=SOUND)
        prompt = self.prompt(project)
        self.assertIn("using the voice timbre referenced from <Audio 1>,", prompt)

    def test_timbre_joins_a_pictured_subject(self):
        project = card(name="Ana", file=PICTURE["file"], subfolder=PICTURE["subfolder"], voice={"description": "low husky"})
        prompt = self.prompt(project, cast=[project["cast"][0]["id"]])
        self.assertIn("low husky", prompt.split("subject_definitions:")[1].split("summary:")[0])

    def test_voice_timbre_is_listed_as_untranslated(self):
        project = card(name="Ana", voice={"description": "低沉沙哑"})
        clip = {"action": "x", "speaker": "@Ana", "seconds": 5}
        add_clip(project, clip)
        self.assertIn("cast voice: Ana", untranslated(project, clip))


if __name__ == "__main__":
    unittest.main()
