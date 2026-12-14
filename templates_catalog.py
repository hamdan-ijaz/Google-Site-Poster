"""
Fixed OUTPUT template shapes for Post to Post mode.

Why this exists: core.scrape_google_site() only preserves content TYPE and
ORDER from the source link (whatever mix of banner/text/image_grid/button it
happens to have) - it does not preserve exact visual arrangement (e.g. an
image sitting side-by-side with a paragraph). Client-facing form now lets
the user pick one of a fixed set of OUTPUT layouts up front; whatever the
source link's raw content is gets redistributed ("mapped") into that fixed
shape, so every post built from a given template always comes out the same
structural shape regardless of what the source page's own layout was.

A template is just an ordered list of slots. Slot roles:
    banner        - page title + header image (always first, matches
                    site_builder's assumption that blocks[0] is the banner)
    call_button   - CTA button using call_number, tel: link
    whatsapp_button - CTA button using whatsapp_number, wa.me link
    image_text    - 2-column: one image left, one short text block right
    image_grid    - N-image row (count given per slot)
    single_image  - one standalone image, pulled from the same image pool
                    right after whatever image_grid slot came before it
                    (template_1's reference source always has a distinct
                    "WhatsApp" graphic as the 4th scraped image, right
                    after its first 3 - see project memory)
    content       - the main/remaining body text
    (map is NOT a slot here - site_builder.build_site() already appends it
    automatically at the very end whenever a city is passed in)

A template with "simple": True (template_2) skips the slot/pool system
entirely and goes through _map_simple_template() instead - see its
docstring. That shape doesn't fit the pool-redistribution model at all:
it needs to preserve the source's original text/image interleaving order
in the body (not regroup into fixed-size image rows), and needs to peel
MULTIPLE leading headings off the front into one multi-line banner title
rather than just the first.
"""

import core

TEMPLATES = {
    "template_1": {
        "id": "template_1",
        "label": "Template 1",
        "theme": "Diplomat",
        "banner_image": False,
        "widen_title": True,
        "slots": [
            {"role": "banner"},
            {"role": "call_button", "drag_into_header": True},
            {"role": "whatsapp_button", "drag_into_header": True},
            {"role": "image_text", "title_source": "title", "caption_source": "heading"},
            {"role": "image_grid", "count": 3},
            {"role": "single_image"},
            {"role": "content"},
        ],
    },
    # Hamdan (2026-08-18): every post regardless of source link should
    # reduce to this same simple shape - site name + banner (title(s) +
    # 2 mandatory call/whatsapp buttons in the header) + all remaining
    # body content (headings styled, any of the SOURCE's own buttons
    # dropped) + map. Doesn't care what the source's own layout/grids/
    # button count was - see _map_simple_template(). No banner image
    # (2026-08-19: "banner per koi img nai chahiye, sirf theme Diplomat
    # use karna har post ke liye") - the Diplomat theme's own background
    # is used instead of an uploaded photo.
    # widen_title: True (2026-08-19) - "banner title ko left/right se
    # pakad kar drag karo, full width ho jayega" - same drag-to-full-width
    # site_builder already does for template_1's title, reused here.
    "template_2": {"id": "template_2", "label": "Template 2 (Simple)", "simple": True, "theme": "Diplomat", "widen_title": True},
    # template_3..template_5: not described yet - selecting these currently
    # falls back to passing the scraped blocks through unchanged (original
    # document order), same as if no template were selected at all. Replace
    # each with a real "slots" list (same shape as template_1 above) once
    # its layout is described.
    "template_3": {"id": "template_3", "label": "Template 3", "slots": None},
    "template_4": {"id": "template_4", "label": "Template 4", "slots": None},
    "template_5": {"id": "template_5", "label": "Template 5", "slots": None},
}


def _normalize_caption(s):
    return (s or "").replace("\xa0", " ").strip()


