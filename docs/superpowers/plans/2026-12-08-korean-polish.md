# korean-polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A public Claude Code plugin whose `/polish` command humanizes Korean text with the bundled upstream humanizer, then polishes it with Gemini, then reverts any content drift.

**Architecture:** Repo root mirrors upstream `epoko77-ai/im-not-ai` layout (`skills/`, `agents/`, `scripts/` copied verbatim, so upstream's root-relative paths keep working) plus a new `skills/polish/` skill with two helpers: a Python finder (bash) and a stdlib-only Gemini client (Python).

**Tech Stack:** Claude Code plugin (plugin.json + marketplace.json), Python 3 stdlib (`urllib`, `json`, `unittest`), bash (Git Bash on Windows).

**Spec:** `docs/superpowers/specs/2026-12-08-korean-polish-design.md`

## Global Constraints

- Python stdlib only. No `pip install` anywhere.
- Upstream files copied unchanged from `epoko77-ai/im-not-ai` @ `382d899` (v2.4.8); keep upstream MIT LICENSE text and copyright.
- Key lookup order: env `GEMINI_API_KEY` → `%APPDATA%\korean-polish\config.json` (Windows) / `~/.config/korean-polish/config.json` (others). Config shape `{"api_key": str, "model": str}`.
- The key is never printed by any script (mask as `AIza…last4`).
- All user-facing messages from scripts and the skill are Korean.
- Repo `jhseoeo/korean-polish`, public. Plugin name and marketplace name both `korean-polish`.

## Review Focus

- Windows `python3` is the Microsoft Store stub (exits 9009 / prints store message) → finder must skip it and try `python`, `py -3`.
- Input/output with Korean + em-dash on a cp949 console → scripts must not crash (`PYTHONUTF8=1` and `sys.stdout.reconfigure(encoding="utf-8")`).
- Gemini returns 200 with no text (safety block, `finishReason` SAFETY/RECITATION) → clear Korean error, non-zero exit, no empty output file.
- Long input (≈10k chars) → request must set `maxOutputTokens` high enough; a `MAX_TOKENS` finish is an error, not a silently truncated file.
- Key pasted with surrounding whitespace/quotes → stripped before saving.

---

### Task 1: Plugin scaffold + vendored humanizer

**Files:**
- Create: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `LICENSE`, `UPSTREAM.txt`, `.gitignore`
- Copy verbatim from upstream clone: `skills/humanize`, `skills/humanize-korean`, `skills/humanize-redo`, `skills/humanize-scan`, `agents/*.md`, `scripts/*.py`

- [ ] **Step 1:** `git init`; copy upstream dirs; drop `__pycache__`.
- [ ] **Step 2:** plugin.json: name `korean-polish`, version `0.1.0`, Korean description, `license: MIT`, repository URL. marketplace.json: name `korean-polish`, one plugin `source: "./"`.
- [ ] **Step 3:** LICENSE = upstream MIT text + a second copyright line for this repo. UPSTREAM.txt = source URL, commit, version, list of copied dirs, "do not edit; replace on update".
- [ ] **Step 4: Verify** `claude plugin validate .` → passes. Smoke: `PYTHONUTF8=1 python3 scripts/prepare_monolith_input.py --run-dir <tmp>/_workspace/t --genre 칼럼` on a sample Korean text file → exits 0 and writes `00_metrics.json` with `route_hint`.
- [ ] **Step 5:** Commit `chore: vendor humanize-korean v2.4.8 as plugin`.

### Task 2: Python finder

**Files:** Create `skills/polish/scripts/find_python.sh`; Test `tests/test_find_python.sh`

**Interfaces:** Produces: `bash find_python.sh` → stdout one line, the working command (`python3` | `python` | `py -3`), exit 0; none found → Korean install guide on stderr, exit 1.

- [ ] **Step 1: Failing tests** (fake `PATH` dirs with stub executables):
  - only a `python3` stub that prints "Python was not found; run without arguments to install from the Microsoft Store" and exits 9009, plus a real `python` → prints `python`.
  - nothing on PATH → exit 1, stderr contains `python.org`.
  - real `python3` present → prints `python3`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement: for each candidate, accept only if `<cmd> -c "import sys; print(sys.version_info[0])"` prints `3`.
- [ ] **Step 4:** Run → PASS. Commit `feat: find usable python on windows/mac/linux`.

### Task 3: Gemini client

**Files:** Create `skills/polish/scripts/gemini_polish.py`; Test `tests/test_gemini_polish.py` (unittest, urllib mocked)

**Interfaces:** Produces CLI:
- `gemini_polish.py setup-key` — reads key from stdin, strips whitespace/quotes, saves config, prints masked key.
- `gemini_polish.py status` — prints `key: set (AIza…abcd, from env|config)` or `key: missing`, and model.
- `gemini_polish.py polish --in A --out B [--model M]` — exit 0 and writes B; failure → Korean message on stderr, exit 2 (key problem), 3 (quota/rate after retries), 4 (blocked/truncated/empty), 1 (other); B not written on failure.
Functions: `config_path() -> Path`, `load_key() -> tuple[str|None, str]` (key, source), `build_request(text: str, model: str) -> dict`, `extract_text(resp: dict) -> str` (raises `PolishError(code, msg)`).

- [ ] **Step 1: Failing tests:**
  - `config_path` uses `APPDATA` when `os.name == "nt"`, else `~/.config/korean-polish/config.json`.
  - env key wins over config; missing both → `(None, "missing")`.
  - `setup-key` with `'  "AIzaXYZ1234"\n'` saves `AIzaXYZ1234`; output contains `1234` but not `AIzaXYZ`.
  - `extract_text` joins `candidates[0].content.parts[*].text`; `finishReason` `SAFETY` → code 4; `MAX_TOKENS` → code 4; no candidates → code 4.
  - HTTP 429 twice then 200 → succeeds (retry with backoff, max 4 tries, sleep patched); 400 `API_KEY_INVALID` / 403 → code 2.
  - `build_request` contains the system instruction and `generationConfig.maxOutputTokens >= 32768`, `temperature` ≤ 0.7.
- [ ] **Step 2:** Run `python3 -m unittest tests/test_gemini_polish.py` → FAIL.
- [ ] **Step 3:** Implement. POST `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`, key in `x-goog-api-key` header (not URL). Default model: newest stable Gemini Pro id confirmed from Google's model docs at build time. System instruction (exact intent): "You are a native Korean editor. Rewrite the text into natural, fluent Korean prose. Keep every fact, number, name, quotation and claim. Do not add or remove information. Keep paragraph breaks and markdown. Output only the rewritten text." (written in Korean in the file).
- [ ] **Step 4:** Run → PASS. Commit `feat: stdlib gemini polish client`.

### Task 4: `/polish` skill

**Files:** Create `skills/polish/SKILL.md`

- [ ] **Step 1:** Frontmatter: `name: polish`, Korean description with triggers ("제미나이로 다듬어줘", "윤문하고 다듬어줘", "/polish"), `argument-hint`.
- [ ] **Step 2:** Body, the six phases from the spec: Python check (`find_python.sh`; substitute the found command wherever humanize-korean says `python3`; always prefix `PYTHONUTF8=1`) → key check (`status`; if missing guide to https://aistudio.google.com/apikey, then `setup-key` via stdin — never put the key on a command line) → run humanize-korean procedure (skip on `--skip-humanize`, input then goes to `_workspace/{run_id}/final.md` directly) → `polish --in final.md --out 06_gemini.md` → fidelity check (content anchors + `verify_gates.py` numbers; revert drifted sentences; write `final_polished.md`) → report. Exit-code table from Task 3 mapped to what to tell the user.
- [ ] **Step 3: Verify** with the plugin loaded locally (`claude --plugin-dir .`): `/polish` appears; run on a sample with a real key → `final_polished.md` exists and report printed.
- [ ] **Step 4:** Commit `feat: /polish skill`.

### Task 5: README + publish

**Files:** Create `README.md`

- [ ] **Step 1:** Korean, Windows-first: install Python (python.org, check "Add python.exe to PATH"), install Claude Code, two `/plugin` commands, get Gemini key, usage examples, where the key is stored, update/uninstall, credit to upstream.
- [ ] **Step 2:** `gh repo create jhseoeo/korean-polish --public --source . --push`.
- [ ] **Step 3: Verify** in a temp dir: `/plugin marketplace add jhseoeo/korean-polish` + install succeeds (or `claude plugin` CLI equivalent).
