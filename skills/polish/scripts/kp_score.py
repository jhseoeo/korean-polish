"""kp-score: AI 티 점수 검사기 (한국어·영어). Python stdlib only.

Subcommands:
  score PATH... [--genre ID] [--lang ko|en|auto] [--json] [--fail-above N]
        파일·디렉터리·glob(또는 - = 표준 입력)의 AI 티 점수(0~100, 높을수록 AI 같음)와 걸린 위치
  compare --before A --after B [--genre ID] [--json]
        다듬기 전후 항목별 점수 변화와 새로 생긴 AI 티
  lines PATH... [--json-keys K,...] [--group file|top|key:NAME] [--json]
        대사 묶음(캐릭터별 짧은 대사 목록) 검사: 캐릭터 안 겹침, 캐릭터 간 유사 문장,
        시작어·맺음말 집중도, 문장부호 비율

Exit codes: 0 ok, 1 total above --fail-above, 2 input error.
Optional: --kiwi (kiwipiepy) adds KatFish-style morphology items (spacing, POS trigram diversity).
Never edits input files.
"""
from __future__ import annotations

import argparse
import bisect
import glob as _glob
import html
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

VERSION = 1
HERE = Path(__file__).resolve().parent
LEXICON_PATH = HERE.parent.parent / "humanize-korean" / "references" / "lexicon.json"
TEXT_EXTS = {".html", ".htm", ".md", ".markdown", ".mdx", ".txt", ".json", ".xml"}
SKIP_DIRS = {".git", "node_modules", "_workspace", "__pycache__", ".venv", "venv", "dist", "build"}


def _utf8_stdio() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


# ---------------------------------------------------------------------------
# Extraction: raw file -> plain text with an offset map back to the raw file
# ---------------------------------------------------------------------------

class _Builder:
    def __init__(self) -> None:
        self.parts: list[str] = []
        self.omap: list[int] = []

    def add(self, s: str, raw_start: int, one_to_one: bool = True, span: int = 0) -> None:
        if not s:
            return
        self.parts.append(s)
        if one_to_one:
            self.omap.extend(range(raw_start, raw_start + len(s)))
        else:
            span = max(span, 1)
            self.omap.extend(raw_start + min(i, span - 1) for i in range(len(s)))

    def text(self) -> str:
        return "".join(self.parts)


@dataclass
class Doc:
    raw: str
    plain: str
    omap: list
    kind: str
    path: str = "-"
    segments: list = field(default_factory=list)  # json: [(key_path, start, end)] in plain
    list_starts: set = field(default_factory=set)  # plain offsets where a list item (li, "- ") begins
    _lines: list = field(default_factory=list)

    def loc(self, p: int) -> dict:
        if not self._lines:
            self._lines = [0] + [m.end() for m in re.finditer("\n", self.raw)]
        ro = self.omap[min(max(p, 0), len(self.omap) - 1)] if self.omap else 0
        ln = bisect.bisect_right(self._lines, ro)
        out = {"line": ln, "col": ro - self._lines[ln - 1] + 1}
        if self.kind == "html":
            i = self.raw.rfind('data-id="', 0, ro)
            if i >= 0:
                j = self.raw.find('"', i + 9)
                out["data_id"] = self.raw[i + 9:j]
        return out


_BLOCK_TAGS = {"p", "li", "ul", "ol", "div", "br", "hr", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6",
               "section", "article", "header", "footer", "blockquote", "dt", "dd", "title", "table", "main",
               "nav", "aside", "figcaption", "pre", "body", "html", "label", "button", "option"}
_HTML_TOK = re.compile(r"<!--.*?-->|<(script|style|head|svg)\b[^>]*>.*?</\1\s*>|<[^>]+>|&(?:#\d+|#x[0-9a-fA-F]+|\w+);",
                       re.S | re.I)
_TAG_NAME = re.compile(r"</?\s*([a-zA-Z0-9]+)")


def extract_html(raw: str, all_block: bool = False) -> Doc:
    b, last, lists = _Builder(), 0, set()
    for m in _HTML_TOK.finditer(raw):
        b.add(raw[last:m.start()], last)
        tok = m.group(0)
        if tok.startswith("&"):
            b.add(html.unescape(tok), m.start(), one_to_one=False, span=len(tok))
        elif tok.startswith("<![CDATA["):
            b.add(tok[9:-3], m.start() + 9)
        else:
            nm = _TAG_NAME.match(tok)
            if all_block or (nm and nm.group(1).lower() in _BLOCK_TAGS):
                b.add("\n", m.start())
                if nm and nm.group(1).lower() == "li" and not tok.startswith("</"):
                    lists.add(len(b.omap))
        last = m.end()
    b.add(raw[last:], last)
    doc = Doc(raw, b.text(), b.omap, "xml" if all_block else "html")
    doc.list_starts = lists
    return doc


_MD_PREFIX = re.compile(r"^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+•]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)")
_MD_LIST = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+")
_MD_INLINE = re.compile(r"!\[[^\]]*\]\([^)]*\)|\[([^\]]*)\]\([^)]*\)|`+|\*\*|__|~~|<[^>]+>|https?://\S+")


def extract_md(raw: str) -> Doc:
    b, pos, fence, lists = _Builder(), 0, None, set()
    for line in raw.splitlines(keepends=True):
        start, body = pos, line.rstrip("\r\n")
        pos += len(line)
        stripped = body.lstrip()
        if fence:
            if stripped.startswith(fence):
                fence = None
            b.add("\n", start)
            continue
        if stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
            b.add("\n", start)
            continue
        off = 0
        while True:
            m = _MD_PREFIX.match(body, off)
            if not m or m.end() == off:
                break
            off = m.end()
        if _MD_LIST.match(body):
            lists.add(len(b.omap))
        if body.lstrip().startswith("|"):
            body = body.replace("|", "\n")
        last = off
        for m in _MD_INLINE.finditer(body, off):
            b.add(body[last:m.start()], start + last)
            if m.group(1) is not None:
                b.add(m.group(1), start + m.start(1))
            last = m.end()
        b.add(body[last:], start + last)
        b.add("\n", start + len(body))
    doc = Doc(raw, b.text(), b.omap, "md")
    doc.list_starts = lists
    return doc


