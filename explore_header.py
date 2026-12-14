import os
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

# Reuse the last test site created, so we don't rebuild from scratch each time.
EDIT_URL = "https://sites.google.com/d/1JbY7vo56h-evXe6eHdopnZuO4zSir9e3/p/1F_X8vSVOVF75hYFefMs7UuQn7HZXcpnz/edit"

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://localhost:9222")
    context = browser.contexts[0]
    page = context.new_page()

    page.goto(EDIT_URL, timeout=60000)
    page.wait_for_timeout(4000)
    page.screenshot(path=os.path.join(SCRATCH, "hdr_01_loaded.png"))

    print("Hovering over header/banner area...")
    page.mouse.move(550, 250)
    page.wait_for_timeout(1000)
    page.screenshot(path=os.path.join(SCRATCH, "hdr_02_hover.png"))

    print("Clicking 'Header type' dropdown...")
    page.get_by_text("Header type", exact=True).click()
    page.wait_for_timeout(1000)
    page.screenshot(path=os.path.join(SCRATCH, "hdr_03_header_type_menu.png"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)

    print("Clicking directly on title text to select it, then checking for a '+' add-button nearby...")
    page.get_by_text("AC Repair", exact=False).first.click()
    page.wait_for_timeout(800)
    page.screenshot(path=os.path.join(SCRATCH, "hdr_04_title_selected.png"))

    print("Hovering just below the title box inside the header...")
    page.mouse.move(550, 430)
    page.wait_for_timeout(800)
    page.screenshot(path=os.path.join(SCRATCH, "hdr_05_below_title.png"))

    print("Clicking Header type again and trying 'Cover' style...")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    page.mouse.move(550, 250)
    page.wait_for_timeout(500)
    page.get_by_text("Header type", exact=True).click()
    page.wait_for_timeout(800)
    page.get_by_text("Cover", exact=True).click()
    page.wait_for_timeout(1500)
    page.screenshot(path=os.path.join(SCRATCH, "hdr_06_cover_style.png"))
    page.mouse.move(550, 250)
    page.wait_for_timeout(800)
    page.screenshot(path=os.path.join(SCRATCH, "hdr_07_cover_hover.png"))

    elements = page.eval_on_selector_all(
        "[aria-label]",
        "els => els.map(e => ({tag: e.tagName, label: e.getAttribute('aria-label'), role: e.getAttribute('role')}))"
    )
    seen = set()
    print("\nAria-labelled elements while hovering header:")
    for el in elements:
        key = (el['label'], el['role'])
        if key in seen:
            continue
        seen.add(key)
        if el['label'] and ('header' in el['label'].lower() or 'button' in el['label'].lower() or 'add' in el['label'].lower() or 'insert' in el['label'].lower()):
            print(el)

    page.close()

print("DONE")
