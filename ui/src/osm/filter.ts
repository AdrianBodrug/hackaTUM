import type { Rating } from '../data/types';
import type { OsmPlace } from './data';

export type OsmRatingKey = Rating | 'none';

export interface Group {
  id: string;
  label: string;
  /** amenity=* values in this group. The shop group takes every shop=*. */
  amenity?: string[];
}

/** Same place types as data/overpass/*.overpassql, grouped the way a visitor thinks about them. */
export const GROUPS: Group[] = [
  { id: 'care', label: 'Childcare & schools', amenity: ['kindergarten', 'school', 'university', 'library'] },
  { id: 'health', label: 'Health', amenity: ['doctors', 'dentist', 'pharmacy', 'clinic', 'hospital'] },
  { id: 'food', label: 'Food & drink', amenity: ['restaurant', 'cafe', 'fast_food', 'bar', 'pub'] },
  { id: 'public', label: 'Public services', amenity: ['townhall', 'post_office', 'bank', 'community_centre', 'toilets'] },
  { id: 'culture', label: 'Culture', amenity: ['cinema', 'theatre'] },
  { id: 'shop', label: 'Shops' },
];

const GROUP_OF_AMENITY = new Map(GROUPS.flatMap((g) => (g.amenity ?? []).map((a) => [a, g.id] as const)));

export function groupOf(place: Pick<OsmPlace, 'key' | 'category'>): string {
  if (place.key === 'shop') return 'shop';
  return GROUP_OF_AMENITY.get(place.category) ?? 'public';
}

export const ratingOf = (place: OsmPlace): OsmRatingKey => place.wheelchair ?? 'none';

export const OSM_RATING_LABEL: Record<OsmRatingKey, string> = {
  yes: 'Accessible',
  limited: 'Partly accessible',
  no: 'Not accessible',
  none: 'Not rated yet',
};

export const OSM_COLOR: Record<OsmRatingKey, string> = {
  yes: '#1a7f37',
  limited: '#b35900',
  no: '#c62828',
  none: '#6e7781',
};

export interface OsmFilter {
  show: boolean;
  ratings: OsmRatingKey[];
  groups: string[];
  query: string;
  /** Draw places that already have a wheelchair tag faintly, so unrated places and our pins stand out. */
  fadeRated: boolean;
}

/** Default: only places that already have a rating, so the map shows what OSM knows. */
export const DEFAULT_OSM_FILTER: OsmFilter = {
  show: true,
  ratings: ['yes', 'limited', 'no'],
  groups: GROUPS.map((g) => g.id),
  query: '',
  fadeRated: false,
};

export function matchesOsm(place: OsmPlace, filter: OsmFilter): boolean {
  if (!filter.ratings.includes(ratingOf(place))) return false;
  if (!filter.groups.includes(groupOf(place))) return false;
  const q = filter.query.trim().toLowerCase();
  return !q || place.search.includes(q) || place.category.replaceAll('_', ' ').includes(q);
}
