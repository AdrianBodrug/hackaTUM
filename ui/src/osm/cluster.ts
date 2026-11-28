// Cluster bubbles for the OpenStreetMap layer, in the style of Wheelmap: zoomed out, nearby places merge
// into one bubble with the number of places in it. The bubble is filled with the colour of the most
// common rating among them, and a thin ring around it shows the split (green / orange / red / grey).

import L from 'leaflet';
import type { MarkerCluster } from 'leaflet.markercluster';
import { OSM_COLOR, OSM_RATING_LABEL, type OsmRatingKey } from './filter';

/** Each dot carries its rating, so a bubble can count its children without a lookup. */
export type RatedMarker = L.CircleMarker & { rating: OsmRatingKey };

const ORDER: OsmRatingKey[] = ['yes', 'limited', 'no', 'none'];

export type RatingCounts = Record<OsmRatingKey, number>;

export function countRatings(ratings: Iterable<OsmRatingKey>): RatingCounts {
  const counts: RatingCounts = { yes: 0, limited: 0, no: 0, none: 0 };
  for (const r of ratings) counts[r] += 1;
  return counts;
}

/** The rating most places in the bubble have. A tie goes to the first in ORDER. */
export function majority(counts: RatingCounts): OsmRatingKey {
  return ORDER.reduce((best, r) => (counts[r] > counts[best] ? r : best), ORDER[0]);
}

/** conic-gradient for the ring: one arc per rating, in proportion to its count. */
export function ringGradient(counts: RatingCounts): string {
  const total = ORDER.reduce((sum, r) => sum + counts[r], 0) || 1;
  let at = 0;
  const stops = ORDER.filter((r) => counts[r] > 0).map((r) => {
    const from = (at / total) * 360;
    at += counts[r];
    const to = (at / total) * 360;
    return `${OSM_COLOR[r]} ${from.toFixed(1)}deg ${to.toFixed(1)}deg`;
  });
  return `conic-gradient(${stops.join(', ')})`;
}

/** Bubble size grows with the count, but slowly, so big clusters do not cover the map. */
export const bubbleSize = (count: number) => Math.round(Math.min(50, 26 + Math.log10(count) * 9));

const short = (n: number) => (n >= 10000 ? `${Math.round(n / 1000)}k` : n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

export function clusterIcon(cluster: MarkerCluster<RatedMarker>): L.DivIcon {
  const children = cluster.getAllChildMarkers();
  const counts = countRatings(children.map((m) => m.rating));
  const count = children.length;
  const main = majority(counts);
  const size = bubbleSize(count);
  const label = ORDER.filter((r) => counts[r] > 0)
    .map((r) => `${counts[r]} ${OSM_RATING_LABEL[r].toLowerCase()}`)
    .join(', ');
  return L.divIcon({
    // How much of the bubble is already rated: "Fade rated places" fades the bubble accordingly (see styles.css).
    className: `osm-cluster ${counts.none === 0 ? 'osm-cluster--rated' : main === 'none' ? 'osm-cluster--open' : 'osm-cluster--mostly-rated'}`,
    iconSize: [size, size],
    html:
      `<div class="osm-cluster__ring" style="background:${ringGradient(counts)}" role="img" aria-label="${count} places: ${label}" title="${count} places: ${label}">` +
      `<div class="osm-cluster__core" style="background:${OSM_COLOR[main]}">${short(count)}</div></div>`,
  });
}
