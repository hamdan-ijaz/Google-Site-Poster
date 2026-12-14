"""
Shared utilities for the Google Sites content-automation tool:
- Grok (x.ai) API calling with refusal/validation retries
- generic text helpers (slugify, phone swap, heading detection)
- scrape_google_site(): reads an existing PUBLISHED Google Site and returns
  its content as an ordered list of generic "blocks" (banner/text/
  image_grid/button) instead of a fixed shape - a source post can have any
  number of images/buttons/text sections, and this must not crash or drop
  a whole run just because one post's layout is unusual. Unknown/unparsable
  bits are skipped, never raised.

Ported from E:\\firstpost\\core.py where the underlying technique is
platform-agnostic (Grok calling, retries, slugify, phone replace, heading
detection) - Firstory-specific pieces (login, publish-flow, spam-filter
workarounds) are NOT carried over since this tool targets Google Sites.
"""

import os
import re
import json
import glob
import sys
import time
import requests
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

if getattr(sys, "frozen", False):
    # Packaged client .exe: cwd isn't reliably the exe's own folder (e.g.
    # launched via a shortcut with a different "start in" dir), so point
    # dotenv straight at the .env sitting next to the exe rather than
    # relying on load_dotenv()'s cwd-upward search.
    load_dotenv(os.path.join(os.path.dirname(sys.executable), ".env"))
else:
    load_dotenv()

GROK_API_KEY = os.getenv("GROK_API_KEY")
GROK_MODEL = os.getenv("GROK_MODEL", "grok-4")
GROK_URL = "https://api.x.ai/v1/chat/completions"

# Ported from E:\firstpost\core.py (Hamdan, 2026-08-24) - bulk-submits
# published URLs to gooindex.com for Google indexing. Unlike GROK_API_KEY
# this is the CLIENT's own gooindex account, not Hamdan's - stays in the
# client's own .env, no server-side proxy needed for this one.
GOOINDEX_EMAIL = os.getenv("GOOINDEX_EMAIL")
GOOINDEX_PASSWORD = os.getenv("GOOINDEX_PASSWORD")
GOOINDEX_LOGIN_URL = "https://gooindex.com/login"
GOOINDEX_BULK_URL = "https://gooindex.com/user/bulk-submission"

# Set only in the packaged client build (Hamdan, 2026-08-22): routes Grok
# calls through his self-hosted license-server's /api/grok proxy instead
# of calling x.ai directly, so the real GROK_API_KEY never has to sit on
# a client's machine where it could be pulled out of the .env file.
# Hamdan's own local dev runs leave this unset and call x.ai directly
# exactly as before. (LICENSE_KEY itself is read fresh at call time in
# call_grok, not cached at module level - see the comment there.)
GROK_PROXY_URL = os.getenv("GROK_PROXY_URL")


def grok_configured():
    return bool(GROK_API_KEY or GROK_PROXY_URL)


def noop_progress(event):
    pass


# ---------------------------------------------------------------------------
# Grok calling (identical technique to firstpost/core.py - a remote reset
# mid-request needs several growing-backoff attempts, and a 200-with-refusal
# response must never be typed into a real post as if it were content)
# ---------------------------------------------------------------------------

def request_with_retry(method, url, attempts=5, delay=4, **kwargs):
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return requests.request(method, url, **kwargs)
        except requests.exceptions.RequestException as e:
            last_error = e
            if attempt < attempts:
                import time
                time.sleep(delay * attempt)
    raise last_error


