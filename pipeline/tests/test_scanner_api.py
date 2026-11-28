"""API input validation (no database needed: these requests are rejected before any query)."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scanner.api import app  # noqa: E402

client = TestClient(app)


def test_zoomed_out_viewport_is_rejected():
    r = client.post("/api/scan-viewport", json={"south": 48.0, "west": 11.3, "north": 48.3, "east": 11.8})
    assert r.status_code == 422 and "Zoom in" in r.json()["detail"]


def test_inverted_or_out_of_range_viewport_is_rejected():
    assert client.post("/api/scan-viewport", json={"south": 48.2, "west": 11.5, "north": 48.1, "east": 11.6}).status_code == 422
    assert client.post("/api/scan-viewport", json={"south": 95, "west": 11.5, "north": 96, "east": 11.6}).status_code == 422
    assert client.get("/api/scan-viewport", params={"south": 48.2, "west": 11.5, "north": 48.1, "east": 11.6}).status_code == 422
