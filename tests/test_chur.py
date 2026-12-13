import base64
import io
import json

import pytest

from chur import sources
from chur.store import Store, fields_of, parse_config, sections_of, set_fields, terms_of


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CHUR_HOME", str(tmp_path / "home" / ".chur"))
    monkeypatch.setenv("CHUR_USER_HOME", str(tmp_path / "home"))
    return tmp_path


@pytest.fixture
def store(env):
    return Store(env / "store").ensure()


def test_ensure_makes_files_and_never_overwrites(store):
    assert (store.root / "chur.config").is_file() and (store.root / "template.md").is_file()
    (store.root / "chur.config").write_text("CUSTOM: X\n", encoding="utf-8")
    store.ensure()
    assert (store.root / "chur.config").read_text(encoding="utf-8") == "CUSTOM: X\n"


def test_config_and_template(store):
    cfg = store.config()
    assert cfg["mandatory"][:2] == ["NAME", "DATE"] and "CLIENT" in cfg["custom"]
    tpl = (store.root / "template.md").read_text(encoding="utf-8")
    assert tpl.startswith("## MAIN\n- NAME:") and "## PLAN" in tpl and "- CLIENT:" in tpl
    assert parse_config("SEARCH_ROOTS: C:\\a; D:\\b\n")["search_roots"] == ["C:\\a", "D:\\b"]


def test_sections_and_fields_ignore_code_fences():
    text = "## MAIN\nNAME: x\nNote: free text\n\n## LOG\n```\n## not a section\nSTATUS: no\n```\n"
    assert [s for s, _a, _l in sections_of(text)] == ["MAIN", "LOG"]
    assert fields_of(text, ["NAME"]) == {"NAME": "x"}          # "Note" is not in capitals, not known


def test_fields_as_list_items_and_plain():
    text = "## MAIN\n- NAME: a\nSTATUS: done\n* CLIENT: CTV\n- [ ] not a field\n- note: lower case, free text\n"
    assert fields_of(text) == {"NAME": "a", "STATUS": "done", "CLIENT": "CTV"}


def test_set_fields_keeps_each_form():
    out = set_fields("## MAIN\n- NAME:\n- STATUS: new\n\n## PLAN\n", {"NAME": "x", "CLIENT": "CTV"})
    assert "- NAME: x" in out and "- CLIENT: CTV" in out
    out = set_fields("## MAIN\nNAME:\nSTATUS: new\n", {"NAME": "x", "CLIENT": "CTV"})
    assert "\nNAME: x" in out and "\nCLIENT: CTV" in out and "- " not in out


def test_set_fields_replaces_and_adds():
    out = set_fields("## MAIN\nNAME:\nSTATUS: new\n\n## PLAN\n- [ ] a\n", {"name": "Talk", "CLIENT": "CTV"})
    assert "NAME: Talk" in out and "CLIENT: CTV" in out and out.index("CLIENT") < out.index("## PLAN")


def test_create_list_and_missing(store):
    p = store.create({"NAME": "Prepare the talk", "KEYWORDS": "talk, small models", "CLIENT": "CTV"})
    assert p["id"] == "prepare-the-talk" and p["fields"]["DATE"]
    assert "DEADLINE" in p["missing"] and "NAME" not in p["missing"]
    p2 = store.create({"NAME": "Prepare the talk"})
    assert p2["id"] == "prepare-the-talk-2"
    assert {x["id"] for x in store.projects()} == {p["id"], p2["id"]}
    with pytest.raises(ValueError):
        store.create({"NAME": " "})


def test_ukrainian_name_keeps_letters(store):
    assert "підготовка" in store.create({"NAME": "Підготовка до конференції"})["id"]


def test_file_change_is_read_again(store):
    p = store.create({"NAME": "a"})
    f = store.projects_dir / p["id"] / "project.md"
    f.write_text(f.read_text(encoding="utf-8").replace("STATUS:", "STATUS: done") + "\n", encoding="utf-8")
    assert store.projects()[0]["fields"]["STATUS"] == "done"


def test_search_kinds(store):
    p = store.create({"NAME": "Gateway timeout", "CLIENT": "Globosat"})
    d = store.projects_dir / p["id"]
    f = d / "project.md"
    f.write_text(f.read_text(encoding="utf-8").replace("## LOG", "## LOG\n- nginx upstream 30 s"), encoding="utf-8")
    (d / "logs").mkdir()
    (d / "logs" / "run.txt").write_text("the upstream answered late\n", encoding="utf-8")
    (d / ".hidden.txt").write_text("upstream secret\n", encoding="utf-8")
    store.create({"NAME": "Other"})
    r = store.search("upstream nginx")
    assert len(r) == 1 and {h["file"] for h in r[0]["hits"]} == {"project.md", "logs/run.txt"}
    assert store.search("upstream", "section", "LOG")[0]["hits"][0]["text"] == "- nginx upstream 30 s"
    assert store.search("upstream", "section", "PLAN") == []
    assert store.search("globo", "field", "CLIENT")[0]["hits"][0]["text"] == "- CLIENT: Globosat"
    assert store.search('"answered late"')[0]["hits"][0]["file"] == "logs/run.txt"
    assert store.search("upstream nothinglikethis") == []


