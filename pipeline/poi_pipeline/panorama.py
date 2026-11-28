"""Turn a 360° equirectangular panorama into a flat perspective view aimed at the target.

Convention (verified in tests/test_panorama.py): the panorama's centre column looks along the
camera heading; py360convert's ``u_deg`` is positive to the right (clockwise), ``v_deg`` negative
looks down. So ``u_deg = relative_yaw = (target_bearing - heading + 180) % 360 - 180``.
"""

from __future__ import annotations

import io
import threading

import numpy as np
import py360convert
from PIL import Image

# Equirectangular panoramas can be 8k x 4k; the projection allocates several float copies, so
# limit concurrent crops and downscale to what a 70° crop at 1024 px actually needs.
_CONCURRENCY = threading.BoundedSemaphore(2)


def relative_yaw(target_bearing: float, heading: float) -> float:
    """Signed angle of the target from the panorama centre, in [-180, 180): + = right."""
    return (target_bearing - heading + 180.0) % 360.0 - 180.0


def crop_panorama(
    data: bytes, yaw_deg: float, fov_deg: float = 70.0, pitch_deg: float = -5.0, size_px: int = 1024,
    quality: int = 90,
) -> bytes:
    """Perspective crop (``size_px`` square, ``fov_deg`` wide) of an equirectangular JPEG, as JPEG bytes."""
    with _CONCURRENCY:
        img = Image.open(io.BytesIO(data)).convert("RGB")
        # Width needed so the crop is not upsampled: size_px pixels must span fov_deg of 360°.
        needed_w = int(size_px * 360 / fov_deg * 1.1)
        if img.width > needed_w:
            img = img.resize((needed_w, needed_w // 2), Image.LANCZOS)
        elif img.width != 2 * img.height:
            img = img.resize((img.width, img.width // 2), Image.LANCZOS)  # tolerate slightly off ratios
        persp = py360convert.e2p(np.asarray(img), fov_deg=fov_deg, u_deg=yaw_deg, v_deg=pitch_deg,
                                 out_hw=(size_px, size_px), mode="bilinear")
        out = io.BytesIO()
        Image.fromarray(np.clip(persp, 0, 255).astype(np.uint8)).save(out, "JPEG", quality=quality)
        return out.getvalue()
