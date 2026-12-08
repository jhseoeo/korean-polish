"""Gemini polish client for korean-polish. Python stdlib only.

Subcommands:
  setup-key                         read an API key from stdin and save it to the user config
  genres                            list genre profiles (id, family, humanize mode, names)
  check-structure --before A --after B   same HTML tags / markdown block skeleton? (exit 5 if not)
  strip --in A --out B              copy A to B without the trailing HUMANIZE-SUMMARY block
  status                            show whether a key is set (masked) and which model is used
  polish --in A --out B [--model M] [--genre ID] polish text file A with Gemini, write B

Exit codes: 0 ok, 1 other error, 2 key problem, 3 quota/rate limit, 4 blocked/truncated/empty,
5 structure differs, 6 genre must not be polished.
The API key is never printed in full.
"""
from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_MODEL = "gemini-4-hydrogen"
API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_TRIES = 4
TIMEOUT_SEC = 300

SYSTEM_INSTRUCTION = """당신은 한국어를 모국어로 쓰는 노련한 편집자입니다.
주어진 글을 자연스럽고 매끄러운 한국어 문장으로 다듬어 주세요.

반드시 지킬 것:
- 사실, 숫자, 이름, 인용, 주장은 하나도 빠뜨리거나 바꾸지 않습니다.
- 정보를 새로 덧붙이거나 지우지 않습니다. 예시·설명·결론을 추가하지 않습니다.
- 문단 나눔과 마크다운 형식(제목, 목록, 강조, 링크)을 그대로 유지합니다.
- 입력이 HTML이면 태그와 속성(data-id 등)을 한 글자도 바꾸지 않고, 태그 사이의 글자만 다듬습니다.
- 글의 어조(존댓말/반말, 문어체/구어체)와 장르를 유지합니다.
- 번역투, 어색한 피동, 기계적인 나열, 상투적인 표현을 자연스럽게 고칩니다.
- 연결어미(-고, -며, -지만, -면서, -아서/-어서) 바로 뒤에 쉼표를 새로 넣지 않습니다. 영어식 쉼표 습관은 한국어에서 AI 티입니다.

다듬은 글 본문만 출력합니다. 설명, 머리말, 따옴표, 코드 블록으로 감싸지 않습니다."""


GENRES_DIR = Path(__file__).resolve().parent.parent / "genres"


@dataclass
class Genre:
    id: str
    names: list
    family: str
    humanize: str
    humanize_genre: str
    tells: str
    polish: str
    rules: str


