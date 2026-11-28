import { useEffect, useMemo, useRef, useState } from 'react';
import { PhotoCheck } from '../../components/PhotoCheck';
import { Pin } from '../../components/Pin';
import { FEATURES } from '../../config/features';
import { pinState } from '../../rating';
import type { Extension, ExtensionPanelProps } from '../registry';
import { NEARBY_CONFIG, type LatLon } from './config';
import { countSettledByOsm, formatDistance, gainText, nearbyNeeds, reasonText, type NeedEntry } from './logic';
import './nearby.css';

type Place = { point: LatLon; source: 'device' | 'demo' };

const CAPTURE = 'The entrance only: the door and the ground in front of it. No people, no interiors.';

function NearbyPanel({ pois, onSelect, onHighlight }: ExtensionPanelProps) {
  const [place, setPlace] = useState<Place | null>(null);
  const [status, setStatus] = useState('');
  const [locating, setLocating] = useState(false);

  const entries = useMemo(() => (place ? nearbyNeeds(pois, place.point) : []), [pois, place]);
  const idsKey = entries.map((entry) => entry.poi.poi_id).join('|');

  // Keep the latest callback without re-running the effects when the parent passes a new function.
  const highlight = useRef(onHighlight);
  highlight.current = onHighlight;

  useEffect(() => {
    highlight.current(place ? (idsKey ? idsKey.split('|') : []) : null);
  }, [place, idsKey]);

  useEffect(() => () => highlight.current(null), []);

  function chooseDemo() {
    setPlace({ point: NEARBY_CONFIG.demoLocation, source: 'demo' });
    setStatus('Using the demo location in Munich Maxvorstadt.');
  }

  function locateDevice() {
    if (!('geolocation' in navigator)) {
      setStatus('This browser cannot share a location. You can use the demo location instead.');
      return;
    }
    setLocating(true);
    setStatus('Asking the browser for your location…');
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLocating(false);
        setPlace({ point: { lat: position.coords.latitude, lon: position.coords.longitude }, source: 'device' });
        setStatus('Using your location.');
      },
      (error) => {
        setLocating(false);
        setStatus(
          error.code === error.PERMISSION_DENIED
            ? 'Location access was not allowed. You can use the demo location instead.'
            : 'Your location could not be found. You can use the demo location instead.',
        );
      },
      { timeout: NEARBY_CONFIG.geolocationTimeoutMs, maximumAge: 60000 },
    );
  }

  return (
    <section className="nearby" aria-labelledby="nearby-heading">
      <h2 id="nearby-heading">Needs a photo</h2>
      <p className="muted small">
        Places near you that most need a new photo of the entrance, or details checked on site.
      </p>

      <div className="nearby__controls">
        <button type="button" className="btn btn--primary btn--small" onClick={locateDevice} disabled={locating}>
          Use my location
        </button>
        <button type="button" className="btn btn--small" onClick={chooseDemo}>
          Use demo location
        </button>
      </div>
      <p className="muted small">Your location stays in this page. It is not stored or sent anywhere.</p>
      <p className="muted small">
        Places that already have a wheelchair tag in OpenStreetMap or a human rating are not asked for a photo (
        {countSettledByOsm(pois)} with an OpenStreetMap tag here).
      </p>
      <p className="nearby__status small" aria-live="polite">
        {status}
      </p>

      {!place ? (
        <p className="nearby__intro">Choose a location to see the five places nearby that need help most.</p>
      ) : (
        <>
          <p className="small muted">
            Location: {place.source === 'demo' ? 'demo location (Munich Maxvorstadt)' : 'your location'}
          </p>
          {entries.length === 0 ? (
            <p className="nearby__intro">Nothing nearby needs a photo right now.</p>
          ) : (
            <ol className="nearby__list">
              {entries.map((entry) => (
                <NeedItem key={entry.poi.poi_id} entry={entry} onSelect={onSelect} />
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  );
}

function NeedItem({ entry, onSelect }: { entry: NeedEntry; onSelect: (poiId: string) => void }) {
  const [open, setOpen] = useState(false);
  const { poi } = entry;
  const helpId = `nearby-help-${poi.poi_id.replace(/\W/g, '-')}`;
  // An entry that only lacks tags needs a visit, not a photo.
  const needsPhoto = entry.reasons.some((reason) => reason.kind !== 'missing_tags');
  return (
    <li className="nearby__item">
      <div className="nearby__head">
        <button type="button" className="nearby__name" onClick={() => onSelect(poi.poi_id)}>
          {poi.name}
        </button>
        <span className="small muted">{formatDistance(entry.distanceMeters)}</span>
      </div>
      <p className="small">
        <span className="muted">{poi.category.replace(/_/g, ' ')}</span> · <Pin state={pinState(poi)} size={16} label />
      </p>
      <ul className="nearby__reasons small">
        {entry.reasons.map((reason) => (
          <li key={reason.kind}>{reasonText(reason)}</li>
        ))}
      </ul>
      {!needsPhoto ? (
        <p className="small muted">No new photo needed here. Only the details above are missing.</p>
      ) : (
        <>
      <p className="small">
        <strong>{gainText(entry.gain)}</strong>
      </p>
      <p className="small muted">What to capture: {CAPTURE}</p>
      <button
        type="button"
        className="btn btn--small"
        aria-expanded={open}
        aria-controls={helpId}
        onClick={() => setOpen((value) => !value)}
      >
        Add photo
      </button>
      <div id={helpId} className="nearby__help small" hidden={!open}>
        <ol>
          <li>Stand across the street so the whole entrance fits in the picture.</li>
          <li>Hold the phone level and include the ground in front of the door.</li>
          <li>Wait until nobody is in the picture.</li>
        </ol>
        {/* Mounted only when opened, so closed entries do not each look for the service. */}
        {open &&
          (FEATURES.photoCheck ? (
            <PhotoCheck
              placeName={poi.name}
              category={poi.category}
              fallback={
                <p>
                  <strong>Uploading is not available in this demo.</strong>
                </p>
              }
            />
          ) : (
            <p>
              <strong>Uploading is not available in this demo.</strong>
            </p>
          ))}
      </div>
        </>
      )}
    </li>
  );
}

export const nearbyExtension: Extension = {
  id: 'nearby',
  label: 'Needs a photo',
  enabled: FEATURES.nearby,
  Panel: NearbyPanel,
};
