import type { LoadedPoi } from '../data/source';
import { profileTypeOf } from '../config/profileTypes';
import { pinState } from '../rating';
import { Pin } from './Pin';

/** Every place as a button. The keyboard and screen-reader way to reach what the map shows. */
export function PlaceList({ pois, total, onSelect }: { pois: LoadedPoi[]; total: number; onSelect: (id: string) => void }) {
  return (
    <section aria-labelledby="list-heading">
      <h2 id="list-heading">
        Places ({pois.length === total ? total : `${pois.length} of ${total}`})
      </h2>
      {pois.length === 0 && <p className="muted">No place matches the filters.</p>}
      <ul className="place-list">
        {pois.map((poi) => (
          <li key={poi.poi_id}>
            <button type="button" onClick={() => onSelect(poi.poi_id)}>
              <Pin state={pinState(poi)} size={22} subject={profileTypeOf(poi).subject} />
              <span className="place-name">{poi.name}</span>
              <span className="muted">{poi.category.replaceAll('_', ' ')}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
