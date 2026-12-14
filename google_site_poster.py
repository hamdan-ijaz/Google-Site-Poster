"""
Reusable Google Sites post creator.

Usage:
    python google_site_poster.py post_config.json

post_config.json shape (all fields except site_name/title/content optional -
missing ones just skip that block, they never crash the run):
{
  "site_name": "...",
  "title": "...",
  "content": "...",
  "call_number": "923001234567",
  "whatsapp_number": "923001234567",
  "city": "Karachi",
  "banner_image_url": "https://... (optional, downloaded then uploaded)",
  "banner_image_path": "C:\\path\\to\\local.jpg (optional, used instead of URL)",
  "image_row_paths": ["C:\\...\\1.jpg", "C:\\...\\2.jpg", "C:\\...\\3.jpg"]
}

Layout order produced: header (title+banner) -> 3-image row -> content ->
Call button -> WhatsApp button -> full-width map.

Requires launch_real_chrome.bat to already be running and logged in
(connects via CDP on localhost:9222 - no automated Google login here).
Leaves the new site UNPUBLISHED so it can be reviewed before going live.
"""

import os
import sys
import json
import urllib.request
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)


def shot(page, name):
    page.screenshot(path=os.path.join(SCRATCH, name), full_page=False)
    print(f"  screenshot: {name}")


def click_visible_text(page, text, exact=True, timeout_each=1500):
    """Google Sites often has hidden duplicate/tooltip elements with the same
    text as the real, visible menu item. Plain get_by_text() can grab the
    hidden one and hang. This finds the first actually-visible match."""
    locs = page.get_by_text(text, exact=exact)
    count = locs.count()
    for i in range(count):
        loc = locs.nth(i)
        try:
            if loc.is_visible():
                loc.click(timeout=timeout_each)
                return True
        except Exception:
            continue
    return False


def insert_button(page, label, url):
    """Inserts a Button content block with given label/link. Assumes the
    sidebar Insert panel is showing (call after Escape)."""
    button_item = page.locator("button[role='menuitem'][aria-label='Button']").first
    button_item.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    try:
        button_item.click(timeout=5000)
    except Exception:
        box = button_item.bounding_box()
        page.mouse.click(box["x"] - 20, box["y"] + box["height"] / 2)
    page.wait_for_timeout(1200)
    page.locator("input[aria-label='Name']").fill(label)
    page.locator("input[aria-label='Link']").fill(url)
    page.wait_for_timeout(300)
    page.get_by_role("button", name="Insert").click()
    page.wait_for_timeout(1500)


