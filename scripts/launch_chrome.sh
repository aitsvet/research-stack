#!/usr/bin/env bash
# Launch (or relaunch) the host's stock Google Chrome with CDP on :9222 — the docker-free
# counterpart of launch_chromium.sh. Both browser MCPs (playwright, chrome-devtools) attach to
# that endpoint, so re-run this whenever Chrome dies.
# Idempotent: stops the running browser first (it holds the same profile).
#
# There is one profile: the daily one, $HOME/.config/google-chrome. Chrome 136+ refuses
# --remote-debugging-port when the data directory is that directory (GOOGLE_CHROME_BRANDING
# compiles the check in), and it canonicalizes the path, so the exact path, its ./ and //
# spellings and a symlink to it are all rejected. The way through is a bind mount: a second
# path to the very same directory. bwrap makes it without root, and the mount lives only in
# the sandbox the browser runs in, so nothing on disk changes and nothing is copied.
#
# Because the profile is the same directory, the lock is the same too: Chrome started normally
# (desktop icon, `google-chrome-stable <url>`) forwards its window/URL into this instance
# instead of starting a second browser. One profile, one browser, debug port on.
set -euo pipefail

DEBUG_PORT=${CHROME_DEBUG_PORT:-9222}
BIN=${CHROME_BIN:-google-chrome-stable}
REAL_PROFILE=${CHROME_REAL_PROFILE:-"$HOME/.config/google-chrome"}
ALIAS=${CHROME_ALIAS:-"$HOME/.local/share/chrome-cdp"}
LOG="${XDG_RUNTIME_DIR:-/tmp}/chrome-cdp.log"

if ! command -v "$BIN" >/dev/null 2>&1; then
  echo "$BIN not found — stock Google Chrome must be installed first" >&2
  exit 1
fi
if ! command -v bwrap >/dev/null 2>&1; then
  echo "bwrap not found — install bubblewrap (the bind mount cannot be made without root)" >&2
  exit 1
fi
if [ ! -d "$REAL_PROFILE" ]; then
  echo "$REAL_PROFILE is not a directory" >&2
  exit 1
fi

# The alias is only a mount point: it must exist and must stay empty on the host.
if [ -L "$ALIAS" ]; then
  rm -f "$ALIAS"
fi
mkdir -p "$ALIAS"
if [ -n "$(ls -A "$ALIAS")" ]; then
  echo "$ALIAS must be empty — it is a mount point, not a profile" >&2
  exit 1
fi

# Optional egress proxy for sites that refuse foreign IPs, e.g.
# CHROME_PROXY=socks5://localhost:3333 (host-side; there is no container in the way).
PROXY=${CHROME_PROXY:-}
PROXY_FLAG=()
[ -n "$PROXY" ] && PROXY_FLAG=("--proxy-server=$PROXY")

# Headless only when explicitly asked for (CHROME_HEADLESS=1) — by default this is the
# browser the user sees.
HEADLESS_FLAG=()
[ "${CHROME_HEADLESS:-}" = 1 ] && HEADLESS_FLAG=("--headless=new")

# The previous instance may be the daily browser started without any debug flag.
pkill -TERM -x chrome 2>/dev/null || true
for _ in $(seq 1 10); do
  pgrep -x chrome >/dev/null || break
  sleep 1
done
rm -f "$REAL_PROFILE"/SingletonLock "$REAL_PROFILE"/SingletonCookie "$REAL_PROFILE"/SingletonSocket

# setsid: the browser must outlive this shell and keep its own session.
setsid nohup bwrap \
  --dev-bind / / \
  --bind "$REAL_PROFILE" "$ALIAS" \
  "$BIN" \
  --no-first-run \
  --no-default-browser-check \
  --restore-last-session \
  --remote-debugging-port="$DEBUG_PORT" \
  --remote-allow-origins=* \
  --user-data-dir="$ALIAS" \
  "${HEADLESS_FLAG[@]}" \
  "${PROXY_FLAG[@]}" \
  >"$LOG" 2>&1 </dev/null &
disown 2>/dev/null || true

for _ in $(seq 1 20); do
  sleep 1
  if curl -sf "http://127.0.0.1:$DEBUG_PORT/json/version" >/dev/null; then
    echo "Chrome CDP ready at http://127.0.0.1:$DEBUG_PORT — profile $REAL_PROFILE (bind mount $ALIAS)"
    exit 0
  fi
done

echo "Chrome did not come up on :$DEBUG_PORT; see $LOG" >&2
exit 1
