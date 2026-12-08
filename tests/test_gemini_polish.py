import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "polish" / "scripts"))
import gemini_polish as gp  # noqa: E402


def ok_response(text, finish="STOP"):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}]}


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(code, body):
    return urllib.error.HTTPError("u", code, "err", {}, io.BytesIO(json.dumps(body).encode()))


class ConfigTests(unittest.TestCase):
    def test_config_path_windows_uses_appdata(self):
        with mock.patch.object(gp.sys, "platform", "win32"), mock.patch.dict(os.environ, {"APPDATA": r"C:\Users\a\AppData\Roaming"}):
            p = gp.config_path()
        self.assertEqual(p.parts[-2:], ("korean-polish", "config.json"))
        self.assertIn("Roaming", str(p))

    def test_config_path_posix(self):
        with mock.patch.object(gp.sys, "platform", "darwin"):
            p = gp.config_path()
        self.assertEqual(p, Path.home() / ".config" / "korean-polish" / "config.json")

    def test_env_key_wins_over_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "config.json"
            cfg.write_text(json.dumps({"api_key": "FROMCONFIG"}), encoding="utf-8")
            with mock.patch.object(gp, "config_path", return_value=cfg), mock.patch.dict(os.environ, {"GEMINI_API_KEY": "FROMENV"}):
                self.assertEqual(gp.load_key(), ("FROMENV", "env"))
            with mock.patch.object(gp, "config_path", return_value=cfg), mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(gp.load_key(), ("FROMCONFIG", "config"))

    def test_missing_key(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(gp, "config_path", return_value=Path(d) / "none.json"), mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(gp.load_key(), (None, "missing"))

    def test_setup_key_strips_and_masks(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "sub" / "config.json"
            out = io.StringIO()
            with mock.patch.object(gp, "config_path", return_value=cfg), mock.patch("sys.stdin", io.StringIO('  "AIzaXYZ1234"\n')), mock.patch("sys.stdout", out):
                code = gp.main(["setup-key"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(cfg.read_text(encoding="utf-8"))["api_key"], "AIzaXYZ1234")
            self.assertIn("1234", out.getvalue())
            self.assertNotIn("AIzaXYZ", out.getvalue())
            if os.name != "nt":
                self.assertEqual(cfg.stat().st_mode & 0o777, 0o600)
                self.assertEqual(cfg.parent.stat().st_mode & 0o777, 0o700)


class ExtractTests(unittest.TestCase):
    def test_joins_parts(self):
        resp = {"candidates": [{"content": {"parts": [{"text": "가"}, {"text": "나"}]}, "finishReason": "STOP"}]}
        self.assertEqual(gp.extract_text(resp), "가나")

    def test_safety_block(self):
        with self.assertRaises(gp.PolishError) as e:
            gp.extract_text(ok_response("x", "SAFETY"))
        self.assertEqual(e.exception.code, 4)

    def test_truncated(self):
        with self.assertRaises(gp.PolishError) as e:
            gp.extract_text(ok_response("x", "MAX_TOKENS"))
        self.assertEqual(e.exception.code, 4)

    def test_no_candidates(self):
        with self.assertRaises(gp.PolishError) as e:
            gp.extract_text({"promptFeedback": {"blockReason": "SAFETY"}})
        self.assertEqual(e.exception.code, 4)

    def test_empty_text(self):
        with self.assertRaises(gp.PolishError) as e:
            gp.extract_text(ok_response("   "))
        self.assertEqual(e.exception.code, 4)


class StripTests(unittest.TestCase):
    def test_strip_humanize_summary(self):
        txt = "본문 첫 줄\n\n둘째 문단\n\n<!-- HUMANIZE-SUMMARY -->\n| 표 | 값 |\n"
        self.assertEqual(gp.strip_summary(txt), "본문 첫 줄\n\n둘째 문단\n")

    def test_strip_cli(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "final.md", Path(d) / "body.md"
            a.write_text("본문\n<!-- HUMANIZE-SUMMARY -->\nx\n", encoding="utf-8")
            with mock.patch("sys.stdout", io.StringIO()):
                self.assertEqual(gp.main(["strip", "--in", str(a), "--out", str(b)]), 0)
            self.assertEqual(b.read_text(encoding="utf-8"), "본문\n")

    def test_no_summary_unchanged(self):
        self.assertEqual(gp.strip_summary("그냥 글\n"), "그냥 글\n")


class RequestTests(unittest.TestCase):
    def test_build_request(self):
        req = gp.build_request("본문", "m")
        self.assertIn("systemInstruction", req)
        self.assertEqual(req["contents"][0]["parts"][0]["text"], "본문")
        self.assertGreaterEqual(req["generationConfig"]["maxOutputTokens"], 32768)
        self.assertLessEqual(req["generationConfig"]["temperature"], 0.7)


class PolishCliTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.inp = Path(self.d.name) / "in.md"
        self.out = Path(self.d.name) / "out.md"
        self.inp.write_text("원문 — 테스트", encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaTESTKEY9999"})
        self.env.start()
        self.sleep = mock.patch.object(gp.time, "sleep")
        self.sleep.start()

    def tearDown(self):
        self.env.stop()
        self.sleep.stop()
        self.d.cleanup()

    def run_cli(self, side_effect):
        err = io.StringIO()
        with mock.patch.object(gp.urllib.request, "urlopen", side_effect=side_effect) as m, mock.patch("sys.stderr", err):
            code = gp.main(["polish", "--in", str(self.inp), "--out", str(self.out)])
        return code, m, err.getvalue()

    def test_retry_429_then_ok(self):
        body = json.dumps(ok_response("다듬은 글 — 끝")).encode()
        code, m, _ = self.run_cli([http_error(429, {}), http_error(503, {}), FakeResp(body)])
        self.assertEqual(code, 0)
        self.assertEqual(m.call_count, 3)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "다듬은 글 — 끝\n")
        req = m.call_args[0][0]
        self.assertEqual(req.get_header("X-goog-api-key"), "AIzaTESTKEY9999")
        self.assertNotIn("AIza", req.full_url)

    def test_quota_exhausted(self):
        code, m, err = self.run_cli([http_error(429, {})] * 4)
        self.assertEqual(code, 3)
        self.assertEqual(m.call_count, 4)
        self.assertFalse(self.out.exists())

    def test_bad_key(self):
        bad = {"error": {"code": 400, "status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}}
        code, _, err = self.run_cli([http_error(400, bad)])
        self.assertEqual(code, 2)
        self.assertNotIn("AIzaTESTKEY", err)
        code, _, _ = self.run_cli([http_error(403, {})])
        self.assertEqual(code, 2)

    def test_blocked_writes_nothing(self):
        body = json.dumps(ok_response("x", "SAFETY")).encode()
        code, _, _ = self.run_cli([FakeResp(body)])
        self.assertEqual(code, 4)
        self.assertFalse(self.out.exists())

    def test_timeout_retried_then_network_error(self):
        code, m, err = self.run_cli([TimeoutError("timed out")] * 4)
        self.assertEqual(code, 1)
        self.assertEqual(m.call_count, 4)
        self.assertNotIn("파일", err)
        self.assertIn("Gemini", err)
        self.assertFalse(self.out.exists())

    def test_connection_reset_then_ok(self):
        import http.client
        body = json.dumps(ok_response("좋음")).encode()
        code, m, _ = self.run_cli([ConnectionResetError(), http.client.IncompleteRead(b""), FakeResp(body)])
        self.assertEqual(code, 0)
        self.assertEqual(m.call_count, 3)

    def test_non_json_body(self):
        code, _, err = self.run_cli([FakeResp(b"<html>oops</html>")] * 4)
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertFalse(self.out.exists())

    def test_missing_key_exit_2(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(gp, "config_path", return_value=Path(self.d.name) / "nope.json"):
            code, m, _ = self.run_cli([])
        self.assertEqual(code, 2)
        self.assertEqual(m.call_count, 0)


ROOT = Path(__file__).resolve().parent.parent


class DocTests(unittest.TestCase):
    def test_skill_has_no_cross_call_shell_vars(self):
        # Claude Code's Bash tool does not keep variables between calls.
        skill = (ROOT / "skills" / "polish" / "SKILL.md").read_text(encoding="utf-8")
        for bad in ('PS="', '"$PS/', "R=_workspace", "$R/"):
            self.assertNotIn(bad, skill)

    def test_readme_does_not_promote_python3_only_commands(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("/humanize-scan`을 쓰세요", readme)


if __name__ == "__main__":
    unittest.main()
