"""Pytest bootstrap: make the suite runnable on a bare interpreter.

pytest imports this repo's root __init__.py — the custom-node entry point — as the
package init behind any test under tests/, and that entry pulls in editor_api, nodes
and preview. At runtime those lean on ComfyUI's globals: folder_paths for the model
folders, server.PromptServer for the route table, and comfy/comfy_api for the node
machinery. None of that exists under pytest yet, so this file stands in for it:

- the repo root goes on sys.path so ``h3_editor`` imports from anywhere;
- ComfyUI's root is located — ``H3_COMFYUI`` overrides — by walking up the ancestors
  for a ``ComfyUI`` directory (or for ``folder_paths.py`` itself, when the repo sits
  inside ComfyUI), and put on sys.path so the real modules win;
- whatever is still missing gets a stub: ``folder_paths`` with the folder table, and
  ``server.PromptServer`` with an instance whose routes record registrations and whose
  loop never fires.

Run it as ``python -m pytest tests/`` from the repo root with ComfyUI's own Python.
"""

import os
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent


def _add_repo():
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))


def _find_comfyui():
    override = os.environ.get("H3_COMFYUI")
    if override:
        path = Path(override)
        if (path / "folder_paths.py").exists():
            return path
    for parent in [REPO, *REPO.parents]:
        if (parent / "folder_paths.py").exists():
            return parent
        candidate = parent / "ComfyUI"
        if (candidate / "folder_paths.py").exists():
            return candidate
    return None


class _Routes:
    """Stands in for aiohttp's route table: registrations are remembered, never served."""

    def __init__(self):
        self.registered = []

    def route(self, method, path, *tail, **options):
        def decorator(handler):
            self.registered.append((method, path))
            return handler
        return decorator

    def static(self, *args, **kwargs):
        pass


class _Loop:
    def call_soon_threadsafe(self, callback, *args):
        return None


class _StubInstance:
    def __init__(self):
        self.routes = _Routes()
        self.loop = _Loop()


def _stub_folder_paths():
    try:
        import folder_paths  # noqa: F401
        return
    except ImportError:
        pass
    module = types.ModuleType("folder_paths")
    module.models_dir = ""
    module.folder_names_and_paths = {}
    module.get_filename_list = lambda *args, **kwargs: []
    module.get_directory = lambda *args, **kwargs: ""
    sys.modules["folder_paths"] = module


def _stub_server():
    module = types.ModuleType("server")

    class PromptServer:
        instance = _StubInstance()

    module.PromptServer = PromptServer
    sys.modules["server"] = module


def _ensure_server():
    try:
        from server import PromptServer
    except Exception:
        _stub_server()
        return
    if getattr(PromptServer, "instance", None) is None:
        PromptServer.instance = _StubInstance()


def _bootstrap():
    _add_repo()
    comfyui = _find_comfyui()
    if comfyui is not None and str(comfyui) not in sys.path:
        sys.path.insert(0, str(comfyui))
    _stub_folder_paths()
    _ensure_server()


_bootstrap()