class PolishError(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code = code
        self.msg = msg


def _utf8_stdio() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def config_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    else:
        base = Path.home() / ".config"
    return base / "korean-polish" / "config.json"


def _read_config() -> dict:
    p = config_path()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_key() -> tuple[str | None, str]:
    env = os.environ.get("GEMINI_API_KEY", "").strip()
    if env:
        return env, "env"
    key = str(_read_config().get("api_key") or "").strip()
    if key:
        return key, "config"
    return None, "missing"


def load_model() -> str:
    return str(_read_config().get("model") or DEFAULT_MODEL)


def mask(key: str) -> str:
    if len(key) > 16:
        return f"{key[:4]}…{key[-4:]}"
    return "…" + key[-4:] if len(key) >= 8 else "…"


SUMMARY_MARK = "<!-- HUMANIZE-SUMMARY"


def strip_summary(text: str) -> str:
    """Drop humanize-korean's trailing <!-- HUMANIZE-SUMMARY --> report block, if any."""
    i = text.find(SUMMARY_MARK)
    if i < 0:
        return text
    return text[:i].rstrip() + "\n"


def _parse_genre(path: Path) -> Genre:
    raw = path.read_text(encoding="utf-8")
    head, _, body = raw.partition("\n---\n")
    meta = {}
    for line in head.splitlines():
        k, sep, v = line.partition(":")
        if sep:
            meta[k.strip()] = v.strip()
    return Genre(
        id=meta.get("id", path.stem),
        names=[n.strip() for n in meta.get("names", "").split(",") if n.strip()],
        family=meta.get("family", ""),
        humanize=meta.get("humanize", "skip"),
        humanize_genre=meta.get("humanize_genre", ""),
        tells=meta.get("tells", "none"),
        polish=meta.get("polish", "yes"),
        rules=body.strip(),
    )


def list_genres() -> list:
    return [_parse_genre(p) for p in sorted(GENRES_DIR.glob("*.md")) if not p.name.startswith("_")]


def load_genre(gid: str) -> Genre:
    p = GENRES_DIR / f"{gid}.md"
    if gid.startswith("_") or not p.is_file():
        ids = ", ".join(g.id for g in list_genres())
        raise PolishError(1, f"글 종류 '{gid}'를 찾을 수 없습니다. 가능한 값: {ids}")
    return _parse_genre(p)


def system_instruction(genre: Genre | None = None) -> str:
    if genre is None:
        return SYSTEM_INSTRUCTION
    parts = [SYSTEM_INSTRUCTION, f"[글 종류: {genre.names[0] if genre.names else genre.id}]\n{genre.rules}"]
    if genre.tells == "common":
        parts.append((GENRES_DIR / "_common-tells.md").read_text(encoding="utf-8").strip())
    return "\n\n".join(parts)


HTML_TAG = re.compile(r"<[^>]+>")
MD_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+")


def structure(text: str, is_html: bool) -> list:
    if is_html:
        return [" ".join(t.split()) for t in HTML_TAG.findall(text)]
    sk, in_fence = [], False
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.splitlines()
        first = lines[0].lstrip() if lines else ""
        if first.startswith("```"):
            sk.append("code")
            continue
        if first.startswith("#"):
            sk.append("h" + str(len(first) - len(first.lstrip("#"))))
            lines = lines[1:]
            if not lines:
                continue
        items = [MD_LIST.match(l) for l in lines]
        if any(items):
            sk.append("list:" + ",".join(f"{len(m.group(1))}{'o' if m.group(2)[0].isdigit() else 'u'}" for m in items if m))
        elif all(l.lstrip().startswith("|") for l in lines):
            sk.append(f"table:{len(lines)}")
        else:
            sk.append("p")
    return sk


def check_structure(before: str, after: str, is_html: bool) -> list:
    a, b = structure(before, is_html), structure(after, is_html)
    if a == b:
        return []
    import difflib
    return [l for l in difflib.unified_diff(a, b, "before", "after", lineterm="", n=0) if not l.startswith("@@")]


def build_request(text: str, model: str, genre: Genre | None = None) -> dict:
    return {
        "systemInstruction": {"parts": [{"text": system_instruction(genre)}]},
        "contents": [{"role": "user", "parts": [{"text": text}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 65536},
    }


def extract_text(resp: dict) -> str:
    cands = resp.get("candidates") or []
    if not cands:
        reason = (resp.get("promptFeedback") or {}).get("blockReason", "알 수 없음")
        raise PolishError(4, f"Gemini가 이 글을 처리하지 않았습니다 (차단 사유: {reason}).")
    cand = cands[0]
    finish = cand.get("finishReason", "STOP")
    if finish == "MAX_TOKENS":
        raise PolishError(4, "Gemini 응답이 길이 제한에 걸려 중간에 잘렸습니다. 글을 나눠서 다시 실행해 주세요.")
    if finish not in ("STOP", "FINISH_REASON_UNSPECIFIED"):
        raise PolishError(4, f"Gemini가 응답을 중단했습니다 (사유: {finish}).")
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        raise PolishError(4, "Gemini가 빈 응답을 보냈습니다.")
    return text


def _error_body(e: urllib.error.HTTPError) -> str:
    try:
        return e.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return ""


def call_gemini(text: str, model: str, key: str, genre: Genre | None = None) -> str:
    data = json.dumps(build_request(text, model, genre)).encode("utf-8")
    url = API_URL.format(model=model)
    last = ""
    for attempt in range(MAX_TRIES):
        req = urllib.request.Request(
            url, data=data, method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as r:
                return extract_text(json.loads(r.read().decode("utf-8")))
        except urllib.error.HTTPError as e:
            body = _error_body(e)
            if e.code in (429, 500, 502, 503, 504):
                last = f"HTTP {e.code}"
                if attempt < MAX_TRIES - 1:
                    time.sleep(min(2 ** attempt * 5, 60))
                    continue
                if e.code == 429:
                    raise PolishError(3, "Gemini 사용 한도(무료 할당량 또는 분당 호출 수)를 넘었습니다. 잠시 뒤 다시 시도하거나 AI Studio에서 한도를 확인해 주세요.")
                raise PolishError(1, f"Gemini 서버가 계속 응답하지 않습니다 ({last}). 잠시 뒤 다시 시도해 주세요.")
            if e.code in (401, 403) or "API_KEY_INVALID" in body or "API key not valid" in body:
                raise PolishError(2, "Gemini API 키가 올바르지 않거나 권한이 없습니다. 키를 다시 등록해 주세요.")
            if e.code == 404:
                raise PolishError(1, f"Gemini 모델 '{model}'을 찾을 수 없습니다. 설정 파일의 model 값을 확인해 주세요.")
            raise PolishError(1, f"Gemini 요청이 실패했습니다 (HTTP {e.code}).")
        except (urllib.error.URLError, TimeoutError, ConnectionError,
                http.client.HTTPException, ValueError) as e:
            # Timeouts / resets during getresponse() are not wrapped in URLError;
            # ValueError covers a non-JSON body.
            last = str(getattr(e, "reason", "") or e) or type(e).__name__
            if attempt < MAX_TRIES - 1:
                time.sleep(min(2 ** attempt * 5, 60))
                continue
            raise PolishError(1, f"Gemini 서버와 연결하거나 응답을 받는 데 실패했습니다 ({last}). 인터넷 연결을 확인하고 잠시 뒤 다시 시도해 주세요.")
    raise PolishError(1, "Gemini 호출에 실패했습니다.")


def _write_private(p: Path, content: str) -> None:
    """Write a file readable only by the current user (0600 on POSIX; Windows uses profile ACLs)."""
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp, p)


def cmd_setup_key() -> int:
    raw = sys.stdin.read().strip().strip("'\"").strip()
    if not raw:
        print("키가 비어 있습니다.", file=sys.stderr)
        return 2
    p = config_path()
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    cfg = _read_config()
    cfg["api_key"] = raw
    cfg.setdefault("model", DEFAULT_MODEL)
    _write_private(p, json.dumps(cfg, ensure_ascii=False, indent=2))
    print(f"키를 저장했습니다: {mask(raw)} → {p}")
    return 0


def cmd_status() -> int:
    key, src = load_key()
    if key:
        print(f"key: set ({mask(key)}, from {src})")
    else:
        print("key: missing")
    print(f"model: {load_model()}")
    print(f"config: {config_path()}")
    return 0 if key else 2


def cmd_polish(inp: str, out: str, model: str | None, genre_id: str | None = None) -> int:
    genre = None
    if genre_id:
        try:
            genre = load_genre(genre_id)
        except PolishError as e:
            print(e.msg, file=sys.stderr)
            return e.code
        if genre.polish == "refuse":
            print(f"'{genre.names[0]}' 같은 글은 다듬지 않습니다. {genre.rules}", file=sys.stderr)
            return 6
    key, _ = load_key()
    if not key:
        print("Gemini API 키가 등록되어 있지 않습니다.", file=sys.stderr)
        return 2
    try:
        text = strip_summary(Path(inp).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"파일을 읽지 못했습니다: {e}", file=sys.stderr)
        return 1
    try:
        result = call_gemini(text, model or load_model(), key, genre)
    except PolishError as e:
        print(e.msg, file=sys.stderr)
        return e.code
    Path(out).write_text(result.rstrip("\n") + "\n", encoding="utf-8")
    print(f"done: {out} ({len(text)}자 → {len(result)}자)")
    return 0


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    ap = argparse.ArgumentParser(prog="gemini_polish")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup-key")
    sub.add_parser("status")
    st = sub.add_parser("strip")
    st.add_argument("--in", dest="inp", required=True)
    st.add_argument("--out", required=True)
    p = sub.add_parser("polish")
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--model")
    p.add_argument("--genre")
    sub.add_parser("genres")
    cs = sub.add_parser("check-structure")
    cs.add_argument("--before", required=True)
    cs.add_argument("--after", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "setup-key":
        return cmd_setup_key()
    if a.cmd == "status":
        return cmd_status()
    if a.cmd == "strip":
        body = strip_summary(Path(a.inp).read_text(encoding="utf-8-sig"))
        Path(a.out).write_text(body, encoding="utf-8")
        print(f"done: {a.out}")
        return 0
    if a.cmd == "genres":
        for g in list_genres():
            print(f"{g.id}\t{g.family}\thumanize={g.humanize}{('/' + g.humanize_genre) if g.humanize_genre else ''}\t{', '.join(g.names)}")
        return 0
    if a.cmd == "check-structure":
        is_html = a.before.lower().endswith((".html", ".htm"))
        diff = check_structure(Path(a.before).read_text(encoding="utf-8-sig"),
                               Path(a.after).read_text(encoding="utf-8-sig"), is_html)
        if not diff:
            print("structure: same")
            return 0
        print("structure: DIFFERENT")
        print("\n".join(diff))
        return 5
    return cmd_polish(a.inp, a.out, a.model, a.genre)


if __name__ == "__main__":
    sys.exit(main())
