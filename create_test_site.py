import os
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://localhost:9222")
    context = browser.contexts[0]
    page = context.new_page()

    print("Opening Google Sites picker...")
    page.goto("https://sites.google.com/new", timeout=60000)
    page.wait_for_timeout(3000)

    print("Inspecting 'Blank site' tile...")
    matches = page.evaluate(
        """
        () => {
            const all = Array.from(document.querySelectorAll('*'));
            const hits = all.filter(e => e.childNodes.length && Array.from(e.childNodes).some(n => n.nodeType===3 && n.textContent.trim()==='Blank site'));
            return hits.map(e => ({tag: e.tagName, cls: e.className, role: e.getAttribute('role'), clickable: !!e.onclick}));
        }
        """
    )
    print(matches)

    print("Clicking first tile image (Blank site is the first template tile)...")
    tiles = page.locator("div[role='button']").all()
    print(f"Found {len(tiles)} role=button divs")
    # Click via the image thumbnail near the 'Blank site' label using bounding box
    blank_label = page.get_by_text("Blank site", exact=True).first
    box = blank_label.bounding_box()
    print("Blank site label bounding box:", box)
    if box:
        # click slightly above the label, on the tile thumbnail
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] - 50)
    page.wait_for_timeout(5000)
    page.screenshot(path=os.path.join(SCRATCH, "editor_02_blank_site.png"), full_page=False)
    print("Current URL:", page.url)

    elements = page.eval_on_selector_all(
        "[aria-label]",
        "els => els.slice(0, 120).map(e => ({tag: e.tagName, label: e.getAttribute('aria-label'), role: e.getAttribute('role')}))"
    )
    print("\nAria-labelled elements on editor page:")
    seen = set()
    for el in elements:
        key = (el['label'], el['role'])
        if key in seen:
            continue
        seen.add(key)
        print(el)

    page.close()

print("\nDONE")