def _collect_pools(blocks):
    """Splits a scraped/generic block list into flat pools by kind, in
    document order, so slots can pull from them one at a time. The banner
    block is kept separate since it's handled specially (always slot 0).

    Text blocks whose content exactly echoes a scraped button's own label
    (e.g. a "WhatsApp Now" caption sitting right next to the real WhatsApp
    button on the source page) are dropped from the texts pool entirely -
    confirmed live (2026-08-17) these are the source page's own leftover
    button captions, not real content, and letting them through made a
    dead "Call Now" show up as image_text's second title / inside the
    content body, with no real link (this template already inserts its
    own working call/whatsapp buttons from call_number/whatsapp_number)."""
    banner = next((b for b in blocks if b.get("type") == "banner"), {"title": None, "image": None})
    button_labels = {
        _normalize_caption(b.get("label"))
        for b in blocks if b.get("type") == "button" and b.get("label")
    }
    images = []
    texts = []
    for b in blocks:
        if b.get("type") == "image_grid":
            images.extend(b.get("images") or [])
        elif b.get("type") == "text" and (b.get("content") or "").strip():
            content = b["content"].strip()
            if _normalize_caption(content) in button_labels:
                continue
            texts.append(content)
    return banner, images, texts


def _map_simple_template(blocks, call_number=None, whatsapp_number=None, fallback_title=None):
    """Hamdan's "every post, same simple shape" template (2026-08-18,
    corrected 2026-08-19 - body is TEXT ONLY no images, AND banner has NO
    image either, just the Diplomat theme background): banner (ALL of
    the source's leading title-like headings joined into one banner
    title, or fallback_title if the source had none at all) -> our own
    mandatory call/whatsapp buttons dragged into the header -> the
    source's remaining TEXT
    content in original order (headings still "## "/"### " prefixed so
    site_builder styles them properly) - the source's own button blocks
    AND any image_grid blocks are both dropped entirely. We only ever
    want our 2 header buttons (never whatever CTAs the source page had,
    no matter how many) and text-only body content, no matter how many
    images the source had.

    Deliberately does NOT use the pool/slot system the other templates
    use - that regroups images into fixed-size rows, which doesn't matter
    here since images are dropped anyway, but it also loses the original
    paragraph/heading ORDER of the text itself, which IS wanted
    ("banner ke niche sara content, jaisa hai waisa hi" - everything
    below the banner, as-is, in its original order)."""
    banner = blocks[0] if blocks and blocks[0].get("type") == "banner" else {"title": None, "image": None}
    rest = blocks[1:]

    button_labels = {
        _normalize_caption(b.get("label"))
        for b in blocks if b.get("type") == "button" and b.get("label")
    }

    # Any short (<=6 word) standalone line that's just a CTA phrase gets
    # dropped too, not only ones matching a button's EXACT label -
    # confirmed live (2026-08-19, Hamdan flagged a stray "WhatsApp" word
    # showing up in the body) a source can have a bare "WhatsApp" caption
    # near a button that doesn't exactly match that button's own label.
    CTA_WORDS = ("whatsapp", "call now", "call us", "contact us", "message us", "chat now")

    def _is_bare_cta_line(text):
        norm = _normalize_caption(text).lower()
        if not norm or len(norm.split()) > 6:
            return False
        return any(w in norm for w in CTA_WORDS)

    def is_noise_para(text):
        return _normalize_caption(text) in button_labels or _is_bare_cta_line(text)

    # Hamdan, 2026-08-20 (real-world source test): some sites style their
    # in-body headings as plain paragraphs too - no "## "/"### " prefix at
    # all, nothing for site_builder's heading styling to key off of. His
    # fix: any body line under 19 words is short enough to plausibly BE a
    # heading, so tag it as one (unless already tagged) rather than
    # requiring an explicit prefix.
    #
    # Word count alone was too blunt though - confirmed live (2026-08-20)
    # it was ALSO promoting ordinary short body sentences ("We offer
    # professional services to every customer with fast turnaround and
    # friendly staff.", 14 words) into full heading styling, which is
    # exactly the "content scraping wrong" look Hamdan flagged next. A
    # real heading essentially never ends in sentence punctuation; an
    # ordinary sentence almost always does - cheap, reliable signal to
    # tell the two apart without needing a real heading tag at all.
    HEADING_WORD_LIMIT = 19
    SENTENCE_END = (".", "!", "?")

    def _tag_heading(text):
        if text.startswith("## ") or text.startswith("### "):
            return text
        stripped_text = text.strip()
        words = stripped_text.split()
        if 0 < len(words) < HEADING_WORD_LIMIT and not stripped_text.endswith(SENTENCE_END):
            return f"### {text}"
        return text

    def _is_heading_line(text):
        return text.startswith("## ") or text.startswith("### ")

    def _group_body_paragraphs(paragraphs):
        """One single shared box for ALL body content, headings included
        (2026-08-20, Hamdan: "har ek paragraph ya text ke liye alag
        textbox add kar raha hai jab ke ek textbox se kaam ho sakta hai" -
        a separate box per heading was overkill; site_builder now applies
        heading styling to just that LINE within the one shared box
        instead of needing its own box to select the whole thing)."""
        return [list(paragraphs)] if paragraphs else []

    # Flattened to PARAGRAPH granularity, not left at block granularity -
    # confirmed live (2026-08-19, Hamdan flagged a stray "WhatsApp Now"
    # leaking into the body AND real headings never reaching the banner):
    # the scraper's _group_into_blocks can merge a source's own CTA
    # caption into the SAME text block as the real heading(s) right after
    # it (one merged block: "WhatsApp Now\n\n### Real Heading\n\n### ...")
    # since both are just consecutive paragraph/heading entries to it.
    # Checking noise/heading-ness on that whole multi-paragraph block at
    # once made it look like ordinary multi-line body content - neither
    # noise (too long) nor heading-only (more than one line) - so the
    # title-peeling loop stopped immediately and dumped the entire merged
    # block, CTA caption included, into the body untouched. Splitting
    # every text block into its own paragraphs up front, and processing
    # each one independently, fixes both problems at once.
    flat = []
    for b in rest:
        if b.get("type") == "button":
            flat.append(("button", b.get("label")))
        elif b.get("type") == "text":
            for para in (b.get("content") or "").split("\n\n"):
                para = para.strip()
                if para:
                    flat.append(("para", para))
        # image_grid (and anything else) dropped entirely - body is text-only.

    # Hamdan, 2026-08-20: after several rounds of DOM-tag heuristics
    # (h1-h6, <span>, <p>, role="banner" exclusions, dedup, placeholder-
    # text filters...) still missing real-world sources that mark their
    # title/headings up some other way, his own call was blunter and more
    # robust - "muja chahiye automation hi hai bas isa pata ho kaha banner
    # title hai kisko heading banana hai chahe grok api sa kar lo" (I just
    # need it to KNOW where the banner title is and what should become a
    # heading - Grok can do that part). Grok reads the plain scraped TEXT
    # and judges semantically, sidestepping DOM markup entirely - it
    # doesn't matter what tag a source used, only what the text looks
    # like. Falls back to the old prefix/CTA-noise peel + word-count/
    # punctuation heuristic (still defined above) only if the AI call
    # itself fails (no API key, network error) - not merely because it
    # found zero headings, which is a legitimate judgment to trust.
    all_paragraphs = [val for kind, val in flat if kind == "para" and not is_noise_para(val)]
    ai_title, ai_title_idx, ai_heading_indices, ai_ok = core.ai_identify_title_and_headings(
        banner.get("title"), all_paragraphs,
    )
    print(f"   [title-detect] DOM candidate={banner.get('title')!r} ai_ok={ai_ok} "
          f"ai_title={ai_title!r} ai_title_idx={ai_title_idx} heading_indices={ai_heading_indices}")

    if ai_ok:
        titles = [ai_title] if ai_title else ([fallback_title] if fallback_title else [])
        body_paragraphs = [
            (val if _is_heading_line(val) else f"### {val}") if idx in ai_heading_indices else val
            for idx, val in enumerate(all_paragraphs)
            if idx != ai_title_idx
        ]
    else:
        # Peel leading heading-only paragraphs (skipping over buttons in
        # between - real header elements, never part of the source's own
        # content) into the banner's title list, stopping at the first
        # paragraph that's either real body content OR CTA noise.
        titles = [banner.get("title")] if banner.get("title") else []
        i = 0
        while i < len(flat):
            kind, val = flat[i]
            if kind == "button":
                i += 1
                continue
            if is_noise_para(val):
                break
            if val.startswith("## ") or val.startswith("### "):
                titles.append(val.lstrip("#").strip())
                i += 1
                continue
            break
        if not titles and fallback_title:
            titles = [fallback_title]
        body_paragraphs = [
            _tag_heading(val) for kind, val in flat[i:] if kind == "para" and not is_noise_para(val)
        ]

    # No banner image - the Diplomat theme's own background is used
    # instead (Hamdan, 2026-08-19).
    out = [{"type": "banner", "title": " | ".join(t for t in titles if t), "image": None}]

    if call_number:
        out.append({"type": "button", "label": "Call Now", "href": f"tel:{call_number}", "drag_into_header": True})
    if whatsapp_number:
        out.append({"type": "button", "label": "WhatsApp Now", "href": f"https://wa.me/{whatsapp_number}", "drag_into_header": True})

    # Body is TEXT ONLY (Hamdan, 2026-08-19: "body main sirf content chahiye
    # mujhe or kuch nai"). Ordinary paragraphs are still merged into shared
    # boxes (confirmed live 2026-08-19: a source "section" otherwise caused
    # a whole extra textbox nobody wanted) - only heading lines break out
    # into their own solo box via _group_body_paragraphs, so they're each
    # eligible for the distinct heading styling site_builder applies.
    for group in _group_body_paragraphs(body_paragraphs):
        out.append({"type": "text", "content": "\n\n".join(group)})

    return out