def _json_strings(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _json_strings(v, path + (str(k),))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _json_strings(v, path + (i,))
    elif isinstance(node, str):
        yield path, node


_LOOKS_ID = re.compile(r"^[\w./:#@%$-]*$")


def _wanted_json_string(path: tuple, s: str, keys) -> bool:
    if keys:
        return any(isinstance(p, str) and p in keys for p in path)
    if re.search(r"[가-힣]", s):
        return True
    return len(s.split()) >= 3 and not _LOOKS_ID.match(s)


def extract_json(raw: str, keys=None) -> Doc:
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise InputError(f"JSON을 읽지 못했습니다: {e}") from e
    b, cursor, segs = _Builder(), 0, []
    keys = set(keys or [])
    for path, s in _json_strings(data):
        if not _wanted_json_string(path, s, keys):
            continue
        lit_start, lit_len = -1, 1
        for lit in (json.dumps(s, ensure_ascii=False), json.dumps(s)):
            lit_start = raw.find(lit, cursor)
            if lit_start >= 0:
                cursor = lit_start + len(lit)
                lit_len = len(lit)
                break
        if lit_start < 0:
            lit_start, lit_len = cursor, 1
        start = len(b.text()) if b.parts else 0
        b.add(s, lit_start + 1, one_to_one=(lit_len == len(s) + 2), span=max(lit_len - 2, 1))
        segs.append((path, start, start + len(s)))
        b.add("\n", lit_start)
    doc = Doc(raw, b.text(), b.omap, "json")
    doc.segments = segs
    return doc


def extract(raw: str, kind: str, json_keys=None) -> Doc:
    raw = raw.lstrip("﻿")
    if kind == "html":
        return extract_html(raw)
    if kind == "xml":
        return extract_html(raw, all_block=True)
    if kind == "md":
        return extract_md(raw)
    if kind == "json":
        return extract_json(raw, json_keys)
    return Doc(raw, raw, list(range(len(raw))), "text")


def kind_for(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return {".html": "html", ".htm": "html", ".md": "md", ".markdown": "md", ".mdx": "md",
            ".json": "json", ".xml": "xml"}.get(ext, "text")


class InputError(Exception):
    pass


def load_doc(path: str, kind: str | None = None, json_keys=None) -> Doc:
    if path == "-":
        raw = sys.stdin.read()
        doc = extract(raw, kind or "text", json_keys)
    else:
        try:
            raw = Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            raise InputError(f"파일을 읽지 못했습니다: {path} ({e})") from e
        doc = extract(raw, kind or kind_for(path), json_keys)
    doc.path = path
    return doc


def expand_paths(specs, base: str | os.PathLike = ".", exclude=()) -> list[str]:
    """Files from file / directory / glob specs (relative to base), sorted, de-duplicated."""
    out: list[tuple[str, bool]] = []  # (path, named explicitly)
    base = str(base)
    for spec in specs:
        if spec == "-":
            out.append(("-", True))
            continue
        full = spec if os.path.isabs(spec) else os.path.join(base, spec)
        if os.path.isdir(full):
            for root, dirs, files in os.walk(full):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
                out.extend((os.path.join(root, f), False) for f in sorted(files)
                           if os.path.splitext(f)[1].lower() in TEXT_EXTS)
        elif any(c in spec for c in "*?["):
            out.extend((p, False) for p in sorted(_glob.glob(full, recursive=True)) if os.path.isfile(p))
        elif os.path.isfile(full):
            out.append((full, True))
        else:
            raise InputError(f"파일을 찾지 못했습니다: {spec}")
    seen, res = set(), []
    for p, explicit in out:
        rel = os.path.relpath(p, base).replace(os.sep, "/") if p != "-" else "-"
        if p in seen or any(_match(rel, pat) for pat in exclude):
            continue
        if not explicit and any(part in SKIP_DIRS for part in Path(rel).parts[:-1]):
            continue
        seen.add(p)
        res.append(p)
    return res


def _match(rel: str, pat: str) -> bool:
    import fnmatch
    return fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, pat.lstrip("*/")) if pat else False


# ---------------------------------------------------------------------------
# Units (sentences / list items) and language
# ---------------------------------------------------------------------------

@dataclass
class Unit:
    text: str
    start: int  # offset in plain
    para: int


_SENT_END = re.compile(r"(?<=[.!?。…])[\"'”’)\]]*\s+")
_HANGUL = re.compile(r"[가-힣]")
_LATIN = re.compile(r"[A-Za-z]")


def detect_lang(text: str) -> str:
    h, l = len(_HANGUL.findall(text)), len(_LATIN.findall(text))
    if h == 0 and l == 0:
        return "unknown"
    return "ko" if h * 3 >= l * 0.5 and h >= 5 else ("en" if l >= 20 else ("ko" if h else "unknown"))


def split_units(plain: str, lang: str) -> list[Unit]:
    units, para, pos, blank = [], 0, 0, False
    for line in plain.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        if not body.strip():
            if not blank:
                para += 1
            blank = True
            pos += len(line)
            continue
        blank = False
        last = 0
        cuts = [m.end() for m in _SENT_END.finditer(body)] + [len(body)]
        for c in cuts:
            seg = body[last:c]
            lead = len(seg) - len(seg.lstrip())
            t = seg.strip()
            if t and _is_unit(t, lang):
                units.append(Unit(t, pos + last + lead, para))
            last = c
        pos += len(line)
    return units


def _is_unit(t: str, lang: str) -> bool:
    if lang == "ko":
        return len(_HANGUL.findall(t)) >= 2
    return len(re.findall(r"[A-Za-z]{2,}", t)) >= 3


# ---------------------------------------------------------------------------
# Scoring helpers
# ---------------------------------------------------------------------------

def ramp(v: float, lo: float, hi: float) -> float:
    """0 at lo (human-like), 100 at hi (AI-like); works for lo > hi too."""
    if hi == lo:
        return 0.0
    return round(min(1.0, max(0.0, (v - lo) / (hi - lo))) * 100, 1)


@dataclass
class Item:
    key: str
    label: str
    category: str
    weight: float
    value: float | None = None
    detail: str = ""
    score: float | None = None
    hits: list = field(default_factory=list)  # (start, end) in plain, or (start, end, note)
    basis: str = ""


CATEGORY_LABEL = {"surface": "표면(문장부호)", "lexical": "어휘", "structural": "구조·리듬",
                  "discourse": "담화·어조", "morphology": "형태(kiwi)"}


def _finditer_units(rx: re.Pattern, units: list[Unit]):
    for u in units:
        for m in rx.finditer(u.text):
            yield u, m


def _hits_from(rx, units, weight_fn=None):
    hits, total = [], 0.0
    for u, m in _finditer_units(rx, units):
        hits.append((u.start + m.start(), u.start + m.end()))
        total += weight_fn(m) if weight_fn else 1.0
    return hits, total


# ---------------------------------------------------------------------------
# Korean items
# ---------------------------------------------------------------------------

KO_CONN_END = ("고", "며", "지만", "면서", "는데", "은데", "아서", "어서", "여서", "해서", "져서", "하여", "으나", "니까", "므로")
KO_GO_NOUNS = {"최고", "광고", "참고", "재고", "사고", "보고", "경고", "원고", "신고", "공고", "창고", "금고", "비고", "수고", "노고",
               "숙고", "고고", "제고", "회고", "산고", "정고", "효고"}
KO_INIT_CONN = ["그럼에도 불구하고", "이와 같이", "이를 통해", "이에 따라", "이러한 점에서", "다시 말해", "또한", "그러나", "하지만",
                "따라서", "그러므로", "게다가", "더불어", "아울러", "나아가", "더욱이", "특히", "즉", "결국", "결론적으로", "요컨대",
                "한편", "반면", "반면에", "이처럼", "무엇보다", "물론", "그리고", "마지막으로", "먼저", "우선", "첫째", "둘째", "셋째",
                "넷째", "동시에", "궁극적으로", "요약하면", "종합하면", "결과적으로"]
KO_INIT_CONN_COMMA_ONLY = ["그래서", "그런데", "사실", "실제로", "예를 들어", "예컨대", "그럼에도", "다만", "오히려"]


def _starts_with_conn(t: str, conns) -> str | None:
    t = t.lstrip("\"'“‘(「『-–— ")
    for c in conns:
        if t.startswith(c) and (len(t) == len(c) or t[len(c)] in " ,"):
            return c
    return None


def ko_comma_connective(units, it: Item):
    positions, hits = 0, []
    for u in units:
        first = _starts_with_conn(u.text, KO_INIT_CONN + KO_INIT_CONN_COMMA_ONLY)
        lead = len(u.text) - len(u.text.lstrip("\"'“‘(「『-–— "))
        if first:
            positions += 1
            end = lead + len(first)
            if u.text[end:end + 1] == ",":
                hits.append((u.start + lead, u.start + end + 1))
        toks = list(re.finditer(r"\S+", u.text))
        for i, m in enumerate(toks):
            if first and i < len(first.split()):
                continue
            tok = m.group(0).rstrip("\"'”’)」』")
            core = tok.rstrip(",")
            if len(core) < 2 or not _HANGUL.search(core[-1]) or core in KO_GO_NOUNS:
                continue
            if core.endswith(KO_CONN_END) and i < len(toks) - 1:
                positions += 1
                if tok.endswith(","):
                    hits.append((u.start + m.start(), u.start + m.start() + len(tok)))
    it.hits = hits
    if positions < 3:
        it.detail = f"쉼표 {len(hits)}곳, 판단 위치 {positions}곳(3곳 미만이라 점수 없음)"
        return
    it.value = len(hits) / positions
    it.detail = f"{len(hits)}/{positions}곳 ({it.value:.0%})"
    it.score = ramp(it.value, 0.04, 0.20)
    it.hits = hits


_DIGIT_COMMA = re.compile(r"(?<=\d),(?=\d)")


def comma_inclusion(units, it: Item):
    if len(units) < 3:
        it.detail = "문장 3개 미만"
        return
    with_c = [u for u in units if "," in _DIGIT_COMMA.sub("", u.text)]
    it.value = len(with_c) / len(units)
    it.detail = f"쉼표 든 문장 {len(with_c)}/{len(units)} ({it.value:.0%})"
    it.score = ramp(it.value, 0.26, 0.61)


_DASH = re.compile(r"—|―|\s–\s|\s--\s")


def em_dash(units, it: Item, lo=0.0, hi=0.15):
    hits, _ = _hits_from(_DASH, units)
    if not units:
        return
    it.value = len(hits) / len(units)
    it.detail = f"{len(hits)}개 / 문장 {len(units)}"
    it.score = ramp(it.value, lo, hi)
    it.hits = hits


KO_TRANSLATIONESE = [
    ("A-1 ~에 대해", r"에\s?대(?:해서?|하여|한)(?![가-힣])", 1.0),
    ("A-2 ~를 통해", r"(?:을|를)\s?통(?:해서?|하여|한)(?![가-힣])", 1.0),
    ("A-3 ~에 있어(서)", r"에\s?있어(?:서)?(?![가-힣])", 1.0),
    ("A-4 ~라는 점에서", r"라는\s?점에서", 1.0),
    ("A-5 ~와 관련하여", r"(?:와|과)\s?관련(?:하여|해서?|된|한)", 1.0),
    ("A-6 ~에 기반하여", r"에\s?기반(?:하여|해서?|한|을\s?둔)", 1.0),
    ("A-7 가지고 있다", r"(?:가지고|갖고)\s?있", 1.0),
    ("A-8 이중 피동", r"(?:되어지|되어진|되어졌|보여지|보여진|보여졌|쓰여지|쓰여진|잊혀지|잊혀진|놓여진|불려진|열려진|닫혀진|만들어지게\s?되)", 1.0),
    ("A-9 ~에 의해", r"에\s?의(?:해서?|한)(?![가-힣])", 1.0),
    ("A-11 ~을 위해", r"(?:을|를)\s?위(?:해서?|하여|한)(?![가-힣])", 0.5),
    ("A-12 이루어지다·만들어지다", r"이루어(?:지|진|졌|집)|만들어(?:지|진|졌|집)", 1.0),
    ("A-19 이중 조사", r"(?:에서의|에로의|으로의|로의|에의|으로부터의|로부터의)", 1.0),
    ("~하는 것이 가능", r"것이\s?가능(?:하|한|해|합)", 1.0),
]


def _pattern_item(units, it: Item, patterns, lo, hi, per="unit", hangul_chars=0):
    hits, total, counts = [], 0.0, Counter()
    for label, rx, w in patterns:
        r = re.compile(rx)
        for u, m in _finditer_units(r, units):
            hits.append((u.start + m.start(), u.start + m.end(), label))
            total += w
            counts[label] += 1
    if per == "unit":
        if not units:
            return
        it.value = total / len(units)
        it.detail = f"{len(hits)}건 / 문장 {len(units)}"
    else:
        if hangul_chars < 200:
            it.detail = f"{len(hits)}건 (글이 짧아 점수 없음)"
            it.hits = hits
            return
        it.value = total / hangul_chars * 1000
        it.detail = f"{len(hits)}건, 한글 1000자당 {it.value:.1f}"
    if counts:
        it.detail += " · " + ", ".join(f"{k} {v}" for k, v in counts.most_common(4))
    it.score = ramp(it.value, lo, hi)
    it.hits = hits


_LEXICON_CACHE: dict = {}


def _load_lexicon():
    if "entries" not in _LEXICON_CACHE:
        try:
            entries = json.loads(LEXICON_PATH.read_text(encoding="utf-8"))["entries"]
        except (OSError, ValueError, KeyError):
            entries = None
        compiled = []
        for e in entries or []:
            try:
                rx = re.compile(e.get("regex_detect") or e["regex"])
                ex = e.get("regex_detect_exclude") or e.get("regex_exclude")
                compiled.append((e, rx, re.compile(ex) if ex else None))
            except (re.error, KeyError):
                continue
        _LEXICON_CACHE["entries"] = compiled if entries is not None else None
    return _LEXICON_CACHE["entries"]


def _lexicon_genre(genre_id: str | None) -> str:
    if genre_id == "academic":
        return "논문"
    if genre_id in ("report", "work-report", "proposal", "press", "tech-doc"):
        return "보고서"
    return "일반"


def ko_ai_lexicon(units, it: Item, genre_id=None):
    lex = _load_lexicon()
    if lex is None:
        it.detail = "lexicon.json 없음"
        return
    g = _lexicon_genre(genre_id)
    hits, total, counts = [], 0.0, Counter()
    for e, rx, ex in lex:
        if g in (e.get("skip_genres") or []):
            continue
        w = 1.0 if e.get("tier") == "change" else 0.5
        for u, m in _finditer_units(rx, units):
            if ex and ex.search(u.text):
                continue
            hits.append((u.start + m.start(), u.start + m.end(), f"{e['id']} {e['headword']}"))
            total += w
            counts[e["headword"]] += 1
    if not units:
        return
    it.value = total / len(units)
    it.detail = f"{len(hits)}건 / 문장 {len(units)}"
    if counts:
        it.detail += " · " + ", ".join(f"{k} {v}" for k, v in counts.most_common(4))
    it.score = ramp(it.value, 0.02, 0.25)
    it.hits = hits


KO_GENERIC = [
    ("F-1 정도부사", r"(?<![가-힣])(?:매우|굉장히|상당히|대단히|극히|무척|정말로)(?![가-힣])", 1.0),
    ("F-7 만능 정책동사", r"(?:확대|강화|개선|확보|마련|구축|고도화|극대화|활성화|최적화)(?=하|했|한|할|해|함|됩|되|된|될|을|를|에|이|가|와|과|\s|[.,]|$)", 1.0),
    ("F-5 ~적 N", r"(?<![가-힣])(?!(?:목|실|성|업|흔|국|기|표|지|행|전|누|공|사|적|적극|소극)적\s)[가-힣]{1,4}적\s(?=[가-힣]{2,})", 1.0),
    ("I-6 ~능력·역량 연쇄", r"(?:능력|역량)(?:과|와|을|를|이|의)\s(?:[가-힣]+\s)?(?:능력|역량)", 1.0),
]


KO_INFLATION = [
    ("D-2 의의 과장", r"시사하는\s바가\s(?:크|적지\s않|많)|주목할\s만(?:하|한|합)|간과할\s수\s없|무시할\s수\s없|의미가\s(?:크|깊|적지\s않)|의미심장|방점을\s찍|매우\s중요(?:하|한|합)", 1.0),
    ("D-4 hype 어휘", r"혁신적|획기적|전례\s없는|압도적|폭발적|파격적|대대적|새로운\s장을\s(?:열|여)|가능성을\s열어|시대가\s도래|게임\s?체인저|패러다임|판도를\s바꾸", 1.0),
    ("역할 과장", r"(?:핵심적인|중요한|결정적인|핵심|중추적인|필수적인)\s역할을\s(?:하|담당|수행|맡)", 1.0),
    ("A-21 단순한 X를 넘어", r"단순(?:한|히)\s[^.!?]{1,25}?(?:을|를)?\s?넘어", 1.0),
    ("A-23 발판·지평", r"(?:발판|토대|초석)을\s(?:마련|다지|놓)|지평을\s(?:열|넓|확장)", 1.0),
    ("D-6 ~할 때입니다", r"(?:때|시점)(?:입니다|이다)(?=[.!]|$)", 1.0),
    ("D-8 중요한 것은", r"(?:중요한|필요한)\s것은", 1.0),
    ("D-9 결국 ~로 이어진다", r"결국\s[^.!?]{0,30}?(?:로|으로)\s이어(?:진다|집니다|질\s것)", 1.0),
    ("D-1 결산 상투구", r"결론적으로|요약하면|종합하면|정리하자면|(?:라고|라)\s(?:할|볼)\s수\s있(?:다|습니다)|에\s다름\s아니", 1.0),
    ("D-10 ~하는 이유다", r"하는\s이유(?:다|입니다)(?=[.!]|$)", 1.0),
    ("D-12 과제도 남아 있다", r"과제(?:도|가)\s(?:여전히\s)?남아\s있", 1.0),
    ("G-1 추측형 종결", r"것으로\s(?:보인다|보입니다|판단된다|판단됩니다|예상된다|예상됩니다|기대된다|기대됩니다)", 0.7),
    ("I-4 ~할 필요가 있다", r"할\s필요가\s있(?:다|습니다|음)", 0.7),
]


def ko_sentence_initial(units, it: Item, lo=0.10, hi=0.35, conns=None):
    conns = conns or KO_INIT_CONN
    if len(units) < 4:
        it.detail = "문장 4개 미만"
        return
    hits, counts = [], Counter()
    for u in units:
        c = _starts_with_conn(u.text, conns)
        if c:
            lead = len(u.text) - len(u.text.lstrip("\"'“‘(「『-–— "))
            hits.append((u.start + lead, u.start + lead + len(c)))
            counts[c] += 1
    it.value = len(hits) / len(units)
    it.detail = f"{len(hits)}/{len(units)}문장 ({it.value:.0%})"
    if counts:
        it.detail += " · " + ", ".join(f"{k} {v}" for k, v in counts.most_common(4))
    it.score = ramp(it.value, lo, hi)
    it.hits = hits


_KO_ANTI = re.compile(r"(?:가|이)\s*아니라|것은\s*아니다|이기\s*이전에|되기\s*이전에|이기보다|라기보다|[가-힣]+인가,\s*[가-힣]+인가|(?:만|뿐)이\s아니(?:라|다)")


def antithesis(units, it: Item, rx=_KO_ANTI, lo=0.02, hi=0.15):
    if not units:
        return
    hits, _ = _hits_from(rx, units)
    it.value = len(hits) / len(units)
    it.detail = f"{len(hits)}건 / 문장 {len(units)}"
    s = ramp(it.value, lo, hi)
    if len(hits) <= 1:  # 한 번 쓰는 대구는 사람 글에도 흔하다 (taxonomy C-8: 2회+부터)
        s = min(s, 15.0)
        it.detail += " (1회 이하는 감점 제한)"
    it.score = s
    it.hits = hits


_KO_ENUM = re.compile(r"(?<![가-힣])(첫째|둘째|셋째|넷째|다섯째|첫\s?번째로?|두\s?번째로?|세\s?번째로?)(?=[,\s])")
_KO_ENUM_INTRO = re.compile(r"다음과\s같(?:은|이)|크게\s(?:두|세|네|2|3|4)\s?가지")
_KO_TRICOLON = re.compile(r",\s?그리고\s")
_EN_TRICOLON = re.compile(r"\b[\w-]+(?: [\w-]+)?, [\w-]+(?: [\w-]+)?,? and [\w-]+\b")


def _first_word(t: str) -> str:
    w = t.split()[0] if t.split() else ""
    return re.sub(r"[^\w가-힣]", "", w).lower()


def _last_word(t: str) -> str:
    ws = t.split()
    return re.sub(r"[^\w가-힣]", "", ws[-1]).lower() if ws else ""


def mechanical_parallel(units, it: Item, lang="ko"):
    if not units:
        return
    hits, events, kinds = [], 0, Counter()
    if lang == "ko":
        enum = [(u, m) for u, m in _finditer_units(_KO_ENUM, units)]
        if len({m.group(1).replace(" ", "")[:2] for _, m in enum}) >= 2:
            for u, m in enum:
                hits.append((u.start + m.start(), u.start + m.end(), "C-1 첫째·둘째 열거"))
            events += len(enum)
            kinds["열거 표지"] += len(enum)
        for rx, label in ((_KO_ENUM_INTRO, "D-3 열거 도입"), (_KO_TRICOLON, "A, B, 그리고 C")):
            for u, m in _finditer_units(rx, units):
                hits.append((u.start + m.start(), u.start + m.end(), label))
                events += 1
                kinds[label] += 1
    else:
        for u, m in _finditer_units(_EN_TRICOLON, units):
            hits.append((u.start + m.start(), u.start + m.end(), "rule of three"))
            events += 0.5
            kinds["rule of three"] += 1
    for fn, label in ((_first_word, "같은 시작어 3연속"), (_last_word, "같은 끝말 3연속")):
        run = 1
        for i in range(1, len(units) + 1):
            same = i < len(units) and fn(units[i].text) and fn(units[i].text) == fn(units[i - 1].text) \
                and units[i].para == units[i - 1].para
            if same:
                run += 1
                continue
            if run >= 3:
                for u in units[i - run:i]:
                    hits.append((u.start, u.start + len(u.text.split()[0]), label))
                events += 1
                kinds[label] += 1
            run = 1
    it.value = events / len(units)
    it.detail = f"{events:g}건 / 문장 {len(units)}"
    if kinds:
        it.detail += " · " + ", ".join(f"{k} {v}" for k, v in kinds.most_common())
    it.score = ramp(it.value, 0.02, 0.20)
    it.hits = hits


def _ending_key(t: str) -> str:
    m = re.search(r"([가-힣]+)[^가-힣]*$", t)
    if not m:
        return ""
    w = m.group(1)
    return w[-3:] if w.endswith("니다") else w[-2:]


def ending_repetition(units, it: Item):
    if len(units) < 6:
        it.detail = "문장 6개 미만"
        return
    keys = [_ending_key(u.text) for u in units]
    in_runs, run, hits = 0, 1, []
    for i in range(1, len(keys) + 1):
        if i < len(keys) and keys[i] and keys[i] == keys[i - 1]:
            run += 1
            continue
        if run >= 4:
            in_runs += run
            for u in units[i - run:i]:
                e = len(u.text.rstrip(".!?…\"'”’ "))
                hits.append((u.start + max(e - 3, 0), u.start + e, f"'~{keys[i - 1]}' {run}연속"))
        run = 1
    it.value = in_runs / len(units)
    it.detail = f"4연속 이상 같은 종결에 든 문장 {in_runs}/{len(units)}"
    it.score = ramp(it.value, 0.10, 0.50)
    it.hits = hits


def burstiness(units, it: Item, lang="ko"):
    if len(units) < 8:
        it.detail = "문장 8개 미만"
        return
    if lang == "ko":
        lens = [len(re.sub(r"\s", "", u.text)) for u in units]
        long_thr = 60
    else:
        lens = [len(u.text.split()) for u in units]
        long_thr = 35
    mean = sum(lens) / len(lens)
    sd = math.sqrt(sum((x - mean) ** 2 for x in lens) / len(lens))
    cv = sd / mean if mean else 0.0
    long_ratio = sum(1 for x in lens if x >= long_thr) / len(lens)
    it.value = cv
    unit = "자(공백 제외)" if lang == "ko" else "단어"
    it.detail = f"길이 변동계수 {cv:.2f} (평균 {mean:.0f}{unit}), {long_thr}{unit}+ 긴 문장 {long_ratio:.0%}"
    # E-1: 100자(공백 포함)+ 장문이 사람 91 vs AI 8 /1000문장. 짧은 글에서는 약한 신호라 비중이 낮다.
    it.score = round(0.6 * ramp(cv, 0.45, 0.20) + 0.4 * ramp(long_ratio, 0.08, 0.0), 1)


def repeated_trigram(units, it: Item, lang="ko"):
    grams, where = [], defaultdict(list)
    for u in units:
        toks = [(m.start(), re.sub(r"[^\w가-힣']", "", m.group(0)).lower()) for m in re.finditer(r"\S+", u.text)]
        toks = [(p, w) for p, w in toks if w]
        for i in range(len(toks) - 2):
            g = (toks[i][1], toks[i + 1][1], toks[i + 2][1])
            grams.append(g)
            where[g].append(u.start + toks[i][0])
    if len(grams) < 30:
        it.detail = f"3-gram {len(grams)}개(30개 미만)"
        return
    c = Counter(grams)
    rep = sum(n - 1 for n in c.values() if n >= 2)
    it.value = rep / len(grams)
    top = [(g, n) for g, n in c.most_common(5) if n >= 2]
    it.detail = f"반복 {rep}/{len(grams)} ({it.value:.1%})"
    if top:
        it.detail += " · " + ", ".join(f"'{' '.join(g)}'×{n}" for g, n in top[:3])
    it.score = ramp(it.value, 0.02, 0.10)
    it.hits = [(p, p + len(" ".join(g)), f"×{n}") for g, n in top for p in where[g][:3]]


EV_CLASSES = {
    "조직": ["기업", "회사", "업체", "기관", "조직", "단체", "그룹"],
    "도구": ["기술", "도구", "솔루션", "시스템", "플랫폼", "서비스", "제품", "프로그램", "툴", "애플리케이션", "프레임워크", "모델"],
    "방법": ["방법", "방식", "접근법", "접근", "방안", "전략", "기법", "수단"],
    "문제": ["문제", "과제", "이슈", "난제", "쟁점"],
    "변화": ["변화", "흐름", "추세", "트렌드", "움직임", "현상"],
}
_EV_NOUN = {n: c for c, ns in EV_CLASSES.items() for n in ns}
_EV_RX = re.compile(r"(?<![가-힣])(?:이|그|해당|이러한|이런|그러한|그런|본|동)\s(?:[가-힣]+(?:한|인|운|는|적인|된)\s)?("
                    + "|".join(sorted(_EV_NOUN, key=len, reverse=True)) + r")(?=[은는이가을를의에도와과로]|\s|[.,]|$)")


def elegant_variation(units, it: Item, window=6):
    if len(units) < 3:
        it.detail = "문장 3개 미만"
        return
    found = []  # (unit_idx, class, noun, start, end)
    for i, u in enumerate(units):
        for m in _EV_RX.finditer(u.text):
            found.append((i, _EV_NOUN[m.group(1)], m.group(1), u.start + m.start(), u.start + m.end()))
    events, hits, used = 0, [], set()
    for k, (i, cls, noun, s, e) in enumerate(found):
        if k in used:
            continue
        group = [(j, f) for j, f in enumerate(found) if f[1] == cls and i <= f[0] < i + window and j not in used]
        if len({f[2] for _, f in group}) >= 2:
            events += 1
            for j, f in group:
                used.add(j)
                hits.append((f[3], f[4], f"'{cls}' 바꿔 부르기"))
    it.value = events / len(units)
    it.detail = f"{events}건 (가까운 문장에서 같은 대상을 다른 이름으로: 이 기업→해당 회사 등)"
    it.score = ramp(it.value, 0.0, 0.08)
    it.hits = hits


# ---------------------------------------------------------------------------
# Comma run-on: 한 줄(불릿)에 쉼표로 항목을 줄줄이 이어 붙인 긴 줄
# ---------------------------------------------------------------------------

# 글 계열별 문턱. size는 한국어면 공백 뺀 글자 수, 영어면 단어 수.
#   gloss: '이름(설명)' 꼴 항목이 gloss개 이상 쉼표로 이어지고 줄이 gloss_size 이상이면 잡는다.
#   run:   내용 있는 항목(3어절 이상이거나 '이름(설명)')이 rich개 이상 쉼표로 이어지고 줄이 run_size 이상.
#          'Go, Redis, MySQL' 같은 짧은 태그는 항목으로 세지 않으니 기술 스택·주소·날짜 나열은 걸리지 않는다.
# 정돈된 글(개조식)은 강하게, 실용문·장르 미상은 중간, 산문은 문장 단위로 약하게, 창작·법률은 끈다.
RUN_ON_PROFILES = {
    "strict": {"unit": "line", "weight": 0.10, "rate_hi": 0.08, "count_hi": 5, "fix": "하위 불릿으로 나누기",
               "gloss": 2, "gloss_size": (40, 18), "rich": 3, "run_size": (70, 30)},
    "normal": {"unit": "line", "weight": 0.06, "rate_hi": 0.12, "count_hi": 8, "fix": "줄이나 하위 불릿으로 나누기",
               "gloss": 3, "gloss_size": (50, 22), "rich": 3, "run_size": (90, 40)},
    "prose": {"unit": "sentence", "weight": 0.03, "rate_hi": 0.25, "count_hi": None, "fix": "문장 나누기",
              "gloss": 3, "gloss_size": (60, 26), "rich": 4, "run_size": (110, 50)},
    "off": None,
}
FAMILY_RUN_ON = {"개조식": "strict", "실용문": "normal", "산문": "prose", "창작": "off", "법률": "off"}

_OPEN, _CLOSE = "([{「『（【", ")]}」』）】"
_LIST_COMMA = ",，、"
# 이름 바로 뒤 괄호 안에 2어절 이상 설명: 'clflmgr(첫 시도는 … 훅)'. 'Kubernetes(EKS)'·'CLI(Go)' 같은 약어 병기는 아니다.
_GLOSS = re.compile(r"[\w가-힣.+#/&'-]+\s?[(（]\s*([^()（）]+?)\s*[)）]")
_TAG_LEAD = re.compile(r"(?:키워드|태그|스택|사용\s?기술|기술|도구|언어|keywords?|tags?|stack|tech(?:nologies)?|tools?|skills?|languages?)\s*$", re.I)
_CODEY = re.compile(r"[{};]\s*$|=>|==|!=|:=|\b(?:def|func|function)\s+\w+\s*\(|\b(?:const|let|var)\s+\w+\s*=|"
                    r"\breturn\b[^.。]*;|^\s*[$#>]\s|\w\(\)|::|\w+\([^()]*\)\s*;")


def _comma_segments(s: str) -> list[tuple[int, int]]:
    """괄호·따옴표 밖, 숫자 사이(1,000)가 아닌 쉼표로 자른 (start, end) 목록."""
    segs, depth, last, quote = [], 0, 0, None
    for i, ch in enumerate(s):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"“":
            quote = "\"" if ch == "\"" else "”"
        elif ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth = max(depth - 1, 0)
        elif ch in _LIST_COMMA and depth == 0:
            if ch == "," and 0 < i < len(s) - 1 and s[i - 1].isdigit() and s[i + 1].isdigit():
                continue
            segs.append((last, i))
            last = i + 1
    segs.append((last, len(s)))
    return segs


def _size(t: str, lang: str) -> float:
    return len(re.sub(r"\s", "", t)) if lang == "ko" else len(re.findall(r"[A-Za-z0-9][\w'’-]*", t))


def _wordy(t: str) -> bool:
    letters = len(re.findall(r"[가-힣A-Za-z]", t))
    return letters >= 2 and letters >= len(re.sub(r"\s", "", t)) * 0.4


def _is_gloss(seg: str) -> bool:
    for m in _GLOSS.finditer(seg):
        inner = m.group(1)
        if len(inner.split()) >= 2 and len(re.sub(r"\s", "", inner)) >= 6:
            return True
    return False


def _is_rich(seg: str) -> bool:
    """태그(Go, AWS EKS, 라이브옵스)가 아니라 내용이 있는 항목인가."""
    toks = re.sub(r"[(（][^()（）]*[)）]", " ", seg).split()
    return len(toks) >= 3 or _is_gloss(seg)


def _run_on_sentence(t: str, lang: str, prof: dict) -> dict | None:
    segs = [t[a:b] for a, b in _comma_segments(t)]
    lead = re.search(r"[:：]\s", segs[0])
    if lead and _TAG_LEAD.search(segs[0][:lead.start()]):
        return None  # '키워드: …', 'Tech Stack: …'은 태그 목록이다
    if lead:  # '구조: A, B, C'의 머리말은 항목이 아니다
        segs[0] = segs[0][lead.end():]
    wordy = [s for s in segs if s.strip() and _wordy(s)]
    if len(wordy) < 3:
        return None
    size = _size(t, lang)
    li = 0 if lang == "ko" else 1
    glosses = sum(1 for s in wordy if _is_gloss(s))
    rich = sum(1 for s in wordy if _is_rich(s))
    if glosses >= prof["gloss"] and size >= prof["gloss_size"][li]:
        reason = f"'이름(설명)' {glosses}개를 쉼표로 나열"
    elif len(wordy) >= 4 and rich >= prof["rich"] and size >= prof["run_size"][li]:
        reason = f"쉼표로 {len(wordy)}항목 이어 씀"
    else:
        return None
    return {"reason": reason, "glosses": glosses, "items": len(wordy), "rich": rich, "size": size, "lead": bool(lead)}


def run_on_check(t: str, lang: str, prof: dict) -> dict | None:
    """한 줄(또는 문장)에 쉼표로 이어 붙인 긴 나열이 있는지. 잡히면 근거를 돌려준다.
    쉼표 조각은 문장 안에서만 센다(앞 문장 '…을 재사용.'은 머리말로 본다)."""
    if t.count("|") >= 2 or "\t" in t or _CODEY.search(t):
        return None  # 표 행, 코드
    sents, last = [], 0
    for m in _SENT_END.finditer(t):
        sents.append(t[last:m.end()].strip())
        last = m.end()
    sents.append(t[last:].strip())
    sents = [x for x in sents if x]
    found = []
    for i, x in enumerate(sents):
        r = _run_on_sentence(x, lang, prof)
        if r:
            r["lead"] = r["lead"] or i > 0
            found.append(r)
    if not found:
        return None
    r = max(found, key=lambda x: (x["glosses"], x["items"], x["size"]))
    unit = "자" if lang == "ko" else "단어"
    lead = r["lead"]
    r["reason"] += f", {r['size']:g}{unit}" + (" (머리말 뒤 나열)" if lead else "")
    return r


def comma_run_on(doc: Doc, units, it: Item, lang: str, profile: str):
    prof = RUN_ON_PROFILES.get(profile)
    it.basis += f" · {profile}"
    if not prof:
        it.weight = 0.0
        it.detail = "이 글 종류에서는 검사하지 않음"
        return
    it.weight = prof["weight"]
    cands = []  # (start, text)
    if prof["unit"] == "sentence":
        cands = [(u.start, u.text) for u in units]
    else:
        pos = 0
        for line in doc.plain.splitlines(keepends=True):
            body = line.rstrip("\r\n")
            t = body.strip()
            if t and _is_unit(t, lang):
                cands.append((pos + len(body) - len(body.lstrip()), t))
            pos += len(line)
    if len(cands) < 1:
        it.detail = "검사할 줄 없음"
        return
    hits = []
    for start, t in cands:
        r = run_on_check(t, lang, prof)
        if r:
            hits.append((start, start + len(t), f"{r['reason']} → {prof['fix']}"))
    n = len(cands)
    it.value = len(hits) / n
    what = "문장" if prof["unit"] == "sentence" else "줄"
    it.detail = f"{len(hits)}/{n}{what} ({it.value:.0%}) · 처방: {prof['fix']}"
    s = ramp(it.value, 0.0, prof["rate_hi"])
    if prof["count_hi"]:
        s = max(s, ramp(len(hits), 0, prof["count_hi"]))
    it.score = s
    it.hits = hits


# ---------------------------------------------------------------------------
# Optional morphology (kiwipiepy)
# ---------------------------------------------------------------------------

_KIWI = None


def _kiwi():
    global _KIWI
    if _KIWI is None:
        try:
            from kiwipiepy import Kiwi  # type: ignore
        except ImportError as e:
            raise InputError("--kiwi 를 쓰려면 kiwipiepy 가 필요합니다: pip install kiwipiepy") from e
        _KIWI = Kiwi()
    return _KIWI


def kiwi_items(units, spacing: Item, posdiv: Item):
    k = _kiwi()
    tags, spaced, total, hits = [], 0, 0, []
    for u in units:
        toks = k.tokenize(u.text)
        tags.extend(t.tag for t in toks if not t.tag.startswith("S"))
        tags.append("|")
        for t in toks:
            # 의존명사(것·수·데·때문 …)는 띄어 쓰는 게 규범이다. 숫자 뒤 단위(3명·2개)는 붙여 써도 되므로 뺀다.
            # 보조용언(VX)은 '-어지다'처럼 붙여 쓰는 게 맞는 경우가 많아 세지 않는다.
            if t.tag == "NNB" and t.start > 0 and not u.text[t.start - 1].isdigit():
                total += 1
                if u.text[t.start - 1] == " ":
                    spaced += 1
                else:
                    hits.append((u.start + t.start, u.start + t.start + t.len, "의존명사 붙여 씀"))
    if total >= 3:
        spacing.value = spaced / total
        spacing.detail = f"의존명사 앞 띄어쓰기 {spaced}/{total} ({spacing.value:.0%}) — 사람은 덜 규범적"
        spacing.score = ramp(spacing.value, 0.80, 1.0)
        spacing.hits = hits
    else:
        spacing.detail = f"판단 위치 {total}곳(3곳 미만)"
    grams = [tuple(tags[i:i + 3]) for i in range(len(tags) - 2) if "|" not in tags[i:i + 3]]
    if len(grams) >= 50:
        posdiv.value = len(set(grams)) / len(grams)
        posdiv.detail = f"품사 3-gram 다양도 {posdiv.value:.2f} ({len(grams)}개)"
        posdiv.score = ramp(posdiv.value, 0.70, 0.45)
    else:
        posdiv.detail = f"품사 3-gram {len(grams)}개(50개 미만)"


# ---------------------------------------------------------------------------
# English items (Wikipedia "Signs of AI writing", slop-score)
# ---------------------------------------------------------------------------

EN_SLOP_WORDS = r"\b(?:delv(?:e|es|ed|ing)|tapestry|testament|intricate|intricacies|pivotal|underscor(?:e|es|ed|ing)|showcas(?:e|es|ed|ing)|vibrant|realm|foster(?:s|ed|ing)?|crucial|enhanc(?:e|es|ed|ing)|garner(?:s|ed)?|boasts?|meticulous(?:ly)?|seamless(?:ly)?|robust|comprehensive|multifaceted|nuanced|leverag(?:e|es|ed|ing)|holistic|transformative|unparalleled|groundbreaking|cutting-edge|game-changer|embark(?:s|ed)?|elevat(?:e|es|ed|ing)|unlock(?:s|ed|ing)?|harness(?:es|ed|ing)?|paramount|myriad|plethora|bustling|nestled|renowned|enduring|ever-evolving|interplay|navigat(?:e|es|ing) the|landscape|commendable|noteworthy|invaluable|indelible|profound|resonat(?:e|es|ed)|align(?:s|ed)? with|additionally|furthermore|moreover)\b"

EN_INFLATION = [
    ("testament/serves as", r"\b(?:stands|serves) as an? (?:testament|reminder|symbol|beacon)|\ba testament to\b", 1.0),
    ("pivotal role", r"\bplay(?:s|ed|ing)? an? (?:crucial|pivotal|vital|significant|key|important|central) role\b", 1.0),
    ("underscores importance", r"\bunderscor(?:e|es|ed|ing) the (?:importance|significance|need)\b|\bhighlight(?:s|ed|ing)? the importance\b", 1.0),
    ("marking a milestone", r"\bmark(?:s|ed|ing)? an? (?:significant|pivotal|major|important) (?:milestone|shift|moment|step)\b", 1.0),
    ("today's landscape", r"\bin today'?s (?:fast-paced|digital|ever-changing|rapidly evolving|modern) (?:world|landscape|age|era)\b|\bevolving landscape\b", 1.0),
    ("it is important to note", r"\bit(?: is|'s) (?:important|worth|crucial|essential) to (?:note|remember|recognize|mention)\b", 1.0),
    ("rich heritage", r"\brich (?:cultural )?(?:heritage|history|tapestry)\b|\bin the heart of\b|\bdeeply rooted\b|\bleft an indelible mark\b", 1.0),
    ("conclusion stock", r"\b(?:In conclusion|In summary|To sum up|Overall|Ultimately),", 1.0),
    ("vague attribution", r"\b(?:experts|observers|critics|many) (?:say|believe|argue|note)\b|\bis widely (?:regarded|considered|recognized)\b", 0.7),
]

_EN_ANTI = re.compile(r"\bnot (?:just|only|merely|simply)\b[^.;!?]{1,60}?\b(?:but|it'?s|it is)\b|\bisn'?t just\b|\bit'?s not about\b[^.;!?]{1,60}?\bit'?s about\b|\bnot\b[^.;!?,]{1,40}, but\b", re.I)
EN_INIT_CONN = ["In addition", "In conclusion", "As a result", "On the other hand", "Additionally", "Moreover",
                "Furthermore", "However", "Ultimately", "Overall", "Notably", "Importantly", "Consequently", "Thus",
                "Hence", "Indeed", "Crucially", "Similarly", "Likewise"]


def en_slop_words(units, it: Item):
    rx = re.compile(EN_SLOP_WORDS, re.I)
    hits, counts = [], Counter()
    words = sum(len(re.findall(r"[A-Za-z']+", u.text)) for u in units)
    for u, m in _finditer_units(rx, units):
        hits.append((u.start + m.start(), u.start + m.end()))
        counts[m.group(0).lower()] += 1
    if words < 50:
        it.detail = f"{len(hits)}건 (단어 50개 미만)"
        it.hits = hits
        return
    it.value = len(hits) / words * 100
    it.detail = f"{len(hits)}건, 100단어당 {it.value:.2f}"
    if counts:
        it.detail += " · " + ", ".join(f"{k} {v}" for k, v in counts.most_common(5))
    it.score = ramp(it.value, 0.3, 2.5)
    it.hits = hits


# ---------------------------------------------------------------------------
# Item registry and total
# ---------------------------------------------------------------------------

# 근거: KatFish(쉼표·띄어쓰기·품사) / Beyond Surface Cues(표면 신호 가중을 낮게, 여러 층위를 섞음)
# / slop-score·Antislop(어휘·반복 n-gram·not-X-but-Y) / im-not-ai 분류표(A·C·D·E·F·H·J 항목 실측).
KO_ITEMS = [
    ("comma_connective", "연결어미·접속부사 뒤 쉼표", "surface", 0.07, "KatFish 쉼표, C-11"),
    ("comma_inclusion", "쉼표 든 문장 비율", "surface", 0.04, "KatFish 쉼표 포함률, C-12"),
    ("em_dash", "대시(—) 남용", "surface", 0.04, "J-3, Wikipedia Signs of AI writing"),
    ("translationese", "번역투 패턴", "lexical", 0.10, "A-1~A-19, 장르 공통 AI 티"),
    ("ai_lexicon", "AI 어휘(im-not-ai 어휘 사전)", "lexical", 0.09, "lexicon.json 115개"),
    ("generic_words", "정도부사·만능 동사·~적 N", "lexical", 0.08, "F-1, F-5, F-7, I-6"),
    ("antithesis", "부정 대구(A가 아니라 B)", "structural", 0.10, "C-8, slop-score not-X-but-Y"),
    ("mechanical_parallel", "기계적 병렬·같은 틀 반복", "structural", 0.07, "C-1, D-3, Slop 템플릿성"),
    ("sentence_initial", "문두 접속사 비율", "structural", 0.05, "H-1, KatFish 결산 어휘"),
    ("repeated_trigram", "반복 3-gram 비율", "structural", 0.06, "slop-score·Antislop 반복 n-gram"),
    ("burstiness", "문장 길이 분산(장문 부재)", "structural", 0.04, "E-1"),
    ("ending_repetition", "같은 종결어미 연속", "structural", 0.03, "E-2"),
    ("inflation", "과장된 의미 부여·상투 결론", "discourse", 0.13, "D-1·2·4·6·8·9·10·12, A-21·23, G-1, I-4, Slop 어조"),
    ("elegant_variation", "같은 대상 바꿔 부르기", "discourse", 0.10, "Wikipedia elegant variation, Slop 밀도"),
    ("comma_run_on", "쉼표로 길게 이어 쓴 줄", "structural", 0.06, "korean-polish 자체 규칙(오너 지적 2026-12)"),
]
KIWI_ITEMS = [
    ("spacing", "규범적 띄어쓰기(의존명사)", "morphology", 0.03, "KatFish 띄어쓰기"),
    ("pos_diversity", "품사 3-gram 다양도", "morphology", 0.04, "KatFish 품사 조합"),
]
EN_ITEMS = [
    ("em_dash", "em dash overuse", "surface", 0.10, "Wikipedia Signs of AI writing"),
    ("slop_words", "AI vocabulary (delve, tapestry…)", "lexical", 0.25, "Wikipedia Signs of AI writing, slop-score"),
    ("antithesis", "not X but Y", "structural", 0.15, "slop-score, Antislop"),
    ("sentence_initial", "sentence-initial connectives", "structural", 0.08, "Wikipedia (Additionally/Moreover)"),
    ("mechanical_parallel", "rule of three / same openers", "structural", 0.05, "Wikipedia rule of three"),
    ("repeated_trigram", "repeated trigrams", "structural", 0.10, "slop-score, Antislop"),
    ("burstiness", "sentence-length variance", "structural", 0.07, "Slop templatedness"),
    ("inflation", "puffery / significance inflation", "discourse", 0.20, "Wikipedia undue emphasis, Slop tone"),
    ("comma_run_on", "comma run-on line (쉼표로 길게 이어 쓴 줄)", "structural", 0.06, "korean-polish rule (owner report 2026-12)"),
]

# 개조식(이력서·보고·슬라이드)은 짧은 항목과 같은 종결(~함)이 정상이다.
# 같은 라벨(개요·역할·성과)이 되풀이되는 틀도 개조식에서는 정상이라 반복 3-gram도 뺀다.
FAMILY_ZERO = {"개조식": {"burstiness", "ending_repetition", "repeated_trigram"}, "실용문": {"ending_repetition"}}


def _genre_family(genre_id):
    if not genre_id:
        return None
    try:
        sys.path.insert(0, str(HERE))
        import gemini_polish  # noqa: WPS433
        return gemini_polish.load_genre(genre_id).family
    except Exception as e:  # noqa: BLE001
        raise InputError(f"글 종류 '{genre_id}'를 찾지 못했습니다") from e


def grade(total: float | None) -> str:
    if total is None:
        return "판단 불가"
    if total < 20:
        return "낮음"
    if total < 35:
        return "보통"
    if total < 50:
        return "높음"
    return "매우 높음"


def run_on_profile(family: str | None, override: str | None = None) -> str:
    """쉼표 나열 검사 강도: 직접 준 값(strict·normal·prose·off) > 글 계열 > normal."""
    if override and override != "auto":
        if override not in RUN_ON_PROFILES:
            raise InputError(f"run_on 값은 auto, {', '.join(RUN_ON_PROFILES)} 중 하나여야 합니다: {override}")
        return override
    return FAMILY_RUN_ON.get(family or "", "normal")


def score_doc(doc: Doc, genre: str | None = None, lang: str = "auto", use_kiwi: bool = False,
              run_on: str | None = None) -> dict:
    lang = detect_lang(doc.plain) if lang == "auto" else lang
    units = split_units(doc.plain, lang) if lang in ("ko", "en") else []
    family = _genre_family(genre)
    if family is None and units and doc.list_starts:
        in_list = sum(1 for u in units if doc.plain.rfind("\n", 0, u.start) + 1 in doc.list_starts)
        if in_list / len(units) >= 0.6:
            family = "개조식"
    defs = (KO_ITEMS + (KIWI_ITEMS if use_kiwi else [])) if lang == "ko" else EN_ITEMS
    items = {k: Item(k, lab, cat, w, basis=b) for k, lab, cat, w, b in defs}
    hangul = len(_HANGUL.findall(doc.plain))
    if lang == "ko":
        ko_comma_connective(units, items["comma_connective"])
        comma_inclusion(units, items["comma_inclusion"])
        em_dash(units, items["em_dash"])
        _pattern_item(units, items["translationese"], KO_TRANSLATIONESE, 0.05, 0.40)
        ko_ai_lexicon(units, items["ai_lexicon"], genre)
        _pattern_item(units, items["generic_words"], KO_GENERIC, 4.0, 14.0, per="chars", hangul_chars=hangul)
        antithesis(units, items["antithesis"])
        mechanical_parallel(units, items["mechanical_parallel"], "ko")
        ko_sentence_initial(units, items["sentence_initial"])
        repeated_trigram(units, items["repeated_trigram"], "ko")
        burstiness(units, items["burstiness"], "ko")
        ending_repetition(units, items["ending_repetition"])
        _pattern_item(units, items["inflation"], KO_INFLATION, 0.03, 0.25)
        elegant_variation(units, items["elegant_variation"])
        if use_kiwi:
            kiwi_items(units, items["spacing"], items["pos_diversity"])
    elif lang == "en":
        em_dash(units, items["em_dash"], 0.05, 0.40)
        en_slop_words(units, items["slop_words"])
        antithesis(units, items["antithesis"], _EN_ANTI, 0.02, 0.15)
        ko_sentence_initial(units, items["sentence_initial"], 0.08, 0.30, EN_INIT_CONN)
        mechanical_parallel(units, items["mechanical_parallel"], "en")
        repeated_trigram(units, items["repeated_trigram"], "en")
        burstiness(units, items["burstiness"], "en")
        _pattern_item(units, items["inflation"], EN_INFLATION, 0.02, 0.20)
    if lang in ("ko", "en"):
        comma_run_on(doc, units, items["comma_run_on"], lang, run_on_profile(family, run_on))
    for k in FAMILY_ZERO.get(family or "", set()):
        if k in items:
            items[k].weight = 0.0
            items[k].detail = (items[k].detail + " · " if items[k].detail else "") + f"{family} 글이라 총점에서 뺌"
    return _assemble(doc, items, lang, genre, len(units), use_kiwi)


def _assemble(doc, items, lang, genre, n_units, use_kiwi) -> dict:
    scored = [it for it in items.values() if it.score is not None and it.weight > 0]
    wsum = sum(it.weight for it in scored)
    total = round(sum(it.weight * it.score for it in scored) / wsum, 1) if wsum else None
    cats = {}
    for cat in CATEGORY_LABEL:
        cs = [it for it in scored if it.category == cat]
        if cs:
            cw = sum(it.weight for it in cs)
            cats[cat] = {"label": CATEGORY_LABEL[cat], "score": round(sum(it.weight * it.score for it in cs) / cw, 1),
                         "weight_share": round(cw / wsum, 3)}
    out_items = []
    for it in items.values():
        hits = []
        for h in it.hits:
            s, e = h[0], h[1]
            d = doc.loc(s)
            d["text"] = _snippet(doc.plain, s, e)
            if len(h) > 2:
                d["rule"] = h[2]
            hits.append(d)
        out_items.append({"key": it.key, "label": it.label, "category": it.category, "weight": it.weight,
                          "score": it.score, "value": None if it.value is None else round(it.value, 4),
                          "detail": it.detail, "basis": it.basis, "hit_count": len(hits), "hits": hits})
    return {"tool": "kp-score", "version": VERSION, "path": doc.path, "lang": lang, "genre": genre,
            "engine": "regex+kiwi" if use_kiwi else "regex", "total": total, "grade": grade(total),
            "categories": cats, "units": n_units, "chars": len(doc.plain.strip()), "items": out_items}


def _snippet(plain: str, s: int, e: int, pad: int = 14, max_span: int = 90) -> str:
    a, b = max(0, s - pad), min(len(plain), e + pad)
    mid = plain[s:e]
    if len(mid) > max_span:  # 줄 전체를 짚는 항목(쉼표 나열)은 앞뒤만 보여 준다
        mid = mid[:max_span - 25] + " … " + mid[-20:]
    t = plain[a:s] + "[" + mid + "]" + plain[e:b]
    return ("…" if a > 0 else "") + re.sub(r"\s+", " ", t).strip() + ("…" if b < len(plain) else "")


def aggregate(results: list[dict]) -> dict:
    ok = [r for r in results if r.get("total") is not None]
    units = sum(r["units"] for r in ok)
    total = round(sum(r["total"] * r["units"] for r in ok) / units, 1) if units else None
    worst = sorted(ok, key=lambda r: -r["total"])[:5]
    return {"files": len(results), "scored": len(ok), "total": total, "grade": grade(total), "units": units,
            "worst": [{"path": r["path"], "total": r["total"]} for r in worst]}


# ---------------------------------------------------------------------------
# Compare (before/after)
# ---------------------------------------------------------------------------

def compare(before: dict, after: dict) -> dict:
    rows = []
    bi = {i["key"]: i for i in before["items"]}
    for ia in after["items"]:
        ib = bi.get(ia["key"], {})
        b_hits = Counter(_hit_key(h) for h in ib.get("hits", []))
        new = []
        for h in ia["hits"]:
            k = _hit_key(h)
            if b_hits[k] > 0:
                b_hits[k] -= 1
            else:
                new.append(h)
        sb, sa = ib.get("score"), ia["score"]
        rows.append({"key": ia["key"], "label": ia["label"], "before": sb, "after": sa,
                     "delta": None if sb is None or sa is None else round(sa - sb, 1),
                     "hits_before": ib.get("hit_count", 0), "hits_after": ia["hit_count"], "new_hits": new})
    tb, ta = before["total"], after["total"]
    return {"tool": "kp-score", "mode": "compare", "version": VERSION, "before": {"path": before["path"], "total": tb, "grade": before["grade"]},
            "after": {"path": after["path"], "total": ta, "grade": after["grade"]},
            "delta": None if tb is None or ta is None else round(ta - tb, 1), "items": rows}


def _hit_key(h: dict) -> str:
    t = h.get("text", "")
    m = re.search(r"\[(.*?)\]", t)
    return (h.get("rule", "") + "|" + (m.group(1) if m else t)).strip()


# ---------------------------------------------------------------------------
# Lines mode (dialogue packs)
# ---------------------------------------------------------------------------

_PLACEHOLDER = re.compile(r"\{[^{}]*\}|%\d*\$?[sd]|\$\{[^}]*\}|\{\{[^}]*\}\}")


def _norm_line(s: str) -> str:
    return re.sub(r"\s+", " ", _PLACEHOLDER.sub("{}", s)).strip()


def _bigrams(s: str) -> set:
    s = re.sub(r"[^\w가-힣]", "", s.lower())
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s}


