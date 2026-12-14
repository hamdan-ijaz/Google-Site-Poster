"""
Generic Google Sites page builder - drives the real, already-logged-in
Chrome (via launch_real_chrome.bat + CDP on localhost:9222, same as
google_site_poster.py) to build one new Google Site from an ORDERED BLOCK
LIST instead of a fixed banner/3-image/content/call/whatsapp/map shape.

Why blocks instead of a fixed shape: this now also has to rebuild posts
scraped from an arbitrary source Google Site (core.scrape_google_site),
and there's no way to know in advance how many images or buttons that
source post has - a post with 2 images or 5 images must not break just
because the original google_site_poster.py flow only ever handled exactly
3. Every block type is inserted in a loop and every insert is wrapped the
same non-fatal way the original script already used throughout: a failed
block is skipped (logged via progress) rather than aborting the whole run.

Block shapes (matches core.scrape_google_site's output):
    {"type": "banner", "title": str|None, "image": url|local path|None}
    {"type": "text", "content": str}
    {"type": "image_grid", "images": [url|local path, ...]}
    {"type": "button", "label": str, "href": str}

Confirmed-working selectors (from the 2026-08-12 successful end-to-end
run): site name input, page title, snackbar dismiss, header image upload,
"Add layout: Three images", Button insert dialog, Map insert + widen.
Selectors marked UNVERIFIED below follow the same aria-label convention
Google already uses for the confirmed ones, but have not been exercised
against a live editor session yet - first real run should confirm/fix them.
"""

import os
import re
import uuid
import urllib.request
from playwright.sync_api import sync_playwright

SCRATCH = r"E:\google-sites-tool\output"
os.makedirs(SCRATCH, exist_ok=True)

# Emoji/ZWJ ranges only - Devanagari (Hindi) and other plain-language text
# never matches this, so it always takes the fast path below.
_EMOJI_RE = re.compile(
    "[\U0001F1E6-\U0001FAFF\u2600-\u27BF\u200D\uFE0F]"
)


def _type_fast(page, text):
    """insert_text() is a single CDP call (near-instant even for long Hindi
    paragraphs) vs type()'s one keydown/keyup/input round-trip PER
    CHARACTER, which is what made Hindi content visibly crawl in on-screen
    (Hamdan, 2026-08-20).

    Splits the text on emoji/ZWJ characters instead of switching the WHOLE
    block to type() the moment any single emoji shows up in it - confirmed
    live (2026-08-20) that a long Hindi paragraph with just ONE inline
    emoji (e.g. a "☛" pointer) was crawling in entirely because the
    earlier version tested the whole block and fell back to slow type()
    for all of it. Now only the emoji character(s) themselves pay that
    cost; everything around them still goes through insert_text().

    insert_text() is never used ON the emoji itself - confirmed live
    (2026-08-19) it silently drops the ENTIRE paragraph when it hits a
    compound/ZWJ emoji, not just the emoji character. type() with a small
    per-key delay is used there instead, plus a short pause after - a
    delay=0 type() call was still dropping single emoji occasionally
    (Hamdan, 2026-08-20, the same "☛" going missing), which points at the
    editor's own JS not having caught up between keystrokes.

    A single insert_text() call for a LONG remainder (2026-08-24, a
    5-heading/11-paragraph AI Generated post: several paragraphs came out
    duplicated 2-4x and every heading's Bold toggle silently no-op'd) is
    chunked at word boundaries with a short pause between chunks - same
    principle as _type_plain_chunked for the reliable path, just still
    using insert_text() per chunk instead of type() so long non-Hindi
    paragraphs don't lose the speed this function exists for."""
    pos = 0
    for m in _EMOJI_RE.finditer(text):
        if m.start() > pos:
            _insert_text_chunked(page, text[pos:m.start()])
        page.keyboard.type(m.group(), delay=30)
        page.wait_for_timeout(50)
        pos = m.end()
    if pos < len(text):
        _insert_text_chunked(page, text[pos:])


def _insert_text_chunked(page, text, chunk_size=180):
    pos = 0
    n = len(text)
    while pos < n:
        end = min(pos + chunk_size, n)
        if end < n:
            space = text.rfind(" ", pos, end)
            if space > pos:
                end = space
        page.keyboard.insert_text(text[pos:end])
        pos = end
        if pos < n:
            page.wait_for_timeout(80)
            pos += 1 if text[pos:pos + 1] == " " else 0


def _type_plain_chunked(page, text, chunk_size=180):
    """page.keyboard.type() for a long uninterrupted string (AI Generated
    posts, 2026-08-24: a ~470-char intro paragraph got cut mid-word -
    "...cultu" - with the rest landing glued onto the END of the NEXT
    paragraph instead). Every other long-typing spot in this file already
    breaks work into pieces with a settle pause between them (that's the
    whole point of _type_paragraph's reliable-start/fast-rest split) -
    idx==0 of type_content_with_headings was the one place still handing
    a single huge type() call to the editor in one shot, with the next
    paragraph's Enter/Enter firing the instant Playwright's dispatch
    returns, whether or not Sites' own JS had actually caught up
    processing it yet. Chunking at a SPACE boundary (never mid-word, never
    mid-emoji-sequence) with a short pause between chunks gives that JS
    somewhere to catch its breath, same as everywhere else in this file."""
    pos = 0
    n = len(text)
    while pos < n:
        end = min(pos + chunk_size, n)
        if end < n:
            space = text.rfind(" ", pos, end)
            if space > pos:
                end = space
        page.keyboard.type(text[pos:end])
        pos = end
        if pos < n:
            page.wait_for_timeout(80)
            pos += 1 if text[pos:pos + 1] == " " else 0


def _type_reliable(page, text):
    """Same emoji-safe delay treatment as _type_fast(), but NEVER uses
    insert_text() even for the non-emoji parts - for the specific spots
    (page title, a block's first paragraph, a heading's retype-over-
    selection) where insert_text() was confirmed live (2026-08-20) to
    silently no-op right after the target was just created/focused. Still
    can't use a bare page.keyboard.type(text) there though - confirmed
    live the same day that a lone emoji (Hamdan's "☛" pointer) could still
    get dropped by type() with no delay between keystrokes."""
    pos = 0
    for m in _EMOJI_RE.finditer(text):
        if m.start() > pos:
            _type_plain_chunked(page, text[pos:m.start()])
        page.keyboard.type(m.group(), delay=30)
        page.wait_for_timeout(50)
        pos = m.end()
    if pos < len(text):
        _type_plain_chunked(page, text[pos:])


def _type_paragraph(page, text):
    """Types a full paragraph reliably at the START (~20 chars via
    _type_reliable), then fast (_type_fast/insert_text) for the rest -
    confirmed live (2026-08-20) that even an ORDINARY paragraph-to-
    paragraph transition (just Enter, Enter into a fresh empty line, no
    Bold toggle or new box involved) hits the exact same insert_text()
    unreliability already seen elsewhere: in a live multi-paragraph test,
    2 of 3 body paragraphs after a heading were silently dropped
    entirely, with no error anywhere, because each one went straight to
    the fast path right after its Enter-Enter transition. A few real
    keystrokes first re-establish stable focus/state before the fast
    bulk-insert path takes over, so a long paragraph still types quickly
    overall - only its first few words pay the slower per-key cost."""
    if len(text) <= 20:
        _type_reliable(page, text)
        return
    split_at = text.rfind(" ", 0, 25)
    if split_at <= 0:
        split_at = min(20, len(text))
    _type_reliable(page, text[:split_at])
    # Wait between the two calls, not zero - confirmed live (2026-08-20)
    # calling _type_fast() (insert_text) IMMEDIATELY after _type_reliable()
    # (type()) finishes dropped the ENTIRE rest of the paragraph for every
    # single paragraph in a live test, even with no Enter/Bold toggle in
    # between - the editor's own JS was apparently still processing the
    # just-typed keystrokes and insert_text() landed in that unsettled
    # window. This matches the pattern already seen everywhere else in
    # this file: insert_text() needs a moment of quiet after any prior
    # keyboard activity, not just after box-creation or a formatting
    # toggle specifically.
    page.wait_for_timeout(200)
    _type_fast(page, text[split_at:])
    # Trailing wait too, not just leading - confirmed live (2026-08-20)
    # the insert_text()'d remainder could land correctly and then get
    # WIPED OUT by whatever keyboard activity happened NEXT (the following
    # paragraph's Enter-Enter transition): only the very LAST paragraph in
    # a block (nothing typed after it) kept its full insert_text()'d text
    # intact, every earlier one lost it. insert_text() apparently needs a
    # moment to actually settle/commit into the document, not just a
    # moment before it starts.
    page.wait_for_timeout(300)


def noop_progress(event):
    pass


def shot(page, name):
    try:
        page.screenshot(path=os.path.join(SCRATCH, name), full_page=False)
    except Exception:
        pass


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


def click_last_visible_text(page, text, exact=True, timeout_each=1500):
    """Same idea as click_visible_text, but for cases with MULTIPLE distinct
    visible matches (not hidden-duplicate noise) - e.g. "Click to edit text"
    matches both Google's own auto-placed placeholder near the top of a
    fresh site AND a just-inserted layout tile's own empty text placeholder
    further down. The just-inserted one is always the last in document
    order, so this picks the last visible match instead of the first."""
    locs = page.get_by_text(text, exact=exact)
    count = locs.count()
    for i in range(count - 1, -1, -1):
        loc = locs.nth(i)
        try:
            if loc.is_visible():
                loc.click(timeout=timeout_each)
                return True
        except Exception:
            continue
    return False


