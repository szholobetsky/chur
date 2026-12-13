"""chur ui — the web page over the stores (Flask + waitress, 127.0.0.1 unless --bind, netguard as every pantheon UI).

The page works on one store at a time, named in every request (header X-Chur-Store, or ?s= / form field s: a
store's id from /api/state); none named = the store chur was started on. Only the start store, the stores of the
start folder and those in ~/.chur/stores.yaml can be named — never a path from the page. Two tabs may work on
two stores at once.

Routes:
  GET  /                               the page
  GET  /api/state                      the store, its columns, sections, statuses; stores: every store chur knows
  GET  /api/projects                   [{id, path, fields, missing, sections, modified}]
  POST /api/projects {fields}          a new project: its folder + project.md copied from template.md
  GET  /api/dictionaries               {field: [[value, count]]}
  POST /api/search {query, kind, name} kind: all | section | field
  GET  /api/files?project=             the project folder's files
  POST /api/files/upload               multipart: project, dir, files
  GET  /api/files/raw?project=&path=   a file (download=1: as an attachment)
  POST /api/open {project, path?}      opens the folder (or a file) in this computer's own program
  GET  /api/store-file?name=           chur.config / template.md;  POST {name, text} writes it
  GET  /api/profiles                   {profiles: {name: {filters, sort}}}  (profiles.yaml in the store)
  POST /api/profiles {name, profile}   save / overwrite;  POST /api/profiles/delete {name}
  POST /api/sources/yasna {query}      yasna -g
  POST /api/sources/tools {query}      .1bcoder folders under SEARCH_ROOTS and the store's own folder, vyrii
  /khors/<store id>/…                  the md editor on that store (when khors is installed); /khors/_/… = start
"""
from __future__ import annotations

import ipaddress
import os
import subprocess
import sys
import threading
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory

from . import layout, sources
from .netguard import Guard
from .store import CONFIG, TEMPLATE, Store

UI_DIR = Path(__file__).parent / "webui"
DEFAULT_PORT = 8096
home = layout.home


def guard():
    return Guard("chur", home)


def _local(addr):
    try:
        return ipaddress.ip_address((addr or "").split("%")[0]).is_loopback
    except ValueError:
        return False


def open_in_os(path):
    """The folder / file in this computer's own program (Explorer, Finder, the desktop's file manager)."""
    p = str(path)
    if sys.platform.startswith("win"):
        os.startfile(p)                                     # noqa: S606 — a path chur checked, never a command
    elif sys.platform == "darwin":
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p])


def _has_khors():
    try:
        import khors.web  # noqa: F401
        return True
    except ImportError:
        return False


class Stores:
    """The stores this server may work on, and one Store object per path (its caches kept)."""

    def __init__(self, start_store, start_folder):
        self.start = Path(start_store).resolve()
        self.start_folder = Path(start_folder).resolve() if start_folder else None
        self._objs = {}
        self._lock = threading.Lock()

    def known(self):
        return layout.known(self.start, self.start_folder)

    def path_of(self, sid):
        if not sid or sid == "_":
            return self.start
        for s in self.known():
            if s["id"] == sid:
                return Path(s["path"])
        raise LookupError("this store is not known here (it is not in ~/.chur/stores.yaml any more?)")

    def get(self, sid=None):
        p = self.path_of(sid)
        with self._lock:
            st = self._objs.get(str(p))
            if st is None:
                st = Store(p).ensure()
                self._objs[str(p)] = st
            return st