def insert_three_image_row(page, image_paths):
    """Inserts the 'Three images' content block layout and uploads a local
    image into each of its 3 placeholders. image_paths: list of up to 3
    local file paths. Best-effort per slot - a failed slot is skipped."""
    tile = page.locator("[aria-label='Add layout: Three images']").first
    tile.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    try:
        tile.click(timeout=5000)
    except Exception as e:
        print("   3-image layout insert failed:", e)
        return
    page.wait_for_timeout(1500)

    placeholders = page.locator("[aria-label='Content placeholder']")
    n = min(placeholders.count(), len(image_paths))
    for i in range(n):
        try:
            ph = placeholders.nth(i)
            ph.click(timeout=5000)
            page.wait_for_timeout(700)
            with page.expect_file_chooser(timeout=6000) as fc_info:
                if not click_visible_text(page, "Upload", exact=True, timeout_each=3000):
                    raise RuntimeError("Upload menu item not found/visible")
            fc_info.value.set_files(image_paths[i])
            page.wait_for_timeout(2000)
        except Exception as e:
            print(f"   3-image slot {i} failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)


def widen_selected_block(page, canvas_left=68, canvas_right=1032):
    """Drags the left/right resize handles of the currently-selected block
    out to the canvas edges. Best-effort: silently no-ops if no handles found."""
    try:
        handles = page.evaluate(
            """
            () => {
                const all = Array.from(document.querySelectorAll('div.aGAaLb'));
                return all.map(e => {
                    const r = e.getBoundingClientRect();
                    return {x: r.x + r.width / 2, y: r.y + r.height / 2};
                });
            }
            """
        )
        if len(handles) < 2:
            print("   widen: no resize handles found, skipping")
            return
        # group by rounded y to find the pair of side (mid-height) handles
        from collections import defaultdict
        groups = defaultdict(list)
        for h in handles:
            groups[round(h["y"] / 5) * 5].append(h["x"])
        # pick the y-group with the widest x spread (that's the left/right side pair)
        best_y, best_xs = None, None
        best_spread = -1
        for y, xs in groups.items():
            spread = max(xs) - min(xs)
            if spread > best_spread:
                best_spread = spread
                best_y = y
                best_xs = xs
        left_x, right_x = min(best_xs), max(best_xs)

        def drag(from_x, from_y, to_x, to_y):
            page.mouse.move(from_x, from_y)
            page.wait_for_timeout(200)
            page.mouse.down()
            page.wait_for_timeout(150)
            steps = 10
            for i in range(1, steps + 1):
                page.mouse.move(from_x + (to_x - from_x) * i / steps, from_y + (to_y - from_y) * i / steps)
                page.wait_for_timeout(40)
            page.mouse.up()
            page.wait_for_timeout(600)

        print(f"   widen: dragging right handle ({right_x},{best_y}) -> ({canvas_right},{best_y})")
        drag(right_x, best_y, canvas_right, best_y)
        print(f"   widen: dragging left handle -> ({canvas_left},{best_y})")
        drag(left_x, best_y, canvas_left, best_y)
    except Exception as e:
        print("   widen step failed (non-fatal):", e)


def download_image(url: str) -> str:
    local_path = os.path.join(SCRATCH, "banner_download.jpg")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp, open(local_path, "wb") as f:
        f.write(resp.read())
    return local_path


def create_post(post: dict):
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://localhost:9222")
        context = browser.contexts[0]
        page = context.new_page()

        print("1. Opening blank site template...")
        page.goto("https://sites.google.com/new", timeout=60000)
        page.wait_for_timeout(3000)
        blank_label = page.get_by_text("Blank site", exact=True).first
        box = blank_label.bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] - 50)
        page.wait_for_timeout(5000)
        print("   Editor URL:", page.url)

        print("2. Setting site name...")
        site_name_input = page.locator("input[aria-label='Site name']")
        site_name_input.click()
        site_name_input.fill(post["site_name"])
        page.keyboard.press("Tab")
        page.wait_for_timeout(1000)

        print("3. Setting page title...")
        title_el = page.get_by_text("Your page title", exact=True)
        title_el.click()
        page.wait_for_timeout(500)
        page.keyboard.press("Control+A")
        page.keyboard.type(post["title"])
        page.wait_for_timeout(500)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        print("4. Dismissing snackbar if present...")
        try:
            snackbar_container = page.locator("text=Visit template gallery").locator("xpath=../..")
            snackbar_container.locator("[aria-label='Close']").click(timeout=3000)
            page.wait_for_timeout(500)
        except Exception:
            pass
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        # 5. Banner image
        image_local_path = post.get("banner_image_path")
        if not image_local_path and post.get("banner_image_url"):
            print("5. Downloading banner image...")
            try:
                image_local_path = download_image(post["banner_image_url"])
                print("   downloaded to", image_local_path)
            except Exception as e:
                print("   banner download failed:", e)
                image_local_path = None

        if image_local_path:
            try:
                print("6. Uploading banner image to header...")
                page.mouse.move(550, 250)
                page.wait_for_timeout(500)
                page.get_by_text("Image", exact=True).first.click()
                page.wait_for_timeout(800)
                with page.expect_file_chooser() as fc_info:
                    click_visible_text(page, "Upload", exact=True)
                fc_info.value.set_files(image_local_path)
                page.wait_for_timeout(3500)
                shot(page, "final_banner_uploaded.png")
            except Exception as e:
                print("   banner upload failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        else:
            print("6. No banner image provided - skipping.")

        # 7. Three-image row (optional, if image_row_paths given)
        image_row_paths = post.get("image_row_paths")
        if image_row_paths:
            try:
                print("7. Inserting 3-image row...")
                insert_three_image_row(page, image_row_paths)
                shot(page, "final_image_row.png")
            except Exception as e:
                print("   3-image row failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        else:
            print("7. No image_row_paths given - skipping 3-image row.")

        # 8. Content text box
        try:
            print("8. Inserting content text box...")
            page.locator(".oZDEgf").nth(0).click()
            page.wait_for_timeout(1200)
            page.keyboard.type(post["content"])
            page.wait_for_timeout(800)
            shot(page, "final_content_placed.png")
        except Exception as e:
            print("   content insert failed (non-fatal):", e)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        # 9. Call button
        call_number = post.get("call_number")
        if call_number:
            try:
                print("9. Inserting Call button...")
                insert_button(page, "Call Us", f"tel:{call_number}")
                shot(page, "final_call_button.png")
            except Exception as e:
                print("   call button failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        else:
            print("9. No call_number given - skipping Call button.")

        # 10. WhatsApp button
        if post.get("whatsapp_number"):
            try:
                print("10. Inserting WhatsApp button...")
                insert_button(page, "WhatsApp Us", f"https://wa.me/{post['whatsapp_number']}")
                shot(page, "final_button_placed.png")
            except Exception as e:
                print("   whatsapp button failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        else:
            print("10. No whatsapp_number given - skipping WhatsApp button.")

        # 11. Map (full width)
        if post.get("city"):
            try:
                print("11. Inserting map for city...")
                map_item = page.locator("button[role='menuitem'][aria-label='Map']").first
                map_item.scroll_into_view_if_needed()
                page.wait_for_timeout(500)
                try:
                    map_item.click(timeout=5000)
                except Exception:
                    box = map_item.bounding_box()
                    page.mouse.click(box["x"] - 20, box["y"] + box["height"] / 2)
                page.wait_for_timeout(1500)
                search_box = page.get_by_placeholder("Search Google Maps")
                search_box.click()
                search_box.fill(post["city"])
                page.wait_for_timeout(2000)
                page.keyboard.press("Enter")
                page.wait_for_timeout(2000)
                select_btn = page.get_by_role("button", name="Select")
                if select_btn.count() > 0:
                    select_btn.first.click()
                    page.wait_for_timeout(3000)
                    print("12. Widening map to full width...")
                    widen_selected_block(page)
            except Exception as e:
                print("   map step failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(1000)
            shot(page, "final_map_placed.png")
        else:
            print("11. No city given - skipping map.")

        print("\nDONE. Site left UNPUBLISHED for review.")
        print("Editor URL:", page.url)
        page.close()
        return page.url


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python google_site_poster.py post_config.json")
        sys.exit(1)
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        post = json.load(f)
    create_post(post)
