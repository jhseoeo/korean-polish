---
name: polish
description: AI가 쓴 한글 글을 humanize-korean으로 윤문(AI 티 제거)한 뒤 Gemini로 한 번 더 자연스럽게 다듬고, 내용이 바뀐 문장은 원래대로 되돌린다. 트리거 — "/polish", "제미나이로 다듬어줘", "Gemini로 다듬어줘", "윤문하고 다듬어줘", "글 자연스럽게 다듬어줘(제미나이)", "Gemini 키 바꿔줘". AI 티 제거만 원하면 /humanize, 제미나이 다듬기만 원하면 --skip-humanize.
argument-hint: "[다듬을 텍스트 또는 .txt/.md 파일 경로] [--skip-humanize] [장르: 칼럼|리포트|블로그|공적]"
---

# /polish — 윤문 + Gemini 다듬기

## 입력
$ARGUMENTS

- 비어 있으면 "다듬을 글을 붙여넣거나 파일 경로를 알려 주세요"라고 안내하고 끝낸다.
- `.txt`/`.md` 경로면 `Read`로 읽고, 아니면 텍스트 그대로 쓴다.
- `--skip-humanize`가 있으면 Phase 3을 건너뛴다.
- "키 바꿔줘"/"키 다시 등록" 요청이면 Phase 2의 키 등록만 하고 끝낸다.

사용자는 개발자가 아닐 수 있다(주로 윈도우). 모든 안내는 쉬운 한국어로, 명령어를 따라 치게 하지 말고 필요한 명령은 네가 직접 실행한다.

## 경로

- Bash 호출 사이에는 셸 변수가 남지 않는다. 아래 명령은 **매번 경로를 통째로 적어서** 실행한다.
- `{PY}`는 Phase 1에서 찾은 명령(`python3` | `python` | `py -3`), `{R}`은 `_workspace/{run_id}`(현재 폴더 기준, humanize-korean과 같은 규칙)를 뜻하는 자리표시다. 실행할 때 **실제 값으로 바꿔 적는다.**
- 모든 Python 실행 앞에 `PYTHONUTF8=1`을 붙인다 (윈도우 한글 깨짐 방지).

## Phase 1: Python 확인

```bash
bash "${CLAUDE_SKILL_DIR}/scripts/find_python.sh"
```

- 출력된 한 줄이 `{PY}`다. 이후 모든 Python 명령에 그 값을 그대로 적는다.
- **humanize-korean 절차에 나오는 `python3`도 전부 `{PY}` 값으로 바꿔 실행한다.**
- 실패(exit 1)하면 stderr의 설치 안내를 사용자에게 그대로 전하고 끝낸다.

## Phase 2: Gemini API 키 확인

```bash
PYTHONUTF8=1 {PY} "${CLAUDE_SKILL_DIR}/scripts/gemini_polish.py" status
```

- `key: set` → 다음 단계.
- `key: missing` → 아래처럼 안내하고, 사용자가 다음 메시지에 키를 붙여넣으면 등록한다.

  > Gemini API 키가 필요합니다(한 번만 하면 됩니다).
  > 1. https://aistudio.google.com/apikey 에 구글 계정으로 들어갑니다.
  > 2. "API 키 만들기(Create API key)"를 누르고, 만들어진 키(`AIza…`로 시작)를 복사합니다.
  > 3. 이 창에 키를 붙여넣어 주세요. 이 PC의 사용자 폴더에만 저장됩니다.

  등록은 **키를 명령줄 인자로 넘기지 말고** 표준 입력으로 넘긴다:

  ```bash
  PYTHONUTF8=1 {PY} "${CLAUDE_SKILL_DIR}/scripts/gemini_polish.py" setup-key <<'KEY'
  <붙여넣은 키>
  KEY
  ```

  출력에는 가려진 키만 나온다. 이후 대화에서 키를 다시 쓰거나 보여주지 않는다.

## Phase 3: 윤문 (humanize-korean)

`Skill` 도구로 `korean-polish:humanize-korean`을 발동해, 입력 글과 사용자가 준 옵션(장르·강도·`--strict`)을 그대로 넘긴다. 그 스킬의 절차를 끝까지 따른다(경로·게이트 포함, `python3`→`{PY}` 치환).

