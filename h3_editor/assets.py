"""The asset libraries: pictures, sounds and videos a project, a cast member or a clip can pick up.

A global library serves every project and sits in the user folder; a project's own library sits
in its folder beside its clips. The global one's files are recorded under the virtual subfolder
"h3editor_assets", which resolve maps to the library's directory, so the file layer (output_path
and the file route) serves both libraries and a project's renders through one containment check
(D10). The registry is a JSON list beside the files; a broken one is empty, the way roots.py's is.
"""

import json
import os
import time
import uuid

import folder_paths

SUB = "h3editor_assets"   # the virtual subfolder a global library's files are recorded under
FOLDER = "h3editor"       # user/h3editor/assets
INDEX = "index.json"
_CACHE = {}

PICTURES = (".png", ".jpg", ".jpeg", ".webp")
SOUNDS = (".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aac")
VIDEOS = (".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi")
KINDS = (("image", PICTURES), ("audio", SOUNDS), ("video", VIDEOS))
EXTENSIONS = tuple(ext for _, allowed in KINDS for ext in allowed)


def kind_of(extension):
    """The kind an extension names, or None."""
    for kind, allowed in KINDS:
        if extension in allowed:
            return kind
    return None


def global_dir():
    """The global library's folder, made if it is not there yet."""
    path = os.path.join(folder_paths.get_user_directory(), FOLDER, "assets")
    os.makedirs(path, exist_ok=True)
    return path


def index_path():
    return os.path.join(global_dir(), INDEX)


def read_index():
    """The registry: the rows, in order. Read again only when the file changed; a broken one is empty."""
    path = index_path()
    try:
        changed = os.path.getmtime(path)
    except OSError:
        changed = None
    if _CACHE.get("path") == path and _CACHE.get("mtime") == changed:
        return [dict(row) for row in _CACHE.get("rows", [])]
    rows = []
    if changed is not None:
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict) and isinstance(loaded.get("assets"), list):
                rows = [row for row in loaded["assets"]
                         if isinstance(row, dict) and isinstance(row.get("id"), str)
                         and isinstance(row.get("file"), str) and row["file"]]
        except (OSError, ValueError):
            rows = []
    _CACHE.clear()
    _CACHE.update(path=path, mtime=changed, rows=[dict(row) for row in rows])
    return [dict(row) for row in rows]


def write_index(rows):
    """Save the registry and refresh the cache, so the next read does not go back to disk."""
    clean = [dict(row) for row in (rows or [])]
    path = index_path()
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump({"assets": clean}, f, indent=1)
    os.replace(temporary, path)
    _CACHE.clear()
    _CACHE.update(path=path, mtime=os.path.getmtime(path), rows=[dict(row) for row in clean])


def new_row(extension, tags=None):
    """A registry row for a file of this extension, with its name already chosen."""
    kind = kind_of(extension)
    if kind is None:
        raise ValueError("use a %s file" % ", ".join(ext for _, allowed in KINDS for ext in allowed))
    row = {"id": "a" + uuid.uuid4().hex[:8], "kind": kind, "file": uuid.uuid4().hex[:12] + extension,
           "subfolder": SUB}
    if tags:
        row["tags"] = [str(tag) for tag in tags if str(tag).strip()]
    return row


def add(extension, tags=None):
    """Add a file to the global library: the row, for the caller to write next to the saved file.
    Returns (row, path); the caller writes the file to path and the row to the index."""
    row = new_row(extension, tags)
    return row, os.path.join(global_dir(), row["file"])


def find(rows, asset_id):
    for row in rows:
        if row.get("id") == asset_id:
            return row
    raise KeyError("no asset %s in the library" % asset_id)


def remove(rows, asset_id):
    """The rows without one, and the row that went. The caller deletes the file."""
    row = find(rows, asset_id)
    return [r for r in rows if r is not row], row


def clean_tags(value):
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(tag, str) for tag in value):
        raise ValueError("tags is a list of text")
    return [tag for tag in value if tag.strip()]