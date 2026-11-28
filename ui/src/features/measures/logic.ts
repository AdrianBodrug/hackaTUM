// Pure logic for the improvement measures: who is a candidate, which measure, cost, benefit,
// ranking and greedy selection under a budget. No React, no DOM.

import type { LoadedPoi } from '../../data/source';
import type { Rating } from '../../data/types';
import {
  BONUS_RADIUS_M,
  CATEGORY_WEIGHTS,
  COSTS,
  DEFAULT_WEIGHT,
  GAP_BONUS,
  type CostRange,
} from './config';

export type MeasureClass = 'mobile_ramp' | 'fixed_ramp' | 'case_by_case';

export const MEASURE_LABEL: Record<MeasureClass, string> = {
  mobile_ramp: 'Mobile ramp and bell',
  fixed_ramp: 'Fixed ramp or platform lift (needs planning)',
  case_by_case: 'Case by case',
};

export interface AddOn {
  label: string;
  cost: CostRange;
  /** Obstacles to clear, for "Clear the entrance". */
  details?: string[];
}

export interface Candidate {
  poi: LoadedPoi;
  steps: number;
  /** true = step count comes from "2+" and is a guess. */
  estimated: boolean;
  measure: MeasureClass;
  addOns: AddOn[];
  /** null for "Case by case". */
  cost: CostRange | null;
  weight: number;
  /** true = no accessible place of the same category within the radius. */
  gapBonus: boolean;
  benefit: number;
}

export interface RankedCandidate extends Candidate {
  cost: CostRange;
  midpoint: number;
  /** Benefit per euro of the cost midpoint. */
  benefitPerEuro: number;
  rank: number;
  selected: boolean;
}

/** The human's rating if a human gave one, otherwise the AI's. */
export function currentRating(poi: LoadedPoi): Rating | 'unclear' | null {
  const { status, rating } = poi.review;
  if ((status === 'confirmed' || status === 'corrected') && rating) return rating;
  return poi.ai ? poi.ai.rating : null;
}

/** Accessible now = human-verified "yes", or OSM already says wheelchair=yes. */
export function isAccessibleNow(poi: LoadedPoi): boolean {
  const verifiedYes =
    (poi.review.status === 'confirmed' || poi.review.status === 'corrected') && poi.review.rating === 'yes';
  return verifiedYes || poi.ground_truth_wheelchair === 'yes';
}

/** Step count from the profile, or from the coarse step_count. null = not known or zero. */
export function stepInfo(poi: LoadedPoi): { steps: number; estimated: boolean } | null {
  if (!poi.ai) return null;
  const exact = poi.ai.profile?.step_count_exact;
  if (typeof exact === 'number') return exact >= 1 ? { steps: exact, estimated: false } : null;
  if (poi.ai.step_count === '1') return { steps: 1, estimated: false };
  if (poi.ai.step_count === '2+') return { steps: 2, estimated: true };
  return null;
}

export function measureClass(steps: number): MeasureClass {
  if (steps <= 1) return 'mobile_ramp';
  if (steps <= 3) return 'fixed_ramp';
  return 'case_by_case';
}

const BASE_COST: Record<MeasureClass, CostRange | null> = {
  mobile_ramp: COSTS.mobileRamp,
  fixed_ramp: COSTS.fixedRamp,
  case_by_case: null,
};

export function addOns(poi: LoadedPoi): AddOn[] {
  const profile = poi.ai?.profile;
  const result: AddOn[] = [];
  if (profile?.threshold === 'high') result.push({ label: 'Threshold ramp', cost: COSTS.thresholdRamp });
  const obstacles = profile?.obstacles;
  if (Array.isArray(obstacles) && obstacles.length > 0) {
    result.push({ label: 'Clear the entrance', cost: COSTS.clearEntrance, details: obstacles });
  }
  return result;
}

export function categoryWeight(category: string): number {
  return CATEGORY_WEIGHTS[category] ?? DEFAULT_WEIGHT;
}

