// A profile type says which facts the AI drafts for a kind of place and how to show them.
// The detail panel and the confirm / correct flow are driven by this, so a new kind of place
// (playgrounds, ...) is a new entry here, not new panel code. Extensions add theirs with
// registerProfileType() from their own folder.

import type { LoadedPoi } from '../data/source';
import type { ProfileValue } from '../data/types';

export interface ProfileField {
  /** Looked up on `ai` first (step_count, ramp_visible, ...), then on `ai.profile`. */
  key: string;
  label: string;
  kind: 'steps' | 'boolean' | 'enum' | 'list' | 'number';
  /** enum: value -> text shown. Unknown values are shown as written. */
  options?: Record<string, string>;
  /** Text for null. Default "Unclear". */
  nullLabel?: string;
}

export interface ProfileType {
  id: string;
  /** Singular, lower case: "entrance", "playground". */
  subject: string;
  /** true = the fields are stand-ins until the real checklist is agreed. Shown in the panel. */
  placeholder?: boolean;
  fields: ProfileField[];
  /** Label of the third review button. */
  notVisibleLabel: string;
  /** Shown when a place has no photo. */
  noPhotoText: string;
}

const UNCLEAR = 'Unclear';
const STEPS: Record<string, string> = { '0': 'No step', '1': '1 step', '2+': '2 or more steps', unclear: UNCLEAR };

export const ENTRANCE_PROFILE: ProfileType = {
  id: 'entrance',
  subject: 'entrance',
  notVisibleLabel: 'Entrance not visible',
  noPhotoText: 'No street-level photo shows this entrance. A volunteer needs to visit.',
  fields: [
    { key: 'step_count', label: 'Steps', kind: 'steps' },
    { key: 'step_count_exact', label: 'Steps counted', kind: 'number' },
    { key: 'step_height', label: 'Step height', kind: 'enum', options: { flush_or_tiny: 'Flush (under 3 cm)', low_up_to_7cm: 'Low (up to 7 cm)', high_over_7cm: 'High (over 7 cm)', not_applicable: 'No step', unclear: UNCLEAR } },
    { key: 'ramp_visible', label: 'Ramp visible', kind: 'boolean' },
    { key: 'threshold', label: 'Door threshold', kind: 'enum', options: { none: 'None', low: 'Low', high: 'High', unclear: UNCLEAR } },
    { key: 'door', label: 'Door', kind: 'enum', options: { automatic: 'Automatic', manual_light: 'Manual, light', manual_heavy: 'Manual, heavy', unclear: UNCLEAR } },
    { key: 'width_class', label: 'Door width', kind: 'enum', options: { narrow: 'Narrow (under 80 cm)', standard: 'Standard (80 to 90 cm)', wide: 'Wide (over 90 cm)', unclear: UNCLEAR } },
    { key: 'obstacles', label: 'Obstacles', kind: 'list' },
    { key: 'entrance_visible', label: 'Entrance visible', kind: 'boolean' },
    { key: 'name_match', label: 'Sign matches name', kind: 'boolean', nullLabel: 'No sign readable' },
  ],
};

const types = new Map<string, ProfileType>([[ENTRANCE_PROFILE.id, ENTRANCE_PROFILE]]);

export function registerProfileType(type: ProfileType): void {
  types.set(type.id, type);
}

/** The profile type of a place. Unknown or missing `profile_type` means an entrance. */
export function profileTypeOf(poi: Pick<LoadedPoi, 'profile_type'>): ProfileType {
  return types.get(poi.profile_type ?? ENTRANCE_PROFILE.id) ?? ENTRANCE_PROFILE;
}

const words = (value: string) => value.replaceAll('_', ' ');

/** The value of one field for a place, or undefined if the data does not carry it. */
export function fieldValue(poi: LoadedPoi, key: string): ProfileValue | undefined {
  if (!poi.ai) return undefined;
  const direct = (poi.ai as unknown as Record<string, ProfileValue | undefined>)[key];
  return direct !== undefined && key !== 'profile' ? direct : poi.ai.profile?.[key];
}

export function formatField(field: ProfileField, value: ProfileValue): string {
  if (value === null) return field.nullLabel ?? UNCLEAR;
  if (field.kind === 'steps') return STEPS[String(value)] ?? String(value);
  if (field.kind === 'boolean') return value === true ? 'Yes' : value === false ? 'No' : words(String(value));
  if (Array.isArray(value)) return value.length ? value.map(words).join(', ') : 'None seen';
  if (field.kind === 'enum') return field.options?.[String(value)] ?? words(String(value));
  return String(value);
}
