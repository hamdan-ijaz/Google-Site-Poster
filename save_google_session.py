import os
from playwright.sync_api import sync_playwright

SESSION_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "google_session.json")

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()
    page.goto("https://accounts.google.com/", timeout=60000)
    print()
    print("A Chrome window has opened.")
    print("Log in to your Google account normally in that window (email, password, any 2FA).")
    print("Once you're fully logged in and see your Google Account page, come back here.")
    input("Press Enter here once login is complete... ")
    context.storage_state(path=SESSION_PATH)
    print(f"Session saved to: {SESSION_PATH}")
    browser.close()
