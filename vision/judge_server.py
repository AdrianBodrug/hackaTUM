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

Uploads by an organisation (new places for the map, kept in data/uploads/ on this machine):

    POST /uploads/inspect                       body = image bytes -> {"lat", "lon", "captured_at"} from the photo's
                                                GPS data, each null if the photo has none
    POST /uploads?lat=..&lon=..&name=..&category=..&rating=yes|limited|no&judge=1
                                                body = image bytes -> the new place (docs/data-contract.md format).
                                                lat/lon may be left out if the photo carries GPS data.
    GET  /uploads.json                          all uploaded places, in the results.json format
    GET  /uploads/images/<file>                 one uploaded photo
    POST /uploads/judge?poi_id=upload/ab12cd34  let the AI draft a rating for a place uploaded without one

Bridge to the OpenStreetMap sandbox (pipeline/osm_bridge.py; the real OSM cannot be reached from here):

    POST /osm/preview                           body = the UI's reviews (JSON list) -> what would be sent, per place
    POST /osm/send                              same body -> sends it as one changeset to the sandbox. Needs
                                                OSM_ACCESS_TOKEN (setup steps: pipeline/osm_bridge.py)

Backend: Claude through the Anthropic API if ANTHROPIC_API_KEY is set (the photo leaves this machine),
otherwise the local Ollama model (nothing leaves this machine). Force one with JUDGE_BACKEND=anthropic|ollama,
pick the model with JUDGE_MODEL. Nothing is stored: the photo is deleted after the answer.
The service only listens on this machine (127.0.0.1) and only answers pages served from localhost.
"""
import io, json, os, re, secrets, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pipeline"))
import osm_bridge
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
UPLOAD_DIR = os.environ.get("UPLOAD_DIR") or os.path.join(triage.ROOT, "data", "uploads")
RATINGS = ("yes", "limited", "no")
_uploads_lock = threading.Lock()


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


# ---- uploads: an organisation adds its own photos as new places ---------------------------------

def read_picture(image_bytes):
    try:
        picture = Image.open(io.BytesIO(image_bytes))
        picture.load()
        return picture
    except Exception as error:  # noqa: BLE001
        raise ValueError("This file is not a JPEG, PNG or WebP picture.") from error


def photo_facts(picture):
    """Where and when the photo was taken, from its EXIF data. Each value is None if the photo has none."""
    lat = lon = captured = None
    try:
        exif = picture.getexif()
        gps = exif.get_ifd(0x8825)

        def degrees(value, ref):
            d, m, s = (float(x) for x in value)
            result = d + m / 60 + s / 3600
            return -result if ref in ("S", "W") else result

        if gps.get(2) and gps.get(4):
            lat, lon = degrees(gps[2], gps.get(1, "N")), degrees(gps[4], gps.get(3, "E"))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
                lat = lon = None
        taken = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)        # DateTimeOriginal, else DateTime
        if taken and re.fullmatch(r"\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}", str(taken)):
            captured = str(taken)[:10].replace(":", "-") + "T" + str(taken)[11:] + "Z"
    except Exception:  # noqa: BLE001 - broken EXIF is the same as no EXIF
        pass
    return {"lat": lat, "lon": lon, "captured_at": captured}


def load_uploads():
    path = os.path.join(UPLOAD_DIR, "uploads.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {"schema_version": 1, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "mock": False,
            "area": "Uploaded by the organisation", "pois": []}


def save_uploads(doc):
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    doc["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tmp = os.path.join(UPLOAD_DIR, "uploads.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(UPLOAD_DIR, "uploads.json"))


def number(text, low, high):
    try:
        value = float(str(text).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return value if low <= value <= high else None


def add_upload(image_bytes, query):
    """Store one photo as a place. Photos with the same name at the same spot become one place with several photos."""
    picture = read_picture(image_bytes)
    facts = photo_facts(picture)
    get = lambda key: (query.get(key, [""])[0] or "").strip()  # noqa: E731
    lat = number(get("lat"), -90, 90) if get("lat") else facts["lat"]
    lon = number(get("lon"), -180, 180) if get("lon") else facts["lon"]
    if lat is None or lon is None:
        raise LookupError("This photo has no GPS position. Say where it was taken (click on the map).")
    rating = get("rating").lower()
    if rating and rating not in RATINGS:
        raise ValueError("rating must be yes, limited or no (or left out).")
    name, category = get("name")[:120], (get("category")[:60] or "place").lower().replace(" ", "_")
    image_id = "upload-" + secrets.token_hex(6)
    os.makedirs(os.path.join(UPLOAD_DIR, "images"), exist_ok=True)
    rgb = picture.convert("RGB")
    rgb.thumbnail((2560, 2560))                      # keep detail, drop phone-sized originals
    rgb.save(os.path.join(UPLOAD_DIR, "images", image_id + ".jpg"), "JPEG", quality=90)
    candidate = {"image_id": image_id, "local_image_path": f"uploads/images/{image_id}.jpg", "mapillary_url": "",
                 "captured_at": facts["captured_at"], "creator_username": get("uploader")[:80] or None,
                 "distance_meters": 0, "license": "Uploaded by the organisation", "provider": "upload"}
    with _uploads_lock:
        doc = load_uploads()
        same = lambda p: name and p["name"] == name and abs(p["lat"] - lat) < 1e-5 and abs(p["lon"] - lon) < 1e-5  # noqa: E731
        place = next((p for p in doc["pois"] if same(p)), None)
        if place:
            place["candidates"].append(candidate)
            if rating:
                place["ground_truth_wheelchair"] = rating
        else:
            place = {"poi_id": "upload/" + secrets.token_hex(4), "osm_url": "",
                     "name": name or f"Uploaded photo {len(doc['pois']) + 1}", "category": category,
                     "lat": round(lat, 7), "lon": round(lon, 7),
                     # A rating the organisation already knows. Shown next to the AI draft, like an existing OSM tag.
                     "ground_truth_wheelchair": rating or None,
                     "candidates": [candidate], "ai": None}
            doc["pois"].append(place)
        save_uploads(doc)
    if get("judge") in ("1", "true", "yes"):
        place = judge_upload(place["poi_id"])
    return place


def judge_upload(poi_id):
    """Let the AI look at a stored place's newest photo and keep its draft."""
    with _uploads_lock:
        place = next((p for p in load_uploads()["pois"] if p["poi_id"] == poi_id), None)
    if not place:
        raise KeyError(poi_id)
    candidate = place["candidates"][-1]
    with open(os.path.join(UPLOAD_DIR, "images", candidate["image_id"] + ".jpg"), "rb") as fh:
        result = judge(fh.read(), place["name"], place["category"])
    ai = {**result["ai"], "image_id": candidate["image_id"]}
    with _uploads_lock:
        doc = load_uploads()
        stored = next(p for p in doc["pois"] if p["poi_id"] == poi_id)
        stored["ai"] = ai
        save_uploads(doc)
    return stored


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
        path = urlparse(self.path).path
        if path == "/health":
            return self._send(200, {"ok": True, "backend": BACKEND, "model": MODEL, "uploads": True, "osm": True})
        if path == "/uploads.json":
            with _uploads_lock:
                return self._send(200, load_uploads())
        match = re.fullmatch(r"/uploads/images/(upload-[0-9a-f]{12}\.jpg)", path)      # fixed pattern: no other file can be read
        if match and os.path.exists(os.path.join(UPLOAD_DIR, "images", match.group(1))):
            with open(os.path.join(UPLOAD_DIR, "images", match.group(1)), "rb") as fh:
                data = fh.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=3600")
            if self._origin():
                self.send_header("Access-Control-Allow-Origin", self._origin())
            self.end_headers()
            return self.wfile.write(data)
        self._send(404, {"error": "Not found."})

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        if url.path not in ("/judge", "/uploads", "/uploads/inspect", "/uploads/judge", "/osm/preview", "/osm/send"):
            return self._send(404, {"error": "Not found."})
        if self.headers.get("Origin") and not self._origin():
            return self._send(403, {"error": "This service only answers pages opened from this computer."})
        if url.path.startswith("/osm/"):
            return self._osm(url.path)
        if url.path == "/uploads/judge":
            try:
                return self._send(200, judge_upload(parse_qs(url.query).get("poi_id", [""])[0]))
            except KeyError:
                return self._send(404, {"error": "No uploaded place with this id."})
            except Exception as error:  # noqa: BLE001
                return self._send(502, {"error": f"The AI could not be reached: {error}"})
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return self._send(400, {"error": "No photo was sent."})
        if length > MAX_BYTES:
            return self._send(413, {"error": "The photo is larger than 20 MB. Send a smaller one."})
        query = parse_qs(url.query)
        try:
            body = self.rfile.read(length)
            if url.path == "/uploads/inspect":
                result = photo_facts(read_picture(body))
            elif url.path == "/uploads":
                result = add_upload(body, query)
            else:
                result = judge(body, query.get("name", [""])[0][:120], query.get("type", [""])[0][:60])
        except LookupError as error:
            return self._send(422, {"error": str(error), "code": "no_location"})
        except ValueError as error:
            return self._send(400, {"error": str(error)})
        except SystemExit as stop:      # triage.py exits on API problems; a server answers instead
            return self._send(502, {"error": str(stop)})
        except Exception as error:  # noqa: BLE001 - e.g. Ollama is not running
            return self._send(502, {"error": f"The AI could not be reached: {error}"})
        self._send(200, result)

    def _osm(self, path):
        """Preview or send the UI's reviews. The target is always the sandbox."""
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 2 * 1024 * 1024:
            return self._send(400, {"error": "Send the reviews as a JSON list (at most 2 MB)."})
        token = osm_bridge.env_value("OSM_ACCESS_TOKEN")
        try:
            reviews = json.loads(self.rfile.read(length))
            if path == "/osm/send":
                return self._send(200, osm_bridge.send(reviews, token))
            return self._send(200, osm_bridge.preview(reviews, token))
        except ValueError as error:           # includes malformed JSON
            return self._send(400, {"error": str(error)})
        except PermissionError as error:
            return self._send(401, {"error": str(error), "code": "no_token"})
        except Exception as error:  # noqa: BLE001 - network problems, or the sandbox refused the change
            return self._send(502, {"error": f"The OpenStreetMap sandbox could not be reached or refused the change: {error}"})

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
