// Building reviews. Pure functions, no storage: saving goes through the data source.

import type { LoadedPoi } from './data/source';
import type { Rating, Review } from './data/types';

export const UNREVIEWED: Review = { status: 'unreviewed', rating: null, reviewed_at: null };

const now = () => new Date().toISOString();

/** The AI's rating if a human can confirm it (the AI did not abstain). */
export function confirmableRating(poi: LoadedPoi): Rating | null {
  return poi.ai && poi.ai.rating !== 'unclear' ? poi.ai.rating : null;
}

/** A human picked a rating. Same as the AI = confirmed, anything else = corrected. */
export function rate(poi: LoadedPoi, rating: Rating): Review {
  const status = confirmableRating(poi) === rating ? 'confirmed' : 'corrected';
  return { status, rating, reviewed_at: now() };
}

export function entranceNotVisible(): Review {
  return { status: 'entrance_not_visible', rating: null, reviewed_at: now() };
}

/** A human can only judge a place that has at least one photo to look at. */
export function isReviewable(poi: LoadedPoi): boolean {
  return poi.candidates.some((c) => c.image_url);
}

/**
 * Lower = the human should look at it sooner. Places where the AI gave a rating come first, least
 * certain first (0 to 1; 0.5 if the model gave no confidence). Places where the AI could not judge
 * the photo come after them: a human rarely can either, they need a new photo. No AI answer: last.
 */
function urgency(poi: LoadedPoi): number {
  if (!poi.ai) return 3;
  if (poi.ai.rating === 'unclear') return 2;
  return poi.ai.confidence ?? 0.5;
}

/** A human or OpenStreetMap already says how accessible this place is. */
export function hasKnownRating(poi: LoadedPoi): boolean {
  return poi.review.status === 'confirmed' || poi.review.status === 'corrected' || poi.ground_truth_wheelchair !== null;
}

/**
 * The street photos cannot settle this place: there is none, the AI could not judge it, or a human
 * marked it as not visible. It needs a photo taken in front of the door. Never true for a place that
 * a human or OpenStreetMap has already rated.
 */
export function needsDoorPhoto(poi: LoadedPoi): boolean {
  if (hasKnownRating(poi)) return false;
  return !isReviewable(poi) || poi.ai?.rating === 'unclear' || poi.review.status === 'entrance_not_visible';
}

/** Unreviewed places a human can judge: AI ratings first (least certain first), then the rest. */
export function reviewQueue(pois: LoadedPoi[]): LoadedPoi[] {
  return pois
    .filter((p) => p.review.status === 'unreviewed' && isReviewable(p))
    .sort((a, b) => urgency(a) - urgency(b) || a.poi_id.localeCompare(b.poi_id));
}
