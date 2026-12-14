---
name: slop-check
description: 현재 프로젝트(또는 지정한 폴더)를 `.korean-polish.json` 설정대로 검사해 글·대사의 AI 티 점수와 UI의 AI 슬롭 디자인 패턴(impeccable) 건수를 리포트한다. 고치지 않고 리포트만 내며, 지난 실행과 비교한 증감을 보여 준다. 트리거 — "/slop-check", "슬롭 검사", "AI 티 검사해줘", "프로젝트 AI 티 리포트", "대사 겹침 검사", "이력서 AI 티 점수".
argument-hint: "[프로젝트 경로] [--no-ui] [--json]"
---

# /slop-check — 프로젝트 AI 티 리포트 (고치지 않음)

## 입력
$ARGUMENTS

- 경로가 없으면 현재 폴더(`.`)를 검사한다. `--no-ui`, `--json`은 그대로 넘긴다.
- **이 명령은 어떤 파일도 고치지 않는다.** 고쳐 달라는 말이 따로 있을 때만 `/polish`를 안내한다.

## 경로

- Bash 호출 사이에는 셸 변수가 남지 않으니 매번 경로를 통째로 적는다.
- `{PY}` = `bash "${CLAUDE_SKILL_DIR}/../polish/scripts/find_python.sh"`가 출력한 명령, `{S}` = `"${CLAUDE_SKILL_DIR}/../polish/scripts/kp_scan.py"`.
- 모든 Python 실행 앞에 `PYTHONUTF8=1`을 붙인다.

## 1. Python 확인

```bash
bash "${CLAUDE_SKILL_DIR}/../polish/scripts/find_python.sh"
```

실패하면 stderr의 설치 안내를 그대로 전하고 끝낸다.

## 2. 검사

```bash
PYTHONUTF8=1 {PY} {S} scan "{경로}" [--no-ui]
```

- exit 0 → 출력 리포트를 그대로 보여 준다.
- exit 2이고 "설정 파일이 없습니다" → 3으로.
- UI 항목이 "건너뜀"이면(Node.js 없음 등) 이유를 한 줄로 전한다. impeccable은 `npx -y impeccable@4 detect --json`으로 돌며 처음 한 번 엔진을 내려받는다.

## 3. 설정 파일이 없을 때

```bash
PYTHONUTF8=1 {PY} {S} init "{경로}"
```

출력된 초안을 보여 주고, 손볼 점을 짧게 짚는다:
- 캐릭터 대사·게임 대사 JSON이면 `"mode": "lines"`, `"json_keys": [대사가 든 키]`, `"label_key": "name"`을 넣는다.
- 이력서·보고서처럼 개조식 글이면 `"genre": "resume"`(또는 `work-report`)를 넣는다.
- 기준을 넘으면 표시할 점수는 `"fail_above"`(글은 30~40, UI는 건수).

**사용자가 저장하라고 할 때만** `{경로}/.korean-polish.json`으로 쓴다(`_comment` 키는 지운다). 그다음 2를 다시 돌린다.

## 4. 보고

리포트 뒤에 세 줄만 덧붙인다.
1. 가장 점수가 높은 파일·캐릭터와 주된 항목(예: "까망: 시작어 '헤헤,' 10줄, 느낌표 100%").
2. 지난 실행보다 나빠진 것(없으면 생략).
3. 다음에 할 수 있는 것: 글은 `/polish {파일} 종류: {종류}`, UI는 impeccable 규칙 이름(https://impeccable.style/slop)으로 찾아보기.

주기적으로 돌리고 싶다고 하면 `/loop`나 `/schedule`로 `/slop-check {경로}`를 걸거나, CI·cron에서 `python3 {S} scan {경로} --check`(기준 초과 시 exit 1)를 쓰라고 안내한다.