class KhorsDispatch:
    """/khors/<store id>/… -> a small Flask app holding khors's Blueprint rooted at that store (khors's root is
    fixed when its Blueprint is made, so each store gets its own, made on first use, behind the same netguard)."""

    def __init__(self, app_wsgi, stores):
        self.app_wsgi = app_wsgi
        self.stores = stores
        self.apps = {}
        self.lock = threading.Lock()

    def _app_for(self, sid):
        with self.lock:
            if sid in self.apps:
                return self.apps[sid]
        st = self.stores.get(sid)
        from khors.web import TEXT_EXT
        from khors.web import blueprint as khors_blueprint

        def writable(p):
            p = Path(p).resolve()
            if p.suffix.lower() not in TEXT_EXT:
                return False
            if p == st.template_path.resolve():
                return True
            try:
                p.relative_to(st.projects_dir.resolve())
                return True
            except ValueError:
                return False

        sub = Flask(f"chur-khors-{sid}", static_folder=None)
        guard().install(sub)
        sub.config["NETGUARD_BIND"] = self.bind
        sub.register_blueprint(khors_blueprint(root=st.root, writable=writable, url_prefix=f"/khors/{sid}"))
        with self.lock:
            self.apps[sid] = sub
        return sub

    bind = "127.0.0.1"

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path.startswith("/khors/"):
            sid = path.split("/")[2]
            try:
                sub = self._app_for(sid)
            except (LookupError, ImportError):
                start_response("404 Not Found", [("Content-Type", "text/plain")])
                return [b"no such store"]
            return sub.wsgi_app(environ, start_response)
        return self.app_wsgi(environ, start_response)


