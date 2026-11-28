#!/usr/bin/env python3
"""AI triage of Mapillary photos with a local vision model (Ollama). AI never publishes a rating.

The model only answers perception questions (entrance visible? how many steps? how high? ramp?).
Fixed rules below turn those answers into exactly one bucket per place:

  steps_visible   steps clearly seen      -> suggest "no" or "limited" for HUMAN review
  needs_human     steps AND a ramp/lift   -> human decides
  looks_level     no step seen            -> human must confirm; never auto "yes" (green)
  no_usable_view  entrance not clearly visible / unsure -> becomes a volunteer mission

Input is the manifest from Kacper's pipeline (pipeline/fetch_and_filter_pois.py).
Usage (Ollama running, model pulled):
  .venv/bin/python vision/triage.py data/vlm_ready/vlm_input_manifest.json --out data/vision/results.json
  .venv/bin/python vision/triage.py data/vlm_eval/vlm_input_manifest.json --out data/vision/eval_results.json
  python pipeline/evaluate_predictions.py data/vlm_eval/vlm_input_manifest.json data/vision/eval_results_predictions.jsonl

Writes <out>.raw.jsonl (one line per image, resumable), <out> (one record per place, for report.py/eval.py;
shape in `place_record()`) and <out>_predictions.jsonl: the `ai` answers of docs/data-contract.md,
read by ui/scripts/build_results.py (map) and pipeline/evaluate_predictions.py (scores).
"""
import argparse, base64, io, json, os, sys, time

import requests
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, crop_pano, crop_toward, load_candidates, read_jsonl
from quality import check as quality_check

OLLAMA = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = "qwen3-vl:8b-instruct"
# v1: full photo, strict "this place's door". v2: photo cropped towards the place, unreadable sign is not "wrong building".
PROMPT_VERSION = "v2"
ATTRIBUTION = "Imagery © Mapillary contributors (CC BY-SA). Data © OpenStreetMap contributors (ODbL)."

ENUMS = {
    "entrance_visible": ["clear", "partial", "none"],
    "view_problem": ["none", "too_far", "blocked", "blurry", "dark", "wrong_building", "courtyard_or_hidden"],
    "steps": ["none_visible", "one", "two_or_more", "cannot_tell"],
    "step_height": ["flush_or_tiny", "low_up_to_7cm", "high_over_7cm", "not_applicable", "cannot_tell"],
    "ramp_or_lift": ["yes", "no", "cannot_tell"],
}
# Property order matters: the model commits to "is the entrance visible?" before judging steps.
SCHEMA = {"type": "object", "properties": {
    **{k: {"type": "string", "enum": v} for k, v in ENUMS.items()},
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "evidence": {"type": "string", "maxLength": 200}},
    "required": list(ENUMS) + ["confidence", "evidence"]}

PROMPT = """You check building entrances for wheelchair access from a street-level photo.
Place: "{name}" ({type}). It should be {where}, about {dist} m from the camera.
Shop signs are often missing, small or unreadable. Do not reject the building just because you cannot
read the name: use wrong_building only if a clearly different business occupies the spot.

Only describe what you can actually see. If you are not sure, pick "cannot_tell" or "none".
Saying you cannot tell is a correct, useful answer. Guessing is harmful: a wrong answer can
send a wheelchair user to a door they cannot get through.

Fields:
- entrance_visible: "clear" only if you see an entrance door in that direction AND the ground right in front of it well enough to tell whether there is a step. "partial" if the building is visible but not the door threshold. "none" if no entrance is visible.
- view_problem: main reason the entrance cannot be judged: too_far, blocked (cars, fences, people, construction), blurry, dark, wrong_building, courtyard_or_hidden; otherwise none.
- steps: steps between the pavement and the door: none_visible, one, two_or_more, cannot_tell. Ignore the kerb between road and pavement.
- step_height: the highest step: flush_or_tiny (under ~3 cm), low_up_to_7cm (a hand's width or less), high_over_7cm, not_applicable (no step), cannot_tell. Scale: a normal stair step is 15-18 cm, a kerb 10-15 cm.
- ramp_or_lift: yes if a ramp, sloped path or platform lift leads to the door; no; cannot_tell.
- confidence: 0.0-1.0, how sure you are about steps and step_height.
- evidence: at most 25 words on what you see at the door.

Return only JSON with exactly these fields: entrance_visible, view_problem, steps, step_height, ramp_or_lift, confidence, evidence."""

