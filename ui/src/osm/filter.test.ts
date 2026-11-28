import { describe, expect, it } from 'vitest';
import type { OsmPlace } from './data';
import { DEFAULT_OSM_FILTER, groupOf, matchesOsm } from './filter';

const place = (over: Partial<OsmPlace>): OsmPlace => ({
  id: 'node/1', name: 'Café Luitpold', key: 'amenity', category: 'cafe', lat: 48.1, lon: 11.5,
  wheelchair: 'yes', toiletsWheelchair: null, description: null, address: null, search: 'café luitpold', ...over,
});

describe('OSM layer filter', () => {
  it('groups amenities and shops', () => {
    expect(groupOf(place({ category: 'kindergarten' }))).toBe('care');
    expect(groupOf(place({ category: 'doctors' }))).toBe('health');
    expect(groupOf(place({ key: 'shop', category: 'bakery' }))).toBe('shop');
  });

  it('hides unrated places by default', () => {
    expect(matchesOsm(place({}), DEFAULT_OSM_FILTER)).toBe(true);
    expect(matchesOsm(place({ wheelchair: null }), DEFAULT_OSM_FILTER)).toBe(false);
    expect(matchesOsm(place({ wheelchair: null }), { ...DEFAULT_OSM_FILTER, ratings: ['none'] })).toBe(true);
  });

  it('filters by group and by name or type', () => {
    expect(matchesOsm(place({}), { ...DEFAULT_OSM_FILTER, groups: ['health'] })).toBe(false);
    expect(matchesOsm(place({}), { ...DEFAULT_OSM_FILTER, query: 'LUITPOLD' })).toBe(true);
    expect(matchesOsm(place({ category: 'fast_food', search: 'x' }), { ...DEFAULT_OSM_FILTER, query: 'fast food' })).toBe(true);
    expect(matchesOsm(place({}), { ...DEFAULT_OSM_FILTER, query: 'pizza' })).toBe(false);
  });
});
