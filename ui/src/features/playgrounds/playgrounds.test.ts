import { describe, expect, it } from 'vitest';
import { fieldValue, formatField, profileTypeOf } from '../../config/profileTypes';
import type { LoadedPoi } from '../../data/source';
import type { ProfileValue } from '../../data/types';
import { UNREVIEWED } from '../../review';
import { PLAYGROUND_PROFILE } from './config';

const place = (profile: Record<string, ProfileValue>, profile_type?: string): LoadedPoi => ({
  poi_id: 'sample/playground-x',
  osm_url: '',
  name: 'x',
  category: 'playground',
  lat: 0,
  lon: 0,
  ground_truth_wheelchair: null,
  profile_type,
  candidates: [],
  ai: { model: 'm', image_id: 'i', entrance_visible: true, name_match: null, step_count: 'unclear', ramp_visible: false, rating: 'limited', confidence: 0.5, reasoning: '', profile },
  review: UNREVIEWED,
});

const text = (poi: LoadedPoi) =>
  Object.fromEntries(
    profileTypeOf(poi).fields.map((f) => {
      const value = fieldValue(poi, f.key);
      return [f.key, value === undefined ? undefined : formatField(f, value)];
    }),
  );

describe('playground profile type', () => {
  it('is registered and used for places with profile_type "playground"', () => {
    const type = profileTypeOf(place({}, 'playground'));
    expect(type).toBe(PLAYGROUND_PROFILE);
    expect(type.placeholder).toBe(true);
    expect(type.fields.map((f) => f.key)).toEqual(['surface', 'path_step_free', 'equipment_wheelchair_usable', 'gate_width_class', 'seating']);
  });

  it('formats every field', () => {
    const poi = place({ surface: 'rubber', path_step_free: true, equipment_wheelchair_usable: false, gate_width_class: 'wide', seating: true }, 'playground');
    expect(text(poi)).toEqual({
      surface: 'Rubber safety floor (rollable)',
      path_step_free: 'Yes',
      equipment_wheelchair_usable: 'No',
      gate_width_class: 'Wide (over 90 cm)',
      seating: 'Yes',
    });
  });

  it('shows null as Unclear', () => {
    const poi = place({ surface: null, path_step_free: null, equipment_wheelchair_usable: null, gate_width_class: 'unclear', seating: null }, 'playground');
    expect(Object.values(text(poi))).toEqual(['Unclear', 'Unclear', 'Unclear', 'Unclear', 'Unclear']);
  });

  it('still gives the entrance type to a place without profile_type', () => {
    expect(profileTypeOf(place({})).id).toBe('entrance');
  });
});
