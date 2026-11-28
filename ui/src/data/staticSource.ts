import { normalise } from './normalise';
import type { DataSource } from './source';
import type { Review } from './types';

/** Reads one results.json. Reviews stay in this browser's localStorage. */
export function createStaticSource(resultsUrl: string): DataSource {
  const url = new URL(resultsUrl, document.baseURI).href;
  const storageKey = `wheelmap-reviews:v1:${url}`;

  const readStored = (): Record<string, Review> => {
    try {
      return JSON.parse(localStorage.getItem(storageKey) ?? '{}') as Record<string, Review>;
    } catch {
      return {};
    }
  };

  return {
    kind: 'static',
    async load() {
      const response = await fetch(url);
      if (!response.ok) throw new Error(`Could not load ${url} (HTTP ${response.status}).`);
      return normalise(await response.json(), url, readStored());
    },
    async saveReview(poiId, review) {
      localStorage.setItem(storageKey, JSON.stringify({ ...readStored(), [poiId]: review }));
      return review;
    },
  };
}
