/* chur — the page: projects table (sort, filter per column, profiles), search (everywhere / a section / a field),
   dictionaries, settings, a project's files, the search in yasna and the other tools; themes and languages as
   the rest of the pantheon. No build step. */
(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const S = { state: null, projects: [], dicts: {}, sort: { col: null, dir: 1 }, filters: {},
              selected: null, lastTerms: [], profiles: {}, onlyIds: null, hits: null,
              sid: new URLSearchParams(location.search).get("s") || "" };
  const THEMES = ["chur", "light", "dark", "soft", "ocean", "beach", "summer", "mono-light", "mono-dark"];

  // ------------------------------------------------------------------ helpers
  async function api(path, opts = {}) {
    const o = { ...opts };
    o.headers = { ...(o.headers || {}), "X-Chur-Store": S.sid };
    if (o.json !== undefined) {
      o.method = o.method || "POST";
      o.headers["Content-Type"] = "application/json";
      o.body = JSON.stringify(o.json);
      delete o.json;
    }
    const r = await fetch(path, o);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || r.statusText);
    return data;
  }
  function toast(msg, ms = 2600) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), ms);
  }
  const fail = (e) => toast(t("error", { e: e.message }), 5000);
  function el(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") e.className = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k instanceof Node ? k : String(k));
    return e;
  }
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  function terms(q) {
    const out = [];
    (q || "").replace(/"([^"]+)"/g, (_, p) => { if (p.trim()) out.push(p.toLowerCase()); return " "; })
      .split(/\s+/).forEach((w) => { if (w) out.push(w.toLowerCase()); });
    return out;
  }
  function highlight(text, ts) {
    const h = esc(text);
    if (!ts.length) return h;
    const re = new RegExp("(" + ts.map((x) => esc(x).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
    return h.replace(re, "<mark>$1</mark>");
  }
  const columns = () => S.state ? [...S.state.mandatory, ...S.state.custom] : [];

  // ------------------------------------------------------------------ theme, language
  const themeTitle = (n) => n === "chur" ? t("theme_auto") : n.split("-").map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");
  function setTheme(name) {
    const link = $("#theme-link");
    if (name === "chur") { link.disabled = true; link.removeAttribute("href"); document.documentElement.removeAttribute("data-theme"); }
    else { link.href = `/ui/themes/${name}.css`; link.disabled = false; document.documentElement.setAttribute("data-theme", name); }
    try { localStorage.setItem("chur-theme", name === "chur" ? "" : name); } catch (e) {}
    $("#theme").value = name;
  }
  function fillThemes() {
    let cur = "";
    try { cur = localStorage.getItem("chur-theme") || ""; } catch (e) {}
    $("#theme").innerHTML = "";
    THEMES.forEach((n) => $("#theme").append(el("option", { value: n }, themeTitle(n))));
    $("#theme").value = THEMES.includes(cur) ? cur : "chur";
  }
  function fillLangs() {
    $("#lang").innerHTML = "";
    LANGS.forEach(([c, n]) => $("#lang").append(el("option", { value: c }, n)));
    $("#lang").value = LANG;
  }

  // ------------------------------------------------------------------ editor / OS
  function openEditor(path) {
    if (!S.state.khors || !window.Khors) {
      const m = /^projects\/([^/]+)\/(.+)$/.exec(path);
      if (m) openOS(m[1], m[2]);
      else toast(t("khors_missing"));
      return;
    }
    window.Khors.open({ path, base: S.state.khors_base, lang: LANG, onSaved: () => loadProjects() });
  }
  async function openOS(project, path) {
    try {
      await api("/api/open", { json: { project, path } });
      toast(path ? t("opened", { p: path }) : t("folder_opened"));
    } catch (e) { fail(e); }
  }
  function openProject(p) {
    if (S.state.khors && window.Khors) openEditor(p.path);
    else openOS(p.id, "project.md");
  }

  // ------------------------------------------------------------------ state, projects
  function fillScope() {
    const sc = $("#scope");
    const cur = sc.value;
    sc.innerHTML = "";
    sc.append(el("option", { value: "all|" }, t("scope_all")));
    const gs = el("optgroup", { label: t("scope_sections") });
    S.state.sections.forEach((s) => gs.append(el("option", { value: "section|" + s }, t("scope_section", { s }))));
    const gf = el("optgroup", { label: t("scope_fields") });
    columns().forEach((f) => gf.append(el("option", { value: "field|" + f }, t("scope_field", { f }))));
    sc.append(gs, gf);
    if (cur) sc.value = cur;
    if (!sc.value) sc.value = "all|";
  }
  function storeLabel(s) {
    const tail = s.folder.split(/[\\/]/).filter(Boolean).pop() || s.folder;
    const same = s.name === "main" || s.name.toLowerCase() === tail.toLowerCase().replace(/[^\p{L}\p{N}_]+/gu, "-").replace(/^[-_]+|[-_]+$/g, "");
    return (same ? tail : `${tail} · ${s.name}`) + "  —  " + s.folder;
  }
  function fillStores() {
    const sel = $("#storesel");
    sel.innerHTML = "";
    S.state.stores.forEach((s) => sel.append(el("option", { value: s.id, title: s.path },
      (s.start ? "★ " : "") + storeLabel(s))));
    sel.value = S.state.store_id;
  }
  async function switchStore(sid) {
    const st = S.state && S.state.stores.find((x) => x.id === sid);
    S.sid = st && st.start ? "" : sid;
    const u = new URL(location.href);
    if (S.sid) u.searchParams.set("s", S.sid); else u.searchParams.delete("s");
    history.replaceState(null, "", u);
    if (window.Khors && window.Khors.isOpen && window.Khors.isOpen()) window.Khors.close();
    S.filters = {}; S.sort = { col: null, dir: 1 }; S.onlyIds = null; S.hits = null; S.selected = null;
    $("#hits").innerHTML = ""; $("#outside").innerHTML = ""; $("#files").classList.add("hidden");
    await reloadAll();
    await openLastProfile();
    if (!$("#tab-settings").classList.contains("hidden")) loadSettings();
  }
  async function loadState() {
    try {
      S.state = await api("/api/state");
    } catch (e) {
      if (!S.sid) throw e;
      S.sid = "";                                      // a store from an old link that is gone: the start store
      S.state = await api("/api/state");
    }
    fillStores();
    $("#store").textContent = S.state.store;
    fillScope();
    $("#paths").textContent = t("paths", { s: S.state.store, p: S.state.projects_dir });
  }
  async function loadProjects() {
    const [p, d] = await Promise.all([api("/api/projects"), api("/api/dictionaries")]);
    S.projects = p.projects;
    S.dicts = d;
    renderTable();
    renderDicts();
  }
  async function reloadAll() {
    try { await loadState(); await loadProjects(); } catch (e) { fail(e); }
  }

  // ------------------------------------------------------------------ profiles
  const lastProfileKey = () => "chur-profile:" + (S.state ? S.state.store : "");
  async function loadProfiles(selectName) {
    S.profiles = (await api("/api/profiles")).profiles || {};
    const sel = $("#profile");
    sel.innerHTML = "";
    sel.append(el("option", { value: "" }, t("profile_none")));
    Object.keys(S.profiles).forEach((n) => sel.append(el("option", { value: n }, n)));
    if (selectName !== undefined) sel.value = S.profiles[selectName] ? selectName : "";
  }
  function applyProfile(name) {
    try { localStorage.setItem(lastProfileKey(), name || ""); } catch (e) {}
    if (!name || !S.profiles[name]) return;
    const p = S.profiles[name];
    S.filters = { ...(p.filters || {}) };
    S.sort = { col: (p.sort && p.sort.col) || null, dir: p.sort && p.sort.dir === -1 ? -1 : 1 };
    renderTable();
  }
  function saveProfileDialog() {
    const names = Object.keys(S.profiles);
    const over = $("#pover");
    over.innerHTML = "";
    names.forEach((n) => over.append(el("option", { value: n }, n)));
    const cur = $("#profile").value;
    const canOver = names.length > 0;
    $('#form-profile input[value="over"]').disabled = !canOver;
    over.disabled = !canOver;
    if (cur && S.profiles[cur]) {
      over.value = cur;
      $('#form-profile input[value="over"]').checked = true;
    } else {
      $('#form-profile input[value="new"]').checked = true;
    }
    $("#pname").value = "";
    $("#dlg-profile").showModal();
    setTimeout(() => ($('#form-profile input[value="new"]').checked ? $("#pname") : $("#pover")).focus(), 50);
  }
  async function saveProfile(ev) {
    if (ev.submitter && ev.submitter.value !== "save") return;
    ev.preventDefault();
    const mode = $('#form-profile input[name="pmode"]:checked').value;
    const name = mode === "over" ? $("#pover").value : $("#pname").value.trim();
    if (!name) { toast(t("profile_need_name")); return; }
    if (mode === "new" && S.profiles[name]) { toast(t("profile_exists", { n: name })); return; }
    const filters = {};
    Object.entries(S.filters).forEach(([k, v]) => { if (v && v.trim()) filters[k] = v; });
    try {
      await api("/api/profiles", { json: { name, profile: { filters, sort: S.sort } } });
      $("#dlg-profile").close();
      await loadProfiles(name);
      try { localStorage.setItem(lastProfileKey(), name); } catch (e) {}
      toast(t("profile_saved", { n: name }));
    } catch (e) { fail(e); }
  }
  async function deleteProfile() {
    const name = $("#profile").value;
    if (!name) { toast(t("profile_nothing")); return; }
    if (!confirm(t("profile_delete_confirm", { n: name }))) return;
    try {
      await api("/api/profiles/delete", { json: { name } });
      await loadProfiles("");
      try { localStorage.setItem(lastProfileKey(), ""); } catch (e) {}
      toast(t("profile_deleted", { n: name }));
    } catch (e) { fail(e); }
  }

  // ------------------------------------------------------------------ table
  function renderHead() {
    const thead = $("#table thead");
    thead.innerHTML = "";
    const cols = columns();
    const arrow = (c) => S.sort.col === c ? (S.sort.dir > 0 ? " ▲" : " ▼") : "";
    const sortBy = (c, first) => () => {
      S.sort = { col: c, dir: S.sort.col === c ? -S.sort.dir : first };
      renderTable();
    };
    const h = el("tr");
    h.append(el("th", {}, ""));
    cols.forEach((c) => {
      const custom = S.state.custom.includes(c);
      h.append(el("th", { class: "sortable", title: t("sort_title"), onclick: sortBy(c, 1) },
        custom ? el("span", { class: "custom" }, c) : c, arrow(c)));
    });
    if (S.hits) h.append(el("th", { class: "sortable", title: t("found_title"), onclick: sortBy("_found", -1) }, t("found"), arrow("_found")));
    h.append(el("th", { class: "sortable", title: t("sort_title"), onclick: sortBy("_mod", -1) }, t("modified"), arrow("_mod")));
    const f = el("tr", { class: "filters" });
    f.append(el("th", {}, ""));
    cols.forEach((c) => {
      const listId = "dl-" + c;
      const dl = el("datalist", { id: listId }, (S.dicts[c] || []).map(([v]) => el("option", { value: v })));
      const inp = el("input", { type: "search", list: listId, placeholder: t("filter_ph"), value: S.filters[c] || "" });
      inp.addEventListener("input", () => { S.filters[c] = inp.value; renderBody(); });
      f.append(el("th", {}, inp, dl));
    });
    if (S.hits) f.append(el("th", {}, ""));
    f.append(el("th", {}, ""));
    thead.append(h, f);
  }
  function visibleProjects() {
    const fs = Object.entries(S.filters).filter(([, v]) => v && v.trim());
    let rows = S.projects.filter((p) => fs.every(([k, v]) =>
      String(p.fields[k] || "").toLowerCase().includes(v.trim().toLowerCase())));
    if (S.onlyIds) rows = rows.filter((p) => S.onlyIds.has(p.id));
    const c = S.sort.col;
    if (c === "_found" && S.hits) {
      const n = (p) => (S.hits.get(p.id) || []).length;
      rows = [...rows].sort((a, b) => (n(a) - n(b)) * S.sort.dir);
    } else if (c) {
      rows = [...rows].sort((a, b) => {
        const x = c === "_mod" ? a.modified : String(a.fields[c] || "");
        const y = c === "_mod" ? b.modified : String(b.fields[c] || "");
        if (!x && y) return 1;
        if (x && !y) return -1;
        return x.localeCompare(y, undefined, { numeric: true, sensitivity: "base" }) * S.sort.dir;
      });
    }
    return rows;
  }
  function renderBody() {
    const tb = $("#table tbody");
    tb.innerHTML = "";
    const cols = columns();
    const rows = visibleProjects();
    rows.forEach((p) => {
      const tr = el("tr", { class: S.selected === p.id ? "selected" : "" });
      tr.append(el("td", {},
        el("button", { class: "icon", title: t("open_md"), onclick: () => openProject(p) }, "📝"),
        el("button", { class: "icon", title: t("open_folder"), onclick: () => openOS(p.id) }, "📂"),
        el("button", { class: "icon", title: t("files_title"), onclick: () => showFiles(p) }, "📎")));
      cols.forEach((c) => {
        const v = p.fields[c] || "";
        const miss = !v && S.state.mandatory.includes(c);
        tr.append(el("td", { class: (miss ? "miss " : "") + (c === "NAME" || c === "KEYWORDS" ? "wrap" : ""),
                             title: miss ? t("miss_title") : v }, v));
      });
      if (S.hits) tr.append(foundCell(p));
      tr.append(el("td", { class: "muted small" }, p.modified));
      tr.addEventListener("dblclick", () => openProject(p));
      tb.append(tr);
    });
    const total = S.projects.length;
    $("#count").textContent = rows.length === total ? t("count_all", { n: total }) : t("count_some", { n: rows.length, t: total });
  }
  function renderTable() { renderHead(); renderBody(); }

  // ------------------------------------------------------------------ search
  // The places a search found live in the table itself (a column "Found"), so they
  // sort and filter with the rows; the first two are shown, the rest behind "+N".
  function hitLine(p, h) {
    const line = el("div", { class: "hit", title: t("open") });
    line.innerHTML = `<span class="loc">${esc(h.file)}:${h.line}</span>  ${highlight(h.text, S.lastTerms)}`;
    line.addEventListener("click", (e) => {
      e.stopPropagation();
      if (/\.(md|markdown|txt)$/i.test(h.file)) openEditor(`projects/${p.id}/${h.file}`);
      else openOS(p.id, h.file);
    });
    return line;
  }
  function foundCell(p) {
    const hits = S.hits.get(p.id) || [];
    const td = el("td", { class: "found" });
    const SHOW = 2;
    hits.slice(0, SHOW).forEach((h) => td.append(hitLine(p, h)));
    if (hits.length > SHOW) {
      const more = el("a", { href: "#", class: "small" }, t("more_hits", { n: hits.length - SHOW }));
      more.addEventListener("click", (e) => {
        e.preventDefault(); e.stopPropagation();
        more.remove();
        hits.slice(SHOW).forEach((h) => td.append(hitLine(p, h)));
      });
      td.append(more);
    }
    return td;
  }
  async function search(ev) {
    ev && ev.preventDefault();
    const q = $("#q").value.trim();
    const [kind, name] = $("#scope").value.split("|");
    const box = $("#hits");
    if (!q) { clearSearch(); return; }
    S.lastTerms = terms(q);
    try {
      const r = await api("/api/search", { json: { query: q, kind, name } });
      box.innerHTML = "";
      S.hits = new Map(r.results.map((x) => [x.project.id, x.hits]));
      S.onlyIds = new Set(S.hits.keys());
      if (!r.results.length) box.append(el("div", { class: "muted" }, t("nothing")));
      renderTable();
    } catch (e) { fail(e); }
  }
  function clearSearch() {
    $("#hits").innerHTML = "";
    S.onlyIds = null;
    S.hits = null;
    if (S.sort.col === "_found") S.sort = { col: null, dir: 1 };
    renderTable();
  }

  // ------------------------------------------------------------------ files
  async function showFiles(p) {
    S.selected = p.id;
    renderBody();
    const box = $("#files");
    box.classList.remove("hidden");
    box.innerHTML = "";
    let files;
    try { files = (await api("/api/files?project=" + encodeURIComponent(p.id))).files; } catch (e) { fail(e); return; }
    const up = el("input", { type: "file", multiple: true });
    const dir = el("input", { type: "text", placeholder: t("subfolder_ph"), size: 28 });
    const send = el("button", { class: "primary", onclick: async () => {
      if (!up.files.length) { toast(t("choose_files")); return; }
      const fd = new FormData();
      fd.append("project", p.id);
      fd.append("s", S.sid);
      fd.append("dir", dir.value.trim());
      [...up.files].forEach((f) => fd.append("files", f));
      try {
        const r = await fetch("/api/files/upload", { method: "POST", body: fd });
        const d = await r.json();
        if (!r.ok) throw new Error(d.error || r.statusText);
        toast(t("uploaded", { f: d.saved.join(", ") }));
        showFiles(p);
      } catch (e) { fail(e); }
    } }, t("upload"));
    box.append(
      el("div", { class: "row" }, el("b", {}, t("files_of", { n: p.fields.NAME || p.id })), el("span", { class: "grow" }),
        el("button", { onclick: () => openOS(p.id) }, t("open_folder_btn")),
        el("button", { onclick: () => { box.classList.add("hidden"); S.selected = null; renderBody(); } }, t("close"))),
      el("div", { class: "row" }, up, dir, send));
    const table = el("table", { class: "files-list" });
    files.forEach((f) => {
      const url = `/api/files/raw?s=${encodeURIComponent(S.sid)}&project=${encodeURIComponent(p.id)}&path=${encodeURIComponent(f.path)}`;
      const text = /\.(md|markdown|txt)$/i.test(f.path);
      table.append(el("tr", {},
        el("td", {}, f.path),
        el("td", { class: "muted small" }, (f.size / 1024).toFixed(1) + " KB"),
        el("td", { class: "muted small" }, f.modified),
        el("td", {},
          text ? el("button", { class: "icon", title: t("edit_khors"), onclick: () => openEditor(`projects/${p.id}/${f.path}`) }, "📝") : "",
          el("button", { class: "icon", title: t("view"), onclick: () => viewFile(f.path, url) }, "👁"),
          el("a", { href: url + "&download=1", title: t("download") }, el("button", { class: "icon" }, "⬇")),
          el("button", { class: "icon", title: t("open_os"), onclick: () => openOS(p.id, f.path) }, "↗"))));
    });
    box.append(files.length ? table : el("div", { class: "muted" }, t("no_files")));
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  async function viewFile(name, url) {
    try {
      const r = await fetch(url);
      const text = await (await r.blob()).text();
      $("#view-title").textContent = name;
      $("#view-text").textContent = /[\x00-\x08]/.test(text.slice(0, 2000)) ? t("binary") : text.slice(0, 400000);
      $("#dlg-view").showModal();
    } catch (e) { fail(e); }
  }

  // ------------------------------------------------------------------ dictionaries
  function renderDicts() {
    const box = $("#dicts");
    box.innerHTML = "";
    Object.entries(S.dicts).forEach(([field, vals]) => {
      const d = el("div", { class: "dict" }, el("h4", {}, field, el("span", { class: "muted small" }, "  " + t("values_n", { n: vals.length }))));
      if (!vals.length) d.append(el("div", { class: "muted small" }, t("nothing_yet")));
      vals.forEach(([v, n]) => d.append(el("div", { class: "v", title: t("filter_by"), onclick: () => {
        S.filters[field] = v;
        switchTab("projects");
        renderTable();
      } }, el("span", {}, v), el("span", { class: "muted" }, n))));
      box.append(d);
    });
  }

  // ------------------------------------------------------------------ settings
  async function loadSettings() {
    try {
      $("#cfg").value = (await api("/api/store-file?name=chur.config")).text;
      $("#tpl").value = (await api("/api/store-file?name=template.md")).text;
    } catch (e) { fail(e); }
  }
  async function saveStoreFile(name, text) {
    try {
      await api("/api/store-file", { json: { name, text } });
      toast(t("saved", { f: name }));
      await reloadAll();
    } catch (e) { fail(e); }
  }

  // ------------------------------------------------------------------ new project
  function newProject() {
    const box = $("#new-fields");
    box.innerHTML = "";
    const today = new Date().toISOString().slice(0, 10);
    columns().forEach((c) => {
      const listId = "nl-" + c;
      const vals = (S.dicts[c] || []).map(([v]) => v);
      if (c === "STATUS") S.state.statuses.forEach((s) => { if (!vals.includes(s)) vals.push(s); });
      const inp = el("input", { name: c, list: listId, type: c === "DATE" || c === "DEADLINE" ? "date" : "text",
                                value: c === "DATE" ? today : c === "STATUS" && S.state.statuses[0] ? S.state.statuses[0] : "",
                                required: c === "NAME" });
      box.append(el("label", { class: S.state.mandatory.includes(c) ? "req" : "" }, c), inp,
                 el("datalist", { id: listId }, vals.map((v) => el("option", { value: v }))));
    });
    $("#dlg-new").showModal();
    setTimeout(() => $('#new-fields input[name="NAME"]').focus(), 50);
  }
  async function createProject(ev) {
    if (ev.submitter && ev.submitter.value !== "create") return;
    ev.preventDefault();
    const fields = {};
    $("#new-fields").querySelectorAll("input").forEach((i) => { if (i.value.trim()) fields[i.name] = i.value.trim(); });
    if (!fields.NAME) { toast(t("name_needed")); return; }
    try {
      const p = await api("/api/projects", { json: { fields } });
      $("#dlg-new").close();
      toast(t("created", { p: p.id }));
      await loadProjects();
      if ($("#new-open").checked) openProject(p);
    } catch (e) { fail(e); }
  }

  // ------------------------------------------------------------------ elsewhere
  async function outside(which) {
    const q = $("#q").value.trim();
    const box = $("#outside");
    if (!q) { toast(t("type_first")); return; }
    const ts = terms(q);
    box.innerHTML = "";
    box.append(el("div", { class: "muted" }, which === "yasna" ? t("yasna_searching") : t("tools_searching")));
    try {
      const r = await api("/api/sources/" + which, { json: { query: q } });
      box.innerHTML = "";
      if (r.error) box.append(el("div", { class: "muted" }, r.error));
      if (which === "yasna") {
        if (r.text) box.append(el("pre", {}, r.text));
        if (!r.results.length && !r.text) box.append(el("div", { class: "muted" }, t("yasna_none")));
        r.results.forEach((s) => {
          box.append(el("div", { class: "hit-project" }, el("span", { class: "src" }, s.agent), el("b", {}, s.title || t("no_title")),
            el("span", { class: "muted small" }, `  ${s.date} · ${s.project || ""}`)));
          if (s.project_path) box.append(el("div", { class: "hit muted" }, "📁 " + s.project_path));
          if (s.resume) {
            const cmd = s.project_path ? `cd /d "${s.project_path}" && ${s.resume}` : s.resume;
            box.append(el("div", { class: "hit" }, "-> " + s.resume, " ",
              el("button", { class: "icon", title: t("copy_resume"), onclick: async () => {
                try { await navigator.clipboard.writeText(cmd); toast(t("copied", { c: cmd })); }
                catch (e) { toast(cmd, 8000); }
              } }, "📋")));
          }
          if (s.source) box.append(el("div", { class: "hit muted" }, "# " + s.source));
          s.snippets.forEach((sn) => { const d = el("div", { class: "hit" }); d.innerHTML = highlight(sn, ts); box.append(d); });
        });
      } else {
        if (!r.roots_set) box.append(el("div", { class: "muted small" }, t("roots_empty")));
        box.append(el("div", { class: "muted small" }, t("tools_found", { n: r.results.length, f: r.folders.length }) + (r.truncated ? t("stopped_early") : "")));
        r.results.forEach((x) => {
          box.append(el("div", { class: "hit-project" }, el("span", { class: "src" }, x.source),
            el("b", {}, x.where), el("span", { class: "muted small" }, "  " + x.path)));
          x.hits.forEach((h) => { const d = el("div", { class: "hit" }); d.innerHTML = (h.line ? `<span class="loc">${h.line}</span>  ` : "") + highlight(h.text, ts); box.append(d); });
        });
      }
    } catch (e) { box.innerHTML = ""; fail(e); }
  }

  // ------------------------------------------------------------------ tabs, wiring
  function switchTab(name) {
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x.dataset.tab === name));
    document.querySelectorAll(".tabpane").forEach((p) => p.classList.toggle("hidden", p.id !== "tab-" + name));
    if (name === "settings") loadSettings();
  }
  langHooks.push(() => {
    fillThemes();
    const prof = $("#profile").value;
    if (S.state) {
      fillScope();
      $("#paths").textContent = t("paths", { s: S.state.store, p: S.state.projects_dir });
      renderTable();
      renderDicts();
      loadProfiles(prof).catch(() => {});
    }
    if (window.Khors && window.Khors.setLang) window.Khors.setLang(LANG);
  });
  document.addEventListener("DOMContentLoaded", async () => {
    applyLang();
    fillThemes();
    fillLangs();
    $("#theme").addEventListener("change", () => setTheme($("#theme").value));
    $("#lang").addEventListener("change", () => setLang($("#lang").value));
    document.querySelectorAll(".tab").forEach((x) => x.addEventListener("click", () => switchTab(x.dataset.tab)));
    $("#search").addEventListener("submit", search);
    $("#btn-clear").addEventListener("click", () => { $("#q").value = ""; clearSearch(); });
    $("#btn-clear-filters").addEventListener("click", () => { S.filters = {}; renderTable(); });
    $("#btn-new").addEventListener("click", newProject);
    $("#form-new").addEventListener("submit", createProject);
    $("#btn-reload").addEventListener("click", reloadAll);
    $("#save-cfg").addEventListener("click", () => saveStoreFile("chur.config", $("#cfg").value));
    $("#save-tpl").addEventListener("click", () => saveStoreFile("template.md", $("#tpl").value));
    $("#tpl-khors").addEventListener("click", () => openEditor("template.md"));
    $("#btn-yasna").addEventListener("click", () => outside("yasna"));
    $("#btn-tools").addEventListener("click", () => outside("tools"));
    $("#view-close").addEventListener("click", () => $("#dlg-view").close());
    $("#profile").addEventListener("change", () => applyProfile($("#profile").value));
    $("#btn-save-profile").addEventListener("click", saveProfileDialog);
    $("#btn-del-profile").addEventListener("click", deleteProfile);
    $("#form-profile").addEventListener("submit", saveProfile);
    $("#pname").addEventListener("focus", () => { $('#form-profile input[value="new"]').checked = true; });
    $("#pover").addEventListener("change", () => { $('#form-profile input[value="over"]').checked = true; });
    $("#storesel").addEventListener("change", () => switchStore($("#storesel").value));
    await reloadAll();
    await openLastProfile();
  });
  async function openLastProfile() {
    try {
      let last = "";
      try { last = localStorage.getItem(lastProfileKey()) || ""; } catch (e) {}
      await loadProfiles(last);
      if ($("#profile").value) applyProfile($("#profile").value);
    } catch (e) { fail(e); }
  }
})();