def download_to_local(url_or_path):
    """Blocks carry image references as either a remote URL (scraped from a
    source site) or an already-local path (AI-generated/user-supplied) -
    normalizes to a local file Playwright's file chooser can upload."""
    if not url_or_path:
        return None
    if url_or_path.startswith("http://") or url_or_path.startswith("https://"):
        local_path = os.path.join(SCRATCH, f"dl_{uuid.uuid4().hex[:10]}.jpg")
        req = urllib.request.Request(url_or_path, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(local_path, "wb") as f:
            f.write(resp.read())
        return local_path
    return url_or_path


# ---------------------------------------------------------------------------
# Content-block inserters
# ---------------------------------------------------------------------------

HEADING_STYLE_FOR_PREFIX = {"## ": "Title", "### ": "Title"}


def _toolbar_row_handle(page):
    """The floating rich-text toolbar that appears above selected text has
    no role="toolbar" wrapper (confirmed live 2026-08-19 via DOM walk) -
    its actual container is found by walking up from the Bold button
    (stable aria-label regardless of current state) until a parent with
    >=5 children turns up. Returns a JSHandle to that children array;
    index 0 = style dropdown ("Styles" aria-label), 2 = font-family
    dropdown (no aria-label of its own), 4 = font size ("Font size"
    aria-label), 6 = Bold, 7 = Italic."""
    bold_btn = page.get_by_label("Bold", exact=True).first
    return bold_btn.evaluate_handle(
        """
        (el) => {
            let node = el.parentElement;
            for (let hop = 0; hop < 6 && node; hop++) {
                const kids = Array.from(node.children);
                if (kids.length >= 5) return kids;
                node = node.parentElement;
            }
            return [];
        }
        """
    )


def _click_handle_center(page, handle):
    box = handle.evaluate("(el) => { const r = el.getBoundingClientRect(); return {x: r.left + r.width/2, y: r.top + r.height/2}; }")
    page.mouse.click(box["x"], box["y"])


def _set_font_family_weight(page, weight):
    """Assumes text is currently selected with the floating toolbar open.
    Opens the font-family dropdown (index 2 of the toolbar row - see
    _toolbar_row_handle), opens "Merriweather"'s weight submenu (confirmed
    live 2026-08-19: fonts with a submenu arrow show a weight picker -
    Light/Normal/Medium/Semi Bold/Bold/Extra Bold), and picks `weight`."""
    row = _toolbar_row_handle(page)
    font_dropdown = row.evaluate_handle("(kids) => kids[2]")
    _click_handle_center(page, font_dropdown)
    page.wait_for_timeout(350)
    # Two "Merriweather" matches are visible once open (the toolbar's own
    # current-font label, still showing behind the list, plus the list
    # entry itself) - confirmed live the LAST one is the clickable list
    # entry that expands the weight submenu.
    page.get_by_text("Merriweather", exact=False).last.click(timeout=3000)
    page.wait_for_timeout(350)
    page.get_by_text(weight, exact=True).first.click(timeout=3000)
    page.wait_for_timeout(200)


def _set_font_size(page, size):
    """Assumes text is currently selected with the floating toolbar open.
    index 4 of the toolbar row is the "Font size" field."""
    row = _toolbar_row_handle(page)
    size_field = row.evaluate_handle("(kids) => kids[4]")
    _click_handle_center(page, size_field)
    page.wait_for_timeout(200)
    page.keyboard.press("Control+a")
    page.keyboard.type(str(size))
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)


def _set_text_color(page, color_label):
    """Assumes text is currently selected with the floating toolbar open.
    Opens the Text color dropdown (index 9 of the toolbar row) and picks
    the swatch matching color_label - confirmed live (2026-08-19) the
    grayscale row's swatches have plain aria-labels ("white", "black",
    "dark gray 2", ...), role=menuitem."""
    row = _toolbar_row_handle(page)
    color_btn = row.evaluate_handle("(kids) => kids[9]")
    _click_handle_center(page, color_btn)
    page.wait_for_timeout(350)
    page.get_by_label(color_label, exact=True).first.click(timeout=3000)
    page.wait_for_timeout(200)


def _set_section_style(page, near_y, style_name):
    """Clicks the 'Section colors' icon closest (vertically) to near_y -
    each content section has its own, at the left margin, appearing on
    hover/selection - and picks the given numbered preset (e.g. "Style
    3"). Confirmed live (2026-08-19, Hamdan's own worked example): a
    section's background/contrast preset is set here, separately from any
    per-text formatting in the rich-text toolbar."""
    try:
        candidates = page.locator("[aria-label='Section colors']")
        best, best_dist = None, 1e9
        for i in range(candidates.count()):
            loc = candidates.nth(i)
            box = loc.bounding_box()
            if box:
                dist = abs(box["y"] - near_y)
                if dist < best_dist:
                    best_dist, best = dist, loc
        if best is None:
            return
        best.click(timeout=3000)
        page.wait_for_timeout(500)
        page.get_by_text(style_name, exact=True).first.click(timeout=3000)
        page.wait_for_timeout(300)
    except Exception as e:
        print(f"   section style '{style_name}' failed (non-fatal):", e)


def type_content_with_headings(page, content, near_y=None):
    """Types content into the currently-focused text box, THEN in a
    separate second pass finds each "## "/"### " marked line by its own
    still-literal text and re-styles it, stripping the marker.

    Two passes deliberately, not one: an earlier interleaved version (type
    a line, immediately select-and-restyle it, then type the next line)
    lost several whole heading lines outright in live testing - some
    interaction between the style dropdown's click and the very next
    keystroke landed in the wrong place and silently ate content. Typing
    everything first is the same plain-type call already proven reliable
    (used unchanged everywhere else in this file); a styling failure in
    the second pass then costs only "this one heading keeps its literal
    ## prefix", never lost body text.

    Uses type() (NOT insert_text()) - insert_text() was tried to fix an
    emoji-dropping complaint but made things much worse in live testing
    (2026-08-19): a text block containing a COMPOUND/ZWJ emoji sequence
    (e.g. a checkmark or a person+profession combo emoji) silently lost
    its ENTIRE block via insert_text(), not just the emoji character -
    confirmed by diffing scraped-vs-intended content, 2 of 5 body
    paragraphs vanished completely. type() is the same call already
    proven reliable everywhere else in this file; the original
    single-codepoint-emoji-dropping complaint still needs a real fix, but
    losing whole paragraphs is a worse failure mode than one missing
    emoji, so this reverts to type() until a safer fix is found.

    Re-selects each heading line with a TRIPLE-CLICK, not Home+Shift+End -
    confirmed live (2026-08-19, Hamdan flagged headings coming out
    duplicated): Shift+End only extends the selection to the end of the
    current WRAPPED visual line, not the whole paragraph, so a heading
    long enough to wrap left part of itself unselected - retyping over
    that partial selection then left old + new text both on the page,
    looking like a duplicate. A triple-click selects the whole paragraph
    regardless of how many visual lines it wraps to.

    Full styling per Hamdan's own worked example (2026-08-19, live DOM
    inspection of his manually-styled reference block): a heading gets
    Title style + Merriweather Extra Bold + size 30 + Bold + Italic + the
    containing section's "Style 3" color preset; a body paragraph block
    gets Merriweather Medium + the section's "Style 2" preset (font
    size/bold/italic left at whatever they already were - he didn't ask
    for those on body text). near_y (the block's approximate on-page y
    position when known) is passed through to _set_section_style so it
    finds the right "Section colors" icon among several on a longer page.

    A block counts as a "heading block" only when it's a SINGLE paragraph
    that's heading-prefixed - templates_catalog._map_simple_template()
    already splits headings into their own blocks specifically so this
    styling can differ per block (Hamdan: "heading ka alag textbox hai").

    Paragraph breaks are still made with real Enter keypresses, not a
    literal "\\n\\n" handed to insert_text() in one call - confirmed live
    (2026-08-20) that switching the old all-type() call to insert_text()
    for speed broke heading/paragraph styling downstream: insert_text()'s
    raw newline in the payload doesn't reliably create a real new
    paragraph element the way an actual Enter keydown does, so multiple
    paragraphs could land merged into one block - which then makes the
    exact-text lookups below (get_by_text(stripped, exact=True) etc.)
    fail to match, silently skipping all the styling. Enter is cheap (at
    most a couple of presses per block), so only each paragraph's actual
    characters need the fast insert_text() path.

    Heading Bold is applied INLINE while typing (toggle Ctrl+B on right
    before a heading paragraph's characters, off right after), NOT as a
    second pass that finds-and-reselects already-typed text - confirmed
    live (2026-08-20) that a second-pass approach (triple-click, then
    Home+Shift+End as a "safer" fallback) both catastrophically deleted
    every paragraph AFTER the heading in the same box. Root cause: the
    "Enter, Enter" between paragraphs used here creates a soft line break
    WITHIN one logical paragraph, not a real new block-level paragraph -
    so Home/End (and triple-click) jump to the start/end of the WHOLE
    box's text, not just the current line, and retyping/re-formatting
    that selection wipes everything in it.

    Only the FIRST paragraph, a heading paragraph itself, and the
    paragraph immediately AFTER a heading use the reliable type() path
    (_type_reliable) - every other paragraph still gets the fast
    insert_text() path (_type_fast). Confirmed live (2026-08-20) forcing
    reliable-type for an ENTIRE block just because it contained a heading
    anywhere made ordinary Hindi body paragraphs (the actual speed
    complaint) crawl in again for no reason - the real risk window is only
    right around a Ctrl+B toggle, not the whole rest of the block.
    Confirmed separately (same day) that a Ctrl+B toggle followed
    immediately by insert_text() for the NEXT paragraph silently ate
    content - insert_text() has now been confirmed unreliable around ANY
    focus/formatting-state change (freshly-created elements earlier, a
    Bold toggle here), not just at box-creation time."""
    paragraphs = [p for p in content.split("\n\n") if p.strip()]
    heading_prefixes = tuple(HEADING_STYLE_FOR_PREFIX.keys())
    for idx, para in enumerate(paragraphs):
        if idx > 0:
            page.keyboard.press("Enter")
            page.keyboard.press("Enter")
            # Settle before anything else touches this fresh paragraph -
            # 2026-08-24, a 5-heading post had EVERY Ctrl+B toggle
            # silently no-op (0 bold spans in the final page) and several
            # paragraphs duplicated - this was the one keyboard-state
            # transition in this file with no wait at all before the next
            # action, unlike every other one (see _type_paragraph, the
            # idx==0 trailing wait below).
            page.wait_for_timeout(200)
        stripped = para.strip()
        is_heading = any(stripped.startswith(pfx) for pfx in heading_prefixes)
        text_to_type = stripped
        if is_heading:
            prefix = next(pfx for pfx in heading_prefixes if stripped.startswith(pfx))
            text_to_type = stripped[len(prefix):].strip()
            page.keyboard.press("Control+b")
            page.wait_for_timeout(150)
        if idx == 0:
            # Fully reliable (type(), never insert_text) for the FIRST
            # paragraph specifically - confirmed live (2026-08-20) that a
            # brand-new text box (just inserted, or the site's very first
            # auto-placed one) can still be settling right when typing
            # starts, and a fast insert_text() call landing during that
            # window silently no-ops with no exception raised.
            _type_reliable(page, text_to_type)
            # Same trailing settle wait _type_paragraph gives every other
            # paragraph - idx==0 used to skip straight from the last
            # keystroke into the next paragraph's Enter/Enter with none.
            page.wait_for_timeout(300)
        else:
            # _type_paragraph (reliable start + fast rest) for every
            # OTHER paragraph, heading or not - confirmed live
            # (2026-08-20) that even an ordinary Enter-Enter transition
            # into a fresh paragraph hits the same insert_text()
            # unreliability, not just right after box-creation or a Bold
            # toggle: 2 of 3 body paragraphs after a heading were
            # silently dropped in a live test when they went straight to
            # the fast path.
            _type_paragraph(page, text_to_type)
        if is_heading:
            page.keyboard.press("Control+b")
            page.wait_for_timeout(200)
    page.wait_for_timeout(400)


def insert_first_text_block(page, content):
    """The one text-box placeholder Google Sites auto-places under the
    header on a fresh blank site (confirmed selector, unchanged from the
    original script) - used only for the FIRST text block; every text
    block after that needs insert_text_box() below to add a new one."""
    try:
        page.locator(".oZDEgf").nth(0).click()
        page.wait_for_timeout(1200)
        type_content_with_headings(page, content)
        page.wait_for_timeout(800)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
        return True
    except Exception as e:
        print("   first text block failed (non-fatal):", e)
        return False


