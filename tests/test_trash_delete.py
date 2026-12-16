"""CPU tests for the DELETE project route: the move to trash retries while a file the server's own
asset scan still holds blocks the rename (WinError 5 on Windows, seen right after a save)."""

import importlib
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

from aiohttp import web
from h3_editor import fetch
from h3_editor import project as store

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_editor_api(output_dir):
    """Import editor_api in an isolated package namespace with stubbed ComfyUI globals."""
    pkg_name = "_h3_trash_delete_pkg"

    folder_paths = types.ModuleType("folder_paths")
    folder_paths.models_dir = os.path.join(str(output_dir), "models")
    folder_paths.folder_names_and_paths = {
        k: ([folder_paths.models_dir], {".safetensors"})
        for k in ("diffusion_models", "unet_gguf", "loras", "latent_upscale_models",
                  "text_encoders", "clip", "vae", "checkpoints", "model_patches", "background_removal")
    }
    folder_paths.filename_list_cache = {}
    folder_paths.get_output_directory = lambda: str(output_dir)
    folder_paths.get_input_directory = lambda: str(output_dir)
    folder_paths.get_user_directory = lambda: str(output_dir)
    folder_paths.get_folder_paths = lambda kind: [folder_paths.models_dir]
    folder_paths.get_filename_list = lambda kind: []

    comfy_nodes = types.ModuleType("nodes")
    comfy_nodes.NODE_CLASS_MAPPINGS = {}
    comfy_nodes.NODE_DISPLAY_NAME_MAPPINGS = {}

    broadcasts = []
    server = types.ModuleType("server")
    server.PromptServer = types.SimpleNamespace(instance=types.SimpleNamespace(
        send_sync=lambda event, data, sid=None: broadcasts.append((event, data))))

    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(REPO_ROOT / "h3_editor")]
    patched = {
        "folder_paths": folder_paths,
        "nodes": comfy_nodes,
        "server": server,
        pkg_name: pkg,
        f"{pkg_name}.fetch": fetch,
        f"{pkg_name}.project": store,
    }
    for sub in ("archive", "cuts", "listen", "lips", "scene", "detail", "media",
                "vosr2", "looks", "patches", "policy", "hold_cache", "hybrid"):
        patched[f"{pkg_name}.{sub}"] = importlib.import_module(f"h3_editor.{sub}")

    with mock.patch.dict(sys.modules, patched):
        spec = importlib.util.spec_from_file_location(
            f"{pkg_name}.editor_api", REPO_ROOT / "h3_editor" / "editor_api.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[f"{pkg_name}.editor_api"] = mod
        spec.loader.exec_module(mod)
    return mod, broadcasts, server


class TrashDeleteTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.output_dir = os.path.join(self.tmp.name, "output")
        os.makedirs(self.output_dir, exist_ok=True)
        self.api, self.broadcasts, self.server = _load_editor_api(self.output_dir)
        self.projects = os.path.join(self.output_dir, store.ROOT)
        os.makedirs(os.path.join(self.projects, "T1_10"), exist_ok=True)
        with open(os.path.join(self.projects, "T1_10", "project.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "T1_10", "revision": 1}, f)

    def tearDown(self):
        self.api.LOCKS.clear()
        self.tmp.cleanup()

    async def _delete(self, name):
        """Call the route with the fake server module in place: broadcast() imports it at call time."""
        with mock.patch.dict(sys.modules, {"server": self.server}):
            request = types.SimpleNamespace(match_info={"name": name})
            return await self.api.remove(request)

    async def test_a_delete_moves_the_project_folder_to_the_trash(self):
        response = await self._delete("T1_10")
        self.assertEqual(json.loads(response.text)["deleted"], "T1_10")
        trash = os.path.join(self.projects, ".trash")
        moved = os.listdir(trash)
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0].startswith("T1_10_"))
        self.assertTrue(os.path.exists(os.path.join(trash, moved[0], "project.json")))

    async def test_a_folder_a_busy_file_blocks_still_moves_once_the_scan_lets_go(self):
        real_replace = os.replace
        calls = []

        def flaky(source, target, *args):
            calls.append(source)
            if len(calls) <= 2:
                raise PermissionError(13, "Access is denied.", source)
            return real_replace(source, target, *args)

        with mock.patch.object(self.api.os, "replace", flaky), \
             mock.patch.object(self.api, "TRASH_WAIT", 0.001):
            response = await self._delete("T1_10")
        self.assertEqual(json.loads(response.text)["deleted"], "T1_10")
        self.assertEqual(len(calls), 3)
        moved = os.listdir(os.path.join(self.projects, ".trash"))
        self.assertEqual(len(moved), 1)
        self.assertTrue(os.path.exists(os.path.join(self.projects, ".trash", moved[0], "project.json")))

    async def test_a_folder_that_never_moves_reports_the_error(self):
        with mock.patch.object(self.api.os, "replace",
                               side_effect=PermissionError(13, "Access is denied.")), \
             mock.patch.object(self.api, "TRASH_WAIT", 0.001):
            with self.assertRaises(PermissionError):
                await self._delete("T1_10")

    async def test_a_deleting_a_project_that_is_not_there_reports_not_found(self):
        with self.assertRaises(web.HTTPNotFound):
            await self._delete("Ghost")


if __name__ == "__main__":
    unittest.main()
