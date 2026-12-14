---
name: polish
description: AI가 쓴 한글 글을 글 종류(칼럼·블로그·보고서·논문·자소서·이력서·경력기술서·업무 메일·공지·보도자료·발표 자료·기술 문서·SNS 문구·사과문·소설 등 20종)에 맞춰 다듬는다. 산문은 humanize-korean으로 AI 티를 걷어낸 뒤 Gemini로 다듬고, 이력서·보고서 같은 개조식 글은 형식을 지킨 채 Gemini로만 다듬는다. 내용이 바뀐 문장은 원래대로 되돌린다. 트리거 — "/polish", "제미나이로 다듬어줘", "Gemini로 다듬어줘", "윤문하고 다듬어줘", "이력서 문장 다듬어줘", "Gemini 키 바꿔줘", "Gemini 모델 바꿔줘". 계약서·약관 같은 법률 문서는 다듬지 않는다.
argument-hint: "[다듬을 텍스트 또는 .txt/.md/.html 파일 경로] [종류: 이력서|칼럼|메일|…] [--skip-humanize]"
---

# /polish — 글 종류에 맞춘 윤문 + Gemini 다듬기

## 입력
$ARGUMENTS

- 비어 있으면 "다듬을 글을 붙여넣거나 파일 경로를 알려 주세요"라고 안내하고 끝낸다.
- `.txt`/`.md`/`.html` 경로면 `Read`로 읽고, 아니면 텍스트 그대로 쓴다. **원본 파일은 덮어쓰지 않는다.**
- "키 바꿔줘"/"키 다시 등록" → Phase 2의 키 등록만. "모델 바꿔줘" → 아래 「키·모델 설정」만.

사용자는 개발자가 아닐 수 있다(주로 윈도우). 모든 안내는 쉬운 한국어로, 명령어를 따라 치게 하지 말고 필요한 명령은 네가 직접 실행한다.

## 경로

- Bash 호출 사이에는 셸 변수가 남지 않는다. 아래 명령은 **매번 경로를 통째로 적어서** 실행한다.
- 자리표시: `{PY}` = Phase 1에서 찾은 명령(`python3` | `python` | `py -3`), `{G}` = `"${CLAUDE_SKILL_DIR}/scripts/gemini_polish.py"`, `{R}` = `_workspace/{run_id}`(현재 폴더 기준), `{X}` = 입력 확장자(HTML 입력이면 `html`, 그 외 `md`). 실행할 때 **실제 값으로 바꿔 적는다.**
- 모든 Python 실행 앞에 `PYTHONUTF8=1`을 붙인다 (윈도우 한글 깨짐 방지).

## Phase 0: 글 종류 정하기

```bash
PYTHONUTF8=1 {PY} {G} genres
```

출력: `id  계열  humanize=full/{장르}|skip  이름들`. 정의 파일은 `${CLAUDE_SKILL_DIR}/genres/{id}.md`.

1. 사용자가 말한 종류("종류: 이력서", "이 메일 다듬어줘", 파일 이름 `resume.html`)를 이름들과 맞춰 `id`를 고른다.
2. 말이 없으면 글 내용을 보고 추정한다 — 개조식 목록 위주인지, 인사말·서명이 있는지, 대사가 있는지, 코드가 있는지. **추정했으면 상태 줄에 "글 종류: 이력서(추정)"처럼 밝힌다.** 확신이 없으면(두 종류가 비슷하게 맞으면) 사용자에게 한 번 묻는다.
3. 어디에도 안 맞으면 `humanize=full`이면 `essay`, 개조식이면 `work-report`에 가깝게 고르고 그렇게 밝힌다.
4. `polish: refuse`인 종류(`legal`: 계약서·약관·법률 문서)면 다듬지 않는다고 이유와 함께 말하고 끝낸다. 맞춤법만 원하면 직접 고쳐 줄 수 있다고 안내한다.

**보내기 전 확인**: 글에 내부 메모·주석 블록(예: `class="memo"`, `<!-- -->`, "PDF 뽑을 때 뺄 것")이나 비공개로 보이는 정보가 있으면, Gemini(Google)로 보내기 전에 그 부분을 빼고 보낼지 사용자에게 묻는다.

## Phase 1: Python 확인

```bash
bash "${CLAUDE_SKILL_DIR}/scripts/find_python.sh"
```

- 출력된 한 줄이 `{PY}`다. **humanize-korean 절차에 나오는 `python3`도 전부 `{PY}` 값으로 바꿔 실행한다.**
- 실패(exit 1)하면 stderr의 설치 안내를 사용자에게 그대로 전하고 끝낸다.

