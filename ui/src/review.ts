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
