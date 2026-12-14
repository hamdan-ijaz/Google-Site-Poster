"""
The 3 run modes, each callable from the Flask app (app.py) or directly.
Every function takes a `progress` callback (event dict -> None, same
SSE-friendly shape as firstpost) and writes its own `<mode>_links.txt` in
out_dir via core.append_links_file. Each published post is also submitted
for Google indexing immediately (core.submit_links_for_indexing, ported
from firstpost's gooindex.com integration) and the consolidated
all_links.html/indexing_check.html reports are regenerated automatically
at the end of every run (_refresh_reports) - no separate manual step.

- run_post_to_post: ONE source Google Site link + ONE free-text prompt +
  a LIST of cities -> one new site per city, each localized from the same
  scraped template. (This is the "twist" - not firstpost's City Wise mode,
  which is the opposite shape: many links -> one city.)
- run_ai_generated: no source link - Grok writes each post from a topic.
- run_find_replace: ONE source link, scraped once as a template, then a
  client-defined list of {search, values[]} fields applied per slug -
  deterministic, no AI rewriting.
"""

import os
import webbrowser

import core
import site_builder
import templates_catalog

# Mirrors app.py's HOST env var: only auto-open a browser tab/file for
# Hamdan's own local runs and the client .exe (both always HOST=127.0.0.1).
# On a real server (HOST=0.0.0.0) there's no local desktop browser for
# this to open, so it's skipped there.
_LOCAL_MODE = os.getenv("HOST", "127.0.0.1") in ("127.0.0.1", "localhost")


def _open_local(path):
    if not _LOCAL_MODE:
        return
    try:
        webbrowser.open(path)
    except Exception:
        pass


def _index_now(published_url, title, progress):
    # Hamdan, 2026-08-24: "direct post hona ke baad link index kar de" -
    # submitted to gooindex.com right here, per post, instead of a
    # separate manual "Index Now" batch button (removed from the UI).
    if not published_url:
        return
    core.submit_links_for_indexing([published_url], progress=progress, title=title)


def _site_name_for(manual_name, fallback):
    # Takes the manual site-NAME override (raw, human-readable), never a
    # URL slug - confirmed live (2026-08-20, Hamdan: the displayed site
    # name was showing his typed web-address/slug text instead of the
    # actual title) this used to be called with the computed `slug`
    # variable, which is ALWAYS non-empty (it's unconditionally built via
    # core.unique_slug for the URL) - so the "fallback to the real title"
    # branch could never fire, and the slug always won even when it was
    # just the URL-safe text, not a real name.
    return (manual_name or fallback or "Untitled Post").strip()[:100]


# Hamdan, 2026-08-20: the whole point of this mode is reusing ONE source
# link across many cities without having to type a prompt every time - an
# empty prompt field falls back to this per city, {city} substituted.
DEFAULT_PROMPT_TEMPLATE = "Change this data for {city}"

# Mirrors app.py's DEFAULT_TEMPLATE_ID (kept separate to avoid jobs.py
# importing app.py) - the one fixed output shape every mode builds into:
# Diplomat theme, full-width title, header CTA buttons, AI-detected
# headings. Used directly by run_ai_generated (2026-08-24) since it has
# no template_id parameter of its own to be passed one.
DEFAULT_TEMPLATE_ID = "template_2"


