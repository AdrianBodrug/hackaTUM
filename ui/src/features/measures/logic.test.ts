import { describe, expect, it } from 'vitest';
import type { LoadedPoi } from '../../data/source';
import type { AiRating, Review, StepCount } from '../../data/types';
import { BUDGET, COSTS, GAP_BONUS } from './config';
import { haversineMeters, plan, resultSentence, toCandidate } from './logic';

const UNREVIEWED: Review = { status: 'unreviewed', rating: null, reviewed_at: null };

interface Opts {
  name?: string;
  category?: string;
  lat?: number;
  lon?: number;
  rating?: AiRating;
  stepCount?: StepCount;
  exact?: number | null;
  ramp?: boolean;
  threshold?: string;
  obstacles?: string[];
  review?: Review;
  gt?: 'yes' | 'limited' | 'no' | null;
  noAi?: boolean;
}

let counter = 0;
function poi(o: Opts = {}): LoadedPoi {
  counter += 1;
  return {
    poi_id: `node/${counter}`,
    osm_url: '',
    name: o.name ?? `Place ${counter}`,
    category: o.category ?? 'cafe',
    lat: o.lat ?? 48.15,
    lon: o.lon ?? 11.57,
    ground_truth_wheelchair: o.gt ?? null,
    candidates: [],
    ai: o.noAi
      ? null
      : {
          model: 'm',
          image_id: null,
          entrance_visible: true,
          name_match: null,
          step_count: o.stepCount ?? '1',
          ramp_visible: o.ramp ?? false,
          rating: o.rating ?? 'limited',
          confidence: 0.5,
          reasoning: '',
          profile: {
            step_count_exact: o.exact === undefined ? null : o.exact,
            threshold: o.threshold ?? 'low',
            obstacles: o.obstacles ?? [],
          },
        },
    review: o.review ?? UNREVIEWED,
  };
}

const cand = (p: LoadedPoi) => toCandidate(p, [p]);

describe('measure class', () => {
  it('maps 1, 2, 3, 4 steps to the right class', () => {
    expect(cand(poi({ exact: 1 }))?.measure).toBe('mobile_ramp');
    expect(cand(poi({ exact: 2 }))?.measure).toBe('fixed_ramp');
    expect(cand(poi({ exact: 3 }))?.measure).toBe('fixed_ramp');
    const four = cand(poi({ exact: 4 }));
    expect(four?.measure).toBe('case_by_case');
    expect(four?.cost).toBeNull();
  });

  it('leaves out a place where a human could not see the entrance', () => {
    const review: Review = { status: 'entrance_not_visible', rating: null, reviewed_at: null };
    expect(cand(poi({ exact: 1, review }))).toBeNull();
  });

  it('treats "2+" without exact count as 2 to 3 steps, estimated', () => {
    const c = cand(poi({ stepCount: '2+' }));
    expect(c?.measure).toBe('fixed_ramp');
    expect(c?.estimated).toBe(true);
    expect(cand(poi({ stepCount: '1' }))?.estimated).toBe(false);
  });

  it('is not a candidate with a ramp, no steps, unclear steps, a yes rating or no AI', () => {
    expect(cand(poi({ exact: 1, ramp: true }))).toBeNull();
    expect(cand(poi({ stepCount: '0' }))).toBeNull();
    expect(cand(poi({ stepCount: 'unclear' }))).toBeNull();
    expect(cand(poi({ exact: 1, rating: 'yes' }))).toBeNull();
    expect(cand(poi({ noAi: true }))).toBeNull();
  });

  it('uses the human rating over the AI rating', () => {
    expect(cand(poi({ exact: 1, review: { status: 'corrected', rating: 'yes', reviewed_at: null } }))).toBeNull();
    const human = poi({ exact: 1, rating: 'yes', review: { status: 'confirmed', rating: 'no', reviewed_at: null } });
    expect(cand(human)?.measure).toBe('mobile_ramp');
  });
});

