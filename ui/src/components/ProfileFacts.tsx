import { fieldValue, formatField, profileTypeOf } from '../config/profileTypes';
import type { LoadedPoi } from '../data/source';

/** The AI's facts about a place as dt/dd pairs, driven by the place's profile type. */
export function ProfileFacts({ poi }: { poi: LoadedPoi }) {
  return (
    <>
      {profileTypeOf(poi).fields.map((field) => {
        const value = fieldValue(poi, field.key);
        if (value === undefined) return null;
        return (
          <div key={field.key} className="fact">
            <dt>{field.label}</dt>
            <dd>{formatField(field, value)}</dd>
          </div>
        );
      })}
    </>
  );
}