BUCKET_RANK = {"steps_visible": 0, "needs_human": 1, "looks_level": 2, "no_usable_view": 3}


def cropped(im, crop):
    return crop and not im.get("is_pano") and im.get("angle_off") is not None


def where(im, crop):
    if im.get("is_pano") or cropped(im, crop):
        return "in this photo (cropped towards it)"
    off = im.get("angle_off")
    if off is None:
        return "in the photo"
    return "left of centre in the photo" if off < -12 else "right of centre in the photo" if off > 12 else "near the centre of the photo"


def encode(im, max_side, crop):
    img = Image.open(im["file"]).convert("RGB")
    if im.get("is_pano") and im.get("bearing") is not None and im.get("camera_angle") is not None:
        img = crop_pano(img, im["bearing"], im["camera_angle"])
    elif cropped(im, crop):
        img = crop_toward(img, im["angle_off"])
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def valid(r):
    return (isinstance(r, dict) and all(r.get(k) in v for k, v in ENUMS.items())
            and isinstance(r.get("confidence"), (int, float)))


def json_part(text):
    """The JSON object inside a model reply. With schema-enforced output this is the whole reply;
    without it the model may wrap the object in a code fence or a sentence."""
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


def ask_model(place, im, model, max_side, crop=True):
    prompt = PROMPT.format(name=place["name"] or "unnamed", type=place["type"], where=where(im, crop), dist=round(im["dist_m"] or 10))
    body = {"model": model, "stream": False, "think": False, "keep_alive": "30m", "format": SCHEMA,
            "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [{"role": "user", "content": prompt, "images": [encode(im, max_side, crop)]}]}
    last = None
    for _ in range(2):                                  # one retry if the JSON is off-schema
        t = time.time()
        r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=300)
        if r.status_code == 501 and "format" in body:
            # Some Ollama runners (MLX models such as qwen3.8) cannot enforce a JSON schema. Ask again
            # without it: the prompt already demands JSON only, and valid() still checks every field.
            body.pop("format")
            r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=300)
        r.raise_for_status()
        try:
            last = json.loads(json_part(r.json()["message"]["content"]))
        except (ValueError, KeyError):
            last = None
        if valid(last):
            last["seconds"] = round(time.time() - t, 1)
            return last, None
    return last, "invalid_output"


# ---- optional second backend: the Anthropic API (frontier model instead of a local one) ----------
DEFAULT_CLAUDE = "claude-opus-5-5"
# Same fields as SCHEMA, without the numeric and length limits that structured outputs do not take.
CLAUDE_SCHEMA = {"type": "object", "additionalProperties": False,
                 "properties": {**{k: {"type": "string", "enum": v} for k, v in ENUMS.items()},
                                "confidence": {"type": "number"}, "evidence": {"type": "string"}},
                 "required": list(ENUMS) + ["confidence", "evidence"]}
