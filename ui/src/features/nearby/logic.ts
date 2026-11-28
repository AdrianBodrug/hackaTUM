// Pure functions for the "Needs a photo" view. No React, no DOM, no network.

import type { LoadedPoi } from '../../data/source';
import { NEARBY_CONFIG, type LatLon, type NearbyConfig } from './config';

export type Reason =
  | { kind: 'no_photo' }
  | { kind: 'entrance_not_visible' }
  | { kind: 'low_confidence'; confidence: number }
  | { kind: 'missing_tags'; tags: string[] };

export interface NeedEntry {
  poi: LoadedPoi;
  reasons: Reason[];
  distanceMeters: number;
  /** Unrated places within the gain radius, the place itself included. */
  gain: number;
}

/** A human has confirmed or corrected the rating. */
export function isHumanRated(poi: LoadedPoi): boolean {
  return poi.review.status === 'confirmed' || poi.review.status === 'corrected';
}

/** OpenStreetMap already has a wheelchair tag for this place (yes, limited or no). */
export function hasOsmRating(poi: LoadedPoi): boolean {
  return poi.ground_truth_wheelchair !== null;
}

/** How many places are left out of photo requests because OpenStreetMap already rates them. */
export function countSettledByOsm(pois: LoadedPoi[], config: NearbyConfig = NEARBY_CONFIG): number {
  return pois.filter((poi) => hasOsmRating(poi) && !isBlocked(poi, config)).length;
}

/** No human rating and no existing OSM wheelchair tag. */
export function isUnrated(poi: LoadedPoi): boolean {
  return !isHumanRated(poi) && poi.ground_truth_wheelchair === null;
}

export function isBlocked(poi: LoadedPoi, config: NearbyConfig = NEARBY_CONFIG): boolean {
  return config.blockedCategories.includes(poi.category);
}

/** Every reason why a new photo or a visit would help. Empty = nothing needed. */
export function reasonsFor(poi: LoadedPoi, config: NearbyConfig = NEARBY_CONFIG): Reason[] {
  const reasons: Reason[] = [];
  // A rating from a human reviewer or an existing wheelchair tag in OpenStreetMap settles the
  // question: no new photo is requested for such a place. Only missing tags can still be collected.
  if (!isHumanRated(poi) && !hasOsmRating(poi)) {
    if (!poi.candidates.some((candidate) => candidate.image_url)) reasons.push({ kind: 'no_photo' });
    if (
      poi.review.status === 'entrance_not_visible' ||
      poi.ai?.entrance_visible === false ||
      poi.ai?.rating === 'unclear'
    ) {
      reasons.push({ kind: 'entrance_not_visible' });
    }
    const confidence = poi.ai?.confidence;
    if (poi.review.status === 'unreviewed' && typeof confidence === 'number' && confidence < config.lowConfidence) {
      reasons.push({ kind: 'low_confidence', confidence });
    }
  }
  if (poi.missing_tags && poi.missing_tags.length > 0) reasons.push({ kind: 'missing_tags', tags: poi.missing_tags });
  return reasons;
}

export function reasonText(reason: Reason): string {
  switch (reason.kind) {
    case 'no_photo':
      return 'No usable photo yet.';
    case 'entrance_not_visible':
      return 'The entrance cannot be seen on the current photo.';
    case 'low_confidence':
      return `The AI is unsure (${Math.round(reason.confidence * 100)}% confidence) and no human has checked it.`;
    case 'missing_tags':
      return `Details to collect on site: ${reason.tags.join(', ')}.`;
  }
}

/** Great-circle distance in metres. */
export function distanceMeters(a: LatLon, b: LatLon): number {
  const R = 6371000;
  const rad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = rad(b.lat - a.lat);
  const dLon = rad(b.lon - a.lon);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

export function priorityOf(category: string, config: NearbyConfig = NEARBY_CONFIG): number {
  return config.categoryPriority[category] ?? config.defaultPriority;
}

/** How many unrated places lie within the gain radius of `poi`, itself included if unrated. */
export function gainAt(poi: LoadedPoi, all: LoadedPoi[], config: NearbyConfig = NEARBY_CONFIG): number {
  return all.filter((other) => isUnrated(other) && distanceMeters(poi, other) <= config.gainRadiusMeters).length;
}

/** Places that need something, blocklist applied, sorted by priority then distance, cut to the limit. */
export function nearbyNeeds(pois: LoadedPoi[], from: LatLon, config: NearbyConfig = NEARBY_CONFIG): NeedEntry[] {
  return pois
    .filter((poi) => !isBlocked(poi, config))
    .map((poi) => ({ poi, reasons: reasonsFor(poi, config), distanceMeters: distanceMeters(from, poi) }))
    .filter((entry) => entry.reasons.length > 0)
    .sort(
      (a, b) =>
        priorityOf(b.poi.category, config) - priorityOf(a.poi.category, config) || a.distanceMeters - b.distanceMeters,
    )
    .slice(0, config.limit)
    .map((entry) => ({ ...entry, gain: gainAt(entry.poi, pois, config) }));
}

export function formatDistance(meters: number): string {
  if (meters < 100) return `${Math.round(meters)} m`;
  if (meters < 1000) return `${Math.round(meters / 10) * 10} m`;
  return `${(meters / 1000).toFixed(1)} km`;
}

export function gainText(gain: number): string {
  // 0 happens when the place and its neighbours already have a rating (by a human or in OSM).
  if (gain === 0) return 'No unrated places within reach of this photo spot';
  return `1 photo, up to ${gain} ${gain === 1 ? 'place' : 'places'}`;
}