def _tone_stripped(s: str) -> str:
    """말투만 바꾼 같은 문장을 잡으려고 어절마다 끝 음절(어미·말꼬리)을 뗀다."""
    ws = [re.sub(r"[^\w가-힣{}]", "", w) for w in _norm_line(s).split()]
    return " ".join(w[:-1] if len(w) >= 3 else w for w in ws if w)


def dice(a: set, b: set) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def _phrases(s: str) -> set:
    ws = [re.sub(r"[^\w가-힣{}]", "", w) for w in _norm_line(s).split()]
    ws = [w for w in ws if w]
    return {" ".join(ws[i:i + n]) for n in (2, 3) for i in range(len(ws) - n + 1)}


def _opener(s: str) -> str:
    t = _norm_line(s)
    m = re.match(r"[^\s,!?.…~]+[,!?.…~]*", t)
    return m.group(0) if m else ""


def _closer(s: str) -> str:
    ws = re.sub(r"[\s!?.…~♪♡♥😊-🙏]+$", "", _norm_line(s)).split()
    return re.sub(r"[^\w가-힣{}]", "", ws[-1]) if ws else ""


def _end_punct(s: str) -> str:
    t = _norm_line(s).rstrip()
    t = re.sub(r"[\U0001F300-\U0001FAFF♪♡♥☆★]+$", "", t).rstrip()
    if t.endswith(("!", "！")):
        return "!"
    if t.endswith(("?", "？")):
        return "?"
    if t.endswith(("…", "...")):
        return "…"
    if t.endswith(("~", "～")):
        return "~"
    if t.endswith("."):
        return "."
    return "none"