def map_to_template(blocks, template_id, call_number=None, whatsapp_number=None, client_images=None, fallback_title=None):
    """Redistributes a generic scraped block list into the given template's
    fixed slot order. Returns a new block list ready for site_builder.build_site().

    If the template isn't defined yet (slots is None) or template_id doesn't
    match any known template, returns `blocks` unchanged - same behavior as
    before templates existed.

    client_images: optional list of local file paths the CLIENT uploaded via
    the form (a separate pool from whatever images the source link itself
    had) - used ONLY for image_grid slots, not image_text (Hamdan: the grid
    of 3 images is always client-supplied per post, since the source post's
    own images usually aren't the right ones/right count for that slot).
    When not given, image_grid falls back to the scraped source's own image
    pool, same as before this existed.

    fallback_title: only used by a "simple" template (template_2) - the
    title to give a post whose source had no heading at all.
    """
    template = TEMPLATES.get(template_id)
    if not template:
        return list(blocks)
    if template.get("simple"):
        return _map_simple_template(
            blocks, call_number=call_number, whatsapp_number=whatsapp_number, fallback_title=fallback_title,
        )
    if not template.get("slots"):
        return list(blocks)

    banner, images, texts = _collect_pools(blocks)
    banner_image = banner.get("image") if template.get("banner_image", True) else None
    image_i, text_i = 0, 0
    grid_images = list(client_images) if client_images else None
    grid_image_i = 0
    # A `single_image` slot is meant for one specific trailing graphic
    # (e.g. template_1's "WhatsApp" banner image) that always comes LAST
    # in the scraped image pool - reserved up front, before image_grid
    # draws from the FRONT of the same pool, so it's never accidentally
    # swallowed there. Confirmed live (2026-08-17): without this, the
    # WhatsApp graphic silently became the grid's 3rd photo instead of
    # getting its own block.
    #
    # Only reserved when the pool has MORE images than the image_grid
    # slot(s) actually need - NOT unconditionally on "is there a
    # single_image slot at all". Hamdan flagged (2026-08-18) that this
    # template gets reused for other businesses' source links (a dentist,
    # etc.) that won't all happen to have a trailing WhatsApp-style
    # graphic like this one reference site did - unconditionally popping
    # the last image would, for one of those, steal a genuine content
    # photo the grid needed and blow it up to full width as if it were a
    # WhatsApp graphic. If there's no real surplus, the single_image slot
    # is just skipped (silently, same as the "if reserved_single_image is
    # not None" no-op it already falls through to) rather than guessing.
    reserved_single_image = None
    if images and any(s.get("role") == "single_image" for s in template["slots"]):
        grid_demand = 0 if grid_images is not None else sum(
            s.get("count", 3) for s in template["slots"] if s.get("role") == "image_grid"
        )
        if len(images) > grid_demand:
            reserved_single_image = images.pop()
    out = [{"type": "banner", "title": banner.get("title"), "image": banner_image}]

    for slot in template["slots"]:
        role = slot["role"]
        if role == "banner":
            continue  # already emitted above
        elif role == "call_button":
            if call_number:
                b = {"type": "button", "label": "Call Now", "href": f"tel:{call_number}"}
                if slot.get("drag_into_header"):
                    b["drag_into_header"] = True
                out.append(b)
        elif role == "whatsapp_button":
            if whatsapp_number:
                b = {"type": "button", "label": "WhatsApp Now", "href": f"https://wa.me/{whatsapp_number}"}
                if slot.get("drag_into_header"):
                    b["drag_into_header"] = True
                out.append(b)
        elif role == "image_text":
            # Reuses the scraped BANNER's own photo rather than drawing
            # from the same `images` pool as the image_grid slot -
            # confirmed live (2026-08-17) that pulling from the shared
            # pool here shifted every later index by one, so the
            # image_grid slot only ever got 2 of its requested 3 images.
            # template_1 already sets banner_image=False (that photo isn't
            # used for the header itself), so it's otherwise unused.
            image = banner.get("image")

            def _resolve(source):
                nonlocal text_i
                if source == "title":
                    return banner.get("title")
                if source == "content":
                    t = texts[text_i] if text_i < len(texts) else None
                    if t is not None:
                        text_i += 1
                    return t
                if source == "heading":
                    # Pulls just the FIRST short line/heading out of the
                    # next text block - not the whole paragraph-length
                    # block - since this slot is meant to hold a second
                    # short TITLE next to the banner's own, not body copy
                    # (Hamdan: "yahan sirf 2 titles aayenge"). The rest of
                    # that block's text is left in place (not consumed) so
                    # the later "content" slot still gets it in full.
                    if text_i < len(texts):
                        paragraphs = texts[text_i].split("\n\n")
                        first = paragraphs[0].strip().lstrip("#").strip()
                        remainder = "\n\n".join(p for p in paragraphs[1:] if p.strip())
                        if remainder:
                            texts[text_i] = remainder
                        else:
                            text_i += 1
                        return first
                    return None
                return None

            title_text = _resolve(slot.get("title_source", "title"))
            caption_text = _resolve(slot.get("caption_source"))
            if image or title_text or caption_text:
                out.append({
                    "type": "image_text", "image": image,
                    "content": title_text or "", "caption": caption_text or "",
                })
        elif role == "image_grid":
            count = slot.get("count", 3)
            if grid_images is not None:
                chunk = grid_images[grid_image_i:grid_image_i + count]
                grid_image_i += len(chunk)
            else:
                chunk = images[image_i:image_i + count]
                image_i += len(chunk)
            if chunk:
                out.append({"type": "image_grid", "images": chunk})
        elif role == "single_image":
            if reserved_single_image is not None:
                out.append({"type": "image_grid", "images": [reserved_single_image], "full_width": True})
        elif role == "content":
            remaining = texts[text_i:]
            text_i = len(texts)
            if remaining:
                out.append({"type": "text", "content": "\n\n".join(remaining)})

    # Anything left over that the fixed slots didn't consume (extra images
    # or extra text sections) is appended at the end rather than silently
    # dropped - matches the rest of this project's "never lose content"
    # convention (see core.scrape_google_site docstring).
    leftover_images = images[image_i:]
    if leftover_images:
        out.append({"type": "image_grid", "images": leftover_images})
    leftover_texts = texts[text_i:]
    if leftover_texts:
        out.append({"type": "text", "content": "\n\n".join(leftover_texts)})

    return out
