# korean-polish

AI가 쓴 한글 글을 사람이 쓴 것처럼 고쳐 주는 Claude Code 플러그인입니다.

1. **윤문**: [humanize-korean](https://github.com/epoko77-ai/im-not-ai)으로 번역투·기계적인 문체 같은 "AI 티"를 걷어냅니다.
2. **Gemini 다듬기**: 한국어에 강한 Gemini가 글 전체를 한 번 더 자연스럽게 다듬습니다.
3. **내용 확인**: 다듬는 과정에서 숫자·이름·주장이 바뀌거나 내용이 덧붙은 문장은 원래대로 되돌립니다.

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
/polish 원고.md 장르: 블로그
/polish 원고.md --skip-humanize      ← 윤문 없이 Gemini 다듬기만
```

결과는 화면에 나오고, 파일로는 `_workspace/<날짜-번호>/final_polished.md`에 저장됩니다.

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
- 기본 모델은 `gemini-3.8-flash`입니다. 같은 파일의 `model` 값을 바꾸면 다른 모델을 씁니다.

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
