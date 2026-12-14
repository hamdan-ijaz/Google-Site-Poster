"""
Builds the client-distributable GoogleSitesTool.exe (Hamdan, 2026-08-22).
Run on your own PC: `python build_exe.py`. Output: dist/GoogleSitesTool.exe

This bundles the Playwright Node driver explicitly (not just the Python
package) because the client machine never runs `playwright install` -
without this the exe would fail on the client's PC even though it works
fine here in dev.

UPX (2026-09-04): every update has to be downloaded again in full by
every client, and this VPS's own bandwidth cap makes that slow (~15 min
reported) - UPX shrinks the exe by ~24% (54MB -> 41MB, confirmed live,
the Playwright driver's node.exe is most of that and compresses well),
directly cutting that wait. Auto-detected via winget's install path if
present; build still works without it, just bigger.
"""
import glob
import os
import subprocess
import sys

try:
    import playwright
except ImportError:
    print("playwright not installed here - run: pip install -r requirements.txt")
    sys.exit(1)

subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "pyinstaller"], check=True)

driver_dir = os.path.join(os.path.dirname(playwright.__file__), "driver")
if not os.path.isdir(driver_dir):
    print(f"Playwright driver nahi mila at {driver_dir} - pehle isi PC par `python -c \"from playwright.sync_api import sync_playwright\"` chala ke check karo playwright thik se installed hai.")
    sys.exit(1)

args = [
    sys.executable, "-m", "PyInstaller",
    "--onefile", "--noconfirm", "--name", "GoogleSitesTool",
    "--add-data", f"templates{os.pathsep}templates",
    "--add-data", f"static{os.pathsep}static",
    "--add-data", f"{driver_dir}{os.pathsep}playwright/driver",
    "--add-data", f"VERSION{os.pathsep}.",
    "--hidden-import", "license_check",
    "--hidden-import", "auto_update",
]

upx_matches = glob.glob(os.path.expandvars(
    r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\UPX.UPX_*\upx-*-win64"
))
if upx_matches:
    args += ["--upx-dir", upx_matches[0]]
    print(f"UPX mil gaya ({upx_matches[0]}) - compressed build banega.")
else:
    print("UPX nahi mila (winget install UPX.UPX chala ke laga sakte ho) - bina compression ke build ban rahi hai.")

args.append("app.py")
subprocess.run(args, check=True)
print("\nBuild done: dist/GoogleSitesTool.exe")
print("Client ko dena hai: dist/GoogleSitesTool.exe + ek 'license.key' file (unki apni key, isi exe ke saath waali folder mein) + .env (LICENSE_API_URL/UPDATE_API_URL set kiya hua, GROK_API_KEY KHAALI/absent rakhna).")
print("Har naye build ke baad `python publish_update.py <version>` chalao taake sab clients agli baar khulte hi khud update ho jayein.")
