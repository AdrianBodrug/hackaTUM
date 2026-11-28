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

/** Lower = the human should look at it sooner. Without a confidence, abstentions come first. */
function urgency(poi: LoadedPoi): number {
  if (!poi.ai) return 2; // photo but no AI answer: last
  return poi.ai.confidence ?? (poi.ai.rating === 'unclear' ? 0 : 0.5);
}

/** Unreviewed places a human can judge, least certain AI answer first. */
export function reviewQueue(pois: LoadedPoi[]): LoadedPoi[] {
  return pois
    .filter((p) => p.review.status === 'unreviewed' && isReviewable(p))
    .sort((a, b) => urgency(a) - urgency(b) || a.poi_id.localeCompare(b.poi_id));
}
