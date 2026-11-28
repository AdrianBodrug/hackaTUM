#!/usr/bin/env python3
"""Turn human-reviewed ratings into an osmChange and (optionally) upload it to the OSM sandbox.

    # 1. In the UI: "Export reviews as JSON" -> reviews-2026-11-28.json
    # 2. Build the change and look at it (nothing is sent):
    python pipeline/export_osm.py reviews-2026-11-28.json --mirror
    # 3. Upload to the sandbox (master.apis.dev.openstreetmap.org) as one changeset:
    OSM_ACCESS_TOKEN=... python pipeline/export_osm.py reviews-2026-11-28.json --mirror --upload

What goes out (everything else is listed in the report with the reason it was left out):
  * only reviews a HUMAN made: status "confirmed" or "corrected" with rating yes | limited | no.
    AI-only answers and "entrance not visible" never leave this machine.
  * only places whose photos are open data. A place whose reviewer saw Google Street View photos is
    skipped: Google imagery may not be used to derive OSM data. --allow-google-derived lifts this for
    the sandbox only (it is refused together with the production API).
  * the tag wheelchair=<rating>, added to the element as it is NOW on the target server. If the
    element already has a different wheelchair=* it is a conflict and skipped (--overwrite to replace);
    the same value is skipped as already done.

The sandbox has its own small database: the real Munich ids do not exist there. --mirror creates a
node in the sandbox for each missing place (its name and amenity/shop tags read from the live OSM
API, read-only, at the place's position) and tags that. Without --mirror such places are skipped.

Auth (only for --upload): an OAuth 2.0 access token with the write_api scope for the target server,
in OSM_ACCESS_TOKEN. For the sandbox: register an OAuth 2 application at
https://master.apis.dev.openstreetmap.org/oauth2/applications (redirect URI
urn:ietf:wg:oauth:2.0:oob), authorise it once and use the token.

The production API (api.openstreetmap.org) is refused unless --allow-production is given. Before any
production import, follow the OSM Import / Automated Edits guidelines and get community sign-off.

Input: the UI export (docs/data-contract.md). The extra fields the UI writes since this script exists
(name, lat, lon, photo_providers, ...) are used when present; with --results results.json the
photo sources are taken from there for older exports. Outputs <out>.osc and <out>.report.json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

SANDBOX_API = "https://master.apis.dev.openstreetmap.org/api/0.6"
PRODUCTION_API = "https://api.openstreetmap.org/api/0.6"
LIVE_READ_API = PRODUCTION_API  # read-only source for --mirror
USER_AGENT = "wheelmap-mission-control/0.1 (hackaTUM 2026)"
CREATED_BY = "Wheelmap Mission Control (hackaTUM 2026)"
RATINGS = ("yes", "limited", "no")
HUMAN = ("confirmed", "corrected")
OPEN_PROVIDERS = {"mapillary", "panoramax", "kartaview", "wikimedia"}
PROVIDER_SOURCE = {"mapillary": "Mapillary", "panoramax": "Panoramax", "kartaview": "KartaView",
                   "wikimedia": "Wikimedia Commons"}


def is_production(api: str) -> bool:
    return "dev.openstreetmap.org" not in api and "localhost" not in api and "127.0.0.1" not in api


# ---------------------------------------------------------------------------------------
# Selecting what may go out (pure)
# ---------------------------------------------------------------------------------------


@dataclass
class Decision:
    review: dict[str, Any]
    reason: str | None = None  # None = goes out

    @property
    def poi_id(self) -> str:
        return self.review["poi_id"]


def load_results_providers(path: Path | None) -> dict[str, dict[str, Any]]:
    """poi_id -> {photo_providers, ai_photo_provider, name, lat, lon, ...} from a results.json."""
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for p in data.get("pois", data if isinstance(data, list) else []):
        cands = p.get("candidates") or []
        ai = p.get("ai") or {}
        by_id = {c.get("image_id"): c.get("provider", "mapillary") for c in cands}
        image_id = ai.get("image_id")
        out[p["poi_id"]] = {
            "photo_providers": sorted({c.get("provider", "mapillary") for c in cands}),
            "ai_photo_provider": (by_id.get(image_id) or ("google" if str(image_id).startswith("google:") else "mapillary"))
            if image_id else None,
            "name": p.get("name"), "category": p.get("category"), "category_key": p.get("category_key"),
            "lat": p.get("lat"), "lon": p.get("lon"),
        }
    return out


def select(reviews: list[dict[str, Any]], extra: dict[str, dict[str, Any]], allow_google: bool) -> list[Decision]:
    """One decision per review, in input order. The newest review per place wins."""
    latest: dict[str, dict[str, Any]] = {}
    for r in reviews:
        merged = {**extra.get(r.get("poi_id", ""), {}), **{k: v for k, v in r.items() if v is not None}}
        prev = latest.get(merged.get("poi_id"))
        if prev is None or (merged.get("reviewed_at") or "") >= (prev.get("reviewed_at") or ""):
            latest[merged.get("poi_id")] = merged
    out = []
    for r in latest.values():
        pid = r.get("poi_id") or ""
        if pid.split("/")[0] not in ("node", "way", "relation") or not pid.split("/")[-1].isdigit():
            out.append(Decision(r, "bad_poi_id"))
        elif r.get("status") not in HUMAN:
            out.append(Decision(r, f"not_human_rated ({r.get('status')})"))
        elif r.get("rating") not in RATINGS:
            out.append(Decision(r, "no_rating"))
        elif not allow_google and google_derived(r):
            out.append(Decision(r, "google_derived"))
        elif "photo_providers" not in r and not allow_google:
            out.append(Decision(r, "photo_source_unknown"))
        else:
            out.append(Decision(r))
    return out


def google_derived(r: dict[str, Any]) -> bool:
    providers = set(r.get("photo_providers") or [])
    return "google" in providers or r.get("ai_photo_provider") == "google"


def changeset_source(decisions: list[Decision]) -> str:
    seen = Counter(p for d in decisions if d.reason is None for p in d.review.get("photo_providers") or [])
    names = [PROVIDER_SOURCE[p] for p, _ in seen.most_common() if p in PROVIDER_SOURCE]
    return ";".join(["street-level imagery"] + names) if names else "street-level imagery"


# ---------------------------------------------------------------------------------------
# Elements on the target server
# ---------------------------------------------------------------------------------------


@dataclass
class Element:
    kind: str  # node | way | relation
    id: int
    version: int | None  # None = to be created
    tags: dict[str, str]
    lat: float | None = None
    lon: float | None = None
    nds: list[int] = field(default_factory=list)
    members: list[dict[str, str]] = field(default_factory=list)


def parse_element(xml_text: str) -> Element:
    el = ET.fromstring(xml_text)[0]
    return Element(
        kind=el.tag, id=int(el.get("id")), version=int(el.get("version")),
        tags={t.get("k"): t.get("v") for t in el.findall("tag")},
        lat=float(el.get("lat")) if el.get("lat") else None, lon=float(el.get("lon")) if el.get("lon") else None,
        nds=[int(n.get("ref")) for n in el.findall("nd")],
        members=[dict(m.attrib) for m in el.findall("member")],
    )


class Api:
    def __init__(self, base: str, token: str | None = None, session: requests.Session | None = None) -> None:
        self.base = base.rstrip("/")
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.token = token

    def _auth(self) -> dict[str, str]:
        if not self.token:
            raise SystemExit("--upload needs OSM_ACCESS_TOKEN (OAuth 2.0, write_api scope). See --help.")
        return {"Authorization": f"Bearer {self.token}"}

    def element(self, kind: str, osm_id: int) -> Element | None:
        """The element as it is now, or None if this server does not have it (or it is deleted)."""
        r = self.session.get(f"{self.base}/{kind}/{osm_id}", timeout=60)
        if r.status_code in (404, 410):
            return None
        r.raise_for_status()
        return parse_element(r.text)

    def create_changeset(self, tags: dict[str, str]) -> int:
        osm = ET.Element("osm")
        cs = ET.SubElement(osm, "changeset")
        for k, v in tags.items():
            ET.SubElement(cs, "tag", k=k, v=v)
        r = self.session.put(f"{self.base}/changeset/create", data=ET.tostring(osm, encoding="utf-8"),
                             headers={**self._auth(), "Content-Type": "text/xml"}, timeout=60)
        r.raise_for_status()
        return int(r.text.strip())

    def upload(self, changeset: int, osc: bytes) -> str:
        r = self.session.post(f"{self.base}/changeset/{changeset}/upload", data=osc,
                              headers={**self._auth(), "Content-Type": "text/xml"}, timeout=300)
        if not r.ok:
            raise RuntimeError(f"upload failed: HTTP {r.status_code}: {r.text[:500]}")
        return r.text

    def close(self, changeset: int) -> None:
        self.session.put(f"{self.base}/changeset/{changeset}/close", headers=self._auth(), timeout=60).raise_for_status()


# ---------------------------------------------------------------------------------------
# Building the change
# ---------------------------------------------------------------------------------------

MIRROR_KEYS = ("name", "amenity", "shop", "addr:street", "addr:housenumber", "addr:postcode", "addr:city")


@dataclass
class Plan:
    modify: list[Element] = field(default_factory=list)
    create: list[Element] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)  # report, one per input place


def build_plan(decisions: list[Decision], target: Api, live: Api | None, mirror: bool, overwrite: bool) -> Plan:
    plan = Plan()
    next_id = -1
    for d in decisions:
        row = {"poi_id": d.poi_id, "name": d.review.get("name"), "rating": d.review.get("rating"),
               "status": d.review.get("status")}
        plan.rows.append(row)
        if d.reason:
            row["result"] = f"skipped: {d.reason}"
            continue
        kind, osm_id = d.poi_id.split("/")
        rating = d.review["rating"]
        el = target.element(kind, int(osm_id))
        if el is not None and is_sandbox(target) and not same_place(el, d.review):
            # The sandbox numbers its elements independently: this id is some unrelated test object.
            row["note"] = f"sandbox {kind}/{osm_id} is a different object ({el.tags.get('name') or 'unnamed'})"
            el = None
        if el is None:
            if not mirror:
                row["result"] = "skipped: not on the target server (use --mirror for the sandbox)"
                continue
            name = d.review.get("name") or ""
            tags = {"name": "" if name == "Unnamed" else name}  # "Unnamed" is the UI's placeholder, not a name
            if d.review.get("category_key") and d.review.get("category"):
                tags[d.review["category_key"]] = d.review["category"]
            if live is not None:
                try:
                    src = live.element(kind, int(osm_id))
                except requests.RequestException:
                    src = None
                if src is not None:
                    tags.update({k: v for k, v in src.tags.items() if k in MIRROR_KEYS})
                    if src.lat is not None and d.review.get("lat") is None:
                        d.review["lat"], d.review["lon"] = src.lat, src.lon
                if src is not None and "wheelchair" in src.tags:
                    row["live_wheelchair"] = src.tags["wheelchair"]
            if d.review.get("lat") is None or d.review.get("lon") is None:
                row["result"] = "skipped: no position to mirror the place"
                continue
            tags = {k: v for k, v in tags.items() if v}
            tags["wheelchair"] = rating
            tags["note"] = f"Sandbox mirror of https://www.openstreetmap.org/{d.poi_id}"
            plan.create.append(Element("node", next_id, None, tags, float(d.review["lat"]), float(d.review["lon"])))
            row["result"] = f"create (mirror of {d.poi_id}, placeholder id {next_id})"
            next_id -= 1
            continue
        current = el.tags.get("wheelchair")
        if current == rating:
            row["result"] = "skipped: already wheelchair=" + current
            continue
        if current and not overwrite:
            row["result"] = f"skipped: conflict, the server already says wheelchair={current}"
            continue
        el.tags["wheelchair"] = rating
        plan.modify.append(el)
        row["result"] = f"modify {kind}/{osm_id} v{el.version}: wheelchair={current or '(none)'} -> {rating}"
    return plan


def is_sandbox(api: Api) -> bool:
    return not is_production(api.base)


def same_place(el: Element, review: dict[str, Any]) -> bool:
    """Does the element look like the reviewed place? Same name, or same amenity/shop value."""
    name = (review.get("name") or "").strip().lower()
    if name and name != "unnamed" and (el.tags.get("name") or "").strip().lower() == name:
        return True
    key, category = review.get("category_key"), review.get("category")
    return bool(key and category and el.tags.get(key) == category)


def osmchange(plan: Plan, changeset: int | str = 0) -> bytes:
    root = ET.Element("osmChange", version="0.6", generator=CREATED_BY)

    def add(parent: ET.Element, el: Element) -> None:
        attrs = {"id": str(el.id), "changeset": str(changeset)}
        if el.version is not None:
            attrs["version"] = str(el.version)
        if el.kind == "node":
            attrs.update(lat=f"{el.lat:.7f}", lon=f"{el.lon:.7f}")
        x = ET.SubElement(parent, el.kind, attrs)
        for ref in el.nds:
            ET.SubElement(x, "nd", ref=str(ref))
        for m in el.members:
            ET.SubElement(x, "member", m)
        for k, v in sorted(el.tags.items()):
            ET.SubElement(x, "tag", k=k, v=v)

    if plan.create:
        block = ET.SubElement(root, "create")
        for el in plan.create:
            add(block, el)
    if plan.modify:
        block = ET.SubElement(root, "modify")
        for el in plan.modify:
            add(block, el)
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def changeset_tags(decisions: list[Decision], plan: Plan, sandbox: bool) -> dict[str, str]:
    n = len(plan.modify) + len(plan.create)
    return {
        "comment": f"Add wheelchair accessibility for {n} place{'s' if n != 1 else ''}, "
                   "each rated by a human reviewer from street-level photos" + (" (sandbox test)" if sandbox else ""),
        "created_by": CREATED_BY,
        "source": changeset_source(decisions),
        "hashtags": "#wheelmap;#hackaTUM",
        "review_requested": "yes",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reviews", type=Path, help="the UI's 'Export reviews as JSON' file")
    ap.add_argument("--results", type=Path, help="results.json, for photo sources of older exports")
    ap.add_argument("--api", default=SANDBOX_API, help=f"target API (default: the sandbox {SANDBOX_API})")
    ap.add_argument("--mirror", action="store_true", help="sandbox: create missing places as new nodes")
    ap.add_argument("--overwrite", action="store_true", help="replace a different existing wheelchair=* value")
    ap.add_argument("--allow-google-derived", action="store_true", help="sandbox only: also export Google-based reviews")
    ap.add_argument("--upload", action="store_true", help="send the change (default: only write the files)")
    ap.add_argument("--allow-production", action="store_true", help="permit the real OSM API (see --help first)")
    ap.add_argument("--out", type=Path, help="output prefix (default: next to the reviews file)")
    a = ap.parse_args(argv)

    production = is_production(a.api)
    if production and not a.allow_production:
        print(f"error: {a.api} is the real OpenStreetMap. Use the sandbox, or --allow-production after community "
              "sign-off (OSM Import / Automated Edits guidelines).", file=sys.stderr)
        return 2
    if production and (a.allow_google_derived or a.mirror):
        print("error: --allow-google-derived and --mirror are for the sandbox only.", file=sys.stderr)
        return 2

    reviews = json.loads(a.reviews.read_text(encoding="utf-8"))
    decisions = select(reviews, load_results_providers(a.results), a.allow_google_derived)
    target = Api(a.api, os.environ.get("OSM_ACCESS_TOKEN"))
    live = Api(LIVE_READ_API) if a.mirror else None
    plan = build_plan(decisions, target, live, a.mirror, a.overwrite)

    out = a.out or a.reviews.with_suffix("")
    tags = changeset_tags(decisions, plan, sandbox=not production)
    report: dict[str, Any] = {"api": a.api, "changeset_tags": tags, "modify": len(plan.modify),
                              "create": len(plan.create), "places": plan.rows}
    changes = len(plan.modify) + len(plan.create)
    if a.upload and changes:
        cs = target.create_changeset(tags)
        try:
            diff = target.upload(cs, osmchange(plan, cs))
        finally:
            target.close(cs)
        site = a.api.split("/api/")[0]
        report.update(changeset=cs, changeset_url=f"{site}/changeset/{cs}", diff_result=diff)
        print(f"uploaded changeset {cs}: {site}/changeset/{cs}")
    Path(f"{out}.osc").write_bytes(osmchange(plan, report.get("changeset", 0)))
    Path(f"{out}.report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = Counter(r["result"].split(":")[0].split(" (")[0] for r in plan.rows)
    print(f"{len(plan.rows)} reviewed places: " + ", ".join(f"{v} {k}" for k, v in summary.most_common()))
    print(f"wrote {out}.osc ({changes} changes) and {out}.report.json")
    if not a.upload and changes:
        print("nothing sent. Add --upload (with OSM_ACCESS_TOKEN) to create the changeset.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
