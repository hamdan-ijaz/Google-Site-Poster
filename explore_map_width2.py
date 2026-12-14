import os
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
EDIT_URL = "https://sites.google.com/d/16u__eMu-fx70OS58YqJa9yfjl8rS85_Y/p/1u6qSxeXx04IvfaZ5O5Jvp9jsPK1_fsMt/edit"

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://localhost:9222")
    context = browser.contexts[0]
    page = context.new_page()
    page.goto(EDIT_URL, timeout=60000)
    page.wait_for_timeout(3000)

    # Scroll down within the editor canvas to find the map
    page.mouse.wheel(0, 500)
    page.wait_for_timeout(800)
    page.screenshot(path=os.path.join(SCRATCH, "mapw2_00_scrolled.png"))

    page.close()
print("DONE - check screenshot to locate the map, then we'll click precisely")
