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

    print("Clicking on the map to select it...")
    page.mouse.click(328, 519)
    page.wait_for_timeout(1000)
    page.screenshot(path=os.path.join(SCRATCH, "mapw_01_selected.png"))

    print("Trying to drag resize handles to widen the map...")
    handles = page.locator("[class*='resize'], circle, [role='slider']")
    print("Potential handle elements:", handles.count())

    elements = page.eval_on_selector_all(
        "[aria-label]",
        "els => els.map(e => ({tag: e.tagName, label: e.getAttribute('aria-label'), role: e.getAttribute('role')}))"
    )
    seen = set()
    for el in elements:
        key = (el['label'], el['role'])
        if key in seen:
            continue
        seen.add(key)
        if el['label'] and ('width' in el['label'].lower() or 'size' in el['label'].lower() or 'layout' in el['label'].lower() or 'full' in el['label'].lower()):
            print(el)

    page.close()
print("DONE")
