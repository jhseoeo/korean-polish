# korean-polish

AI가 쓴 한글 글을 사람이 쓴 것처럼 고쳐 주는 Claude Code 플러그인입니다.

1. **글 종류 파악**: 칼럼인지, 이력서인지, 업무 메일인지에 따라 다듬는 방식이 다릅니다(아래 표).
2. **윤문**: 산문이면 [humanize-korean](https://github.com/epoko77-ai/im-not-ai)으로 번역투·기계적인 문체 같은 "AI 티"를 걷어냅니다.
3. **Gemini 다듬기**: 한국어에 강한 Gemini가 글 종류의 규칙(예: 이력서는 개조식 유지)에 맞춰 한 번 더 다듬습니다.
4. **형식·내용 확인**: 형식(HTML 태그, 목록 항목 수)이 깨지거나 숫자·이름·주장이 바뀐 곳은 원래대로 되돌립니다.

## 지원하는 글 종류

| 계열 | 글 종류 | 다듬는 방식 |
|---|---|---|
| 산문 | 칼럼, 에세이, 블로그, 보고서, 논문·초록, 보도자료, 자기소개서, 연설문·발표 대본, 번역문 | 윤문(AI 티 제거) → Gemini |
| 개조식 | 이력서·경력기술서, 업무 보고·회의록, 발표 자료 문구, 기술 문서·README, 기획서·제안서 | 형식 유지, Gemini만 + 공통 AI 티 점검 |
| 실용문 | 이메일, 메신저·슬랙, 공지·안내문, SNS·광고 문구, 사과문·입장문 | 말투·정보 유지, Gemini만 + 공통 AI 티 점검 |
| 창작 | 소설, 웹소설, 시나리오 | 작가 문체 유지, 어색한 문장만 |
| 법률 | 계약서, 약관, 법률 문서 | **다듬지 않음** (문구 하나가 권리·의무를 바꿈) |

종류는 `/polish 파일 종류: 이력서`처럼 알려 주면 되고, 말하지 않으면 글을 보고 추정합니다.

## 처음 한 번만 하는 준비 (윈도우 기준)

### 1. Python 설치

1. https://www.python.org/downloads/ 에서 **Download Python** 버튼을 눌러 받습니다.
2. 설치 첫 화면 아래쪽 **"Add python.exe to PATH"** 칸을 꼭 체크한 뒤 **Install Now**를 누릅니다.

### 2. Claude Code 설치

1. [Git for Windows](https://git-scm.com/downloads/win)를 설치합니다(기본값 그대로 "Next"만 누르면 됩니다).
2. 시작 메뉴에서 **PowerShell**을 열고 아래 한 줄을 붙여넣은 뒤 Enter를 누릅니다.
   ```powershell
   irm https://claude.ai/install.ps1 | iex
   ```
3. 설치가 끝나면 PowerShell을 닫았다가 다시 열고 `claude`를 입력해 로그인합니다.

### 3. 이 플러그인 설치

Claude Code 안에서 아래 두 줄을 차례로 입력합니다.

```
/plugin marketplace add jhseoeo/korean-polish
/plugin install korean-polish@korean-polish
```

설치 후 Claude Code를 한 번 껐다 켭니다.

### 4. Gemini API 키 (무료)

미리 할 필요는 없습니다. `/polish`를 처음 쓸 때 Claude가 안내해 줍니다.

1. https://aistudio.google.com/apikey 에 구글 계정으로 들어갑니다.
2. **API 키 만들기(Create API key)**를 눌러 `AIza…`로 시작하는 키를 복사합니다.
3. Claude Code 창에 붙여넣으면 끝입니다.

## 쓰는 법

글을 다듬을 폴더에서 `claude`를 실행한 뒤:

```
/polish 여기에 다듬을 글을 붙여넣으세요
/polish 원고.md
/polish 원고.md 종류: 블로그
/polish 이력서.html 종류: 이력서
/polish 메일초안.txt                 ← 종류를 안 쓰면 글을 보고 추정
/polish 원고.md --skip-humanize      ← 윤문 없이 Gemini 다듬기만
```

바뀐 곳은 전/후 비교로 보여 주고, 파일로는 `_workspace/…/final_polished.md`(HTML이면 `.html`)에 저장합니다. 원본 파일은 건드리지 않으며, 원하면 고른 부분만 원본에 반영해 줍니다.

말로 해도 됩니다: "이 글 제미나이로 다듬어줘", "Gemini 키 바꿔줘", "Pro 모델로 바꿔줘".

윤문 엔진의 다른 명령(`/humanize`, `/humanize-scan`, `/humanize-redo`)도 함께 설치되지만, 이 명령들은 `python3`라는 이름의 Python을 찾습니다. 윈도우에서는 대개 그 이름이 없어서 품질 검사가 빠진 채로 돕니다. 윈도우에서는 `/polish`를 쓰세요.

## 키는 어디에 저장되나요?

| PC | 위치 |
|---|---|
| 윈도우 | `C:\Users\<사용자이름>\AppData\Roaming\korean-polish\config.json` |
| 맥·리눅스 | `~/.config/korean-polish/config.json` |

- 암호화되지 않은 텍스트 파일입니다. 이 PC 계정을 같이 쓰는 사람은 볼 수 있으니 공용 PC에서는 쓰지 마세요.
- 키를 지우려면 이 파일을 삭제하면 됩니다.
- 환경 변수 `GEMINI_API_KEY`가 있으면 그것을 먼저 씁니다.
- 기본 모델은 무료 등급이 있는 `gemini-4-hydrogen`입니다. 유료 키라면 "모델을 carbon으로 바꿔줘"라고 하세요(`gemini-4-carbon`, 가장 강한 모델).
- **무료 키로 보낸 글은 Google이 서비스 개선(학습)에 쓸 수 있습니다.** 이력서처럼 민감한 글은 결제를 연결한 유료 키로 쓰세요.

## 업데이트 · 삭제

```
/plugin marketplace update korean-polish
/plugin uninstall korean-polish@korean-polish
```

## 문제가 생기면

- **"Python 3를 찾지 못했습니다"**: Python 설치 때 "Add python.exe to PATH"를 체크하지 않은 경우입니다. 설치 파일을 다시 실행해 **Modify**로 들어가 PATH 항목을 켜거나, 지우고 다시 설치하세요. 그 다음 Claude Code를 다시 시작합니다.
- **"사용 한도를 넘었습니다"**: 무료 키의 분당/일일 한도입니다. 잠시 뒤 다시 하세요.
- **"키가 올바르지 않습니다"**: "Gemini 키 바꿔줘"라고 말하고 새 키를 붙여넣으세요.

## 출처와 라이선스

- 윤문 엔진(`skills/humanize*`, `agents/`, `scripts/`)은 [epoko77-ai/im-not-ai](https://github.com/epoko77-ai/im-not-ai) v2.4.8을 수정 없이 포함했습니다. 자세한 내용은 `UPSTREAM.txt`를 보세요.
- MIT 라이선스 (`LICENSE`).
