import os
from playwright.sync_api import sync_playwright

SESSION_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "google_session.json")
SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

if not os.path.exists(SESSION_PATH):
    raise SystemExit(
        "No saved session found. Run save_google_session.py (or the .bat) first, "
        "log in manually in the window that opens, then press Enter there to save it."
    )

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context(storage_state=SESSION_PATH)
    page = context.new_page()

    print("Checking login state via Google account page...")
    page.goto("https://myaccount.google.com/", timeout=60000)
    page.wait_for_timeout(2500)
    page.screenshot(path=os.path.join(SCRATCH, "01_account_check.png"))
    print("Current URL:", page.url)
    logged_in = "myaccount.google.com" in page.url
    print("Logged in:" , logged_in)

    print("Opening Google Sites (new site screen) to confirm access...")
    page.goto("https://sites.google.com/new", timeout=60000)
    page.wait_for_timeout(2500)
    page.screenshot(path=os.path.join(SCRATCH, "02_sites_new.png"))
    print("Current URL:", page.url)

    browser.close()

print("DONE - screenshots saved in", SCRATCH)