def test_terms():
    assert terms_of('a "B c" d') == ["b c", "a", "d"]


def test_dictionaries_split_list_fields(store):
    store.create({"NAME": "a", "KEYWORDS": "talk, harness", "CLIENT": "CTV"})
    store.create({"NAME": "b", "KEYWORDS": "talk", "CLIENT": "CTV"})
    d = store.dictionaries()
    assert d["KEYWORDS"][0] == ("talk", 2) and ("harness", 1) in d["KEYWORDS"]
    assert d["CLIENT"] == [("CTV", 2)] and d["DEADLINE"] == []


def test_paths_stay_inside(store):
    p = store.create({"NAME": "a"})
    for bad in ("../x", ".git/config", "/etc/passwd", "C:/x"):
        with pytest.raises(ValueError):
            store.file_path(p["id"], bad, must_exist=False)
    with pytest.raises((ValueError, FileNotFoundError)):
        store.project_dir("..")
    assert store.upload(p["id"], "logs", "a.txt", io.BytesIO(b"hi")) == "logs/a.txt"
    with pytest.raises(FileExistsError):
        store.upload(p["id"], "logs", "a.txt", io.BytesIO(b"hi"))
    with pytest.raises(ValueError):
        store.upload(p["id"], "", ".env", io.BytesIO(b"x"))


def test_tools_search_reads_bcoder_and_vyrii(env):
    import sqlite3
    root = env / "work"
    (root / "proj1" / ".1bcoder" / "note").mkdir(parents=True)
    (root / "proj1" / ".1bcoder" / "note" / "gw.md").write_text("# gw\n- upstream timeout 30 s\n", encoding="utf-8")
    (root / "proj1" / ".1bcoder" / "spec").mkdir()
    (root / "proj1" / ".1bcoder" / "spec" / "s.md").write_text("nothing here\n", encoding="utf-8")
    vy = env / "home" / ".vyrii"
    vy.mkdir(parents=True)
    con = sqlite3.connect(vy / "history.db")
    con.execute("CREATE TABLE chats (id INTEGER PRIMARY KEY, title TEXT, created_at REAL)")
    con.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, chat_id INT, role TEXT, content TEXT, created_at REAL)")
    con.execute("INSERT INTO chats VALUES (1, 'ABC-123 gateway', 0)")
    con.execute("INSERT INTO messages VALUES (1, 1, 'user', 'why is the upstream timeout 30 s?', 0)")
    con.commit()
    con.close()
    r = sources.tools("upstream timeout", [str(root)])
    kinds = sorted(x["source"] for x in r["results"])
    assert kinds == ["1bcoder /note", "vyrii chat"]
    assert r["results"][1]["where"].startswith("chat 1: ABC-123")


# ---------------------------------------------------------------------------- the server

def _client(env, password=False):
    from chur.server import create_app, guard
    if password:
        guard().write({"auth": True, "auth_user": "u", "auth_pass": "p"})
    app = create_app(env / "store")
    return app.test_client()


def _auth():
    return {"Authorization": "Basic " + base64.b64encode(b"u:p").decode()}


