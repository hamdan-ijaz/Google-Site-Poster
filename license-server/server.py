"""
Standalone license + Grok-proxy API - runs on Hamdan's own VPS (not
Vercel). Deployed completely separately from the main tool - this is
the only thing that needs to be reachable from the internet; the actual
automation runs inside each client's GoogleSitesTool.exe on their own PC.

Client .exe's `.env` points LICENSE_API_URL / GROK_PROXY_URL / UPDATE_API_URL at this.
- /api/check              : the exe calls this on every start - {"valid": true/false}
- /api/grok               : the exe routes all Grok calls through here, so the
                             real GROK_API_KEY never has to sit on a client's PC
- /api/admin              : Hamdan's own on/off switch per client - hit it from
                             any browser, protected by ADMIN_SECRET
- /api/admin/list         : see every client's current status
- /api/version            : the exe checks this every start too - if it's
                             newer than the exe's own bundled VERSION, the
                             exe downloads and self-replaces (mandatory,
                             see auto_update.py) - never lets an old,
                             already-fixed build keep running.
- /api/download-exe       : serves the actual latest .exe for that update.
- /api/admin/publish-version : Hamdan uploads a new build here (see
                             publish_update.py) - no SSH/SCP needed to
                             ship an update, just one HTTP call, which
                             matters given how often his own network
                             blocks SSH to this box.

Licenses are stored in licenses.json next to this file - fine at this
scale (a handful of clients), no database needed.
"""
import json
import os
import threading

import requests
from flask import Flask, jsonify, request, send_file

app = Flask(__name__)

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "licenses.json")
LOCK = threading.Lock()

ADMIN_SECRET = os.getenv("ADMIN_SECRET")
GROK_API_KEY = os.getenv("GROK_API_KEY")
GROK_URL = "https://api.x.ai/v1/chat/completions"

LATEST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "latest")
os.makedirs(LATEST_DIR, exist_ok=True)
LATEST_EXE_PATH = os.path.join(LATEST_DIR, "GoogleSitesTool.exe")
LATEST_VERSION_PATH = os.path.join(LATEST_DIR, "VERSION")


def _load():
    if not os.path.exists(DATA_FILE):
        return {}
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _save(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


@app.route("/api/check")
def check():
    key = (request.args.get("key") or "").strip()
    with LOCK:
        data = _load()
    return jsonify({"valid": data.get(key) == "active"})


@app.route("/api/admin")
def admin():
    secret = request.args.get("secret") or ""
    key = (request.args.get("key") or "").strip()
    action = request.args.get("action") or ""
    if not ADMIN_SECRET or secret != ADMIN_SECRET:
        return jsonify({"error": "forbidden"}), 403
    if not key or action not in ("activate", "revoke"):
        return jsonify({"error": "key and action=activate|revoke required"}), 400
    with LOCK:
        data = _load()
        data[key] = "active" if action == "activate" else "revoked"
        _save(data)
    return jsonify({"ok": True, "key": key, "status": data[key]})


@app.route("/api/admin/list")
def admin_list():
    secret = request.args.get("secret") or ""
    if not ADMIN_SECRET or secret != ADMIN_SECRET:
        return jsonify({"error": "forbidden"}), 403
    with LOCK:
        return jsonify(_load())


@app.route("/api/grok", methods=["POST"])
def grok_proxy():
    body = request.get_json(force=True, silent=True) or {}
    license_key = (body.get("license_key") or "").strip()
    payload = body.get("payload")
    if not license_key or not isinstance(payload, dict):
        return jsonify({"error": "license_key and payload required"}), 400

    with LOCK:
        data = _load()
    if data.get(license_key) != "active":
        return jsonify({"error": "invalid or revoked license"}), 403
    if not GROK_API_KEY:
        return jsonify({"error": "GROK_API_KEY not configured on server"}), 500

    try:
        resp = requests.post(
            GROK_URL,
            headers={"Authorization": f"Bearer {GROK_API_KEY}", "Content-Type": "application/json"},
            json=payload, timeout=120,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
    except Exception as e:
        return jsonify({"error": f"grok call failed: {e}"}), 502

    return jsonify({"content": content})


@app.route("/api/version")
def version():
    if not os.path.exists(LATEST_VERSION_PATH):
        return jsonify({"version": None})
    with open(LATEST_VERSION_PATH, "r", encoding="utf-8") as f:
        v = f.read().strip()
    return jsonify({"version": v, "download_url": request.url_root.rstrip("/") + "/api/download-exe"})


@app.route("/api/download-exe")
def download_exe():
    if not os.path.exists(LATEST_EXE_PATH):
        return jsonify({"error": "koi build abhi upload nahi hui"}), 404
    return send_file(LATEST_EXE_PATH, as_attachment=True, download_name="GoogleSitesTool.exe")


@app.route("/api/admin/publish-version", methods=["POST"])
def publish_version():
    secret = request.form.get("secret") or request.args.get("secret") or ""
    if not ADMIN_SECRET or secret != ADMIN_SECRET:
        return jsonify({"error": "forbidden"}), 403
    version_str = (request.form.get("version") or "").strip()
    file = request.files.get("exe")
    if not version_str or not file:
        return jsonify({"error": "version aur exe file dono chahiye"}), 400
    file.save(LATEST_EXE_PATH)
    with open(LATEST_VERSION_PATH, "w", encoding="utf-8") as f:
        f.write(version_str)
    return jsonify({"ok": True, "version": version_str})


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "5051"))
    app.run(host=host, port=port, debug=False, threaded=True)