describe('add-ons', () => {
  it('adds threshold ramp and clear-the-entrance costs to the range', () => {
    const c = cand(poi({ exact: 1, threshold: 'high', obstacles: ['doormat'] }));
    expect(c?.addOns.map((a) => a.label)).toEqual(['Threshold ramp', 'Clear the entrance']);
    expect(c?.addOns[1].details).toEqual(['doormat']);
    expect(c?.cost).toEqual({
      min: COSTS.mobileRamp.min + COSTS.thresholdRamp.min + COSTS.clearEntrance.min,
      max: COSTS.mobileRamp.max + COSTS.thresholdRamp.max + COSTS.clearEntrance.max,
    });
    expect(cand(poi({ exact: 1 }))?.addOns).toEqual([]);
  });
});

describe('gap bonus', () => {
  it('applies only when no accessible place of the same category is within 300 m', () => {
    const target = poi({ exact: 1, category: 'pharmacy', lat: 48.15, lon: 11.57 });
    // About 0.0018 degrees of latitude = 200 m; 0.0036 = 400 m.
    const near = poi({ category: 'pharmacy', lat: 48.1518, lon: 11.57, gt: 'yes' });
    const far = poi({ category: 'pharmacy', lat: 48.1536, lon: 11.57, gt: 'yes' });
    const nearOtherCategory = poi({ category: 'bar', lat: 48.1518, lon: 11.57, gt: 'yes' });
    expect(haversineMeters(48.15, 11.57, 48.1518, 11.57)).toBeCloseTo(200, -1);

    expect(toCandidate(target, [target, near])?.gapBonus).toBe(false);
    const withFar = toCandidate(target, [target, far, nearOtherCategory]);
    expect(withFar?.gapBonus).toBe(true);
    expect(withFar?.benefit).toBe(3 * GAP_BONUS);
  });
});

describe('ranking and selection', () => {
  it('ranks by benefit per euro, ties by name, and selects greedily under the budget', () => {
    const lone = (o: Opts) => poi({ ...o, lat: 48 + counter * 0.01 }); // far apart: every place gets the bonus
    const pharmacy = lone({ name: 'Pharmacy', category: 'pharmacy', exact: 1 });
    const cafeB = lone({ name: 'B cafe', exact: 1 });
    const cafeA = lone({ name: 'A cafe', exact: 1 });
    const doctor = lone({ name: 'Doctor', category: 'doctors', exact: 3 });
    const all = [cafeB, doctor, pharmacy, cafeA];

    const mobile = (COSTS.mobileRamp.min + COSTS.mobileRamp.max) / 2;
    const fixed = (COSTS.fixedRamp.min + COSTS.fixedRamp.max) / 2;
    const p = plan(all, 2 * mobile + 1);
    expect(p.ranked.map((c) => c.poi.name)).toEqual(['Pharmacy', 'A cafe', 'B cafe', 'Doctor']);
    expect(p.ranked.map((c) => c.selected)).toEqual([true, true, false, false]);

    // Enough for everything: all four selected, spent = sum of midpoints.
    const full = plan(all, 3 * mobile + fixed);
    expect(full.selectedIds).toHaveLength(4);
    expect(full.spent).toBe(3 * mobile + fixed);
    expect(plan(all, 0).selectedIds).toEqual([]);
  });
});

describe('result sentence', () => {
  it('computes the share before and after', () => {
    const pois = [
      poi({ exact: 1, lat: 1 }),
      poi({ exact: 1, lat: 2 }),
      poi({ rating: 'yes', gt: 'yes', stepCount: '0' }),
      poi({ rating: 'yes', stepCount: '0', review: { status: 'confirmed', rating: 'yes', reviewed_at: null } }),
      poi({ rating: 'yes', stepCount: '0' }), // AI yes only: not counted as accessible
      poi({ noAi: true }),
    ];
    const p = plan(pois, BUDGET.max);
    expect(p.accessibleNow).toBe(2);
    expect(resultSentence(BUDGET.max, p)).toBe(
      `With €${BUDGET.max.toLocaleString('en-US')}, 2 places become accessible; the neighbourhood goes from 33 % to 67 %.`,
    );
  });
});
