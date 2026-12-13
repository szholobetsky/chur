"""Search outside chur's own files: yasna (every agent's sessions), the .1bcoder folders (1bcoder's /proj and
/note, alkonost's plans, specs, tasks, glossaries, ontologies), vyrii's chats and documents.

Read only; nothing is written into another tool's folder.
"""
from __future__ import annotations

import os
import sqlite3
import subprocess
import time
from pathlib import Path

from .store import _has_all, _hit_lines, read_text, terms_of

# subfolder of .1bcoder -> what it is
KINDS = {
    "projects": "1bcoder /proj",
    "note": "1bcoder /note",
    "planMD": "alkonost plan",
    "spec": "alkonost spec",
    "tasks": "alkonost tasks",
    "glossary": "glossary",
    "agreement": "ontology / contract",
}
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "env", "site-packages", "dist", "build"}
MAX_RESULTS = 200
TIME_BUDGET = 20.0


def _home():
    return Path(os.environ.get("CHUR_USER_HOME") or Path.home())


# ---------------------------------------------------------------------------- yasna

def yasna(query, limit=30):
    """{available, results: [{agent, date, project, project_path, title, source, resume, snippets}], error?} —
    what `yasna find` prints: the folder to start in, the command that resumes the session, the session's file. Every word must be in
    the session (yasna itself matches one phrase: the longest word is asked, the rest checked here)."""
    terms = terms_of(query)
    if not terms:
        return {"available": True, "results": []}
    try:
        from yasna.searcher import find
    except ImportError:
        return _yasna_cli(query, limit)
    first = max(terms, key=len)
    try:
        found = find(first, limit=500, scope="global")
    except Exception as e:                                   # its index half written, …
        return {"available": True, "results": [], "error": f"{type(e).__name__}: {e}"}
    out = []
    for r in found:
        if len(terms) > 1:
            t = read_text(Path(r.get("path", ""))) or ""
            if not _has_all(t.lower(), terms):
                continue
        out.append({k: r.get(k, "") for k in ("agent", "date", "project", "project_path", "title", "source")}
                   | {"resume": r.get("resume") or r.get("resume_cmd") or "",      # yasna's meta key is "resume"
                      "snippets": r.get("snippets") or []})
        if len(out) >= limit:
            break
    return {"available": True, "results": out}


def _yasna_cli(query, limit):
    try:
        r = subprocess.run(["yasna", "find", query, "-g", "-n", str(limit)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
    except FileNotFoundError:
        return {"available": False, "results": [], "error": "yasna is not installed (pip install yasna)"}
    except subprocess.TimeoutExpired:
        return {"available": True, "results": [], "error": "yasna took longer than 60 s"}
    return {"available": True, "results": [], "text": (r.stdout or r.stderr or "").strip()}


# ---------------------------------------------------------------------------- .1bcoder folders

def bcoder_dirs(roots, depth=3):
    """~/.1bcoder and every .1bcoder folder under the roots (the root itself and up to `depth` levels down)."""
    seen, out = set(), []

    def add(p):
        k = os.path.normcase(str(p.resolve()))
        if k not in seen and p.is_dir():
            seen.add(k)
            out.append(p)

    add(_home() / ".1bcoder")
    for root in roots or []:
        root = Path(os.path.expandvars(os.path.expanduser(root)))
        if not root.is_dir():
            continue
        level = [root]
        for _ in range(depth + 1):
            nxt = []
            for d in level:
                if (d / ".1bcoder").is_dir():
                    add(d / ".1bcoder")
                try:
                    kids = [k for k in d.iterdir() if k.is_dir() and not k.name.startswith(".")
                            and k.name not in SKIP_DIRS]
                except OSError:
                    continue
                nxt += kids
            level = nxt
    return out


def _walk_files(folder):
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS]
        for f in filenames:
            if not f.startswith((".", "_")):
                yield Path(dirpath) / f


def tools(query, roots):
    """{results: [{source, kind, where, path, hits}], folders: [...], truncated}."""
    terms = terms_of(query)
    t0 = time.monotonic()
    results, truncated = [], False
    dirs = bcoder_dirs(roots)
    for bc in dirs:
        for sub, kind in KINDS.items():
            folder = bc / sub
            if not folder.is_dir():
                continue
            for f in _walk_files(folder):
                if time.monotonic() - t0 > TIME_BUDGET or len(results) >= MAX_RESULTS:
                    truncated = True
                    break
                t = read_text(f)
                if t is None or not _has_all(t.lower(), terms):
                    continue
                results.append({"source": kind, "where": str(bc.parent), "path": str(f),
                                "hits": _hit_lines(t.splitlines(), terms, limit=3)})
    results += vyrii(terms, t0)
    return {"results": results, "folders": [str(d) for d in dirs], "truncated": truncated,
            "roots_set": bool(roots)}


# ---------------------------------------------------------------------------- vyrii

def vyrii(terms, t0=None):
    t0 = t0 or time.monotonic()
    home = _home() / ".vyrii"
    out = []
    db = home / "history.db"
    if terms and db.is_file():
        try:
            con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
            try:
                first = max(terms, key=len)
                rows = con.execute(
                    "SELECT c.id, c.title, m.content FROM messages m JOIN chats c ON c.id = m.chat_id "
                    "WHERE lower(m.content) LIKE ? OR lower(c.title) LIKE ? ORDER BY m.id DESC LIMIT 2000",
                    (f"%{first}%", f"%{first}%")).fetchall()
            finally:
                con.close()
            chats = {}
            for cid, title, content in rows:
                chats.setdefault(cid, [title or "", []])[1].append(content or "")
            for cid, (title, contents) in chats.items():
                whole = (title + "\n" + "\n".join(contents)).lower()
                if not _has_all(whole, terms):
                    continue
                hits = []
                for c in contents:
                    hits += _hit_lines(c.splitlines(), terms, limit=3 - len(hits))
                    if len(hits) >= 3:
                        break
                out.append({"source": "vyrii chat", "where": f"chat {cid}: {title}", "path": str(db), "hits": hits})
        except sqlite3.Error as e:
            out.append({"source": "vyrii chat", "where": "history.db", "path": str(db),
                        "hits": [{"line": 0, "text": f"not read: {e}"}]})
    docs = home / "documents"
    if terms and docs.is_dir():
        for f in _walk_files(docs):
            if time.monotonic() - t0 > TIME_BUDGET:
                break
            t = read_text(f)
            if t is not None and _has_all(t.lower(), terms):
                out.append({"source": "vyrii document", "where": str(docs), "path": str(f),
                            "hits": _hit_lines(t.splitlines(), terms, limit=3)})
    return out
