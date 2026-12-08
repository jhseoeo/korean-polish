#!/usr/bin/env bash
# Print the command that runs a real Python 3 on this machine: python3 | python | py -3.
# Skips the Windows Microsoft Store alias stub (it exists on PATH but is not Python).
# Uses bash builtins only. Exit 0 with the command on stdout, or 1 with a Korean guide on stderr.

try() {
  local out
  out="$("$@" -c 'import sys; print(sys.version_info[0])' 2>/dev/null)" || return 1
  out="${out//$'\r'/}"
  [ "$out" = "3" ]
}

for cand in "python3" "python" "py -3"; do
  # shellcheck disable=SC2086
  if command -v ${cand%% *} >/dev/null 2>&1 && try $cand; then
    echo "$cand"
    exit 0
  fi
done

while IFS= read -r line; do printf '%s\n' "$line" >&2; done <<'EOF'
Python 3를 찾지 못했습니다. 아래 순서로 설치한 뒤 Claude Code를 다시 시작해 주세요.

1. https://www.python.org/downloads/ 에서 최신 Python을 내려받아 실행합니다.
2. 설치 첫 화면 아래쪽의 "Add python.exe to PATH" 칸을 꼭 체크한 뒤 "Install Now"를 누릅니다.
3. 설치가 끝나면 Claude Code 창을 모두 닫았다가 다시 엽니다.

(윈도우 "앱 실행 별칭"의 python.exe는 Microsoft Store 바로가기라 실제 Python이 아닙니다.)
EOF
exit 1
