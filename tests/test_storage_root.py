"""Unit tests for the storage root: where the project data lives, the link that keeps it under the output
folder, and the lexical path checks that keep serving files through it. Runs on CPU without ComfyUI or GPU;
folder_paths comes from ComfyUI's root, which the suite puts on sys.path."""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

try:
    import folder_paths  # ComfyUI's root, which the suite puts on sys.path when it runs there
except ImportError:
    folder_paths = types.ModuleType("folder_paths")
    folder_paths.get_output_directory = lambda: os.path.join(os.getcwd(), "output")
    sys.modules.setdefault("folder_paths", folder_paths)

from h3editor import editor_api

ROOT = "h3take_projects"


class StorageRootTest(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="h3root_")
        self.output = os.path.join(self.base, "output")
        os.makedirs(self.output)
        self.write_settings({})
        self.patches = [
            mock.patch.object(folder_paths, "get_output_directory", return_value=self.output),
            mock.patch.object(editor_api, "settings_file", return_value=self.settings_path()),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def settings_path(self):
        return os.path.join(self.base, "settings.json")

    def write_settings(self, found):
        with open(self.settings_path(), "w", encoding="utf-8") as file:
            json.dump(found, file)

    def set_env_root(self, value):
        patcher = mock.patch.dict(os.environ, {"H3TAKE_ROOT": value})
        patcher.start()
        self.addCleanup(patcher.stop)

    def link(self):
        return os.path.join(self.output, ROOT)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def test_default_root_is_a_real_folder_under_output(self):
        self.assertEqual(editor_api.configured_root(), self.link())
        self.assertEqual(editor_api.root(), self.link())
        self.assertTrue(os.path.isdir(self.link()))
        self.assertFalse(os.path.islink(self.link()))

    def test_env_root_links_output_to_the_configured_folder(self):
        target = os.path.join(self.base, "data", "h3editor")
        self.set_env_root(target)
        self.assertEqual(editor_api.configured_root(), target)
        self.assertEqual(editor_api.root(), self.link())
        self.assertTrue(os.path.islink(self.link()))
        self.assertTrue(os.path.samefile(self.link(), target))
        with open(os.path.join(self.link(), "marker.txt"), "w") as file:
            file.write("through the link")
        with open(os.path.join(target, "marker.txt"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "through the link")

    def test_settings_root_with_a_relative_path_sits_under_output(self):
        self.write_settings({"root": "elsewhere/data"})
        self.assertEqual(editor_api.configured_root(), os.path.normpath(os.path.join(self.output, "elsewhere", "data")))
        editor_api.root()
        self.assertTrue(os.path.islink(self.link()))

    def test_the_first_call_under_a_moved_root_moves_the_old_data(self):
        os.makedirs(os.path.join(self.link(), "Yaojing"))
        with open(os.path.join(self.link(), "Yaojing", "project.json"), "w") as file:
            file.write('{"name": "Yaojing"}')
        target = os.path.join(self.base, "data")
        self.set_env_root(target)
        editor_api.root()
        self.assertTrue(os.path.islink(self.link()))
        self.assertTrue(os.path.samefile(self.link(), target))
        with open(os.path.join(target, "Yaojing", "project.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)["name"], "Yaojing")
        with open(os.path.join(self.link(), "Yaojing", "project.json"), encoding="utf-8") as file:
            self.assertEqual(json.load(file)["name"], "Yaojing")

    def test_a_new_root_repoints_the_link(self):
        first = os.path.join(self.base, "first")
        second = os.path.join(self.base, "second")
        self.set_env_root(first)
        editor_api.root()
        self.assertTrue(os.path.samefile(self.link(), first))
        self.set_env_root(second)
        editor_api.root()
        self.assertTrue(os.path.samefile(self.link(), second))
        self.assertFalse(os.path.samefile(self.link(), first))

    def test_output_path_checks_lexically_so_links_pass(self):
        target = os.path.join(self.base, "data")
        self.set_env_root(target)
        editor_api.root()
        path = editor_api.output_path(ROOT + "/Yaojing/clips", "take.mp4")
        self.assertEqual(path, os.path.normpath(os.path.join(self.output, ROOT, "Yaojing", "clips", "take.mp4")))
        with self.assertRaises(Exception):
            editor_api.output_path("../../etc", "take.mp4")

    def test_source_path_finds_files_behind_the_link(self):
        target = os.path.join(self.base, "data")
        self.set_env_root(target)
        editor_api.root()
        os.makedirs(target, exist_ok=True)
        with open(os.path.join(target, "source.mp4"), "w") as file:
            file.write("video")
        path = editor_api.source_path("output", ROOT, "source.mp4")
        self.assertTrue(os.path.isfile(path))
        with self.assertRaises(ValueError):
            editor_api.source_path("output", "../../x", "source.mp4")

    def test_save_settings_round_trips_the_root(self):
        class Request:
            async def json(self):
                return {"root": self.value}

        request = Request()
        request.value = os.path.join(self.base, "data")
        asyncio.run(editor_api.save_settings(request))
        self.assertEqual(editor_api.configured_root(), request.value)
        request.value = ""
        asyncio.run(editor_api.save_settings(request))
        self.assertEqual(editor_api.configured_root(), self.link())


if __name__ == "__main__":
    unittest.main()