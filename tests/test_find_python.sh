#!/usr/bin/env bash
# Tests for skills/polish/scripts/find_python.sh using fake PATH directories.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
FIND="$HERE/../skills/polish/scripts/find_python.sh"
REAL_PY="$(command -v python3)"
BASH_BIN="$(command -v bash)"
fail=0
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

mkbin() { mkdir -p "$1"; }
store_stub() {
  cat > "$1/$2" <<'EOF'
#!/bin/sh
echo "Python was not found; run without arguments to install from the Microsoft Store, or disable this shortcut from Settings > Manage App Execution Aliases." >&2
exit 9009
EOF
  chmod +x "$1/$2"
}
real_link() { ln -s "$REAL_PY" "$1/$2"; }
run() { PATH="$1" "$BASH_BIN" "$FIND"; }

check() { # name expected actual
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: expected [$2] got [$3]"; fail=1; fi
}

# 1. python3 is the Store stub, python is real -> python
d="$tmp/t1"; mkbin "$d"; store_stub "$d" python3; real_link "$d" python
check "store stub skipped" "python" "$(run "$d" 2>/dev/null)"

# 2. nothing on PATH -> exit 1 + guide mentions python.org
d="$tmp/t2"; mkbin "$d"
out="$(run "$d" 2>&1 >/dev/null)"; code=$?
check "none found exit" "1" "$code"
case "$out" in *python.org*) echo "ok   guide mentions python.org";; *) echo "FAIL guide: $out"; fail=1;; esac

# 3. real python3 -> python3
d="$tmp/t3"; mkbin "$d"; real_link "$d" python3
check "python3 preferred" "python3" "$(run "$d" 2>/dev/null)"

# 4. only py launcher (py -3) -> "py -3"
d="$tmp/t4"; mkbin "$d"
cat > "$d/py" <<EOF
#!/bin/sh
[ "\$1" = "-3" ] && shift
exec "$REAL_PY" "\$@"
EOF
chmod +x "$d/py"
check "py launcher" "py -3" "$(run "$d" 2>/dev/null)"

exit $fail
