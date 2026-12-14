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

    # Click directly on the map image tiles area - scroll the whole page via keyboard first
    page.mouse.click(700, 600)
    page.wait_for_timeout(300)
    for _ in range(4):
        page.keyboard.press("PageDown")
        page.wait_for_timeout(400)
    page.screenshot(path=os.path.join(SCRATCH, "widen_00_after_scroll.png"))

    print("Clicking on map...")
    page.mouse.click(328, 250)
    page.wait_for_timeout(800)
    page.screenshot(path=os.path.join(SCRATCH, "widen_01_map_selected.png"))

    # Dump small elements (potential handles) near the map bounding region
    handles = page.evaluate(
        """
        () => {
            const all = Array.from(document.querySelectorAll('div, span, circle'));
            return all
                .map(e => { const r = e.getBoundingClientRect(); return {tag: e.tagName, cls: e.className && e.className.toString ? e.className.toString().slice(0,40) : '', x: r.x, y: r.y, w: r.width, h: r.height}; })
                .filter(e => e.w > 0 && e.w < 20 && e.h > 0 && e.h < 20 && e.y > 80 && e.y < 420 && e.x > 60 && e.x < 1040);
        }
        """
    )
    print("Small candidate handle elements near map:")
    for h in handles:
        print(h)

    print("Dragging top-right handle to widen the map...")
    start_x, start_y = 539, 253
    end_x, end_y = 1030, 253
    page.mouse.move(start_x, start_y)
    page.wait_for_timeout(300)
    page.mouse.down()
    page.wait_for_timeout(200)
    steps = 10
    for i in range(1, steps + 1):
        ix = start_x + (end_x - start_x) * i / steps
        iy = start_y + (end_y - start_y) * i / steps
        page.mouse.move(ix, iy)
        page.wait_for_timeout(50)
    page.mouse.up()
    page.wait_for_timeout(1000)
    page.screenshot(path=os.path.join(SCRATCH, "widen_02_after_drag.png"))

    page.close()
print("DONE")