def run_post_to_post(links, prompt, cities, out_dir, template_id=None, call_number=None, whatsapp_number=None, client_images=None, slugs=None, fallback_title=None, progress=core.noop_progress):
    """Hamdan, 2026-08-25: Post-to-Post needs to work 2 ways without the
    client having to manually repeat values to make counts match:
    1. ONE link + a city LIST - that one source scraped once, localized
       for every city (the original behavior, before the repeater).
    2. MANY links + ONE city/prompt - each link scraped independently and
       localized for that same single target (the repeater's other use
       case: 20 different source posts about Lahore, all rewritten for
       Islamabad).
    3. Equal-length links/cities lists - positional pairing (row i =
       links[i]+cities[i]), the repeater as first built.
    Broadcasts like this (numpy-style: a length-1 list stretches to match
    the other) rather than forcing an exact count match, since forcing it
    would have silently regressed use case 1 - a returning single-link
    user now typing 5 cities would have been told to also somehow supply
    5 links."""
    os.makedirs(out_dir, exist_ok=True)
    links = [l.strip() for l in (links or []) if l and l.strip()]
    cities = [c.strip() for c in (cities or []) if c and c.strip()]
    if not links:
        progress({"type": "error", "message": "Kam az kam ek source link zaroori hai."})
        progress({"type": "summary", "generated": 0})
        return
    if not cities:
        progress({"type": "error", "message": "Kam az kam ek city zaroori hai."})
        progress({"type": "summary", "generated": 0})
        return
    if len(links) == 1 and len(cities) > 1:
        links = links * len(cities)
    elif len(cities) == 1 and len(links) > 1:
        cities = cities * len(links)
    elif len(links) != len(cities):
        progress({
            "type": "error",
            "message": f"Links ({len(links)}) aur cities ({len(cities)}) ki count match honi chahiye - "
                       "ya to ek hi link do (sab cities ke liye reuse hoga), ya ek hi city do (sab links "
                       "us ek city ke liye rewrite honge), ya dono ki count barabar rakho (har line apna jorha).",
        })
        progress({"type": "summary", "generated": 0})
        return
    # Positionally matched to cities, same convention as Find & Replace's
    # slugs - an empty/missing entry for a given index just leaves the
    # slug auto-generated from the title. Site NAME has no manual field
    # at all (Hamdan, 2026-09-04: "sitename scrape karega") - it always
    # comes from the scraped/localized title, same as the other 2 modes.
    slugs = list(slugs or [])

    template_cache = {}

    def get_template_blocks(link):
        if link in template_cache:
            return template_cache[link]
        progress({"type": "info", "message": f"Scraping source post: {link}"})
        try:
            scraped = core.scrape_google_site(link)
        except Exception as e:
            raise RuntimeError(f"Source link scrape nahi ho saka: {e}")
        if not scraped.get("blocks"):
            raise RuntimeError("Source link se koi content nahi mila - link check karein.")

        # Hamdan, 2026-08-20: "content pura scrape nahi kar raha, bohot sa
        # paragraph skip kar raha hai" - printed here (terminal only, not
        # the browser progress stream) so a future report can be
        # diagnosed from exactly what the scraper actually captured.
        print("   [scrape-detect] RAW BLOCKS:")
        for b in scraped["blocks"]:
            print("     ", b)

        title = scraped.get("title") or "Untitled Post"
        sample_text = "\n".join(b.get("content", "") for b in scraped["blocks"] if b.get("type") == "text")[:600]
        progress({"type": "info", "message": "Source city detect ki jaa rahi hai..."})
        old_city = core.identify_old_city(title, sample_text)
        if old_city:
            progress({"type": "info", "message": f"Source city: {old_city}"})
        else:
            progress({"type": "info", "message": "Source city detect nahi hui - har city ke liye AI rewrite use hoga."})

        theme = None
        widen_title = False
        template_def = templates_catalog.TEMPLATES.get(template_id) if template_id else None
        if template_def and (template_def.get("slots") or template_def.get("simple")):
            progress({"type": "info", "message": f"Applying {template_def['label']} layout..."})
            template_blocks = templates_catalog.map_to_template(
                scraped["blocks"], template_id, call_number=call_number, whatsapp_number=whatsapp_number,
                client_images=client_images, fallback_title=fallback_title,
            )
            cta_blocks = []  # already embedded at the right slot positions by map_to_template
            theme = template_def.get("theme")
            widen_title = template_def.get("widen_title", False)
        else:
            template_blocks = scraped["blocks"]
            cta_blocks = core.build_cta_blocks(call_number, whatsapp_number)

        result = (template_blocks, cta_blocks, theme, widen_title, title, old_city)
        template_cache[link] = result
        return result

    generated = []
    published = []
    failed = []
    used_slugs = core.load_used_slugs(out_dir)
    for i, (link, city) in enumerate(zip(links, cities), 1):
        key = f"city-{i}"
        progress({"type": "item_start", "index": i, "total": len(cities), "key": key, "label": city})
        try:
            template_blocks, cta_blocks, theme, widen_title, title, old_city = get_template_blocks(link)
            progress({"type": "item_status", "key": key, "status": "regenerating"})
            city_prompt = (prompt or "").strip() or DEFAULT_PROMPT_TEMPLATE.format(city=city)
            new_blocks = core.localize_blocks_for_city(template_blocks, city_prompt, city, old_city=old_city) + cta_blocks
            for b in new_blocks:
                if b.get("type") == "banner" and b.get("title") and "{city}" in b["title"]:
                    b["title"] = b["title"].replace("{city}", city)
            new_title = next((b.get("title") for b in new_blocks if b.get("type") == "banner"), title)
            # Manual slug field is separate from site name - Hamdan wants
            # direct control over the URL/web-address, not just the
            # displayed site name (2026-08-20).
            manual_slug = (slugs[i - 1] if i - 1 < len(slugs) else "").strip()
            slug = core.unique_slug(
                core.slugify(manual_slug) or core.slugify(new_title) or core.slugify(city),
                used_slugs,
            )

            progress({"type": "item_status", "key": key, "status": "posting"})
            editor_url, published_url = site_builder.build_site(
                site_name=_site_name_for(None, new_title), blocks=new_blocks,
                city=city, theme=theme, widen_title=widen_title,
                slug=(core.slugify(manual_slug) if manual_slug else None), progress=progress,
            )
            generated.append(editor_url)
            if published_url:
                published.append(published_url)
                _index_now(published_url, new_title, progress)
            progress({"type": "item_status", "key": key, "status": "posted", "title": new_title, "url": editor_url})
        except Exception as e:
            progress({"type": "item_failed", "key": key, "error": str(e)})
            failed.append(f"{city} - FAILED: {e}")

    core.append_links_file(out_dir, "post_to_post_links.txt", generated)
    core.append_links_file(out_dir, "published_links.txt", published)
    core.append_links_file(out_dir, "failed_post_links.txt", failed)
    _refresh_reports(out_dir, progress)
    progress({"type": "summary", "generated": len(generated), "failed": len(failed)})


