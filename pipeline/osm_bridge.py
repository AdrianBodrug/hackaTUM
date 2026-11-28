#!/usr/bin/env python3
"""Bridge from the review UI to the OpenStreetMap SANDBOX (master.apis.dev.openstreetmap.org).

The UI hands over its human-made reviews; this module shows what would be sent (`preview`) and sends
it as one changeset (`send`). The rules are those of pipeline/export_osm.py: only ratings a human
confirmed or corrected, one `wheelchair=*` tag per place, existing different values are not replaced.
The sandbox has its own database, so places that do not exist there are created as test copies.

The target is fixed to the sandbox. The real OpenStreetMap cannot be reached through this module.

One-time setup for sending (reading and previewing work without it):

    1. Create an account on https://master.apis.dev.openstreetmap.org (separate from the real OSM).
    2. Register an application at https://master.apis.dev.openstreetmap.org/oauth2/applications/new
       Redirect URI: urn:ietf:wg:oauth:2.0:oob   Permission: "Modify the map" (write_api)
       Untick "Confidential application" (or put its secret into .env as OSM_CLIENT_SECRET).
    3. python pipeline/osm_bridge.py authorise <client id>      # prints a link; open it, allow, copy the code
    4. python pipeline/osm_bridge.py token <code>               # stores OSM_ACCESS_TOKEN in .env
    5. python pipeline/osm_bridge.py check                      # says whether the stored token may edit the sandbox
"""

from __future__ import annotations

import os
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_osm as ex  # noqa: E402

SITE = "https://master.apis.dev.openstreetmap.org"
API = ex.SANDBOX_API
REDIRECT = "urn:ietf:wg:oauth:2.0:oob"
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
MAX_PLACES = 300

WHY = {
    "bad_poi_id": "not a place from OpenStreetMap (for example an uploaded photo)",
    "no_rating": "has no rating",
    "google_derived": "its photos are not open data",
    "photo_source_unknown": "the photo source is unknown",
    "no position to mirror the place": "has no position",
}


