"""chur's store: a folder of project folders, each with its project.md — the files are the only truth.

    <store>/
      chur.config        KEY: value lines (the fields, the sections, the suggested statuses, where to look)
      template.md        a new project's project.md is a copy of it
      projects/
        my-project/            the folder's name comes from NAME (a number is added when it is taken)
          project.md     ## MAIN (the fields as "- KEY: value"; plain "KEY: value" is read too), ## PLAN, ## LOG, …
          …              anything else: logs, contexts, documents

No database: every call reads the files again, a file whose (mtime, size) did not change is taken
from a cache in memory.
"""
from __future__ import annotations

import datetime
import os
import re
import shutil
import threading
from collections import Counter
from pathlib import Path

import yaml

CONFIG = "chur.config"
TEMPLATE = "template.md"
PROFILES = "profiles.yaml"
PROJECTS = "projects"
PROJECT_FILE = "project.md"
MAIN = "MAIN"

MAX_TEXT = 2 * 1024 * 1024          # bigger files are not searched
MAX_HITS = 20                       # lines shown per project

DEFAULT_CONFIG = """\
# chur.config - KEY: value lines; a list is separated by commas. A line starting with # is a comment.

# The fields every project has (they stand in the MAIN section of project.md).
MANDATORY: NAME, DATE, DEADLINE, STATUS, ASSIGNEE, KEYWORDS

# Your own fields - not mandatory. A new one appears as a column; add it to template.md too.
CUSTOM: CLIENT, VERSION, EPIC

# The sections of a new project's template. MAIN holds the fields.
SECTIONS: MAIN, PLAN, LOG

# Fields whose value is a list separated by commas: each item is a value of its own in the dictionaries.
LIST_FIELDS: KEYWORDS

# Suggested values of STATUS (any value is accepted).
STATUSES: new, active, waiting, done, dropped

# Where the other tools' folders are looked for (1bcoder's /proj and /note, alkonost's plans, specs,
# glossaries, ontologies - the .1bcoder folders up to three levels down). Separate folders by ;
# e.g.  SEARCH_ROOTS: C:\\Projects; D:\\Work
SEARCH_ROOTS:
"""

