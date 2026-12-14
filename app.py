import json
import os
import queue
import secrets
import subprocess
import sys
import threading
import urllib.request
import uuid
import webbrowser

from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for

import jobs

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
# Hamdan, 2026-08-20: needed once this runs on a real server a client
# reaches over the internet, not just his own PC - a random session key
# per process start is fine here (no persistent login state worth
# surviving a restart, just "did this browser already enter the
# password").
app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)

JOBS = {}
JOBS_LOCK = threading.Lock()
OUT_DIR = "output"

# Only enforced when APP_PASSWORD is actually set in the environment -
# left unset for Hamdan's own local runs (no login screen in the way),
# set it on the server before giving a client the URL so randoms can't
# use the tool for free. Deliberately a single shared password, not
# per-client accounts - matches "one client at a time" for now.
APP_PASSWORD = os.getenv("APP_PASSWORD")


@app.before_request
def _require_login():
    if not APP_PASSWORD:
        return None
    if request.endpoint in ("login", "static"):
        return None
    if session.get("authed"):
        return None
    return redirect(url_for("login", next=request.path))


@app.route("/login", methods=["GET", "POST"])
def login():
    if not APP_PASSWORD:
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        if request.form.get("password") == APP_PASSWORD:
            session["authed"] = True
            return redirect(request.args.get("next") or url_for("index"))
        error = "Ghalat password."
    return f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Login</title>
