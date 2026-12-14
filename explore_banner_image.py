import os
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

EDIT_URL = "https://sites.google.com/d/1JbY7vo56h-evXe6eHdopnZuO4zSir9e3/p/1F_X8vSVOVF75hYFefMs7UuQn7HZXcpnz/edit"

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://localhost:9222")
    context = browser.contexts[0]
    page = context.new_page()

    page.goto(EDIT_URL, timeout=60000)
    page.wait_for_timeout(3000)
    page.mouse.move(550, 250)
    page.wait_for_timeout(800)

    print("Clicking header 'Image' dropdown...")
    page.get_by_text("Image", exact=True).first.click()
    page.wait_for_timeout(1000)
    page.screenshot(path=os.path.join(SCRATCH, "banner_01_image_menu.png"))

    print("Clicking 'Select'...")
    page.get_by_text("Select", exact=True).first.click()
    page.wait_for_timeout(4000)
    page.screenshot(path=os.path.join(SCRATCH, "banner_02_select_dialog.png"))

    print("Frames on page:")
    for f in page.frames:
        print(" -", f.url)

    picker_frame = None
    for f in page.frames:
        if "docs.google.com/picker" in f.url:
            picker_frame = f
            break

    if picker_frame:
        print("Found picker frame, waiting for it to render...")
        page.wait_for_timeout(2000)
        try:
            picker_frame.get_by_text("By URL", exact=True).click(timeout=8000)
            page.wait_for_timeout(1500)
            page.screenshot(path=os.path.join(SCRATCH, "banner_03_by_url_tab.png"))
            url_input = picker_frame.locator("input[type='text']").first
            url_input.fill("https://lh3.googleusercontent.com/sitesv/AG8ngQWoOMN3oCeK5sGQsQMitlCVng3dJCT266qX4ku93H7jQLXm9UIM-oP-tM8ZPr5mo30d3-a4njS9N51VE1a4IkN5CA5FtmKLCrQlNQcnpSL49fSxVvoo_5yg6JsEc88WJqPA8_e47jxBk54oh7geDnqRBjsFm5w0qVnkOU18sarJ5_YYXiRWaOo3zf9Xgt572mRmVZjQJ_ksSYJ9bH7oqbPJBNufpKxhE-3IAomjxOE=w1280")
            page.wait_for_timeout(1000)
            page.screenshot(path=os.path.join(SCRATCH, "banner_04_url_filled.png"))
            print("By URL tab filled - check screenshot for an Insert/Select button.")
            url_input.press("Enter")
            page.wait_for_timeout(2000)
            page.screenshot(path=os.path.join(SCRATCH, "banner_05_after_enter.png"))
            insert_btn = picker_frame.get_by_role("button", name="Insert")
            if insert_btn.count() == 0:
                insert_btn = picker_frame.get_by_role("button", name="Select")
            print("Insert/Select buttons found:", insert_btn.count())
            if insert_btn.count() > 0:
                insert_btn.first.click(timeout=5000)
                page.wait_for_timeout(2500)
                page.screenshot(path=os.path.join(SCRATCH, "banner_06_inserted.png"))
        except Exception as e:
            print("By URL flow failed:", e)
    else:
        print("No picker frame found.")

    elements = page.eval_on_selector_all(
        "[aria-label], [role='menuitem']",
        "els => els.map(e => ({tag: e.tagName, label: e.getAttribute('aria-label') || e.textContent.trim().slice(0,40), role: e.getAttribute('role')}))"
    )
    seen = set()
    for el in elements:
        key = (el['label'], el['role'])
        if key in seen:
            continue
        seen.add(key)
        if el['label']:
            print(el)

    page.close()

print("DONE")
