import type { LoadedPoi } from './source';

/** Photo sources a reviewer could see for this place. Google is not open data and blocks OSM export. */
function providers(poi: LoadedPoi): string[] {
  return [...new Set(poi.candidates.filter((c) => c.image_url).map((c) => c.provider ?? 'mapillary'))].sort();
}

function aiProvider(p: LoadedPoi): string | null {
  const id = p.ai?.image_id;
  if (!id) return null;
  return p.candidates.find((c) => c.image_id === id)?.provider ?? (id.startsWith('google:') ? 'google' : 'mapillary');
}

/**
 * One exported review. The first four fields are the original format; the rest make the file
 * self-contained for pipeline/export_osm.py (osmChange for the OSM sandbox). See docs/data-contract.md.
 */
export function reviewRow(p: LoadedPoi) {
  return {
    poi_id: p.poi_id,
    ...p.review,
    name: p.name,
    category: p.category,
    category_key: p.category_key ?? null,
    lat: p.lat,
    lon: p.lon,
    osm_url: p.osm_url,
    /** Sources of the photos shown for this place, e.g. ["mapillary", "panoramax"]. */
    photo_providers: providers(p),
    /** Source of the photo the AI judged, if any. */
    ai_photo_provider: aiProvider(p),
    ai_rating: p.ai?.rating ?? null,
    ai_model: p.ai?.model ?? null,
  };
}

/** Downloads every review as a JSON file (format: docs/data-contract.md). Returns how many. */
export function exportReviews(pois: LoadedPoi[]): number {
  const rows = pois.filter((p) => p.review.status !== 'unreviewed').map(reviewRow);
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(rows, null, 2) + '\n'], { type: 'application/json' }));
  link.download = `reviews-${new Date().toISOString().slice(0, 10)}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
  return rows.length;
}
