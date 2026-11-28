import { describe, expect, it } from 'vitest';
import type { LoadedPoi } from '../../data/source';
import type { AiAssessment, Review } from '../../data/types';
import { distanceMeters, gainAt, gainText, nearbyNeeds, reasonsFor } from './logic';

const UNREVIEWED: Review = { status: 'unreviewed', rating: null, reviewed_at: null };
const PHOTO = { image_id: 'i', local_image_path: 'a.jpg', image_url: 'a.jpg', mapillary_url: '', captured_at: null, creator_username: null, distance_meters: 5, license: '' };
const AI: AiAssessment = { model: 'm', image_id: 'i', entrance_visible: true, name_match: null, step_count: '0', ramp_visible: false, rating: 'yes', confidence: 0.9, reasoning: '' };

const ORIGIN = { lat: 48.15, lon: 11.57 };
/** About 1.11 m per 0.00001 degrees of latitude. */
const north = (meters: number) => ORIGIN.lat + meters / 111195;

function poi(id: string, overrides: Partial<LoadedPoi> = {}): LoadedPoi {
  return {
    poi_id: id,
    osm_url: '',
    name: id,
    category: 'cafe',
    lat: ORIGIN.lat,
    lon: ORIGIN.lon,
    ground_truth_wheelchair: null,
    candidates: [PHOTO],
    ai: AI,
    review: UNREVIEWED,
    ...overrides,
  };
}

const kinds = (p: LoadedPoi) => reasonsFor(p).map((r) => r.kind);

describe('reasonsFor', () => {
  it('finds nothing for a clear, confident place', () => {
    expect(kinds(poi('a'))).toEqual([]);
  });

  it('flags a missing photo, also when candidates have no image', () => {
    expect(kinds(poi('a', { candidates: [], ai: null }))).toEqual(['no_photo']);
    expect(kinds(poi('b', { candidates: [{ ...PHOTO, image_url: null }] }))).toEqual(['no_photo']);
  });

  it('flags an entrance that cannot be seen', () => {
    expect(kinds(poi('a', { review: { status: 'entrance_not_visible', rating: null, reviewed_at: 'x' } }))).toEqual(['entrance_not_visible']);
    expect(kinds(poi('b', { ai: { ...AI, entrance_visible: false } }))).toEqual(['entrance_not_visible']);
    expect(kinds(poi('c', { ai: { ...AI, rating: 'unclear' } }))).toEqual(['entrance_not_visible']);
  });

  it('flags low confidence only while unreviewed', () => {
    expect(kinds(poi('a', { ai: { ...AI, confidence: 0.4 } }))).toEqual(['low_confidence']);
    expect(kinds(poi('b', { ai: { ...AI, confidence: null } }))).toEqual([]);
  });

  it('lists missing tags', () => {
    expect(reasonsFor(poi('a', { missing_tags: ['toilets:wheelchair'] }))).toEqual([{ kind: 'missing_tags', tags: ['toilets:wheelchair'] }]);
  });

  it('asks for no photo where OpenStreetMap already has a wheelchair tag, whatever the AI says', () => {
    for (const tag of ['yes', 'limited', 'no'] as const) {
      expect(kinds(poi('a', { ground_truth_wheelchair: tag, candidates: [], ai: null }))).toEqual([]);
      expect(kinds(poi('b', { ground_truth_wheelchair: tag, ai: { ...AI, rating: 'unclear', confidence: 0.1 } }))).toEqual([]);
    }
    expect(kinds(poi('c', { ground_truth_wheelchair: 'no', missing_tags: ['opening_hours'] }))).toEqual(['missing_tags']);
  });

  it('needs no photo for a human-verified place, only its missing tags', () => {
    const review: Review = { status: 'confirmed', rating: 'yes', reviewed_at: 'x' };
    expect(kinds(poi('a', { review, candidates: [], ai: { ...AI, confidence: 0.1 } }))).toEqual([]);
    expect(kinds(poi('b', { review: { ...review, status: 'corrected' }, candidates: [], missing_tags: ['opening_hours'] }))).toEqual(['missing_tags']);
  });
});

describe('nearbyNeeds', () => {
  it('leaves out blocked categories and places that need nothing', () => {
    const pois = [poi('school', { category: 'school', candidates: [] }), poi('kita', { category: 'kindergarten', candidates: [] }), poi('fine'), poi('cafe', { candidates: [] })];
    expect(nearbyNeeds(pois, ORIGIN).map((e) => e.poi.poi_id)).toEqual(['cafe']);
  });

  it('sorts by category priority first, then distance, and keeps five', () => {
    const pois = [
      poi('cafe-near', { candidates: [], lat: north(10) }),
      poi('cafe-far', { candidates: [], lat: north(500) }),
      poi('pharmacy-far', { category: 'pharmacy', candidates: [], lat: north(400) }),
      poi('bank-near', { category: 'bank', candidates: [], lat: north(300) }),
      poi('cafe-mid', { candidates: [], lat: north(200) }),
      poi('cafe-mid2', { candidates: [], lat: north(250) }),
    ];
    expect(nearbyNeeds(pois, ORIGIN).map((e) => e.poi.poi_id)).toEqual(['bank-near', 'pharmacy-far', 'cafe-near', 'cafe-mid', 'cafe-mid2']);
  });

  it('measures distance in metres', () => {
    expect(distanceMeters(ORIGIN, { lat: north(100), lon: ORIGIN.lon })).toBeCloseTo(100, 0);
  });
});

describe('gainAt', () => {
  it('counts unrated places within 25 m, itself included', () => {
    const spot = poi('spot', { candidates: [] });
    const pois = [
      spot,
      poi('near', { lat: north(20) }),
      poi('too-far', { lat: north(30) }),
      poi('near-tagged', { lat: north(10), ground_truth_wheelchair: 'yes' }),
      poi('near-verified', { lat: north(5), review: { status: 'confirmed', rating: 'yes', reviewed_at: 'x' } }),
    ];
    expect(gainAt(spot, pois)).toBe(2);
  });

  it('words the gain in plain language', () => {
    expect(gainText(1)).toBe('1 photo, up to 1 place');
    expect(gainText(3)).toBe('1 photo, up to 3 places');
  });
});
