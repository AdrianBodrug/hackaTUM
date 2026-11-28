// Settings for the "Needs a photo" view. Plain values only, no logic.

export interface LatLon {
  lat: number;
  lon: number;
}

export interface NearbyConfig {
  /** AI answers below this confidence count as uncertain (only while no human has reviewed them). */
  lowConfidence: number;
  /** Places within this many metres of a photo spot count towards "1 photo, up to N places". */
  gainRadiusMeters: number;
  /** How many places the list shows. */
  limit: number;
  /** Fixed point for the "Use demo location" button (Munich Maxvorstadt). */
  demoLocation: LatLon;
  /** How long to wait for the browser location before giving up, in milliseconds. */
  geolocationTimeoutMs: number;
  /**
   * Categories that never get a photo prompt.
   * Schools and kindergartens are excluded because photos there would be taken near children.
   */
  blockedCategories: string[];
  /** Higher number = shown first. Categories not listed get `defaultPriority`. */
  categoryPriority: Record<string, number>;
  defaultPriority: number;
}

export const NEARBY_CONFIG: NearbyConfig = {
  lowConfidence: 0.5,
  gainRadiusMeters: 25,
  limit: 5,
  demoLocation: { lat: 48.1503, lon: 11.5745 },
  geolocationTimeoutMs: 10000,
  blockedCategories: ['school', 'kindergarten'],
  categoryPriority: {
    pharmacy: 2,
    doctors: 2,
    dentist: 2,
    clinic: 2,
    supermarket: 2,
    post_office: 2,
    townhall: 2,
    library: 2,
    bank: 2,
  },
  defaultPriority: 1,
};