_claude = None
# US dollars per million tokens (input, output), Anthropic list prices of 3 Nov 2026. Thinking is billed
# as output. Used only for the running cost estimate and the --budget-usd stop.
CLAUDE_PRICES = {"claude-fable-5-2": (8.0, 40.0), "claude-opus-5-5": (4.0, 20.0), "claude-opus-4-7": (5.0, 25.0),
                 "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}
SPENT = {"input_tokens": 0, "output_tokens": 0, "calls": 0}


# OpenAI list prices of 28 Nov 2026 (developers.openai.com/api/docs/pricing, standard tier, short context).
OPENAI_PRICES = {"gpt-6.2-sol": (2.0, 10.0), "gpt-6.1-sol": (2.0, 10.0), "gpt-6-sol": (2.0, 10.0), "gpt-5.4": (2.5, 15.0)}
DEFAULT_OPENAI = "gpt-6.2-sol"
PRICES = {**CLAUDE_PRICES, **OPENAI_PRICES}
_openai = None


def spent_usd(model):
    """Estimated cost of the API calls made by this process so far. None if the model's price is unknown."""
    if model not in PRICES:
        return None
    price_in, price_out = PRICES[model]
    return (SPENT["input_tokens"] * price_in + SPENT["output_tokens"] * price_out) / 1e6


def ask_claude(place, im, model, max_side, crop=True, effort="medium"):
    """Same question and same picture as ask_model(), answered by a Claude model through the API.

    Needs `pip install anthropic` and credentials (ANTHROPIC_API_KEY or an `ant auth login` profile).
    The photo leaves this machine. Each call costs money: roughly half a cent per photo on Claude Opus 5.5.
    """
    import anthropic
    global _claude
    if _claude is None:
        _claude = anthropic.Anthropic()
    prompt = PROMPT.format(name=place["name"] or "unnamed", type=place["type"], where=where(im, crop), dist=round(im["dist_m"] or 10))
    request = dict(
        model=model, max_tokens=16000,
        thinking={"type": "adaptive"},      # on by default on the newest models; older ones need it said
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": CLAUDE_SCHEMA}},
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": encode(im, max_side, crop)}},
            {"type": "text", "text": prompt}]}])
    t = time.time()
    try:
        try:
            # If a safety classifier declines the request, the API re-runs it on a fallback model.
            response = _claude.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **request)
        except anthropic.BadRequestError:
            response = _claude.messages.create(**request)      # model without server-side fallbacks
    except anthropic.AuthenticationError:
        sys.exit("Anthropic API: no valid credentials. Set ANTHROPIC_API_KEY (or run `ant auth login`) and start again.")
    except anthropic.RateLimitError:
        sys.exit("Anthropic API: rate limit reached. Wait a minute and start again; finished photos are kept.")
    except anthropic.APIStatusError as e:
        if e.status_code >= 500:
            sys.exit(f"Anthropic API: server error {e.status_code}. Start again later; finished photos are kept.")
        if "credit balance" in str(e.message).lower() or e.status_code in (402, 403):
            sys.exit("Anthropic API: the account has no credit left (or no access). Top it up under Plans & Billing "
                     "and start again; finished photos are kept.")
        return None, f"api_error_{e.status_code}"
    except anthropic.APIConnectionError:
        sys.exit("Anthropic API: no connection. Check the network and start again; finished photos are kept.")
    SPENT["calls"] += 1
    SPENT["input_tokens"] += response.usage.input_tokens
    SPENT["output_tokens"] += response.usage.output_tokens
    usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
    if response.stop_reason == "refusal":
        return {"usage": usage}, "refusal"
    try:
        answer = json.loads(json_part(next(b.text for b in response.content if b.type == "text")))
    except (StopIteration, ValueError):
        return None, "invalid_output"
    answer["usage"] = usage
    if not valid(answer):
        return answer, "invalid_output"
    answer["seconds"] = round(time.time() - t, 1)
    return answer, None