def insert_text_box(page, content):
    """Inserts a NEW text box block from the sidebar Insert panel - lets
    more than one separate text section be added (the auto-placed
    placeholder only exists once per site). Confirmed via live DOM
    inspection: this item is a <div role="menuitem" aria-label="Text box">,
    NOT a <button> like Button/Map - the tag-restricted selector used to
    silently never match."""
    try:
        item = page.locator("[role='menuitem'][aria-label='Text box']").first
        item.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        try:
            item.click(timeout=5000)
        except Exception:
            box = item.bounding_box()
            page.mouse.click(box["x"] - 20, box["y"] + box["height"] / 2)
        page.wait_for_timeout(1000)
        type_content_with_headings(page, content)
        page.wait_for_timeout(600)
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        return True
    except Exception as e:
        print("   insert_text_box failed (non-fatal):", e)
        return False


def insert_single_image(page, image_path):
    """Inserts one standalone Image content block (not the header banner) -
    used for an image_grid block of size 1, and as the per-slot fallback
    when a larger grid's own layout tile isn't found. Confirmed via live DOM
    inspection: the sidebar item is labeled "Images" (plural), a
    <div role="menuitem">, not <button aria-label="Image">."""
    try:
        item = page.locator("[role='menuitem'][aria-label='Images']").first
        item.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        try:
            item.click(timeout=5000)
        except Exception:
            box = item.bounding_box()
            page.mouse.click(box["x"] - 20, box["y"] + box["height"] / 2)
        page.wait_for_timeout(800)
        with page.expect_file_chooser(timeout=6000) as fc_info:
            if not click_visible_text(page, "Upload", exact=True, timeout_each=3000):
                raise RuntimeError("Upload menu item not found/visible")
        fc_info.value.set_files(image_path)
        page.wait_for_timeout(3500)
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        return True
    except Exception as e:
        print("   insert_single_image failed (non-fatal):", e)
        return False


# Confirmed via live DOM inspection of the "Content blocks" section - there
# is no bare "Two images" tile, only caption-carrying variants (the caption
# placeholders are just left empty, harmless).
GRID_LAYOUT_LABELS = {
    2: "Add layout: Two column image and captions",
    4: "Add layout: Four column image and captions",
}

THREE_COL_CAPTIONED_LABEL = "Add layout: Three column image and captions"


