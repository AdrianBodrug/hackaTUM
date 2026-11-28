import { describe, expect, it } from 'vitest';
import type { LoadedPoi } from './data/source';
import { rate, reviewQueue, UNREVIEWED } from './review';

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
  it('queues the least certain place first, and abstentions first when there is no confidence', () => {
    const order = reviewQueue([poi('a', 0.9), poi('b', 0.2), poi('c', null, 'unclear'), poi('d', null)]).map((p) => p.poi_id);
    expect(order).toEqual(['c', 'b', 'd', 'a']);
  });

  it('calls a matching rating confirmed and any other corrected', () => {
    expect(rate(poi('a', 0.9), 'yes').status).toBe('confirmed');
    expect(rate(poi('a', 0.9), 'no').status).toBe('corrected');
  });
});