SIM_THRESHOLD = 0.6
PHRASE_MIN_LINES = 4  # "3줄 넘게 반복된 구절"


def lines_report(groups: dict) -> dict:
    """groups: {group_name: [(line_text, loc_dict), ...]} → 캐릭터별·캐릭터 간 지표와 점수."""
    norm = {g: [(_norm_line(t), loc) for t, loc in ls if _norm_line(t)] for g, ls in groups.items()}
    bigr = {g: [_bigrams(t) for t, _ in ls] for g, ls in norm.items()}
    tone = {g: [_bigrams(_tone_stripped(t)) for t, _ in ls] for g, ls in norm.items()}
    out_groups, phrase_groups = [], defaultdict(set)
    for g, ls in norm.items():
        n = len(ls)
        if not n:
            continue
        overlap, near_pairs = set(), []
        for i in range(n):
            for j in range(i + 1, n):
                if dice(bigr[g][i], bigr[g][j]) >= SIM_THRESHOLD:
                    overlap.update((i, j))
                    if len(near_pairs) < 8:
                        near_pairs.append([ls[i][0], ls[j][0]])
        ph = defaultdict(set)
        for i, (t, _) in enumerate(ls):
            for p in _phrases(t):
                ph[p].add(i)
                phrase_groups[p].add(g)
        rep_phr = {p: ids for p, ids in ph.items() if len(ids) >= PHRASE_MIN_LINES}
        for ids in rep_phr.values():
            overlap.update(ids)
        openers = Counter(_opener(t) for t, _ in ls)
        closers = Counter(_closer(t) for t, _ in ls)
        puncts = Counter(_end_punct(t) for t, _ in ls)
        top_o = openers.most_common(1)[0] if openers else ("", 0)
        top_c = closers.most_common(1)[0] if closers else ("", 0)
        m = {
            "lines": n,
            "intra_overlap": round(len(overlap) / n, 3),
            "top_opener": {"text": top_o[0], "count": top_o[1], "share": round(top_o[1] / n, 3)},
            "top_closer": {"text": top_c[0], "count": top_c[1], "share": round(top_c[1] / n, 3)},
            "punct": {k: round(v / n, 3) for k, v in puncts.most_common()},
            "repeated_phrases": sorted(([p, len(ids)] for p, ids in rep_phr.items()), key=lambda x: -x[1])[:8],
            "near_duplicates": near_pairs,
            "openers": openers.most_common(5),
            "closers": closers.most_common(5),
        }
        out_groups.append((g, m))
    # cross-group: same sentence with only the tone changed
    names = [g for g, _ in out_groups]
    cross_lines, cross_pairs = {g: set() for g in names}, []
    for a_i, a in enumerate(names):
        for b in names[a_i + 1:]:
            for i, ta in enumerate(tone[a]):
                for j, tb in enumerate(tone[b]):
                    if dice(ta, tb) >= SIM_THRESHOLD:
                        cross_lines[a].add(i)
                        cross_lines[b].add(j)
                        if len(cross_pairs) < 12:
                            cross_pairs.append({a: norm[a][i][0], b: norm[b][j][0]})
    shared = sorted(([p, sorted(gs)] for p, gs in phrase_groups.items() if len(gs) >= 2 and len(p.replace(" ", "")) >= 4),
                    key=lambda x: (-len(x[1]), x[0]))
    total_lines = sum(m["lines"] for _, m in out_groups) or 1
    res_groups = []
    for g, m in out_groups:
        m["cross_similar"] = round(len(cross_lines[g]) / m["lines"], 3)
        m["score"] = _lines_score(m)
        m["grade"] = grade(m["score"])
        res_groups.append({"group": g, **m})
    cross_rate = round(sum(len(v) for v in cross_lines.values()) / total_lines, 3)
    overall = round(sum(r["score"] * r["lines"] for r in res_groups) / total_lines, 1) if res_groups else None
    return {"tool": "kp-score", "mode": "lines", "version": VERSION, "total": overall, "grade": grade(overall),
            "groups": res_groups, "cross_similar_rate": cross_rate, "cross_pairs": cross_pairs,
            "shared_phrases": shared[:15]}