def call_grok(prompt, temperature=1.0, max_tokens=None, json_mode=False, timeout=120):
    if not grok_configured():
        raise RuntimeError("GROK_API_KEY not set in .env")
    payload = {
        "model": GROK_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
    }
    if max_tokens:
        payload["max_tokens"] = max_tokens
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    if GROK_PROXY_URL:
        # Hamdan, 2026-09-04: "400 Client Error... /api/grok" on every
        # single AI Generated call in the real packaged exe - the
        # module-level LICENSE_KEY constant above was read ONCE at
        # import time (core.py gets imported via app.py's `import jobs`
        # before license_check.require_valid_license() has run and set
        # the env var), so it was always None/empty here regardless of
        # a valid license - the server correctly rejected every call
        # with 400 "license_key required". Reading it fresh at call time
        # instead of trusting that stale constant fixes it.
        license_key = os.environ.get("LICENSE_KEY")
        resp = request_with_retry(
            "POST", GROK_PROXY_URL,
            headers={"Content-Type": "application/json"},
            json={"license_key": license_key, "payload": payload}, timeout=timeout,
        )
        resp.raise_for_status()
        return resp.json()["content"]

    resp = request_with_retry(
        "POST", GROK_URL,
        headers={"Authorization": f"Bearer {GROK_API_KEY}", "Content-Type": "application/json"},
        json=payload, timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


AI_REFUSAL_PATTERN = re.compile(
    r"^\s*(i'?m sorry|i am sorry|sorry,|i cannot|i can'?t|i am unable|i'?m unable|"
    r"as an ai|i apologize|unable to (process|assist|comply|fulfill)|"
    r"i (do not|don'?t) have (the )?ability|this request (violates|cannot)|"
    r"i'?m not able to|i won'?t be able to)",
    re.IGNORECASE,
)


def looks_like_ai_refusal(text):
    return not text or not text.strip() or bool(AI_REFUSAL_PATTERN.match(text.strip()))


def call_grok_validated(prompt, min_words=0, reference_words=None, temperature=1.0, timeout=120, max_tokens=None):
    min_expected = max(min_words, round((reference_words or 0) * 0.3))
    last_result = None
    for attempt in range(2):
        result = call_grok(prompt, temperature=temperature, timeout=timeout, max_tokens=max_tokens)
        last_result = result
        if looks_like_ai_refusal(result):
            continue
        if min_expected and len(result.split()) < min_expected:
            continue
        return result
    raise RuntimeError(
        "Grok se is post ke liye theek se content generate nahi hua (shayad prompt "
        "ambiguous tha ya AI ne request refuse kar di) - is post ko skip kar diya gaya. "
        f"Prompt clear/specific karke dobara try karein. Grok ka last response: {(last_result or '').strip()[:200]}"
    )


def call_grok_short_answer(prompt, temperature=0.2, timeout=60, max_len=60):
    last_result = None
    for attempt in range(2):
        result = call_grok(prompt, temperature=temperature, timeout=timeout).strip()
        last_result = result
        if looks_like_ai_refusal(result):
            continue
        if not result or len(result) > max_len or "\n" in result or len(result.split()) > 6:
            continue
        return result
    raise RuntimeError(
        "Grok se chota, saaf jawab nahi mila (refuse kar diya ya format ghalat tha) - skip kar diya gaya. "
        f"Grok ka last response: {(last_result or '').strip()[:200]}"
    )


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def slugify(text, max_len=100):
    text = (text or "").lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    if len(text) > max_len:
        text = text[:max_len].rstrip("-")
    return text


def load_used_slugs(out_dir):
    """Slugs already used in PREVIOUS runs, not just the current one -
    read straight from published_links.txt's own URLs
    (https://sites.google.com/view/{slug}/home...). Hamdan, 2026-08-25:
    "jitni bhi post banti hain unka slug hamesha naya/unique ho" - without
    this, unique_slug() only ever compared against the in-memory set built
    during the CURRENT call, so a fresh run on a similar topic days later
    could easily collide with an already-published slug from a past run."""
    used = set()
    path = os.path.join(out_dir, "published_links.txt")
    if not os.path.exists(path):
        return used
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            m = re.match(r"https?://sites\.google\.com/view/([^/]+)/", line.strip())
            if m:
                used.add(m.group(1))
    return used


def unique_slug(base_slug, used_slugs):
    slug = base_slug
    n = 2
    while slug in used_slugs:
        slug = f"{base_slug}-{n}"
        n += 1
    used_slugs.add(slug)
    return slug


PHONE_PATTERN = re.compile(
    r"(?:\+92|0092|0)[\s\-]?3\d{2}[\s\-]?\d{3}[\s\-]?\d{4}"
    r"|0\d{2,4}[\s\-]?\d{6,8}"
    r"|(?:(?:\+91|0091)[\s\-]?)?\b[6-9]\d{4}[\s\-]?\d{5}\b"
)


def replace_phone_numbers(text, phone):
    if not phone or not text:
        return text
    return PHONE_PATTERN.sub(phone, text)


def replace_phrase(text, old_phrase, new_phrase):
    if not text or not old_phrase or not old_phrase.strip():
        return text
    old_phrase = old_phrase.strip()
    prefix = r"\b" if re.match(r"\w", old_phrase[0]) else ""
    suffix = r"\b" if re.match(r"\w", old_phrase[-1]) else ""
    pattern = re.compile(prefix + re.escape(old_phrase) + suffix, re.IGNORECASE)
    return pattern.sub(lambda _: new_phrase, text)


def replace_if_given(text, search_value, target_value):
    if not search_value or not search_value.strip() or not target_value or not target_value.strip():
        return text
    return replace_phrase(text, search_value, target_value)


def clean_body(text, strip_headings=True):
    lines = (text or "").strip().split("\n")
    if strip_headings:
        lines = [re.sub(r"^#+\s*", "", line) for line in lines]
    text = "\n".join(lines).strip()
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def dedupe_paragraphs(content):
    """Drops exact-repeat paragraphs, keeping the first occurrence
    (Hamdan, 2026-08-24: an AI Generated post had its closing body
    paragraph typed 3 times - Grok's own generation had repeated that
    paragraph verbatim near the end of its output, a known LLM failure
    mode with no anti-repetition constraint in the prompt). Applied right
    after generation, before anything gets typed, so it's a hard
    guarantee regardless of what actually caused the repeat upstream."""
    seen = set()
    out = []
    for para in (content or "").split("\n\n"):
        key = para.strip()
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        out.append(para)
    return "\n\n".join(out)


def append_links_file(out_dir, filename, links):
    links = [l for l in links if l]
    if not links:
        return
    path = os.path.join(out_dir, filename)
    with open(path, "a", encoding="utf-8") as f:
        for link in links:
            f.write(link + "\n")


def gooindex_login(page):
    page.goto(GOOINDEX_LOGIN_URL, timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(1000)
    page.fill("input[name='email']", GOOINDEX_EMAIL)
    page.fill("input[name='password']", GOOINDEX_PASSWORD)
    page.click("button.js-submit-btn")
    page.wait_for_url(lambda url: "login" not in url, timeout=60000)
    page.wait_for_timeout(1000)


def submit_links_for_indexing(links, progress=noop_progress, title=None, attempts=3, retry_wait_seconds=8, cdp_url="http://localhost:9222"):
    """Hamdan, 2026-08-24: called right after EACH post publishes (not a
    separate batch button) - "direct post hona ke baad link index kar de".
    Reuses the same already-open, already-logged-in real Chrome (CDP) the
    rest of this file drives, opening gooindex.com in a new tab there,
    rather than firstpost's original p.chromium.launch() - that launched
    its OWN throwaway Playwright-managed browser, which needs a separate
    `playwright install chromium` download this project's client .exe
    never does (the whole rest of this tool only ever connects to the
    client's real, already-running Chrome via CDP)."""
    links = [l for l in links if l]
    if not links:
        return False
    if not GOOINDEX_EMAIL or not GOOINDEX_PASSWORD:
        progress({
            "type": "info",
            "message": "GOOINDEX_EMAIL/GOOINDEX_PASSWORD .env mein set nahi hain - Google indexing submission skip ho gaya.",
        })
        return False

    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            with sync_playwright() as p:
                browser = p.chromium.connect_over_cdp(cdp_url)
                context = browser.contexts[0]
                page = context.new_page()
                try:
                    gooindex_login(page)
                    page.goto(GOOINDEX_BULK_URL, timeout=60000, wait_until="domcontentloaded")
                    page.wait_for_selector("#urlsTextarea", timeout=20000)
                    if title:
                        page.fill("#title", title[:160])
                    page.fill("#urlsTextarea", "\n".join(links))
                    page.wait_for_timeout(500)
                    submit_btn = page.locator("#submitButton")
                    if submit_btn.is_disabled():
                        reason = page.locator("#liveStatusMessage").inner_text()
                        progress({"type": "info", "message": f"Google indexing submit nahi ho saka: {reason}"})
                        return False
                    submit_btn.click()
                    page.wait_for_load_state("networkidle", timeout=30000)
                finally:
                    page.close()
            progress({"type": "info", "message": f"{len(links)} link(s) Google indexing ke liye gooindex.com par submit ho gaye."})
            return True
        except Exception as e:
            last_error = e
            if attempt < attempts:
                progress({
                    "type": "info",
                    "message": f"Google indexing submission mein error aaya (koshish {attempt}/{attempts}), {retry_wait_seconds}s baad dobara koshish ho rahi hai: {e}",
                })
                time.sleep(retry_wait_seconds)

    progress({"type": "info", "message": f"Google indexing submission {attempts} koshishon ke baad bhi fail hui: {last_error}"})
    return False


def read_links_files(out_dir):
    """Every *_links.txt file the job runners write to, deduped, grouped by
    category (filename minus suffix). Used by the Index All Links feature."""
    link_files = sorted(
        p for p in glob.glob(os.path.join(out_dir, "*_links.txt"))
        # published_links.txt excluded too (2026-08-20) - it feeds the
        # separate site:-indexing-check report (generate_indexing_report()
        # in jobs.py) instead, not this general link listing; showing the
        # same post's editor URL and public URL side by side here would
        # just look like confusing near-duplicates.
        if os.path.basename(p) not in ("failed_post_links.txt", "published_links.txt")
    )
    seen = set()
    categorized = []
    for path in link_files:
        category = os.path.basename(path).replace("_links.txt", "").replace("_", " ").title()
        category_links = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                link = line.strip()
                if link and link not in seen:
                    seen.add(link)
                    category_links.append(link)
        if category_links:
            categorized.append((category, category_links))
    return categorized


# ---------------------------------------------------------------------------
# Google Sites scraper - generic block extraction
#
# A published Google Sites page can't be scoped to one reliable "main
# content" container the way a normal blog can: [role="main"] there turns
# out to only wrap the page's own <h1> title (Google's own accessibility
# tree, not the visual content), and the real content sections sit as
# siblings elsewhere in the DOM, sometimes duplicated across tab/accordion
# panels that share the same layout position. Rather than chase an exact
# selector that could silently break on the next post's slightly different
# layout, this scrapes the WHOLE rendered document and excludes only
# clearly-identifiable site chrome (nav/header/footer roles, the known
# toolbar/footer aria-labels Google Sites always uses) - erring toward
# capturing a little too much real content rather than silently dropping
# some, since a dropped block here means a rebuilt post permanently missing
# that piece with no visible error.
# ---------------------------------------------------------------------------

CHROME_ARIA_LABELS = {
    "back to site", "search", "clear search", "site actions", "report abuse",
    "copy heading link", "skip to main content", "skip to navigation",
    "open search", "close", "menu",
}
# "your page title" - confirmed live (2026-08-20): a source site that
# never set an actual page title still renders that literal Sites
# placeholder text as a real <h1> on the PUBLISHED page, and the scraper
# was happily using it verbatim as "the title" instead of falling through
# to the fallback/promotion logic like a genuinely titleless page should.
# "embedded files" - confirmed live (2026-08-20, same test) another
# Sites-injected heading (a hidden accessibility landmark for an embedded-
# files section every Google Site has, whether or not the page actually
# uses one) that isn't real page content either.
CHROME_TEXT = {"google sites", "report abuse", "page updated", "your page title", "embedded files"}

CTA_HREF_PATTERN = re.compile(r"^tel:|wa\.me|whatsapp", re.IGNORECASE)
CTA_TEXT_PATTERN = re.compile(
    r"\b(call|whatsapp|contact\s*us|book\s*now|call\s*now|message\s*us|get\s*directions|visit\s*us)\b",
    re.IGNORECASE,
)

EXTRACT_JS = r"""
() => {
    const CHROME_ARIA = new Set(%s);
    const CHROME_TEXT = new Set(%s);

    function isChrome(el) {
        const role = el.getAttribute && el.getAttribute('role');
        // role="banner" and <header> deliberately NOT treated as chrome -
        // confirmed live (2026-08-20, Hamdan: title kept falling back to
        // the generic default no matter what) this was the actual root
        // cause: a source site's own hero/banner SECTION (its real
        // title/content, exactly the thing this tool is trying to
        // scrape) is the semantically-correct place to use role="banner"
        // or <header> - it's the standard ARIA landmark for a page's own
        // masthead, not necessarily site-wide navigation chrome. The
        // treeWalker skipped everything inside it before ever reaching
        // the heading/paragraph/span classification below, so no
        // fallback-fixing logic there could ever see it. Site-WIDE chrome
        // (Google's own top nav, footer boilerplate) is still caught by
        // role="navigation"/"contentinfo" and the CHROME_ARIA/CHROME_TEXT
        // sets below, which target known Google Sites chrome strings
        // specifically.
        if (role === 'navigation' || role === 'contentinfo') return true;
        const aria = ((el.getAttribute && el.getAttribute('aria-label')) || '').trim().toLowerCase();
        if (CHROME_ARIA.has(aria)) return true;
        if (el.closest && el.closest('nav, footer')) return true;
        return false;
    }

    const results = [];
    const seenImg = new Set();
    const seenText = new Set();
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT);
    let node = walker.currentNode;
    while (node) {
        const tag = node.tagName.toLowerCase();
        if (!isChrome(node)) {
            if (['h1', 'h2', 'h3', 'h4', 'h5', 'h6'].includes(tag)) {
                // h4/h5/h6 added (2026-08-20) - confirmed live these were
                // completely invisible to this scraper before: not
                // matched here (only h1-h3 were), and not caught by the
                // p/span branches below either since the tag itself is
                // neither - a source page using h4-h6 for its title had
                // NOTHING recognize it as a heading OR fall back to
                // treating it as title-candidate text, guaranteeing both
                // the fallback-title bug and the leaked-into-body bug at
                // once, unconditionally, for that source.
                const text = node.textContent.trim();
                // Dedup key is the raw text, NOT type-prefixed ('h:'/'p:'/
                // 's:' as it was before) - confirmed live (2026-08-20,
                // Hamdan: banner title showing up duplicated in the body,
                // source page inspected and confirmed the title is a
                // <span>) Google Sites can render the SAME text twice as
                // DIFFERENT element types (a real visible one plus a
                // hidden accessibility-helper duplicate, the same pattern
                // already seen with "Embedded Files"). Type-prefixed keys
                // never deduped a <span> copy against a <p> copy of the
                // identical text, so the title (excluded from body via
                // ONE of those entries) still leaked back in via the
                // OTHER, un-deduped one.
                if (text && !CHROME_TEXT.has(text.toLowerCase())) {
                    if (!seenText.has(text)) {
                        seenText.add(text);
                        results.push({type: 'heading', tag, text, top: Math.round(node.getBoundingClientRect().top + window.scrollY)});
                    }
                }
            } else if (tag === 'img') {
                const src = node.src;
                const r = node.getBoundingClientRect();
                if (src && r.width > 40 && r.height > 40 && !seenImg.has(src)) {
                    seenImg.add(src);
                    results.push({type: 'image', src, top: Math.round(r.top + window.scrollY)});
                }
            } else if (tag === 'p') {
                const text = node.innerText.trim();
                if (text && !node.querySelector('h1,h2,h3,img,p,a')) {
                    if (!seenText.has(text)) {
                        seenText.add(text);
                        results.push({type: 'paragraph', text, top: Math.round(node.getBoundingClientRect().top + window.scrollY)});
                    }
                }
            } else if (tag === 'span') {
                // Rescue-only: some source sites style their title as a
                // plain <span> with no semantic heading tag at all
                // (confirmed live 2026-08-20, Hamdan) - the treeWalker
                // would otherwise skip it completely (unlike <p>, no
                // branch below ever looked at spans). Tagged as its own
                // 'span_text' type, deliberately NOT 'paragraph', so
                // _group_into_blocks only ever considers it as a
                // best-guess title candidate and never lets it leak into
                // ordinary body content - span is used far too broadly
                // for incidental inline wrapping (icons, badges, link
                // fragments) to trust as real paragraph text.
                const text = node.textContent.trim();
                if (text && !node.querySelector('h1,h2,h3,img,p,a,span')
                        && !(node.closest && node.closest('p, a, button, [role="button"]'))
                        && !CHROME_TEXT.has(text.toLowerCase())) {
                    if (!seenText.has(text)) {
                        seenText.add(text);
                        results.push({type: 'span_text', text, top: Math.round(node.getBoundingClientRect().top + window.scrollY)});
                    }
                }
            } else if (tag === 'a' && node.href) {
                const text = node.textContent.trim();
                if (text && text.length < 80 && !CHROME_TEXT.has(text.toLowerCase())) {
                    results.push({type: 'link', text, href: node.href, top: Math.round(node.getBoundingClientRect().top + window.scrollY)});
                }
            } else if (node.getAttribute && node.getAttribute('role') === 'button') {
                const text = node.textContent.trim();
                const aria = (node.getAttribute('aria-label') || '').trim();
                const label = text || aria;
                if (label && !CHROME_ARIA.has(label.toLowerCase()) && !CHROME_TEXT.has(label.toLowerCase())
                        && !node.querySelector('h1,h2,h3,img,p,a,[role="button"]')) {
                    results.push({type: 'button_candidate', text: label, top: Math.round(node.getBoundingClientRect().top + window.scrollY)});
                }
            }
        }
        node = walker.nextNode();
    }
    results.sort((a, b) => a.top - b.top);
    return results;
}
""" % (
    "[" + ",".join(repr(x) for x in CHROME_ARIA_LABELS) + "]",
    "[" + ",".join(repr(x) for x in CHROME_TEXT) + "]",
)


def _scroll_to_load_lazy_content(page, max_steps=40):
    """Google Sites lazy-mounts sections as they scroll into view - walk down
    in steps so everything is actually in the DOM before extraction. Not
    scrolling back to the top afterward is deliberate: if a section
    unmounts again once scrolled past, doing so would lose it right before
    we read it."""
    prev_height = 0
    for _ in range(max_steps):
        height = page.evaluate("document.body.scrollHeight")
        page.mouse.wheel(0, 900)
        page.wait_for_timeout(200)
        if height == prev_height:
            break
        prev_height = height


def _resolve_button_href(page, button_text, timeout=4000):
    """A Google Sites 'Button' block often has no real href in the rendered
    HTML (its destination is wired up via a JS click handler instead) - the
    only reliable way to recover the real URL is to actually click it and
    see where the browser goes. Best-effort: any failure here just means
    this one button is skipped, never raised."""
    try:
        loc = page.get_by_text(button_text, exact=True).first
        with page.context.expect_page(timeout=timeout) as new_page_info:
            loc.click(timeout=timeout)
        new_page = new_page_info.value
        new_page.wait_for_load_state("domcontentloaded", timeout=timeout)
        url = new_page.url
        new_page.close()
        return url
    except Exception:
        try:
            with page.expect_navigation(timeout=timeout):
                page.get_by_text(button_text, exact=True).first.click(timeout=timeout)
            url = page.url
            page.go_back(timeout=timeout)
            return url
        except Exception:
            return None


def _group_into_blocks(entries):
    """Turns the flat, top-sorted entry list into an ordered list of blocks:
    {"type": "banner", "title", "image"} once at the top (first heading +
    first image found near it), then a run of {"type": "text", "content"}
    / {"type": "image_grid", "images": [...]} / {"type": "button", "label",
    "href"} blocks in document order. Adjacent same-type entries (several
    images in a row, several paragraphs in a row) are merged into one
    block so a 2-image or 5-image row is represented faithfully instead of
    forced into a fixed count."""
    blocks = []
    title = None
    title_para_idx = None
    banner_image = None
    i = 0
    n = len(entries)

    # First heading found anywhere near the top is the page/post title.
    for e in entries:
        if e["type"] == "heading":
            title = e["text"]
            break

    if title is None:
        # Some source sites style their title with no semantic h1/h2/h3 tag
        # at all - plain bold text in a <p>, or (confirmed live 2026-08-20,
        # Hamdan) a bare <span>. EXTRACT_JS then has nothing to classify as
        # type "heading", so title stays None here (wrongly triggering the
        # fallback) while that same text is captured as an ordinary
        # "paragraph"/"span_text" entry (nothing downstream recognizes it
        # as "the title" to exclude it, so it also leaks into body text).
        # Promoting the very FIRST paragraph-or-span entry as a best-guess
        # title fixes both at once: a real title is used instead of the
        # generic fallback, and it's excluded from the body loop below via
        # title_para_idx. No length cap on this - confirmed live
        # (2026-08-20) an earlier <=14-word guard here was ITSELF the bug:
        # a real title longer than that still fell through to the
        # fallback (and still leaked into the body, since nothing else
        # ever recognized it as the title either). Any real business title
        # is a better site name than the generic fallback, however long.
        for idx, e in enumerate(entries):
            if e["type"] in ("paragraph", "span_text"):
                text = e["text"].strip()
                if text:
                    title = text
                    title_para_idx = idx
                break
    # First image at/after the title's position becomes the banner image;
    # it's excluded from the body content stream below so it isn't also
    # inserted a second time as part of an image_grid block.
    banner_idx = None
    for idx, e in enumerate(entries):
        if e["type"] == "image":
            banner_image = e["src"]
            banner_idx = idx
            break
    blocks.append({"type": "banner", "title": title, "image": banner_image})

    used_heading = False
    text_buffer = []
    image_buffer = []

    def flush_text():
        if text_buffer:
            blocks.append({"type": "text", "content": "\n\n".join(text_buffer)})
            text_buffer.clear()

    def flush_images():
        if image_buffer:
            blocks.append({"type": "image_grid", "images": list(image_buffer)})
            image_buffer.clear()

    for idx, e in enumerate(entries):
        if idx == banner_idx or idx == title_para_idx:
            continue
        if e["type"] == "heading":
            if not used_heading and e["text"] == title:
                # This is the same heading already used as the banner
                # title - skip it here so it isn't duplicated as a "###"
                # line at the very start of the body text too.
                used_heading = True
                continue
            flush_images()
            level = "##" if e["tag"] == "h2" else "###"
            text_buffer.append(f"{level} {e['text']}")
        elif e["type"] == "paragraph":
            flush_images()
            text_buffer.append(e["text"])
        elif e["type"] == "image":
            flush_text()
            image_buffer.append(e["src"])
        elif e["type"] in ("link", "button_candidate"):
            flush_text()
            flush_images()
            href = e.get("href")
            text = e["text"]
            is_cta = bool(href and CTA_HREF_PATTERN.search(href)) or bool(CTA_TEXT_PATTERN.search(text))
            if e["type"] == "button_candidate" or is_cta:
                blocks.append({"type": "button", "label": text, "href": href, "_needs_href": href is None})

    flush_text()
    flush_images()
    return blocks


AUTH_WALL_MARKERS = (
    "use your google account", "sign in", "choose an account", "forgot email",
    # A completely different failure mode seen live 2026-08-19 on the
    # SAME source link, on a different attempt - the page loaded a
    # generic server error page instead of the real content (an
    # in-page resource 404, not a Sites-level failure - page.goto()
    # itself succeeded so scrape_google_site never raised for it).
    "404", "that's an error", "requested url was not found", "that's all we know",
)


def _looks_broken(title, blocks):
    """True if a scrape result looks like it hit a Google sign-in/consent
    interstitial instead of the real page (seen live 2026-08-19 from a
    session-less scrape: title "Sign in", body text "Use your Google
    Account"), an unrelated server error page ("404 - that's an error"),
    or came back suspiciously empty (banner only, nothing else) - either
    way this isn't real page content and shouldn't be built into a post,
    let alone published."""
    if not blocks or len(blocks) <= 1:
        return True
    text_sample = " ".join((b.get("content") or "") for b in blocks if b.get("type") == "text").strip().lower()
    combined = f"{(title or '').strip().lower()} {text_sample}"
    return any(marker in combined for marker in AUTH_WALL_MARKERS)


def scrape_google_site(url, resolve_button_links=True, timeout=45000, cdp_url="http://localhost:9222", attempts=3):
    """Renders a published Google Sites page and returns:
    {"title": str, "blocks": [ ... ordered content blocks ... ]}

    Block shapes: {"type":"banner","title","image"} (always first, image
    may be None), {"type":"text","content"}, {"type":"image_grid","images":
    [urls]}, {"type":"button","label","href"} (href may be None if it
    couldn't be resolved even after the click fallback - callers should
    treat that button as unusable rather than inventing a link).

    Never raises for "the page just has an unusual layout" - only for an
    actual failure to load the page at all, or a broken/auth-wall result
    that persisted across every retry (see _looks_broken).

    Connects to the SAME already-logged-in real Chrome session (via CDP,
    launch_real_chrome.bat) that the rest of this project's build pipeline
    uses, rather than a fresh session-less incognito browser - confirmed
    live (2026-08-19, Hamdan: "sahi se scrape kare, fail na ho") that a
    session-less scrape occasionally hit a Google sign-in/consent
    interstitial instead of the actual site content; a real logged-in
    session doesn't hit that. Retries up to `attempts` times (a fresh
    page/reload each time) if the result still looks broken."""
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0]
        last_result = None
        last_error = None
        for attempt in range(1, attempts + 1):
            page = context.new_page()
            try:
                try:
                    page.goto(url, wait_until="networkidle", timeout=timeout)
                except PlaywrightTimeoutError:
                    page.goto(url, timeout=timeout)
                page.wait_for_timeout(1500)
                _scroll_to_load_lazy_content(page)

                entries = page.evaluate(EXTRACT_JS)
                blocks = _group_into_blocks(entries)

                if resolve_button_links:
                    for block in blocks:
                        if block.get("type") == "button" and block.get("_needs_href"):
                            block["href"] = _resolve_button_href(page, block["label"])
                        block.pop("_needs_href", None)

                title = blocks[0]["title"] if blocks and blocks[0]["type"] == "banner" else None
                result = {"title": title, "blocks": blocks}

                if not _looks_broken(title, blocks):
                    return result
                last_result = result
                last_error = None
            except Exception as e:
                # Confirmed live (2026-08-20, Hamdan: "kabhi kabhi post
                # fail kar deta hai, retry method add karo") a raw network
                # failure (net::ERR_NAME_NOT_RESOLVED - a transient DNS
                # blip, not necessarily a bad URL) was propagating straight
                # out of page.goto() past the whole retry loop instantly -
                # only a plain PlaywrightTimeoutError on the FIRST goto
                # attempt was ever caught before this. Any exception here
                # now just counts as one failed attempt like a broken-page
                # result does, so a transient blip gets the same retries
                # everything else already got.
                last_result = None
                last_error = e
            finally:
                page.close()
            if attempt < attempts:
                time.sleep(2)

        if last_error and not last_result:
            raise RuntimeError(
                f"Source link scrape {attempts} attempts ke baad bhi fail hui (network/page error): {last_error}"
            )
        raise RuntimeError(
            "Source link scrape sign-in/khaali page jaisi lagi, "
            f"{attempts} attempts ke baad bhi - link check karein ya Chrome mein Google login confirm karein."
        )


# ---------------------------------------------------------------------------
# Block rewriting - city localization (Post-to-Post mode) and deterministic
# find/replace (Find & Replace mode) both work over the same generic block
# list scrape_google_site() returns, so one source template feeds either.
# ---------------------------------------------------------------------------

def identify_old_city(title, extra_text=""):
    """Best-effort: asks Grok which city the SOURCE post's own title/text is
    about, so it can be swapped for the new target city. A refusal or an
    off-format answer must never silently become "the city" for every
    block - call_grok_short_answer already validates the answer looks like
    a short, plain city name before returning it. Returns None (not raised)
    on failure since callers treat "couldn't identify" as "fall back to an
    AI rewrite of this block" rather than aborting the whole post."""
    extra_block = f"\n\nOther text from the same page:\n{extra_text[:800]}" if extra_text else ""
    prompt = (
        "Identify the city name mentioned in this business page. If the Title below itself "
        "contains a city name, reply with EXACTLY how it's spelled and capitalized there. "
        "Reply with just the city name by itself, nothing else - no punctuation, no notes.\n\n"
        f"Title: {title}{extra_block}"
    )
    try:
        return call_grok_short_answer(prompt)
    except RuntimeError:
        return None


def localize_text(text, old_city, new_city):
    """Deterministic, word-preserving city swap - tried before ever handing
    a block to Grok, since a literal substring swap can never lose or
    reword content the way an AI rewrite occasionally does."""
    if not text or not old_city:
        return text, False
    pattern = re.compile(re.escape(old_city.strip()), re.IGNORECASE)
    if pattern.search(text):
        return pattern.sub(new_city, text), True
    return text, False


def ai_identify_title_and_headings(title_candidate, body_paragraphs):
    """Hamdan, 2026-08-20: after multiple rounds of DOM-tag heuristics
    (h1-h6, <span>, <p>, role="banner" exclusions, dedup, placeholder-text
    filters...) still missing real-world sources that mark their title/
    headings up some other way, his own fix was blunter and more robust -
    "muja chahiye automation hi hai bas isa pata ho kaha banner title hai
    kisko heading banana hai chahe grok api sa kar lo" (I just need it to
    KNOW where the banner title is and what should become a heading -
    Grok can do that part). Asking Grok to read the plain scraped TEXT and
    judge semantically which line is the title and which read like
    section headings sidesteps DOM markup entirely - it doesn't matter
    what tag a source used, only what the text itself looks like.

    title_candidate: whatever DOM-based scraping already thinks the title
    is (may be None or wrong) - included as a candidate, not blindly
    trusted, since Grok reading the surrounding text can override it.
    body_paragraphs: ordered list of body paragraph strings (already
    noise/CTA-filtered).

    Returns (title, title_para_index, heading_indices, ok):
    - title_para_index is the index INTO body_paragraphs the title was
      pulled from, or None if the title came from title_candidate (or no
      title was found) - callers MUST exclude this index from the body,
      the same way a DOM-detected title already gets excluded, or it gets
      typed into the banner AND the body verbatim (confirmed live
      2026-08-20 - promoting a body line to title without also excluding
      it from body_paragraphs is exactly what caused that duplicate).
    - heading_indices is a set of (other) indices into body_paragraphs.
    - ok is False on any failure (no API key, network error, bad/
      unparseable response) - callers should fall back to their existing
      non-AI heuristic when ok is False rather than trusting an empty
      heading_indices as "AI found zero headings", since those mean
      different things. This is a best-effort upgrade, never a hard
      dependency."""
    if not grok_configured():
        return title_candidate, None, set(), False
    lines = ([f"[DOM-DETECTED TITLE] {title_candidate}"] if title_candidate else []) + list(body_paragraphs)
    if not lines:
        return title_candidate, None, set(), False
    offset = 1 if title_candidate else 0
    numbered = "\n".join(f"{i}: {t}" for i, t in enumerate(lines))
    prompt = (
        "Neeche ek business/service website se scrape kiya gaya raw text hai, "
        "har line ke saamne uska index number hai:\n\n" + numbered + "\n\n"
        "Tumhara kaam:\n"
        "1. In sab lines mein se EK best line chuno jo is page ka asal TITLE/business "
        "name/tagline lagti ho - chhoti honi chahiye (ek business ka naam/pitch jaisa), "
        "poora sentence ya paragraph NAHI.\n"
        "2. Baaki lines mein se jo bhi ek SECTION HEADING jaisi lagti hain (chhota topic "
        "naam, jaise 'Our Services' ya 'Why Choose Us', ek poora sentence NAHI, kisi "
        "cheez ka description nahi) unke index number batao. Normal body sentences ko "
        "heading mat banao chahe woh chhoti hi kyun na hon - is mein closing/summary "
        "lines bhi shamil hain (jaise 'Come visit us today' ya 'Contact us to learn "
        "more'), yeh bhi headings NAHI hain chahe chhote hi kyun na hon.\n\n"
        "SIRF is JSON format mein jawab do, koi extra text ya explanation nahi:\n"
        '{"title_index": <number or null>, "heading_indices": [<numbers>]}'
    )
    try:
        raw = call_grok(prompt, temperature=0.1, max_tokens=500, json_mode=True, timeout=30)
        data = json.loads(raw)
        title_idx = data.get("title_index")
        title = title_candidate
        title_para_index = None
        if isinstance(title_idx, int) and 0 <= title_idx < len(lines):
            title = lines[title_idx]
            if title.startswith("[DOM-DETECTED TITLE] "):
                title = title[len("[DOM-DETECTED TITLE] "):]
            elif title_idx >= offset:
                title_para_index = title_idx - offset
        heading_indices = {
            i - offset for i in (data.get("heading_indices") or [])
            if isinstance(i, int) and offset <= i < len(lines) and i != title_idx
        }
        return title, title_para_index, heading_indices, True
    except Exception as e:
        print(f"   ai_identify_title_and_headings failed (falling back to DOM heuristic): {e}")
        return title_candidate, None, set(), False


def build_rewrite_prompt(client_prompt, content, city):
    return (
        f"{(client_prompt or '').strip()}\n\n"
        f"Target city: {city}\n\n"
        "Original content:\n"
        f"{content}\n\n"
        "Instructions:\n"
        "- Keep the business name, tone, and writing style exactly the same unless the instructions above say otherwise.\n"
        f"- Replace only city-specific references with {city}. Do not invent fake addresses or landmarks for {city} that weren't in the original.\n"
        "- Keep ALL of the original content, information, and paragraphs, at the original length and level of detail - do not shorten or summarize.\n"
        "- If a line in the original content starts with \"## \" or \"### \", it's a real subheading - keep it as its own line starting with that exact same marker in your rewritten version, don't drop it or merge it into a paragraph.\n"
        "- Give me a copy-paste ready version of just the body paragraphs - no title line, no extra commentary, no notes, no markdown code fences."
    )


def regenerate_text_for_city(client_prompt, content, city):
    prompt = build_rewrite_prompt(client_prompt, content, city)
    source_words = len(content.split())
    max_tokens = min(4096, max(1000, round(source_words * 1.5) + 300))
    return call_grok_validated(
        prompt, min_words=round(source_words * 0.6), reference_words=source_words,
        temperature=1.0, max_tokens=max_tokens,
    )


def localize_blocks_for_city(blocks, client_prompt, new_city, old_city=None):
    """Returns a NEW block list with every text/banner-title/button-label
    localized for new_city - image_grid blocks pass through unchanged
    (an image doesn't need city-swapping), and a button whose label has no
    city text in it at all is left untouched rather than forced through an
    AI rewrite it doesn't need."""
    if old_city is None:
        title = next((b.get("title") for b in blocks if b.get("type") == "banner"), None)
        sample_text = "\n".join(b.get("content", "") for b in blocks if b.get("type") == "text")[:600]
        old_city = identify_old_city(title or "", sample_text)

    out = []
    for block in blocks:
        b = dict(block)
        if b["type"] == "banner" and b.get("title"):
            new_title, swapped = localize_text(b["title"], old_city, new_city)
            b["title"] = new_title if swapped else b["title"]
        elif b["type"] == "text" and b.get("content"):
            new_content, swapped = localize_text(b["content"], old_city, new_city)
            if not swapped:
                try:
                    new_content = regenerate_text_for_city(client_prompt, b["content"], new_city)
                except RuntimeError:
                    new_content = b["content"]
            b["content"] = new_content
        elif b["type"] == "image_text":
            if b.get("content"):
                new_content, swapped = localize_text(b["content"], old_city, new_city)
                if not swapped:
                    try:
                        new_content = regenerate_text_for_city(client_prompt, b["content"], new_city)
                    except RuntimeError:
                        new_content = b["content"]
                b["content"] = new_content
            if b.get("caption"):
                new_caption, swapped = localize_text(b["caption"], old_city, new_city)
                if not swapped:
                    try:
                        new_caption = regenerate_text_for_city(client_prompt, b["caption"], new_city)
                    except RuntimeError:
                        new_caption = b["caption"]
                b["caption"] = new_caption
        elif b["type"] == "button" and b.get("label"):
            new_label, _ = localize_text(b["label"], old_city, new_city)
            b["label"] = new_label
        out.append(b)
    return out


def apply_fields_to_blocks(blocks, fields):
    """Deterministic find/replace across every text/banner-title/button-label
    block - fields: [{"search": "...", "value": "..."}]. Used by Find &
    Replace mode. A field whose search text isn't present in a given block
    is simply a no-op for that block, never an error."""
    out = []
    for block in blocks:
        b = dict(block)
        if b["type"] == "banner" and b.get("title"):
            for f in fields:
                b["title"] = replace_if_given(b["title"], f.get("search"), f.get("value"))
        elif b["type"] == "text" and b.get("content"):
            for f in fields:
                b["content"] = replace_if_given(b["content"], f.get("search"), f.get("value"))
        elif b["type"] == "image_text":
            for f in fields:
                if b.get("content"):
                    b["content"] = replace_if_given(b["content"], f.get("search"), f.get("value"))
                if b.get("caption"):
                    b["caption"] = replace_if_given(b["caption"], f.get("search"), f.get("value"))
        elif b["type"] == "button" and b.get("label"):
            for f in fields:
                b["label"] = replace_if_given(b["label"], f.get("search"), f.get("value"))
        out.append(b)
    return out


# ---------------------------------------------------------------------------
# Call/WhatsApp CTA buttons - kept as an explicit, guaranteed option in
# every mode rather than relying only on whatever buttons scrape_google_site
# happened to find on the source page (a source post might have none, or
# ones pointing at the wrong number) - given a number, these are always
# appended so every generated site reliably gets a real Call/WhatsApp CTA.
# ---------------------------------------------------------------------------

def build_cta_blocks(call_number=None, whatsapp_number=None):
    blocks = []
    call_number = (call_number or "").strip()
    whatsapp_number = (whatsapp_number or "").strip()
    if call_number:
        blocks.append({"type": "button", "label": "Call Us", "href": f"tel:{call_number}"})
    if whatsapp_number:
        blocks.append({"type": "button", "label": "WhatsApp Us", "href": f"https://wa.me/{whatsapp_number}"})
    return blocks


# ---------------------------------------------------------------------------
# AI Generated mode - no source link, Grok writes the post from a topic.
# ---------------------------------------------------------------------------

def generate_post_content(topic, target_words=600, avoid_titles=None):
    avoid_block = ""
    if avoid_titles:
        avoid_block = (
            "This topic has already been covered by these previous posts - write a "
            "different title and angle this time, don't repeat them:\n"
            + "\n".join(f"- {t}" for t in avoid_titles) + "\n\n"
        )
    prompt = (
        f"{avoid_block}Write a local-business style web page (~{target_words} words) about: {topic}\n\n"
        "Reply with ONLY a JSON object with keys:\n"
        "- \"title\": a short, engaging page title\n"
        "- \"content\": the body text, plain paragraphs separated by blank lines. If a genuine "
        "subheading would help readability, put it on its own line starting with \"## \" or \"### \".\n"
        "- \"city\": if the topic names or clearly implies one specific city/location, that city's "
        "name by itself (e.g. \"Lahore\"), otherwise null."
    )
    data = json.loads(call_grok(prompt, temperature=1.0, json_mode=True, timeout=90))
    title = (data.get("title") or topic).strip()
    content = (data.get("content") or "").strip()
    city = (data.get("city") or "").strip() or None
    if not content or looks_like_ai_refusal(content):
        raise RuntimeError(
            "Grok se is topic ke liye content generate nahi hua (refuse kar diya ya khali jawab diya) - "
            "topic clear/specific karke dobara try karein."
        )
    return title, content, city