def run_ai_generated(topic, count, words, out_dir, call_number=None, whatsapp_number=None, progress=core.noop_progress):
    os.makedirs(out_dir, exist_ok=True)
    if not core.grok_configured():
        progress({"type": "error", "message": "GROK_API_KEY .env mein set nahi hai."})
        progress({"type": "summary", "generated": 0})
        return

    # Hamdan, 2026-08-24: AI Generated mode used to build its own raw
    # block list and skip templates_catalog entirely - that's why its
    # posts never got the Diplomat theme, never got widen_title, had CTA
    # buttons dumped at the very end instead of the header, and had
    # unreliable headings (depended on Grok choosing to mark "### " itself
    # during generation, which it often didn't for prose-heavy posts).
    # Routing through the SAME template_2 mapping Post to Post/Find &
    # Replace already use fixes all four at once, including real heading
    # detection via core.ai_identify_title_and_headings inside
    # _map_simple_template (Grok judges the FINISHED text semantically,
    # not "did the writer happen to prefix a line with ###").
    template_def = templates_catalog.TEMPLATES[DEFAULT_TEMPLATE_ID]
    theme = template_def.get("theme")
    widen_title = template_def.get("widen_title", False)

    generated = []
    published = []
    failed = []
    # Seeded from every past run's published slugs too, not just this
    # run's - see core.load_used_slugs.
    used_slugs = core.load_used_slugs(out_dir)
    avoid_titles = []
    for i in range(1, count + 1):
        key = f"post-{i}"
        progress({"type": "item_start", "index": i, "total": count, "key": key, "label": f"Post {i}"})
        try:
            progress({"type": "item_status", "key": key, "status": "regenerating"})
            title, content, city = core.generate_post_content(topic, target_words=words, avoid_titles=avoid_titles)
            avoid_titles.append(title)
            content = core.dedupe_paragraphs(core.clean_body(content, strip_headings=True))
            slug = core.unique_slug(core.slugify(title) or core.slugify(topic) or f"post-{i}", used_slugs)

            raw_blocks = [
                {"type": "banner", "title": title, "image": None},
                {"type": "text", "content": content},
            ]
            blocks = templates_catalog.map_to_template(
                raw_blocks, DEFAULT_TEMPLATE_ID, call_number=call_number, whatsapp_number=whatsapp_number,
                fallback_title=title,
            )
            progress({"type": "item_status", "key": key, "status": "posting"})
            editor_url, published_url = site_builder.build_site(
                site_name=_site_name_for(None, title), blocks=blocks, theme=theme, widen_title=widen_title,
                city=city, slug=slug, progress=progress,
            )
            generated.append(editor_url)
            if published_url:
                published.append(published_url)
                _index_now(published_url, title, progress)
            progress({"type": "item_status", "key": key, "status": "posted", "title": title, "url": editor_url})
        except Exception as e:
            progress({"type": "item_failed", "key": key, "error": str(e)})
            failed.append(f"topic: {topic} | {key} - FAILED: {e}")

    core.append_links_file(out_dir, "ai_generated_links.txt", generated)
    core.append_links_file(out_dir, "published_links.txt", published)
    core.append_links_file(out_dir, "failed_post_links.txt", failed)
    _refresh_reports(out_dir, progress)
    progress({"type": "summary", "generated": len(generated), "failed": len(failed)})


