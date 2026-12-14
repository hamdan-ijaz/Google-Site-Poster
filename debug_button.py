import os
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
EDIT_URL = "https://sites.google.com/d/1ExmJADI43HP8L6KSh0M273-zMfx2fMyw/p/1s1bZX4JGL7UCV4MH0TO26yr5KW7MjGQH/edit"

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://localhost:9222")
    context = browser.contexts[0]
    page = context.new_page()
    page.goto(EDIT_URL, timeout=60000)
    page.wait_for_timeout(3000)
    page.mouse.click(700, 33)
    page.wait_for_timeout(500)

    button_item = page.get_by_text("Button", exact=True).first
    print("count:", page.get_by_text("Button", exact=True).count())
    button_item.scroll_into_view_if_needed()
    page.wait_for_timeout(800)
    page.screenshot(path=os.path.join(SCRATCH, "dbg_01_before_click.png"))
    box = button_item.bounding_box()
    print("box:", box)
    button_item.click(timeout=5000)
    page.wait_for_timeout(1500)
    page.screenshot(path=os.path.join(SCRATCH, "dbg_02_after_click.png"))
    page.close()
print("done")
