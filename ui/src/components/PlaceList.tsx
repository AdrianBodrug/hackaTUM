import { memo, useState } from 'react';
import type { LoadedPoi } from '../data/source';
import { profileTypeOf } from '../config/profileTypes';
import { pinState } from '../rating';
import { Pin } from './Pin';

/** A long list is shown in steps, so a dataset with thousands of places stays quick. */
const STEP = 150;

/** Every place as a button. The keyboard and screen-reader way to reach what the map shows. */
export const PlaceList = memo(function PlaceList({ pois, total, onSelect }: { pois: LoadedPoi[]; total: number; onSelect: (id: string) => void }) {
  const [limit, setLimit] = useState(STEP);
  const shown = pois.length > limit ? pois.slice(0, limit) : pois;
  const left = pois.length - shown.length;
  return (
    <section aria-labelledby="list-heading">
      <h2 id="list-heading">
        Places ({pois.length === total ? total : `${pois.length} of ${total}`})
      </h2>
      {pois.length === 0 && <p className="muted">No place matches the filters.</p>}
      <ul className="place-list">
        {shown.map((poi) => (
          <li key={poi.poi_id}>
            <button type="button" onClick={() => onSelect(poi.poi_id)}>
              <Pin state={pinState(poi)} size={22} subject={profileTypeOf(poi).subject} />
              <span className="place-name">{poi.name}</span>
              <span className="muted">{poi.category.replaceAll('_', ' ')}</span>
            </button>
          </li>
        ))}
      </ul>
      {left > 0 && (
        <button type="button" className="btn btn--wide place-list__more" onClick={() => setLimit(limit + STEP)}>
          Show {Math.min(STEP, left)} more ({left} not shown)
        </button>
      )}
    </section>
  );
});
