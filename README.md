![chur](https://raw.githubusercontent.com/szholobetsky/simrgl/main/images/logo/chur.png)

# chur (Чур)

**Projects as folders of md files.** A table of your projects with their fields (sort, filter, saved views), a
full-text search that shows the place, the values used in each field — and the files stay the only truth: there
is no database. A project is a folder with `project.md` (its fields, its plan as a checklist, its log) and
whatever else belongs to it: notes, contexts, documents.

A task is a unit of intention a person creates: chur keeps only what a person writes, in the words they chose, in
files any editor opens and git can keep.

chur is part of the SIMARGL pantheon: it edits with khors, and its search reaches yasna (every AI agent's
sessions), 1bcoder's /proj and /note, alkonost's plans, specs and glossaries, and vyrii's chats — read only.

> chur does not encrypt anything: what you write is stored as open text. Keep passwords and other secrets in a
> password manager — write in chur only where they are.

## Quick start

```
pip install chur                 # + khors (the md editor); `pip install chur[full]` adds yasna
cd my-project
chur ui                          # http://127.0.0.1:8096/
```

chur works on the store of the folder it is started in: `<folder>/.chur/<name>/` — the one
named like the folder, else `main`, else the first; none yet → `chur ui`, `init` or `new` make
`<folder>/.chur/<folder's name>` (in the home folder: `~/.chur/main`). `--name N` picks another store of the
folder, `--store DIR` / `$CHUR_STORE` any folder. Every store chur is started on is written into
`~/.chur/stores.yaml`; the list at the top of the page shows the start store (★) and all of those — choosing one
works as if chur had been started in that folder (each tab on its own store; `?s=<id>` in the address keeps it).
`chur stores` lists them in the console. A store:

```
<store>/
  chur.config      the fields (MANDATORY, CUSTOM), the sections of a new project, STATUSES, SEARCH_ROOTS
  template.md      a new project's project.md is a copy of it
  profiles.yaml    the saved views of the table (made when the first one is saved)
  projects/
    my-project/    (the folder's name from NAME)
      project.md   ## MAIN (the fields as - KEY: value), ## PLAN, ## LOG, your own ## sections
      ...          anything else: logs, contexts, documents
```

## The page

- **Projects**: the table (a click on a heading sorts, the row under it filters; an empty mandatory field is
  red); 📝 opens project.md in khors (without khors: in this computer's editor), 📂 opens the folder in
  Explorer, 📎 the project's files (upload, view, download).
- **Search**: every word must be found (`"a phrase"` in quotes); everywhere (every text file of the project
  folder), in one section of project.md, or in one field's value. The places are listed; a click opens them.
- **Elsewhere**: the same words in yasna (`yasna find -g`: every AI agent's sessions) and in the other tools'
  folders — 1bcoder's /proj and /note, alkonost's plans, specs, tasks, glossaries, ontologies (the `.1bcoder`
  folders under `SEARCH_ROOTS` of chur.config, and `~/.1bcoder`), vyrii's chats and documents. Read only.
- **Profiles**: a named view of the table — the column filters and the sorting. Set them, press *Save profile*
  (a new one, or overwrite an existing one); choose one from the list and it is applied at once. The page opens
  with the profile chosen last. Kept in `<store>/profiles.yaml`, beside chur.config.
- **Themes and languages**: the pantheon's eight themes and six languages (en uk de fr es pt), top right;
  `?theme=ocean&lang=uk` in the address works too.
- **Dictionaries**: every value of every field over all the projects (a list field such as KEYWORDS gives
  each item); a click filters the table.
- **Settings**: chur.config and template.md.

## Command line

```
chur new "Prepare the talk" KEYWORDS="talk, harness" DEADLINE=2027-02-01
chur list [--missing]
chur find upstream timeout [--section LOG | --field CLIENT]
chur values [KEYWORDS]
chur stores
chur init
```

## Open it to the network

It listens on 127.0.0.1 only. `chur ui --bind 0.0.0.0`, or `"bind": "0.0.0.0"` in `~/.chur/config.json`;
set a password from the lock button at the bottom right (netguard, as every pantheon page). 📂 and ↗ open
programs on the computer chur runs on, so they answer only to that computer.

## Tests

```
pip install -e .[test]
python -m pytest -q
```

---

## Part of the SIMARGL toolkit

chur is one of fifteen tools that together form an **intellectual development support system**:

| Tool | Role |
|---|---|
| **[simargl](https://github.com/szholobetsky/simargl)** | Task-to-code retrieval — given a task description, finds which files and modules are likely affected, using semantic similarity over git history |
| **[svitovyd](https://github.com/szholobetsky/svitovyd)** | Project map — scans any codebase and produces a structural map of definitions and cross-file dependencies; queried from the CLI, a web UI with a layered map, or an MCP server |
| **[1bcoder](https://github.com/szholobetsky/1bcoder)** | AI coding assistant for small local models — surgical context management, agents, parallel inference, proc scripts |
| **[yasna](https://github.com/szholobetsky/yasna)** | Session memory — indexes conversations from all AI agents so you can find what was discussed, when, and where |
| **[radogast](https://github.com/szholobetsky/radogast)** | Context drift monitor — measures how far an AI agent's conversation has drifted from the original task |
| **[vyrii](https://github.com/szholobetsky/vyrii)** | Local AI web UI — chat, translate, web research, RAG and file management in the browser (Flask); powered by Ollama or any OpenAI-compatible backend |
| **[syryn](https://github.com/szholobetsky/syryn)** | Bluetooth identity beacon for headless devices — the device's IP is its Bluetooth name; hostname, mDNS and network interfaces on request |
| **[alkonost](https://github.com/szholobetsky/alkonost)** | Browser cockpit for 1bcoder's flows — the `deepagent_*` spec pipeline (plan tree → specs → task board) and the glossary (build, browse, search), tuned for small local models |
| **[gamayun](https://github.com/szholobetsky/gamayun)** | Statistical ontology without an LLM — builds triples of terms, identifiers, files and modules from task history or a folder of documents and code; every triple carries its significance test |
| **[mokosh](https://github.com/szholobetsky/mokosh)** | Dataset gathering — commits of a git repository and the tasks of its tracker (Jira, GitHub, GitLab, YouTrack) in one SQLite database that the other tools read |
| **[magura](https://github.com/szholobetsky/magura)** | The image of a term across the code, without a build — glossary term → code names → files; triangulation of simargl, gamayun, svitovyd, the glossary and boyan with each source's singles; a field traced through the layers |
| **[boyan](https://github.com/szholobetsky/boyan)** | The project's own vocabulary — the names a project uses for its parts, learned from its files and task history without an LLM, and a translator (word2vec on the project) from anyone's words to those names and their files; magura's fifth, independent source |
| **[khors](https://github.com/szholobetsky/khors)** | Markdown document editor inside vyrii and alkonost — write beside the chat, a small local model rewrites the selection or writes at the cursor (shown as a diff to accept), Save as md / ODT / ODP in a theme with formulas and diagrams as LibreOffice objects |
| **[chur](https://github.com/szholobetsky/chur)** | Projects as folders of md files — a table of your projects with their fields (sort, filter, saved views), a full-text search that shows the place, the values used in each field, and the same words in the other tools' records (yasna, 1bcoder, alkonost, vyrii); no database, the files are the only truth |
| **[panteon](https://github.com/szholobetsky/panteon)** | The pantheon in one install — `pip install panteon` (Linux: `pipx install --include-deps panteon`) brings every tool; `panteon status` / `update` find every copy on the computer and update each the way it was installed; `panteon doctor` checks Python, PATH, Ollama's models by class and the autostart of vyrii and syryn |

- **simargl** finds the code related to a task by vector search over the task history (embeddings).
- **svitovyd** answers: *how is the code structured and what depends on what?*
- **1bcoder** answers: *how do I work with local models efficiently?*
- **yasna** answers: *where did I already discuss this?*
- **radogast** answers: *is the AI agent still on track toward the goal?*
- **vyrii** answers: *how do I access all of this through a browser?*
- **syryn** answers: *what is the address of this headless device?*
- **alkonost** answers: *how do I turn one task description into a reviewed, working plan — and see the project's glossary — without a big model or a big context window?*
- **gamayun** finds the code related to a task through an ontology of significant links between words, files and modules (no LLM).
- **mokosh** prepares the initial dataset from version control and the issue tracker.
- **magura** answers: *where does this business term live in the code, and which files do all the tools point to?*
- **boyan** answers: *what does this project call the thing I am describing, and where does it live?*
- **khors** answers: *how do I turn a chat, a plan or my notes into a document I can hand over — a text or slides — with a small model's help?*
- **chur** answers: *what am I working on, what did I decide in each project, and where did I write it down?*
- **panteon** answers: *how do I install, update and check all of this in one go?*

Together they cover the full development loop: gather the history, understand the codebase, find relevant history, work with AI locally, remember what was decided, and verify the context stays on target.

The name comes from Slavic mythology. Chur (Чур) is the god of the boundary and of the hearth, the keeper of what is one's own — "чур мене", "чур моє" (keep off, this is mine). A fitting name for a tool that keeps each person's projects inside their own folders, under the flame of the hearth.

---

## License

MIT. See [LICENSE](LICENSE).

## About

(c) 2026 Stanislav Zholobetskyi, Oleh Andriichuk  
Institute for Information Recording, National Academy of Sciences of Ukraine, Kyiv  
PhD research: «Intelligent Technology for Software Development and Maintenance Support»