/** Great-circle distance in metres. */
export function haversineMeters(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371000;
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

/** true = no accessible place of the same category within the radius. */
export function hasGap(poi: LoadedPoi, all: LoadedPoi[], radius = BONUS_RADIUS_M): boolean {
  return !all.some(
    (other) =>
      other.poi_id !== poi.poi_id &&
      other.category === poi.category &&
      isAccessibleNow(other) &&
      haversineMeters(poi.lat, poi.lon, other.lat, other.lon) <= radius,
  );
}

/** A place that is limited or not accessible because of steps, or null. */
export function toCandidate(poi: LoadedPoi, all: LoadedPoi[]): Candidate | null {
  if (!poi.ai || poi.ai.ramp_visible) return null;
  // A human looked and could not see the entrance: the AI's step count is not something to plan on.
  if (poi.review.status === 'entrance_not_visible') return null;
  const rating = currentRating(poi);
  if (rating !== 'limited' && rating !== 'no') return null;
  // Already counted as accessible (OSM says yes): fixing it would not change the share.
  if (isAccessibleNow(poi)) return null;
  const info = stepInfo(poi);
  if (!info) return null;
  const measure = measureClass(info.steps);
  const extras = addOns(poi);
  const base = BASE_COST[measure];
  const cost = base
    ? extras.reduce((sum, a) => ({ min: sum.min + a.cost.min, max: sum.max + a.cost.max }), { ...base })
    : null;
  const weight = categoryWeight(poi.category);
  const gapBonus = hasGap(poi, all);
  return {
    poi,
    steps: info.steps,
    estimated: info.estimated,
    measure,
    addOns: extras,
    cost,
    weight,
    gapBonus,
    benefit: weight * (gapBonus ? GAP_BONUS : 1),
  };
}

export interface Plan {
  ranked: RankedCandidate[];
  caseByCase: Candidate[];
  selectedIds: string[];
  /** Sum of cost midpoints of the selected places. */
  spent: number;
  total: number;
  accessibleNow: number;
  percentNow: number;
  percentAfter: number;
}

/** Ranks by benefit per euro (ties by name), then selects greedily under the budget. */
export function plan(pois: LoadedPoi[], budget: number): Plan {
  const candidates = pois.map((p) => toCandidate(p, pois)).filter((c): c is Candidate => c !== null);
  const caseByCase = candidates
    .filter((c) => c.cost === null)
    .sort((a, b) => a.poi.name.localeCompare(b.poi.name));
  const sorted = candidates
    .filter((c): c is Candidate & { cost: CostRange } => c.cost !== null)
    .map((c) => {
      const midpoint = (c.cost.min + c.cost.max) / 2;
      return { ...c, midpoint, benefitPerEuro: midpoint > 0 ? c.benefit / midpoint : Infinity };
    })
    .sort((a, b) => b.benefitPerEuro - a.benefitPerEuro || a.poi.name.localeCompare(b.poi.name));

  let remaining = budget;
  const ranked: RankedCandidate[] = sorted.map((c, i) => {
    const selected = c.midpoint <= remaining;
    if (selected) remaining -= c.midpoint;
    return { ...c, rank: i + 1, selected };
  });
  const selectedIds = ranked.filter((c) => c.selected).map((c) => c.poi.poi_id);
  const total = pois.length;
  const accessibleNow = pois.filter(isAccessibleNow).length;
  const pct = (n: number) => (total === 0 ? 0 : Math.round((n / total) * 100));
  return {
    ranked,
    caseByCase,
    selectedIds,
    spent: budget - remaining,
    total,
    accessibleNow,
    percentNow: pct(accessibleNow),
    percentAfter: pct(accessibleNow + selectedIds.length),
  };
}

export function euros(n: number): string {
  return `€${Math.round(n).toLocaleString('en-US')}`;
}

export function rangeText(cost: CostRange): string {
  return `${euros(cost.min)} to ${euros(cost.max)}`;
}

export function resultSentence(budget: number, p: Plan): string {
  const n = p.selectedIds.length;
  return `With ${euros(budget)}, ${n} ${n === 1 ? 'place becomes' : 'places become'} accessible; the neighbourhood goes from ${p.percentNow} % to ${p.percentAfter} %.`;
}

export function categoryLabel(category: string): string {
  const text = category.replace(/_/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Why an entry ranks where it does, in plain words. */
export function explanation(c: RankedCandidate): string {
  const cat = categoryLabel(c.poi.category);
  const lower = cat.toLowerCase();
  const gap = c.gapBonus
    ? `No accessible ${lower} within ${BONUS_RADIUS_M} m (×${GAP_BONUS}).`
    : `An accessible ${lower} is within ${BONUS_RADIUS_M} m (no bonus).`;
  const per1000 = Number.isFinite(c.benefitPerEuro) ? (c.benefitPerEuro * 1000).toFixed(1) : 'no cost';
  return `${cat} (weight ${c.weight}). ${gap} Benefit per €1,000: ${per1000}`;
}