@pytest.mark.parametrize("password", [False, True])
def test_server_flow(env, password):
    c = _client(env, password)
    h = _auth() if password else {}
    if password:
        assert c.get("/api/projects").status_code == 401
    assert c.get("/", headers=h).status_code == 200
    st = c.get("/api/state", headers=h).get_json()
    assert st["mandatory"][0] == "NAME"
    r = c.post("/api/projects", json={"fields": {"NAME": "Talk", "KEYWORDS": "talk, harness"}}, headers=h)
    pid = r.get_json()["id"]
    assert [p["id"] for p in c.get("/api/projects", headers=h).get_json()["projects"]] == [pid]
    assert c.get("/api/dictionaries", headers=h).get_json()["KEYWORDS"][0][0] in ("harness", "talk")
    hits = c.post("/api/search", json={"query": "harness", "kind": "field", "name": "KEYWORDS"}, headers=h).get_json()
    assert hits["results"][0]["project"]["id"] == pid
    up = c.post("/api/files/upload", data={"project": pid, "dir": "logs", "files": (io.BytesIO(b"x"), "a.log")},
                headers=h, content_type="multipart/form-data")
    assert up.get_json()["saved"] == ["logs/a.log"]
    assert {f["path"] for f in c.get(f"/api/files?project={pid}", headers=h).get_json()["files"]} == {"project.md", "logs/a.log"}
    assert c.get(f"/api/files/raw?project={pid}&path=../../chur.config", headers=h).status_code == 400
    cfg = c.get("/api/store-file?name=chur.config", headers=h).get_json()["text"]
    assert "MANDATORY" in cfg
    assert c.post("/api/store-file", json={"name": "../x", "text": ""}, headers=h).status_code == 400
    assert c.post("/api/store-file", json={"name": "chur.config", "text": cfg + "\nCUSTOM: TEAM\n"},
                  headers=h).status_code == 200
    assert "TEAM" in c.get("/api/state", headers=h).get_json()["custom"]


def test_open_refused_from_another_computer(env):
    c = _client(env)
    pid = c.post("/api/projects", json={"fields": {"NAME": "a"}}).get_json()["id"]
    r = c.post("/api/open", json={"project": pid}, environ_base={"REMOTE_ADDR": "192.168.1.20"})
    assert r.status_code == 403


def test_cross_site_post_refused(env):
    c = _client(env)
    r = c.post("/api/projects", json={"fields": {"NAME": "a"}}, headers={"Origin": "http://evil.example.com"})
    assert r.status_code == 403


def test_profiles_yaml(store):
    assert store.profiles() == {}
    store.save_profile("Активні", {"filters": {"status": "active", "CLIENT": " "}, "sort": {"col": "DEADLINE", "dir": -1}})
    store.save_profile("b", {"filters": {}, "sort": {}})
    text = store.profiles_path.read_text(encoding="utf-8")
    assert store.profiles_path.name == "profiles.yaml" and "Активні:" in text and "STATUS: active" in text
    p = store.profiles()
    assert list(p) == ["Активні", "b"]
    assert p["Активні"] == {"filters": {"STATUS": "active"}, "sort": {"col": "DEADLINE", "dir": -1}}
    store.save_profile("b", {"filters": {"_mod": "2026"}, "sort": {"col": "_mod", "dir": 1}})
    assert store.profiles()["b"]["filters"] == {"_mod": "2026"}
    store.delete_profile("b")
    assert list(store.profiles()) == ["Активні"]
    with pytest.raises(ValueError):
        store.save_profile(" ", {})
    with pytest.raises(FileNotFoundError):
        store.delete_profile("none")


def test_profiles_api(env):
    c = _client(env)
    assert c.get("/api/profiles").get_json() == {"profiles": {}}
    r = c.post("/api/profiles", json={"name": "x", "profile": {"filters": {"STATUS": "done"}, "sort": {"col": "NAME", "dir": 1}}})
    assert r.status_code == 200
    assert c.get("/api/profiles").get_json()["profiles"]["x"]["filters"] == {"STATUS": "done"}
    assert c.post("/api/profiles/delete", json={"name": "x"}).status_code == 200
    assert c.post("/api/profiles/delete", json={"name": "x"}).status_code == 404


# ---------------------------------------------------------------------------- stores in folders, the registry

def test_resolve_store_by_folder(env, monkeypatch):
    from chur import layout
    proj = env / "AnimalAlerts"
    proj.mkdir()
    assert layout.resolve(proj) == (proj / ".chur" / "animalalerts").resolve()
    home = env / "home"
    assert layout.resolve(home) == (home / ".chur" / "main").resolve()
    Store(proj / ".chur" / "other").ensure()
    assert layout.resolve(proj).name == "other"                 # the only store there
    Store(proj / ".chur" / "animalalerts").ensure()
    assert layout.resolve(proj).name == "animalalerts"          # the one named like the folder first
    assert layout.resolve(proj, name="other").name == "other"
    assert layout.resolve(proj, store=str(env / "x")) == (env / "x").resolve()
    monkeypatch.setenv("CHUR_STORE", str(env / "y"))
    assert layout.resolve(proj) == (env / "y").resolve()


def test_registry_yaml(env):
    from chur import layout
    a, b = Store(env / "a" / ".chur" / "a").ensure(), Store(env / "b" / ".chur" / "b").ensure()
    assert layout.register(a.root) and layout.register(b.root) and not layout.register(a.root)
    assert layout.registered() == [str(a.root), str(b.root)]
    assert "stores:" in layout.registry_path().read_text(encoding="utf-8")
    import shutil
    shutil.rmtree(b.root)
    ids = [s["path"] for s in layout.known(a.root)]
    assert ids == [str(a.root)]                                 # a store gone from disk is not listed
    assert layout.folder_of(a.root) == (env / "a").resolve()