def _lines_score(m: dict) -> float:
    parts = [
        (0.30, ramp(m["intra_overlap"], 0.05, 0.30)),
        (0.20, ramp(m["cross_similar"], 0.02, 0.15)),
        (0.15, ramp(m["top_opener"]["share"], 0.05, 0.15)),
        (0.15, ramp(m["top_closer"]["share"], 0.08, 0.20)),
        (0.20, ramp(m["punct"].get("!", 0.0), 0.40, 0.80)),
    ]
    return round(sum(w * s for w, s in parts), 1)


def lines_from_paths(paths, json_keys=None, group="file", label_key=None) -> dict:
    groups: dict = defaultdict(list)
    for p in paths:
        doc = load_doc(p, json_keys=json_keys)
        data = json.loads(doc.raw) if doc.kind == "json" else None
        label = data.get(label_key) if label_key and isinstance(data, dict) else None
        base = label or (Path(p).parent.name if Path(p).name in ("character.json", "index.json") else Path(p).stem)
        if doc.kind == "json" and doc.segments:
            for path, s, e in doc.segments:
                if group == "top":
                    g = str(path[0]) if path else base
                elif group.startswith("key:"):
                    g = _sibling_value(data, path, group[4:]) or base
                else:
                    g = base
                groups[g].append((doc.plain[s:e], doc.loc(s)))
        else:
            pos = 0
            for line in doc.plain.splitlines(keepends=True):
                if line.strip():
                    groups[base].append((line.strip(), doc.loc(pos)))
                pos += len(line)
    rep = lines_report(groups)
    rep["files"] = list(paths)
    return rep


