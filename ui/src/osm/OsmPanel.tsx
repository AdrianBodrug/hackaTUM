import { useMemo } from 'react';
import type { OsmLayer, OsmPlace } from './data';
import { GROUPS, groupOf, OSM_COLOR, OSM_RATING_LABEL, ratingOf, type OsmFilter, type OsmRatingKey } from './filter';

const RATINGS: OsmRatingKey[] = ['yes', 'limited', 'no', 'none'];
const SEARCH_LIMIT = 25;
const fmt = (n: number) => n.toLocaleString('en-GB');

export function OsmDot({ rating, size = 12 }: { rating: OsmRatingKey; size?: number }) {
  const color = OSM_COLOR[rating];
  return (
    <svg width={size} height={size} viewBox="0 0 12 12" aria-hidden="true" focusable="false" className="osm-dot">
      <circle cx="6" cy="6" r="4.5" fill={rating === 'none' ? '#fff' : color} stroke={rating === 'none' ? color : '#fff'} strokeWidth="1.5" />
    </svg>
  );
}

const toggle = <T,>(list: T[], value: T) => (list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);

interface Props {
  layer: OsmLayer | null;
  error: string | null;
  /** Places outside our own dataset (those already have a pin). */
  places: OsmPlace[];
  /** After the filter. */
  shown: OsmPlace[];
  filter: OsmFilter;
  onChange: (filter: OsmFilter) => void;
  onSelect: (id: string) => void;
}

/** Filters for the OpenStreetMap layer, with counts, and a name search that lists matches. */
export function OsmPanel({ layer, error, places, shown, filter, onChange, onSelect }: Props) {
  // Counts per rating within the chosen groups, and per group within the chosen ratings.
  const counts = useMemo(() => {
    const byRating: Record<string, number> = {};
    const byGroup: Record<string, number> = {};
    for (const p of places) {
      const r = ratingOf(p);
      const g = groupOf(p);
      if (filter.groups.includes(g)) byRating[r] = (byRating[r] ?? 0) + 1;
      if (filter.ratings.includes(r)) byGroup[g] = (byGroup[g] ?? 0) + 1;
    }
    return { byRating, byGroup };
  }, [places, filter.groups, filter.ratings]);

  const rated = useMemo(() => places.filter((p) => p.wheelchair).length, [places]);
  const results = filter.query.trim() ? shown.slice(0, SEARCH_LIMIT) : [];

  return (
    <details className="osm-panel" open>
      <summary>
        <span>OpenStreetMap places</span>
        <span className="muted small">
          {layer ? `${fmt(rated)} of ${fmt(places.length)} rated` : error ? 'not loaded' : 'loading…'}
        </span>
      </summary>
      {error && <p className="small banner-inline">{error}</p>}
      {layer && (
        <div className="osm-body">
          <label className="switch">
            <input type="checkbox" checked={filter.show} onChange={(e) => onChange({ ...filter, show: e.target.checked })} />
            Show on the map
          </label>
          <button
            type="button"
            className="btn btn--small osm-fade"
            aria-pressed={filter.fadeRated}
            disabled={!filter.show}
            onClick={() => onChange({ ...filter, fadeRated: !filter.fadeRated })}
          >
            {filter.fadeRated ? 'Rated places faded' : 'Fade rated places'}
          </button>

          <fieldset className="chips" disabled={!filter.show}>
            <legend>Wheelchair tag</legend>
            {RATINGS.map((r) => (
              <button
                key={r}
                type="button"
                className="chip"
                aria-pressed={filter.ratings.includes(r)}
                onClick={() => onChange({ ...filter, ratings: toggle(filter.ratings, r) })}
              >
                <OsmDot rating={r} />
                {OSM_RATING_LABEL[r]}
                <span className="chip-count">{fmt(counts.byRating[r] ?? 0)}</span>
              </button>
            ))}
          </fieldset>

          <fieldset className="chips" disabled={!filter.show}>
            <legend>
              Place type{' '}
              <button
                type="button"
                className="link-btn"
                onClick={() =>
                  onChange({ ...filter, groups: filter.groups.length === GROUPS.length ? [] : GROUPS.map((g) => g.id) })
                }
              >
                {filter.groups.length === GROUPS.length ? 'none' : 'all'}
              </button>
            </legend>
            {GROUPS.map((g) => (
              <button
                key={g.id}
                type="button"
                className="chip"
                aria-pressed={filter.groups.includes(g.id)}
                onClick={() => onChange({ ...filter, groups: toggle(filter.groups, g.id) })}
              >
                {g.label}
                <span className="chip-count">{fmt(counts.byGroup[g.id] ?? 0)}</span>
              </button>
            ))}
          </fieldset>

          <label className="osm-search">
            <span className="visually-hidden">Search OpenStreetMap places by name or type</span>
            <input
              type="search"
              placeholder="Search by name or type, e.g. bakery"
              value={filter.query}
              disabled={!filter.show}
              onChange={(e) => onChange({ ...filter, query: e.target.value })}
            />
          </label>

          <p className="small muted" role="status">
            {filter.show ? `${fmt(shown.length)} on the map` : 'Layer hidden'}
            {layer.osmTimestamp && ` · OSM data from ${new Date(layer.osmTimestamp).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}`}
          </p>

          {results.length > 0 && (
            <ul className="place-list osm-results">
              {results.map((p) => (
                <li key={p.id}>
                  <button type="button" onClick={() => onSelect(p.id)}>
                    <OsmDot rating={ratingOf(p)} size={14} />
                    <span className="place-name">{p.name ?? 'Unnamed'}</span>
                    <span className="muted">{p.category.replaceAll('_', ' ')}</span>
                  </button>
                </li>
              ))}
              {shown.length > SEARCH_LIMIT && (
                <li className="small muted osm-more">and {fmt(shown.length - SEARCH_LIMIT)} more. Type more to narrow down.</li>
              )}
            </ul>
          )}
        </div>
      )}
    </details>
  );
}
