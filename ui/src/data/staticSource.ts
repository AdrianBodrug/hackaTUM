import { collectionLocation } from './collections';
import { normalise } from './normalise';
import type { DataSource } from './source';
import type { Review } from './types';

/** Reads results.json (and sibling files for other collections). Reviews stay in localStorage. */
export function createStaticSource(resultsUrl: string): DataSource {
  const placesUrl = new URL(resultsUrl, document.baseURI).href;
  const urlOf = (collection = 'places') =>
    collection === 'places'
      ? placesUrl
      : (collectionLocation(collection)?.url ?? new URL(`${collection}.json`, placesUrl).href);
  const keyOf = (collection?: string) => `wheelmap-reviews:v1:${urlOf(collection)}`;

  const readStored = (collection?: string): Record<string, Review> => {
    try {
      return JSON.parse(localStorage.getItem(keyOf(collection)) ?? '{}') as Record<string, Review>;
    } catch {
      return {};
    }
  };

  return {
    kind: 'static',
    async load(collection) {
      const url = urlOf(collection);
      const optional = collection ? collectionLocation(collection)?.optional : false;
      try {
        const response = await fetch(url, { cache: 'no-store' });
        if (!response.ok) throw new Error(`Could not load ${url} (HTTP ${response.status}).`);
        return normalise(await response.json(), url, readStored(collection));
      } catch (e) {
        // An optional collection (served by a local service that may not be running) opens empty.
        if (optional) return { pois: [], mock: false, area: null };
        throw e instanceof Error ? e : new Error(`Could not load ${url}.`);
      }
    },
    async saveReview(poiId, review, collection) {
      localStorage.setItem(keyOf(collection), JSON.stringify({ ...readStored(collection), [poiId]: review }));
      return review;
    },
  };
}
