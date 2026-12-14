#!/bin/bash
# Linux equivalent of launch_real_chrome.bat - starts a virtual display,
# a real headed Chrome on it (remote-debuggable for Playwright, same as
# the Windows CDP setup), and a noVNC web viewer so a client can see and
# use that Chrome (do their own Google login) from their own browser,
# without ever getting server access.
#
# Safe to run repeatedly - every step checks whether it's already
# running before starting it again, since app.py's "Start Now" button
# calls this on every click.
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROFILE_DIR="$DIR/chrome-profile"
mkdir -p "$PROFILE_DIR"

export DISPLAY=:99

if ! pgrep -f "Xvfb :99" > /dev/null 2>&1; then
    # Lower res + 16-bit colour (not 1920x1080x24) - on a small VPS this
    # is the single biggest lever for VNC speed, since x11vnc has to
    # poll+encode every pixel of the framebuffer (Xvfb doesn't support
    # the X DAMAGE extension, so it can't just send changed regions).
    Xvfb :99 -screen 0 1366x768x16 > /tmp/xvfb.log 2>&1 &
    sleep 1
fi

if ! curl -s --max-time 1 http://127.0.0.1:9222/json/version > /dev/null 2>&1; then
    CHROME_BIN="$(command -v google-chrome-stable || command -v google-chrome || command -v chromium-browser || command -v chromium)"
    "$CHROME_BIN" \
        --remote-debugging-port=9222 \
        --user-data-dir="$PROFILE_DIR" \
        --no-first-run --no-default-browser-check \
        --no-sandbox --disable-dev-shm-usage \
        --disable-gpu --disable-software-rasterizer \
        --disable-extensions --disable-background-networking \
        --disable-sync --disable-translate --metrics-recording-only \
        --mute-audio --disable-backgrounding-occluded-windows \
        --disable-renderer-backgrounding \
        --window-size=1366,768 --window-position=0,0 \
        > /tmp/chrome.log 2>&1 &
    sleep 2
fi

if ! pgrep -f "x11vnc -display :99" > /dev/null 2>&1; then
    x11vnc -display :99 -forever -shared -nopw -rfbport 5900 -nap -speeds lan > /tmp/x11vnc.log 2>&1 &
    sleep 1
fi

if ! pgrep -f "novnc_proxy" > /dev/null 2>&1 && ! pgrep -f "websockify.*6080" > /dev/null 2>&1; then
    NOVNC_DIR="${NOVNC_DIR:-/opt/noVNC}"
    "$NOVNC_DIR/utils/novnc_proxy" --vnc localhost:5900 --listen 6080 > /tmp/novnc.log 2>&1 &
fi

echo "done"
