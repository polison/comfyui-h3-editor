"""The translation cache: what the table holds, how a prompt reads it, and what a save sweeps."""

import copy
import unittest

from h3_editor import translate
from h3_editor.project import add_clip, clip_prompt, merge_editor_save, new_project, untranslated


def clip(**extra):
    base = {"id": "c1", "action": "A keeper walks to the window.", "seconds": 5, "takes": []}
    base.update(extra)
    return base


class TableTest(unittest.TestCase):
    def test_cjk_tells_a_chinese_field_from_an_english_one(self):
        self.assertTrue(translate.cjk("她走进房间。"))
        self.assertTrue(translate.cjk("雨 rain"))
        self.assertFalse(translate.cjk("Rain on glass"))
        self.assertFalse(translate.cjk(""))

    def test_clean_keeps_only_text_and_drops_entries_that_say_what_the_key_says(self):
        table = translate.clean({
            "  她走进房间。  ": {"en": "She walks into the room.", "zh": "她走进房间。", "de": "ignored"},
            "Rain": {"en": "Rain"},
            "": {"en": "x"},
            "no entry": "not a dict",
        })
        self.assertEqual(table, {"她走进房间。": {"en": "She walks into the room."}})

    def test_clean_stops_at_the_limit(self):
        table = translate.clean({str(n): {"en": "word " + str(n)} for n in range(translate.LIMIT + 50)})
        self.assertEqual(len(table), translate.LIMIT)

    def test_lookup_finds_a_translation_by_the_text_and_by_its_strip(self):
        project = {"translations": {"她走进房间。": {"en": "She walks into the room."}}}
        self.assertEqual(translate.lookup(project, "她走进房间。"), "She walks into the room.")
        self.assertEqual(translate.lookup(project, "  她走进房间。 "), "She walks into the room.")
        self.assertIsNone(translate.lookup(project, "没有译过"))
        self.assertIsNone(translate.lookup({}, "她走进房间。"))

    def test_rendered_falls_back_to_the_text_as_written(self):
        project = {"translations": {"她走进房间。": {"en": "She walks into the room."}}}
        self.assertEqual(translate.rendered(project, "她走进房间。"), "She walks into the room.")
        self.assertEqual(translate.rendered(project, "没有译过"), "没有译过")
        self.assertEqual(translate.rendered(project, None), "")

    def test_texts_and_keys_walk_the_project_in_order_and_de_duplicate(self):
        project = {
            "style": "Claymation",
            "cast": [{"name": "A", "description": "a keeper"}, {"name": "B"}],
            "clips": [{"id": "c1", "action": "same", "camera": "same", "sound": "rain",
                       "dialogue": "spoken", "sprite": {"style": "ink"}}],
        }
        self.assertEqual(translate.keys(project),
                         ["Claymation", "a keeper", "same", "rain", "ink"])

    def test_prune_sweeps_entries_no_text_uses_anymore(self):
        project = {
            "translations": {"她走进房间。": {"en": "She walks in."}, "雨": {"en": "Rain"}, "gone": {"en": "x"}},
            "clips": [{"id": "c1", "action": "她走进房间。", "sound": "雨"}],
        }
        self.assertEqual(translate.prune(project), {"她走进房间。": {"en": "She walks in."}, "雨": {"en": "Rain"}})

    def test_missing_names_the_fields_without_english(self):
        project = {"translations": {"雨": {"en": "Rain"}}}
        values = [("style", "Claymation"), ("action", "她走进房间。"), ("sound", "雨"), ("music", "")]
        self.assertEqual(translate.missing(project, values), ["action"])


class PromptTest(unittest.TestCase):
    def test_a_translated_field_reaches_the_prompt_in_english(self):
        project = new_project("x")
        project["style"] = "Claymation"
        made, _ = add_clip(project, {"action": "她走进房间。", "camera": "缓慢推近", "sound": "雨打玻璃",
                                     "speaker": "她, 低沉", "dialogue": "别怕。", "music": ""})
        self.assertIn("她走进房间。", clip_prompt(project, made))
        project["translations"] = {"她走进房间。": {"en": "She walks into the room."},
                                   "缓慢推近": {"en": "Slow push in"},
                                   "雨打玻璃": {"en": "Rain on glass"},
                                   "她, 低沉": {"en": "Her, low"}}
        prompt = clip_prompt(project, made)
        self.assertIn("She walks into the room.", prompt)
        self.assertIn("Slow push in", prompt)
        self.assertIn("Rain on glass", prompt)
        self.assertIn("Her, low", prompt)
        # The spoken words are not translated: dialogue is heard in the language it is spoken in.
        self.assertIn("别怕。", prompt)
        self.assertNotIn("她走进房间。", prompt)

    def test_style_and_cast_descriptions_translate_too(self):
        project = new_project("x")
        project["style"] = "黏土动画"
        made, _ = add_clip(project, {"action": "A keeper walks to the window."})
        project["cast"] = [{"id": "p1", "name": "Keeper", "description": "年长的守窗人"}]
        self.assertIn("黏土动画", clip_prompt(project, made))
        project["translations"] = {"黏土动画": {"en": "Claymation"}, "年长的守窗人": {"en": "An elderly keeper"}}
        self.assertNotIn("黏土动画", clip_prompt(project, made))

    def test_untranslated_reports_the_fields_that_went_in_as_written(self):
        project = new_project("x")
        made, _ = add_clip(project, {"action": "她走进房间。", "sound": "雨打玻璃"})
        self.assertEqual(untranslated(project, made), ["action", "sound"])
        project["translations"] = {"她走进房间。": {"en": "She walks into the room."},
                                   "雨打玻璃": {"en": "Rain on glass"}}
        self.assertEqual(untranslated(project, made), [])

    def test_a_save_keeps_translations_a_project_now_holds(self):
        base = new_project("x")
        add_clip(base, {"action": "她走进房间。"})
        base["translations"] = {"她走进房间。": {"en": "She walks into the room."}}
        current = copy.deepcopy(base)
        mine = copy.deepcopy(base)
        merged = merge_editor_save(base, mine, current)
        self.assertEqual(merged["translations"], {"她走进房间。": {"en": "She walks into the room."}})

    def test_a_save_sweeps_the_entry_of_an_older_text(self):
        base = new_project("x")
        made, _ = add_clip(base, {"action": "她走进房间。"})
        base["translations"] = {"她走进房间。": {"en": "She walks into the room."}}
        current = copy.deepcopy(base)
        mine = copy.deepcopy(base)
        mine["clips"][0]["action"] = "她走出房间。"
        merged = merge_editor_save(base, mine, current)
        self.assertEqual(merged["translations"], {})
        self.assertEqual(untranslated(merged, merged["clips"][0]), ["action"])


if __name__ == "__main__":
    unittest.main()
