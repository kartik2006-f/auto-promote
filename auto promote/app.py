"""
app.py — Flask web server for the Auto-Marketer pipeline.

Routes:
  GET  /                  — Main UI
  POST /generate          — Run pipeline (returns JSON)
  GET  /output/<filename> — Serve generated images
  GET  /health            — Health check
"""

import os
import json
import logging
import threading
from flask import (
    Flask, render_template, request, jsonify,
    send_from_directory, Response, stream_with_context,
)

from pipeline import run_pipeline
from config import OUTPUT_DIR, validate_keys

# ── App Setup ──────────────────────────────────────────────────────────────

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024  # 1MB max request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


# ── Routes ─────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    """Serve the main UI."""
    issues = validate_keys(require_hf=True)
    return render_template("index.html", config_issues=issues)


@app.route("/generate", methods=["POST"])
def generate():
    """
    Run the Auto-Marketer pipeline.

    Accepts JSON: {"url": "https://example.com"}
    Returns SSE stream of progress events, ending with the full result.
    """
    data = request.get_json(silent=True)
    if not data or not data.get("url"):
        return jsonify({"error": "Missing 'url' in request body"}), 400

    url = data["url"].strip()
    if not url:
        return jsonify({"error": "URL cannot be empty"}), 400

    def event_stream():
        events = []
        lock = threading.Lock()

        def on_progress(stage, status, message):
            with lock:
                event = {
                    "stage": stage,
                    "status": status,
                    "message": message,
                }
                events.append(event)

        # Run the pipeline
        result = run_pipeline(url, on_progress=on_progress)

        # Convert image path to a serveable URL
        result_dict = result.to_dict()
        if result.image_path:
            filename = os.path.basename(result.image_path)
            result_dict["image_url"] = f"/output/{filename}"

        # Build full response with all events + final result
        response = {
            "events": events,
            "result": result_dict,
        }

        yield json.dumps(response)

    return Response(
        stream_with_context(event_stream()),
        content_type="application/json",
    )


@app.route("/output/<path:filename>")
def serve_output(filename):
    """Serve generated images from the output directory."""
    if not os.path.isdir(OUTPUT_DIR):
        return jsonify({"error": "No output directory found"}), 404

    # Security: prevent path traversal
    safe_name = os.path.basename(filename)
    file_path = os.path.join(OUTPUT_DIR, safe_name)

    if not os.path.isfile(file_path):
        return jsonify({"error": "File not found"}), 404

    return send_from_directory(OUTPUT_DIR, safe_name)


@app.route("/health")
def health():
    """Health check endpoint."""
    issues = validate_keys(require_hf=True)
    return jsonify({
        "status": "ok" if not issues else "degraded",
        "issues": issues,
    })


# ── Main ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Fix Windows terminal encoding
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    print("\n" + "=" * 55)
    print("  >> Auto-Marketer -- AI Marketing Campaign Generator")
    print("=" * 55)

    # Check configuration
    issues = validate_keys(require_hf=True)
    if issues:
        print("\n  [!] Configuration warnings:")
        for issue in issues:
            print(f"     {issue}")
    else:
        print("\n  [OK] All API keys configured")

    print(f"\n  Web UI: http://localhost:5000")
    print("=" * 55 + "\n")

    app.run(debug=False, host="0.0.0.0", port=5000)