def _sibling_value(data, path, key):
    node = data
    best = None
    for p in path[:-1]:
        try:
            node = node[p]
        except (KeyError, IndexError, TypeError):
            return best
        if isinstance(node, dict) and isinstance(node.get(key), str):
            best = node[key]
    return best


# ---------------------------------------------------------------------------
# Human-readable output
# ---------------------------------------------------------------------------

def fmt_score(r: dict, max_hits: int = 3) -> str:
    out = [f"{r['path']}  [{r['lang']}{'/' + r['genre'] if r.get('genre') else ''}, {r['engine']}]",
           f"AI 티 점수: {_num(r['total'])} / 100 ({r['grade']})  · 문장 {r['units']}개"]
    if r["categories"]:
        out.append("  층위: " + " · ".join(f"{c['label']} {c['score']:.0f}" for c in r["categories"].values()))
    for it in sorted(r["items"], key=lambda i: -(i["score"] or -1) * (1 if i["weight"] else 0.01)):
        s = "  -" if it["score"] is None else f"{it['score']:5.0f}"
        w = "" if it["weight"] else " (총점 제외)"
        out.append(f"  {s}  {it['label']}{w}: {it['detail']}")
        for h in it["hits"][:max_hits]:
            where = f"{h['line']}:{h['col']}" + (f" #{h['data_id']}" if h.get("data_id") else "")
            out.append(f"         {where}  {h['text']}")
            if it["key"] == "comma_run_on" and h.get("rule"):
                out.append(f"           {h['rule']}")
        if len(it["hits"]) > max_hits:
            out.append(f"         … 외 {len(it['hits']) - max_hits}곳")
    return "\n".join(out)


