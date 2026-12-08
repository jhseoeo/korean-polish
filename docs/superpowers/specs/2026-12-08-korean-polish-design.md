# korean-polish — design

## Intent

Gemini writes more natural Korean than Claude. The user wants one Claude Code skill that
takes AI-written Korean text, runs the existing humanizer (`humanize-korean`, AI-tell removal),
then has Gemini polish the whole text, without changing its content.

It must be usable by **non-developers on Windows** running Claude Code. They will be told to
install Python; nothing else should be required.

## Goals

- One plugin, installed with two commands:
  `/plugin marketplace add jhseoeo/korean-polish` → `/plugin install korean-polish@korean-polish`.
- One entry command `/polish <text or file>`: humanize → Gemini polish → content-fidelity check → report.
- The humanizer is bundled in the plugin (skills, sub-agents, scripts), not a separate install.
- Works on Windows (Git Bash, which Claude Code on Windows already requires), macOS, Linux.

## Non-goals

- claude.ai / Claude Desktop chat support (sandbox network blocks the Gemini API).
- Translation, adding or removing content, rewriting structure.
- Modifying the upstream humanizer's logic.

## Anti-goals

- Gemini silently adds or drops facts, numbers, names, or claims. Fidelity beats fluency.
- The API key ends up in the repo, the run folder, or the conversation transcript more than once.
- Setup that needs a terminal command beyond installing Python.

## Constraints

- Python stdlib only (upstream scripts already are). No `pip install`.
- Windows: `python3` is often missing or a Microsoft Store stub; Korean console is cp949
  (upstream `console.py` already hardens output).
- Upstream: `epoko77-ai/im-not-ai`, MIT. Keep LICENSE and attribution.
- Public GitHub repo under `jhseoeo` (private would need GitHub login on every user's PC).

## Approaches

- **A. Plugin bundling upstream unchanged + new `/polish` skill — chosen.** Only way a
  non-developer gets sub-agents installed in one step; upstream updates are a folder swap.
- B. Edit upstream `humanize-korean/SKILL.md` to add a Gemini phase — rejected: patching a
  31KB procedure in many places, re-merged on every upstream release.
- C. Gemini replaces the humanizer — rejected: loses the measured AI-tell detection, and nothing
  would catch Gemini's own tells.

## Design

```
korean-polish/
  .claude-plugin/plugin.json, marketplace.json
  skills/humanize, humanize-korean, humanize-redo, humanize-scan   ← upstream, unchanged
  agents/humanize-*.md                                             ← upstream, unchanged
  scripts/*.py (runtime subset)                                    ← upstream, unchanged
  skills/polish/SKILL.md                                           ← new
  skills/polish/scripts/gemini_polish.py                           ← new (stdlib urllib)
  skills/polish/scripts/find_python.sh                             ← new
  UPSTREAM.txt, LICENSE (MIT, both copyrights), README.md (Korean, Windows-first install guide)
```

`/polish` flow:

1. **Python check** — `find_python.sh` tries `python3`, `python`, `py -3`, rejecting the Store
   stub; prints the working command. Missing → Korean install guide (python.org, "Add to PATH").
   All later script calls use that command with `PYTHONUTF8=1`. Where upstream instructions say
   `python3`, `/polish` tells Claude to substitute the found command.
2. **API key check** — env `GEMINI_API_KEY`, else plaintext `config.json` in the user folder:
   Windows `%APPDATA%\korean-polish\config.json`, macOS/Linux `~/.config/korean-polish/config.json`
   (`{"api_key": ..., "model": ...}`; user-approved, same trade-off as gh/gcloud).
   Missing → guide to AI Studio key issuance; user pastes key; script saves it (never echoed back).
3. **Humanize** — run the bundled `humanize-korean` procedure on the input (its own route
   light/standard/heavy). Output: `_workspace/{run_id}/final.md`. Option `--skip-humanize`
   to polish only.
4. **Gemini polish** — `gemini_polish.py --in final.md --out 06_gemini.md`. Prompt: polish to
   natural Korean, keep every fact/number/name/claim, keep paragraph count and markdown, no
   additions, output text only. Model configurable (`--model` / config), default = current best
   Gemini Pro model, checked against `models.list` at build time. Retries on 429/5xx; clear
   Korean error on 400/403 (bad key) and quota.
5. **Fidelity check** — Claude compares the humanized text with `06_gemini.md` using the
   upstream content-anchor rule (core nouns/numbers/names must survive), plus upstream
   `verify_gates.py` for numbers. Lost or added content is reverted sentence by sentence.
   Result `final_polished.md`.
6. **Report** — status line, final text, 3–5 notable Gemini edits, any reverted sentences.

## Decided by the user

- Gemini via API key; per-user key.
- Approach A; humanizer bundled inside.
- Windows non-developer users install Python themselves.
- Public repo.

## Builder's calls (marked)

- Repo/plugin name `korean-polish`, command `/polish`, location `~/Programming/Side-Project/korean-polish`.
- Vendor latest upstream (v2.4.8 @ 382d899), not the older v2.3.2 copy in myWrtn.
- Key stored in a per-user config file rather than asking users to set Windows env vars.
- Default Gemini model and prompt wording.

## Revision 2026-12-08 — genre profiles (v0.2.0)

Why: résumés and other bullet-style documents break under humanize-korean's prose rules
(sentence-length mixing, ending variation). User chose per-genre profiles over a new humanizer.

- `skills/polish/genres/{id}.md`: header (`names`, `family`, `humanize: full|skip`,
  `humanize_genre`, `tells: common|none`, `polish: yes|refuse`) + Korean rules appended to the
  Gemini system instruction. 20 genres in 5 families (prose / bullet / practical / fiction / legal).
- `humanize: full` genres run humanize-korean with the mapped upstream genre; `skip` genres go
  straight to Gemini with `_common-tells.md` (format-independent taxonomy items: A, B-1/2, D, F, I-6/7, J).
- `legal` is refused (exit 6). `check-structure` (exit 5) enforces identical HTML tags/attributes
  or markdown block skeleton; mismatches are reverted to the input.
- Default model changed to `gemini-4-hydrogen` (free tier; earlier `gemini-3.8-flash` call was based on a
  misread of the models page — Gemini 4 models are Stable). `gemini-4-argon` is deprecated and routes to
  `gemini-4-carbon` from 2026-12-15; carbon is the recommended paid model.
