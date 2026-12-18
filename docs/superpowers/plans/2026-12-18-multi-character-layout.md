# One Folder per Character Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move everything Speaki's into `speaki/`, share the viewer from `viewer/`, and add a `sparrot/` folder.

**Architecture:** `speaki/` keeps the old top-level layout inside it, so the generator and print scripts, which find
their folders from their own location, need only docstring fixes. The packer takes a character name and fills that
character's `index.html`. The viewer reads per-character settings from a JSON block in the page.

**Tech Stack:** Node 26 (esbuild, three), Blender 4.5 (portable, see memory), git.

**Spec:** `docs/superpowers/specs/2026-12-18-multi-character-layout-design.md`

## Global Constraints

- Moves use `git mv` so history follows. No model, render or print-export bytes change.
- `speaki/models/speaki.glb` keeps sha256 of today's `models/speaki.glb`.
- Each character's page stays one self-contained file that works when double-clicked (file://).
- Scripts run from inside the character's folder; `npm run pack -- <name>` runs from the top folder.
- Blender: `C:/Users/user/AppData/Local/Temp/claude/s/589563475273/scratchpad/blender/blender-4.5.17-windows-x64/blender.exe`

## Review Focus

1. Old habit `npm run pack` with no name: prints usage, exits 1, writes nothing.
2. `npm run pack -- sparrot` before Sparrot has a model or page: clear "not found" error, creates no file.
3. Page opened by double-click (file://): loads, settings read, no fetch needed.
4. A page without a settings block: viewer still loads with defaults (no portrait, every mesh casts shadows).
5. Download button: `models/speaki.glb` resolves next to `speaki/index.html`.

---

### Task 1: Page check script and baseline

**Files:**
- Create: `viewer/cdp.mjs` (copy of `work/demo-recorder/cdp.mjs`)
- Create: `viewer/check.mjs`

**Interfaces:**
- Produces: `node viewer/check.mjs <page.html> <shot.png>` opens the page as a file:// URL in headless Chrome
  (1280×800), waits up to 20 s for `body.dataset.ready`, saves a screenshot, prints
  `READY <value>` and `DOWNLOAD <href> ok|missing`, exits 0 only if ready is `yes` and the download file exists.

- [ ] **Step 1:** Write `viewer/check.mjs` as above; Chrome profile goes to the OS temp folder, Chrome is closed on exit.
- [ ] **Step 2:** Baseline: `node viewer/check.mjs index.html <scratchpad>/before.png` → `READY yes`, `DOWNLOAD models/speaki.glb ok`, exit 0.
- [ ] **Step 3:** Commit `viewer/cdp.mjs viewer/check.mjs` ("Add a headless page check for the viewer").

### Task 2: Move Speaki and the shared viewer

**Files:**
- Move: `models previews references print index.html` → `speaki/`; `docs/demo.gif` → `speaki/docs/demo.gif`;
  `scripts/generate_speaki.py` → `speaki/scripts/`; `scripts/viewer.js` → `viewer/viewer.js`;
  `scripts/pack_viewer.mjs` → `viewer/pack.mjs`; `README.md` → `speaki/README.md` (new root README in Task 4)
- Move (not in git): `work/` → `speaki/work/`; remove empty `print/scripts/__pycache__`
- Modify: `.gitignore`, `package.json`, `viewer/pack.mjs`, docstrings in `speaki/scripts/generate_speaki.py` and `speaki/print/scripts/*.py|mjs`

**Interfaces:**
- Produces: `node viewer/pack.mjs <name>` reads `<name>/models/<name>.glb`, bundles `viewer/viewer.js`, rewrites
  `<name>/index.html`. No name → usage on stderr, exit 1. Missing GLB or page → `<path> not found`, exit 1, nothing written.
- Produces: `package.json` name `trickcal-figures`, script `"pack": "node viewer/pack.mjs"`.

- [ ] **Step 1:** Record `sha256sum models/speaki.glb` and `git ls-files | wc -l` (29).
- [ ] **Step 2:** Do the moves. `print/` goes with `git mv`, which carries its local-only checkpoints, renders, refs and BRIEF.md along.
- [ ] **Step 3:** `.gitignore`: keep `work/` and `node_modules/`; prefix the four print lines with `speaki/`.
- [ ] **Step 4:** Update `viewer/pack.mjs` and `package.json` as in Interfaces; docstrings say "run from the speaki folder".
- [ ] **Step 5:** Check: `git status` shows only renames plus the edited files; `git status --ignored` lists `speaki/work/` and `speaki/print/checkpoints/`; glb sha256 unchanged.
- [ ] **Step 6:** Check the packer: `npm run pack` → usage, exit 1; `npm run pack -- sparrot` → `sparrot/models/sparrot.glb not found`, exit 1, `git status` unchanged; `npm run pack -- speaki` → `Packed 13.5 MB …`.
- [ ] **Step 7:** `node viewer/check.mjs speaki/index.html <scratchpad>/moved.png` → exit 0; screenshot matches `before.png` by eye.
- [ ] **Step 8:** From `speaki/`: `node print/scripts/verify_exports.mjs` passes; `<blender> --background --python scripts/generate_speaki.py -- draft Front` writes `speaki/work/Front.png`.
- [ ] **Step 9:** Commit ("Move Speaki into its own folder and share the viewer").

### Task 3: Per-character settings in the page

**Files:**
- Modify: `viewer/viewer.js`, `speaki/index.html`

**Interfaces:**
- Produces: the page holds `<script type="application/json" id="settings">` with
  `{"portrait": "previews/speaki-portrait.png", "shadowless": ["Cocoa ink", "Milk glints", "Black cherry", "Cheek strokes", "Strawberry"]}`,
  placed before the model block. `pack.mjs` leaves it alone.
- Consumes: Task 2's packer.

- [ ] **Step 1:** In `viewer.js`, read the block once at start; missing or bad JSON → `{portrait: "", shadowless: []}`. Replace the material regex with `settings.shadowless.includes(name)` and the error portrait with `settings.portrait` (skip `src` when empty).
- [ ] **Step 2:** Add the block to `speaki/index.html`; `npm run pack -- speaki`.
- [ ] **Step 3:** `node viewer/check.mjs speaki/index.html <scratchpad>/settings.png` → exit 0, matches `before.png` (face print shows no shadow change).
- [ ] **Step 4:** Copy the page to the scratchpad with the settings block removed; `check.mjs` on it → `READY yes` (Review Focus 4).
- [ ] **Step 5:** Commit ("Read per-character viewer settings from the page").

### Task 4: Front page, Sparrot folder, local tools

**Files:**
- Create: `README.md` (front page), `sparrot/README.md`, `sparrot/references/.gitkeep`
- Modify: `speaki/README.md`, `speaki/work/demo-recorder/record.mjs` (not in git), memory file

- [ ] **Step 1:** Root `README.md`: title "Trickcal figures", one entry per character (Speaki: portrait thumbnail, links to its page and README; Sparrot: "in progress"), how to pack a page, and the fan disclaimer generalised to the characters here.
- [ ] **Step 2:** `speaki/README.md`: fix the viewer-source and pack lines to `../viewer/viewer.js` and `npm run pack -- speaki` from the top folder. Other links already resolve inside `speaki/`.
- [ ] **Step 3:** `sparrot/README.md`: one-paragraph placeholder; references go in `sparrot/references/`.
- [ ] **Step 4:** Recorder reads `speaki/index.html`. Update memory paths.
- [ ] **Step 5:** Check every relative link in the three READMEs resolves to a file (small Node one-liner).
- [ ] **Step 6:** Commit ("Add a front page and a folder for Sparrot").