def ask_openai(place, im, model, max_side, crop=True, effort=None):
    """Same question and same picture, answered by an OpenAI model. Needs `pip install openai` and
    OPENAI_API_KEY. The photo leaves this machine. `effort` (low | medium | high) switches reasoning on;
    None leaves the model's default."""
    import openai
    global _openai
    if _openai is None:
        _openai = openai.OpenAI()
    prompt = PROMPT.format(name=place["name"] or "unnamed", type=place["type"], where=where(im, crop), dist=round(im["dist_m"] or 10))
    request = dict(
        model=model,
        messages=[{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encode(im, max_side, crop)}},
            {"type": "text", "text": prompt}]}],
        response_format={"type": "json_schema", "json_schema": {"name": "entrance_check", "strict": True, "schema": CLAUDE_SCHEMA}})
    if effort:
        request["reasoning_effort"] = effort
    t = time.time()
    try:
        response = _openai.chat.completions.create(**request)
    except openai.AuthenticationError:
        sys.exit("OpenAI API: no valid credentials. Set OPENAI_API_KEY and start again.")
    except openai.RateLimitError as e:
        sys.exit(f"OpenAI API: rate limit or quota reached ({str(e)[:120]}). Start again later; finished photos are kept.")
    except openai.APIConnectionError:
        sys.exit("OpenAI API: no connection. Check the network and start again; finished photos are kept.")
    except openai.APIStatusError as e:
        if e.status_code >= 500:
            sys.exit(f"OpenAI API: server error {e.status_code}. Start again later; finished photos are kept.")
        return None, f"api_error_{e.status_code}"
    SPENT["calls"] += 1
    SPENT["input_tokens"] += response.usage.prompt_tokens
    SPENT["output_tokens"] += response.usage.completion_tokens
    usage = {"input_tokens": response.usage.prompt_tokens, "output_tokens": response.usage.completion_tokens}
    choice = response.choices[0]
    if getattr(choice.message, "refusal", None):
        return {"usage": usage}, "refusal"
    try:
        answer = json.loads(json_part(choice.message.content or ""))
    except ValueError:
        return None, "invalid_output"
    answer["usage"] = usage
    if not valid(answer):
        return answer, "invalid_output"
    answer["seconds"] = round(time.time() - t, 1)
    return answer, None


# ---- optional third backend: Google Gemini through the Gemini API ---------------------------------
DEFAULT_GEMINI = "gemini-pro-latest"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# Gemini's schema dialect: upper-case types, enums, and an explicit property order (entrance first).
GEMINI_SCHEMA = {"type": "OBJECT",
                 "properties": {**{k: {"type": "STRING", "enum": v} for k, v in ENUMS.items()},
                                "confidence": {"type": "NUMBER"}, "evidence": {"type": "STRING"}},
                 "required": list(ENUMS) + ["confidence", "evidence"],
                 "propertyOrdering": list(ENUMS) + ["confidence", "evidence"]}
_gemini_keys = None


def gemini_keys():
    """GEMINI_API_KEY or GEMINI_API_KEYS (comma-separated) from the environment or vision/.env.
    The first key is used; the next one only if a key is rejected (401/403)."""
    global _gemini_keys
    if _gemini_keys is None:
        raw = os.environ.get("GEMINI_API_KEYS") or os.environ.get("GEMINI_API_KEY") or ""
        env = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
        if not raw and os.path.exists(env):
            for line in open(env, encoding="utf-8"):
                k, _, v = line.strip().partition("=")
                if k in ("GEMINI_API_KEYS", "GEMINI_API_KEY") and v:
                    raw = v
        _gemini_keys = [k.strip() for k in raw.split(",") if k.strip()]
        if not _gemini_keys:
            sys.exit("Gemini: set GEMINI_API_KEY (or GEMINI_API_KEYS) in the environment or in vision/.env.")
    return _gemini_keys


