import os
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

with sync_playwright() as p:
    try:
        browser = p.chromium.connect_over_cdp("http://localhost:9222")
    except Exception as e:
        raise SystemExit(
            "Could not connect to Chrome on port 9222.\n"
            "Run launch_real_chrome.bat first, log in to Google in the window it opens, "
            "then run this script again while that window stays open.\n"
            f"Underlying error: {e}"
        )

    context = browser.contexts[0]
    page = context.new_page()

    print("Checking login state via Google account page...")
    page.goto("https://myaccount.google.com/", timeout=60000)
    page.wait_for_timeout(2500)
    page.screenshot(path=os.path.join(SCRATCH, "01_account_check.png"))
    print("Current URL:", page.url)
    print("Logged in:", "myaccount.google.com" in page.url)

    print("Opening Google Sites (new site screen) to confirm access...")
    page.goto("https://sites.google.com/new", timeout=60000)
    page.wait_for_timeout(2500)
    page.screenshot(path=os.path.join(SCRATCH, "02_sites_new.png"))
    print("Current URL:", page.url)

    page.close()
    # Do not close the browser - it's the user's real Chrome window.

print("DONE - screenshots saved in", SCRATCH)
