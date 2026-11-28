import type { LoadedPoi } from '../data/source';
import type { ReviewStatus } from '../data/types';
import { FILTER_LABEL, pinState, type PinKind } from '../rating';

export interface FilterState {
  status: ReviewStatus | 'all';
  rating: PinKind | 'all';
}

export const NO_FILTER: FilterState = { status: 'all', rating: 'all' };

const STATUS_LABEL: Record<ReviewStatus, string> = {
  unreviewed: 'Unreviewed',
  confirmed: 'Confirmed',
  corrected: 'Corrected',
  entrance_not_visible: 'Entrance not visible',
};

/** The rating filter uses the rating the pin shows: the human's if there is one, else the AI's. */
export function matches(poi: LoadedPoi, filter: FilterState): boolean {
  return (
    (filter.status === 'all' || poi.review.status === filter.status) &&
    (filter.rating === 'all' || pinState(poi).kind === filter.rating)
  );
}

interface Props {
  filter: FilterState;
  shown: number;
  total: number;
  onChange: (filter: FilterState) => void;
  /** Label of the "not visible" status for this dataset. Default: entrances. */
  notVisibleLabel?: string;
}

export function Filters({ filter, shown, total, onChange, notVisibleLabel }: Props) {
  const active = filter.status !== 'all' || filter.rating !== 'all';
  return (
    <form className="filters" aria-label="Filter places" onSubmit={(e) => e.preventDefault()}>
      <label>
        Review status
        <select value={filter.status} onChange={(e) => onChange({ ...filter, status: e.target.value as FilterState['status'] })}>
          <option value="all">All</option>
          {Object.entries(STATUS_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {value === 'entrance_not_visible' && notVisibleLabel ? notVisibleLabel : label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Rating
        <select value={filter.rating} onChange={(e) => onChange({ ...filter, rating: e.target.value as FilterState['rating'] })}>
          <option value="all">All</option>
          {Object.entries(FILTER_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <button type="button" className="btn btn--small" disabled={!active} onClick={() => onChange(NO_FILTER)}>
        Clear filters
      </button>
      <p role="status">
        Showing {shown} of {total} places
      </p>
    </form>
  );
}
