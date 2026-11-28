"""Steps 3 and 4a: keep only images that look at the target, then rank and pick the best few."""

from __future__ import annotations

from datetime import datetime, timezone

from .config import Settings
from .geo import angle_diff_deg, haversine_m, initial_bearing_deg
from .models import FunnelStats, MapillaryImage, Poi, ScoredImage

SECONDS_PER_YEAR = 365.25 * 86400


def filter_images(
    poi: Poi,
    images: list[MapillaryImage],
    settings: Settings,
    now: datetime | None = None,
) -> tuple[list[ScoredImage], FunnelStats]:
    """Apply the distance, panorama, age and camera-heading (field-of-view) filters.

    The heading test: compute the forward azimuth from the *camera* to the *target* and compare it
    with the direction the camera was pointing (``computed_compass_angle``). Images whose shortest
    angular difference exceeds ``MAX_ANGLE_DIFF_DEGREES`` are dropped.

    * Radius: ``SEARCH_RADIUS_METERS``, or ``CIVIC_SEARCH_RADIUS_METERS`` for civic categories.
    * 360° panoramas always contain the target, but need a heading so the crop can be aimed.
    * Wikimedia Commons photos have no heading; the client already matched them to the place by
      name, so they use their own distance limit and skip the heading test.
    """
    now = now or datetime.now(timezone.utc)
    stats = FunnelStats(images_returned_by_api=len(images))
    kept: list[ScoredImage] = []
    any_in_radius = False
    radius = settings.radius_for(poi.category)

    for img in images:
        d = haversine_m(img.lat, img.lon, poi.target_lat, poi.target_lon)
        named = img.provider == "wikimedia"
        if d > (settings.wikimedia_max_distance_m if named else radius):
            stats.images_dropped_distance += 1
            continue
        any_in_radius = True
        if d < settings.min_distance_meters and not named:
            stats.images_dropped_too_close += 1
            continue
        if not img.thumb_1024_url:
            # Some images (unprocessed / removed) have no thumbnail; drop before ranking so the
            # next-best image takes the slot.
            stats.images_dropped_no_thumbnail += 1
            continue
        if img.is_pano and not settings.include_panoramas:
            stats.images_dropped_pano += 1
            continue
        if settings.max_image_age_years > 0 and img.captured_at is not None:
            age_years = (now - img.captured_at).total_seconds() / SECONDS_PER_YEAR
            if age_years > settings.max_image_age_years:
                stats.images_dropped_too_old += 1
                continue

        target_bearing = initial_bearing_deg(img.lat, img.lon, poi.target_lat, poi.target_lon)
        heading_ok = img.compass_angle is not None and (
            img.angle_source == "computed_compass_angle" or settings.allow_raw_compass_fallback
        )
        diff: float | None
        if named:
            diff = None  # matched by name; Commons has no camera heading
        elif img.is_pano:
            # A 360° image always contains the target. Cropping needs the heading to aim the crop;
            # without cropping the raw panorama is delivered and the VLM gets the whole sphere.
            if settings.crop_panoramas and not heading_ok:
                stats.images_dropped_no_heading += 1
                continue
            diff = angle_diff_deg(target_bearing, img.compass_angle) if heading_ok else 0.0
        else:
            if not heading_ok:
                stats.images_dropped_no_heading += 1
                continue
            diff = angle_diff_deg(target_bearing, img.compass_angle)
            if diff > settings.max_angle_diff_degrees:
                stats.images_dropped_angle += 1
                continue

        kept.append(
            ScoredImage(
                image=img,
                distance_meters=round(d, 2),
                target_bearing_degrees=round(target_bearing, 2),
                angle_diff_degrees=round(diff, 2) if diff is not None else None,
                crop_panorama=img.is_pano and settings.crop_panoramas,
            )
        )

    stats.images_passed_filter = len(kept)
    stats.pois_with_any_image_in_radius = int(any_in_radius)
    stats.pois_with_facing_image = int(bool(kept))
    for s in kept:
        s.score = round(score_image(s, settings, now), 4)
    return kept, stats


def score_image(s: ScoredImage, settings: Settings, now: datetime) -> float:
    """Combined score in [0, 1]: well-aimed, close and recent images score high.

    * angle:    1 at dead-centre, 0 at the edge of the allowed cone (panoramas count as 1,
                photos without heading as 0.5)
    * distance: 1 at the target, 0 at the place's search radius (Commons: its own distance limit)
    * recency:  exponential decay with ``RECENCY_HALF_LIFE_YEARS`` (unknown date → 0)
    """
    if s.image.is_pano:
        angle_term = 1.0
    elif s.angle_diff_degrees is None:
        angle_term = 0.5
    else:
        angle_term = max(0.0, 1 - s.angle_diff_degrees / settings.max_angle_diff_degrees)
    max_d = settings.wikimedia_max_distance_m if s.image.provider == "wikimedia" else settings.max_radius
    dist_term = max(0.0, 1 - s.distance_meters / max_d)
    if s.image.captured_at is None:
        recency_term = 0.0
    else:
        age_years = max(0.0, (now - s.image.captured_at).total_seconds() / SECONDS_PER_YEAR)
        recency_term = 0.5 ** (age_years / settings.recency_half_life_years)

    weights = settings.weight_angle + settings.weight_distance + settings.weight_recency
    if weights == 0:
        return 0.0
    return (
        settings.weight_angle * angle_term
        + settings.weight_distance * dist_term
        + settings.weight_recency * recency_term
    ) / weights


def select_top(scored: list[ScoredImage], k: int, one_per_sequence_first: bool = True) -> list[ScoredImage]:
    """Best ``k`` images by score.

    With ``one_per_sequence_first`` the first pass takes at most one frame per Mapillary sequence, so
    the VLM sees independent viewpoints instead of three near-identical consecutive dashcam frames.
    Remaining slots are then filled by score.
    """
    ranked = sorted(scored, key=lambda s: (-s.score, s.distance_meters, s.image.image_id))
    if not one_per_sequence_first:
        return ranked[:k]
    chosen: list[ScoredImage] = []
    seen_sequences: set[str] = set()
    for s in ranked:
        seq = s.image.sequence_id
        if seq is not None and seq in seen_sequences:
            continue
        chosen.append(s)
        if seq is not None:
            seen_sequences.add(seq)
        if len(chosen) == k:
            return chosen
    chosen_ids = {s.image.image_id for s in chosen}
    for s in ranked:
        if len(chosen) == k:
            break
        if s.image.image_id not in chosen_ids:
            chosen.append(s)
    return sorted(chosen, key=lambda s: (-s.score, s.distance_meters))
