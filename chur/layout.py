"""Where a store lives and which stores chur knows.

A store is `<folder>/.chur/<name>/` (the pantheon's `.<tool>/<name>/` rule): `chur` started in a folder works on
that folder's store — the one named like the folder, else `main`, else the first; none yet -> it is made as
`<folder>/.chur/<folder's name>` (`main` in the home folder, where `~/.chur/main` is the first store).

Every store chur is started on (ui, init, new) is written into `~/.chur/stores.yaml`, so a chur started anywhere
can list it and work on it as if it had been started in that folder.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import yaml

from .store import CONFIG, slug

TOOL_DIR = ".chur"
REGISTRY = "stores.yaml"


def home():
    """chur's own folder (~/.chur): netguard's config.json, stores.yaml. $CHUR_HOME for the tests."""
    return Path(os.environ.get("CHUR_HOME") or Path.home() / TOOL_DIR)


def _user_home():
    return Path(os.environ.get("CHUR_USER_HOME") or Path.home())


def is_store(p):
    return (Path(p) / CONFIG).is_file()


def stores_in(folder):
    """The stores in <folder>/.chur/ (folders holding a chur.config)."""
    d = Path(folder) / TOOL_DIR
    if not d.is_dir():
        return []
    return sorted((x for x in d.iterdir() if x.is_dir() and not x.name.startswith(".") and is_store(x)),
                  key=lambda x: x.name.lower())


def default_name(folder):
    folder = Path(folder).resolve()
    if folder == _user_home().resolve():
        return "main"
    return slug(folder.name) or "main"


def resolve(start=None, store=None, name=None):
    """The store to work on: --store / $CHUR_STORE as given; else in the start folder: the one named `name`,
    else the one named like the folder, else main, else the first; else a new <start>/.chur/<name>."""
    explicit = store or os.environ.get("CHUR_STORE")
    if explicit:
        return Path(explicit).expanduser().resolve()
    start = Path(start or os.getcwd()).resolve()
    found = stores_in(start)
    want = [n for n in (name, default_name(start), "main") if n]
    for n in want:
        for s in found:
            if s.name == n:
                return s.resolve()
    if found and not name:
        return found[0].resolve()
    return (start / TOOL_DIR / (slug(name) if name else default_name(start))).resolve()


def folder_of(store_path):
    """The folder a store belongs to: <folder>/.chur/<name> -> <folder>; any other place -> the store itself."""
    p = Path(store_path)
    return p.parent.parent if p.parent.name == TOOL_DIR else p


# ---------------------------------------------------------------------------- the registry

def registry_path():
    return home() / REGISTRY


def registered():
    try:
        data = yaml.safe_load(registry_path().read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return []
    items = data.get("stores") if isinstance(data, dict) else None
    return [str(x) for x in items or [] if isinstance(x, str) and x.strip()]


def register(store_path):
    p = str(Path(store_path).resolve())
    have = registered()
    if any(os.path.normcase(x) == os.path.normcase(p) for x in have):
        return False
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("# chur: the stores chur was started on (a store = <folder>/.chur/<name>)\n"
                   + yaml.safe_dump({"stores": have + [p]}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    os.replace(tmp, path)
    return True


def store_id(store_path):
    return hashlib.sha1(os.path.normcase(str(Path(store_path).resolve())).encode("utf-8")).hexdigest()[:12]


def known(start_store, start_folder=None):
    """[{id, path, folder, name, start}] — the start store first, then the stores of the start folder, then the
    registered ones that still exist on disk (each once)."""
    out, seen = [], set()

    def add(p, is_start=False):
        p = Path(p).resolve()
        k = os.path.normcase(str(p))
        if k in seen or not (is_start or is_store(p)):
            return
        seen.add(k)
        folder = folder_of(p)
        out.append({"id": store_id(p), "path": str(p), "folder": str(folder), "name": p.name, "start": is_start})

    add(start_store, True)
    if start_folder:
        for s in stores_in(start_folder):
            add(s)
    for s in registered():
        add(s)
    return out
