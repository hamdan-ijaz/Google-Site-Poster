import os
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv

load_dotenv()

EMAIL = os.environ["GOOGLE_EMAIL"]
PASSWORD = os.environ["GOOGLE_PASSWORD"]
SITE_URL = "https://sites.google.com/view/cheap-call-girl-indore/home"
SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()

    print("Navigating to Google login...")
    page.goto("https://accounts.google.com/signin/v2/identifier?service=wise", timeout=60000)
    page.wait_for_timeout(1500)
    page.screenshot(path=os.path.join(SCRATCH, "01_login_start.png"))

    print("Filling email...")
    page.fill("#identifierId", EMAIL)
    page.click("#identifierNext")
    page.wait_for_timeout(2500)
    page.screenshot(path=os.path.join(SCRATCH, "02_after_email.png"))

    print("Filling password...")
    try:
        page.wait_for_selector("input[type='password']", timeout=15000)
        page.fill("input[type='password']", PASSWORD)
        page.click("#passwordNext")
        page.wait_for_timeout(3000)
    except Exception as e:
        print("Password step issue:", e)
    page.screenshot(path=os.path.join(SCRATCH, "03_after_password.png"))
    print("Current URL after login attempt:", page.url)

    print("Navigating to target site...")
    page.goto(SITE_URL, timeout=60000)
    page.wait_for_timeout(3000)
    page.screenshot(path=os.path.join(SCRATCH, "04_target_site.png"), full_page=True)
    print("Current URL at target site:", page.url)

    with open(os.path.join(SCRATCH, "target_site.html"), "w", encoding="utf-8") as f:
        f.write(page.content())

    browser.close()

print("DONE - screenshots saved in", SCRATCH)
