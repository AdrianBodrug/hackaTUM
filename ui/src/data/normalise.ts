import type { Dataset, LoadedPoi } from './source';
import type { ResultsFile, Review } from './types';

export const UNREVIEWED: Review = { status: 'unreviewed', rating: null, reviewed_at: null };

/** Checks the file, fills in defaults and resolves image paths against `baseUrl`. */
export function normalise(raw: unknown, baseUrl: string, stored: Record<string, Review> = {}): Dataset {
  const file = raw as Partial<ResultsFile> | null;
  if (!file || !Array.isArray(file.pois)) {
    throw new Error('The data has no "pois" list. See docs/data-contract.md.');
  }
  if (file.schema_version !== 1) {
    throw new Error(`Unsupported schema_version ${String(file.schema_version)}. This UI reads version 1.`);
  }
  const pois: LoadedPoi[] = file.pois.map((poi) => ({
    ...poi,
    name: poi.name || 'Unnamed',
    ai: poi.ai ?? null,
    candidates: (poi.candidates ?? []).map((c) => ({
      ...c,
      image_url: c.local_image_path ? new URL(c.local_image_path, baseUrl).href : null,
    })),
    review: stored[poi.poi_id] ?? poi.review ?? UNREVIEWED,
  }));
  return { pois, mock: file.mock === true, area: file.area ?? null };
}