def _num(v) -> str:
    return "-" if v is None else f"{v:.1f}"


def fmt_compare(c: dict, max_hits: int = 3) -> str:
    d = c["delta"]
    out = [f"AI 티 점수: {_num(c['before']['total'])} → {_num(c['after']['total'])}"
           + ("" if d is None else f" ({d:+.1f})") + f"  [{c['before']['grade']} → {c['after']['grade']}]",
           f"  {'항목':<26} {'전':>5} {'후':>5} {'변화':>6}  걸린 곳(전→후)"]
    for r in c["items"]:
        dd = "" if r["delta"] is None else f"{r['delta']:+.0f}"
        out.append(f"  {r['label']:<26} {_num(r['before']):>5} {_num(r['after']):>5} {dd:>6}  {r['hits_before']}→{r['hits_after']}")
    new = [(r["label"], h) for r in c["items"] for h in r["new_hits"]]
    if new:
        out.append("  새로 생긴 AI 티:")
        for label, h in new[: max_hits * 4]:
            out.append(f"    {label} {h['line']}:{h['col']}  {h['text']}")
    return "\n".join(out)


def fmt_lines(rep: dict) -> str:
    out = [f"대사 묶음 점수: {_num(rep['total'])} / 100 ({rep['grade']}) · 캐릭터 간 유사 문장 {rep['cross_similar_rate']:.0%}"]
    for g in rep["groups"]:
        p = g["punct"]
        out.append(f"  {g['group']} ({g['lines']}줄): {g['score']:.0f}점 · 캐릭터 안 겹침 {g['intra_overlap']:.0%}"
                   f" · 캐릭터 간 유사 {g['cross_similar']:.0%}"
                   f" · 시작어 '{g['top_opener']['text']}' {g['top_opener']['count']}줄"
                   f" · 맺음말 '{g['top_closer']['text']}' {g['top_closer']['count']}줄"
                   f" · 느낌표 {p.get('!', 0):.0%}")
        if g["repeated_phrases"]:
            out.append("      반복 구절: " + ", ".join(f"'{t}'×{n}" for t, n in g["repeated_phrases"][:4]))
    if rep["shared_phrases"]:
        out.append("  여러 캐릭터 공통 표현: " + ", ".join(f"'{p}'({len(gs)})" for p, gs in rep["shared_phrases"][:6]))
    for pair in rep["cross_pairs"][:4]:
        out.append("  말투만 다른 같은 문장: " + " / ".join(f"{k}: {v}" for k, v in pair.items()))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _score_paths(paths, a) -> list[dict]:
    res = []
    for p in paths:
        doc = load_doc(p, kind=getattr(a, "kind", None), json_keys=_keys(getattr(a, "json_keys", None)))
        res.append(score_doc(doc, a.genre, a.lang, a.kiwi, a.run_on))
    return res


