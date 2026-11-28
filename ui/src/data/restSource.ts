import { normalise } from './normalise';
import type { DataSource } from './source';
import type { Review } from './types';

/**
 * Stub for a later backend. Expected API:
 *   GET  {api}/pois                 -> same JSON as results.json (image paths relative to {api}/)
 *   POST {api}/pois/{id}/review     -> body and response: a Review. {id} is URL-encoded ("node%2F123").
 * Other collections use their name instead of "pois", e.g. GET {api}/playgrounds.
 */
export function createRestSource(apiUrl: string): DataSource {
  const api = apiUrl.replace(/\/+$/, '');
  const path = (collection = 'places') => (collection === 'places' ? 'pois' : encodeURIComponent(collection));
  return {
    kind: 'rest',
    async load(collection) {
      const response = await fetch(`${api}/${path(collection)}`);
      if (!response.ok) throw new Error(`Could not load ${api}/${path(collection)} (HTTP ${response.status}).`);
      return normalise(await response.json(), `${api}/`);
    },
    async saveReview(poiId, review, collection) {
      const response = await fetch(`${api}/${path(collection)}/${encodeURIComponent(poiId)}/review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(review),
      });
      if (!response.ok) throw new Error(`Could not save the review (HTTP ${response.status}).`);
      return (await response.json()) as Review;
    },
  };
}