## Phase 2: Gemini API 키 확인

```bash
PYTHONUTF8=1 {PY} {G} status
```

- `key: set` → 다음 단계.
- `key: missing` → 아래처럼 안내하고, 사용자가 다음 메시지에 키를 붙여넣으면 등록한다.

  > Gemini API 키가 필요합니다(한 번만 하면 됩니다).
  > 1. https://aistudio.google.com/apikey 에 구글 계정으로 들어갑니다.
  > 2. "API 키 만들기(Create API key)"를 누르고, 만들어진 키(`AIza…`로 시작)를 복사합니다.
  > 3. 이 창에 키를 붙여넣어 주세요. 이 PC의 사용자 폴더에만 저장됩니다.
  >
  > 무료 키로 보낸 글은 Google이 서비스 개선(학습)에 쓸 수 있습니다. 이력서처럼 민감한 글은 결제를 연결한 유료 키를 권합니다.

  등록은 **키를 명령줄 인자로 넘기지 말고** 표준 입력으로 넘긴다:

  ```bash
  PYTHONUTF8=1 {PY} {G} setup-key <<'KEY'
  <붙여넣은 키>
  KEY
  ```

  출력에는 가려진 키만 나온다. 이후 대화에서 키를 다시 쓰거나 보여주지 않는다.

## Phase 3: 윤문 (글 종류가 `humanize=full`일 때만)

`--skip-humanize`가 있거나 종류가 `humanize=skip`이면 건너뛴다: `_workspace/{YYYY-MM-DD}-polish-{id}/`를 만들고(이미 있으면 뒤에 `-2`, `-3`) 입력을 `{R}/05_input.{X}`로 저장한 뒤 Phase 4로 간다.

`humanize=full`이면 `Skill` 도구로 `korean-polish:humanize-korean`을 발동한다. 입력 글과 함께 **`장르: {humanize_genre 값}`**, 사용자가 준 강도·`--strict` 옵션을 넘긴다. 그 스킬의 절차를 끝까지 따른다(`python3`→`{PY}` 치환).

- 결과: `_workspace/{run_id}/final.md`. 이 run_id를 이후 단계에서 그대로 쓴다.
- 그 스킬의 "결과 전달"은 **사용자에게 출력하지 말고** 상태 한 줄(경로·등급)만 기억해 둔다. 최종 보고는 Phase 6에서 한 번만 한다.
- 등급이 D이거나 게이트가 `hold_and_report`면 Gemini 단계로 가지 말고, 그 결과를 보고한 뒤 계속할지 묻는다.
- 끝나면 요약 블록을 떼어 낸다:
  ```bash
  PYTHONUTF8=1 {PY} {G} strip --in {R}/final.md --out {R}/05_input.md
  ```

## Phase 4: Gemini 다듬기

```bash
PYTHONUTF8=1 {PY} {G} polish --genre {id} --in {R}/05_input.{X} --out {R}/06_gemini.{X}
```

글 종류의 규칙(`genres/{id}.md`)과, 개조식·실용문이면 공통 AI 티 목록이 Gemini 지시에 자동으로 붙는다.

실패 시(출력 파일은 만들어지지 않는다) stderr 메시지를 쉬운 말로 전하고, `05_input`을 최종본으로 보고한다:

| exit | 뜻 | 할 일 |
|---|---|---|
| 2 | 키 없음/잘못됨 | Phase 2 키 등록 안내 후 재시도 제안 |
| 3 | 사용 한도 초과 | 잠시 뒤 다시 하라고 안내 |
| 4 | 차단·잘림·빈 응답 | 잘렸으면 글을 문단(HTML이면 최상위 섹션) 묶음으로 나눠 각각 `polish` 후 이어 붙임, 차단이면 입력본으로 마무리 |
| 6 | 다듬지 않는 종류 | Phase 0-4대로 안내 |
| 1 | 그 외(네트워크·모델 이름) | 메시지 전달 |

## Phase 5: 형식·내용 보존 검사 (가장 중요)

**자연스러움보다 형식과 내용 보존이 우선이다.**

0. Gemini가 새로 넣은 연결어미 쉼표(C-11 AI 티)를 걷어 낸다. 원문에 있던 문장의 쉼표는 건드리지 않는다:
   ```bash
   PYTHONUTF8=1 {PY} "${CLAUDE_SKILL_DIR}/../../scripts/strip_injected_commas.py" --before {R}/05_input.{X} --after {R}/06_gemini.{X} --out {R}/06_gemini.{X} --json
   ```