def ask_gemini(place, im, model, max_side, crop=True):
    """Same question and same picture as ask_model(), answered by a Gemini model.
    The photo leaves this machine. The model's default temperature is kept (Gemini 3 and later are tuned for it)."""
    prompt = PROMPT.format(name=place["name"] or "unnamed", type=place["type"], where=where(im, crop), dist=round(im["dist_m"] or 10))
    body = {"contents": [{"role": "user", "parts": [
                {"inline_data": {"mime_type": "image/jpeg", "data": encode(im, max_side, crop)}},
                {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": GEMINI_SCHEMA}}
    keys = gemini_keys()
    t = time.time()
    for attempt in range(6):
        key = keys[0]
        try:
            r = requests.post(GEMINI_URL.format(model=model), json=body, headers={"x-goog-api-key": key}, timeout=300)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (401, 403) and len(keys) > 1:
            keys.pop(0)                                   # rejected key: try the next one
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(min(60, 2 ** attempt * 2))          # rate limit or overload: back off and retry
            continue
        if not r.ok:
            return None, f"api_error_{r.status_code}"
        data = r.json()
        if data.get("promptFeedback", {}).get("blockReason"):
            return None, "refusal"
        cand = (data.get("candidates") or [{}])[0]
        if cand.get("finishReason") in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "RECITATION"):
            return None, "refusal"
        text = "".join(part.get("text", "") for part in (cand.get("content") or {}).get("parts", []) if not part.get("thought"))
        try:
            answer = json.loads(json_part(text))
        except ValueError:
            return None, "invalid_output"
        if not valid(answer):
            return answer, "invalid_output"
        answer["seconds"] = round(time.time() - t, 1)
        if data.get("modelVersion"):
            answer["model_version"] = data["modelVersion"]
        return answer, None
    sys.exit("Gemini API: still failing after retries (rate limit or server error). Start again later; finished photos are kept.")


def bucket(r):
    """Deterministic rules: model perception -> (bucket, suggestion). Never returns 'yes'."""
    if not valid(r) or r["entrance_visible"] != "clear" or r["view_problem"] != "none" or r["confidence"] < 0.5:
        return "no_usable_view", None
    many = r["steps"] == "two_or_more" or r["step_height"] == "high_over_7cm"
    if many:
        return ("needs_human", None) if r["ramp_or_lift"] == "yes" else ("steps_visible", "no")
    if r["steps"] == "one":
        low = r["step_height"] in ("low_up_to_7cm", "flush_or_tiny")
        return "steps_visible", "limited" if low else "limited_or_no"
    if r["steps"] == "none_visible":
        return "looks_level", None
    return "no_usable_view", None


def to_prediction(rec):
    """Label for pipeline/evaluate_predictions.py. EVALUATION ONLY: 'looks_level' is scored as 'yes'
    so the false-green rate is measured; in the product it stays 'needs human confirmation'."""
    if rec["bucket"] == "steps_visible":
        return "no" if rec["suggestion"] == "no" else "limited"
    return "yes" if rec["bucket"] == "looks_level" else "unclear"


STEP_COUNT = {"none_visible": "0", "one": "1", "two_or_more": "2+"}
NOTE = {"looks_level": " No step seen; a human must confirm before it counts as accessible.",
        "needs_human": " Steps and a ramp: a human decides.",
        "no_usable_view": " Entrance not clearly visible: needs a volunteer visit."}


def ui_answer(rec, best, model):
    """The `ai` block of docs/data-contract.md (Max's UI), one per place."""
    rating = to_prediction(rec)
    reason = best.get("evidence") or ("Photo failed the quality check: " + ", ".join(best["quality_issues"])
                                      if best.get("quality_issues") else "")
    return {"model": model, "image_id": best["image_id"],
            "entrance_visible": best.get("entrance_visible") == "clear",
            "name_match": False if best.get("view_problem") == "wrong_building" else None,
            "step_count": STEP_COUNT.get(best.get("steps"), "unclear") if rec["bucket"] != "no_usable_view" else "unclear",
            "ramp_visible": best.get("ramp_or_lift") == "yes",
            # the model's confidence is about the steps; for an abstention it would read as "100% unclear"
            "rating": rating, "confidence": best.get("confidence") if rating != "unclear" else None,
            "reasoning": (reason.rstrip(".") + "." + NOTE.get(rec["bucket"], "")).strip(". ") + "."}


def place_record(place, rows, model):
    """One map pin. `status` stays 'ai_suggestion' until a human confirms it in the review UI."""
    by_id = {im["image_id"]: im for im in place["images"]}
    best = min(rows, key=lambda x: (BUCKET_RANK[x["bucket"]], -(x.get("confidence") or 0)))
    im = by_id[best["image_id"]]
    sugg = sorted({x["suggestion"] for x in rows if x["bucket"] == best["bucket"] and x["suggestion"]})
    suggestion = "no" if "no" in sugg else (sugg[0] if sugg else None)
    return {
        "osm_id": place["osm_id"], "name": place["name"], "type": place["type"],
        "lon": place["lon"], "lat": place["lat"],
        "osm_wheelchair": place.get("wheelchair") or None,      # known rating (evaluation set only)
        "status": "ai_suggestion",
        "bucket": best["bucket"],
        "suggestion": suggestion,
        "confidence": best.get("confidence"), "evidence": best.get("evidence"),
        "ai": ui_answer({"bucket": best["bucket"], "suggestion": suggestion}, best, model),
        "image": {k: im.get(k) for k in ("image_id", "mapillary_url", "file", "captured", "dist_m", "angle_off", "is_pano", "creator")},
        "per_image": [{k: x.get(k) for k in ("image_id", "bucket", "suggestion", "confidence", "quality_issues")} for x in rows],
        "model": model, "attribution": ATTRIBUTION,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("candidates", help="vlm_input_manifest.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--backend", choices=["ollama", "anthropic", "openai", "gemini"], default="ollama",
                    help="ollama = local model (default); anthropic = Claude, openai = GPT, gemini = Gemini, "
                         "through their APIs (photos leave this machine)")
    ap.add_argument("--model", default=None,
                    help=f"default: {DEFAULT_MODEL} (ollama), {DEFAULT_CLAUDE} (anthropic), {DEFAULT_OPENAI} (openai) "
                         f"or {DEFAULT_GEMINI} (gemini)")
    ap.add_argument("--effort", default=None, help="anthropic: low | medium | high | xhigh | max (default medium). "
                    "openai: low | medium | high switches reasoning on (default: the model's own default)")
    ap.add_argument("--budget-usd", type=float, help="anthropic and openai only: stop cleanly before the estimated cost of "
                    "this run passes this amount (finished photos are kept; start again to continue)")
    ap.add_argument("--limit", type=int, help="only the first N places (quick test)")
    ap.add_argument("--max-side", type=int, default=1024, help="resize longest side before sending")
    ap.add_argument("--all-images", action="store_true",
                    help="judge every image; default stops at the first image with a clear entrance")
    ap.add_argument("--first-only", action="store_true", help="judge only the best-ranked image per place")
    ap.add_argument("--no-crop", action="store_true", help="send the full photo (prompt v1 behaviour)")
    a = ap.parse_args()
    a.model = a.model or {"anthropic": DEFAULT_CLAUDE, "openai": DEFAULT_OPENAI, "gemini": DEFAULT_GEMINI}.get(a.backend, DEFAULT_MODEL)

    places = load_candidates(a.candidates)[: a.limit]
    raw_path = a.out + ".raw.jsonl"
    mine = lambda r: r.get("model") == a.model and r.get("prompt", "v1") == PROMPT_VERSION
    done = {(r["osm_id"], r["image_id"]) for r in read_jsonl(raw_path) if mine(r)}
    os.chdir(ROOT)                                   # image paths in candidates are repo-relative
    t0 = time.time()
    if a.budget_usd and a.backend != "ollama" and a.model not in PRICES:
        sys.exit(f"--budget-usd needs a known price for {a.model}; add it to CLAUDE_PRICES or OPENAI_PRICES.")
    over_budget = False
    with open(raw_path, "a") as fh:
        for i, p in enumerate(places, 1):
            if over_budget:
                break
            for im in p["images"][:1] if a.first_only else p["images"]:
                if (p["osm_id"], im["image_id"]) in done:
                    continue
                # Leave room for one more call at twice the average cost so far.
                cost = spent_usd(a.model) if a.backend != "ollama" else None
                if a.budget_usd and cost is not None and cost + 2 * cost / max(1, SPENT["calls"]) > a.budget_usd:
                    print(f"  budget reached: about ${cost:.2f} of ${a.budget_usd:.2f} spent after {SPENT['calls']} calls; stopping")
                    over_budget = True
                    break
                q = quality_check(im["file"])
                row = {"osm_id": p["osm_id"], "image_id": im["image_id"], "model": a.model, "prompt": PROMPT_VERSION,
                       "cropped": cropped(im, not a.no_crop),
                       "quality_issues": q["issues"], "blur": q["blur"], "brightness": q["brightness"]}
                if q["issues"]:
                    row.update(error="quality", bucket="no_usable_view", suggestion=None)
                else:
                    try:
                        if a.backend == "anthropic":
                            r, err = ask_claude(p, im, a.model, a.max_side, crop=not a.no_crop, effort=a.effort or "medium")
                        elif a.backend == "openai":
                            r, err = ask_openai(p, im, a.model, a.max_side, crop=not a.no_crop, effort=a.effort)
                        elif a.backend == "gemini":
                            r, err = ask_gemini(p, im, a.model, a.max_side, crop=not a.no_crop)
                        else:
                            r, err = ask_model(p, im, a.model, a.max_side, crop=not a.no_crop)
                    except requests.RequestException as e:
                        sys.exit(f"Ollama call failed ({e}). Is `ollama serve` running and the model pulled?")
                    if err and err.startswith("api_error"):
                        # Not an answer about the photo: do not record it, so the next run asks again.
                        print(f"  {p['osm_id']} {im['image_id']}: {err}, skipped (will be retried next run)")
                        continue
                    b, s = bucket(r)
                    row.update(r or {}, error=err, bucket=b, suggestion=s)
                fh.write(json.dumps(row) + "\n"); fh.flush()
                if row.get("entrance_visible") == "clear" and not a.all_images:
                    break
            if i % 10 == 0 or i == len(places):
                print(f"  {i}/{len(places)} places, {time.time() - t0:.0f}s")

    # A raw file can hold answers for photos that are not in this manifest (the manifest was rebuilt,
    # or several manifests share one raw file). Only photos of this manifest count.
    known = {(p["osm_id"], im["image_id"]) for p in places for im in p["images"]}
    rows = {}
    for r in read_jsonl(raw_path):
        if mine(r) and (r["osm_id"], r["image_id"]) in known:
            rows.setdefault(r["osm_id"], {})[r["image_id"]] = r
    out = [place_record(p, list(rows[p["osm_id"]].values()), a.model) for p in places if p["osm_id"] in rows]
    json.dump({"generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": a.model, "attribution": ATTRIBUTION,
               "places": out}, open(a.out, "w"), indent=1, ensure_ascii=False)
    with open(a.out.rsplit(".json", 1)[0] + "_predictions.jsonl", "w") as fh:
        for o in out:
            # one file for both: Max's ui/scripts/build_results.py and Kacper's evaluate_predictions.py
            fh.write(json.dumps({"poi_id": o["osm_id"], **o["ai"], "prediction": o["ai"]["rating"]},
                                ensure_ascii=False) + "\n")
    counts = {}
    for o in out:
        counts[o["bucket"]] = counts.get(o["bucket"], 0) + 1
    print(f"wrote {len(out)} places to {a.out}: {counts}")
    if a.backend != "ollama" and SPENT["calls"]:
        cost = spent_usd(a.model)
        print(f"API use in this run: {SPENT['calls']} calls, {SPENT['input_tokens']} input and {SPENT['output_tokens']} output "
              f"tokens" + (f", about ${cost:.2f}" if cost is not None else ""))


if __name__ == "__main__":
    main()
