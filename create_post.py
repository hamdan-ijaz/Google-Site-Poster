import os
import sys
import json
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

# Test content - stand-in for a real post (AC repair style, generic/legit)
POST = {
    "site_name": "Test Post Automation",
    "title": "AC Repair Service in Karachi",
    "content": (
        "Need fast, reliable AC repair? Our certified technicians handle "
        "installation, gas refilling, and full servicing for all major brands. "
        "Same-day appointments available across the city."
    ),
    "whatsapp_number": "923001234567",
    "city": "Karachi",
}


def shot(page, name):
    page.screenshot(path=os.path.join(SCRATCH, name), full_page=False)
    print(f"  screenshot: {name}")


with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://localhost:9222")
    context = browser.contexts[0]
    page = context.new_page()

    print("1. Opening Sites picker...")
    page.goto("https://sites.google.com/new", timeout=60000)
    page.wait_for_timeout(3000)

    print("2. Opening blank site template...")
    blank_label = page.get_by_text("Blank site", exact=True).first
    box = blank_label.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] - 50)
    page.wait_for_timeout(5000)
    print("   Editor URL:", page.url)
    shot(page, "post_01_editor_open.png")

    print("3. Setting site name...")
    site_name_input = page.locator("input[aria-label='Site name']")
    site_name_input.click()
    site_name_input.fill(POST["site_name"])
    page.keyboard.press("Tab")
    page.wait_for_timeout(1000)
    shot(page, "post_02_site_name.png")

    print("4. Setting page title...")
    title_el = page.get_by_text("Your page title", exact=True)
    title_el.click()
    page.wait_for_timeout(500)
    page.keyboard.press("Control+A")
    page.keyboard.type(POST["title"])
    page.wait_for_timeout(500)
    page.mouse.click(600, 550)  # click empty canvas to deselect
    page.wait_for_timeout(1000)
    shot(page, "post_03_title_set.png")

    print("4b. Closing any snackbar/tooltip overlay...")
    try:
        snackbar_container = page.locator("text=Visit template gallery").locator("xpath=../..")
        snackbar_close = snackbar_container.locator("[aria-label='Close']")
        snackbar_close.click(timeout=3000)
        page.wait_for_timeout(500)
        print("   closed via snackbar button")
    except Exception as e:
        print("   snackbar close attempt failed:", e)
    page.keyboard.press("Escape")
    page.wait_for_timeout(1000)
    shot(page, "post_03b_after_dismiss.png")

    overlay_info = page.evaluate(
        """
        () => {
            const els = Array.from(document.querySelectorAll('.oZDEgf'));
            return els.map(e => {
                const r = e.getBoundingClientRect();
                const cs = getComputedStyle(e);
                return {rect: [r.x, r.y, r.width, r.height], pointerEvents: cs.pointerEvents, zIndex: cs.zIndex, display: cs.display, visibility: cs.visibility};
            });
        }
        """
    )
    print("Overlay .oZDEgf elements:", overlay_info)

    print("5. Inserting text box for content...")
    page.locator(".oZDEgf").nth(0).click()
    page.wait_for_timeout(1500)
    shot(page, "post_04_textbox_inserted.png")
    # After insert, Sites usually drops it awaiting a click-drag or auto places it;
    # try typing directly - most versions focus the new text box automatically.
    page.keyboard.type(POST["content"])
    page.wait_for_timeout(1000)
    page.mouse.click(600, 550)
    shot(page, "post_05_textbox_filled.png")

    print("6. Inserting WhatsApp button (scroll sidebar to find 'Button')...")
    button_item = page.get_by_text("Button", exact=True)
    button_item.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    button_item.click()
    page.wait_for_timeout(1500)
    shot(page, "post_06_button_inserted.png")

    print("7. Filling button dialog (name + WhatsApp link)...")
    page.wait_for_timeout(500)
    page.locator("input[aria-label='Name']").fill("WhatsApp Us")
    page.locator("input[aria-label='Link']").fill(f"https://wa.me/{POST['whatsapp_number']}")
    page.wait_for_timeout(500)
    shot(page, "post_07_button_filled.png")
    page.get_by_role("button", name="Insert").click()
    page.wait_for_timeout(1500)
    shot(page, "post_08_button_placed.png")

    print("8. Deselecting and inserting Map...")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    map_item = page.get_by_text("Map", exact=True)
    map_item.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    try:
        map_item.click(timeout=5000)
    except Exception:
        box = map_item.bounding_box()
        page.mouse.click(box["x"] - 20, box["y"] + box["height"] / 2)
    page.wait_for_timeout(1500)
    shot(page, "post_09_map_dialog.png")

    print("9. Searching for city in map dialog...")
    try:
        search_box = page.locator("input[type='text']").last
        search_box.click()
        search_box.fill(POST["city"])
        page.wait_for_timeout(2000)
        shot(page, "post_10_map_search.png")
        page.keyboard.press("Enter")
        page.wait_for_timeout(2000)
        shot(page, "post_11_map_result.png")
        select_btn = page.get_by_role("button", name="Select")
        if select_btn.count() > 0:
            select_btn.first.click()
            page.wait_for_timeout(3000)
    except Exception as e:
        print("   map search step issue:", e)
    page.mouse.click(700, 560)
    page.wait_for_timeout(1500)
    shot(page, "post_12_map_placed.png")

    print("DONE - review screenshots in output/. Site left UNPUBLISHED for review (Publish not clicked).")
    print("Editor URL:", page.url)
    page.close()
