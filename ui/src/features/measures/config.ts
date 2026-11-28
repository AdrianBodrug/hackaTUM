// =====================================================================================
//  PLACEHOLDER COSTS. Every euro amount below is invented and must be set by Max.
//  This is the ONLY file with prices. The UI shows a visible note while
//  COSTS_ARE_PLACEHOLDER is true.
// =====================================================================================

export const COSTS_ARE_PLACEHOLDER = true;
export const COST_STATUS = 'PLACEHOLDER: to be set by Max';

export interface CostRange {
  min: number;
  max: number;
}

/** Cost class of each measure, in euros (min to max). PLACEHOLDER: to be set by Max. */
export const COSTS = {
  /** 1 step. */
  mobileRamp: { min: 300, max: 800 },
  /** 2 to 3 steps. */
  fixedRamp: { min: 3000, max: 12000 },
  /** Add-on: threshold is "high". */
  thresholdRamp: { min: 50, max: 200 },
  /** Add-on: obstacles in front of the entrance. */
  clearEntrance: { min: 0, max: 100 },
} satisfies Record<string, CostRange>;

/** Budget slider, in euros. */
export const BUDGET = { min: 0, max: 30000, step: 500, default: 15000 };

/** Benefit weight per OSM category. Every other category weighs DEFAULT_WEIGHT. */
export const CATEGORY_WEIGHTS: Record<string, number> = {
  pharmacy: 3,
  doctors: 3,
  dentist: 3,
  clinic: 3,
  townhall: 2,
  post_office: 2,
  community_centre: 2,
  library: 2,
  supermarket: 2,
};
export const DEFAULT_WEIGHT = 1;

/** Multiplier when no accessible place of the same category is within BONUS_RADIUS_M. */
export const GAP_BONUS = 1.5;
export const BONUS_RADIUS_M = 300;
