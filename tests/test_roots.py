"""Tests for per-project render roots: the registry in the default root, path resolution
through it, the set_root move/clear route, and the file route that serves a moved project's files."""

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
PKG = "_h3_roots_test_pkg"


def _load(output_dir):
    """Import roots and editor_api in an isolated package namespace with stubbed ComfyUI globals."""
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

    pkg = types.ModuleType(PKG)
    pkg.__path__ = [str(REPO_ROOT / "h3_editor")]
    patched = {
        "folder_paths": folder_paths,
        "nodes": comfy_nodes,
        "server": server,
        PKG: pkg,
        PKG + ".fetch": fetch,
        PKG + ".project": store,
    }
    for sub in ("archive", "cuts", "listen", "lips", "scene", "detail", "media",
                "vosr2", "looks", "patches", "policy", "hold_cache", "hybrid"):
        patched[PKG + "." + sub] = importlib.import_module("h3_editor." + sub)

    roots = None
    with mock.patch.dict(sys.modules, patched):
        spec = importlib.util.spec_from_file_location(PKG + ".roots", REPO_ROOT / "h3_editor" / "roots.py")
        roots = importlib.util.module_from_spec(spec)
        sys.modules[PKG + ".roots"] = roots
        spec.loader.exec_module(roots)
        patched[PKG + ".roots"] = roots
        sys.modules[PKG + ".roots"] = roots
        spec = importlib.util.spec_from_file_location(
            PKG + ".editor_api", REPO_ROOT / "h3_editor" / "editor_api.py")
        api = importlib.util.module_from_spec(spec)
        sys.modules[PKG + ".editor_api"] = api
        spec.loader.exec_module(api)
    return api, roots, broadcasts, server


def _request(match_info=None, query=None, body=None):
    request = types.SimpleNamespace(match_info=match_info or {}, query=query or {})
    request.can_read_body = body is not None

    async def json():
        return body
    request.json = json
    return request


class RootsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.output_dir = os.path.join(self.tmp.name, "output")
        os.makedirs(self.output_dir, exist_ok=True)
        self.api, self.roots, self.broadcasts, self.server = _load(self.output_dir)
        self.projects = os.path.join(self.output_dir, store.ROOT)
        os.makedirs(self.projects, exist_ok=True)
        self.roots._CACHE.clear()

    def tearDown(self):
        self.api.LOCKS.clear()
        self.roots._CACHE.clear()
        self.tmp.cleanup()

    def test_the_index_round_trips_and_a_bad_file_is_empty(self):
        self.assertEqual(self.roots.read_index(), {})
        self.roots.write_index({"T1_10": os.path.join(self.tmp.name, "renders")})
        self.assertEqual(self.roots.read_index(), {"T1_10": os.path.join(self.tmp.name, "renders")})
        self.assertTrue(os.path.exists(self.roots.index_path()))
        with open(self.roots.index_path(), "w", encoding="utf-8") as f:
            f.write("{ not json")
        self.roots._CACHE.clear()
        self.assertEqual(self.roots.read_index(), {})

    def test_the_cache_follows_the_file(self):
        self.roots.write_index({"T1_10": "C:\\a"})
        other = os.path.join(self.tmp.name, "b")
        self.roots.write_index({"T1_10": other})
        self.assertEqual(self.roots.read_index(), {"T1_10": other})

    def test_project_dir_follows_the_registry(self):
        home = os.path.join(self.projects, "T1_10")
        os.makedirs(home, exist_ok=True)
        self.assertEqual(self.roots.project_dir("T1_10"), home)
        away = os.path.join(self.tmp.name, "renders")
        moved = os.path.join(away, "T1_10")
        os.makedirs(moved, exist_ok=True)
        self.roots.write_index({"T1_10": away})
        self.assertEqual(self.roots.project_dir("T1_10"), moved)
        self.assertEqual(self.roots.project_file("T1_10"), os.path.join(moved, "project.json"))

    def test_folders_merges_the_default_root_and_the_registry(self):
        home = os.path.join(self.projects, "T1_10")
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(home, "project.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        away = os.path.join(self.tmp.name, "renders", "T2_M2")
        os.makedirs(away, exist_ok=True)
        with open(os.path.join(away, "project.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        self.roots.write_index({"T2_M2": os.path.join(self.tmp.name, "renders"), "Gone": os.path.join(away, "x")})
        self.assertEqual(self.roots.folders(), ["T1_10", "T2_M2"])

    def test_resolve_quadrants(self):
        output = os.path.realpath(self.output_dir)
        away = os.path.realpath(os.path.join(self.tmp.name, "renders"))
        rel = "h3take_projects/T2_M2/clips/t1.mp4"
        self.assertEqual(self.roots.resolve(rel), (output, rel))
        self.assertEqual(self.roots.resolve("video/ComfyUI"), (output, "video/ComfyUI"))
        self.assertEqual(self.roots.resolve(""), (output, ""))
        self.roots.write_index({"T2_M2": os.path.join(self.tmp.name, "renders")})
        self.assertEqual(self.roots.resolve(rel), (away, "T2_M2/clips/t1.mp4"))
        self.assertEqual(self.roots.resolve("h3take_projects/T1_10/clips/t9.mp4"),
                         (output, "h3take_projects/T1_10/clips/t9.mp4"))

    def test_the_recorded_subfolder_keeps_the_original_prefix(self):
        self.assertEqual(self.roots.recorded_subfolder("h3take_projects/T2_M2/clips/c1_x"),
                         "h3take_projects/T2_M2/clips")
        self.assertEqual(self.roots.recorded_subfolder("h3take_projects\\T2_M2\\clips\\c1_x"),
                         "h3take_projects\\T2_M2\\clips")
        self.assertEqual(self.roots.recorded_subfolder("video/ComfyUI"), "video")
        self.assertEqual(self.roots.recorded_subfolder(""), "")
        self.assertEqual(self.roots.recorded_subfolder(None), "")


class SetRootRouteTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.output_dir = os.path.join(self.tmp.name, "output")
        os.makedirs(self.output_dir, exist_ok=True)
        self.api, self.roots, self.broadcasts, self.server = _load(self.output_dir)
        self.projects = os.path.join(self.output_dir, store.ROOT)
        home = os.path.join(self.projects, "T1_10")
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(home, "project.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "T1_10", "revision": 1, "clips": []}, f)
        self.roots._CACHE.clear()

    def tearDown(self):
        self.api.LOCKS.clear()
        self.roots._CACHE.clear()
        self.tmp.cleanup()

    async def _root(self, root):
        with mock.patch.dict(sys.modules, {"server": self.server}):
            return await self.api.set_root(_request({"name": "T1_10"}, body={"root": root}))

    async def test_setting_a_root_moves_the_folder_and_records_it(self):
        away = os.path.join(self.tmp.name, "renders")
        response = json.loads((await self._root(away)).text)
        self.assertEqual(response["folder"], "T1_10")
        self.assertEqual(response["root"], os.path.realpath(away))
        self.assertTrue(response["moved"])
        self.assertTrue(os.path.exists(os.path.join(away, "T1_10", "project.json")))
        self.assertFalse(os.path.exists(os.path.join(self.projects, "T1_10", "project.json")))
        self.assertEqual(self.roots.read_index(), {"T1_10": os.path.realpath(away)})
        with open(os.path.join(away, "T1_10", "project.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["revision"], 2)
        self.assertIn("T1_10", self.api.project_folders())

    async def test_an_empty_root_moves_it_back(self):
        away = os.path.join(self.tmp.name, "renders")
        await self._root(away)
        response = json.loads((await self._root("")).text)
        self.assertTrue(response["moved"])
        self.assertEqual(response["root"], "")
        home = os.path.join(self.projects, "T1_10")
        with open(os.path.join(home, "project.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["revision"], 3)
        self.assertFalse(os.path.exists(os.path.join(home, "T1_10")))
        self.assertEqual(os.listdir(away), [])
        self.assertEqual(self.roots.read_index(), {})

    async def test_a_relative_root_is_refused(self):
        request = _request({"name": "T1_10"}, body={"root": "renders"})
        with mock.patch.dict(sys.modules, {"server": self.server}):
            response = await self.api.set_root(request)
        self.assertEqual(response.status, 400)
        self.assertIn("absolute", json.loads(response.text)["error"])

    async def test_a_taken_target_is_refused(self):
        away = os.path.join(self.tmp.name, "renders")
        os.makedirs(os.path.join(away, "T1_10"), exist_ok=True)
        request = _request({"name": "T1_10"}, body={"root": away})
        with mock.patch.dict(sys.modules, {"server": self.server}):
            response = await self.api.set_root(request)
        self.assertEqual(response.status, 409)

    async def test_delete_removes_the_registry_entry(self):
        away = os.path.join(self.tmp.name, "renders")
        await self._root(away)
        with mock.patch.dict(sys.modules, {"server": self.server}):
            response = await self.api.remove(_request({"name": "T1_10"}))
        self.assertEqual(json.loads(response.text)["deleted"], "T1_10")
        self.assertEqual(self.roots.read_index(), {})
        trash = os.path.join(self.projects, ".trash")
        self.assertTrue(any(n.startswith("T1_10_") for n in os.listdir(trash)))

    async def test_output_path_follows_the_move(self):
        away = os.path.join(self.tmp.name, "renders")
        clips = os.path.join(self.projects, "T1_10", "clips")
        os.makedirs(clips, exist_ok=True)
        with open(os.path.join(clips, "t1.mp4"), "wb") as f:
            f.write(b"x")
        sub = "h3take_projects/T1_10/clips"
        before = self.api.output_path(sub, "t1.mp4")
        self.assertEqual(before, os.path.realpath(os.path.join(clips, "t1.mp4")))
        await self._root(away)
        after = self.api.output_path(sub, "t1.mp4")
        self.assertEqual(after, os.path.realpath(os.path.join(away, "T1_10", "clips", "t1.mp4")))
        self.assertTrue(os.path.exists(after))
        recorded = self.roots.recorded_subfolder(sub + "/t1.mp4")
        self.assertEqual(recorded, sub)
        self.assertEqual(self.api.output_path(recorded, "t1.mp4"), after)

    async def test_file_serve_serves_a_moved_file(self):
        away = os.path.join(self.tmp.name, "renders")
        await self._root(away)
        clips = os.path.join(away, "T1_10", "clips")
        os.makedirs(clips, exist_ok=True)
        with open(os.path.join(clips, "t1.mp4"), "wb") as f:
            f.write(b"x")
        query = {"subfolder": "h3take_projects/T1_10/clips", "filename": "t1.mp4"}
        response = await self.api.file_serve(_request(query=query))
        self.assertEqual(response.status, 200)
        missing = await self.api.file_serve(_request(query=dict(query, filename="gone.mp4")))
        self.assertEqual(missing.status, 404)
        dodgy = await self.api.file_serve(_request(query={"subfolder": "h3take_projects/T1_10/clips", "filename": "../project.json"}))
        self.assertEqual(dodgy.status, 400)

    async def test_the_projects_handler_carries_the_registry(self):
        away = os.path.join(self.tmp.name, "renders")
        await self._root(away)
        request = _request()
        stub = types.ModuleType(PKG + ".nodes")
        stub.NODE_CLASS_MAPPINGS = {}
        stub.NODE_DISPLAY_NAME_MAPPINGS = {}
        pkg = types.ModuleType(PKG)
        pkg.__path__ = []
        pkg.nodes = pkg.preview = stub
        with mock.patch.dict(sys.modules, {"server": self.server, PKG: pkg,
                                           PKG + ".nodes": stub, PKG + ".preview": stub}):
            response = await self.api.projects(request)
        body = json.loads(response.text)
        self.assertEqual(body["roots"], {"T1_10": os.path.realpath(away)})


class GraphClassTest(unittest.TestCase):
    def test_the_graphs_use_the_mirror_save_nodes(self):
        with open(REPO_ROOT / "h3_editor" / "project.py", encoding="utf-8") as f:
            source = f.read()
        self.assertEqual(source.count('"19": {"class_type": "H3SaveVideo"'), 3)
        self.assertEqual(source.count('"class_type": "SaveVideo"'), 0)
        self.assertEqual(source.count('"class_type": "H3SaveImage"'), 1)
        with open(REPO_ROOT / "h3_editor" / "editor_api.py", encoding="utf-8") as f:
            source = f.read()
        self.assertIn('"5": {"class_type": "H3SaveImage"', source)


if __name__ == "__main__":
    unittest.main()
