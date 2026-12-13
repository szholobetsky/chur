"""chur ui | init | new | list | find | values | stores

  chur ui [--port 8096] [--bind ADDR]
  chur init                                    make chur.config, template.md, projects/ (never overwrites)
  chur new "<name>" [KEY=value ...]            a new project folder + project.md from template.md
  chur list [--missing]                        the projects and their fields
  chur find <words> [--section S | --field F]  where the words are ("a phrase" in quotes)
  chur values [FIELD]                          the values used in each field
  chur stores                                  every store chur knows (~/.chur/stores.yaml)

The store: --store DIR, else $CHUR_STORE, else the one of the current folder: <folder>/.chur/<name> (--name, else
the folder's own name; `main` in the home folder). ui, init and new make it when it is not there yet and write it
into ~/.chur/stores.yaml, so a chur started anywhere can open it.
"""
from __future__ import annotations

import argparse
import sys

from . import layout
from .server import DEFAULT_PORT, serve
from .store import Store


def _out(s=""):
    enc = sys.stdout.encoding or "utf-8"
    print(str(s).encode(enc, errors="replace").decode(enc, errors="replace"))


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="chur", description="chur - projects as folders of md files")
    ap.add_argument("--store", help="the store folder itself (default: the current folder's .chur/<name>)")
    ap.add_argument("--name", dest="store_name", help="the store's name inside <folder>/.chur/ (default: the folder's name)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pu = sub.add_parser("ui", help="the web page")
    pu.add_argument("--port", type=int, default=DEFAULT_PORT)
    pu.add_argument("--bind", help="where to listen (default 127.0.0.1; 0.0.0.0 = the network)")
    sub.add_parser("init", help="make the store's files")
    pn = sub.add_parser("new", help="a new project")
    pn.add_argument("name")
    pn.add_argument("values", nargs="*", help="KEY=value")
    pl = sub.add_parser("list", help="the projects")
    pl.add_argument("--missing", action="store_true", help="only those with an empty mandatory field")
    pf = sub.add_parser("find", help="search")
    pf.add_argument("words", nargs="+")
    g = pf.add_mutually_exclusive_group()
    g.add_argument("--section")
    g.add_argument("--field")
    pv = sub.add_parser("values", help="the values of the fields")
    pv.add_argument("field", nargs="?")
    sub.add_parser("stores", help="every store chur knows")
    a = ap.parse_args(argv)

    if a.cmd == "stores":
        start = layout.resolve(store=a.store, name=a.store_name)
        for s in layout.known(start, None):
            mark = "*" if s["start"] else " "
            here = "" if layout.is_store(s["path"]) else "  (not made yet)"
            _out(f"{mark} {s['path']}{here}")
        return 0

    root = layout.resolve(store=a.store, name=a.store_name)
    if a.cmd == "ui":
        serve(root, a.bind, a.port)
        return 0
    if a.cmd in ("init", "new"):
        store = Store(root).ensure()
        layout.register(store.root)
    elif not layout.is_store(root):
        _out(f"no chur store here ({root}): `chur init` makes one, or --store DIR")
        return 1
    else:
        store = Store(root)
    if a.cmd == "init":
        _out(f"store: {store.root}")
        return 0
    if a.cmd == "new":
        values = {"NAME": a.name}
        for kv in a.values:
            k, sep, v = kv.partition("=")
            if not sep:
                ap.error(f"KEY=value expected: {kv}")
            values[k] = v
        p = store.create(values)
        _out(store.projects_dir / p["id"] / "project.md")
        return 0
    if a.cmd == "list":
        cols = store.columns()
        for p in store.projects():
            if a.missing and not p["missing"]:
                continue
            vals = " | ".join(f"{k}={p['fields'].get(k, '')}" for k in cols if p["fields"].get(k))
            miss = f"  [missing: {', '.join(p['missing'])}]" if p["missing"] else ""
            _out(f"{p['id']}: {vals}{miss}")
        return 0
    if a.cmd == "find":
        kind, name = ("section", a.section) if a.section else ("field", a.field) if a.field else ("all", "")
        for r in store.search(" ".join(a.words), kind, name):
            _out(f"{r['project']['id']}  {r['project']['fields'].get('NAME', '')}")
            for h in r["hits"]:
                _out(f"    {h['file']}:{h['line']}  {h['text']}")
        return 0
    if a.cmd == "values":
        for k, vals in store.dictionaries().items():
            if a.field and k != a.field.upper():
                continue
            _out(f"{k}: " + ", ".join(f"{v} ({n})" for v, n in vals))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
