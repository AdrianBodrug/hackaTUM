// The only way the UI gets data. Components import `dataSource` and nothing else from this folder
// except types. Switch the implementation with VITE_DATA_SOURCE (see .env.example).

import type { Candidate, Poi, Review } from './types';
import { createRestSource } from './restSource';
import { createStaticSource } from './staticSource';

export interface LoadedCandidate extends Candidate {
  /** Ready-to-use image address. null if the photo was not downloaded. */
  image_url: string | null;
}

export interface LoadedPoi extends Omit<Poi, 'candidates' | 'review'> {
  candidates: LoadedCandidate[];
  review: Review;
}

export interface Dataset {
  pois: LoadedPoi[];
  mock: boolean;
  area: string | null;
}

export interface DataSource {
  kind: 'static' | 'rest';
  load(): Promise<Dataset>;
  /** Stores one review and returns it as stored. Never touches OSM or Wheelmap. */
  saveReview(poiId: string, review: Review): Promise<Review>;
}

export const dataSource: DataSource =
  import.meta.env.VITE_DATA_SOURCE === 'rest'
    ? createRestSource(import.meta.env.VITE_API_URL ?? 'http://localhost:8000')
    : createStaticSource(import.meta.env.VITE_RESULTS_URL ?? 'mock/results.json');
