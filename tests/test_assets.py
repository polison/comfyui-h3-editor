"""Tests for the asset libraries: the global library's registry and folder, the file layer that
serves it (D10), its four routes, the project's own library field, and the catalog copy fix
that sends a moved project's copies to its own root."""

import importlib
import importlib.util
import io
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
PKG = "_h3_assets_test_pkg"


def _load(output_dir):
    """Import assets, roots and editor_api in an isolated package namespace with stubbed ComfyUI globals."""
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
    folder_paths.get_user_directory = lambda: os.path.join(str(output_dir), "..", "user")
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

    loaded = {}
    with mock.patch.dict(sys.modules, patched):
        for name in ("assets", "roots", "editor_api"):
            spec = importlib.util.spec_from_file_location(
                PKG + "." + name, REPO_ROOT / "h3_editor" / (name + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[PKG + "." + name] = module
            spec.loader.exec_module(module)
            loaded[name] = module
    return (loaded["editor_api"], loaded["roots"], loaded["assets"], broadcasts, server)


def _request(match_info=None, query=None, body=None, post=None):
    request = types.SimpleNamespace(match_info=match_info or {}, query=query or {})
    request.can_read_body = body is not None or post is not None

    async def json():
        return body
    request.json = json

    async def post_form():
        return post or {}
    request.post = post_form
    return request


def _upload(filename, data=b"picture"):
    return {"file": types.SimpleNamespace(file=io.BytesIO(data), filename=filename)}


class LibraryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.output_dir = os.path.join(self.tmp.name, "output")
        os.makedirs(self.output_dir, exist_ok=True)
        self.api, self.roots, self.assets, self.broadcasts, self.server = _load(self.output_dir)
        self.assets._CACHE.clear()

    def tearDown(self):
        self.api.LOCKS.clear()
        self.assets._CACHE.clear()
        self.tmp.cleanup()

    def test_the_library_sits_in_the_user_folder(self):
        self.assertEqual(os.path.realpath(self.assets.global_dir()),
                         os.path.realpath(os.path.join(self.tmp.name, "user", "h3editor", "assets")))
        self.assertTrue(os.path.isdir(self.assets.global_dir()))

    def test_the_index_round_trips_and_a_bad_file_is_empty(self):
        self.assertEqual(self.assets.read_index(), [])
        row = {"id": "a1", "kind": "image", "file": "x.png", "subfolder": "h3editor_assets"}
        self.assets.write_index([row])
        self.assertEqual(self.assets.read_index(), [row])
        with open(self.assets.index_path(), "w", encoding="utf-8") as f:
            f.write("{ not json")
        self.assets._CACHE.clear()
        self.assertEqual(self.assets.read_index(), [])

    def test_the_cache_follows_the_file(self):
        self.assets.write_index([{"id": "a1", "kind": "image", "file": "x.png"}])
        self.assets.write_index([{"id": "a2", "kind": "image", "file": "y.png"}])
        self.assertEqual([r["id"] for r in self.assets.read_index()], ["a2"])

    def test_kind_of_reads_the_extension(self):
        self.assertEqual(self.assets.kind_of(".png"), "image")
        self.assertEqual(self.assets.kind_of(".wav"), "audio")
        self.assertEqual(self.assets.kind_of(".mp4"), "video")
        self.assertIsNone(self.assets.kind_of(".txt"))

    def test_add_and_remove(self):
        row, path = self.assets.add(".png", tags=["faces"])
        self.assertEqual(row["kind"], "image")
        self.assertEqual(row["subfolder"], "h3editor_assets")
        with open(path, "wb") as f:
            f.write(b"x")
        rows = self.assets.read_index() + [row]
        self.assets.write_index(rows)
        found = self.assets.find(rows, row["id"])
        self.assertEqual(found["tags"], ["faces"])
        rows, gone = self.assets.remove(rows, row["id"])
        self.assertEqual(rows, [])
        self.assertEqual(gone["id"], row["id"])
        with self.assertRaises(KeyError):
            self.assets.find(rows, row["id"])
        with self.assertRaises(ValueError):
            self.assets.new_row(".txt")

    def test_output_path_serves_the_library_and_stays_inside(self):
        row, path = self.assets.add(".png")
        with open(path, "wb") as f:
            f.write(b"x")
        self.assertEqual(self.api.output_path("h3editor_assets", row["file"]), os.path.realpath(path))
        # A name that tries to climb out is reduced to its basename, like the output tree's.
        self.assertEqual(self.api.output_path("h3editor_assets", "../index.json"),
                         os.path.realpath(os.path.join(self.assets.global_dir(), "index.json")))

    async def test_file_serve_serves_a_library_file(self):
        row, path = self.assets.add(".png")
        with open(path, "wb") as f:
            f.write(b"x")
        query = {"subfolder": "h3editor_assets", "filename": row["file"]}
        response = await self.api.file_serve(_request(query=query))
        self.assertEqual(response.status, 200)
        missing = await self.api.file_serve(_request(query=dict(query, filename="gone.png")))
        self.assertEqual(missing.status, 404)
        dodgy = await self.api.file_serve(
            _request(query={"subfolder": "h3editor_assets", "filename": "../index.json"}))
        self.assertEqual(dodgy.status, 400)

    async def test_the_routes_upload_list_update_and_remove(self):
        with mock.patch.dict(sys.modules, {"server": self.server}):
            listed = json.loads((await self.api.asset_list(_request())).text)
            self.assertEqual(listed, {"assets": []})
            uploaded = json.loads((await self.api.asset_upload(
                _request(post=_upload("face.png")))).text)
            self.assertEqual(uploaded["kind"], "image")
            self.assertTrue(os.path.isfile(os.path.join(self.assets.global_dir(), uploaded["file"])))
            listed = json.loads((await self.api.asset_list(_request())).text)
            self.assertEqual([r["id"] for r in listed["assets"]], [uploaded["id"]])
            bad = await self.api.asset_upload(_request(post=_upload("notes.txt")))
            self.assertEqual(bad.status, 400)
            nofile = await self.api.asset_upload(_request(post={}))
            self.assertEqual(nofile.status, 400)
            updated = json.loads((await self.api.asset_update(
                _request(body={"id": uploaded["id"], "tags": ["face", "ref"]}))).text)
            self.assertEqual(updated["assets"][0]["tags"], ["face", "ref"])
            updated = json.loads((await self.api.asset_update(
                _request(body={"id": uploaded["id"], "tags": []}))).text)
            self.assertNotIn("tags", updated["assets"][0])
            removed = json.loads((await self.api.asset_remove(
                _request(body={"id": uploaded["id"]}))).text)
            self.assertEqual(removed["assets"], [])
            self.assertFalse(os.path.exists(os.path.join(self.assets.global_dir(), uploaded["file"])))
            gone = await self.api.asset_remove(_request(body={"id": "a9"}))
            self.assertEqual(gone.status, 404)

    def test_a_moved_projects_copies_go_to_its_own_root(self):
        away = os.path.join(self.tmp.name, "renders")
        os.makedirs(os.path.join(away, "T1_10"), exist_ok=True)
        self.roots.write_index({"T1_10": away})
        folder, sub = self.api.project_assets_folder("T1_10")
        self.assertEqual(folder, os.path.join(away, "T1_10", "assets"))
        self.assertEqual(sub, "h3take_projects/T1_10/assets")

    def test_the_project_field_cleans_asset_rows(self):
        rows = store.clean_assets([
            {"file": "a.png", "subfolder": "h3take_projects/T1_10/assets"},
            {"id": "a2", "kind": "audio", "file": "b.wav", "subfolder": "h3editor_assets",
             "cast": "c1", "tags": ["voice"]},
        ])
        self.assertTrue(rows[0]["id"].startswith("a"))
        self.assertEqual(rows[0], {"id": rows[0]["id"], "kind": "image", "file": "a.png",
                                   "subfolder": "h3take_projects/T1_10/assets"})
        self.assertEqual(rows[1], {"id": "a2", "kind": "audio", "file": "b.wav",
                                   "subfolder": "h3editor_assets", "cast": "c1", "tags": ["voice"]})
        self.assertEqual(store.clean_assets(None), [])
        with self.assertRaises(ValueError):
            store.clean_assets({"file": "a.png"})
        with self.assertRaises(ValueError):
            store.clean_assets([{"file": "a.png", "color": "red"}])
        with self.assertRaises(ValueError):
            store.clean_assets([{"file": "a.png", "kind": "text"}])
        with self.assertRaises(ValueError):
            store.clean_assets([{"file": "a.png", "tags": "red"}])

    def test_the_fields_and_routes_are_registered(self):
        self.assertIn("assets", store.PROJECT_FIELDS)
        self.assertIn("assets", store.CLIP_FIELDS)
        fields = store.clean_clip_fields({"assets": ["a1", "a2"]})
        self.assertEqual(fields["assets"], ["a1", "a2"])
        with self.assertRaises(ValueError):
            store.clean_clip_fields({"assets": [{"file": "a.png"}]})
        with open(REPO_ROOT / "h3_editor" / "editor_api.py", encoding="utf-8") as f:
            source = f.read()
        for route in ('("GET", "/h3take/api/assets", "asset_list")',
                      '("POST", "/h3take/api/assets", "asset_upload")',
                      '("POST", "/h3take/api/assets/remove", "asset_remove")',
                      '("POST", "/h3take/api/assets/update", "asset_update")'):
            self.assertIn(route, source)


if __name__ == "__main__":
    unittest.main()