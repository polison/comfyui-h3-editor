"""Where a project's files live: a registry maps each project folder to a root of its own.

A project's files are recorded as "h3take_projects/<folder>/...". When a project is given a
render root, its whole folder moves to <root>/<folder> and the registry in the default root
remembers it, so every recorded path still resolves, to the new place. The registry itself
sits in the default root, which is found without it. No Comfy import beyond folder_paths.
"""

import json
import os

import folder_paths

from . import project as store

INDEX = "index.json"
_CACHE = {}


def default_root():
    """The folder every project lives in, unless the registry points one elsewhere."""
    path = os.path.join(folder_paths.get_output_directory(), store.ROOT)
    os.makedirs(path, exist_ok=True)
    return path


def index_path():
    return os.path.join(default_root(), INDEX)


def read_index():
    """The registry: {folder: absolute root}. Read again only when the file changed; a broken file is empty."""
    path = index_path()
    try:
        changed = os.path.getmtime(path)
    except OSError:
        changed = None
    if _CACHE.get("path") == path and _CACHE.get("mtime") == changed:
        return dict(_CACHE.get("index", {}))
    index = {}
    if changed is not None:
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                index = {str(folder): str(root) for folder, root in loaded.items()
                         if isinstance(root, str) and root.strip()}
        except (OSError, ValueError):
            index = {}
    _CACHE.clear()
    _CACHE.update(path=path, mtime=changed, index=index)
    return dict(index)


def write_index(index):
    """Save the registry and refresh the cache, so the next read does not go back to disk."""
    clean = {str(folder): str(root) for folder, root in (index or {}).items()}
    path = index_path()
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=1)
    os.replace(temporary, path)
    _CACHE.clear()
    _CACHE.update(path=path, mtime=os.path.getmtime(path), index=clean)


def moved_root(folder):
    """The absolute root a moved project's folder sits in, or None when it has not moved."""
    return read_index().get(folder) or None


def known_roots():
    return {os.path.realpath(root) for root in read_index().values()}


def project_file(folder):
    return os.path.join(project_dir(folder), "project.json")


def history_folder(folder):
    return os.path.join(project_dir(folder), "history")


def project_dir(folder):
    """Where a project's folder is: its own root when it has one, the default root otherwise."""
    root = moved_root(folder)
    return os.path.join(root, folder) if root else os.path.join(default_root(), folder)


def recorded_subfolder(prefix):
    """The subfolder a save records: the original prefix's folder, untouched by resolution, so the
    recorded path stays the one the graph wrote and resolve can map it back after a move."""
    return os.path.dirname(str(prefix or ""))


def resolve(rel):
    """A recorded path's base and remainder. "h3take_projects/<folder>/..." of a moved project
    resolves at its own root; anything else stays inside the output folder."""
    parts = str(rel or "").replace("\\", "/").strip("/").split("/") if rel else []
    if len(parts) > 1 and parts[0] == store.ROOT:
        root = moved_root(parts[1])
        if root:
            return os.path.realpath(root), "/".join(parts[1:])
    return os.path.realpath(folder_paths.get_output_directory()), str(rel or "")


def folders():
    """Every project: the ones in the default root, plus the moved ones the registry still points at."""
    found = set()
    base = default_root()
    try:
        for name in os.listdir(base):
            if os.path.exists(os.path.join(base, name, "project.json")):
                found.add(name)
    except OSError:
        pass
    for name, root in read_index().items():
        if os.path.exists(os.path.join(root, name, "project.json")):
            found.add(name)
    return sorted(found)
