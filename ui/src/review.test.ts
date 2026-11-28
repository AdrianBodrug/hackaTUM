import { describe, expect, it } from 'vitest';
import type { LoadedPoi } from './data/source';
import { needsDoorPhoto, rate, reviewQueue, UNREVIEWED } from './review';

const poi = (id: string, confidence: number | null, rating: 'yes' | 'unclear' = 'yes'): LoadedPoi => ({
  poi_id: id,
  osm_url: '',
  name: id,
  category: 'cafe',
  lat: 0,
  lon: 0,
  ground_truth_wheelchair: null,
  candidates: [{ image_id: 'i', local_image_path: 'a.jpg', image_url: 'a.jpg', mapillary_url: '', captured_at: null, creator_username: null, distance_meters: 5, license: '' }],
  ai: { model: 'm', image_id: 'i', entrance_visible: true, name_match: null, step_count: '0', ramp_visible: false, rating, confidence, reasoning: '' },
  review: UNREVIEWED,
});

describe('review', () => {
  it('queues AI ratings first, least certain first, and places the AI could not judge after them', () => {
    const order = reviewQueue([poi('a', 0.9), poi('b', 0.2), poi('c', null, 'unclear'), poi('d', null)]).map((p) => p.poi_id);
    expect(order).toEqual(['b', 'd', 'a', 'c']);
  });

  it('asks for a door photo only where nobody has rated the place yet', () => {
    const unclear = poi('u', null, 'unclear');
    expect(needsDoorPhoto(unclear)).toBe(true);
    expect(needsDoorPhoto(poi('y', 0.9))).toBe(false);
    expect(needsDoorPhoto({ ...unclear, ground_truth_wheelchair: 'no' })).toBe(false);
    expect(needsDoorPhoto({ ...unclear, review: { status: 'corrected', rating: 'no', reviewed_at: null } })).toBe(false);
    expect(needsDoorPhoto({ ...unclear, review: { status: 'entrance_not_visible', rating: null, reviewed_at: null } })).toBe(true);
    expect(needsDoorPhoto({ ...poi('n', 0.9), candidates: [] })).toBe(true);
  });

  it('calls a matching rating confirmed and any other corrected', () => {
    expect(rate(poi('a', 0.9), 'yes').status).toBe('confirmed');
    expect(rate(poi('a', 0.9), 'no').status).toBe('corrected');
  });
});
