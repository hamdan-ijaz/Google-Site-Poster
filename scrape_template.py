import os
import re
import json
import sys
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

DEFAULT_URL = "https://sites.google.com/view/bansalacrepairservices/home"
CITY_HINTS = [
    "delhi", "mumbai", "indore", "pune", "bangalore", "bengaluru", "hyderabad",
    "chennai", "kolkata", "ahmedabad", "jaipur", "lucknow", "chandigarh",
    "gurgaon", "gurugram", "noida", "surat", "nagpur", "bhopal", "patna",
]


def detect_city(text: str) -> str | None:
    lowered = text.lower()
    for city in CITY_HINTS:
        if city in lowered:
            return city.title()
    return None


def scrape(url: str) -> dict:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url, timeout=60000)
        page.wait_for_timeout(2000)

        title = page.title()

        # Banner / hero image: first large <img> on the page
        banner = page.evaluate(
            """
            () => {
                const imgs = Array.from(document.querySelectorAll('img'));
                const big = imgs
                    .map(img => ({src: img.src, area: img.naturalWidth * img.naturalHeight}))
                    .filter(i => i.src && i.area > 0)
                    .sort((a, b) => b.area - a.area);
                return big.length ? big[0].src : null;
            }
            """
        )

        # Main text content
        body_text = page.evaluate("() => document.body.innerText")
        body_text = re.sub(r"\n{2,}", "\n\n", body_text).strip()

        # Phone numbers (loose match, works for +91 / US formats)
        phones = list(set(re.findall(r"(?:\+?\d[\d\-\s]{7,}\d)", body_text)))

        city = detect_city(body_text) or detect_city(title)

        page.screenshot(path=os.path.join(SCRATCH, "template_scrape.png"), full_page=True)
        browser.close()

    return {
        "source_url": url,
        "title": title,
        "banner_image": banner,
        "phones": phones[:5],
        "city_detected": city,
        "content_preview": body_text[:2000],
    }


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    data = scrape(url)
    out_path = os.path.join(SCRATCH, "template_data.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"\nSaved to {out_path}")