def test_cli_creates_store_in_the_current_folder(env, monkeypatch):
    from chur import cli, layout
    proj = env / "AnimalAlerts"
    proj.mkdir()
    monkeypatch.chdir(proj)
    monkeypatch.delenv("CHUR_STORE", raising=False)
    assert cli.main(["list"]) == 1                              # nothing made by a reading command
    assert not (proj / ".chur").exists()
    assert cli.main(["new", "Alert sounds"]) == 0
    st = proj / ".chur" / "animalalerts"
    assert (st / "projects" / "alert-sounds" / "project.md").is_file()
    assert layout.registered() == [str(st.resolve())]


def test_server_switches_store_per_request(env):
    from chur import layout
    from chur.server import create_app
    other = Store(env / "Zoo" / ".chur" / "zoo").ensure()
    other.create({"NAME": "Feed the cats"})
    layout.register(other.root)
    app = create_app(env / "store", start_folder=env)
    c = app.test_client()
    c.post("/api/projects", json={"fields": {"NAME": "Start one"}})
    st = c.get("/api/state").get_json()
    assert st["stores"][0]["start"] and st["stores"][0]["path"] == str((env / "store").resolve())
    zoo = next(s for s in st["stores"] if s["path"] == str(other.root))
    assert zoo["folder"] == str((env / "Zoo").resolve())
    names = lambda h: [p["fields"]["NAME"] for p in c.get("/api/projects", headers=h).get_json()["projects"]]
    assert names({}) == ["Start one"]
    assert names({"X-Chur-Store": zoo["id"]}) == ["Feed the cats"]
    assert c.get(f"/api/projects?s={zoo['id']}").get_json()["projects"][0]["id"] == "feed-the-cats"
    assert c.get("/api/projects", headers={"X-Chur-Store": "nope"}).status_code == 404
    up = c.post("/api/files/upload", data={"s": zoo["id"], "project": "feed-the-cats", "files": (io.BytesIO(b"x"), "a.txt")},
                content_type="multipart/form-data")
    assert up.status_code == 200 and (other.projects_dir / "feed-the-cats" / "a.txt").is_file()
    assert layout.registered()[-1] == str((env / "store").resolve())    # the start store was registered too


def test_khors_per_store(env):
    pytest.importorskip("khors")
    from chur import layout
    from chur.server import create_app
    other = Store(env / "Zoo" / ".chur" / "zoo").ensure()
    p = other.create({"NAME": "Feed"})
    layout.register(other.root)
    c = create_app(env / "store", start_folder=env).test_client()
    sid = layout.store_id(other.root)
    r = c.get(f"/khors/{sid}/doc?path=projects/{p['id']}/project.md")
    assert r.status_code == 200 and "- NAME: Feed" in r.get_json()["text"]
    assert c.get("/khors/_/static/khors.js").status_code == 200
    assert c.get(f"/khors/_/doc?path=projects/{p['id']}/project.md").status_code != 200   # not in the start store
    assert c.get("/khors/nope/static/khors.js").status_code == 404
    w = c.post(f"/khors/{sid}/doc", json={"path": "chur.config", "text": "x"})
    assert w.status_code >= 400                                          # only projects/ and template.md are written


def test_khors_behind_the_password(env):
    pytest.importorskip("khors")
    from chur.server import create_app, guard
    guard().write({"auth": True, "auth_user": "u", "auth_pass": "p"})
    c = create_app(env / "store", start_folder=env).test_client()
    assert c.get("/khors/_/static/khors.js").status_code == 401
    assert c.get("/khors/_/static/khors.js", headers=_auth()).status_code == 200


def test_yasna_keeps_resume_folder_and_file(monkeypatch):
    import sys, types
    mod = types.ModuleType("yasna.searcher")
    mod.find = lambda q, limit=20, scope="auto": [{
        "agent": "claude", "date": "2026-12-13", "project": "p", "project_path": "C:\\P", "title": "t",
        "source": "C:\\s.jsonl", "resume": "claude --resume abc", "path": "", "snippets": ["netguard x"]}]
    monkeypatch.setitem(sys.modules, "yasna", types.ModuleType("yasna"))
    monkeypatch.setitem(sys.modules, "yasna.searcher", mod)
    r = sources.yasna("netguard")["results"][0]
    assert r["resume"] == "claude --resume abc" and r["project_path"] == "C:\\P" and r["source"] == "C:\\s.jsonl"
