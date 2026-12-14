"""
Runs once when the packaged client .exe starts (never during Hamdan's own
`python app.py` dev runs - only wired up for a PyInstaller-frozen build, see
app.py's __main__ block). Confirms this client's license key is still
active against Hamdan's Vercel-hosted check endpoint before anything else
starts, so Hamdan can revoke any single client's access at any time from
the Vercel admin endpoint without them having the code to route around it.
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request

LICENSE_API_URL = os.environ.get("LICENSE_API_URL", "")


def license_key_path():
    base = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
    return os.path.join(base, "license.key")


def read_license_key():
    path = license_key_path()
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def _fail(message):
    # Double-clicking the exe opens a console window that closes the
    # INSTANT the process exits - a client (or Hamdan) reported "isa open
    # hote hi band ho jata hai" with no way to read why, because sys.exit
    # right after print() never gave the window a chance to be read.
    # Pausing for a keypress here is what actually shows the message.
    print(message)
    try:
        input("\nBand karne ke liye Enter dabayein...")
    except Exception:
        pass
    sys.exit(1)


def require_valid_license():
    if not LICENSE_API_URL:
        _fail("LICENSE_API_URL configured nahi hai is build mein - chal nahi sakta.")

    key = read_license_key()
    if not key:
        _fail(f"license.key file nahi mili ({license_key_path()}). Tool nahi chalega.")

    # Every start-up is an online check, deliberately - this is what makes
    # a revoke actually take effect immediately instead of only on the
    # client's next reinstall.
    #
    # Retried a few times before giving up (2026-08-25) - confirmed live
    # the VPS/network this hits can blip for a few seconds at a time even
    # when it's genuinely up (transient timeouts observed independently
    # of any client's own network), and this is the exact call that made
    # "GoogleSitesTool.exe closes right after opening" happen with no
    # other explanation.
    url = f"{LICENSE_API_URL}?key={urllib.parse.quote(key)}"
    last_error = None
    data = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                data = json.loads(resp.read())
            break
        except Exception as e:
            last_error = e
            if attempt < 2:
                time.sleep(3)
    if data is None:
        _fail(f"License check nahi ho saka (internet connection check karein): {last_error}")

    if not data.get("valid"):
        _fail("License invalid ya band kar di gayi hai. Tool nahi chalega.")

    os.environ["LICENSE_KEY"] = key
