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

## AI 티 점수와 프로젝트 검사 (`/slop-check`)

글을 고치지 않고 **AI 티가 얼마나 나는지 숫자로만** 재는 도구가 함께 들어 있습니다. Python만 있으면 되고(표준 라이브러리만 씀) Gemini 키도 필요 없습니다.

- `/polish`는 다 다듬은 뒤 **다듬기 전 → 후 점수**를 항목별로 함께 보여 줍니다.
- `/slop-check`는 지금 프로젝트를 설정 파일대로 검사해 리포트를 냅니다. 지난 실행보다 늘었는지 줄었는지도 보여 줍니다.

### 명령줄에서 쓰기

`{KP}`는 이 저장소(또는 플러그인 설치 폴더) 경로입니다.

```bash
# 글 하나·여러 개·폴더·glob. 0~100, 높을수록 AI 같음. --json 이면 JSON(걸린 줄·칸·data-id 포함)
python3 {KP}/skills/polish/scripts/kp_score.py score 원고.md
python3 {KP}/skills/polish/scripts/kp_score.py score "resume/ko/src/*.html" --genre resume --fail-above 35   # 넘으면 exit 1

# 다듬기 전후 비교 (항목별 변화 + 새로 생긴 AI 티)
python3 {KP}/skills/polish/scripts/kp_score.py compare --before 초안.md --after 최종.md

# 대사 묶음(캐릭터별 짧은 대사): 캐릭터 안 겹침, 캐릭터 간 유사 문장, 시작어·맺음말 집중도, 문장부호 비율
python3 {KP}/skills/polish/scripts/kp_score.py lines "characters/*/character.json" --json-keys lines --label-key name

# 프로젝트 검사: 프로젝트 루트의 .korean-polish.json 을 읽는다. 고치지 않는다.
python3 {KP}/skills/polish/scripts/kp_scan.py scan ~/my-project            # 사람용 요약
python3 {KP}/skills/polish/scripts/kp_scan.py scan ~/my-project --json     # JSON 리포트
python3 {KP}/skills/polish/scripts/kp_scan.py scan ~/my-project --check    # 기준(fail_above) 넘으면 exit 1 (CI·cron용)
python3 {KP}/skills/polish/scripts/kp_scan.py init ~/my-project            # 설정 초안을 화면에만 출력
```

