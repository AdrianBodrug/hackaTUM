// Contract between pipeline and UI. Human-readable version: docs/data-contract.md
// Field names follow pipeline/poi_pipeline/models.py (ManifestEntry, Candidate).
// The UI ignores any extra fields the pipeline writes (target_lat, score, ...).

export type Rating = 'yes' | 'limited' | 'no';
/** The model may abstain. 'unclear' is the spelling pipeline/evaluate_predictions.py uses. */
export type AiRating = Rating | 'unclear';
export type StepCount = '0' | '1' | '2+' | 'unclear';
export type ReviewStatus = 'unreviewed' | 'confirmed' | 'corrected' | 'entrance_not_visible';

/** One street-level photo. Same names as the pipeline's Candidate. */
export interface Candidate {
  image_id: string;
  /** Relative to results.json. null if the image was not downloaded (--dry-run). */
  local_image_path: string | null;
  /** Link to the photo on mapillary.com, used for the attribution link. */
  mapillary_url: string;
  captured_at: string | null; // ISO 8601
  creator_username: string | null;
  distance_meters: number;
  license: string; // "CC-BY-SA 4.0"
  /** Optional. Where the photo comes from: "mapillary" (default), "panoramax", "kartaview", "wikimedia", "google" (comparison only, not open). */
  provider?: string;
}

/** One value of the optional detailed profile. */
export type ProfileValue = string | number | boolean | null | string[];

/** What the vision model said. Written by the VLM step. */
export interface AiAssessment {
  model: string;
  /** Which candidate the answer is based on. null = all of them / not recorded. */
  image_id: string | null;
  entrance_visible: boolean;
  /** Does a sign in the photo match the place name? null = no sign readable. */
  name_match: boolean | null;
  step_count: StepCount;
  ramp_visible: boolean;
  rating: AiRating;
  /** 0 to 1. null if the model gives no confidence. */
  confidence: number | null;
  reasoning: string;
  /**
   * Optional detailed profile. Keys depend on `Poi.profile_type`; see docs/data-contract.md.
   * Entrance: step_count_exact, step_height, threshold, door, width_class, obstacles.
   */
  profile?: Record<string, ProfileValue>;
}

/** Written by the UI only. The pipeline may leave it out. */
export interface Review {
  status: ReviewStatus;
  /** The human's rating. null while unreviewed and for entrance_not_visible. */
  // 'corrected' also covers a human rating for a place that had no AI suggestion.
  rating: Rating | null;
  reviewed_at: string | null; // ISO 8601
}

export interface Poi {
  poi_id: string; // "node/123"
  osm_url: string;
  name: string; // "Unnamed" if OSM has no name
  category: string; // value of amenity=* or shop=*
  category_key?: 'amenity' | 'shop';
  lat: number;
  lon: number;
  /** Existing OSM wheelchair=* tag. Non-null = evaluation set. Never shown to the VLM. */
  ground_truth_wheelchair: Rating | null;
  /** Best first. Empty = no usable photo (entries from pois_without_imagery.json). */
  candidates: Candidate[];
  /** null = the VLM has not looked at this place (yet, or there is no photo). */
  ai: AiAssessment | null;
  review?: Review;
  /** Optional. Which checklist the AI filled in. Missing = "entrance". */
  profile_type?: string;
  /** Optional. OSM tags worth collecting on site, e.g. ["toilets:wheelchair"]. */
  missing_tags?: string[];
}

export interface ResultsFile {
  schema_version: 1;
  generated_at: string; // ISO 8601
  /** true = invented AI answers and photos. The UI shows a "mock data" notice. */
  mock?: boolean;
  area?: string;
  attribution?: { osm: string; images: string };
  pois: Poi[];
}
