"""
Run this right after `python build_exe.py` to push the new build to
EVERY existing client automatically - no SSH/SCP, no re-zipping,
no re-sending. Every client's exe checks for a newer version on its own
next start and self-updates (see auto_update.py).

Usage: python publish_update.py <version>
Example: python publish_update.py 2026.08.25.2

The version string just needs to be different from the last one you
published - date-based (YYYY.MM.DD.N) is a simple convention that also
sorts/reads naturally, but any string works since it's compared for
equality, not ordering.
"""
import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

ADMIN_SECRET = os.environ["ADMIN_SECRET"]
SERVER = os.environ["LICENSE_SERVER_URL"]
EXE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dist", "GoogleSitesTool.exe")

if len(sys.argv) != 2:
    print("Usage: python publish_update.py <version>")
    sys.exit(1)

version = sys.argv[1].strip()
if not os.path.exists(EXE_PATH):
    print(f"{EXE_PATH} nahi mili - pehle `python build_exe.py` chalao.")
    sys.exit(1)

print(f"Uploading {EXE_PATH} as version {version} to {SERVER} ...")
with open(EXE_PATH, "rb") as f:
    resp = requests.post(
        f"{SERVER}/api/admin/publish-version",
        data={"secret": ADMIN_SECRET, "version": version},
        files={"exe": ("GoogleSitesTool.exe", f)},
        timeout=600,
    )
print(resp.status_code, resp.text)
if resp.status_code == 200:
    print("\nDone - har client agli baar tool kholte hi is version par khud update ho jayega.")
