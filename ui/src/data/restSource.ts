import { normalise } from './normalise';
import type { DataSource } from './source';
import type { Review } from './types';

/**
 * Stub for a later backend. Expected API:
 *   GET  {api}/pois                 -> same JSON as results.json (image paths relative to {api}/)
 *   POST {api}/pois/{id}/review     -> body and response: a Review. {id} is URL-encoded ("node%2F123").
 */
export function createRestSource(apiUrl: string): DataSource {
  const api = apiUrl.replace(/\/+$/, '');
  return {
    kind: 'rest',
    async load() {
      const response = await fetch(`${api}/pois`);
      if (!response.ok) throw new Error(`Could not load ${api}/pois (HTTP ${response.status}).`);
      return normalise(await response.json(), `${api}/`);
    },
    async saveReview(poiId, review) {
      const response = await fetch(`${api}/pois/${encodeURIComponent(poiId)}/review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(review),
      });
      if (!response.ok) throw new Error(`Could not save the review (HTTP ${response.status}).`);
      return (await response.json()) as Review;
    },
  };
}
