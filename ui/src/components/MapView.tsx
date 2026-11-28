import L from 'leaflet';
import { useEffect, useRef } from 'react';
import type { LoadedPoi } from '../data/source';
import { pinLabel, pinState, pinSvg, type PinState } from '../rating';
import { Pin } from './Pin';

interface Props {
  pois: LoadedPoi[];
  selectedId: string | null;
  onSelect: (poiId: string) => void;
}

const LEGEND: PinState[] = [
  { kind: 'yes', verified: false },
  { kind: 'limited', verified: false },
  { kind: 'no', verified: false },
  { kind: 'unclear', verified: false },
];

function icon(state: PinState, selected: boolean): L.DivIcon {
  const size = selected ? 40 : 28;
  return L.divIcon({
    className: selected ? 'pin pin--selected' : 'pin',
    html: pinSvg(state, size),
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  });
}

export function MapView({ pois, selectedId, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const markers = useRef(new Map<string, { marker: L.Marker; look: string }>());
  const fitted = useRef(false);
  const select = useRef(onSelect);
  select.current = onSelect;

  useEffect(() => {
    const m = L.map(container.current!, { center: [48.15, 11.572], zoom: 15 });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(m);
    map.current = m;
    const known = markers.current;
    return () => {
      m.remove();
      map.current = null;
      known.clear();
      fitted.current = false;
    };
  }, []);

  // Keep markers in sync. A marker is only redrawn when its look changes, so keyboard focus survives.
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const known = markers.current;
    const wanted = new Set(pois.map((p) => p.poi_id));
    for (const [id, entry] of known) {
      if (!wanted.has(id)) {
        entry.marker.remove();
        known.delete(id);
      }
    }
    for (const poi of pois) {
      const state = pinState(poi);
      const selected = poi.poi_id === selectedId;
      const look = `${state.kind}|${state.verified}|${selected}|${poi.name}`;
      let entry = known.get(poi.poi_id);
      if (!entry) {
        // Created with its final kind of icon: Leaflet then keeps the same element on later icon changes.
        const marker = L.marker([poi.lat, poi.lon], { keyboard: true, icon: icon(state, selected) }).addTo(m);
        marker.on('click', () => select.current(poi.poi_id));
        // Enter or Space on a focused pin opens the place. The element is reused when the icon changes.
        marker.getElement()?.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            select.current(poi.poi_id);
          }
        });
        entry = { marker, look: '' };
        known.set(poi.poi_id, entry);
      }
      if (entry.look !== look) {
        entry.marker.setIcon(icon(state, selected));
        entry.marker.setZIndexOffset(selected ? 1000 : state.verified ? 100 : 0);
        entry.marker.getElement()?.setAttribute('aria-label', `${poi.name}, ${poi.category}: ${pinLabel(state)}`);
        entry.look = look;
      }
    }
    if (!fitted.current && pois.length > 0) {
      m.fitBounds(L.latLngBounds(pois.map((p) => [p.lat, p.lon])).pad(0.1));
      fitted.current = true;
    }
  }, [pois, selectedId]);

  // Bring the selected place into view.
  useEffect(() => {
    const m = map.current;
    const entry = selectedId ? markers.current.get(selectedId) : undefined;
    if (m && entry && !m.getBounds().pad(-0.15).contains(entry.marker.getLatLng())) {
      m.panTo(entry.marker.getLatLng());
    }
  }, [selectedId]);

  return (
    <section className="map-area" aria-label="Map of places">
      <div ref={container} className="map" />
      <div className="legend">
        <h2>Legend</h2>
        <ul>
          {LEGEND.map((state) => (
            <li key={state.kind}>
              <Pin state={state} />
              <Pin state={{ ...state, verified: true }} />
              <span>{state.kind === 'unclear' ? 'Unclear / entrance not visible' : pinLabel(state).split(',')[0]}</span>
            </li>
          ))}
          <li>
            <Pin state={{ kind: 'none', verified: false }} />
            <span>No AI rating yet</span>
          </li>
        </ul>
        <p>
          <strong>Outline</strong> = AI suggestion. <strong>Filled</strong> = human-verified.
        </p>
      </div>
    </section>
  );
}