def run_find_replace(links, fields, slugs, out_dir, call_number=None, whatsapp_number=None, progress=core.noop_progress):
    """Hamdan, 2026-08-25: `links` positionally paired with `slugs` (row 1
    = links[0]+slugs[0], ...) instead of one shared template link for
    every post. A link repeated across rows is only scraped once
    (scrape_cache). ONE link broadcasts to match however many slugs are
    given (the original "1 template, N named posts" behavior) - not the
    other direction though, unlike run_post_to_post's cities: N links but
    1 slug would mean N posts all fighting over the same URL, which can
    never be right, so that combination is still just an error."""
    os.makedirs(out_dir, exist_ok=True)
    links = [l.strip() for l in (links or []) if l and l.strip()]
    slugs = [s.strip() for s in (slugs or []) if s and s.strip()]
    if not links:
        progress({"type": "error", "message": "Kam az kam ek template link zaroori hai."})
        progress({"type": "summary", "generated": 0})
        return
    if not slugs:
        progress({"type": "error", "message": "Kam az kam ek slug/naam zaroori hai - yehi decide karta hai kitni posts banengi."})
        progress({"type": "summary", "generated": 0})
        return
    if len(links) == 1 and len(slugs) > 1:
        links = links * len(slugs)
    elif len(links) != len(slugs):
        progress({
            "type": "error",
            "message": f"Links ({len(links)}) aur naam/slug ({len(slugs)}) ki count match honi chahiye - "
                       "ya ek hi link do (sab posts ke liye reuse hoga), ya dono ki count barabar rakho.",
        })
        progress({"type": "summary", "generated": 0})
        return

    # Hamdan, 2026-08-24: Find & Replace used to build straight from the
    # raw scraped blocks (whatever layout/images/buttons the SOURCE post
    # happened to have) instead of reshaping into template_2 like the
    # other 2 modes - "isna usa clone karne ki koshish ki hai jab humein
    # content scrape kar ke bas apni post banani hai" (it tried to CLONE
    # the source instead of just taking its content for our own simple
    # shape). That's also why theme/widen_title/map never applied here -
    # same fix as run_ai_generated: route through map_to_template.
    template_def = templates_catalog.TEMPLATES[DEFAULT_TEMPLATE_ID]
    theme = template_def.get("theme")
    widen_title = template_def.get("widen_title", False)

    scrape_cache = {}

    def get_scraped(link):
        if link in scrape_cache:
            return scrape_cache[link]
        progress({"type": "info", "message": f"Scraping template post: {link}"})
        try:
            scraped = core.scrape_google_site(link)
        except Exception as e:
            raise RuntimeError(f"Template link scrape nahi ho saka: {e}")
        if not scraped.get("blocks"):
            raise RuntimeError("Template link se koi content nahi mila - link check karein.")
        scrape_cache[link] = scraped
        return scraped

    # fields: [{"search": "...", "values": [v1, v2, ...]}] - matched to the
    # slugs list by position, same convention as every other list here.
    generated = []
    published = []
    failed = []
    used_slugs = core.load_used_slugs(out_dir)
    for i, (link, slug_raw) in enumerate(zip(links, slugs), 1):
        key = f"post-{i}"
        label = slug_raw or key
        progress({"type": "item_start", "index": i, "total": len(slugs), "key": key, "label": label})
        try:
            scraped = get_scraped(link)
            per_post_fields = [
                {
                    "search": f.get("search"),
                    "value": (f.get("values")[i - 1] if f.get("values") and i - 1 < len(f["values"]) else ""),
                }
                for f in fields
            ]
            progress({"type": "item_status", "key": key, "status": "regenerating"})
            raw_blocks = core.apply_fields_to_blocks(scraped["blocks"], per_post_fields)
            blocks = templates_catalog.map_to_template(
                raw_blocks, DEFAULT_TEMPLATE_ID, call_number=call_number, whatsapp_number=whatsapp_number,
                fallback_title=slug_raw,
            )
            new_title = next((b.get("title") for b in blocks if b.get("type") == "banner"), slug_raw)
            slug = core.unique_slug(core.slugify(slug_raw) or core.slugify(new_title), used_slugs)

            # Deterministic mode has no AI rewrite step to have already
            # detected a city from - a best-effort extra check on the
            # POST-replacement content, same technique run_post_to_post
            # uses on the source, so the map still knows what city to show.
            sample_text = "\n".join(b.get("content", "") for b in blocks if b.get("type") == "text")[:600]
            city = core.identify_old_city(new_title, sample_text)

            progress({"type": "item_status", "key": key, "status": "posting"})
            # Hamdan, 2026-08-24: "jo slug deta hou wohi sitename mein add
            # kar deta hai jab ke isse sitename scrape karna chahiye" -
            # Find & Replace's one combined "Naam/Slug" field is only
            # meant to drive the URL slug (already passed separately
            # below); the displayed site NAME should come from the
            # scraped/derived title, same as the other 2 modes (which
            # only use a manual override there when a SEPARATE name field
            # is given, which Find & Replace's form doesn't have).
            editor_url, published_url = site_builder.build_site(
                site_name=_site_name_for(None, new_title), blocks=blocks, theme=theme, widen_title=widen_title,
                city=city, slug=slug, progress=progress,
            )
            generated.append(editor_url)
            if published_url:
                published.append(published_url)
                _index_now(published_url, new_title, progress)
            progress({"type": "item_status", "key": key, "status": "posted", "title": new_title, "url": editor_url})
        except Exception as e:
            progress({"type": "item_failed", "key": key, "error": str(e)})
            failed.append(f"{label} - FAILED: {e}")

    core.append_links_file(out_dir, "find_replace_links.txt", generated)
    core.append_links_file(out_dir, "published_links.txt", published)
    core.append_links_file(out_dir, "failed_post_links.txt", failed)
    _refresh_reports(out_dir, progress)
    progress({"type": "summary", "generated": len(generated), "failed": len(failed)})