def create_app(store_root=None, start_folder=None):
    """store_root: the store to start on (default: the one of start_folder, else of the current folder)."""
    start_folder = Path(start_folder or os.getcwd()).resolve()
    start = Path(store_root).resolve() if store_root else layout.resolve(start_folder)
    Store(start).ensure()
    layout.register(start)
    stores = Stores(start, start_folder)
    app = Flask(__name__, static_folder=None)
    app.config["CHUR_STORES"] = stores
    app.config["CHUR_STORE"] = stores.get()
    guard().install(app)
    khors = _has_khors()
    if khors:
        app.wsgi_app = KhorsDispatch(app.wsgi_app, stores)

    def cur():
        sid = request.headers.get("X-Chur-Store") or request.args.get("s") or request.form.get("s") or ""
        return stores.get(sid)

    @app.errorhandler(Exception)
    def _err(e):
        code = getattr(e, "code", None)
        if isinstance(code, int) and 300 <= code < 500 and not isinstance(e, (ValueError, OSError)):
            return jsonify({"error": getattr(e, "description", str(e))}), code
        status = (404 if isinstance(e, (FileNotFoundError, LookupError)) else 409 if isinstance(e, FileExistsError)
                  else 400 if isinstance(e, ValueError) else 500)
        return jsonify({"error": str(e) if status != 500 else f"{type(e).__name__}: {e}"}), status

    @app.get("/")
    def page():
        return send_from_directory(UI_DIR, "index.html")

    @app.get("/ui/<path:p>")
    def ui(p):
        return send_from_directory(UI_DIR, p)

    def body():
        d = request.get_json(silent=True)
        if not isinstance(d, dict):
            raise ValueError("a JSON object is expected")
        return d

    @app.get("/api/state")
    def state():
        store = cur()
        cfg = store.config()
        found = sorted({s for p in store.projects() for s in p["sections"]} - set(cfg["sections"]))
        try:
            import yasna  # noqa: F401
            has_yasna = True
        except ImportError:
            has_yasna = False
        sid = layout.store_id(store.root)
        return jsonify({"store": str(store.root), "store_id": sid, "folder": str(layout.folder_of(store.root)),
                        "projects_dir": str(store.projects_dir), "stores": stores.known(),
                        "start_folder": str(stores.start_folder), "registry": str(layout.registry_path()),
                        "mandatory": cfg["mandatory"], "custom": cfg["custom"],
                        "sections": cfg["sections"] + found, "statuses": cfg["statuses"],
                        "list_fields": cfg["list_fields"], "search_roots": cfg["search_roots"],
                        "khors": khors, "khors_base": f"/khors/{sid}", "yasna": has_yasna,
                        "config": CONFIG, "template": TEMPLATE, "local": _local(request.remote_addr)})

    @app.get("/api/projects")
    def projects():
        return jsonify({"projects": cur().projects()})

    @app.post("/api/projects")
    def create():
        fields = body().get("fields") or {}
        if not isinstance(fields, dict):
            raise ValueError("fields: an object")
        return jsonify(cur().create(fields))

    @app.get("/api/dictionaries")
    def dictionaries():
        return jsonify(cur().dictionaries())

    @app.post("/api/search")
    def search():
        d = body()
        return jsonify({"results": cur().search(str(d.get("query") or ""), str(d.get("kind") or "all"),
                                                str(d.get("name") or ""))})

    @app.get("/api/files")
    def files():
        return jsonify({"files": cur().files(request.args.get("project"))})

    @app.post("/api/files/upload")
    def upload():
        store = cur()
        pid = request.form.get("project")
        sub = request.form.get("dir") or ""
        saved = [store.upload(pid, sub, f.filename, f.stream) for f in request.files.getlist("files")]
        if not saved:
            raise ValueError("no file was sent")
        return jsonify({"saved": saved})

    @app.get("/api/files/raw")
    def raw():
        p = cur().file_path(request.args.get("project"), request.args.get("path"))
        return send_file(p, as_attachment=request.args.get("download") == "1", download_name=p.name)

    @app.post("/api/open")
    def open_os():
        if not _local(request.remote_addr):
            return jsonify({"error": "opens a program on the computer chur runs on: only from that computer"}), 403
        d = body()
        store = cur()
        target = store.file_path(d.get("project"), d["path"]) if d.get("path") else store.project_dir(d.get("project"))
        open_in_os(target)
        return jsonify({"opened": str(target)})

    @app.get("/api/store-file")
    def store_file_get():
        p = cur().store_file(request.args.get("name"))
        return jsonify({"name": p.name, "path": str(p), "text": p.read_text(encoding="utf-8") if p.is_file() else ""})

    @app.post("/api/store-file")
    def store_file_set():
        d = body()
        p = cur().store_file(d.get("name"))
        text = d.get("text")
        if not isinstance(text, str):
            raise ValueError("text: a string")
        p.write_text(text, encoding="utf-8")
        return jsonify({"saved": p.name})

    @app.get("/api/profiles")
    def profiles():
        return jsonify({"profiles": cur().profiles()})

    @app.post("/api/profiles")
    def profile_save():
        d = body()
        return jsonify({"name": str(d.get("name")).strip(), "profile": cur().save_profile(d.get("name"), d.get("profile"))})

    @app.post("/api/profiles/delete")
    def profile_delete():
        cur().delete_profile(str(body().get("name") or ""))
        return jsonify({"deleted": True})

    @app.post("/api/sources/yasna")
    def src_yasna():
        return jsonify(sources.yasna(str(body().get("query") or "")))

    @app.post("/api/sources/tools")
    def src_tools():
        store = cur()
        roots = list(store.config()["search_roots"])
        folder = layout.folder_of(store.root)
        if folder != store.root and folder.resolve() != Path.home().resolve():
            roots.insert(0, str(folder))                     # the store's own project folder is always looked at
        return jsonify(sources.tools(str(body().get("query") or ""), roots))

    return app


def serve(store_root=None, bind=None, port=DEFAULT_PORT, start_folder=None):
    g = guard()
    host = g.bind(bind)
    app = create_app(store_root, start_folder)
    app.config["NETGUARD_BIND"] = host
    if isinstance(app.wsgi_app, KhorsDispatch):
        app.wsgi_app.bind = host
    from waitress import serve as waitress_serve
    print(f"chur ui: http://{host}:{port}/  (store: {app.config['CHUR_STORE'].root})", flush=True)
    g.startup_note(host, port)
    waitress_serve(app, host=host, port=port, threads=8)
