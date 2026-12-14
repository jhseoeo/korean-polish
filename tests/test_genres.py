import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "polish" / "scripts"))
import gemini_polish as gp  # noqa: E402

HUMANIZE_GENRES = {"essay", "column", "report", "blog", "abstract"}


class GenreFileTests(unittest.TestCase):
    def test_every_profile_parses(self):
        gs = gp.list_genres()
        self.assertGreaterEqual(len(gs), 20)
        ids = [g.id for g in gs]
        self.assertEqual(len(ids), len(set(ids)))
        for g in gs:
            self.assertTrue(g.names, g.id)
            self.assertIn(g.humanize, ("full", "skip"), g.id)
            self.assertIn(g.tells, ("common", "none"), g.id)
            self.assertIn(g.polish, ("yes", "refuse"), g.id)
            self.assertTrue(g.rules.strip(), g.id)
            if g.humanize == "full":
                self.assertIn(g.humanize_genre, HUMANIZE_GENRES, g.id)

    def test_resume_profile(self):
        g = gp.load_genre("resume")
        self.assertEqual(g.humanize, "skip")
        self.assertEqual(g.tells, "common")
        self.assertIn("이력서", g.names)
        self.assertIn("개조식", g.rules)

    def test_unknown_genre(self):
        with self.assertRaises(gp.PolishError):
            gp.load_genre("nope")

    def test_genres_cli_lists_ids(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertEqual(gp.main(["genres"]), 0)
        self.assertIn("resume", out.getvalue())
        self.assertIn("이력서", out.getvalue())
        self.assertNotIn("_common", out.getvalue())


class PromptTests(unittest.TestCase):
    def sys_text(self, req):
        return req["systemInstruction"]["parts"][0]["text"]

    def test_no_genre_is_base(self):
        self.assertEqual(self.sys_text(gp.build_request("x", "m")), gp.SYSTEM_INSTRUCTION)

    def test_resume_adds_rules_and_tells(self):
        t = self.sys_text(gp.build_request("x", "m", gp.load_genre("resume")))
        self.assertTrue(t.startswith(gp.SYSTEM_INSTRUCTION))
        self.assertIn("개조식", t)
        self.assertIn("번역투", t)  # common tells appended

    def test_base_forbids_connective_commas(self):
        self.assertIn("연결어미", gp.SYSTEM_INSTRUCTION)

    def test_skill_strips_injected_commas(self):
        skill = (ROOT / "skills" / "polish" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("strip_injected_commas.py", skill)

    def test_skill_reports_before_after_score(self):
        skill = (ROOT / "skills" / "polish" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("kp_score.py\" compare", skill)
        slop = (ROOT / "skills" / "slop-check" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("kp_scan.py", slop)
        self.assertIn("고치지 않", slop)

    def test_full_humanize_genre_has_no_common_tells(self):
        t = self.sys_text(gp.build_request("x", "m", gp.load_genre("column")))
        self.assertNotIn("어느 글에나 걸러야 할 AI 티", t)


class PolishGenreCliTests(unittest.TestCase):
    def test_legal_refused_without_calling_api(self):
        with tempfile.TemporaryDirectory() as d:
            inp = Path(d) / "a.md"
            inp.write_text("제1조", encoding="utf-8")
            err = io.StringIO()
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaTESTKEY9999"}), \
                 mock.patch.object(gp.urllib.request, "urlopen") as m, mock.patch("sys.stderr", err):
                code = gp.main(["polish", "--in", str(inp), "--out", str(Path(d) / "b.md"), "--genre", "legal"])
            self.assertEqual(code, 6)
            self.assertEqual(m.call_count, 0)
            self.assertIn("다듬지 않", err.getvalue())

    def test_genre_rules_sent(self):
        with tempfile.TemporaryDirectory() as d:
            inp = Path(d) / "a.md"
            inp.write_text("- 마이그레이션을 진행함", encoding="utf-8")
            body = json.dumps({"candidates": [{"content": {"parts": [{"text": "- 마이그레이션함"}]}, "finishReason": "STOP"}]}).encode()

            class R(io.BytesIO):
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return None

            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaTESTKEY9999"}), \
                 mock.patch.object(gp.urllib.request, "urlopen", return_value=R(body)) as m, mock.patch("sys.stdout", io.StringIO()):
                code = gp.main(["polish", "--in", str(inp), "--out", str(Path(d) / "b.md"), "--genre", "resume"])
            self.assertEqual(code, 0)
            sent = json.loads(m.call_args[0][0].data.decode())
            self.assertIn("개조식", sent["systemInstruction"]["parts"][0]["text"])


class StructureTests(unittest.TestCase):
    def run_check(self, before, after, ext):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / f"a{ext}", Path(d) / f"b{ext}"
            a.write_text(before, encoding="utf-8")
            b.write_text(after, encoding="utf-8")
            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                code = gp.main(["check-structure", "--before", str(a), "--after", str(b)])
            return code, out.getvalue()

    def test_html_same_tags_ok(self):
        code, _ = self.run_check('<li data-id="a1"><strong>개요</strong>: 옮기는 작업을 진행함</li>',
                                 '<li data-id="a1"><strong>개요</strong>: 옮김</li>', ".html")
        self.assertEqual(code, 0)

    def test_html_changed_attr_fails(self):
        code, out = self.run_check('<li data-id="a1">가</li>', '<li data-id="a2">가</li>', ".html")
        self.assertEqual(code, 5)
        self.assertIn("a1", out)

    def test_html_dropped_tag_fails(self):
        code, _ = self.run_check("<p>가 <code>x</code></p>", "<p>가 x</p>", ".html")
        self.assertEqual(code, 5)

    def test_markdown_rewrapped_paragraph_ok(self):
        code, _ = self.run_check("# 제목\n\n첫 줄\n이어짐\n\n- 하나\n- 둘\n", "# 제목\n\n첫 줄 이어짐\n\n- 하나\n- 둘\n", ".md")
        self.assertEqual(code, 0)

    def test_markdown_lost_list_item_fails(self):
        code, _ = self.run_check("- 하나\n- 둘\n- 셋\n", "- 하나\n- 둘\n", ".md")
        self.assertEqual(code, 5)

    def test_markdown_merged_paragraphs_fails(self):
        code, _ = self.run_check("문단 하나.\n\n문단 둘.\n", "문단 하나. 문단 둘.\n", ".md")
        self.assertEqual(code, 5)


if __name__ == "__main__":
    unittest.main()