1. 형식 검사 — HTML은 태그·속성(`data-id` 등)이 한 글자도 같아야 하고, 마크다운은 제목·문단·목록 항목 수가 같아야 한다:
   ```bash
   PYTHONUTF8=1 {PY} {G} check-structure --before {R}/05_input.{X} --after {R}/06_gemini.{X}
   ```
   exit 5면 출력된 차이 부분을 `05_input`의 원래 형태로 되돌린다(HTML은 해당 요소를 통째로 원본으로). 되돌린 뒤 다시 돌려 `structure: same`이 나와야 다음으로 간다.
2. 숫자·고유명사 기계 검사(마크다운·텍스트 입력일 때):
   ```bash
   PYTHONUTF8=1 {PY} "${CLAUDE_SKILL_DIR}/../../scripts/verify_gates.py" --before {R}/05_input.md --after {R}/06_gemini.md --json
   ```
   **수치·golden 축만** 본다. 변경률·대구 축 경고는 무시한다. HTML 입력은 2를 건너뛰고 3에서 숫자를 직접 대조한다.
3. 두 파일을 문단(HTML은 `data-id`/요소) 단위로 맞대어 읽고 확인한다:
   - 핵심 내용어, 숫자·단위·버전·날짜, 이름, 인용문, 코드·명령어가 그대로인가
   - 원문에 없던 주장·예시·수식어·결론·과장이 붙지 않았는가
   - 단정/추측/당위의 강도, 존댓말 수준, 종결 방식(개조식 `~함` 등)이 글 종류 규칙대로인가
4. 어긋난 문장(HTML은 요소)은 **그것만** `05_input`의 것으로 되돌리고 목록을 기억한다.
5. 결과를 `{R}/final_polished.{X}`로 저장한다. 되돌린 것이 절반을 넘으면 `05_input`을 최종본으로 쓰고 그 사실을 보고한다.

## Phase 5.5: AI 티 점수 전후 비교

다듬기 전 원문과 최종본의 AI 티 점수(0~100, 높을수록 AI 같음)를 잰다. `{원문}`은 파일 입력이면 그 파일 경로, 붙여넣은 글이면 윤문을 거쳤을 때 `{R}/01_input.txt`, 건너뛰었을 때 `{R}/05_input.{X}`다.

```bash
PYTHONUTF8=1 {PY} "${CLAUDE_SKILL_DIR}/scripts/kp_score.py" compare --before {원문} --after {R}/final_polished.{X} --genre {id}
```

- 출력의 첫 줄(총점 전 → 후)과 크게 줄거나 늘어난 항목을 Phase 6에 싣는다.
- "새로 생긴 AI 티"에 과장·번역투·부정 대구가 있으면 원문에 없던 과장이 붙은 것이므로(Phase 5-3 기준) 그 문장을 `05_input` 것으로 되돌리고 다시 잰다. 쉼표만 새로 생긴 것은 Phase 5-0에서 이미 걷어 냈어야 한다.
- 점수는 참고용이다. 점수를 낮추려고 내용을 바꾸지 않는다.

## Phase 6: 보고

한 번에 아래만 출력한다.

1. 상태 한 줄: `글 종류: {이름}{(추정)} · 윤문 {경로/등급 또는 '건너뜀'} → Gemini({모델}) → 되돌린 곳 {N}개 · 최종: {파일 경로}`
   그 아래 한 줄: `AI 티 점수: {전} → {후} ({변화}) · 많이 준 항목: {항목 변화 2~3개}`(Phase 5.5)
2. 바뀐 곳 전/후 비교: 문단(또는 HTML 요소)별로 `전 → 후`. 짧은 글이면 최종본 전문을 대신 보여 준다.
3. 되돌린 곳과 이유 한 줄씩(예: "숫자 43%가 '절반 가까이'로 바뀜", "개조식이 산문으로 바뀜")
4. 사용자가 원본 파일을 바꾸고 싶어 하면, **고른 항목만** 원본에 반영한다(파일 전체를 덮어쓰지 않는다).

## 키·모델 설정

- 키·모델은 사용자 폴더의 `config.json`에 있다(윈도우 `%APPDATA%\korean-polish\config.json`, 맥·리눅스 `~/.config/korean-polish/config.json`). 환경 변수 `GEMINI_API_KEY`가 있으면 그게 우선이다.
- 기본 모델은 `gemini-4-hydrogen`(무료 등급 있음). 더 좋은 결과를 원하면 config의 `model`을 `gemini-4-carbon`(가장 강함, 유료 전용) 또는 `gemini-4-neon`(유료 전용)으로 바꿔 준다. 한 번만 다른 모델로 돌리려면 `polish`에 `--model {이름}`을 붙인다.
