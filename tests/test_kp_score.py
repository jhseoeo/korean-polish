import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "tests" / "samples"
sys.path.insert(0, str(ROOT / "skills" / "polish" / "scripts"))
import kp_score as ks  # noqa: E402


def score_text(text, kind="text", **kw):
    return ks.score_doc(ks.extract(text, kind), **kw)


def item(res, key):
    return next(i for i in res["items"] if i["key"] == key)


def score_file(path, **kw):
    return ks.score_doc(ks.load_doc(str(path)), **kw)


def run_cli(args, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    patches = [mock.patch("sys.stdout", out), mock.patch("sys.stderr", err)]
    if stdin is not None:
        patches.append(mock.patch("sys.stdin", io.StringIO(stdin)))
    for p in patches:
        p.start()
    try:
        code = ks.main(args)
    finally:
        for p in patches:
            p.stop()
    return code, out.getvalue(), err.getvalue()


class ExtractTests(unittest.TestCase):
    def test_html_strips_tags_keeps_positions_and_data_id(self):
        raw = ('<html><head><style>p{color:red}</style></head><body>\n'
               '<ul><li data-id="x1"><strong>제목.</strong> 데이터를 이전하고, 폐기함 &amp; 정리함.</li></ul>'
               '<script>var a = "한글 문장입니다";</script></body></html>')
        doc = ks.extract(raw, "html")
        self.assertNotIn("<", doc.plain)
        self.assertNotIn("color", doc.plain)
        self.assertNotIn("var a", doc.plain)
        self.assertIn("폐기함 & 정리함", doc.plain)
        p = doc.plain.index("이전하고,")
        loc = doc.loc(p)
        self.assertEqual(loc["line"], 2)
        self.assertEqual(loc["data_id"], "x1")
        self.assertEqual(raw.splitlines()[1][loc["col"] - 1:loc["col"] + 3], "이전하고")
        self.assertTrue(doc.list_starts)

    def test_markdown_drops_code_and_markers(self):
        raw = "# 제목\n\n- **첫 항목**은 [링크](http://x.y)로 이어진다.\n\n```\n코드 안의 한글, 무시된다고\n```\n"
        doc = ks.extract(raw, "md")
        self.assertNotIn("코드 안의", doc.plain)
        self.assertNotIn("**", doc.plain)
        self.assertNotIn("http", doc.plain)
        self.assertIn("첫 항목은 링크로 이어진다.", doc.plain)
        self.assertEqual(doc.loc(doc.plain.index("링크"))["line"], 3)

    def test_json_keys_and_lines(self):
        raw = '{\n  "id": "a",\n  "name": "까망",\n  "lines": {\n    "idle": ["안녕하세요, 반가워요!", "오늘도 힘내요"]\n  }\n}'
        doc = ks.extract(raw, "json", ["lines"])
        self.assertEqual(doc.plain.splitlines(), ["안녕하세요, 반가워요!", "오늘도 힘내요"])
        self.assertEqual(doc.loc(doc.plain.index("오늘도"))["line"], 5)
        doc2 = ks.extract(raw, "json")  # default: Hangul strings only
        self.assertIn("까망", doc2.plain)
        self.assertNotIn("a\n", doc2.plain[:2])

    def test_bad_json_is_input_error(self):
        with self.assertRaises(ks.InputError):
            ks.extract("{nope", "json")

    def test_detect_lang(self):
        self.assertEqual(ks.detect_lang("Go와 EKS로 서버를 운영합니다. Kubernetes 클러스터도 맡고 있습니다."), "ko")
        self.assertEqual(ks.detect_lang("This is plainly an English sentence about servers and clusters."), "en")
        self.assertEqual(ks.detect_lang("1234 -- ##"), "unknown")


class KoreanItemTests(unittest.TestCase):
    def test_connective_comma(self):
        r = score_text("데이터를 옮기고, 검증하며, 정리했다. 또한, 문서를 썼다. 그리고 배포했다. 테스트를 하고 끝냈다.")
        it = item(r, "comma_connective")
        self.assertGreaterEqual(it["hit_count"], 3)
        self.assertEqual(it["score"], 100.0)
        r2 = score_text("데이터를 옮기고 검증하며 정리했다. 또한 문서를 썼다. 그리고 배포했다. 테스트를 하고 끝냈다.")
        self.assertEqual(item(r2, "comma_connective")["score"], 0.0)

    def test_noun_ending_in_go_is_not_connective(self):
        r = score_text("최고, 광고, 참고 자료를 모았다. 재고, 사고 기록도 있다. 보고, 경고 문구를 붙였다.")
        self.assertEqual(item(r, "comma_connective")["hit_count"], 0)

    def test_translationese(self):
        r = score_text("이 문제에 대해 논의했다. 회의를 통해 결정했다. 운영에 있어서 중요하다. 정책이 시행되어진다.")
        it = item(r, "translationese")
        rules = {h["rule"] for h in it["hits"]}
        self.assertTrue({"A-1 ~에 대해", "A-2 ~를 통해", "A-3 ~에 있어(서)", "A-8 이중 피동"} <= rules)

    def test_antithesis_needs_two(self):
        one = score_text("이건 실수가 아니라 선택이었다. 나는 그렇게 믿는다. 다들 그렇다. 그래도 괜찮다.")
        self.assertLessEqual(item(one, "antithesis")["score"], 15.0)
        two = score_text("이건 실수가 아니라 선택이었다. 책은 상품이 아니라 경험이다. 다들 그렇다. 그래도 괜찮다.")
        self.assertEqual(item(two, "antithesis")["hit_count"], 2)
        self.assertGreater(item(two, "antithesis")["score"], 15.0)

    def test_inflation_and_lexicon(self):
        r = score_text("이 기술은 혁신적인 변화를 가져왔다. 업계에 시사하는 바가 크다. 지금이야말로 바뀔 때이다. 끝.")
        rules = {h["rule"] for h in item(r, "inflation")["hits"]}
        self.assertIn("D-4 hype 어휘", rules)
        self.assertIn("D-2 의의 과장", rules)
        self.assertIn("D-6 ~할 때입니다", rules)
        lex = score_text("이 교육은 직원의 잠재력을 잠금 해제한다. 화면 잠금 해제 방법은 따로 있다.")
        hits = item(lex, "ai_lexicon")["hits"]
        self.assertEqual(len(hits), 1)  # second sentence excluded by regex_detect_exclude
        self.assertIn("AST-01", hits[0]["rule"])

    def test_elegant_variation(self):
        r = score_text("카카오는 새 서비스를 냈다. 이 기업은 작년에도 비슷한 시도를 했다. 해당 회사는 이번에는 다르다고 한다. 사람들은 반응했다.")
        it = item(r, "elegant_variation")
        self.assertEqual(it["hit_count"], 2)
        self.assertGreater(it["score"], 0)
        plain = score_text("카카오는 새 서비스를 냈다. 이 기업은 작년에도 비슷한 시도를 했다. 이 기업은 이번에는 다르다고 한다. 사람들은 반응했다.")
        self.assertEqual(item(plain, "elegant_variation")["hit_count"], 0)

    def test_mechanical_parallel_and_sentence_initial(self):
        r = score_text("첫째, 비용이 든다. 둘째, 시간이 든다. 셋째, 사람이 든다. 따라서 미뤄야 한다. 또한 검토가 필요하다.")
        mp = item(r, "mechanical_parallel")
        self.assertGreaterEqual(mp["hit_count"], 3)
        self.assertIn("열거 표지", mp["detail"])
        self.assertGreater(item(r, "sentence_initial")["score"], 50)

    def test_resume_genre_drops_rhythm_items(self):
        text = "\n".join(f"- 항목 {i}을 정리함." for i in range(10))
        r = score_text(text, "md", genre="resume")
        self.assertEqual(item(r, "burstiness")["weight"], 0.0)
        self.assertEqual(item(r, "ending_repetition")["weight"], 0.0)

    def test_list_heavy_html_is_treated_as_bullets(self):
        r = score_file(SAMPLES / "ko" / "human_resume.html")
        self.assertEqual(item(r, "burstiness")["weight"], 0.0)

    def test_unknown_genre_is_input_error(self):
        with self.assertRaises(ks.InputError):
            score_text("문장입니다. 문장입니다.", genre="nope")


class SampleSeparationTests(unittest.TestCase):
    """사람 글/AI 글 샘플(직접 작성, tests/samples/README.md)로 점수가 의미 있게 갈리는지."""

    @classmethod
    def setUpClass(cls):
        cls.ko = {p.name: score_file(p)["total"] for p in sorted((SAMPLES / "ko").iterdir())}
        cls.en = {p.name: score_file(p)["total"] for p in sorted((SAMPLES / "en").iterdir())}

    def test_korean_human_low_ai_high(self):
        human = [v for k, v in self.ko.items() if k.startswith("human")]
        ai = [v for k, v in self.ko.items() if k.startswith("ai")]
        self.assertEqual(len(human), 4)
        self.assertEqual(len(ai), 4)
        self.assertLess(max(human), 20)
        self.assertGreaterEqual(min(ai), 35)
        self.assertGreater(min(ai) - max(human), 25)

    def test_english_human_low_ai_high(self):
        self.assertLess(self.en["human_essay.md"], 20)
        self.assertGreater(self.en["ai_essay.md"], 45)

    def test_comma_only_fix_does_not_fool_total(self):
        """Beyond Surface Cues: 쉼표만 맞춘 글이 총점을 크게 속이면 안 된다."""
        human_max = max(v for k, v in self.ko.items() if k.startswith("human"))
        for p in sorted((SAMPLES / "ko").glob("ai_*")):
            raw = p.read_text(encoding="utf-8")
            before = ks.score_doc(ks.extract(raw, ks.kind_for(p.name)))
            after = ks.score_doc(ks.extract(re.sub(r"(?<!\d),(?!\d)", "", raw), ks.kind_for(p.name)))
            self.assertEqual(after["categories"].get("surface", {}).get("score", 0), 0, p.name)
            drop = before["total"] - after["total"]
            self.assertLessEqual(drop, 15, p.name)
            self.assertGreater(after["total"], human_max + 20, p.name)

    def test_surface_weight_is_capped(self):
        r = score_file(SAMPLES / "ko" / "ai_column.md")
        self.assertLessEqual(r["categories"]["surface"]["weight_share"], 0.2)
        self.assertGreaterEqual(len(r["categories"]), 4)


OWNER_RUN_ON = (
    "Claude Code 플러그인 (2026, 개인, GitHub 공개)\n"
    "• 프로젝트마다 만들던 하네스 부품을 플러그인으로 분리해 재사용. clflmgr(첫 시도는 경고로 막고 재시도는 통과시키는 "
    "소프트 게이트 훅), korean-polish(한글 AI 티 윤문, im-not-ai 기반), claudeer(세션이 멈추면 폰으로 알리는 마스코트).\n"
)
OWNER_FIXED = (
    "Claude Code 플러그인 (2026, 개인, GitHub 공개)\n"
    "• 프로젝트마다 만들던 하네스 부품을 플러그인으로 분리해 재사용\n"
    "  - clflmgr: 첫 시도는 경고로 막고 재시도는 통과시키는 소프트 게이트 훅\n"
    "  - korean-polish: 한글 AI 티 윤문 (im-not-ai 기반)\n"
    "  - claudeer: 세션이 멈추면 폰으로 알리는 마스코트\n"
)
FOUR_ITEMS = ("- 운영 업무: 배포 파이프라인을 직접 설계하고 관리, 장애 대응 절차와 회고 양식을 문서로 정리, "
              "신규 입사자 온보딩 자료와 실습 과제를 작성, 클라우드 비용 대시보드를 만들어 팀에 공유.\n")
LONG_PROSE = ("그해 여름 우리는 낡은 서버를 새 클러스터로 옮기는 일, 밤마다 울리는 장애 알림을 하나씩 정리하는 일, "
              "새로 들어온 신입 개발자 두 명에게 배포 절차를 처음부터 가르치는 일, 석 달째 미뤄 둔 비용 보고서를 쓰는 일, "
              "그리고 오래된 문서를 고치는 일을 한꺼번에 떠안았다. 다 끝내는 데 두 달이 걸렸다.\n")


class CommaRunOnTests(unittest.TestCase):
    def run_on(self, text, kind="md", **kw):
        return item(score_text(text, kind, **kw), "comma_run_on")

    def test_owner_example_resume_points_at_line_with_fix(self):
        it = self.run_on(OWNER_RUN_ON, genre="resume")
        self.assertEqual(it["hit_count"], 1)
        self.assertEqual(it["weight"], 0.10)
        h = it["hits"][0]
        self.assertEqual(h["line"], 2)
        self.assertIn("'이름(설명)' 3개", h["rule"])
        self.assertIn("머리말 뒤 나열", h["rule"])
        self.assertTrue(h["rule"].endswith("하위 불릿으로 나누기"))
        self.assertEqual(it["score"], 100.0)

    def test_owner_fixed_version_is_clean(self):
        for g in ("resume", "tech-doc", None):
            it = self.run_on(OWNER_FIXED, genre=g)
            self.assertEqual(it["hit_count"], 0, g)
            self.assertEqual(it["score"], 0.0, g)

    def test_fixing_the_line_lowers_total(self):
        before = score_text(OWNER_RUN_ON, "md", genre="resume")["total"]
        after = score_text(OWNER_FIXED, "md", genre="resume")["total"]
        self.assertLess(after, before)

    def test_genre_sets_strength_and_fix(self):
        strict = self.run_on(OWNER_RUN_ON, genre="resume")
        prose = self.run_on(OWNER_RUN_ON, genre="essay")
        off = self.run_on(OWNER_RUN_ON, genre="fiction")
        self.assertEqual(prose["weight"], 0.03)
        self.assertEqual(prose["hit_count"], 1)
        self.assertTrue(prose["hits"][0]["rule"].endswith("문장 나누기"))
        self.assertIn("문장", prose["detail"])
        self.assertEqual(off["weight"], 0.0)
        self.assertIsNone(off["score"])
        self.assertEqual(off["hit_count"], 0)
        self.assertGreater(strict["weight"], prose["weight"])
        self.assertEqual(self.run_on(OWNER_RUN_ON, genre="email")["weight"], 0.06)

    def test_mid_length_list_caught_only_in_structured_writing(self):
        self.assertEqual(self.run_on(FOUR_ITEMS, genre="resume")["hit_count"], 1)
        self.assertEqual(self.run_on(FOUR_ITEMS, genre="email")["hit_count"], 0)
        self.assertEqual(self.run_on(FOUR_ITEMS, genre="essay")["hit_count"], 0)

    def test_prose_catches_only_very_long_sentences(self):
        it = self.run_on(LONG_PROSE, "text", genre="essay")
        self.assertEqual(it["hit_count"], 1)
        marked = re.search(r"\[(.*)\]", it["hits"][0]["text"]).group(1)
        self.assertTrue(marked.startswith("그해 여름"))
        self.assertTrue(marked.endswith("떠안았다."))  # 문장 단위: 다음 문장은 표시 밖
        short = "우리는 서버를 옮기는 일, 알림을 정리하는 일, 신입에게 배포를 가르치는 일, 보고서를 쓰는 일을 떠안았다."
        self.assertEqual(self.run_on(short, "text", genre="essay")["hit_count"], 0)

    def test_negatives_tags_tables_code_addresses_dates(self):
        neg = "\n".join([
            "- Go, Python, TypeScript, Kubernetes, Terraform, AWS EKS, ArgoCD, Prometheus, Grafana, Datadog",
            "- 사용 기술: Go 언어와 Fiber 프레임워크, Redis 캐시 클러스터, MySQL 8 읽기 복제본, Kubernetes 위 Istio 서비스 메시",
            "- 키워드: optimistic concurrency control, idempotent retry handler, transactional outbox pattern, event sourcing",
            "- 서울특별시 강남구 테헤란로 123, 4층 402호, 06234",
            "- 2021.03 ~ 2022.02, 2022.03 ~ 2023.12, 2024.01 ~ 현재",
            "- 매출 1,234,567원, 비용 987,654원, 이익 246,913원",
            "- Python, Go, TS",
            "",
            "| 이름 | 설명, 비고, 메모 | 담당자, 부서, 연락처, 위치 |",
            "|---|---|---|",
            "| clflmgr | 첫 시도는 경고로 막고, 재시도는 통과, 소프트 게이트 훅 | 개인, 플러그인, GitHub 공개 |",
            "",
            "```",
            "merge(first_value, second_value, third_value, fourth_value, fifth_value, sixth_value)",
            "```",
        ]) + "\n"
        it = self.run_on(neg, genre="resume")
        self.assertEqual(it["hit_count"], 0, it["hits"])

    def test_inline_code_line_is_skipped(self):
        t = "- 호출: result = merge(first, second, third); return filter(result, key, value, default_value, other);\n"
        self.assertEqual(self.run_on(t, genre="tech-doc")["hit_count"], 0)

    def test_english_positive_and_negative(self):
        pos = ("- Split shared harness parts into plugins: clflmgr (a soft-gate hook that blocks the first attempt "
               "with a warning), korean-polish (Korean AI-tell polishing based on im-not-ai), claudeer (a mascot "
               "that pings your phone when a session stalls).\n- Skills: Go, Python, TypeScript, Kubernetes, AWS\n")
        it = self.run_on(pos, genre="resume", lang="en")
        self.assertEqual(it["hit_count"], 1)
        self.assertEqual(it["hits"][0]["line"], 1)
        self.assertIn("단어", it["hits"][0]["rule"])
        neg = "- Built CI, wrote docs, and ran on-call.\n- Go, Python, TypeScript, Kubernetes, Terraform, AWS, GCP\n"
        self.assertEqual(self.run_on(neg, genre="resume", lang="en")["hit_count"], 0)

    def test_html_list_item_points_at_raw_line_and_data_id(self):
        raw = ('<ul>\n<li data-id="a1">짧은 항목</li>\n<li data-id="b2">프로젝트마다 만들던 하네스 부품을 플러그인으로 분리해 재사용. '
               'clflmgr(첫 시도는 경고로 막고 재시도는 통과시키는 소프트 게이트 훅), korean-polish(한글 AI 티 윤문, '
               'im-not-ai 기반), claudeer(세션이 멈추면 폰으로 알리는 마스코트).</li>\n</ul>')
        it = self.run_on(raw, "html", genre="resume")
        self.assertEqual(it["hit_count"], 1)
        self.assertEqual(it["hits"][0]["line"], 3)
        self.assertEqual(it["hits"][0]["data_id"], "b2")

    def test_no_genre_list_document_is_strict(self):
        it = self.run_on("- 짧은 항목 하나\n" + FOUR_ITEMS + "- 또 다른 짧은 항목\n")
        self.assertIn("하위 불릿", it["detail"])
        self.assertEqual(it["hit_count"], 1)

    def test_bullet_dot_lines_count_as_list(self):
        doc = ks.extract("• 첫 항목입니다\n• 둘째 항목입니다\n", "md")
        self.assertEqual(len(doc.list_starts), 2)
        self.assertNotIn("•", doc.plain)

    def test_run_on_override_and_bad_value(self):
        it = self.run_on(OWNER_RUN_ON, genre="resume", run_on="off")
        self.assertEqual(it["weight"], 0.0)
        self.assertEqual(it["hit_count"], 0)
        self.assertEqual(self.run_on(OWNER_RUN_ON, genre="fiction", run_on="strict")["hit_count"], 1)
        with self.assertRaises(ks.InputError):
            score_text(OWNER_RUN_ON, "md", run_on="loud")

    def test_cli_shows_line_and_fix(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.md"
            p.write_text(OWNER_RUN_ON, encoding="utf-8")
            code, out, _ = run_cli(["score", str(p), "--genre", "resume"])
            self.assertEqual(code, 0)
            self.assertIn("쉼표로 길게 이어 쓴 줄: 1/2줄", out)
            self.assertRegex(out, r"2:3 .*clflmgr")
            self.assertIn("→ 하위 불릿으로 나누기", out)
            code, out, _ = run_cli(["score", str(p), "--genre", "resume", "--run-on", "off"])
            self.assertIn("이 글 종류에서는 검사하지 않음", out)


class CompareTests(unittest.TestCase):
    def test_before_after_delta_and_new_hits(self):
        before = "회의 결과를 정리했다. 다음 주에 다시 모인다. 비용은 그대로다. 일정은 조금 밀렸다."
        after = "회의 결과를 정리하고, 공유했다. 다음 주에 다시 모인다. 비용은 그대로다. 일정은 조금 밀렸다."
        c = ks.compare(score_text(before), score_text(after))
        row = next(r for r in c["items"] if r["key"] == "comma_connective")
        self.assertEqual(len(row["new_hits"]), 1)
        self.assertIn("정리하고,", row["new_hits"][0]["text"])

    def test_cli_compare_samples(self):
        code, out, _ = run_cli(["compare", "--before", str(SAMPLES / "ko" / "ai_report.md"),
                                "--after", str(SAMPLES / "ko" / "human_report.md"), "--json"])
        self.assertEqual(code, 0)
        c = json.loads(out)
        self.assertLess(c["delta"], -30)
        code, out, _ = run_cli(["compare", "--before", str(SAMPLES / "ko" / "ai_report.md"),
                                "--after", str(SAMPLES / "ko" / "human_report.md")])
        self.assertIn("→", out)
        self.assertIn("번역투", out)


class CliTests(unittest.TestCase):
    def test_score_json_and_human(self):
        code, out, _ = run_cli(["score", str(SAMPLES / "ko" / "ai_resume.html"), "--genre", "resume", "--json"])
        self.assertEqual(code, 0)
        r = json.loads(out)
        self.assertEqual(r["genre"], "resume")
        hit = item(r, "inflation")["hits"][0]
        self.assertIn("data_id", hit)
        code, out, _ = run_cli(["score", str(SAMPLES / "ko" / "ai_resume.html")])
        self.assertIn("AI 티 점수", out)

    def test_fail_above(self):
        code, _, err = run_cli(["score", str(SAMPLES / "ko" / "ai_column.md"), "--fail-above", "30"])
        self.assertEqual(code, 1)
        self.assertIn("기준", err)
        code, _, _ = run_cli(["score", str(SAMPLES / "ko" / "human_column.md"), "--fail-above", "30"])
        self.assertEqual(code, 0)

    def test_missing_file(self):
        code, _, err = run_cli(["score", "/nonexistent/zz.md"])
        self.assertEqual(code, 2)
        self.assertIn("찾지 못", err)

    def test_dir_glob_and_stdin(self):
        code, out, _ = run_cli(["score", str(SAMPLES / "ko"), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["aggregate"]["files"], 8)
        code, out, _ = run_cli(["score", str(SAMPLES / "en" / "*.md"), "--json"])
        self.assertEqual(json.loads(out)["aggregate"]["files"], 2)
        code, out, _ = run_cli(["score", "-", "--json"], stdin="이것은 표준 입력으로 들어온 문장입니다. 두 번째 문장입니다.")
        self.assertEqual(json.loads(out)["path"], "-")

    def test_explicit_file_in_build_dir_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "build").mkdir()
            f = Path(d) / "build" / "a.md"
            f.write_text("문장입니다.", encoding="utf-8")
            self.assertEqual(ks.expand_paths(["build/a.md"], d), [str(f)])
            self.assertEqual(ks.expand_paths(["**/*.md"], d), [])

    def test_never_writes_input(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.md"
            p.write_text("이 문제에 대해, 논의했다.", encoding="utf-8")
            before = p.read_bytes()
            run_cli(["score", str(p)])
            self.assertEqual(p.read_bytes(), before)
            self.assertEqual(sorted(x.name for x in Path(d).iterdir()), ["a.md"])


class LinesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = ks.expand_paths([str(SAMPLES / "lines" / "*" / "character.json")])
        cls.rep = ks.lines_from_paths(paths, ["lines"], "file", "name")
        cls.g = {g["group"]: g for g in cls.rep["groups"]}

    def test_groups_named_by_label_key(self):
        self.assertEqual(set(self.g), {"까망", "몽실", "토리"})
        self.assertTrue(all(g["lines"] == 24 for g in self.g.values()))

    def test_opener_closer_punct(self):
        k = self.g["까망"]
        self.assertEqual(k["top_opener"]["text"], "헤헤,")
        self.assertEqual(k["top_opener"]["count"], 10)
        self.assertEqual(k["punct"]["!"], 1.0)
        self.assertEqual(self.g["토리"]["punct"].get("!", 0), 0)

    def test_overlap_and_cross_similarity(self):
        self.assertGreater(self.g["까망"]["intra_overlap"], 0.15)
        self.assertEqual(self.g["토리"]["intra_overlap"], 0)
        self.assertGreater(self.g["몽실"]["cross_similar"], 0.2)
        self.assertEqual(self.g["토리"]["cross_similar"], 0)
        self.assertTrue(any(set(p) == {"까망", "몽실"} for p in self.rep["cross_pairs"]))
        self.assertTrue(any("까망" in gs and "몽실" in gs for _, gs in self.rep["shared_phrases"]))

    def test_score_order(self):
        self.assertGreater(self.g["까망"]["score"], self.g["몽실"]["score"])
        self.assertGreater(self.g["몽실"]["score"], self.g["토리"]["score"])
        self.assertLess(self.g["토리"]["score"], 20)

    def test_closer_concentration_and_repeated_phrase(self):
        lines = [(f"오늘 할 일 {i}개, 그거 맞아요!", {}) for i in range(11)] + \
                [(f"다른 대사 {i}번이에요.", {}) for i in range(9)]
        rep = ks.lines_report({"테스트": lines})
        g = rep["groups"][0]
        self.assertEqual(g["top_closer"], {"text": "맞아요", "count": 11, "share": 0.55})
        self.assertTrue(any(p == "오늘 할" and n == 11 for p, n in g["repeated_phrases"]))
        self.assertGreaterEqual(g["intra_overlap"], 0.55)

    def test_placeholders_normalized(self):
        rep = ks.lines_report({"a": [("{count}개 남았어요!", {})], "b": [("{n}개 남았어!", {})]})
        self.assertEqual(rep["cross_similar_rate"], 1.0)

    def test_cli_lines(self):
        code, out, _ = run_cli(["lines", str(SAMPLES / "lines"), "--json-keys", "lines", "--label-key", "name"])
        self.assertEqual(code, 0)
        self.assertIn("까망", out)
        self.assertIn("말투만 다른 같은 문장", out)


@unittest.skipUnless(__import__("importlib").util.find_spec("kiwipiepy"), "kiwipiepy not installed")
class KiwiTests(unittest.TestCase):
    def test_kiwi_items_present(self):
        r = score_file(SAMPLES / "ko" / "ai_column.md", use_kiwi=True)
        self.assertEqual(r["engine"], "regex+kiwi")
        self.assertIsNotNone(item(r, "pos_diversity")["value"])


class KiwiMissingTests(unittest.TestCase):
    def test_kiwi_flag_without_package(self):
        with mock.patch.dict(sys.modules, {"kiwipiepy": None}), mock.patch.object(ks, "_KIWI", None):
            code, _, err = run_cli(["score", str(SAMPLES / "ko" / "ai_column.md"), "--kiwi"])
        self.assertEqual(code, 2)
        self.assertIn("kiwipiepy", err)


if __name__ == "__main__":
    unittest.main()