STATUS_PAGE_TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Google Sites - Created Posts</title>
<style>
body {{ font-family: sans-serif; background: #0f172a; color: #e2e8f0; padding: 2rem; max-width: 900px; margin: 0 auto; }}
h1 {{ color: #93c5fd; }}
h2 {{ color: #93c5fd; font-size: 1.1rem; margin-top: 2rem; }}
a {{ color: #7dd3fc; }}
li {{ margin: 0.3rem 0; }}
.empty {{ color: #94a3b8; }}
</style></head>
<body>
<h1>Google Sites - Created Posts ({total} total)</h1>
{sections}
</body></html>"""


INDEXING_PAGE_TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Google Sites - Indexing Check</title>
<style>
body {{ font-family: sans-serif; background: #0f172a; color: #e2e8f0; padding: 2rem; max-width: 900px; margin: 0 auto; }}
h1 {{ color: #93c5fd; }}
p.hint {{ color: #94a3b8; }}
a {{ color: #7dd3fc; }}
li {{ margin: 0.4rem 0; }}
</style></head>
<body>
<h1>Google - Indexing Check ({total} link(s))</h1>
<p class="hint">Har link "site:" search khol deta hai - agar Google result dikhaye toh woh link index ho chuki hai.</p>
<ul>
{items}
</ul>
</body></html>"""


def generate_indexing_report(out_dir, progress=core.noop_progress):
    """Hamdan, 2026-08-20: "yeh links index karwane hai... unko ek html
    mein add kar dena taake client check kar sake wo index hua hai ke
    nahi, un links se pehle site:(url) add kar dena, koi bhi link
    duplicate index na ho" - reads published_links.txt (the real PUBLIC
    urls captured via site_builder.get_published_url(), not the editor
    urls the other reports use), dedupes, and writes a page where each
    link is a ready-to-click Google `site:` search - a positive result on
    that search means Google has indexed the page."""
    path = os.path.join(out_dir, "published_links.txt")
    if not os.path.exists(path):
        return None
    seen = set()
    links = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            link = line.strip()
            if link and link not in seen:
                seen.add(link)
                links.append(link)
    if not links:
        return None

    items = "\n".join(
        f'<li><a href="https://www.google.com/search?q=site:{l}" target="_blank">site:{l}</a></li>'
        for l in links
    )
    html = INDEXING_PAGE_TEMPLATE.format(total=len(links), items=items)
    report_path = os.path.join(out_dir, "indexing_check.html")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(html)
    return report_path


def generate_all_links_report(out_dir):
    """Consolidated all_links.html, regenerated automatically at the end
    of every run mode (Hamdan, 2026-08-24: the old manual "Index All
    Links" button is gone now that indexing itself happens automatically
    per-post - this report-writing part is still useful as a static
    reference in the output ZIP, just no longer needs its own button)."""
    categorized = core.read_links_files(out_dir)
    total = sum(len(links) for _, links in categorized)
    if not categorized:
        return None
    sections = []
    for category, links in categorized:
        items = "\n".join(f'<li><a href="{l}" target="_blank">{l}</a></li>' for l in links)
        sections.append(f"<h2>{category} ({len(links)})</h2>\n<ul>{items}</ul>")
    html = STATUS_PAGE_TEMPLATE.format(total=total, sections="\n".join(sections))
    status_page_path = os.path.join(out_dir, "all_links.html")
    with open(status_page_path, "w", encoding="utf-8") as f:
        f.write(html)
    return status_page_path


def _refresh_reports(out_dir, progress):
    generate_all_links_report(out_dir)
    generate_indexing_report(out_dir, progress=progress)
