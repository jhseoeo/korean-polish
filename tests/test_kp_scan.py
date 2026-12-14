import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "tests" / "samples"
sys.path.insert(0, str(ROOT / "skills" / "polish" / "scripts"))
import kp_scan as kc  # noqa: E402

FAKE_IMPECCABLE = r'''
import json, sys, pathlib
args = [a for a in sys.argv[1:] if a != "--"]
n = int(pathlib.Path(args[0]).read_text()) if len(args) > 1 else 2
paths = args[1:] if len(args) > 1 else args
rules = ["side-tab", "gradient-text", "overused-font"]
print(json.dumps([{"antipattern": rules[i % 3], "name": rules[i % 3], "category": "slop", "severity": "warning",
                   "file": str(pathlib.Path(paths[0]).resolve() / "index.html"), "line": i + 1, "snippet": "x"}
                  for i in range(n)]))
sys.exit(2 if n else 0)
'''


def tree_digest(d: Path) -> str:
    h = hashlib.sha1()
    for p in sorted(d.rglob("*")):
        h.update(str(p.relative_to(d)).encode())
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.proj = self.tmp / "proj"
        (self.proj / "resume").mkdir(parents=True)
        (self.proj / "web").mkdir()
        shutil.copy(SAMPLES / "ko" / "ai_resume.html", self.proj / "resume" / "resume.html")
        shutil.copytree(SAMPLES / "lines", self.proj / "characters", ignore=shutil.ignore_patterns("README*"))
        (self.proj / "web" / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
        (self.proj / "node_modules" / "x").mkdir(parents=True)
        (self.proj / "node_modules" / "x" / "a.html").write_text("<p>무시돼야 하는 파일입니다. 이건 아닙니다.</p>", encoding="utf-8")
        fake = self.tmp / "fake_impeccable.py"
        fake.write_text(FAKE_IMPECCABLE, encoding="utf-8")
        self.count = self.tmp / "n.txt"
        self.count.write_text("2", encoding="utf-8")
        self.cfg = {
            "name": "demo",
            "text": [
                {"name": "이력서", "paths": ["resume/*.html", "**/*.html"], "genre": "resume", "fail_above": 35},
                {"name": "대사", "paths": ["characters/*/character.json"], "mode": "lines", "json_keys": ["lines"],
                 "label_key": "name"},
            ],
            "ui": [{"name": "웹", "paths": ["web"], "command": [sys.executable, str(fake), str(self.count)]}],
        }
        self.write_cfg()
        self.hist = self.tmp / "hist.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_cfg(self):
        (self.proj / ".korean-polish.json").write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")

    def scan(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = kc.main(["scan", str(self.proj), "--history", str(self.hist), "--trust-config-command", *extra])
        return code, out.getvalue(), err.getvalue()

    def test_first_and_second_run_delta(self):
        code, out, _ = self.scan("--json")
        self.assertEqual(code, 0)
        r = json.loads(out)
        self.assertIsNone(r["previous"])
        resume = r["text"][0]
        self.assertEqual(resume["files"], 2)  # resume.html + web/index.html, node_modules skipped
        self.assertTrue(resume["over"])
        self.assertEqual(r["text"][1]["mode"], "lines")
        self.assertEqual({g["group"] for g in r["text"][1]["groups"]}, {"까망", "몽실", "토리"})
        self.assertEqual(r["ui"][0]["total"], 2)
        self.assertEqual(r["ui"][0]["by_file"][0]["path"], "web/index.html")
        # second run: resume fixed, UI got worse
        shutil.copy(SAMPLES / "ko" / "human_resume.html", self.proj / "resume" / "resume.html")
        self.count.write_text("5", encoding="utf-8")
        code, out, _ = self.scan("--json")
        r2 = json.loads(out)
        self.assertIsNotNone(r2["previous"])
        self.assertLess(r2["text"][0]["delta"], -20)
        self.assertEqual(r2["ui"][0]["delta"], 3)
        self.assertEqual(r2["text"][1]["delta"], 0)
        hist = json.loads(self.hist.read_text(encoding="utf-8"))
        self.assertEqual(len(hist["runs"]), 2)

    def test_human_report_and_check(self):
        code, out, _ = self.scan()
        self.assertEqual(code, 0)
        self.assertIn("슬롭 검사: demo", out)
        self.assertIn("기준 초과", out)
        self.assertIn("까망", out)
        self.assertIn("side-tab", out)
        code, _, _ = self.scan("--check")
        self.assertEqual(code, 1)
        self.assertIn("변화 없음", self.scan()[1])

    def test_comma_run_on_lines_in_report_by_genre(self):
        (self.proj / "notes").mkdir()
        (self.proj / "notes" / "plugins.md").write_text(
            "# 사이드 프로젝트\n\n- 짧은 항목\n- 프로젝트마다 만들던 하네스 부품을 플러그인으로 분리해 재사용. clflmgr(첫 시도는 경고로 막고 "
            "재시도는 통과시키는 소프트 게이트 훅), korean-polish(한글 AI 티 윤문, im-not-ai 기반), claudeer(세션이 멈추면 "
            "폰으로 알리는 마스코트).\n", encoding="utf-8")
        self.cfg["text"] = [{"name": "문서", "paths": ["notes/*.md"], "genre": "tech-doc"},
                            {"name": "에세이로 보면", "paths": ["notes/*.md"], "genre": "essay"},
                            {"name": "끔", "paths": ["notes/*.md"], "genre": "tech-doc", "run_on": "off"}]
        self.cfg["ui"] = []
        self.write_cfg()
        code, out, _ = self.scan("--no-save")
        self.assertEqual(code, 0)
        self.assertIn("쉼표로 길게 이어 쓴 줄 1개 (4번 줄) → 하위 불릿으로 나누기", out)
        self.assertIn("쉼표로 길게 이어 쓴 줄 1개 (4번 줄) → 문장 나누기", out)
        r = json.loads(self.scan("--no-save", "--json")[1])
        self.assertEqual(r["text"][0]["file_results"][0]["run_on"]["lines"], [4])
        self.assertIsNone(r["text"][2]["file_results"][0]["run_on"])

    def test_bad_run_on_value_is_config_error(self):
        self.cfg["text"][0]["run_on"] = "loud"
        self.write_cfg()
        code, _, err = self.scan("--no-save", "--no-ui")
        self.assertEqual(code, 2)
        self.assertIn("run_on", err)

    def test_scan_does_not_modify_project(self):
        before = tree_digest(self.proj)
        self.scan()
        self.assertEqual(tree_digest(self.proj), before)

    def test_no_save_and_no_ui(self):
        code, out, _ = self.scan("--no-save", "--no-ui", "--json")
        r = json.loads(out)
        self.assertEqual(r["ui"][0]["status"], "skipped")
        self.assertFalse(self.hist.exists())

    def test_missing_ui_tool_is_skipped(self):
        self.cfg["ui"][0]["command"] = ["definitely-not-a-real-command-xyz", "detect"]
        self.write_cfg()
        code, out, _ = self.scan("--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["ui"][0]["status"], "skipped")

    def test_untrusted_custom_command_is_not_run(self):
        marker = self.tmp / "ran.txt"
        self.cfg["ui"][0]["command"] = [sys.executable, "-c", f"open({str(marker)!r}, 'w').write('x')"]
        self.write_cfg()
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            code = kc.main(["scan", str(self.proj), "--history", str(self.hist), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["ui"][0]["status"], "skipped")
        self.assertFalse(marker.exists())
        self.assertTrue(kc._is_impeccable(["npx", "-y", "impeccable@4", "detect", "--json"]))
        self.assertTrue(kc._is_impeccable(["npx", "-y", "impeccable@4.13.14", "detect", "--json"]))
        self.assertTrue(kc._is_impeccable(kc.DEFAULT_UI_COMMAND))
        for bad in (["sh", "-c", "npx impeccable"],
                    ["./npx", "-y", "impeccable", "detect", "--json"],
                    ["npx", "-y", "-p", "evil", "impeccable", "detect", "--json"],
                    ["npx", "-y", "--package=evil", "impeccable"],
                    ["npx", "-y", "impeccable@file:./x", "detect", "--json"],
                    ["npx", "-y", "impeccable", "detect", "--json", "--evil"]):
            self.assertFalse(kc._is_impeccable(bad), bad)

    def test_dash_and_outside_paths_rejected(self):
        (self.proj / "web&calc").mkdir()
        for bad in (["--config=/etc/passwd"], ["../"], ["/etc"], ["web&calc"], ["missing-dir"], ["web\n&calc"]):
            self.cfg["ui"][0]["paths"] = bad
            self.write_cfg()
            code, out, _ = self.scan("--json")
            self.assertEqual(json.loads(out)["ui"][0]["status"], "skipped", bad)

    def test_default_command_runs_outside_project(self):
        self.cfg["ui"][0].pop("command")
        self.write_cfg()
        seen = {}

        def fake_run(args, cwd=None, env=None, **kw):
            seen.update(args=args, cwd=cwd, env=env)
            return mock.Mock(returncode=0, stdout="[]", stderr="")

        out = io.StringIO()
        with mock.patch.object(kc.shutil, "which", return_value="/usr/bin/npx"), \
             mock.patch.object(kc.subprocess, "run", side_effect=fake_run), \
             mock.patch.object(kc, "state_dir", return_value=self.tmp / "state"), mock.patch("sys.stdout", out):
            kc.main(["scan", str(self.proj), "--history", str(self.hist), "--json"])
        self.assertEqual(json.loads(out.getvalue())["ui"][0]["total"], 0)
        self.assertNotEqual(Path(seen["cwd"]).resolve(), self.proj.resolve())
        self.assertEqual(seen["env"]["npm_config_registry"], kc.NPM_REGISTRY)
        self.assertEqual(seen["args"][-2:], ["--", str((self.proj / "web").resolve())])

    def test_missing_and_bad_config(self):
        (self.proj / ".korean-polish.json").unlink()
        code, _, err = self.scan()
        self.assertEqual(code, 2)
        self.assertIn("init", err)
        (self.proj / ".korean-polish.json").write_text('{"text": [{"name": "x"}]}', encoding="utf-8")
        code, _, err = self.scan()
        self.assertEqual(code, 2)
        self.assertIn("paths", err)

    def test_init_prints_without_writing(self):
        (self.proj / ".korean-polish.json").unlink()
        before = tree_digest(self.proj)
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertEqual(kc.main(["init", str(self.proj)]), 0)
        cfg = json.loads(out.getvalue())
        names = [t["name"] for t in cfg["text"]]
        self.assertIn("HTML 문서", names)
        self.assertIn("JSON 문구·대사", names)
        self.assertNotIn("node_modules/x/a.html", json.dumps(cfg))
        self.assertTrue(cfg["ui"])
        self.assertEqual(tree_digest(self.proj), before)

    def test_history_path_is_outside_project(self):
        p = kc.history_path(self.proj, "demo")
        self.assertNotIn(str(self.proj.resolve()), str(p.parent))
        self.assertTrue(p.name.startswith("demo-"))

    def test_example_configs_parse(self):
        for p in sorted((ROOT / "examples").glob("*.json")):
            cfg = json.loads(p.read_text(encoding="utf-8"))
            self.assertTrue(cfg.get("text") or cfg.get("ui"), p.name)


if __name__ == "__main__":
    unittest.main()
