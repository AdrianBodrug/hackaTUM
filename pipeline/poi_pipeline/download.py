"""Step 4b: download chosen Mapillary thumbnails."""

from __future__ import annotations

import logging
from enum import Enum
from pathlib import Path

import requests

from .http import atomic_write_bytes
from .mapillary import MapillaryClient
from .models import Poi, ScoredImage

log = logging.getLogger(__name__)

# Signed CDN URLs answer with one of these once they have expired.
EXPIRED_STATUSES = {400, 403, 404, 410}


class DownloadStatus(str, Enum):
    DOWNLOADED = "downloaded"
    EXISTS = "exists"
    FAILED = "failed"


def image_path(images_dir: Path, poi: Poi, image_id: str) -> Path:
    return images_dir / f"{poi.osm_id}_{image_id}.jpg"


def download_image(
    poi: Poi,
    scored: ScoredImage,
    images_dir: Path,
    session: requests.Session,
    client: MapillaryClient,
    timeout_s: float,
) -> tuple[Path, DownloadStatus]:
    """Fetch ``thumb_1024_url`` to ``images/{osm_id}_{image_id}.jpg``; skip if it already exists.

    Cached API responses can hold expired signed URLs, so on an expiry-like error we ask the Graph
    API for a fresh URL once and retry.
    """
    path = image_path(images_dir, poi, scored.image.image_id)
    if path.exists() and path.stat().st_size > 0:
        return path, DownloadStatus.EXISTS

    url = scored.image.thumb_1024_url
    for attempt in range(2):
        if not url or attempt == 1:
            url = client.fresh_thumb_url(scored.image.image_id)
            if not url:
                break
        try:
            resp = session.get(url, timeout=timeout_s)
        except requests.RequestException as exc:
            log.debug("download %s failed: %s", scored.image.image_id, exc)
            continue
        if resp.status_code == 200 and resp.headers.get("Content-Type", "image/jpeg").startswith("image/"):
            atomic_write_bytes(path, resp.content)
            return path, DownloadStatus.DOWNLOADED
        if resp.status_code not in EXPIRED_STATUSES:
            log.debug("download %s: HTTP %s", scored.image.image_id, resp.status_code)
            break
    log.warning("could not download image %s for %s", scored.image.image_id, poi.poi_id)
    return path, DownloadStatus.FAILED
