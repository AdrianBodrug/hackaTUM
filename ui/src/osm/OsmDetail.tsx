import { useEffect, useRef } from 'react';
import type { OsmPlace } from './data';
import { GROUPS, groupOf, OSM_RATING_LABEL, ratingOf } from './filter';
import { OsmDot } from './OsmPanel';

/** A place from the OpenStreetMap layer. Read-only: it shows what OSM already says. */
export function OsmDetail({ place, onClose }: { place: OsmPlace; onClose: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), [place.id]);
  const rating = ratingOf(place);
  const group = GROUPS.find((g) => g.id === groupOf(place))?.label;
  const url = `https://www.openstreetmap.org/${place.id}`;

  return (
    <article className="detail" aria-labelledby="osm-name">
      <div key={place.id} className="detail-body">
        <div className="detail-head">
          <div>
            <h2 id="osm-name" ref={heading} tabIndex={-1}>
              {place.name ?? 'Unnamed'}
            </h2>
            <p className="muted">
              {place.category.replaceAll('_', ' ')} · {group}
            </p>
          </div>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
        </div>

        <p className="status-line pin-inline">
          <OsmDot rating={rating} size={18} />
          <span>
            {OSM_RATING_LABEL[rating]}
            <span className="muted"> · from OpenStreetMap</span>
          </span>
        </p>
        {!place.wheelchair && (
          <p className="door-note">
            <strong>Nobody has rated this place yet.</strong> It is a candidate for the AI pre-scan or a volunteer visit.
          </p>
        )}

        <dl className="facts">
          <dt>Tag</dt>
          <dd>
            <code>wheelchair={place.wheelchair ?? '(missing)'}</code>
          </dd>
          <dt>Accessible toilet</dt>
          <dd>{place.toiletsWheelchair ? OSM_RATING_LABEL[place.toiletsWheelchair] : 'Not tagged'}</dd>
          {place.address && (
            <>
              <dt>Address</dt>
              <dd>{place.address}</dd>
            </>
          )}
        </dl>
        {place.description && (
          <blockquote className="reasoning">
            <span className="visually-hidden">Accessibility description from OpenStreetMap: </span>
            {place.description}
          </blockquote>
        )}

        <p className="small">
          <a href={url} target="_blank" rel="noreferrer">
            Open in OpenStreetMap
            <span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        </p>
        <p className="muted small">This place is not in our pipeline yet, so there is no photo or AI suggestion for it.</p>
      </div>
    </article>
  );
}
