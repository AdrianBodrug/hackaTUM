import type { LoadedPoi } from './source';

/** Downloads every review as a JSON file (format: docs/data-contract.md). Returns how many. */
export function exportReviews(pois: LoadedPoi[]): number {
  const rows = pois
    .filter((p) => p.review.status !== 'unreviewed')
    .map((p) => ({ poi_id: p.poi_id, ...p.review }));
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(rows, null, 2) + '\n'], { type: 'application/json' }));
  link.download = `reviews-${new Date().toISOString().slice(0, 10)}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
  return rows.length;
}