def env_value(name: str) -> str | None:
    """From the environment, else from the repo's .env (so a token added later works without a restart)."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip().removeprefix("export ").strip() == name and value.strip():
                return value.strip().strip("'\"")
    except OSError:
        pass
    return None


def save_env(name: str, value: str) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [line for line in lines if not re.match(rf"\s*(export\s+)?{re.escape(name)}\s*=", line)]
    ENV_FILE.write_text("\n".join(lines + [f"{name}={value}"]) + "\n", encoding="utf-8")


class PrefetchedApi(ex.Api):
    """Reads many elements at once, then answers from memory. Keeps a preview of dozens of places short."""

    def __init__(self, base: str, token: str | None = None) -> None:
        super().__init__(base, token)
        self.cache: dict[tuple[str, int], ex.Element | None | Exception] = {}

    def prefetch(self, ids: list[tuple[str, int]]) -> None:
        def read(key: tuple[str, int]) -> None:
            try:
                self.cache[key] = super(PrefetchedApi, self).element(*key)
            except requests.RequestException as error:
                self.cache[key] = error

        with ThreadPoolExecutor(8) as pool:
            list(pool.map(read, [key for key in dict.fromkeys(ids) if key not in self.cache]))

    def element(self, kind: str, osm_id: int) -> ex.Element | None:
        key = (kind, osm_id)
        if key not in self.cache:
            self.prefetch([key])
        found = self.cache[key]
        if isinstance(found, Exception):
            raise found
        # A copy: the plan changes the tags of what it is given.
        return None if found is None else ex.Element(found.kind, found.id, found.version, dict(found.tags), found.lat,
                                                     found.lon, list(found.nds), list(found.members))

    def account(self) -> str | None:
        """Display name of the account the token belongs to, or None if there is no working token."""
        if not self.token:
            return None
        try:
            r = self.session.get(f"{self.base}/user/details", headers=self._auth(), timeout=30)
        except requests.RequestException:
            return None
        if not r.ok:
            return None
        user = ET.fromstring(r.text).find("user")
        return user.get("display_name") if user is not None else None

    def may_write(self) -> bool:
        """Is there a token the server accepts for editing? Works with the write_api permission alone
        (the account's name needs a second permission, which the setup does not ask for)."""
        if not self.token:
            return False
        try:
            r = self.session.get(f"{self.base}/permissions", headers=self._auth(), timeout=30)
        except requests.RequestException:
            return False
        return r.ok and 'name="allow_write_api"' in r.text


def explain(row: dict[str, Any]) -> dict[str, Any]:
    """Adds `action` (create | modify | skipped) and a plain sentence `detail` to a report row."""
    result = row.get("result", "")
    if result.startswith("create"):
        row["action"], row["detail"] = "create", "A test copy of the place is created in the sandbox, with this rating."
    elif result.startswith("modify"):
        row["action"], row["detail"] = "modify", "The rating is added to the place in the sandbox."
    else:
        reason = result.removeprefix("skipped: ")
        if reason.startswith("not_human_rated"):
            text = "not rated by a human"
        elif reason.startswith("already wheelchair="):
            text = f"the sandbox already has this rating ({reason.split('=', 1)[1]})"
        elif reason.startswith("conflict"):
            text = f"the sandbox already has a different rating ({reason.rsplit('=', 1)[-1]})"
        else:
            text = WHY.get(reason, reason)
        row["action"], row["detail"] = "skipped", f"Left out: {text}."
    return row


def plan_for(reviews: list[dict[str, Any]], target: PrefetchedApi, live: PrefetchedApi) -> tuple[list[ex.Decision], ex.Plan]:
    if not isinstance(reviews, list) or any(not isinstance(r, dict) for r in reviews):
        raise ValueError("Expected a list of reviews.")
    if len(reviews) > MAX_PLACES:
        raise ValueError(f"At most {MAX_PLACES} reviews at a time.")
    # The sandbox is a test server: every human-made review may go there, whatever its photo source.
    decisions = ex.select(reviews, {}, allow_google=True)
    ids = [(d.poi_id.split("/")[0], int(d.poi_id.split("/")[1])) for d in decisions if d.reason is None]
    target.prefetch(ids)
    live.prefetch(ids)
    return decisions, ex.build_plan(decisions, target, live, mirror=True, overwrite=False)


def preview(reviews: list[dict[str, Any]], token: str | None = None, target: PrefetchedApi | None = None,
            live: PrefetchedApi | None = None) -> dict[str, Any]:
    target = target or PrefetchedApi(API, token)
    decisions, plan = plan_for(reviews, target, live or PrefetchedApi(ex.LIVE_READ_API))
    return {"target": SITE, "connected": target.may_write(), "account": target.account(),
            "create": len(plan.create), "modify": len(plan.modify),
            "changes": len(plan.create) + len(plan.modify), "places": [explain(row) for row in plan.rows],
            "changeset_tags": ex.changeset_tags(decisions, plan, sandbox=True)}


def send(reviews: list[dict[str, Any]], token: str | None, target: PrefetchedApi | None = None,
         live: PrefetchedApi | None = None) -> dict[str, Any]:
    if not token:
        raise PermissionError("No sandbox access token. See the setup steps in pipeline/osm_bridge.py.")
    target = target or PrefetchedApi(API, token)
    if ex.is_production(target.base):
        raise PermissionError("This bridge only writes to the sandbox.")
    decisions, plan = plan_for(reviews, target, live or PrefetchedApi(ex.LIVE_READ_API))
    result = {"target": SITE, "create": len(plan.create), "modify": len(plan.modify),
              "changes": len(plan.create) + len(plan.modify), "places": [explain(row) for row in plan.rows]}
    if not result["changes"]:
        return {**result, "changeset": None, "changeset_url": None}
    changeset = target.create_changeset(ex.changeset_tags(decisions, plan, sandbox=True))
    try:
        diff = target.upload(changeset, ex.osmchange(plan, changeset))
    finally:
        target.close(changeset)
    # Where each place now lives in the sandbox.
    new_ids = {el.get("old_id"): (el.tag, el.get("new_id")) for el in ET.fromstring(diff)} if diff.strip() else {}
    for row in plan.rows:
        placeholder = re.search(r"placeholder id (-\d+)", row.get("result", ""))
        modified = re.match(r"modify (\w+)/(\d+)", row.get("result", ""))
        if placeholder and placeholder.group(1) in new_ids:
            kind, new_id = new_ids[placeholder.group(1)]
            row["sandbox_url"] = f"{SITE}/{kind}/{new_id}"
        elif modified:
            row["sandbox_url"] = f"{SITE}/{modified.group(1)}/{modified.group(2)}"
    return {**result, "changeset": changeset, "changeset_url": f"{SITE}/changeset/{changeset}"}


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "authorise":
        save_env("OSM_CLIENT_ID", argv[1])
        query = urlencode({"client_id": argv[1], "redirect_uri": REDIRECT, "response_type": "code", "scope": "write_api"})
        print(f"Open this link, allow access, and copy the code it shows:\n\n  {SITE}/oauth2/authorize?{query}\n\n"
              "Then run: python pipeline/osm_bridge.py token <code>")
        return 0
    if len(argv) == 2 and argv[0] == "token":
        client_id = env_value("OSM_CLIENT_ID")
        if not client_id:
            print("Run the 'authorise <client id>' step first.", file=sys.stderr)
            return 2
        form = {"grant_type": "authorization_code", "code": argv[1], "redirect_uri": REDIRECT, "client_id": client_id}
        if env_value("OSM_CLIENT_SECRET"):
            form["client_secret"] = env_value("OSM_CLIENT_SECRET")
        r = requests.post(f"{SITE}/oauth2/token", data=form, headers={"User-Agent": ex.USER_AGENT}, timeout=60)
        token = r.json().get("access_token") if r.headers.get("Content-Type", "").startswith("application/json") else None
        if not r.ok or not token:
            print(f"The sandbox did not issue a token (HTTP {r.status_code}): {r.text[:300]}", file=sys.stderr)
            return 1
        save_env("OSM_ACCESS_TOKEN", token)
        print(f"Token stored in {ENV_FILE.name} as OSM_ACCESS_TOKEN (not shown here).")
        argv = ["check"]
    if argv == ["check"]:
        api = PrefetchedApi(API, env_value("OSM_ACCESS_TOKEN"))
        ok, name = api.may_write(), api.account()
        print(f"Connected to the sandbox{f' as {name}' if name else ''}: the token may edit the map." if ok
              else "No working sandbox token yet.")
        return 0 if ok else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
