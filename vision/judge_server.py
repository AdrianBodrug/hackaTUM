#!/usr/bin/env python3
"""Tiny local service for the demo: judge ONE photo taken in front of a door.

The review UI sends a photo ("Check a door photo"), this service asks the vision model the same
questions as vision/triage.py and answers in the `ai` format of docs/data-contract.md. The API key
stays on this machine; the browser never sees it.

    set -a; source .env; set +a                 # ANTHROPIC_API_KEY, only for the Claude backend
    python vision/judge_server.py               # http://127.0.0.1:8787

    GET  /health   -> {"ok": true, "backend": "anthropic", "model": "claude-opus-5-5"}
    POST /judge?name=Caf%C3%A9%20X&type=cafe    body = the image bytes (JPEG, PNG or WebP)
                   -> {"ai": {...}, "bucket": "...", "feedback": "..." | null, "quality_issues": [...], "seconds": 3.1}

Backend: Claude through the Anthropic API if ANTHROPIC_API_KEY is set (the photo leaves this machine),
otherwise the local Ollama model (nothing leaves this machine). Force one with JUDGE_BACKEND=anthropic|ollama,
pick the model with JUDGE_MODEL. Nothing is stored: the photo is deleted after the answer.
The service only listens on this machine (127.0.0.1) and only answers pages served from localhost.
"""
import io, json, os, sys, tempfile, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import triage
from quality import check as quality_check, feedback

HOST, PORT = "127.0.0.1", int(os.environ.get("JUDGE_PORT", "8787"))
BACKEND = os.environ.get("JUDGE_BACKEND") or ("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "ollama")
MODEL = os.environ.get("JUDGE_MODEL") or (triage.DEFAULT_CLAUDE if BACKEND == "anthropic" else triage.DEFAULT_MODEL)
# If the API cannot answer (no credit, no network), the local model takes over, so a live demo never
# depends on the network. On photos taken at the door qwen3.8:27b was right 9 times out of 10 (about 30 s
# per photo); the smaller default model is faster but calls some level doors "one step".
LOCAL_FALLBACK = os.environ.get("JUDGE_LOCAL_MODEL", "qwen3.8:27b")
MAX_BYTES = 20 * 1024 * 1024
MAX_SIDE = 2048


def judge(image_bytes, name, kind):
    """One photo in, one answer out. Raises ValueError for a file that is not a usable picture."""
    try:
        picture = Image.open(io.BytesIO(image_bytes))
        picture.load()
    except Exception as error:  # noqa: BLE001 - any decoding problem means "not a picture we can read"
        raise ValueError("This file is not a JPEG, PNG or WebP picture.") from error
    started = time.time()
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        picture.convert("RGB").save(tmp, "JPEG", quality=92)
        path = tmp.name
    try:
        quality = quality_check(path)
        photo = {"image_id": "upload", "file": path, "dist_m": 3, "angle_off": None, "is_pano": False,
                 "bearing": None, "camera_angle": None}
        place = {"name": name or "unnamed", "type": kind or "place"}
        answer, error, used = None, None, MODEL
        if quality["issues"]:
            error = "quality"                     # as in triage.py: do not ask the model about an unusable photo
        elif BACKEND == "anthropic":
            try:
                answer, error = triage.ask_claude(place, photo, MODEL, MAX_SIDE)
                if error and error.startswith("api_error"):
                    raise RuntimeError(error)
            except (SystemExit, Exception) as problem:  # noqa: BLE001 - any API failure: use the local model
                sys.stderr.write(f"API failed ({problem}); using local model {LOCAL_FALLBACK}\n")
                used = LOCAL_FALLBACK
                answer, error = triage.ask_model(place, photo, LOCAL_FALLBACK, MAX_SIDE)
        else:
            answer, error = triage.ask_model(place, photo, MODEL, MAX_SIDE)
    finally:
        os.unlink(path)
    bucket, suggestion = triage.bucket(answer) if answer else ("no_usable_view", None)
    best = {**(answer or {}), "image_id": "upload", "quality_issues": quality["issues"]}
    ai = triage.ui_answer({"bucket": bucket, "suggestion": suggestion}, best, used)
    if answer and answer.get("step_height"):
        ai["profile"] = {"step_height": {"cannot_tell": "unclear"}.get(answer["step_height"], answer["step_height"])}
    return {"ai": ai, "bucket": bucket, "error": error, "quality_issues": quality["issues"],
            "feedback": feedback(quality, answer), "seconds": round(time.time() - started, 1)}


class Handler(BaseHTTPRequestHandler):
    def _origin(self):
        """Only pages served from this machine may call the service."""
        origin = self.headers.get("Origin") or ""
        host = urlparse(origin).hostname
        return origin if host in ("localhost", "127.0.0.1", "::1") else None

    def _send(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        if self._origin():
            self.send_header("Access-Control-Allow-Origin", self._origin())
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):  # noqa: N802 - name fixed by http.server
        self.send_response(204)
        if self._origin():
            self.send_header("Access-Control-Allow-Origin", self._origin())
            self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_GET(self):  # noqa: N802
        if urlparse(self.path).path == "/health":
            self._send(200, {"ok": True, "backend": BACKEND, "model": MODEL})
        else:
            self._send(404, {"error": "Not found. Use GET /health or POST /judge."})

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        if url.path != "/judge":
            return self._send(404, {"error": "Not found. Use POST /judge."})
        if self.headers.get("Origin") and not self._origin():
            return self._send(403, {"error": "This service only answers pages opened from this computer."})
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return self._send(400, {"error": "No photo was sent."})
        if length > MAX_BYTES:
            return self._send(413, {"error": "The photo is larger than 20 MB. Send a smaller one."})
        query = parse_qs(url.query)
        try:
            result = judge(self.rfile.read(length), query.get("name", [""])[0][:120], query.get("type", [""])[0][:60])
        except ValueError as error:
            return self._send(400, {"error": str(error)})
        except SystemExit as stop:      # triage.py exits on API problems; a server answers instead
            return self._send(502, {"error": str(stop)})
        except Exception as error:  # noqa: BLE001 - e.g. Ollama is not running
            return self._send(502, {"error": f"The AI could not be reached: {error}"})
        self._send(200, result)

    def log_message(self, fmt, *args):
        sys.stderr.write(f"{time.strftime('%H:%M:%S')} {fmt % args}\n")


if __name__ == "__main__":
    print(f"Door photo check on http://{HOST}:{PORT}  backend={BACKEND}  model={MODEL}")
    if BACKEND == "anthropic":
        print("Photos are sent to the Anthropic API. Nothing is stored here.")
    try:
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
