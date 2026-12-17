#!/bin/bash
# Sets up the Germanex helper on macOS. Safe to run again at any time
# (do so after moving this folder or installing Claude Code).
set -eu
cd "$(dirname "$0")"
ROOT="$(pwd)"
HOST_NAME="com.arsham.germanex"
EXTENSION_ID="kioihocnfbbdmcpeenammibagnheempn"
MANIFEST_DIR="${GERMANEX_MANIFEST_DIR:-$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts}"

say() { printf '\n\033[1m%s\033[0m\n' "$1"; }

find_python() {
  local name
  for name in python3.13 python3.12 python3.14 python3.11 python3.10 python3; do
    if command -v "$name" >/dev/null 2>&1 &&
      "$name" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 14))' 2>/dev/null; then
      command -v "$name"
      return 0
    fi
  done
  return 1
}

find_claude() {
  local path
  path="$(type -P claude || true)"
  if [ -n "$path" ]; then echo "$path"; return; fi
  for path in "$HOME/.local/bin/claude" "$HOME/.claude/local/claude" \
    /opt/homebrew/bin/claude /usr/local/bin/claude; do
    if [ -x "$path" ]; then echo "$path"; return; fi
  done
}

say "1/3  Grammar model (about 240 MB, once)"
if ! .venv/bin/python -c 'import spacy, de_core_news_md' >/dev/null 2>&1; then
  if PYTHON="$(find_python)"; then
    "$PYTHON" -m venv --clear .venv
    .venv/bin/python -m pip install --quiet --disable-pip-version-check --no-cache-dir \
      --only-binary=:all: -r host/requirements.txt
  elif command -v uv >/dev/null 2>&1; then
    uv venv --clear --python 3.13 .venv
    uv pip install --no-cache --python .venv/bin/python -r host/requirements.txt
  else
    echo "Germanex needs Python 3.10 to 3.14. Install it with:  brew install python@3.13"
    echo "Then run ./install.sh again."
    exit 1
  fi
fi
echo "Ready."

say "2/3  Claude"
CLAUDE="$(find_claude)"
if [ -n "$CLAUDE" ]; then
  echo "Found $CLAUDE"
else
  echo "Claude Code not found. Underlines, dictionary and voice work without it."
fi
CLAUDE="$CLAUDE" .venv/bin/python - <<'PY'
import json, os
with open("host/config.json", "w") as f:
    json.dump({"claude": os.environ["CLAUDE"] or None, "path": os.environ["PATH"]}, f, indent=2)
PY

say "3/3  Connecting to Chrome"
# The folder path goes in quoted, so spaces in it are fine.
printf '#!/bin/bash\nexec %q %q 2>%q\n' \
  "$ROOT/.venv/bin/python" "$ROOT/host/host.py" "$ROOT/host/host.log" > host/run.sh
chmod +x host/run.sh
mkdir -p "$MANIFEST_DIR"
ROOT="$ROOT" NAME="$HOST_NAME" ID="$EXTENSION_ID" OUT="$MANIFEST_DIR/$HOST_NAME.json" \
  .venv/bin/python - <<'PY'
import json, os
with open(os.environ["OUT"], "w") as f:
    json.dump({
        "name": os.environ["NAME"],
        "description": "Germanex helper",
        "path": os.path.join(os.environ["ROOT"], "host", "run.sh"),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{os.environ['ID']}/"],
    }, f, indent=2)
PY

.venv/bin/python tests/check_host.py

say "Done. If the extension is not in Chrome yet:"
echo "  1. Open chrome://extensions and turn on Developer mode (top right)"
echo "  2. Click “Load unpacked” and choose  $ROOT/extension"
