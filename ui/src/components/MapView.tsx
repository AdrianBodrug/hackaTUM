import L from 'leaflet';
import type { StyleSpecification } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import '@maplibre/maplibre-gl-leaflet';
import { useEffect, useMemo, useRef } from 'react';
import type { LoadedPoi } from '../data/source';
import { profileTypeOf } from '../config/profileTypes';
import { pinLabel, pinState, pinSvg, type PinState } from '../rating';
import { Pin } from './Pin';

interface Props {
  pois: LoadedPoi[];
  selectedId: string | null;
  onSelect: (poiId: string) => void;
  /** Pins to emphasise; the rest are dimmed. null or undefined = all pins look normal. */
  highlightIds?: Set<string> | null;
}

const LEGEND: PinState[] = [
  { kind: 'yes', verified: false },
  { kind: 'limited', verified: false },
  { kind: 'no', verified: false },
  { kind: 'unclear', verified: false },
];

// Basemap: OpenFreeMap vector tiles drawn with MapLibre. Sharp on every screen and at every zoom,
// built from OpenStreetMap data, no API key and no account. If the style cannot be loaded (offline,
// no WebGL) the map falls back to standard OSM image tiles. VITE_MAP_STYLE picks another style
// (liberty, bright, positron or a full style URL); VITE_TILE_URL forces image tiles.
const STYLE = import.meta.env.VITE_MAP_STYLE ?? 'liberty';
const STYLE_URL = STYLE.startsWith('http') ? STYLE : `https://tiles.openfreemap.org/styles/${STYLE}`;
const RASTER_URL = import.meta.env.VITE_TILE_URL ?? 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const OSM_CREDIT = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const VECTOR_CREDIT = `<a href="https://openfreemap.org">OpenFreeMap</a> &copy; <a href="https://www.openmaptiles.org/">OpenMapTiles</a> ${OSM_CREDIT}`;

/** The style without 3D buildings: a flat, quiet map. Its shop and amenity icons stay. */
async function loadStyle(): Promise<StyleSpecification> {
  const response = await fetch(STYLE_URL);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const style = (await response.json()) as StyleSpecification;
  return { ...style, layers: style.layers.filter((layer) => layer.id !== 'building-3d') };
}

const PIN_SIZE = 30;
/** The side panel floats over the left of the map on wide screens. Keep pins out from under it. */
const panelInset = () => (window.matchMedia('(min-width: 801px)').matches ? 444 : 0);
const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function icon(state: PinState, selected: boolean, emphasis: '' | 'hl' | 'dim' = ''): L.DivIcon {
  // Same size for every pin. The selected one is scaled in CSS, so it grows from its centre.
  const size = PIN_SIZE;
  return L.divIcon({
    className: `pin${selected ? ' pin--selected' : ''}${emphasis ? ` pin--${emphasis}` : ''}`,
    html: pinSvg(state, size),
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  });
}

export function MapView({ pois: allPois, selectedId, onSelect, highlightIds }: Props) {
  // A dataset may hold places without a position (the door-photo control set). They get no pin.
  const pois = useMemo(() => allPois.filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lon)), [allPois]);
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const markers = useRef(new Map<string, { marker: L.Marker; look: string }>());
  const fitted = useRef(false);
  const subject = pois[0] ? profileTypeOf(pois[0]).subject : 'entrance';
  const select = useRef(onSelect);
  select.current = onSelect;

  useEffect(() => {
    const m = L.map(container.current!, { center: [48.15, 11.572], zoom: 15, zoomControl: false });
    L.control.zoom({ position: 'topright' }).addTo(m);
    const imageTiles = () => {
      if (map.current === m) L.tileLayer(RASTER_URL, { maxZoom: 19, attribution: OSM_CREDIT }).addTo(m);
    };
    map.current = m;
    if (import.meta.env.VITE_TILE_URL) imageTiles();
    else {
      loadStyle().then((style) => {
        if (map.current !== m) return;
        L.maplibreGL({ style, attributionControl: false }).addTo(m);
        m.attributionControl.addAttribution(VECTOR_CREDIT);
      }, imageTiles);
    }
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
      const emphasis = !highlightIds ? '' : highlightIds.has(poi.poi_id) ? 'hl' : 'dim';
      const look = `${state.kind}|${state.verified}|${selected}|${poi.name}|${emphasis}`;
      let entry = known.get(poi.poi_id);
      if (!entry) {
        // Created with its final kind of icon: Leaflet then keeps the same element on later icon changes.
        const marker = L.marker([poi.lat, poi.lon], { keyboard: true, icon: icon(state, selected, emphasis) }).addTo(m);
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
        entry.marker.setIcon(icon(state, selected, emphasis));
        entry.marker.setZIndexOffset(selected ? 1000 : emphasis === 'hl' ? 500 : state.verified ? 100 : 0);
        entry.marker.getElement()?.setAttribute('aria-label', `${poi.name}, ${poi.category}: ${pinLabel(state, profileTypeOf(poi).subject)}`);
        entry.look = look;
      }
    }
    if (!fitted.current && pois.length > 0) {
      m.fitBounds(L.latLngBounds(pois.map((p) => [p.lat, p.lon])), {
        paddingTopLeft: [panelInset() + 32, 32],
        paddingBottomRight: [32, 32],
        animate: false,
      });
      fitted.current = true;
    }
  }, [pois, selectedId, highlightIds]);

  // Bring the selected place into view.
  useEffect(() => {
    const m = map.current;
    const entry = selectedId ? markers.current.get(selectedId) : undefined;
    if (!m || !entry) return;
    const inset = panelInset();
    const at = m.latLngToContainerPoint(entry.marker.getLatLng());
    const size = m.getSize();
    const inView = at.x > inset + 48 && at.x < size.x - 48 && at.y > 48 && at.y < size.y - 48;
    if (!inView) {
      // Centre the pin in the part of the map the panel does not cover.
      m.panTo(m.containerPointToLatLng(at.subtract([inset / 2, 0])), { animate: !reducedMotion() });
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
              <span>{state.kind === 'unclear' ? `Needs a photo of the ${subject}` : pinLabel(state).split(',')[0]}</span>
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