def _keys(s):
    return [k.strip() for k in s.split(",") if k.strip()] if s else None


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    ap = argparse.ArgumentParser(prog="kp-score", description="한국어·영어 글의 AI 티 점수(0~100)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--genre", help="글 종류 id (genres/*.md, 예: resume, column)")
        p.add_argument("--lang", default="auto", choices=["auto", "ko", "en"])
        p.add_argument("--kind", choices=["html", "md", "text", "json", "xml"], help="파일 형식 강제")
        p.add_argument("--json-keys", help="JSON에서 이 키 아래 문자열만 (쉼표로 여러 개)")
        p.add_argument("--kiwi", action="store_true", help="kiwipiepy 형태소 항목 추가")
        p.add_argument("--run-on", choices=["auto"] + list(RUN_ON_PROFILES), default="auto",
                       help="쉼표 나열 줄 검사 강도 (기본: 글 종류 계열로 정함 — 개조식 strict, 실용문 normal, 산문 prose, 창작·법률 off)")
        p.add_argument("--json", action="store_true", help="JSON 출력")
        p.add_argument("--max-hits", type=int, default=3)

    s = sub.add_parser("score")
    s.add_argument("paths", nargs="+")
    s.add_argument("--fail-above", type=float)
    common(s)
    c = sub.add_parser("compare")
    c.add_argument("--before", required=True)
    c.add_argument("--after", required=True)
    c.add_argument("--fail-above", type=float)
    common(c)
    ln = sub.add_parser("lines")
    ln.add_argument("paths", nargs="+")
    ln.add_argument("--json-keys")
    ln.add_argument("--group", default="file", help="file(파일=캐릭터) | top(최상위 키) | key:NAME(이 키 값으로)")
    ln.add_argument("--label-key", help="파일 그룹 이름으로 쓸 JSON 최상위 키 (예: name)")
    ln.add_argument("--json", action="store_true")
    ln.add_argument("--fail-above", type=float)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "score":
            paths = expand_paths(a.paths)
            if not paths:
                raise InputError("검사할 파일이 없습니다")
            res = _score_paths(paths, a)
            total = res[0]["total"] if len(res) == 1 else aggregate(res)["total"]
            if a.json:
                print(json.dumps(res[0] if len(res) == 1 else {"files": res, "aggregate": aggregate(res)},
                                 ensure_ascii=False, indent=2))
            else:
                print("\n\n".join(fmt_score(r, a.max_hits) for r in res))
                if len(res) > 1:
                    ag = aggregate(res)
                    print(f"\n전체 {ag['files']}개 파일: {_num(ag['total'])} ({ag['grade']})")
        elif a.cmd == "compare":
            rb = _score_paths([a.before], a)[0]
            ra = _score_paths([a.after], a)[0]
            cmp = compare(rb, ra)
            total = ra["total"]
            print(json.dumps(cmp, ensure_ascii=False, indent=2) if a.json else fmt_compare(cmp, a.max_hits))
        else:
            paths = expand_paths(a.paths)
            rep = lines_from_paths(paths, _keys(a.json_keys), a.group, a.label_key)
            total = rep["total"]
            print(json.dumps(rep, ensure_ascii=False, indent=2) if a.json else fmt_lines(rep))
    except InputError as e:
        print(str(e), file=sys.stderr)
        return 2
    if a.fail_above is not None and total is not None and total > a.fail_above:
        print(f"AI 티 점수 {total:.1f} > 기준 {a.fail_above:g}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
