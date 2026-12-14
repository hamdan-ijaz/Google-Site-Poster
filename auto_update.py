"""
Self-update (Hamdan, 2026-08-25): runs once at startup, right after the
license check passes. If the server has a newer build than this one,
downloads it and swaps it in via a tiny relaunch script - a running .exe
can't overwrite its own file on Windows while it's executing.

Mandatory by Hamdan's own choice: if a newer version is CONFIRMED to
exist, the client is not allowed to keep running the old one (he pushes
this based on live bug reports - an old build re-reporting an
already-fixed bug wastes everyone's time). If the version CHECK itself
can't reach the server (this VPS has had real intermittent blips
independent of any client's own network, confirmed live 2026-08-25),
that fails soft instead - never block startup just because we couldn't
even ask.
"""

import json
import os
import subprocess
import sys
import time
import urllib.request

UPDATE_API_URL = os.environ.get("UPDATE_API_URL", "")


def _bundle_root():
    # PyInstaller onefile extracts bundled data files (VERSION) here at
    # runtime - falls back to this script's own folder when not frozen.
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def read_current_version():
    path = os.path.join(_bundle_root(), "VERSION")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return "0"


def _fetch_latest_info():
    for attempt in range(3):
        try:
            with urllib.request.urlopen(UPDATE_API_URL, timeout=10) as resp:
                return json.loads(resp.read())
        except Exception:
            if attempt < 2:
                time.sleep(3)
    return None


def check_and_apply_update():
    if not UPDATE_API_URL or not getattr(sys, "frozen", False):
        return

    info = _fetch_latest_info()
    if not info:
        print("Update check nahi ho saka (non-fatal) - abhi ke version se chal rahe hain.")
        return

    latest = info.get("version")
    download_url = info.get("download_url")
    current = read_current_version()
    if not latest or not download_url or latest == current:
        return

    print(f"Naya version mil gaya ({current} -> {latest}) - download ho raha hai, thoda intezaar karein...")
    exe_path = sys.executable
    new_path = exe_path + ".new"

    downloaded = False
    last_error = None
    for attempt in range(3):
        try:
            urllib.request.urlretrieve(download_url, new_path)
            downloaded = True
            break
        except Exception as e:
            last_error = e
            if attempt < 2:
                time.sleep(3)

    if not downloaded:
        print(f"Update download nahi ho saka: {last_error}\nInternet check karein aur dobara try karein.")
        try:
            input("\nBand karne ke liye Enter dabayein...")
        except Exception:
            pass
        sys.exit(1)

    # Writes+launches a helper .bat rather than trying to replace exe_path
    # from inside the very process still running it - Windows won't allow
    # overwriting a currently-executing exe's file, only a separate
    # process can do it once this one has actually exited.
    # Confirmed live (2026-08-27): a flat 2s wait then a single move
    # attempt isn't reliable - the just-downloaded 54MB file (or the
    # about-to-exit exe itself) can stay locked a bit longer than that
    # (antivirus scanning a freshly-written exe is a common cause), and
    # with no retry the move silently failed, the bat still deleted
    # itself anyway (no error checking), and the client was left with
    # BOTH the old exe untouched and a orphaned .new file - no crash, no
    # visible error, just stuck. Retries the move for up to ~20s and,
    # if it never succeeds, leaves the bat + a log file behind instead
    # of vanishing, so it's at least diagnosable.
    updater_bat = os.path.join(os.path.dirname(exe_path), "_update.bat")
    update_log = os.path.join(os.path.dirname(exe_path), "_update_log.txt")
    with open(updater_bat, "w", encoding="utf-8") as f:
        f.write(
            "@echo off\r\n"
            "setlocal enabledelayedexpansion\r\n"
            f'set "LOG={update_log}"\r\n'
            'echo Update started > "%LOG%"\r\n'
            "timeout /t 3 /nobreak >nul\r\n"
            "set RETRIES=10\r\n"
            ":retry\r\n"
            f'move /y "{new_path}" "{exe_path}" >> "%LOG%" 2>&1\r\n'
            f'if exist "{new_path}" (\r\n'
            "  set /a RETRIES-=1\r\n"
            "  if !RETRIES! GTR 0 (\r\n"
            '    echo Move abhi bhi fail ho raha hai, dobara koshish... >> "%LOG%"\r\n'
            "    timeout /t 2 /nobreak >nul\r\n"
            "    goto retry\r\n"
            "  ) else (\r\n"
            '    echo Update fail ho gaya - purana version hi chalu hai, tool ko khud khol lein. >> "%LOG%"\r\n'
            f'    start "" "{exe_path}"\r\n'
            "    exit /b 1\r\n"
            "  )\r\n"
            ")\r\n"
            'echo Move ho gaya, naya version start ho raha hai >> "%LOG%"\r\n'
            f'start "" "{exe_path}"\r\n'
            'del "%~f0"\r\n'
        )
    subprocess.Popen(["cmd", "/c", updater_bat], creationflags=subprocess.CREATE_NO_WINDOW)
    print("Update ho gaya - tool khud dobara khul jayega.")
    sys.exit(0)