<style>body{{font-family:sans-serif;background:#0f172a;color:#e2e8f0;display:flex;
align-items:center;justify-content:center;height:100vh;margin:0}}
form{{background:#1e293b;padding:2rem;border-radius:8px}}
input{{display:block;width:100%;padding:.6rem;margin:.5rem 0;border-radius:4px;border:none}}
button{{width:100%;padding:.6rem;border-radius:4px;border:none;background:#3b82f6;color:#fff;cursor:pointer}}
.err{{color:#f87171}}</style></head><body>
<form method="post"><h2>Login</h2>
{f'<p class="err">{error}</p>' if error else ''}
<input type="password" name="password" placeholder="Password" autofocus>
<button type="submit">Enter</button>
</form></body></html>"""


def make_progress(job_id):
    def progress(event):
        with JOBS_LOCK:
            job = JOBS.get(job_id)
        if job:
            job["queue"].put(event)
    return progress


def start_job(target, kwargs):
    job_id = uuid.uuid4().hex
    with JOBS_LOCK:
        JOBS[job_id] = {"queue": queue.Queue()}

    def run():
        progress = make_progress(job_id)
        try:
            target(progress=progress, **kwargs)
        except Exception as e:
            progress({"type": "error", "message": f"Unexpected error: {e}"})
            progress({"type": "summary", "generated": 0})
        finally:
            progress({"type": "__done__"})

    threading.Thread(target=run, daemon=True).start()
    return job_id


def require(data, field, label):
    value = data.get(field)
    if isinstance(value, str):
        value = value.strip()
    if not value:
        raise ValueError(f"{label} zaroori hai.")
    return value


CHROME_LAUNCH_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "linux_launch_chrome.sh")


def _cdp_running():
    try:
        urllib.request.urlopen("http://127.0.0.1:9222/json/version", timeout=1.5)
        return True
    except Exception:
        return False


@app.route("/")
def launcher():
    # This is the ONE link a client gets: launches a real Chrome on the
    # server (via linux_launch_chrome.sh) and lets them watch/use it
    # through noVNC to do their own Google login, before handing off to
    # the actual tool at /app - so they never touch server files or code.
    return render_template("launcher.html")


@app.route("/api/chrome/status")
def api_chrome_status():
    return jsonify({"running": _cdp_running()})


@app.route("/api/chrome/start", methods=["POST"])
def api_chrome_start():
    if sys.platform == "win32":
        return jsonify({"error": "Yeh sirf Linux server par chalta hai - Windows par launch_real_chrome.bat use karein."}), 400
    if not os.path.exists(CHROME_LAUNCH_SCRIPT):
        return jsonify({"error": f"{CHROME_LAUNCH_SCRIPT} nahi mili."}), 500
    try:
        # Detached + idempotent (the script itself checks what's already
        # running) - safe even if the client double-clicks Start Now.
        subprocess.Popen(
            ["/bin/bash", CHROME_LAUNCH_SCRIPT],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"started": True})


@app.route("/app")
def index():
    return render_template("index.html")


# Post to Post now only ever builds template_2's "simple" shape (Hamdan,
# 2026-08-19: "template" dropdown and the 3-image upload field are gone
# from the form since template_1's slot layout isn't used anymore day to
# day) - both hardcoded here rather than as form fields, per his request.
DEFAULT_TEMPLATE_ID = "template_2"
DEFAULT_FALLBACK_TITLE = "Call Center Service in {city}"


@app.route("/api/run/post-to-post", methods=["POST"])
def api_run_post_to_post():
    # request.form is empty for a plain JSON request, so this falls back
    # to the old JSON body cleanly.
    is_multipart = bool(request.form) or bool(request.files)
    data = request.form if is_multipart else (request.get_json(force=True, silent=True) or {})
    try:
        # Prompt is optional now (Hamdan, 2026-08-20): an empty prompt
        # falls back to jobs.DEFAULT_PROMPT_TEMPLATE ("Change this data
        # for {city}") per city.
        prompt = (data.get("prompt") or "").strip()
        if is_multipart:
            links = [l.strip() for l in (data.get("links") or "").split("\n") if l.strip()]
            cities = [c.strip() for c in (data.get("cities") or "").split("\n") if c.strip()]
            slugs = [s.strip() for s in (data.get("slugs") or "").split("\n")]
        else:
            links = [(l or "").strip() for l in (data.get("links") or []) if l and str(l).strip()]
            cities = [c.strip() for c in (data.get("cities") or []) if c and c.strip()]
            slugs = [(s or "").strip() for s in (data.get("slugs") or [])]
        if not links:
            raise ValueError("Kam az kam ek source link zaroori hai.")
        if not cities:
            raise ValueError("Kam az kam ek city zaroori hai.")
        # Count mismatch (unless one side is exactly 1, which broadcasts)
        # is validated inside jobs.run_post_to_post itself, not here - it
        # needs the same "1 broadcasts to N" leniency either direction.
        if not jobs.core.grok_configured():
            raise ValueError("GROK_API_KEY .env mein set nahi hai.")
        call_number = (data.get("call_number") or "").strip()
        whatsapp_number = (data.get("whatsapp_number") or "").strip()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    job_id = start_job(jobs.run_post_to_post, dict(
        links=links, prompt=prompt, cities=cities, out_dir=OUT_DIR, template_id=DEFAULT_TEMPLATE_ID,
        call_number=call_number, whatsapp_number=whatsapp_number,
        slugs=slugs, fallback_title=DEFAULT_FALLBACK_TITLE,
    ))
    return jsonify({"job_id": job_id})


@app.route("/api/run/ai-generated", methods=["POST"])
def api_run_ai_generated():
    data = request.get_json(force=True, silent=True) or {}
    try:
        topic = require(data, "topic", "Topic")
        try:
            count = int(data.get("count") or 5)
        except (TypeError, ValueError):
            raise ValueError("Count ek number hona chahiye.")
        try:
            words = int(data.get("words") or 600)
        except (TypeError, ValueError):
            raise ValueError("Words ek number hona chahiye.")
        if count < 1:
            raise ValueError("Count kam az kam 1 hona chahiye.")
        if words < 100:
            raise ValueError("Words kam az kam 100 hone chahiye.")
        if not jobs.core.grok_configured():
            raise ValueError("GROK_API_KEY .env mein set nahi hai.")
        call_number = (data.get("call_number") or "").strip()
        whatsapp_number = (data.get("whatsapp_number") or "").strip()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    job_id = start_job(jobs.run_ai_generated, dict(
        topic=topic, count=count, words=words, out_dir=OUT_DIR,
        call_number=call_number, whatsapp_number=whatsapp_number,
    ))
    return jsonify({"job_id": job_id})


@app.route("/api/run/find-replace", methods=["POST"])
def api_run_find_replace():
    data = request.get_json(force=True, silent=True) or {}
    try:
        links = [(l or "").strip() for l in (data.get("links") or []) if l and str(l).strip()]
        raw_fields = data.get("fields") or []
        fields = []
        for f in raw_fields:
            if not isinstance(f, dict):
                continue
            search = (f.get("search") or "").strip()
            if not search:
                continue
            values = [(v or "").strip() for v in (f.get("values") or [])]
            fields.append({"search": search, "values": values})
        slugs = [s.strip() for s in (data.get("slugs") or []) if s and s.strip()]
        if not links:
            raise ValueError("Kam az kam ek template link zaroori hai.")
        if not slugs:
            raise ValueError("Kam az kam ek naam/slug zaroori hai - yehi decide karta hai kitni posts banengi.")
        # Count mismatch (unless links has exactly 1, which broadcasts to
        # every slug) is validated inside jobs.run_find_replace itself.
        call_number = (data.get("call_number") or "").strip()
        whatsapp_number = (data.get("whatsapp_number") or "").strip()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    job_id = start_job(jobs.run_find_replace, dict(
        links=links, fields=fields, slugs=slugs, out_dir=OUT_DIR,
        call_number=call_number, whatsapp_number=whatsapp_number,
    ))
    return jsonify({"job_id": job_id})


@app.route("/api/stream/<job_id>")
def api_stream(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        return jsonify({"error": "Unknown job id"}), 404

    def gen():
        q = job["queue"]
        while True:
            event = q.get()
            if event.get("type") == "__done__":
                yield "event: done\ndata: {}\n\n"
                break
            yield f"data: {json.dumps(event)}\n\n"
        with JOBS_LOCK:
            JOBS.pop(job_id, None)

    return Response(gen(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


def _main():
    # A PyInstaller-frozen build is the client-distributed .exe (Hamdan,
    # 2026-08-22): runs entirely on the client's own PC with their own
    # Chrome/login, so it must pass a license check before doing
    # anything else - `python app.py` during Hamdan's own dev work is
    # never frozen, so this never fires for him.
    if getattr(sys, "frozen", False):
        import license_check
        license_check.require_valid_license()
        import auto_update
        auto_update.check_and_apply_update()

    # HOST/PORT env vars let this same file run either on Hamdan's own PC
    # (defaults: 127.0.0.1, auto-opens a browser tab) or on a real server
    # (set HOST=0.0.0.0 so it's reachable from outside - the auto-open is
    # skipped then since there's no local desktop browser to open).
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5050"))
    if host in ("127.0.0.1", "localhost"):
        # Both Hamdan's own PC and the client .exe run Chrome locally
        # themselves, so both skip straight to the tool instead of the
        # server-only "Start Now"/noVNC launcher page.
        threading.Timer(1.0, lambda: webbrowser.open(f"http://{host}:{port}/app")).start()
    app.run(host=host, port=port, debug=False, threaded=True)


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        # A double-clicked exe's console window closes the instant the
        # process exits - a client reported "isa open hote hi band ho
        # jata hai" with no way to see why (2026-08-25). Most likely
        # cause here specifically is port 5050 already being used on
        # their PC (another copy still running, or something else using
        # it), which app.run() would otherwise crash on silently. Any
        # unhandled startup error now stays on screen instead.
        try:
            _main()
        except Exception as e:
            print(f"\nTool start nahi ho saka: {e}")
            try:
                input("\nBand karne ke liye Enter dabayein...")
            except Exception:
                pass
            sys.exit(1)
    else:
        _main()