- 결과: `_workspace/{run_id}/final.md`. 이 run_id를 이후 단계에서 그대로 쓴다.
- 그 스킬의 "결과 전달"은 **사용자에게 출력하지 말고** 상태 한 줄(경로·등급)만 기억해 둔다. 최종 보고는 Phase 6에서 한 번만 한다.
- 등급이 D이거나 게이트가 `hold_and_report`면 Gemini 단계로 가지 말고, 그 결과를 보고한 뒤 사용자에게 계속할지 묻는다.

`--skip-humanize`면: `_workspace/{YYYY-MM-DD-NNN-polish}/`를 만들고 입력을 `final.md`로 저장한다.

## Phase 4: Gemini 다듬기

```bash
PYTHONUTF8=1 {PY} "${CLAUDE_SKILL_DIR}/scripts/gemini_polish.py" strip  --in {R}/final.md --out {R}/05_humanized.md
PYTHONUTF8=1 {PY} "${CLAUDE_SKILL_DIR}/scripts/gemini_polish.py" polish --in {R}/05_humanized.md --out {R}/06_gemini.md
```

실패 시(출력 파일은 만들어지지 않는다) stderr 메시지를 쉬운 말로 전하고, 윤문 결과(`05_humanized.md`)를 최종본으로 보고한다:

| exit | 뜻 | 할 일 |
|---|---|---|
| 2 | 키 없음/잘못됨 | Phase 2 키 등록 안내 후 재시도 제안 |
| 3 | 사용 한도 초과 | 잠시 뒤 다시 하라고 안내 |
| 4 | 차단·잘림·빈 응답 | 잘렸으면 글을 나눠 문단 묶음별로 다시 실행(각 묶음을 별도 파일로 `polish` 후 이어 붙임), 차단이면 윤문본으로 마무리 |
| 1 | 그 외(네트워크·모델 이름) | 메시지 전달 |

## Phase 5: 내용 보존 검사 (가장 중요)

Gemini는 다듬다가 내용을 더하거나 빼곤 한다. **자연스러움보다 내용 보존이 우선이다.**

1. 숫자·고유명사 기계 검사:
   ```bash
   PYTHONUTF8=1 {PY} "${CLAUDE_SKILL_DIR}/../../scripts/verify_gates.py" --before {R}/05_humanized.md --after {R}/06_gemini.md --json
   ```
   여기서는 **수치·golden 축만** 본다. 변경률·대구 축 경고는 Gemini 단계에선 무시한다(다듬기가 목적이므로).
2. `05_humanized.md`와 `06_gemini.md`를 문단 단위로 맞대어 읽고, 문장마다 확인한다:
   - 핵심 내용어(주어·목적어의 명사, 개념어), 숫자, 날짜, 이름, 인용문이 남아 있는가
   - 원문에 없던 주장·예시·수식어·결론이 붙지 않았는가
   - 단정/추측/당위(…다 / …일 수 있다 / …해야 한다)의 강도가 바뀌지 않았는가
   - 존댓말/반말, 문단 수, 마크다운 구조가 유지됐는가
3. 어긋난 문장은 **그 문장만** `05_humanized.md`의 해당 문장으로 되돌린다. 되돌린 문장 목록을 기억한다.
4. 결과를 `{R}/final_polished.md`로 저장한다. 되돌린 문장이 전체의 절반을 넘으면 Gemini 결과가 쓸모없었다는 뜻이니 `05_humanized.md`를 최종본으로 쓰고 그 사실을 보고한다.

## Phase 6: 보고

한 번에 아래만 출력한다.

1. 상태 한 줄: `윤문 {경로/등급} → Gemini({모델}) 다듬기 → 되돌린 문장 {N}개 · 최종: {파일 경로}`
2. 최종본 전문 (마크다운 블록)
3. Gemini가 바꾼 눈에 띄는 곳 3~5개: `전 → 후` 짧게
4. 되돌린 문장이 있으면 각각 한 줄로 이유(예: "숫자 43%가 '절반 가까이'로 바뀜")

## 키·모델 설정

- 키·모델은 사용자 폴더의 `config.json`에 있다(윈도우 `%APPDATA%\korean-polish\config.json`, 맥·리눅스 `~/.config/korean-polish/config.json`). 환경 변수 `GEMINI_API_KEY`가 있으면 그게 우선이다.
- 모델 바꾸기 요청("Pro로 해줘" 등)이면 config의 `model` 값을 바꿔 준다(예: `gemini-3.1-pro-preview`). 기본값은 `gemini-3.8-flash`. Pro 계열은 무료 키에서 막힐 수 있다고 알려 준다.
