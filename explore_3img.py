import os
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
EDIT_URL = "https://sites.google.com/d/1b-qBrLVC4BSKlD0AS1KZ0f8_a8ThXbqp/p/16NmArA0xflcylmBJ64-B3xY1EH_zgZ1w/edit"

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://localhost:9222")
    context = browser.contexts[0]
    page = context.new_page()
    page.goto(EDIT_URL, timeout=60000)
    page.wait_for_timeout(3000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)

    print("Clicking 'Add layout: Three images' content block...")
    tile = page.locator("[aria-label='Add layout: Three images']").first
    tile.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    box = tile.bounding_box()
    print("tile box:", box)
    try:
        tile.click(timeout=5000)
    except Exception as e:
        print("direct click failed:", e)
        page.mouse.click(box["x"] + box["width"]/2, box["y"] + box["height"]/2)
    page.wait_for_timeout(2000)
    page.screenshot(path=os.path.join(SCRATCH, "img3_01_inserted.png"))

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
        if el['label'] and ('image' in el['label'].lower() or 'add' in el['label'].lower() or 'placeholder' in el['label'].lower()):
            print(el)

    print("Clicking first '+' placeholder...")
    page.mouse.click(255, 283)
    page.wait_for_timeout(1000)
    page.screenshot(path=os.path.join(SCRATCH, "img3_02_plus_clicked.png"))

    print("Uploading to first slot...")
    with page.expect_file_chooser() as fc_info:
        page.mouse.click(280, 347)
    fc_info.value.set_files(r"E:\google-sites-tool\output\placeholder_banner.png")
    page.wait_for_timeout(2500)
    page.screenshot(path=os.path.join(SCRATCH, "img3_03_slot1_done.png"))

    page.close()
print("DONE")
