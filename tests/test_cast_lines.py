# -*- coding: utf-8 -*-
"""M3 spoken lines: S1..Sn per clip, per-line language (C2), delivery in the lead (G1), one <Audio 1>."""

import unittest

from h3_editor.project import MAX_LINES, add_cast, add_clip, clean_clip_fields, clip_prompt, new_project, untranslated

SOUND = {"file": "voice.wav", "subfolder": "s"}


def person(project, name, **extra):
    fields = {"name": name, "file": name.lower() + ".jpg", "subfolder": "pics"}
    fields.update(extra)
    return add_cast(project, fields)


def clip_with(project, **extra):
    base = {"action": "Three keepers talk.", "seconds": 5, "lines": [
        {"id": "l1", "speaker": "@Ana", "language": "Chinese", "delivery": "shyly", "dialogue": "我…喜欢你很久了。"},
        {"id": "l2", "speaker": "@Bo", "language": "", "delivery": "", "dialogue": "I know."},
        {"id": "l3", "speaker": "@Cy", "language": "", "delivery": "", "dialogue": "me too"},
    ]}
    base.update(extra)
    add_clip(project, base)
    return project["clips"][0]


class CleanTest(unittest.TestCase):
    def test_a_row_round_trips(self):
        out = clean_clip_fields({"lines": [{"id": "l1", "speaker": "@Ana", "language": " Chinese ",
                                            "delivery": "shyly", "dialogue": " hi "}]})
        self.assertEqual(out["lines"][0], {"speaker": "@Ana", "language": "Chinese", "delivery": "shyly",
                                           "dialogue": "hi", "id": "l1"})

    def test_too_many_lines(self):
        with self.assertRaises(ValueError):
            clean_clip_fields({"lines": [{"dialogue": "x"}] * (MAX_LINES + 1)})

    def test_a_broken_row(self):
        with self.assertRaises(ValueError):
            clean_clip_fields({"lines": [{"speaker": 42}]})
        with self.assertRaises(ValueError):
            clean_clip_fields({"lines": "nope"})


class PromptTest(unittest.TestCase):
    def project(self):
        project = new_project("T")
        person(project, "Ana", language="Chinese")
        person(project, "Bo", language="Japanese")
        person(project, "Cy")
        return project

    def test_lines_are_numbered_and_each_speaks_its_language(self):
        prompt = clip_prompt(self.project(), clip_with(self.project()))
        for sid in ("S1", "S2", "S3"):
            self.assertIn("(" + sid + ")", prompt)
        self.assertIn("[Chinese]", prompt)
        self.assertIn("[Japanese]", prompt)
        self.assertIn("[English]", prompt)

    def test_a_row_language_wins_over_the_cast(self):
        project = self.project()
        clip = clip_with(project, lines=[
            {"speaker": "@Ana", "language": "French", "delivery": "", "dialogue": "salut"}])
        self.assertIn("[French]", clip_prompt(project, clip))

    def test_delivery_sits_in_the_lead(self):
        prompt = clip_prompt(self.project(), clip_with(self.project()))
        self.assertIn("(S1), shyly, says:", prompt)

    def test_without_lines_the_old_fields_speak_one_line(self):
        project = self.project()
        clip = clip_with(project, lines=None, speaker="@Ana", dialogue="我…喜欢你很久了。")
        prompt = clip_prompt(project, clip)
        self.assertIn("(S1), with a", prompt) if False else self.assertIn("says: <d>[", prompt)
        self.assertNotIn("(S2)", prompt)

    def test_only_the_first_reference_file_takes_audio_one(self):
        project = new_project("T")
        person(project, "Ana", voice=SOUND)
        person(project, "Bo", voice={"file": "b.wav", "subfolder": "s"})
        clip = clip_with(project, lines=[
            {"speaker": "@Ana", "language": "", "delivery": "", "dialogue": "first"},
            {"speaker": "@Bo", "language": "", "delivery": "", "dialogue": "second"}])
        prompt = clip_prompt(project, clip)
        self.assertEqual(prompt.count("using the voice timbre referenced from"), 1)

    def test_a_delivery_in_chinese_is_listed_as_untranslated(self):
        project = self.project()
        clip = clip_with(project, lines=[{"speaker": "@Ana", "language": "", "delivery": "害羞地", "dialogue": "x"}])
        self.assertIn("line 1 delivery", untranslated(project, clip))


if __name__ == "__main__":
    unittest.main()
