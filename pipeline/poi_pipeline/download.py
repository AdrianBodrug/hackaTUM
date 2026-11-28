"""Step 4b: download chosen images; 360° panoramas are cropped towards the target in memory."""

from __future__ import annotations

import logging
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

import requests

from .http import atomic_write_bytes
from .models import Poi, ScoredImage
from .panorama import crop_panorama, relative_yaw

if TYPE_CHECKING:
    from .sources import ImageSources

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
    sources: "ImageSources",
    timeout_s: float,
) -> tuple[Path, DownloadStatus]:
    """Fetch the image (size per IMAGE_SIZE) to ``images/{osm_id}_{image_id}.jpg``; skip if it exists.

    Cached Mapillary responses can hold expired signed URLs, so on an expiry-like error we ask the
    provider for a fresh URL once and retry (other providers' URLs do not expire).

    360° panoramas (``scored.crop_panorama``): the full-resolution panorama is downloaded into
    memory, a flat perspective crop aimed at the target is saved, and the panorama is discarded.
    """
    path = image_path(images_dir, poi, scored.image.image_id)
    if path.exists() and path.stat().st_size > 0:
        return path, DownloadStatus.EXISTS

    img = scored.image
    pano = scored.crop_panorama and img.compass_angle is not None
    url = (img.full_url or img.thumb_1024_url) if pano else img.thumb_1024_url
    for attempt in range(2):
        if not url or attempt == 1:
            url = sources.fresh_url(img, full=pano)
            if not url:
                break
        try:
            resp = session.get(url, timeout=timeout_s)
        except requests.RequestException as exc:
            log.debug("download %s failed: %s", scored.image.image_id, exc)
            continue
        if resp.status_code == 200 and resp.headers.get("Content-Type", "image/jpeg").startswith("image/"):
            data = resp.content
            if pano:
                st = sources.settings
                try:
                    data = crop_panorama(data, relative_yaw(scored.target_bearing_degrees, img.compass_angle),
                                         st.pano_fov_deg, st.pano_pitch_deg, st.pano_crop_px)
                except Exception as exc:  # noqa: BLE001 - a corrupt panorama must not stop the run
                    log.warning("could not crop panorama %s: %s", img.image_id, exc)
                    break
            atomic_write_bytes(path, data)
            return path, DownloadStatus.DOWNLOADED
        if resp.status_code not in EXPIRED_STATUSES:
            log.debug("download %s: HTTP %s", scored.image.image_id, resp.status_code)
            break
    log.warning("could not download image %s for %s", scored.image.image_id, poi.poi_id)
    return path, DownloadStatus.FAILED
