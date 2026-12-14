# Google Sites Tool

A Playwright-based automation tool that bulk-creates [Google Sites](https://sites.google.com) pages through your own real, logged-in Chrome browser — driven either from a local Flask web UI or a packaged Windows `.exe` sold to clients. It can clone an existing Google Site across many cities, generate pages from scratch with AI, or run a template find-and-replace across a list of names — rewriting/generating the text with Grok (x.ai) along the way.

## How it works

### 1. It drives your real Chrome, not a bot browser
Instead of launching a fresh, logged-out browser, the tool connects to **your own Chrome** over the Chrome DevTools Protocol (CDP):

- `launch_real_chrome.bat` (Windows) starts Chrome with `--remote-debugging-port=9222` and a dedicated profile folder (`chrome-profile/`). You log in to Google in that window once, like normal.
- `linux_launch_chrome.sh` does the same on a headless Linux server, plus starts a virtual display (Xvfb) and a noVNC web viewer so a remote client can watch and log in to Google themselves through a browser tab, without ever touching the server.
- Every automation script (`core.py`, `site_builder.py`, etc.) then calls `playwright.chromium.connect_over_cdp("http://localhost:9222")` and drives that already-logged-in browser — so Google sees a normal, cookie-authenticated session, not a fresh automated one.

### 2. Three ways to generate pages (via the web UI, `app.py`)
A Flask app (`app.py`) exposes a simple form-based UI (`templates/index.html`) with three modes, all implemented in `jobs.py`:

- **Post to Post** — give it one or more existing (published) Google Sites links. `core.scrape_google_site()` reads each source page and turns it into an ordered list of generic content blocks (`banner`, `text`, `image_grid`, `button`). Grok then rewrites that content for each target city (e.g. swapping city names, adapting the copy), and `site_builder.py` drives the Sites editor to build a brand-new site per city from those blocks.
- **AI Generated** — give it just a topic, a count, and a target word count. Grok generates the page content directly (no source link needed), and `site_builder.py` builds a site per generated page.
- **Find & Replace** — give it one or more template links plus a list of search/value fields and "slugs" (names). It clones the template content and substitutes values per slug — no AI rewriting, a straight templated swap.

All three support optional `call_number` / `whatsapp_number` fields, which get turned into `tel:`/`wa.me` CTA buttons, and a Google Maps embed is appended automatically when a city is given.

### 3. Output templates
`templates_catalog.py` defines fixed **output** layouts (e.g. `template_2`, used by Post to Post) that content gets mapped into, so every generated page comes out in a consistent visual shape regardless of how the source page happened to be laid out.

### 4. Progress streaming
Each run happens in a background thread; progress events are pushed through a per-job queue and streamed to the browser live via Server-Sent Events (`/api/stream/<job_id>`), so the UI shows real-time logs instead of a blank page while it works.

### 5. Licensing & auto-update (for the distributed `.exe` build)
`build_exe.py` packages the whole tool into a single Windows `.exe` with PyInstaller (bundling the Playwright browser driver so the client doesn't need to install anything extra). When that packaged `.exe` starts:

- `license_check.py` calls a small license API (self-hosted, see `license-server/`) to confirm the client's `license.key` is still active — so access can be revoked remotely at any time.
- `auto_update.py` checks for a newer published version and, if one exists, downloads it and self-replaces via a small `.bat` relauncher (a running `.exe` can't overwrite its own file on Windows).
- In this mode, Grok calls are routed through the license server's `/api/grok` proxy (`license-server/server.py`) instead of calling x.ai directly, so the real `GROK_API_KEY` never has to live on a client's machine.

`publish_update.py` is the admin-side script used to push a freshly built `.exe` to the license server for every client to pick up automatically.

## Project structure

```
app.py                 Flask web UI + API routes (the main entry point)
core.py                Grok calls, Google Site scraping, shared helpers
site_builder.py         Drives the Google Sites editor via Playwright to build a page
jobs.py                 The 3 run modes (post-to-post / ai-generated / find-replace)
templates_catalog.py    Fixed output page layouts
license_check.py        Online license check (packaged .exe only)
auto_update.py          Self-update logic (packaged .exe only)
build_exe.py            Builds the distributable .exe with PyInstaller
publish_update.py       Admin script: pushes a new .exe build to the license server
license-server/         Separate Flask service: license checks + Grok proxy + update hosting
templates/, static/     Web UI HTML/CSS/JS
launch_real_chrome.bat  Starts a real, debuggable Chrome on Windows
linux_launch_chrome.sh  Same, for a headless Linux server (+ noVNC viewer)
```

## Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in the values you need (at minimum `GROK_API_KEY` for AI content, and your Google login done via the real Chrome window rather than env vars).
3. Launch a real, debuggable Chrome and log in to Google:
   ```bash
   launch_real_chrome.bat
   ```
4. Run the tool:
   ```bash
   python app.py
   ```
   This opens the web UI at `http://127.0.0.1:5050/app`.

## Notes

- `chrome-profile/`, `.env`, `license.key`, build output (`build/`, `dist/`), and the packaged client folder are intentionally excluded from this repo (see `.gitignore`) — they hold a real logged-in browser session, real credentials, and real distribution artifacts, not source code.
- `license-server/` is meant to run on a separate, internet-reachable server; it is not needed to run the tool locally for yourself.