def _remove_empty_captions_in_columns(page, column_lefts, max_iterations=12):
    """Removes every still-empty 'Click to edit text' placeholder positioned
    under one of the given column x-positions (title AND caption line, both
    get removed if empty) - Hamdan doesn't want the "Click to edit text"
    hint showing on these image columns at all (confirmed live it really
    does render at that exact position/size in the editor, unlike a lot of
    other placeholders elsewhere in this project that never end up filled).

    Confirmed live (2026-08-16): clicking a placeholder paragraph opens a
    rich-text toolbar with a "Remove" button that deletes that specific
    text line entirely (not just clears it) - re-queries after each removal
    since removing one shifts the position of everything below it, and only
    targets placeholders whose LEFT matches a known column (+-15px, to
    avoid touching an unrelated empty placeholder elsewhere on the page)."""
    for _ in range(max_iterations):
        texts = page.evaluate(
            """
            (lefts) => Array.from(document.querySelectorAll('p'))
                .filter(p => p.textContent.trim() === 'Click to edit text')
                .map(p => { const r = p.getBoundingClientRect(); return {top: r.top, left: r.left, width: r.width, height: r.height}; })
                .filter(r => r.width > 0 && lefts.some(l => Math.abs(r.left - l) < 15))
            """,
            column_lefts,
        )
        if not texts:
            return
        t = texts[0]
        cx, cy = t["left"] + t["width"] / 2, t["top"] + t["height"] / 2
        page.mouse.click(cx, cy)
        page.wait_for_timeout(500)
        remove_btn = page.get_by_role("button", name="Remove").first
        if remove_btn.count() == 0:
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            return
        try:
            remove_btn.click(timeout=3000)
        except Exception as e:
            print("   _remove_empty_captions_in_columns: remove click failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            return
        page.wait_for_timeout(700)


def insert_three_col_image_grid(page, local_paths):
    """Inserts the 'Three column image and captions' tile - 3 image slots
    side by side, each with 2 caption lines underneath left blank/unused
    (Hamdan asked for this specific layout, matching his reference
    screenshot, in place of the plain captionless 'Three images' tile).

    Position-diffed against a before/after snapshot of empty placeholders
    (same technique as insert_image_text_row), NOT index-based like
    insert_image_row - confirmed live this page can already have other
    stray empty placeholders elsewhere (leftover from earlier blocks), and
    a naive nth() pick collided with those instead of this tile's own 3
    slots (the intermittent "image row slot N failed" timeouts seen in
    testing were this same collision)."""
    tile = page.locator(f"[aria-label='{THREE_COL_CAPTIONED_LABEL}']").first
    if tile.count() == 0:
        return False
    tile.scroll_into_view_if_needed()
    page.wait_for_timeout(300)

    def empty_image_placeholders():
        return page.evaluate(
            """
            () => Array.from(document.querySelectorAll("[aria-label='Content placeholder']"))
                .filter(el => !el.querySelector('img'))
                .map(el => { const r = el.getBoundingClientRect(); return {top: r.top, left: r.left, width: r.width, height: r.height}; })
            """
        )

    before = empty_image_placeholders()
    try:
        tile.click(timeout=5000)
    except Exception as e:
        print("   insert_three_col_image_grid: layout insert failed:", e)
        return False
    page.wait_for_timeout(1500)
    after = empty_image_placeholders()

    def is_new(r, existing):
        return not any(abs(r["top"] - e["top"]) < 5 and abs(r["left"] - e["left"]) < 5 for e in existing)
    new_rects = sorted((r for r in after if is_new(r, before)), key=lambda r: r["left"])
    if new_rects:
        top_row_y = new_rects[0]["top"]
        new_rects = [r for r in new_rects if abs(r["top"] - top_row_y) < 5][:3]

    for i, path in enumerate(local_paths[:len(new_rects)]):
        rect = new_rects[i]
        try:
            page.mouse.click(rect["left"] + rect["width"] / 2, rect["top"] + rect["height"] / 2)
            page.wait_for_timeout(700)
            with page.expect_file_chooser(timeout=6000) as fc_info:
                if not click_visible_text(page, "Upload", exact=True, timeout_each=3000):
                    raise RuntimeError("Upload menu item not found/visible")
            fc_info.value.set_files(path)
            page.wait_for_timeout(3500)
        except Exception as e:
            print(f"   insert_three_col_image_grid: slot {i} failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)

    page.keyboard.press("Escape")
    page.wait_for_timeout(500)

    if new_rects:
        try:
            _remove_empty_captions_in_columns(page, [r["left"] for r in new_rects])
        except Exception as e:
            print("   insert_three_col_image_grid: caption removal failed (non-fatal):", e)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
    return True


def insert_image_row(page, local_paths):
    """Inserts one 'N images' layout tile (N == len(local_paths), 2 or 3)
    and uploads a local image into each placeholder slot. Best-effort per
    slot - a failed slot is skipped, matching the original 3-image logic."""
    label = GRID_LAYOUT_LABELS.get(len(local_paths))
    tile = page.locator(f"[aria-label='{label}']").first if label else None
    if not tile or tile.count() == 0:
        return False
    tile.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    try:
        tile.click(timeout=5000)
    except Exception as e:
        print("   image row layout insert failed:", e)
        return False
    page.wait_for_timeout(1500)

    # On a page with more than one grid-type tile (this template combines an
    # image_text 2-col AND a 3-image grid), EVERY such tile's slots share the
    # same generic aria-label - an already-filled slot from an earlier block
    # still matches it. Scoping to :not(:has(img)) keeps indices pointed at
    # THIS tile's still-empty slots instead of colliding with older ones
    # (confirmed via live testing: unscoped indices silently uploaded into
    # the wrong tile, leaving the new one empty).
    #
    # Pixel coordinates for every slot are captured UP FRONT, in one batch,
    # BEFORE any upload happens, and clicked by those fixed (x, y) points
    # from then on - NOT by re-querying the locator per slot, even via a
    # pre-fetched .all() list. Confirmed live (2026-08-19) that a Python
    # Playwright .all() does NOT freeze element identity the way it looks
    # like it should - each item it returns is still a lazy .nth(i)
    # locator against the ORIGINAL (live) query, so it re-resolves against
    # the CURRENT filtered set on every action; once an upload removes a
    # slot from the :not(:has(img)) match set, every later index shifts
    # and points at the wrong element (or goes out of range and times
    # out) - a 4-slot tile silently filled only 2 of its 4 slots this way
    # even with the earlier ".all() fix". Capturing (x, y) once while all
    # slots are still simultaneously empty sidesteps the live-requery
    # problem entirely, same technique insert_three_col_image_grid already
    # uses.
    placeholders = page.locator("[aria-label='Content placeholder']:not(:has(img))").all()
    n = min(len(placeholders), len(local_paths))
    slots = []
    for i in range(n):
        box = placeholders[i].bounding_box()
        if box:
            slots.append((box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, box["x"]))

    column_lefts = []
    for i, (cx, cy, left) in enumerate(slots):
        try:
            column_lefts.append(left)
            page.mouse.click(cx, cy)
            page.wait_for_timeout(700)
            with page.expect_file_chooser(timeout=6000) as fc_info:
                if not click_visible_text(page, "Upload", exact=True, timeout_each=3000):
                    raise RuntimeError("Upload menu item not found/visible")
            fc_info.value.set_files(local_paths[i])
            page.wait_for_timeout(3500)
        except Exception as e:
            print(f"   image row slot {i} failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)

    # Same "Click to edit text" caption-placeholder cleanup as the 3-column
    # grid (Hamdan doesn't want these visible on ANY image tile, not just
    # the 3-wide one - confirmed live 2026-08-17 this tile leaves them too
    # when it's used, e.g. a source with fewer images than the grid slot
    # asked for).
    if column_lefts:
        try:
            _remove_empty_captions_in_columns(page, column_lefts)
        except Exception as e:
            print("   insert_image_row: caption removal failed (non-fatal):", e)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
    return True


IMAGE_TEXT_LABEL = "Add layout: Image and caption"


def insert_image_text_row(page, image_path, content, caption=None):
    """Inserts a single 'image left, title+subtitle right' section using
    the "Image and caption" tile. Confirmed via live DOM inspection
    (2026-08-15) this tile has exactly ONE image placeholder and TWO text
    placeholders stacked to its right (a larger title-style one on top, a
    smaller caption-style one below) - NOT the "Two column image and
    (side) captions" tiles, which are each actually a repeated pair of TWO
    image+caption columns and were the wrong tile (confirmed by inserting
    each fresh and inspecting - see project memory).

    Both the image placeholder and the two text placeholders share the
    exact same generic markers ([aria-label='Content placeholder'] / a
    plain <p>"Click to edit text"</p>) as every other block on the page,
    including Google's own always-present auto-placeholder near the top -
    so instead of trusting DOM/query order (which was wrong in earlier
    versions of this function), this locates the tile's OWN placeholders
    geometrically: the still-empty image placeholder closest to where this
    tile was just inserted, then the text placeholder(s) positioned
    immediately to its right at roughly the same height, picking the
    topmost (title) one for `content`."""
    tile = page.locator(f"[aria-label='{IMAGE_TEXT_LABEL}']").first
    if tile.count() == 0:
        print("   insert_image_text_row: layout tile not found, skipping")
        return False
    tile.scroll_into_view_if_needed()
    page.wait_for_timeout(300)

    # Snapshot every EMPTY image placeholder's position before inserting -
    # this tile's own new one is whatever appears in the "after" snapshot
    # that wasn't there "before". Far more reliable than guessing a target
    # position (e.g. the sidebar picker tile's own coordinates, which are
    # nowhere near where the block actually lands in the body - confirmed
    # live this produced a wrong/empty match every time).
    def empty_placeholder_positions():
        return page.evaluate(
            """
            () => Array.from(document.querySelectorAll("[aria-label='Content placeholder']"))
                .filter(el => !el.querySelector('img'))
                .map(el => { const r = el.getBoundingClientRect(); return {top: r.top, left: r.left, width: r.width, height: r.height}; })
            """
        )

    before = empty_placeholder_positions()
    try:
        tile.click(timeout=5000)
    except Exception as e:
        print("   insert_image_text_row: layout insert failed:", e)
        return False
    page.wait_for_timeout(1500)
    after = empty_placeholder_positions()

    def is_new(rect, existing):
        return not any(abs(rect["top"] - e["top"]) < 5 and abs(rect["left"] - e["left"]) < 5 for e in existing)

    new_rects = [r for r in after if is_new(r, before)]
    img_rect = new_rects[0] if new_rects else (after[0] if after else None)

    if image_path and img_rect:
        try:
            page.mouse.click(img_rect["left"] + img_rect["width"] / 2, img_rect["top"] + img_rect["height"] / 2)
            page.wait_for_timeout(700)
            with page.expect_file_chooser(timeout=6000) as fc_info:
                if not click_visible_text(page, "Upload", exact=True, timeout_each=3000):
                    raise RuntimeError("Upload menu item not found/visible")
            fc_info.value.set_files(image_path)
            page.wait_for_timeout(3500)
        except Exception as e:
            print("   insert_image_text_row: image slot failed (non-fatal):", e)
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)

    if (content or caption) and img_rect:
        try:
            # The two text placeholders (title on top, caption below) sit
            # to the RIGHT of the image at roughly the same vertical range
            # (confirmed via live inspection of a freshly-inserted tile) -
            # search relative to img_rect's ORIGINAL position (still valid
            # even after upload, since the layout tile's own box size
            # doesn't change based on what image fills it). Returns up to
            # two candidates sorted top-to-bottom: [title, caption].
            text_rects = page.evaluate(
                """
                (anchor) => {
                    const candidates = Array.from(document.querySelectorAll('p'))
                        .filter(p => p.textContent.trim() === 'Click to edit text')
                        .map(p => { const r = p.getBoundingClientRect(); return {top: r.top, left: r.left, width: r.width, height: r.height}; })
                        .filter(r => r.width > 0 && r.left > anchor.left + anchor.width - 20
                                     && r.top >= anchor.top - 20 && r.top <= anchor.top + anchor.height + 20);
                    candidates.sort((a, b) => a.top - b.top);
                    return candidates.slice(0, 2);
                }
                """,
                img_rect,
            )
            if not text_rects:
                raise RuntimeError("no text placeholders found near image")

            def fill(rect, text):
                if not rect or not text:
                    return
                tx = rect["left"] + rect["width"] / 2
                ty = rect["top"] + rect["height"] / 2
                # A single click here only SELECTS the block (confirmed
                # live - the placeholder text stayed put with no error
                # raised) - a real double-click is needed to enter
                # text-edit mode, same as a user would have to do by hand.
                page.mouse.click(tx, ty)
                page.wait_for_timeout(300)
                page.mouse.dblclick(tx, ty)
                page.wait_for_timeout(400)
                page.keyboard.type(text.strip())
                page.wait_for_timeout(400)
                # Both title and caption are bold in this template
                # (Hamdan: "dono ko title or bold krna hai") - select what
                # was just typed and bold it, same as a user pressing
                # Ctrl+A/Ctrl+B by hand.
                page.keyboard.press("Control+A")
                page.wait_for_timeout(200)
                page.keyboard.press("Control+B")
                page.wait_for_timeout(300)
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)

            fill(text_rects[0] if len(text_rects) > 0 else None, content)
            # Re-query for the caption placeholder AFTER typing the title -
            # typing into the first one can shift/resize it, making the
            # ORIGINAL text_rects[1] position stale.
            caption_rect = None
            if caption:
                caption_rect = page.evaluate(
                    """
                    (anchor) => {
                        const candidates = Array.from(document.querySelectorAll('p'))
                            .filter(p => p.textContent.trim() === 'Click to edit text')
                            .map(p => { const r = p.getBoundingClientRect(); return {top: r.top, left: r.left, width: r.width, height: r.height}; })
                            .filter(r => r.width > 0 && r.left > anchor.left + anchor.width - 20
                                         && r.top >= anchor.top - 20 && r.top <= anchor.top + anchor.height + 60);
                        candidates.sort((a, b) => a.top - b.top);
                        return candidates.length ? candidates[0] : null;
                    }
                    """,
                    img_rect,
                )
                fill(caption_rect, caption)

            # NOTE: an earlier version also tried to widen these two text
            # placeholders (grab both edges out to the column width) here.
            # Confirmed live (2026-08-16) this is UNSAFE: widen_selected_block
            # assumes the selected element has its own independent resize
            # handles, but a title/caption inside this shared image+caption
            # tile apparently doesn't - the drag it performed grabbed the
            # wrong handle and REORDERED the entire block instead of
            # resizing it, dropping it thousands of pixels down the page
            # (near the map) and losing the image upload in the process.
            # Left out until a safe way to widen just the text column is
            # found - do not re-add without live-testing the actual result,
            # not just checking for a raised exception.
        except Exception as e:
            print("   insert_image_text_row: text slot failed (non-fatal):", e)

    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    # Returns the tile's own bottom edge (not just True/False) so the
    # caller can tell a NEXT block (e.g. a standalone button) where it's
    # actually supposed to land - needed because Sites was confirmed live
    # to sometimes insert a block that follows this tile far down the page
    # instead of right after it (see reposition_button_if_misplaced).
    return img_rect["top"] + img_rect["height"] if img_rect else True


def insert_image_grid(page, image_refs, progress=noop_progress):
    """Handles ANY number of images (a scraped source post can have any
    count, not just 3) - chunks into groups of up to 4 (the largest
    confirmed layout tile size), and for any group whose exact-size tile
    isn't found on the page, falls back to inserting that many
    single-image blocks in a row instead of dropping those images."""
    local_paths = []
    for ref in image_refs:
        try:
            local_paths.append(download_to_local(ref))
        except Exception as e:
            progress({"type": "info", "message": f"image_grid: download failed for one image (skipped): {e}"})
    local_paths = [p for p in local_paths if p]
    if not local_paths:
        return

    i = 0
    while i < len(local_paths):
        chunk = local_paths[i:i + 4]
        i += len(chunk)
        if len(chunk) == 3 and insert_three_col_image_grid(page, chunk):
            continue
        if len(chunk) >= 2 and insert_image_row(page, chunk):
            continue
        for p in chunk:
            insert_single_image(page, p)


def insert_button(page, label, url):
    """Inserts a Button content block with given label/link (confirmed
    selector/flow, unchanged)."""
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


def _button_drag_overlay_rect(page, button_label):
    """The draggable surface for a Button block is a sibling div (class
    contains 'cpkdSc', jsaction mousedown/mousemove/mouseup) that sits over
    the button's <p> label and intercepts plain clicks on it - confirmed
    live this is what needs to receive the mouse down/move/up sequence,
    not the button text itself."""
    return page.evaluate(
        """
        (label) => {
            const p = Array.from(document.querySelectorAll('p')).find(e => e.textContent.trim() === label);
            if (!p) return null;
            let el = p;
            for (let i = 0; i < 6 && el; i++) {
                const sib = el.parentElement ? Array.from(el.parentElement.children).find(c => (c.className||'').includes('cpkdSc')) : null;
                if (sib) { const r = sib.getBoundingClientRect(); return {top: r.top, left: r.left, w: r.width, h: r.height}; }
                el = el.parentElement;
            }
            return null;
        }
        """,
        button_label,
    )


def _slow_drag(page, from_x, from_y, to_x, to_y, steps=25, step_ms=60):
    """A slow, continuous mouse drag (long holds before/after the move,
    many small steps with a real pause between each) - confirmed live
    (2026-08-16) this is what Sites' own drag handler needs to register a
    real drag; a fast/jerky move (few big steps, short holds) was the
    actual cause of the earlier header-drag unreliability, not the target
    geometry."""
    page.mouse.move(from_x, from_y)
    page.wait_for_timeout(300)
    page.mouse.down()
    page.wait_for_timeout(400)
    for s in range(1, steps + 1):
        mx = from_x + (to_x - from_x) * s / steps
        my = from_y + (to_y - from_y) * s / steps
        page.mouse.move(mx, my, steps=1)
        page.wait_for_timeout(step_ms)
    page.wait_for_timeout(300)
    page.mouse.up()
    page.wait_for_timeout(1000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)


def _content_bottom(page):
    """The bottom edge (viewport Y) of the lowest currently-rendered
    content block, used to know where a NEW block is expected to land.
    Each content block on the canvas is wrapped in a custom <row> element
    (confirmed via live DOM inspection, 2026-08-16)."""
    try:
        return page.evaluate(
            """
            () => {
                const rows = Array.from(document.querySelectorAll('row'));
                const bottoms = rows.map(r => r.getBoundingClientRect().bottom).filter(b => b > 0);
                return bottoms.length ? Math.max(...bottoms) : null;
            }
            """
        )
    except Exception:
        return None


def _all_overlays_for_label(page, label):
    """Every draggable button overlay currently on the page matching this
    exact label, not just the first. Needed because a template can have
    TWO buttons with the same label (e.g. a "WhatsApp Now" already dragged
    into the header, plus a second standalone "WhatsApp Now" later) -
    _button_drag_overlay_rect's plain .find() always grabs whichever one
    happens to come first in DOM order, which is NOT necessarily the one
    that was just inserted (confirmed live, 2026-08-16: it was silently
    operating on the header's already-correct button while the real,
    misplaced standalone one went unnoticed and unfixed). Used with a
    before/after snapshot diff, the same technique already proven for
    finding a freshly-inserted image_text placeholder among visually
    identical siblings."""
    return page.evaluate(
        """
        (label) => Array.from(document.querySelectorAll('p'))
            .filter(p => p.textContent.trim() === label)
            .map(p => {
                let el = p;
                for (let i = 0; i < 6 && el; i++) {
                    const sib = el.parentElement ? Array.from(el.parentElement.children).find(c => (c.className||'').includes('cpkdSc')) : null;
                    if (sib) { const r = sib.getBoundingClientRect(); return {top: r.top, left: r.left, w: r.width, h: r.height}; }
                    el = el.parentElement;
                }
                return null;
            })
            .filter(o => o && o.w > 0)
        """,
        label,
    )


def _new_overlay(before, after):
    def is_new(o, existing):
        return not any(abs(o["top"] - e["top"]) < 5 and abs(o["left"] - e["left"]) < 5 for e in existing)
    new_ones = [o for o in after if is_new(o, before)]
    return new_ones[0] if new_ones else (after[-1] if after else None)


def _click_label_near(page, label, near_x, near_y, timeout=3000):
    """Clicks the specific button <p> element closest to a known point,
    using a real Playwright Locator.click() (proven to correctly enter
    Sites' "block selected, resize handles shown" state for a single
    unambiguous button) rather than a raw coordinate click or a synthetic
    JS-dispatched event. CONFIRMED LIVE (2026-08-16) both of those other
    two approaches fail here: a coordinate click (page.mouse.click, even
    computed from the label's own rect) lands on the cpkdSc drag-overlay
    div sitting on top of the exact same pixels; a JS dispatchEvent
    sequence reaches the right node but doesn't trigger Sites' real
    selection state at all (resize handles stayed at (0,0) - confirmed via
    live debug). Only Locator.click(), which Playwright resolves and
    delivers as trusted input against the specific element, was confirmed
    to actually select the block."""
    locs = page.locator("p", has_text=label)
    count = locs.count()
    best_i, best_dist = None, float("inf")
    for i in range(count):
        try:
            box = locs.nth(i).bounding_box()
        except Exception:
            continue
        if not box or box["width"] <= 0:
            continue
        cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        dist = (cx - near_x) ** 2 + (cy - near_y) ** 2
        if dist < best_dist:
            best_dist, best_i = dist, i
    if best_i is None:
        return False
    # force=True: confirmed live (2026-08-16) the cpkdSc drag-overlay div
    # always sits on top of the label and Playwright's own actionability
    # check correctly reports it as intercepting pointer events - same
    # situation as set_theme's tile click elsewhere in this file. We WANT
    # to click through to the label underneath regardless.
    locs.nth(best_i).click(timeout=timeout, force=True)
    return True


def _header_box(page):
    """The header/banner's own dark background box - confirmed via live DOM
    inspection (2026-08-16) as div.IFuOkc (background-color + a Sites-hosted
    background-image, e.g. url(.../label-maker-header...)). This is the
    real visual boundary of the header section, independent of theme -
    unlike h1's own bounding box, which changes size/position drastically
    per theme (e.g. "Diplomat" boxes the title in a much smaller frame
    beside a side image, nowhere near the same height as the default
    theme's h1). Using h1 metrics alone to decide "is this button inside
    the header" was confirmed live to give false positives under Diplomat -
    the log claimed success while the button visibly sat in the white body
    or floated outside the title's frame."""
    loc = page.locator("div.IFuOkc").first
    if loc.count() == 0:
        return None
    return loc.bounding_box()


def drag_button_into_header(page, button_label, progress=noop_progress, attempts=3):
    """Drags an already-inserted Button block up into the header/banner
    section so it renders attached directly under the title instead of as
    a separate block in the body. CONFIRMED RELIABLE via live testing
    (2026-08-16) once two things were fixed: (1) the drag motion itself
    needs to be slow and continuous (many small mouse-move steps with a
    real pause between each, long holds before/after) rather than a fast
    multi-waypoint jump - Sites' drag handler doesn't register a fast/jerky
    move as a real drag; (2) "is this button inside the header" must be
    checked against the header's own background box (_header_box), not
    derived from h1 metrics, which vary wildly per theme and gave false
    positives. Still retries a few times and verifies by position rather
    than trusting the drag blindly; if every attempt fails, the button is
    simply left in the body (non-fatal, matches this file's convention)
    rather than leaving the page in a broken half-dragged state."""
    h1 = page.locator("h1").first
    if h1.count() == 0:
        progress({"type": "info", "message": f"drag_button_into_header: no h1/title found, leaving '{button_label}' in body."})
        return False
    h1_box = h1.bounding_box()
    if not h1_box:
        return False

    def inside_header(header_box, x, y):
        return (header_box["y"] - 5 <= y <= header_box["y"] + header_box["height"] + 5
                and header_box["x"] - 5 <= x <= header_box["x"] + header_box["width"] + 5)

    for attempt in range(1, attempts + 1):
        # Re-measured every attempt, not cached once: the header's own
        # background box visibly GROWS taller each time a button actually
        # lands inside it (confirmed live - Sites expands the header
        # section to fit its own content), so a box measured before any
        # buttons were dropped is stale and makes a genuinely-successful
        # drop look like a failure on the post-drop check below.
        header_box = _header_box(page)
        if not header_box:
            progress({"type": "info", "message": f"drag_button_into_header: header box not found, leaving '{button_label}' in body."})
            return False

        overlay = _button_drag_overlay_rect(page, button_label)
        if not overlay:
            progress({"type": "info", "message": f"drag_button_into_header: '{button_label}' overlay not found (attempt {attempt})."})
            continue

        from_x, from_y = overlay["left"] + overlay["w"] / 2, overlay["top"] + overlay["h"] / 2
        if inside_header(header_box, from_x, from_y):
            progress({"type": "info", "message": f"'{button_label}' already inside header."})
            return True

        # Drop point: just under the LOWEST button already sitting in the
        # header (if any), not always right under the title - dropping on
        # top of an already-placed header button was the likely reason a
        # second button kept landing just outside. Both existing-button
        # detection and the fallback under-title spot are clamped inside
        # header_box so the target itself can never be picked outside the
        # header's real bounds.
        existing_header_buttons = page.evaluate(
            """
            (box) => Array.from(document.querySelectorAll("[role='gridcell'][aria-label='Button']"))
                .map(el => el.getBoundingClientRect())
                .filter(r => r.width > 0 && r.top >= box.y - 5 && r.top <= box.y + box.height + 5
                             && r.left >= box.x - 5 && r.left <= box.x + box.width + 5)
                .map(r => r.top + r.height)
            """,
            header_box,
        )
        target_x = h1_box["x"] + h1_box["width"] / 2
        header_bottom = header_box["y"] + header_box["height"] - 30
        if existing_header_buttons:
            target_y = min(max(existing_header_buttons) + 15, header_bottom)
        else:
            target_y = min(h1_box["y"] + h1_box["height"] + 40, header_bottom)

        _slow_drag(page, from_x, from_y, target_x, target_y)

        new_header_box = _header_box(page) or header_box
        new_overlay = _button_drag_overlay_rect(page, button_label)
        if new_overlay and inside_header(new_header_box, new_overlay["left"] + new_overlay["w"] / 2, new_overlay["top"] + new_overlay["h"] / 2):
            progress({"type": "info", "message": f"'{button_label}' dragged into header (attempt {attempt})."})
            return True
        progress({"type": "info", "message": f"drag attempt {attempt} for '{button_label}' didn't land in header, retrying." if attempt < attempts else f"'{button_label}' could not be dragged into header after {attempts} attempts, left in body."})

    return False


def widen_selected_block(page, canvas_left=None, canvas_right=None, near_y=None, near_y_tolerance=60):
    """Drags the left/right resize handles of the currently-selected block
    out to the canvas edges (confirmed selector/flow for the page title and
    the map block, both singleton top-level blocks).

    canvas_left/canvas_right default to None, in which case they're
    computed from the CURRENT window.innerWidth (left = a fixed 68px
    gutter, right = window width minus the right Insert/Pages/Themes
    panel's fixed ~334px) instead of the old hardcoded 68/1032 - those
    were only ever correct for a ~1366px-wide window. Confirmed live
    (2026-08-19, Hamdan flagged the LEFT edge never actually reached the
    canvas edge): with the browser window resized narrower mid-session,
    dragging to a stale absolute x=1032 no longer landed on the real
    canvas edge at all (it was inside/past the sidebar), so widening
    silently stopped working correctly - computing bounds from the live
    viewport width avoids depending on one specific window size.

    near_y: the just-selected element's own vertical center, if known.
    CONFIRMED LIVE (2026-08-16) this matters: querying div.aGAaLb globally
    and just picking the widest-spread group works fine in a simple
    isolated test, but in the full multi-step build pipeline (several
    blocks selected/deselected in sequence beforehand) it sometimes grabbed
    STALE handles left over from a PREVIOUSLY selected block instead of the
    one just clicked - the drag then "widened" the wrong block, which for a
    reorderable block actually moved/reordered it instead, dropping it far
    down the page. When near_y is given, only handle groups within
    near_y_tolerance of it are considered; if none qualify, this is a no-op
    (better to skip the widen than risk dragging the wrong block).

    near_y_tolerance defaults to 60 but the CALLER should widen it for a
    tall element - confirmed live (2026-08-19) that a long multi-line
    title (e.g. template_2's 2 joined titles wrapping to 5 lines, ~576px
    tall) has its actual resize handles sitting well away from the box's
    geometric vertical CENTER (seen ~117px off), which the default 60px
    tolerance rejected outright - the widen silently no-op'd on every
    single run for a title that tall, even though nothing was wrong with
    the drag logic itself."""
    try:
        from collections import defaultdict

        if canvas_left is None or canvas_right is None:
            vp_width = page.evaluate("() => window.innerWidth")
            if canvas_left is None:
                canvas_left = 68
            if canvas_right is None:
                canvas_right = vp_width - 334

        def find_handle_group(_scroll_attempts=0):
            nonlocal near_y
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
                return None
            groups = defaultdict(list)
            for h in handles:
                groups[round(h["y"] / 5) * 5].append(h["x"])
            if near_y is not None:
                groups = {y: xs for y, xs in groups.items() if abs(y - near_y) <= near_y_tolerance}
                if not groups:
                    return None
            best_y, best_xs, best_spread = None, None, -1
            for y, xs in groups.items():
                spread = max(xs) - min(xs)
                if spread > best_spread:
                    best_spread, best_y, best_xs = spread, y, xs

            # getBoundingClientRect() Y is relative to the CURRENT
            # viewport, not the document - for a very tall multi-line
            # title, that Y can land past window.innerHeight (below the
            # fold) even though the coordinate itself "looks" valid.
            # Confirmed live (2026-08-20): a title box ~1450px tall
            # produced handles at y~805 in a ~583px-tall viewport - every
            # mouse move/down/up at that point landed on nothing, so the
            # drag silently did nothing despite finding a "valid" handle
            # group and never raising an error. Scrolling to center that Y
            # in the viewport, then re-reading the handles (their
            # clientRect Y shifts with the scroll), fixes it.
            viewport_h = page.evaluate("() => window.innerHeight")
            if best_y is not None and not (60 <= best_y <= viewport_h - 60) and _scroll_attempts < 3:
                scroll_delta = best_y - viewport_h / 2
                page.mouse.wheel(0, scroll_delta)
                page.wait_for_timeout(400)
                # near_y was computed in the PRE-scroll viewport - shift it
                # by the same delta so the tolerance filter above still
                # matches the (now on-screen) handles on the retry instead
                # of comparing against a now-stale Y and wrongly returning
                # "no handles found".
                if near_y is not None:
                    near_y -= scroll_delta
                return find_handle_group(_scroll_attempts + 1)

            return best_y, min(best_xs), max(best_xs)

        result = find_handle_group()
        if not result:
            print("   widen: no resize handles found (or none near the selected element), skipping")
            return
        best_y, left_x, right_x = result

        def drag(from_x, from_y, to_x, to_y):
            # Confirmed live (2026-08-16): a fast/short drag (10 steps,
            # 40ms) reliably moved the RIGHT handle its (short) distance
            # but left the LEFT handle stuck partway (e.g. 267 instead of
            # its true minimum 119) when it had further to travel - same
            # "too fast/jerky to register as a real drag" issue as the
            # button-into-header drag. Slower, more steps, longer holds -
            # confirmed this reaches the handle's true limit reliably.
            #
            # Reverted (2026-08-20) back to this exact simple version,
            # deliberately, after several more "clever" attempts (grabbed-
            # text detection, distance-scaled steps, left-then-right
            # reordering, multi-round convergence, native PointerEvent
            # dispatch) all failed to improve on it and some made things
            # actively worse - Hamdan: "jaise tum pehle kr rha tha same
            # waise hi karo, pehle ho raha tha". Widening is now done
            # BEFORE the title is typed (see build_site) instead, while
            # the box still holds the short placeholder text - that
            # timing change is the one that actually matters.
            page.mouse.move(from_x, from_y)
            page.wait_for_timeout(250)
            page.mouse.down()
            page.wait_for_timeout(300)
            steps = 30
            for i in range(1, steps + 1):
                page.mouse.move(from_x + (to_x - from_x) * i / steps, from_y + (to_y - from_y) * i / steps)
                page.wait_for_timeout(50)
            page.wait_for_timeout(250)
            page.mouse.up()
            page.wait_for_timeout(700)

        def drag_edge_to(target_x, is_right, attempts=2):
            # Re-locates the handle group fresh right before dragging
            # (not reusing a pre-computed position from before the OTHER
            # edge's drag) - confirmed live (2026-08-19) dragging the
            # right handle out shifts where the left handle now sits
            # (Sites appears to resize center-anchored, not purely
            # edge-fixed), so a stale pre-drag left_x grabbed the wrong
            # point and moved nothing.
            for _ in range(attempts):
                result = find_handle_group()
                if not result:
                    return
                y, lx, rx = result
                current_x = rx if is_right else lx
                # A generous tolerance (30px, up from an original 10px) -
                # confirmed live (2026-08-19, Hamdan flagged 4 pointless
                # extra attempts happening even though the very first drag
                # already looked visually correct): the box's own reachable
                # max can land a bit short of the computed canvas_left/
                # canvas_right target (maybe Sites' own internal snap
                # point), in which case every extra attempt was a no-op
                # retry that landed on the exact same spot, not actual
                # progress - 30px is imperceptible on a ~900px-wide banner.
                if abs(current_x - target_x) <= 30:
                    return
                drag(current_x, y, target_x, y)

        drag_edge_to(canvas_right, is_right=True)
        drag_edge_to(canvas_left, is_right=False)
    except Exception as e:
        print("   widen step failed (non-fatal):", e)


def _heighten_selected_block(page, delta=130):
    """After widen_selected_block has stretched the currently-selected
    block to full canvas WIDTH, this drags its bottom-center resize handle
    down to grow its HEIGHT too. Needed for an image block specifically -
    confirmed live (2026-08-17) that widening a short/wide image (e.g.
    template_1's WhatsApp graphic) via the left/right handles ALONE left
    its height unchanged, and since the block uses background-size:cover,
    stretching only the width visibly cropped the top/bottom of the image
    (Hamdan flagged this after the width-only fix). A short 5-handle set
    (4 corners + 1 bottom-center, confirmed live via aGAaLb inspection -
    no left/right/top-center handles on an image block) appears once
    selected; delta=130 was the amount that removed cropping on that
    reference WhatsApp graphic in live testing - not computed from the
    image's real aspect ratio, so a very differently-shaped future image
    may need a different amount."""
    try:
        handles = page.evaluate(
            """
            () => Array.from(document.querySelectorAll('div.aGAaLb')).map(e => {
                const r = e.getBoundingClientRect();
                return {x: r.x + r.width / 2, y: r.y + r.height / 2};
            }).filter(h => h.x > 0 || h.y > 0)
            """
        )
        if len(handles) < 3:
            print("   heighten: no resize handles found, skipping")
            return
        mid_x = sum(h["x"] for h in handles) / len(handles)
        bottom_y = max(h["y"] for h in handles)
        bottom_handles = [h for h in handles if abs(h["y"] - bottom_y) < 3]
        bottom_center = min(bottom_handles, key=lambda h: abs(h["x"] - mid_x))
        _slow_drag(page, bottom_center["x"], bottom_center["y"], bottom_center["x"], bottom_center["y"] + delta)
    except Exception as e:
        print("   heighten step failed (non-fatal):", e)


def _image_rects(page):
    """Uploaded content photos in the Sites editor render as a plain <div>
    with a CSS backgroundImage, NOT an <img> tag - confirmed live
    (2026-08-17) that querying 'img' only ever matches Sites' own UI
    chrome (logos, avatar, 1x1 tracking gifs), never the actual content
    photos. Matches ANY backgroundImage (not just a 'sites-images-rt'
    substring) except the one known decorative gstatic.com asset - a
    freshly-uploaded image was confirmed live to render from a local
    blob: URL right away, only getting swapped to its final
    sites-images-rt-hosted URL later (visible on a fresh reload, well
    after the fact) - a substring match on the final host name alone kept
    missing images that were, at that moment, still on their blob: URL."""
    return page.evaluate(
        """
        () => Array.from(document.querySelectorAll('*')).filter(el => {
            const bg = getComputedStyle(el).backgroundImage;
            return bg && bg !== 'none' && !bg.includes('gstatic.com');
        }).map(el => {
            const r = el.getBoundingClientRect();
            return {top: r.top, left: r.left, width: r.width, height: r.height};
        })
        """
    )


def widen_last_inserted_image(page, before_rects=None, progress=noop_progress):
    """Selects the image that just got inserted and drags it out to the
    full canvas width. For a block that's meant to be a full-width
    standalone graphic (e.g. template_1's WhatsApp image slot, right after
    the 3-image grid - Hamdan asked for this full width, 2026-08-17).

    Picks the BOTTOM-MOST real (size-filtered) content image on the page
    rather than position-diffing against a before-snapshot - this function
    only ever runs right after inserting exactly one new image block at
    the end of the page, so it's always the bottom-most one; confirmed
    live the diff approach was unreliable (kept reporting nothing new even
    on repeated retries, cause not fully isolated). Also confirmed live
    that a raw mouse.click() at the element's on-load bounding-rect
    coordinates silently does nothing if that position is currently below
    the visible viewport (the page hadn't scrolled there yet) - scrolled
    into view first, then the rect is re-read since scrolling changes its
    viewport-relative top."""
    try:
        real = []
        # Long retry window (up to ~27s) - confirmed live (2026-08-17) a
        # freshly-uploaded image can take much longer than a few seconds
        # before Sites actually attaches its final sites-images-rt
        # backgroundImage URL (a handful of quick retries kept finding
        # nothing at all, even though the SAME image showed up instantly
        # once checked again much later, well after the rest of the build
        # had continued past this point).
        for _ in range(18):
            real = [r for r in _image_rects(page) if r["width"] > 20 and r["height"] > 20]
            if real:
                break
            page.wait_for_timeout(1500)
        if not real:
            try:
                shot(page, "widen_single_image_not_found.png")
            except Exception:
                pass
            progress({"type": "info", "message": "widen single image: couldn't find the just-inserted image, skipping"})
            return
        rect = max(real, key=lambda r: r["top"])
        page.mouse.wheel(0, rect["top"] - 300)
        page.wait_for_timeout(600)

        real = [r for r in _image_rects(page) if r["width"] > 20 and r["height"] > 20]
        if not real:
            progress({"type": "info", "message": "widen single image: image disappeared after scroll, skipping"})
            return
        rect = max(real, key=lambda r: r["top"])
        cx, cy = rect["left"] + rect["width"] / 2, rect["top"] + rect["height"] / 2
        page.mouse.click(cx, cy)
        page.wait_for_timeout(400)
        widen_selected_block(page, near_y=cy)
        _heighten_selected_block(page)
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
    except Exception as e:
        progress({"type": "info", "message": f"widen single image failed (non-fatal): {e}"})


def _click_into_last_content(page):
    """Places a real cursor/selection back in the body text box - called
    right before opening Insert > Map, so Sites has a real anchor to
    insert the map after instead of falling back to "right after the
    header" (see below).

    Hamdan, 2026-08-24: confirmed live that content types in completely
    correctly, but the map still lands right after the banner, ABOVE all
    of it - not a typing-corruption side effect after all, a separate
    placement issue. The block loop's last action before this is always
    an Escape (clearing selection), and Sites' Insert panel apparently
    falls back to "right after the header" as its default anchor when
    nothing is actively focused.

    Reworked again the same day - the first version scanned the DOM for
    "whatever text is currently visible near the bottom of the VIEWPORT",
    which only looked at what happened to be on-screen without scrolling
    first. Confirmed live in a 3-city batch this produced 3 different
    outcomes (no map / correct / wrong) purely from each post's content
    happening to leave the page scrolled to a different spot - pure
    chance, not a real fix. _map_simple_template only ever produces ONE
    combined text block (_group_body_paragraphs), and that ALWAYS goes
    through insert_first_text_block via the stable `.oZDEgf` selector -
    clicking directly back into that SAME known element (scrolled into
    view first) is deterministic instead of a guess."""
    try:
        box = page.locator(".oZDEgf").first
        if box.count() > 0:
            box.scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            # Hamdan, 2026-09-04: a 3-heading + hashtag-line post had the
            # map land in the MIDDLE of the content (after the intro
            # paragraph, before the first heading) instead of after
            # everything - clicking at "bounding box bottom minus 10px"
            # is a guess that depends on the box's exact rendered height/
            # padding, which clearly isn't stable across different
            # content lengths/shapes. Click ANYWHERE inside the box
            # (its vertical center - always safely inside regardless of
            # height) to land focus in it at all, then Ctrl+End to jump
            # the cursor to the true end of its content - no coordinate
            # guessing involved.
            bb = box.bounding_box()
            if bb:
                page.mouse.click(bb["x"] + min(bb["width"] / 2, 200), bb["y"] + bb["height"] / 2)
                page.wait_for_timeout(300)
                page.keyboard.press("Control+End")
                page.wait_for_timeout(400)
                return
    except Exception as e:
        print("   click-into-last-content (.oZDEgf) failed, falling back:", e)

    # Fallback for any build where content ISN'T all in that one stable
    # box (a future template with multiple text blocks) - scrolls to the
    # true bottom of the page FIRST (unlike the old version), then picks
    # whatever's now visible near the bottom of the viewport.
    try:
        page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(500)
        target = page.evaluate("""
            () => {
                const candidates = Array.from(document.querySelectorAll('p, span, div'))
                    .filter(el => el.innerText && el.innerText.trim().length > 20
                                && el.children.length === 0
                                && el.getBoundingClientRect().width > 100);
                let best = null, bestY = -1;
                for (const el of candidates) {
                    const r = el.getBoundingClientRect();
                    if (r.top > bestY && r.top >= 0 && r.top < window.innerHeight - 20) {
                        bestY = r.top;
                        best = el;
                    }
                }
                if (!best) return null;
                const r = best.getBoundingClientRect();
                return {x: r.x + Math.min(r.width / 2, 200), y: r.y + r.height / 2};
            }
        """)
        if target:
            page.mouse.click(target["x"], target["y"])
            page.wait_for_timeout(400)
    except Exception as e:
        print("   click-into-last-content fallback failed (non-fatal):", e)


def insert_map(page, city, progress=noop_progress):
    _click_into_last_content(page)
    try:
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
        search_box.fill(city)
        page.wait_for_timeout(1500)
        page.keyboard.press("Enter")
        # Hamdan, 2026-09-04: clicking "Map" from Insert already drops an
        # EMPTY embed placeholder into the page immediately - the actual
        # location only gets attached once "Select" is clicked. This used
        # to be a plain count()>0 snapshot with a fixed 2s wait after
        # Enter - no auto-wait at all, so if Google's search results took
        # even slightly longer than 2s to render, the whole if-block was
        # silently skipped: no exception, no log line, "Site published"
        # reported as if everything worked, but the page was left with
        # that empty unselected map block (confirmed live - an iframe
        # sized exactly like a map, with an empty src). Waiting properly
        # for the Select button (up to 10s) instead of guessing a fixed
        # delay, and letting a genuine timeout surface as the existing
        # "map insert failed (non-fatal)" message below instead of
        # silently reporting success.
        select_btn = page.get_by_role("button", name="Select")
        select_btn.first.wait_for(state="visible", timeout=10000)
        select_btn.first.click()
        page.wait_for_timeout(3000)
        widen_selected_block(page)
    except Exception as e:
        progress({"type": "info", "message": f"map insert failed (non-fatal): {e}"})
    page.keyboard.press("Escape")
    page.wait_for_timeout(1000)


def set_theme(page, theme_name, progress=noop_progress):
    """Confirmed via live DOM inspection (2026-08-15): the Themes tab's list
    is lazy-mounted/virtualized like everything else in this editor - a
    theme further down (e.g. "Diplomat") isn't in the DOM at all until
    scrolled into view, so this scrolls incrementally and checks after each
    step rather than assuming get_by_text() will find it immediately.
    Non-fatal: an unmatched theme name just leaves the default theme in
    place rather than aborting the whole build."""
    try:
        page.wait_for_timeout(1000)
        if not click_visible_text(page, "Themes", exact=True, timeout_each=5000):
            raise RuntimeError("Themes tab not found/visible")
        page.wait_for_timeout(800)
        tile = page.get_by_text(theme_name, exact=True).first
        tile.scroll_into_view_if_needed(timeout=8000)
        page.wait_for_timeout(300)
        # The theme tile's own draggable/interactive wrapper div intercepts
        # plain clicks on the inner text span (confirmed live) - force=True
        # bypasses that actionability check since we've already confirmed
        # the tile is visible and in the right place.
        tile.click(timeout=3000, force=True)
        # A theme swap reconstructs the banner section specifically (new
        # background/fonts/colors) - confirmed live (2026-08-20) that
        # title-typing right after this, even several seconds later via
        # retries, could still land and then vanish: the theme's own
        # async re-render was still replacing the banner DOM underneath
        # whatever we'd just typed. Longer wait here, once, up front.
        page.wait_for_timeout(3000)
        progress({"type": "info", "message": f"Theme set to {theme_name}."})
    except Exception as e:
        progress({"type": "info", "message": f"Theme '{theme_name}' not applied (non-fatal, default theme kept): {e}"})
    try:
        page.get_by_text("Insert", exact=True).first.click(timeout=3000)
        page.wait_for_timeout(500)
    except Exception:
        pass


def publish_site(page, slug=None, progress=noop_progress):
    """Clicks Publish and confirms in the "Publish to the web" dialog. If
    `slug` is given (Hamdan, 2026-08-20: wants direct control over the
    URL/web-address rather than always accepting Sites' auto-derived-from
    -site-name one), it replaces whatever address is pre-filled; otherwise
    the auto-filled one is kept as-is (just truncated if over the 30-char
    limit below) and the default "Anyone can view" visibility - no other
    fields need to be touched. Confirmed live
    (2026-08-19, Hamdan asked for every post to be published rather than
    left as a draft): the dialog's own confirm button is a <span> with
    text "Publish" inside a button-role wrapper, and it's NOT the only
    element on the page matching that text at that moment (the toolbar's
    own Publish button, now covered by the dialog, still matches too) -
    scoping the text search to inside the dialog and taking the LAST
    match (the dialog's own trailing confirm control) is what reliably
    hit the real one in testing, not the first."""
    try:
        # Wait for autosave to settle before opening the dialog - confirmed
        # live (2026-08-19) that opening Publish while Sites was still
        # actively saving left the dialog's own confirm button disabled
        # ("element is not enabled") for several seconds, long enough to
        # exceed a single 5s click timeout. Bumped from 8s to 15s
        # (2026-08-20) - a post with several styled heading/paragraph
        # blocks plus a map generates a lot more edit history than earlier
        # simpler test posts, and 8s wasn't always enough for autosave to
        # actually catch up before the click attempt below.
        try:
            page.get_by_text("All changes saved in Drive", exact=True).first.wait_for(timeout=15000)
        except Exception:
            pass
        # Retry the initial toolbar Publish click too, not just the
        # dialog's own confirm button below - confirmed live (2026-08-20)
        # a single 5s attempt right after the autosave wait could still
        # hit "element is not enabled" and abandon the WHOLE publish
        # (including the slug, since that's set inside the dialog this
        # never got to open), leaving the site both unpublished and on
        # its auto-generated address.
        publish_btn = page.get_by_role("button", name="Publish", exact=True).first
        last_toolbar_err = None
        for _ in range(3):
            try:
                publish_btn.click(timeout=5000)
                last_toolbar_err = None
                break
            except Exception as e:
                last_toolbar_err = e
                page.wait_for_timeout(2000)
        if last_toolbar_err:
            raise last_toolbar_err
        page.wait_for_timeout(2000)
        dialog = page.locator('[role="dialog"]').first

        # The web address Sites auto-derives from the site name has a HARD
        # 30-character limit - confirmed live (2026-08-19) that going over
        # shows an "Ooh that's quite long; use up to 30 characters" inline
        # error and leaves the confirm button permanently disabled, with
        # no exception or timeout message hinting why (it just looks like
        # a slow/flaky click forever). Truncated here rather than at the
        # site-name-setting step earlier in the build, since Sites' own
        # auto-slugify (spaces -> dashes, lowercasing) means the exact
        # final slug length isn't known until this dialog shows it.
        addr_input = dialog.locator("input").first
        if slug:
            addr_input.click()
            page.keyboard.press("Control+A")
            page.keyboard.type(slug.strip()[:30])
            page.wait_for_timeout(800)
        else:
            current_addr = addr_input.input_value()
            if len(current_addr) > 30:
                addr_input.click()
                page.keyboard.press("Control+A")
                page.keyboard.type(current_addr[:30])
                page.wait_for_timeout(800)

        confirm_btn = dialog.get_by_text("Publish", exact=True).last
        # Retry the confirm click - even after the autosave wait above, the
        # button can still take a moment to become enabled once the dialog
        # itself finishes rendering.
        last_err = None
        for _ in range(4):
            try:
                confirm_btn.click(timeout=4000)
                last_err = None
                break
            except Exception as e:
                last_err = e
                page.wait_for_timeout(1500)
        if last_err:
            raise last_err
        page.wait_for_timeout(3000)
        progress({"type": "info", "message": "Site published."})
        return True
    except Exception as e:
        progress({"type": "info", "message": f"publish failed (non-fatal, site left as draft): {e}"})
        return False


def get_published_url(page, progress=noop_progress):
    """Captures the actual PUBLIC url (https://sites.google.com/view/...)
    after publish_site() has already succeeded - Hamdan, 2026-08-20: "jo
    post ka link do humne yeh links index karwane hai... site:(url) add
    kar dena taake pata chal jaye [indexed hua ya nahi]" - checking Google
    indexing needs the real PUBLIC url, not the editor url (page.url,
    requires login, isn't what Google's crawler sees) this tool otherwise
    has on hand.

    Uses the toolbar's "Publish options" dropdown (confirmed live via a
    DOM button-label dump earlier this session: a small icon next to the
    main Publish button, separate from it, with aria-label "Publish
    options") - it has a "View published site" entry that opens the live
    page in a new tab.

    UNVERIFIED (2026-08-20): the exact "View published site" label text
    hasn't been confirmed live yet (Chrome/CDP wasn't reachable when this
    was written) - first real run should confirm/fix it if Sites uses
    different wording. Non-fatal either way: returns None on any failure
    rather than breaking the rest of the build."""
    try:
        page.get_by_role("button", name="Publish options", exact=True).first.click(timeout=5000)
        page.wait_for_timeout(500)
        with page.context.expect_page(timeout=8000) as new_page_info:
            page.get_by_text("View published site", exact=True).first.click(timeout=5000)
        new_page = new_page_info.value
        new_page.wait_for_load_state("domcontentloaded", timeout=8000)
        url = new_page.url
        new_page.close()
        page.keyboard.press("Escape")
        return url
    except Exception as e:
        progress({"type": "info", "message": f"published-site url capture failed (non-fatal): {e}"})
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        return None


# ---------------------------------------------------------------------------
# Top-level build
# ---------------------------------------------------------------------------

def build_site(site_name, blocks, city=None, theme=None, widen_title=False, slug=None, progress=noop_progress, cdp_url="http://localhost:9222"):
    """blocks: the ordered list produced by core.scrape_google_site() (or
    hand-built the same shape for AI-generated/find-replace modes). The
    first block must be {"type": "banner", ...}; everything after is
    inserted in order, whatever mix of text/image_grid/button it is.

    slug: optional manual web-address/URL (Hamdan wants direct control
    over this, not just the auto-derived-from-site-name one) - passed
    through to publish_site() unchanged.

    Publishes the site at the end (2026-08-19, Hamdan: sites should go
    live, not sit as drafts). Returns (editor_url, published_url) -
    published_url (the real public https://sites.google.com/view/... url,
    2026-08-20: needed for Google `site:` indexing checks) is None if
    publish failed or the url capture itself failed non-fatally.
    """
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0]
        page = context.new_page()

        progress({"type": "info", "message": "Opening blank site template..."})
        page.goto("https://sites.google.com/new", timeout=60000)
        page.wait_for_timeout(3000)
        # Screenshot-confirmed live (2026-08-20, Hamdan): this page
        # auto-scrolls itself down after load (toward "Recent sites"),
        # pushing the "Blank site" tile up out of view - explicitly
        # resetting scroll to the top first, rather than trusting the
        # click below to scroll it back into view on its own, removes any
        # dependency on exactly how/when that auto-scroll happens.
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(500)
        # Click the tile's own role="option" ancestor directly, not a
        # fixed pixel offset above the "Blank site" caption text - Hamdan
        # (2026-08-20): this page's own layout shifts between loads
        # (varying amount of "Recent sites" content etc. changes where the
        # template row sits), which a hardcoded "-50px from the label"
        # click can miss entirely on a load where the tile's thumbnail is
        # a different height than usual. The real clickable element is a
        # div[role="option"] ancestor of the label (confirmed live via DOM
        # walk) - clicking that directly is immune to any such shift, and
        # Playwright's own click() scrolls its target into view first if
        # needed (unlike the old raw mouse.click(x, y) coordinate click).
        blank_label = page.get_by_text("Blank site", exact=True).first
        blank_tile = blank_label.locator("xpath=ancestor::div[@role='option'][1]")
        if blank_tile.count() > 0:
            blank_tile.first.scroll_into_view_if_needed(timeout=5000)
            blank_tile.first.click(timeout=5000)
        else:
            blank_label.scroll_into_view_if_needed(timeout=5000)
            box = blank_label.bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] - 50)

        # Confirm the click actually did something - not still sitting on
        # the gallery page with nothing happening, which is exactly what
        # Hamdan's screenshot showed (an auto-scroll had pushed the tile
        # out from under the click). If "Site name" hasn't shown up
        # shortly, retry the click once (force=True, in case the first
        # click's target was subtly wrong/covered) rather than silently
        # burning the full 30s wait further down for a click that never
        # actually landed.
        try:
            page.locator("input[aria-label='Site name']").wait_for(state="visible", timeout=8000)
        except Exception:
            progress({"type": "info", "message": "Blank site click didn't seem to land - retrying..."})
            page.evaluate("() => window.scrollTo(0, 0)")
            page.wait_for_timeout(500)
            blank_label = page.get_by_text("Blank site", exact=True).first
            blank_tile = blank_label.locator("xpath=ancestor::div[@role='option'][1]")
            if blank_tile.count() > 0:
                blank_tile.first.click(timeout=5000, force=True)
            else:
                box = blank_label.bounding_box()
                page.mouse.click(box["x"] + box["width"] / 2, box["y"] - 50)
            page.wait_for_timeout(2000)
        # A brand-new site's backend init (Drive file allocation, editing
        # session setup) doesn't always finish within a fixed wait -
        # confirmed live (2026-08-20) it occasionally left BOTH the page
        # title AND the first text box unable to receive any typed text at
        # all several seconds later. Waiting for the Site name input to
        # actually be visible (not just a flat sleep) gives it as long as
        # it genuinely needs instead of a guess.
        page.wait_for_timeout(5000)
        try:
            page.locator("input[aria-label='Site name']").wait_for(state="visible", timeout=15000)
        except Exception:
            pass

        progress({"type": "info", "message": "Setting site name..."})
        page.locator("input[aria-label='Site name']").click()
        page.locator("input[aria-label='Site name']").fill(site_name)
        page.keyboard.press("Tab")
        page.wait_for_timeout(1000)

        if theme:
            progress({"type": "info", "message": f"Applying theme: {theme}..."})
            set_theme(page, theme, progress=progress)

        banner = blocks[0] if blocks and blocks[0].get("type") == "banner" else {"title": site_name, "image": None}
        title = banner.get("title") or site_name

        if widen_title:
            # Widened HERE, while the title box still holds the short
            # "Your page title" placeholder, NOT after typing the real
            # (possibly long) title into it - Hamdan, 2026-08-20: "title
            # long hona ki wajah sa wo title ko full width nai kr pata
            # hai, isliye title add karne sa pehle hi usa full width kr
            # diya karo". Matches what was independently seen live the
            # same day: a long title wraps to multiple lines, and its
            # resize handles end up sitting right where the wrapped TEXT
            # also is, so a mousedown aimed at the handle can land on the
            # text instead and drag a text selection around rather than
            # resizing anything. The short placeholder doesn't wrap, so
            # its handles sit cleanly away from any text - once the box
            # itself is widened, typing the real (long) title into it
            # just wraps within the already-wide container instead of
            # needing to widen a box that's already crowded with wrapped
            # text.
            try:
                page.locator(".C9DxTc").first.click(timeout=3000, force=True)
                page.wait_for_timeout(400)
                widen_selected_block(page)
                page.keyboard.press("Escape")
                page.wait_for_timeout(400)
            except Exception as e:
                progress({"type": "info", "message": f"pre-widen title failed (non-fatal): {e}"})

        progress({"type": "info", "message": "Setting page title..."})
        title_el = page.get_by_text("Your page title", exact=True)
        # Always type() here, never _type_fast()/insert_text() - confirmed
        # live (2026-08-20), isolated from every other step, that
        # insert_text() landing THIS EARLY (right after a brand-new site's
        # "Blank site" creation) silently no-ops even when the click right
        # before it succeeded and the field is visibly focused - a plain
        # type() call in the exact same spot lands every time. type()
        # dispatches real keydown events through Chrome's normal input
        # pipeline rather than the CDP Input.insertText command, which
        # seems to be what tolerates the page still settling. The title is
        # short anyway, so there's no real speed cost to paying for
        # reliability here specifically. Retried up to 3 times regardless,
        # in case the settling window is simply longer than usual.
        for attempt in range(3):
            if page.get_by_text("Your page title", exact=True).count() == 0:
                break
            title_el.click()
            page.wait_for_timeout(300)
            page.keyboard.press("Control+A")
            _type_reliable(page, title)
            page.wait_for_timeout(500 + attempt * 1000)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        try:
            snackbar_container = page.locator("text=Visit template gallery").locator("xpath=../..")
            snackbar_container.locator("[aria-label='Close']").click(timeout=3000)
            page.wait_for_timeout(500)
        except Exception:
            pass
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        if banner.get("image"):
            try:
                progress({"type": "info", "message": "Uploading banner image..."})
                local_banner = download_to_local(banner["image"])
                page.mouse.move(550, 250)
                page.wait_for_timeout(500)
                page.get_by_text("Image", exact=True).first.click()
                page.wait_for_timeout(800)
                with page.expect_file_chooser() as fc_info:
                    click_visible_text(page, "Upload", exact=True)
                fc_info.value.set_files(local_banner)
                page.wait_for_timeout(3500)
                shot(page, "final_banner_uploaded.png")
            except Exception as e:
                progress({"type": "info", "message": f"banner upload failed (non-fatal): {e}"})
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)

        first_text_used = False
        # Tracks the bottom edge of the block that was just inserted, when
        # known precisely (currently only image_text reports it) - used to
        # tell a following standalone button where it's actually supposed
        # to land, since Sites was confirmed live to sometimes insert it far
        # down the page instead. Reset to None for any other block type
        # since we don't have a precise position for those yet.
        last_block_bottom_hint = None
        for i, block in enumerate(blocks[1:], 1):
            btype = block.get("type")
            try:
                if btype == "text":
                    content = (block.get("content") or "").strip()
                    if not content:
                        continue
                    progress({"type": "info", "message": f"Inserting text block {i}..."})
                    if not first_text_used:
                        insert_first_text_block(page, content)
                        first_text_used = True
                    else:
                        insert_text_box(page, content)
                    last_block_bottom_hint = None
                elif btype == "image_grid":
                    images = block.get("images") or []
                    if not images:
                        continue
                    progress({"type": "info", "message": f"Inserting {len(images)} image(s)..."})
                    insert_image_grid(page, images, progress=progress)
                    if block.get("full_width"):
                        widen_last_inserted_image(page, progress=progress)
                    last_block_bottom_hint = None
                elif btype == "image_text":
                    image_ref = block.get("image")
                    content = (block.get("content") or "").strip()
                    caption = (block.get("caption") or "").strip()
                    if not image_ref and not content and not caption:
                        continue
                    progress({"type": "info", "message": f"Inserting image+text block {i}..."})
                    local_image = download_to_local(image_ref) if image_ref else None
                    result = insert_image_text_row(page, local_image, content, caption=caption)
                    last_block_bottom_hint = result if isinstance(result, (int, float)) else None
                elif btype == "button":
                    label, href = block.get("label"), block.get("href")
                    if not label or not href:
                        progress({"type": "info", "message": f"skipping button block with no resolved link: {label}"})
                        continue
                    is_header_button = bool(block.get("drag_into_header"))
                    expected_y = None
                    before_overlays = []
                    if not is_header_button:
                        expected_y = last_block_bottom_hint if last_block_bottom_hint is not None else _content_bottom(page)
                        # Snapshotted BEFORE insert so the just-inserted
                        # button can be told apart from an existing one with
                        # the SAME label (e.g. a header "WhatsApp Now") by
                        # position-diff, not by text search - see
                        # _all_overlays_for_label's docstring for why a
                        # plain label lookup is unsafe here.
                        before_overlays = _all_overlays_for_label(page, label)
                    last_block_bottom_hint = None
                    progress({"type": "info", "message": f"Inserting button: {label}"})
                    insert_button(page, label, href)
                    if is_header_button:
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(400)
                        drag_button_into_header(page, label, progress=progress)
                    else:
                        # A second button with the same label as an existing
                        # one (e.g. a header "WhatsApp Now" plus a later
                        # standalone one) was confirmed live to sometimes get
                        # inserted by Sites far down the page instead of
                        # right after the last block - reposition it back
                        # using where the canvas's last block was BEFORE
                        # this insert (position-diffed against the label's
                        # other occurrence(s), never a plain text search -
                        # see _all_overlays_for_label's docstring for why).
                        #
                        # NOTE: this does NOT also widen the button to full
                        # width. Confirmed live (2026-08-16) that's unsafe
                        # for a Button block specifically: unlike the H1
                        # title/Map (which have real resize handles),
                        # clicking a standalone button and running
                        # widen_selected_block grabs what turns out to be a
                        # REORDER handle, not a resize one - it silently
                        # drags the whole block to a new position instead of
                        # widening it (reproduced 3 separate times with 3
                        # different click strategies, all selected the
                        # block correctly per Playwright/DOM state but the
                        # resulting drag still reordered rather than
                        # resized). Left at default width until a real
                        # width control for buttons (e.g. a toolbar
                        # alignment option, if Sites has one) is found -
                        # do not re-add a drag-based widen here.
                        try:
                            after_overlays = _all_overlays_for_label(page, label)
                            overlay = _new_overlay(before_overlays, after_overlays)
                            if overlay and expected_y is not None and overlay["top"] > expected_y + 280:
                                fx, fy = overlay["left"] + overlay["w"] / 2, overlay["top"] + overlay["h"] / 2
                                tx, ty = fx, expected_y + 30
                                _slow_drag(page, fx, fy, tx, ty)
                                progress({"type": "info", "message": f"'{label}' repositioned (Sites inserted it far from its slot)."})
                        except Exception as e:
                            progress({"type": "info", "message": f"reposition button '{label}' failed (non-fatal): {e}"})
            except Exception as e:
                progress({"type": "info", "message": f"block {i} ({btype}) failed (non-fatal): {e}"})
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)

        if city:
            progress({"type": "info", "message": f"Inserting map for {city}..."})
            insert_map(page, city, progress=progress)
            shot(page, "final_map_placed.png")

        editor_url = page.url
        published_url = None
        if publish_site(page, slug=slug, progress=progress):
            published_url = get_published_url(page, progress=progress)
        progress({"type": "info", "message": "DONE."})
        page.close()
        return editor_url, published_url