언어(한국어/영어)는 글마다 자동으로 판별합니다. 실행 기록은 검사한 프로젝트가 아니라 사용자 설정 폴더(`~/.config/korean-polish/scans/`, 윈도우 `%APPDATA%\korean-polish\scans\`)에 남습니다. UI 검사는 [impeccable](https://github.com/pbakaus/impeccable)의 결정적 검사기(`npx -y impeccable@4 detect --json`)를 돌리므로 Node.js 18.19+가 있어야 하고, 없으면 그 항목만 건너뜁니다.

### 설정 예시 (`.korean-polish.json`)

이력서 저장소 ([examples/resume.korean-polish.json](examples/resume.korean-polish.json)):

```json
{
  "name": "resume",
  "text": [
    {"name": "이력서·경력기술서", "paths": ["resume/ko/src/*.html"], "genre": "resume", "fail_above": 35},
    {"name": "영문 이력서", "paths": ["resume/en/src/*.html"], "lang": "en", "genre": "resume", "fail_above": 35}
  ]
}
```

게임·앱 캐릭터 대사 ([examples/game-dialogue.korean-polish.json](examples/game-dialogue.korean-polish.json)) — `character.json`마다 `lines` 아래 대사가 있고, 파일 하나가 캐릭터 하나:

```json
{
  "name": "mascot-app",
  "text": [
    {"name": "캐릭터 대사", "paths": ["server/characters/*/character.json"], "mode": "lines",
     "json_keys": ["lines"], "label_key": "name", "fail_above": 40},
    {"name": "앱 문구", "paths": ["android/app/src/main/res/values*/strings.xml"], "fail_above": 35}
  ],
  "ui": [{"name": "웹 대시보드", "paths": ["web/src"], "fail_above": 10}]
}
```

웹 앱 ([examples/web-app.korean-polish.json](examples/web-app.korean-polish.json)):

```json
{
  "name": "web-app",
  "exclude": ["**/*.test.*", "**/fixtures/**"],
  "text": [
    {"name": "번역 문구", "paths": ["src/locales/ko/*.json", "src/locales/en/*.json"], "fail_above": 35},
    {"name": "README·개발 문서", "paths": ["README.md", "docs/**/*.md"], "genre": "tech-doc", "fail_above": 30},
    {"name": "블로그", "paths": ["content/**/*.md"], "genre": "blog", "run_on": "normal", "fail_above": 30}
  ],
  "ui": [{"name": "앱 화면", "paths": ["src/components", "src/pages"], "fail_above": 15}]
}
```

| 키 | 뜻 |
|---|---|
| `text[].paths` | 파일·폴더·glob(`**` 가능). `.html .md .txt .json .xml` |
| `text[].mode` | `text`(기본, 글 점수) 또는 `lines`(대사 묶음) |
| `text[].genre` | 글 종류 id(`resume`, `column` …). 개조식이면 문장 길이·종결 반복 항목을 뺌. 쉼표 나열 줄 검사 강도도 정함. 생략하면 목록 위주 문서를 개조식으로 봄 |
| `text[].run_on` | 쉼표 나열 줄 검사 강도를 장르와 다르게: `strict`·`normal`·`prose`·`off` |
| `text[].json_keys` | JSON에서 이 키 아래 문자열만 검사. 생략하면 한글이 든 문자열(영어는 세 단어 이상) 전부 |
| `text[].group`, `label_key` | 대사 묶음의 캐릭터 나누기: `file`(기본, 파일=캐릭터, 이름은 `label_key` 값) · `top`(최상위 키) · `key:speaker`(이 키 값) |
| `text[].lang`, `kind`, `kiwi` | 언어·파일 형식 강제, 형태소 항목 사용 |
| `ui[].paths`, `command` | impeccable에 넘길 경로, 바꿀 명령(기본 `npx -y impeccable@4 detect --json`, 프로젝트 밖 중립 폴더에서 npm 공식 레지스트리로 실행). 남의 저장소 설정이 임의 명령을 돌리지 못하도록, 정확히 `npx -y impeccable[@버전] detect --json`이 아닌 명령은 `--trust-config-command`를 줄 때만 실행. `-`로 시작하는 경로는 거부 |
| `fail_above` | 이 점수(UI는 건수)를 넘으면 리포트에 표시, `--check`면 exit 1 |
| `exclude` | 뺄 glob. `node_modules`, `dist`, `.git` 등은 늘 뺌 |

### 점수 항목과 근거

총점은 항목 점수(각 0~100)의 가중 평균입니다. [KatFishNet](https://aclanthology.org/2025.acl-long.1030)(ACL 2025, [arXiv 2503.00032](https://arxiv.org/abs/2503.00032))이 한국어 LLM 글을 가장 잘 가른 신호는 쉼표였지만, [Beyond Surface Cues](https://arxiv.org/abs/2610.22940)는 쉼표·길이를 사람 글에 맞추면 KatFishNet의 AUROC가 80.6에서 67.7로 떨어진다고 보고했습니다. 그래서 문장부호 같은 표면 신호는 **총점의 15%**로 묶고, 어휘·구조·담화 층위를 섞었습니다. 쉼표를 몽땅 지운 AI 글도 총점이 10점 안팎만 내려갑니다(아래 표).

| 층위 | 항목 | 가중치 | 근거 |
|---|---|---|---|
| 표면 15% | 연결어미·접속부사 뒤 쉼표 비율 | 7 | KatFishNet 쉼표(사람 4.1% / AI 19.8%), im-not-ai C-11 |
| | 쉼표 든 문장 비율 | 4 | KatFishNet 쉼표 포함률(사람 26% / AI 61%), C-12 |
| | 대시(—) 남용 | 4 | im-not-ai J-3, [Wikipedia: Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing) |
| 어휘 27% | 번역투 패턴(~에 대해, ~를 통해, 이중 피동 …) | 10 | im-not-ai A-1~A-19, 장르 공통 AI 티(`genres/_common-tells.md`) |
| | AI 어휘 사전 115개 | 9 | im-not-ai `lexicon.json`(사람 글 오탐률을 잰 목록) |
| | 정도부사·만능 정책동사·"~적 N" | 8 | im-not-ai F-1, F-5, F-7(사람 9.3 / AI 31.3, 1만 자당) |
| 구조 35% | 부정 대구 "A가 아니라 B" | 10 | im-not-ai C-8(가장 강한 실측 신호), [slop-score](https://github.com/sam-paech/slop-score) not-X-but-Y |
| | 기계적 병렬(첫째·둘째, 같은 시작어·끝말 3연속, "A, B, 그리고 C") | 7 | im-not-ai C-1·D-3, [Measuring AI "Slop"](https://arxiv.org/abs/2509.19163) 템플릿성 |
| | 반복 3-gram 비율 | 6 | slop-score, [Antislop](https://arxiv.org/abs/2510.15061) |
| | 문두 접속사 비율 | 5 | im-not-ai H-1(모델에 따라 갈려 비중 낮춤) |
| | 문장 길이 분산·장문 부재 | 4 | im-not-ai E-1(100자+ 문장 사람 91 / AI 8, 1000문장당) |
| | 같은 종결어미 4연속 | 3 | im-not-ai E-2 |
| 담화 23% | 과장된 의미 부여·상투 결론(혁신적, 시사하는 바가 크다, ~할 때입니다 …) | 13 | im-not-ai D-1·2·4·6·8·9, A-21·23, Slop 어조 |
| | 같은 대상 바꿔 부르기(이 기업 → 해당 회사) | 10 | Wikipedia elegant variation, Slop 정보 밀도 |
| 구조(추가) | 쉼표로 길게 이어 쓴 줄(한 불릿에 `이름(설명), 이름(설명), …`) | 개조식 10 · 실용문·장르 없음 6 · 산문 3 · 창작·법률 0 | korean-polish 자체 규칙(아래 「쉼표로 길게 이어 쓴 줄」) |
| 형태(`--kiwi`) | 의존명사 띄어쓰기, 품사 3-gram 다양도 | 3, 4 | KatFishNet 띄어쓰기·품사 조합. `pip install kiwipiepy` 필요, 기본은 꺼짐 |

층위 비율(15%·27%·35%·23%)은 앞의 14개 항목 기준이고, 쉼표 나열 줄 항목은 그 위에 더해집니다(총점은 가중 평균이라 걸린 곳이 없는 글은 총점이 조금 내려갑니다).

영어 글은 em dash, AI 어휘(delve, tapestry, testament, pivotal …), not X but Y, Additionally/Moreover로 여는 문장, rule of three, 반복 3-gram, 문장 길이 분산, 과장(stands as a testament, plays a pivotal role …), 쉼표 나열 줄을 봅니다.

#### 쉼표로 길게 이어 쓴 줄

에이전트가 쓴 글에서 자주 보이는, 한 줄(불릿 하나)에 항목을 쉼표로 줄줄이 이어 붙인 줄을 짚습니다.

```
• 프로젝트마다 만들던 하네스 부품을 플러그인으로 분리해 재사용. clflmgr(첫 시도는 경고로 막고 재시도는 통과시키는 소프트 게이트 훅), korean-polish(한글 AI 티 윤문, im-not-ai 기반), claudeer(세션이 멈추면 폰으로 알리는 마스코트).
```

정돈된 글이면 이렇게 나누라고 처방합니다(`/polish`가 이 단계를 직접 합니다):

```
• 프로젝트마다 만들던 하네스 부품을 플러그인으로 분리해 재사용
  - clflmgr: 첫 시도는 경고로 막고 재시도는 통과시키는 소프트 게이트 훅
  - korean-polish: 한글 AI 티 윤문 (im-not-ai 기반)
  - claudeer: 세션이 멈추면 폰으로 알리는 마스코트
```

| 글 계열 (genre) | 강도 | 단위 | 잡는 기준 (한글은 공백 뺀 글자, 영어는 단어) | 처방 |
|---|---|---|---|---|
| 개조식 (`resume`, `tech-doc`, `slides`, `proposal`, `work-report`), 또는 genre 없이 목록이 60%+인 문서 | strict | 줄 | `이름(설명)` 2개+ 이고 40자(18단어)+, 또는 내용 항목(3어절+) 3개+를 포함한 4항목+ 이고 70자(30단어)+ | 하위 불릿으로 나누기 |
| 실용문 (`email`, `notice` …), genre 없음 | normal | 줄 | `이름(설명)` 3개+·50자+, 또는 내용 항목 3개+·4항목+·90자+ | 줄이나 하위 불릿으로 나누기 |
| 산문 (`essay`, `column`, `blog`, `report` …) | prose | 문장 | `이름(설명)` 3개+·60자+, 또는 내용 항목 4개+·110자+ | 문장 나누기(불릿 새로 만들지 않음) |
| 창작·법률 (`fiction`, `legal`) | off | — | 검사 안 함 | — |

짧은 태그 나열(`Python, Go, TS`, `Go, Redis, MySQL, Kubernetes(EKS)`), `키워드:`·`기술 스택:` 줄, 표 행, 코드, 주소·날짜·숫자(1,000) 나열은 잡지 않습니다. 점수는 걸린 줄 비율(개조식은 8%면 100점)과 걸린 줄 수(개조식 5줄이면 100점) 중 큰 쪽입니다. 장르와 다르게 보려면 `--run-on strict|normal|prose|off`나 설정의 `"run_on"`을 씁니다.

실제 글로 잰 오탐 정도(2026-12, 실제 이력서 저장소): 이력서·경력기술서 HTML 3개(181줄, `genre: resume`)에서 3줄이 걸렸고 셋 다 `A(설명), B(설명), C(설명)` 꼴이거나 5항목 이상을 한 줄에 이은 줄이었습니다. 기술 스택 나열·날짜·"A, B, C 중 하나" 같은 짧은 나열은 걸리지 않았습니다.

대사 묶음(`lines`)은 캐릭터마다 캐릭터 안 겹침(비슷한 대사이거나 3줄 넘게 반복된 구절), 캐릭터 간 유사 문장(말투만 바꾼 같은 문장), 가장 많은 시작어·맺음말의 비중, 느낌표 비율을 재고, 여러 캐릭터가 함께 쓰는 표현을 따로 보여 줍니다.

### 샘플 점수와 한계

`tests/samples/`의 샘플(이 저장소를 위해 직접 쓴 글)로 잰 값입니다. "쉼표 제거"는 숫자 안 쉼표를 뺀 모든 쉼표를 지운 뒤 다시 잰 점수입니다.

| 샘플 | 총점 | 등급 | 쉼표 제거 후 |
|---|---|---|---|
| ko/human_blog.md | 2.9 | 낮음 | 2.9 |
| ko/human_column.md | 5.9 | 낮음 | 3.4 |
| ko/human_report.md | 2.2 | 낮음 | 2.2 |
| ko/human_resume.html | 0.0 | 낮음 | 0.0 |
| ko/ai_blog.md | 42.8 | 높음 | 32.4 |
| ko/ai_column.md | 63.1 | 매우 높음 | 52.9 |
| ko/ai_report.md | 49.4 | 높음 | 40.2 |
| ko/ai_resume.html | 42.8 | 높음 | 33.5 |
| en/human_essay.md | 3.8 | 낮음 | 2.6 |
| en/ai_essay.md | 62.1 | 매우 높음 | 61.7 |

- 사람 글과 AI 글 샘플을 같은 사람이 썼으므로 이 표는 **실제 탐지 정확도가 아닙니다.** 항목이 의도대로 반응하는지, 쉼표만 고친 글이 총점을 속이지 못하는지 확인하는 회귀 테스트입니다.
- 기준값(사람 쪽·AI 쪽 끝점)은 위 논문과 im-not-ai의 실측 수치를 빌렸고, 없는 항목은 어림값입니다. 점수는 "어디를 다시 볼지" 고르는 데 쓰고, 점수를 낮추려고 내용을 바꾸지는 마세요.
- 문장 길이 분산과 띄어쓰기는 짧은 글이나 맞춤법을 잘 지킨 사람 글에서 약한 신호라 비중을 낮게 두었습니다.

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

- 점수 검사기(`kp_score.py`, `kp_scan.py`)는 im-not-ai의 분류표 번호와 어휘 사전(`lexicon.json`)을 그대로 읽어 씁니다. UI 검사는 [impeccable](https://github.com/pbakaus/impeccable)을 따로 내려받아 실행합니다(포함하지 않음).
- 윤문 엔진(`skills/humanize*`, `agents/`, `scripts/`)은 [epoko77-ai/im-not-ai](https://github.com/epoko77-ai/im-not-ai) v2.4.8을 수정 없이 포함했습니다. 자세한 내용은 `UPSTREAM.txt`를 보세요.
- MIT 라이선스 (`LICENSE`).
