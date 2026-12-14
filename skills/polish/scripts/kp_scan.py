"""kp-scan: 프로젝트 하나를 설정 파일대로 검사해 AI 티 리포트를 낸다. 고치지 않는다.

Subcommands:
  scan [PROJECT] [--config FILE] [--json] [--out FILE] [--no-ui] [--no-save] [--history FILE] [--check]
        PROJECT/.korean-polish.json 의 text(글·대사) 항목은 kp-score로, ui 항목은 impeccable 결정적
        검사기(npx impeccable detect --json)로 검사하고, 지난 실행과 비교한 증감을 보여 준다.
  init [PROJECT]
        프로젝트를 훑어 설정 파일 초안을 표준 출력으로 낸다(파일은 쓰지 않는다).

`scan`은 PROJECT 안의 어떤 파일도 바꾸지 않는다. 실행 기록은 사용자 설정 폴더
(맥·리눅스 ~/.config/korean-polish/scans/, 윈도우 %APPDATA%\\korean-polish\\scans\\)에 남긴다.

Exit codes: 0 ok, 1 --check 이고 기준(fail_above)을 넘은 묶음이 있음, 2 설정·입력 오류.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kp_score as ks  # noqa: E402

CONFIG_NAME = ".korean-polish.json"
DEFAULT_UI_COMMAND = ["npx", "-y", "impeccable@4", "detect", "--json"]
NPM_REGISTRY = "https://registry.npmjs.org/"
# 윈도우에서 npx는 npx.cmd라 cmd.exe가 인자를 다시 해석한다. 이런 글자가 든 경로는 넘기지 않는다.
_CMD_META = re.compile(r'[&|<>^%!"`\r\n\x00-\x1f]')
DEFAULT_EXCLUDE = ["**/node_modules/**", "**/dist/**", "**/build/**", "**/.git/**", "**/_workspace/**"]
HISTORY_KEEP = 30
VERSION = 1


class ConfigError(Exception):
    pass


def state_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    else:
        base = Path.home() / ".config"
    return base / "korean-polish" / "scans"


def history_path(project: Path, name: str) -> Path:
    slug = re.sub(r"[^\w.-]+", "-", name or project.name).strip("-") or "project"
    h = hashlib.sha1(str(project.resolve()).encode("utf-8")).hexdigest()[:8]
    return state_dir() / f"{slug}-{h}.json"


def load_config(project: Path, path: str | None) -> tuple[dict, Path]:
    p = Path(path) if path else project / CONFIG_NAME
    if not p.is_file():
        raise ConfigError(f"설정 파일이 없습니다: {p}\n  초안 만들기: kp_scan.py init {project}")
    try:
        cfg = json.loads(p.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise ConfigError(f"설정 파일 JSON 오류: {p}: {e}") from e
    if not isinstance(cfg, dict):
        raise ConfigError("설정 파일 최상위는 객체여야 합니다")
    for key in ("text", "ui"):
        v = cfg.get(key, [])
        if isinstance(v, dict):
            v = [v]
        if not isinstance(v, list) or not all(isinstance(x, dict) and x.get("paths") for x in v):
            raise ConfigError(f"'{key}'는 paths가 있는 객체들의 목록이어야 합니다")
        cfg[key] = v
    for t in cfg["text"]:
        ro = t.get("run_on")
        if ro is not None and ro != "auto" and ro not in ks.RUN_ON_PROFILES:
            raise ConfigError(f"text[].run_on 은 auto, {', '.join(ks.RUN_ON_PROFILES)} 중 하나여야 합니다: {ro}")
    if not cfg["text"] and not cfg["ui"]:
        raise ConfigError("검사할 'text'나 'ui' 항목이 없습니다")
    return cfg, p


def _rel(project: Path, p: str) -> str:
    try:
        return Path(p).resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        return p


def _top_items(r: dict, n: int = 3) -> list:
    its = [i for i in r["items"] if i["weight"] and i["score"] and i["hit_count"]]
    its.sort(key=lambda i: -(i["score"] * i["weight"]))
    return [{"key": i["key"], "label": i["label"], "score": i["score"], "hits": i["hit_count"],
             "first": (i["hits"][0] if i["hits"] else None)} for i in its[:n]]


def _run_on(r: dict) -> dict | None:
    """쉼표로 길게 이어 쓴 줄: 줄 번호와 처방."""
    it = next((i for i in r["items"] if i["key"] == "comma_run_on"), None)
    if not it or not it["hits"]:
        return None
    fix = it["hits"][0].get("rule", "").rsplit("→", 1)[-1].strip()
    return {"lines": [h["line"] for h in it["hits"]], "fix": fix, "first": it["hits"][0]}


def scan_text(project: Path, entry: dict, exclude: list) -> dict:
    name = entry.get("name") or ", ".join(entry["paths"])
    paths = ks.expand_paths(entry["paths"], project, exclude + entry.get("exclude", []))
    mode = entry.get("mode", "text")
    out = {"name": name, "mode": mode, "files": len(paths), "fail_above": entry.get("fail_above")}
    if not paths:
        out.update(status="empty", total=None, grade=ks.grade(None))
        return out
    if mode == "lines":
        rep = ks.lines_from_paths(paths, entry.get("json_keys"), entry.get("group", "file"), entry.get("label_key"))
        out.update(status="ok", total=rep["total"], grade=rep["grade"], cross_similar_rate=rep["cross_similar_rate"],
                   groups=[{k: g[k] for k in ("group", "lines", "score", "intra_overlap", "cross_similar", "top_opener",
                                              "top_closer", "punct", "repeated_phrases")} for g in rep["groups"]],
                   shared_phrases=rep["shared_phrases"][:10], cross_pairs=rep["cross_pairs"][:6])
    else:
        results, errors = [], []
        for p in paths:
            try:
                doc = ks.load_doc(p, kind=entry.get("kind"), json_keys=entry.get("json_keys"))
                results.append(ks.score_doc(doc, entry.get("genre"), entry.get("lang", "auto"), bool(entry.get("kiwi")),
                                            entry.get("run_on")))
            except ks.InputError as e:
                errors.append({"path": _rel(project, p), "error": str(e)})
        ag = ks.aggregate(results)
        out.update(status="ok", total=ag["total"], grade=ag["grade"], errors=errors,
                   file_results=[{"path": _rel(project, r["path"]), "lang": r["lang"], "total": r["total"],
                                  "grade": r["grade"], "units": r["units"], "top": _top_items(r), "run_on": _run_on(r)}
                                 for r in results])
    fa = entry.get("fail_above")
    out["over"] = bool(fa is not None and out["total"] is not None and out["total"] > fa)
    return out


_IMPECCABLE_SPEC = re.compile(r"^impeccable(?:@(?:latest|\d+(?:\.\d+){0,2}))?$")


def _is_impeccable(cmd: list) -> bool:
    """신뢰하지 않는 설정에서 허용하는 명령은 정확히 `npx -y impeccable[@버전] detect --json` 하나뿐이다.
    (`./npx`처럼 저장소 안 파일을 가리키거나 `-p 다른패키지` 같은 플래그를 끼우는 것을 막는다.)"""
    cmd = [str(c) for c in cmd]
    return (len(cmd) == 5 and cmd[0] == "npx" and cmd[1] == "-y" and bool(_IMPECCABLE_SPEC.match(cmd[2]))
            and cmd[3:] == ["detect", "--json"])


def scan_ui(project: Path, entry: dict, trust_command: bool = False) -> dict:
    name = entry.get("name") or ", ".join(entry["paths"])
    cmd = list(entry.get("command") or DEFAULT_UI_COMMAND)
    out = {"name": name, "paths": entry["paths"], "fail_above": entry.get("fail_above"), "command": " ".join(cmd)}
    if not trust_command and not _is_impeccable(cmd):
        # 남이 만든 저장소의 설정 파일이 임의 명령을 돌리지 못하게 막는다.
        out.update(status="skipped", message="설정의 command가 'npx … impeccable …'이 아닙니다. 믿을 수 있는 설정이면 "
                                             "--trust-config-command 로 실행하세요.")
        return out
    root = project.resolve()
    paths, bad = [], []
    for p in (str(x) for x in entry["paths"]):
        full = (root / p).resolve()
        if (p.startswith("-") or not (full == root or root in full.parents) or not full.exists()
                or _CMD_META.search(str(full))):
            bad.append(p)
        else:
            paths.append(str(full))
    if bad:
        out.update(status="skipped", message=f"없는 경로, '-'로 시작하거나 프로젝트 밖을 가리키는 경로, 특수문자(&|<>^%!\")가 든 경로는 쓸 수 없습니다: {', '.join(bad)}")
        return out
    exe = shutil.which(cmd[0])
    if not exe:
        out.update(status="skipped", message=f"'{cmd[0]}'을 찾지 못했습니다 (Node.js 18.19+ 필요). UI 검사를 건너뜁니다.")
        return out
    try:
        # 프로젝트 폴더에서 npx를 돌리면 그 저장소의 node_modules/.bin·.npmrc가 실행할 것을 정한다.
        # 중립 폴더에서 돌리고 레지스트리를 고정한다(믿는 설정이면 그대로 둔다).
        env = dict(os.environ)
        cwd = project
        if not trust_command:
            cwd = state_dir()
            cwd.mkdir(parents=True, exist_ok=True)
            env["npm_config_registry"] = NPM_REGISTRY
        proc = subprocess.run([exe] + cmd[1:] + ["--"] + paths, cwd=cwd, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=entry.get("timeout", 600))
    except subprocess.TimeoutExpired:
        out.update(status="error", message="impeccable 검사가 시간 안에 끝나지 않았습니다")
        return out
    try:
        findings = json.loads(proc.stdout or "[]")
        if not isinstance(findings, list):
            raise ValueError("not a list")
    except ValueError:
        out.update(status="error", message=f"impeccable 출력을 읽지 못했습니다 (exit {proc.returncode}): "
                                           f"{(proc.stderr or proc.stdout).strip()[:300]}")
        return out
    by_rule = Counter(f.get("antipattern", "?") for f in findings)
    names = {f.get("antipattern", "?"): f.get("name", "") for f in findings}
    out.update(status="ok" if proc.returncode in (0, 2) else "partial", total=len(findings),
               by_category=dict(Counter(f.get("category", "?") for f in findings).most_common()),
               by_rule=[{"rule": r, "name": names[r], "count": c} for r, c in by_rule.most_common()],
               by_file=[{"path": _rel(project, p), "count": c}
                        for p, c in Counter(f.get("file", "?") for f in findings).most_common(10)],
               samples=[{"rule": f.get("antipattern"), "path": _rel(project, f.get("file", "")), "line": f.get("line"),
                         "snippet": f.get("snippet")} for f in findings[:10]])
    if proc.returncode == 1:
        out["message"] = (proc.stderr or "").strip()[:300]
    fa = entry.get("fail_above")
    out["over"] = bool(fa is not None and out["total"] > fa)
    return out


def _snapshot(report: dict) -> dict:
    return {
        "time": report["time"],
        "text": {t["name"]: {"total": t.get("total"),
                             "files": {f["path"]: f["total"] for f in t.get("file_results", [])},
                             "groups": {g["group"]: g["score"] for g in t.get("groups", [])}}
                 for t in report["text"]},
        "ui": {u["name"]: {"total": u.get("total"), "rules": {r["rule"]: r["count"] for r in u.get("by_rule", [])}}
               for u in report["ui"] if u.get("status") in ("ok", "partial")},
    }


def _d(a, b):
    return None if a is None or b is None else round(a - b, 1)


def attach_delta(report: dict, prev: dict | None) -> None:
    report["previous"] = prev["time"] if prev else None
    if not prev:
        return
    for t in report["text"]:
        pt = prev.get("text", {}).get(t["name"])
        if not pt:
            continue
        t["delta"] = _d(t.get("total"), pt.get("total"))
        for f in t.get("file_results", []):
            f["delta"] = _d(f["total"], pt.get("files", {}).get(f["path"]))
        for g in t.get("groups", []):
            g["delta"] = _d(g["score"], pt.get("groups", {}).get(g["group"]))
    for u in report["ui"]:
        pu = prev.get("ui", {}).get(u["name"])
        if not pu or u.get("total") is None:
            continue
        u["delta"] = u["total"] - (pu.get("total") or 0)
        for r in u.get("by_rule", []):
            r["delta"] = r["count"] - pu.get("rules", {}).get(r["rule"], 0)
        u["gone_rules"] = [r for r in pu.get("rules", {}) if r not in {x["rule"] for x in u.get("by_rule", [])}]


def run_scan(project: Path, config: str | None = None, ui: bool = True, history: str | None = None,
             save: bool = True, now: str | None = None, trust_command: bool = False) -> dict:
    cfg, cfg_path = load_config(project, config)
    exclude = DEFAULT_EXCLUDE + list(cfg.get("exclude", []))
    report = {"tool": "kp-scan", "version": VERSION, "project": cfg.get("name") or project.resolve().name,
              "root": str(project.resolve()), "config": str(cfg_path),
              "time": now or _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
              "text": [scan_text(project, e, exclude) for e in cfg["text"]],
              "ui": [scan_ui(project, e, trust_command) if ui else {"name": e.get("name") or ", ".join(e["paths"]), "status": "skipped",
                                                      "message": "--no-ui"} for e in cfg["ui"]]}
    hp = Path(history) if history else history_path(project, cfg.get("name", ""))
    hist = {"project": str(project.resolve()), "runs": []}
    if hp.is_file():
        try:
            hist = json.loads(hp.read_text(encoding="utf-8"))
        except ValueError:
            pass
    attach_delta(report, hist["runs"][-1] if hist.get("runs") else None)
    report["history"] = str(hp)
    if save:
        hist.setdefault("runs", []).append(_snapshot(report))
        hist["runs"] = hist["runs"][-HISTORY_KEEP:]
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
    report["over"] = [x["name"] for x in report["text"] + report["ui"] if x.get("over")]
    return report


def _delta_str(d, unit="") -> str:
    if d is None:
        return ""
    if d == 0:
        return "  (변화 없음)"
    return f"  ({'+' if d > 0 else ''}{d:g}{unit})"


def fmt_report(r: dict) -> str:
    since = f", 지난 실행 {r['previous'][:16].replace('T', ' ')} 대비" if r.get("previous") else ", 첫 실행"
    out = [f"슬롭 검사: {r['project']}  ({r['time'][:16].replace('T', ' ')}{since})",
           "점수는 0~100, 높을수록 AI 티가 짙음. 고치지 않고 리포트만 냅니다."]
    if r["text"]:
        out.append("\n[글]")
    for t in r["text"]:
        flag = "  ⚠ 기준 초과" if t.get("over") else ""
        fa = f", 기준 {t['fail_above']:g}" if t.get("fail_above") is not None else ""
        out.append(f"  {t['name']} ({t['files']}개 파일{fa}): {ks._num(t.get('total'))} ({t['grade']})"
                   f"{_delta_str(t.get('delta'))}{flag}")
        for f in sorted(t.get("file_results", []), key=lambda x: -(x["total"] or 0))[:8]:
            tops = ", ".join(f"{i['label']} {i['hits']}" for i in f["top"])
            out.append(f"    {f['path']:<40} {ks._num(f['total']):>5}{_delta_str(f.get('delta'))}" + (f"   주요: {tops}" if tops else ""))
            if f["top"] and f["top"][0]["first"]:
                h = f["top"][0]["first"]
                out.append(f"      예) {h['line']}:{h['col']}{' #' + h['data_id'] if h.get('data_id') else ''}  {h['text']}")
            ro = f.get("run_on")
            if ro:
                ls = ", ".join(str(x) for x in ro["lines"][:10]) + (" …" if len(ro["lines"]) > 10 else "")
                out.append(f"      쉼표로 길게 이어 쓴 줄 {len(ro['lines'])}개 ({ls}번 줄) → {ro['fix']}")
        for g in t.get("groups", []):
            out.append(f"    {g['group']} ({g['lines']}줄): {g['score']:.0f}{_delta_str(g.get('delta'))} · 캐릭터 안 겹침 "
                       f"{g['intra_overlap']:.0%} · 캐릭터 간 유사 {g['cross_similar']:.0%} · 시작어 '{g['top_opener']['text']}'"
                       f" {g['top_opener']['count']}줄 · 맺음말 '{g['top_closer']['text']}' {g['top_closer']['count']}줄"
                       f" · 느낌표 {g['punct'].get('!', 0):.0%}")
        if t.get("shared_phrases"):
            out.append("    여러 캐릭터 공통 표현: " + ", ".join(f"'{p}'" for p, _ in t["shared_phrases"][:6]))
        for e in t.get("errors", []):
            out.append(f"    읽기 실패: {e['path']}: {e['error']}")
    if r["ui"]:
        out.append("\n[UI] impeccable")
    for u in r["ui"]:
        if u.get("status") not in ("ok", "partial"):
            out.append(f"  {u['name']}: 건너뜀 — {u.get('message', '')}")
            continue
        cats = " · ".join(f"{k} {v}" for k, v in u["by_category"].items())
        flag = "  ⚠ 기준 초과" if u.get("over") else ""
        out.append(f"  {u['name']}: {u['total']}건" + (f" ({cats})" if cats else "") + _delta_str(u.get("delta"), "건") + flag)
        for rr in u["by_rule"][:8]:
            out.append(f"    {rr['rule']:<28} {rr['count']:>3}{_delta_str(rr.get('delta'))}")
        if u.get("gone_rules"):
            out.append("    사라진 패턴: " + ", ".join(u["gone_rules"]))
    out.append(f"\n기록: {r['history']}")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# init: suggest a config (stdout only)
# ---------------------------------------------------------------------------

UI_EXTS = {".tsx", ".jsx", ".vue", ".svelte", ".css", ".scss"}


def suggest_config(project: Path) -> dict:
    html, md, js, xml, ui_dirs = [], [], [], [], Counter()
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in ks.SKIP_DIRS and not d.startswith(".")]
        rel_root = Path(root).relative_to(project).as_posix()
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            rel = f"{rel_root}/{f}" if rel_root != "." else f
            if ext in UI_EXTS or ext in (".html", ".htm"):
                ui_dirs[rel.split("/")[0] if "/" in rel else "."] += 1
            if ext not in (".html", ".htm", ".md", ".json", ".xml"):
                continue
            try:
                raw = (Path(root) / f).read_text(encoding="utf-8-sig")[:200000]
            except (OSError, UnicodeDecodeError):
                continue
            hangul = len(ks._HANGUL.findall(raw))
            if ext in (".html", ".htm"):
                if hangul >= 50:
                    html.append(rel)
            elif ext == ".md":
                if hangul >= 200 and not rel.startswith(("docs/superpowers", "CHANGELOG")):
                    md.append(rel)
            elif ext == ".json" and hangul >= 30 and not f.startswith(("package", "tsconfig")):
                js.append(rel)
            elif ext == ".xml" and "res/values" in rel and hangul >= 10:
                xml.append(rel)
    text = []
    if html:
        text.append({"name": "HTML 문서", "paths": html[:20]})
    if md:
        text.append({"name": "마크다운 글", "paths": md[:20]})
    if js:
        text.append({"name": "JSON 문구·대사", "paths": js[:20],
                     "_comment": "대사 묶음이면 mode: lines, json_keys: [대사가 든 키], label_key: name 을 넣으세요"})
    if xml:
        text.append({"name": "앱 문구(strings.xml)", "paths": xml[:20]})
    cfg = {"name": project.resolve().name, "text": text}
    if ui_dirs:
        cfg["ui"] = [{"name": "UI", "paths": [d for d, _ in ui_dirs.most_common(3)]}]
    return cfg


def main(argv: list[str] | None = None) -> int:
    ks._utf8_stdio()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("scan", "init", "-h", "--help"):
        argv = ["scan"] + argv
    ap = argparse.ArgumentParser(prog="kp-scan", description="프로젝트의 글·UI AI 티 리포트 (고치지 않음)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("project", nargs="?", default=".")
    s.add_argument("--config")
    s.add_argument("--json", action="store_true")
    s.add_argument("--out", help="JSON 리포트를 이 파일에도 저장")
    s.add_argument("--no-ui", action="store_true", help="impeccable UI 검사 건너뜀")
    s.add_argument("--no-save", action="store_true", help="실행 기록을 남기지 않음")
    s.add_argument("--history", help="실행 기록 파일 경로")
    s.add_argument("--check", action="store_true", help="fail_above 를 넘은 묶음이 있으면 exit 1")
    s.add_argument("--trust-config-command", action="store_true",
                   help="설정 파일의 ui[].command 가 impeccable 이 아니어도 실행 (믿을 수 있는 설정일 때만)")
    i = sub.add_parser("init")
    i.add_argument("project", nargs="?", default=".")
    a = ap.parse_args(argv)
    project = Path(a.project)
    if not project.is_dir():
        print(f"프로젝트 폴더가 없습니다: {project}", file=sys.stderr)
        return 2
    if a.cmd == "init":
        print(json.dumps(suggest_config(project), ensure_ascii=False, indent=2))
        return 0
    try:
        rep = run_scan(project, a.config, ui=not a.no_ui, history=a.history, save=not a.no_save,
                       trust_command=a.trust_config_command)
    except (ConfigError, ks.InputError) as e:
        print(str(e), file=sys.stderr)
        return 2
    js = json.dumps(rep, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(js, encoding="utf-8")
    print(js if a.json else fmt_report(rep))
    return 1 if a.check and rep["over"] else 0


if __name__ == "__main__":
    sys.exit(main())