# a field: "- KEY: value" (a list item, so a markdown preview shows one field per line) or "KEY: value"
_KEY_LINE = re.compile(r"^(?P<pre>\s*(?:[-*+]\s+)?)(?P<key>[A-Za-z][A-Za-z0-9_ ]{0,40}?)\s*:\s?(?P<val>.*)$")
FIELD_PREFIX = "- "
_SECTION = re.compile(r"^##\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


# ---------------------------------------------------------------------------- config / template

def _split(v, sep=","):
    return [x.strip() for x in (v or "").split(sep) if x.strip()]


def parse_config(text):
    raw = {}
    for line in (text or "").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _KEY_LINE.match(line)
        if m:
            raw[m.group("key").strip().upper()] = m.group("val").strip()
    mandatory = [k.upper() for k in _split(raw.get("MANDATORY"))] or ["NAME", "DATE", "DEADLINE", "STATUS",
                                                                       "ASSIGNEE", "KEYWORDS"]
    if "NAME" not in mandatory:
        mandatory.insert(0, "NAME")
    custom = [k.upper() for k in _split(raw.get("CUSTOM")) if k.upper() not in mandatory]
    sections = [s.upper() for s in _split(raw.get("SECTIONS"))] or [MAIN, "PLAN", "LOG"]
    if MAIN not in sections:
        sections.insert(0, MAIN)
    return {
        "mandatory": mandatory,
        "custom": custom,
        "sections": sections,
        "list_fields": [k.upper() for k in _split(raw.get("LIST_FIELDS", "KEYWORDS"))],
        "statuses": _split(raw.get("STATUSES")),
        "search_roots": _split(raw.get("SEARCH_ROOTS"), ";"),
    }


def make_template(cfg):
    out = []
    for s in cfg["sections"]:
        out.append(f"## {s}")
        if s == MAIN:
            out += [f"{FIELD_PREFIX}{k}:" for k in cfg["mandatory"]]
            if cfg["custom"]:
                out.append("")
                out += [f"{FIELD_PREFIX}{k}:" for k in cfg["custom"]]
        elif s == "PLAN":
            out.append("- [ ] ")
        out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------------------- a project file

def sections_of(text):
    """[(NAME, first line number (1-based) of its text, [lines])]; the text before the first ## is MAIN."""
    out = [[MAIN, 1, []]]
    fence = False
    for i, line in enumerate((text or "").splitlines(), 1):
        if _FENCE.match(line):
            fence = not fence
        m = None if fence else _SECTION.match(line)
        if m:
            out.append([m.group(1).strip().upper(), i + 1, []])
        else:
            out[-1][2].append(line)
    if out[0][0] == MAIN and not any(l.strip() for l in out[0][2]) and len(out) > 1:
        out = out[1:]
    return [(n, start, lines) for n, start, lines in out]


def fields_of(text, known=()):
    """The KEY: value lines of the MAIN section (a key in `known`, or written in capitals)."""
    known = {k.upper() for k in known}
    fields = {}
    for name, _start, lines in sections_of(text):
        if name != MAIN:
            continue
        for line in lines:
            m = _KEY_LINE.match(line)
            if not m:
                continue
            key = m.group("key").strip()
            if key.upper() in known or key == key.upper():
                fields.setdefault(key.upper(), m.group("val").strip())
    return fields


def set_fields(text, values):
    """project.md's text with these fields' values written into MAIN (a missing key is added after the last
    field line of MAIN, or at the top)."""
    lines = (text or "").splitlines()
    todo = {k.upper(): str(v).replace("\n", " ").strip() for k, v in values.items()}
    main_end, last_field, fence, in_main = len(lines), -1, False, True
    prefix = FIELD_PREFIX                       # a new field is written as the file's fields are
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fence = not fence
        if not fence and _SECTION.match(line):
            name = _SECTION.match(line).group(1).strip().upper()
            if name == MAIN:
                in_main = True
                last_field = max(last_field, i)
                continue
            if in_main:
                main_end = i if main_end == len(lines) else main_end
            in_main = False
            continue
        if in_main and not fence:
            m = _KEY_LINE.match(line)
            if m and m.group("key").strip().upper() in todo:
                key = m.group("key").strip().upper()
                lines[i] = f"{m.group('pre')}{m.group('key').strip()}: {todo.pop(key)}".rstrip()
                last_field, prefix = i, m.group("pre")
            elif m and m.group("key").strip() == m.group("key").strip().upper():
                last_field, prefix = i, m.group("pre")
    if todo:
        at = last_field + 1 if last_field >= 0 else 0
        lines[at:at] = [f"{prefix}{k}: {v}".rstrip() for k, v in todo.items()]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------- the query

def terms_of(query):
    """'a "b c" d' -> ['a', 'b c', 'd'] (lower case)."""
    out = [p.lower() for p in re.findall(r'"([^"]+)"', query or "") if p.strip()]
    rest = re.sub(r'"[^"]*"', " ", query or "")
    out += [w.lower() for w in rest.split() if w.strip()]
    return out


def _has_all(text_lower, terms):
    return all(t in text_lower for t in terms)


def _hit_lines(lines, terms, first_no=1, limit=MAX_HITS):
    out = []
    for i, line in enumerate(lines):
        low = line.lower()
        if any(t in low for t in terms):
            out.append({"line": first_no + i, "text": line.strip()[:400]})
            if len(out) >= limit:
                break
    return out


def hidden(rel):
    return any(p.startswith(".") and p not in (".", "..") for p in Path(rel).parts)


def slug(name):
    s = re.sub(r"[^\w]+", "-", (name or "").strip().lower()).strip("-_")
    return s[:60].strip("-_") or "project"


def read_text(p):
    """A file's text, or None for a binary / too big one."""
    try:
        if p.stat().st_size > MAX_TEXT:
            return None
        data = p.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------- the store

class Store:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self._cache = {}
        self._texts = {}
        self._lock = threading.Lock()

    # files of the store
    @property
    def config_path(self):
        return self.root / CONFIG

    @property
    def template_path(self):
        return self.root / TEMPLATE

    @property
    def projects_dir(self):
        return self.root / PROJECTS

    def ensure(self):
        """Make the store's files the first time (never overwrites)."""
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        if not self.config_path.exists():
            self.config_path.write_text(DEFAULT_CONFIG, encoding="utf-8")
        if not self.template_path.exists():
            self.template_path.write_text(make_template(self.config()), encoding="utf-8")
        return self

    def config(self):
        try:
            return parse_config(self.config_path.read_text(encoding="utf-8"))
        except OSError:
            return parse_config(DEFAULT_CONFIG)

    def columns(self, cfg=None):
        cfg = cfg or self.config()
        return cfg["mandatory"] + cfg["custom"]

    # projects
    def project_dir(self, pid):
        pid = str(pid or "")
        if not pid or "/" in pid or "\\" in pid or pid.startswith(".") or pid in ("..",):
            raise ValueError("no such project")
        d = self.projects_dir / pid
        if not (d / PROJECT_FILE).is_file():
            raise FileNotFoundError(f"no project '{pid}'")
        return d

    def _read_project(self, d, cfg):
        f = d / PROJECT_FILE
        st = f.stat()
        key = (st.st_mtime_ns, st.st_size, tuple(cfg["mandatory"]), tuple(cfg["custom"]))
        with self._lock:
            hit = self._cache.get(d.name)
            if hit and hit[0] == key:
                return hit[1]
        text = read_text(f) or ""
        fields = fields_of(text, self.columns(cfg))
        p = {
            "id": d.name,
            "path": f"{PROJECTS}/{d.name}/{PROJECT_FILE}",
            "fields": fields,
            "missing": [k for k in cfg["mandatory"] if not fields.get(k)],
            "sections": [s for s, _a, _l in sections_of(text)],
            "modified": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
        }
        with self._lock:
            self._cache[d.name] = (key, p)
        return p

    def projects(self):
        cfg = self.config()
        out = []
        if not self.projects_dir.is_dir():
            return out
        for d in sorted(self.projects_dir.iterdir(), key=lambda x: x.name, reverse=True):
            if d.is_dir() and not d.name.startswith(".") and (d / PROJECT_FILE).is_file():
                try:
                    out.append(self._read_project(d, cfg))
                except OSError:
                    continue
        alive = {p["id"] for p in out}
        with self._lock:
            for k in [k for k in self._cache if k not in alive]:
                del self._cache[k]
        return out

    def create(self, values):
        values = {str(k).upper(): v for k, v in (values or {}).items() if v is not None}
        name = str(values.get("NAME") or "").strip()
        if not name:
            raise ValueError("NAME is needed")
        self.ensure()
        today = datetime.date.today().isoformat()
        values.setdefault("DATE", today)
        if not str(values.get("DATE") or "").strip():
            values["DATE"] = today
        base = slug(name)
        d, n = self.projects_dir / base, 2
        while d.exists():
            d, n = self.projects_dir / f"{base}-{n}", n + 1
        d.mkdir(parents=True)
        tpl = self.template_path.read_text(encoding="utf-8") if self.template_path.is_file() else \
            make_template(self.config())
        clean = {k: v for k, v in values.items() if str(v).strip() or k in ("NAME", "DATE")}
        (d / PROJECT_FILE).write_text(set_fields(tpl, clean), encoding="utf-8")
        return self._read_project(d, self.config())

    # the files of a project
    def files(self, pid):
        d = self.project_dir(pid)
        out = []
        for p in sorted(d.rglob("*")):
            rel = p.relative_to(d).as_posix()
            if p.is_file() and not hidden(rel):
                st = p.stat()
                out.append({"path": rel, "size": st.st_size,
                            "modified": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")})
        return out

    def file_path(self, pid, rel, must_exist=True):
        d = self.project_dir(pid).resolve()
        rel = str(rel or "").replace("\\", "/")
        if rel.startswith("/"):
            raise ValueError("a path inside the project folder, not from the disk's root")
        rel = rel.strip("/")
        parts = [x for x in rel.split("/") if x not in ("", ".")]
        if not parts or any(x == ".." or x.startswith(".") for x in parts) or ":" in parts[0]:
            raise ValueError("a path inside the project folder, no '..' and no dot names")
        p = d.joinpath(*parts)
        try:
            p.resolve().relative_to(d)
        except ValueError:
            raise ValueError("outside the project folder") from None
        if must_exist and not p.is_file():
            raise FileNotFoundError(rel)
        return p

    def _text(self, p):
        try:
            st = p.stat()
        except OSError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        with self._lock:
            hit = self._texts.get(str(p))
        if hit and hit[0] == key:
            return hit[1]
        t = read_text(p)
        with self._lock:
            self._texts[str(p)] = (key, t)
        return t

    # search
    def search(self, query, kind="all", name=""):
        """kind: all (every text file of the project folder) | section (that ## section of project.md) |
        field (that field's value). Every term must be found (in the project, or in the field); the lines
        holding any of them are shown."""
        terms = terms_of(query)
        if not terms:
            return []
        name = (name or "").strip().upper()
        if kind not in ("all", "section", "field"):
            raise ValueError("kind: all, section or field")
        if kind != "all" and not name:
            raise ValueError("name the section or the field")
        out = []
        for p in self.projects():
            d = self.projects_dir / p["id"]
            hits = []
            if kind == "field":
                v = str(p["fields"].get(name, ""))
                if v and _has_all(v.lower(), terms):
                    text = self._text(d / PROJECT_FILE) or ""
                    for i, line in enumerate(text.splitlines(), 1):
                        m = _KEY_LINE.match(line)
                        if m and m.group("key").strip().upper() == name:
                            hits.append({"file": PROJECT_FILE, "line": i, "text": line.strip()})
                            break
            elif kind == "section":
                text = self._text(d / PROJECT_FILE) or ""
                for sname, start, lines in sections_of(text):
                    if sname == name and _has_all("\n".join(lines).lower(), terms):
                        hits += [dict(h, file=PROJECT_FILE) for h in _hit_lines(lines, terms, start)]
            else:
                found, texts = set(), []
                for f in [d / PROJECT_FILE] + sorted(x for x in d.rglob("*") if x.name != PROJECT_FILE
                                                       or x.parent != d):
                    rel = f.relative_to(d).as_posix()
                    if not f.is_file() or hidden(rel):
                        continue
                    t = self._text(f)
                    if t is None:
                        continue
                    low = t.lower()
                    here = [x for x in terms if x in low]
                    if here:
                        found.update(here)
                        texts.append((rel, t))
                if len(found) == len(terms):
                    for rel, t in texts:
                        hits += [dict(h, file=rel) for h in _hit_lines(t.splitlines(), terms)]
                        if len(hits) >= MAX_HITS:
                            break
            if hits:
                out.append({"project": p, "hits": hits[:MAX_HITS]})
        return out

    # dictionaries
    def dictionaries(self):
        """{field: [[value, count], …]} over every project; a list field gives each item."""
        cfg = self.config()
        lists = set(cfg["list_fields"])
        counts = {k: Counter() for k in self.columns(cfg)}
        for p in self.projects():
            for k, v in p["fields"].items():
                c = counts.setdefault(k, Counter())
                vals = _split(v) if k in lists else [v.strip()]
                for x in vals:
                    if x:
                        c[x] += 1
        return {k: sorted(c.items(), key=lambda kv: (-kv[1], kv[0].lower())) for k, c in counts.items()}

    # profiles: a named view of the table (the column filters and the sorting), kept beside chur.config
    @property
    def profiles_path(self):
        return self.root / PROFILES

    def profiles(self):
        try:
            data = yaml.safe_load(self.profiles_path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            return {}
        return data if isinstance(data, dict) else {}

    def save_profile(self, name, profile):
        name = str(name or "").strip()
        if not name or len(name) > 80:
            raise ValueError("a profile needs a name (up to 80 characters)")
        if not isinstance(profile, dict):
            raise ValueError("profile: an object")
        filters = profile.get("filters") or {}
        if not isinstance(filters, dict):
            raise ValueError("filters: an object")
        sort = profile.get("sort") or {}
        col = sort.get("col") if isinstance(sort, dict) else None
        clean = {
            "filters": {str(k).upper() if k != "_mod" else k: str(v) for k, v in filters.items()
                        if str(v).strip()},
            "sort": {"col": str(col) if col else None,
                     "dir": -1 if isinstance(sort, dict) and sort.get("dir") == -1 else 1},
        }
        data = self.profiles()
        data[name] = clean
        self._write_profiles(data)
        return clean

    def delete_profile(self, name):
        data = self.profiles()
        if name not in data:
            raise FileNotFoundError(f"no profile '{name}'")
        del data[name]
        self._write_profiles(data)

    def _write_profiles(self, data):
        tmp = self.profiles_path.with_suffix(".tmp")
        tmp.write_text("# chur profiles: a named view of the table - the column filters and the sorting\n"
                       + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False),
                       encoding="utf-8")
        os.replace(tmp, self.profiles_path)

    # store files edited from Settings
    def store_file(self, name):
        if name not in (CONFIG, TEMPLATE):
            raise ValueError(f"only {CONFIG} or {TEMPLATE}")
        return self.root / name

    def upload(self, pid, subdir, filename, stream):
        name = os.path.basename(str(filename or "").replace("\\", "/"))
        if not name or name.startswith("."):
            raise ValueError("a file name without a leading dot")
        rel = f"{subdir.strip('/')}/{name}" if subdir and subdir.strip("/") else name
        p = self.file_path(pid, rel, must_exist=False)
        if p.exists():
            raise FileExistsError(f"{rel} already exists")
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "xb") as f:
            shutil.copyfileobj(stream, f)
        return rel
