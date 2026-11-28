import L from 'leaflet';
import type { StyleSpecification } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import '@maplibre/maplibre-gl-leaflet';
import { MarkerClusterGroup } from 'leaflet.markercluster';
import { useEffect, useMemo, useRef } from 'react';
import type { LoadedPoi } from '../data/source';
import type { OsmPlace } from '../osm/data';
import { OSM_COLOR, OSM_RATING_LABEL, ratingOf, type OsmRatingKey } from '../osm/filter';
import { OsmDot } from '../osm/OsmPanel';
import { clusterIcon, type RatedMarker } from '../osm/cluster';
import { profileTypeOf } from '../config/profileTypes';
import { pinLabel, pinState, pinSvg, type PinState } from '../rating';
import { Pin } from './Pin';

interface Props {
  pois: LoadedPoi[];
  selectedId: string | null;
  onSelect: (poiId: string) => void;
  /** Pins to emphasise; the rest are dimmed. null or undefined = all pins look normal. */
  highlightIds?: Set<string> | null;
  /** Background layer from OpenStreetMap, already filtered. Drawn as small dots under the pins. */
  osmPlaces?: OsmPlace[];
  selectedOsmId?: string | null;
  onSelectOsm?: (id: string) => void;
  /** Draw OSM places that already have a wheelchair tag faintly. */
  osmFadeRated?: boolean;
  /** While set, a click on the map reports its position (used to place an uploaded photo). */
  onPick?: (lat: number, lon: number) => void;
}

const OSM_LEGEND: OsmRatingKey[] = ['yes', 'limited', 'no', 'none'];
const osmRadius = (zoom: number) => (zoom >= 17 ? 7 : zoom >= 15 ? 5 : 3.5);
function osmStyle(rating: OsmRatingKey, zoom: number, fadeRated = false): L.CircleMarkerOptions {
  const none = rating === 'none';
  const faded = fadeRated && !none;
  return {
    radius: osmRadius(zoom),
    color: none ? OSM_COLOR.none : '#ffffff',
    weight: none ? 1.5 : 1,
    opacity: faded ? 0.25 : 1,
    fillColor: none ? '#ffffff' : OSM_COLOR[rating],
    fillOpacity: none ? 0.9 : faded ? 0.2 : 0.85,
  };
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
/** From this many places on, nearby pins merge into numbered badges until the map is zoomed in. */
const CLUSTER_FROM = 400;
type PlaceMarker = L.Marker & { draft?: boolean };

/** Badge for a group of our own places: how many, and how many of them have an AI draft to review. */
function pinClusterIcon(cluster: { getChildCount(): number; getAllChildMarkers(): unknown[] }): L.DivIcon {
  const drafts = (cluster.getAllChildMarkers() as PlaceMarker[]).filter((marker) => marker.draft).length;
  return L.divIcon({
    className: 'pin-cluster',
    // The badge is as wide as its numbers: the icon itself has no size and the badge is centred on it.
    html: `<span class="pin-cluster__badge"><span>${cluster.getChildCount()}</span>${drafts ? `<span class="pin-cluster__drafts">${drafts}</span>` : ''}</span>`,
    iconSize: [0, 0],
  });
}
/** The side panel floats over the left of the map on wide screens. Keep pins out from under it. */
const panelInset = () => {
  if (!window.matchMedia('(min-width: 801px)').matches) return 0;
  const side = document.querySelector('.side');
  return side ? side.getBoundingClientRect().right + 12 : 444;
};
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

export function MapView({ pois: allPois, selectedId, onSelect, highlightIds, osmPlaces, selectedOsmId, onSelectOsm, osmFadeRated = false, onPick }: Props) {
  // A dataset may hold places without a position (the door-photo control set). They get no pin.
  const pois = useMemo(() => allPois.filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lon)), [allPois]);
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const markers = useRef(new Map<string, { marker: PlaceMarker; look: string; label: string }>());
  // Large datasets: our pins live in a cluster group, which also keeps pins outside the view off the page.
  const pinGroup = useRef<MarkerClusterGroup<PlaceMarker> | null>(null);
  const clustered = useRef(false);
  const fitted = useRef(false);
  const select = useRef(onSelect);
  select.current = onSelect;
  const selectOsm = useRef(onSelectOsm);
  selectOsm.current = onSelectOsm;
  // OSM layer: one canvas for thousands of dots. Markers are made once and then only added or removed.
  const osm = useRef<{ renderer: L.Canvas; group: MarkerClusterGroup<RatedMarker>; ring: L.CircleMarker } | null>(null);
  const osmMarkers = useRef(new Map<string, { marker: RatedMarker; rating: OsmRatingKey }>());
  const osmOnMap = useRef(new Set<string>());

  useEffect(() => {
    const m = L.map(container.current!, { center: [48.15, 11.572], zoom: 15, maxZoom: 19, zoomControl: false });
    L.control.zoom({ position: 'topright' }).addTo(m);
    // Above the basemap, below the pins of our own places.
    m.createPane('osm').style.zIndex = '450';
    const renderer = L.canvas({ pane: 'osm', padding: 0.3, tolerance: 3 });
    osm.current = {
      renderer,
      // Zoomed out, nearby dots merge into numbered bubbles (like Wheelmap). From zoom 17 every place is its own dot.
      group: new MarkerClusterGroup<RatedMarker>({
        clusterPane: 'osm',
        iconCreateFunction: clusterIcon,
        maxClusterRadius: (zoom) => (zoom >= 16 ? 45 : 70),
        disableClusteringAtZoom: 17,
        showCoverageOnHover: false,
        spiderfyOnMaxZoom: false,
        chunkedLoading: true,
        animate: !reducedMotion(),
      }),
      ring: L.circleMarker([0, 0], { radius: 11, color: '#0b57d0', weight: 3, fill: false, interactive: false }),
    };
    // The plugin ships Leaflet 2 types; at runtime it is a normal layer for Leaflet 1.9.
    m.addLayer(osm.current.group as unknown as L.Layer);
    pinGroup.current = new MarkerClusterGroup<PlaceMarker>({
      iconCreateFunction: pinClusterIcon,
      maxClusterRadius: (zoom) => (zoom >= 16 ? 36 : 60),
      disableClusteringAtZoom: 17,
      showCoverageOnHover: false,
      spiderfyOnMaxZoom: false,
      chunkedLoading: true,
      animate: !reducedMotion(),
    });
    m.addLayer(pinGroup.current as unknown as L.Layer);
    // Zoomed far out, the bubbles cover most of the map: CSS makes them more see-through there.
    const markDistance = () => {
      const zoom = m.getZoom();
      m.getContainer().classList.toggle('map--far', zoom <= 13);
      m.getContainer().classList.toggle('map--mid', zoom > 13 && zoom <= 15);
    };
    markDistance();
    m.on('zoomend', () => {
      const zoom = m.getZoom();
      for (const id of osmOnMap.current) osmMarkers.current.get(id)?.marker.setRadius(osmRadius(zoom));
      markDistance();
    });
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
    const knownOsm = osmMarkers.current;
    const onMap = osmOnMap.current;
    return () => {
      m.remove();
      map.current = null;
      osm.current = null;
      pinGroup.current = null;
      clustered.current = false;
      known.clear();
      knownOsm.clear();
      onMap.clear();
      fitted.current = false;
    };
  }, []);

  // Keep markers in sync. A marker is only redrawn when its look changes, so keyboard focus survives.
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const known = markers.current;
    const group = pinGroup.current;
    // Few places: every pin is on the map, as always. Many: nearby pins merge until zoomed in.
    const cluster = !!group && pois.length > CLUSTER_FROM;
    if (cluster !== clustered.current) {
      for (const entry of known.values()) entry.marker.remove();
      group?.clearLayers();
      known.clear();
      clustered.current = cluster;
    }
    const wanted = new Set(pois.map((p) => p.poi_id));
    const gone: PlaceMarker[] = [];
    for (const [id, entry] of known) {
      if (!wanted.has(id)) {
        gone.push(entry.marker);
        known.delete(id);
      }
    }
    if (cluster) {
      if (gone.length) group!.removeLayers(gone);
    } else gone.forEach((marker) => marker.remove());
    const added: PlaceMarker[] = [];
    const changed: PlaceMarker[] = [];
    for (const poi of pois) {
      const state = pinState(poi);
      const selected = poi.poi_id === selectedId;
      const emphasis = !highlightIds ? '' : highlightIds.has(poi.poi_id) ? 'hl' : 'dim';
      const look = `${state.kind}|${state.verified}|${selected}|${poi.name}|${emphasis}`;
      let entry = known.get(poi.poi_id);
      if (!entry) {
        // Created with its final kind of icon: Leaflet then keeps the same element on later icon changes.
        const marker: PlaceMarker = L.marker([poi.lat, poi.lon], { keyboard: true, icon: icon(state, selected, emphasis) });
        const made = { marker, look: '', label: '' };
        marker.on('click', () => select.current(poi.poi_id));
        // Each time the pin comes onto the map it gets a fresh element: name it, and let Enter or Space open the place.
        marker.on('add', () => {
          const el = marker.getElement();
          if (!el) return;
          el.setAttribute('aria-label', made.label);
          el.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              select.current(poi.poi_id);
            }
          });
        });
        entry = made;
        known.set(poi.poi_id, entry);
        added.push(marker);
      }
      if (entry.look !== look) {
        const draft = !state.verified && state.kind !== 'none' && state.kind !== 'unclear';
        if (entry.look && entry.marker.draft !== draft) changed.push(entry.marker);
        entry.marker.draft = draft;
        entry.label = `${poi.name}, ${poi.category}: ${pinLabel(state, profileTypeOf(poi).subject)}`;
        entry.marker.setIcon(icon(state, selected, emphasis));
        entry.marker.setZIndexOffset(selected ? 1000 : emphasis === 'hl' ? 500 : state.verified ? 100 : 0);
        entry.marker.getElement()?.setAttribute('aria-label', entry.label);
        entry.look = look;
      }
    }
    if (cluster) {
      if (added.length) group!.addLayers(added);
      if (changed.length) group!.refreshClusters(changed);
    } else added.forEach((marker) => marker.addTo(m));
    if (!fitted.current && pois.length > 0) {
      m.fitBounds(L.latLngBounds(pois.map((p) => [p.lat, p.lon])), {
        paddingTopLeft: [panelInset() + 32, 32],
        paddingBottomRight: [32, 32],
        animate: false,
      });
      fitted.current = true;
    }
  }, [pois, selectedId, highlightIds]);

  // Keep the OSM dots in sync with the filter.
  useEffect(() => {
    const m = map.current;
    const layer = osm.current;
    if (!m || !layer) return;
    const wanted = new Set((osmPlaces ?? []).map((p) => p.id));
    const onMap = osmOnMap.current;
    // Bulk add and remove: one by one is far too slow for a cluster group with thousands of dots.
    const gone: RatedMarker[] = [];
    for (const id of onMap) {
      if (!wanted.has(id)) {
        gone.push(osmMarkers.current.get(id)!.marker);
        onMap.delete(id);
      }
    }
    if (gone.length) layer.group.removeLayers(gone);
    const added: RatedMarker[] = [];
    const zoom = m.getZoom();
    for (const place of osmPlaces ?? []) {
      if (onMap.has(place.id)) continue;
      let entry = osmMarkers.current.get(place.id);
      if (!entry) {
        const rating = ratingOf(place);
        const marker = Object.assign(
          L.circleMarker([place.lat, place.lon], { renderer: layer.renderer, ...osmStyle(rating, zoom, fade.current) }),
          { rating },
        );
        marker.on('click', () => selectOsm.current?.(place.id));
        marker.on('mouseover', () => {
          if (!marker.getTooltip()) {
            marker.bindTooltip(`${place.name ?? 'Unnamed'} · ${OSM_RATING_LABEL[rating]}`, { direction: 'top', offset: [0, -6] });
          }
          marker.openTooltip();
        });
        entry = { marker, rating };
        osmMarkers.current.set(place.id, entry);
      } else {
        entry.marker.setRadius(osmRadius(zoom));
      }
      added.push(entry.marker);
      onMap.add(place.id);
    }
    if (added.length) layer.group.addLayers(added);
  }, [osmPlaces]);

  // Fade or restore the rated dots. Markers made later pick up the current setting from `fade`.
  const fade = useRef(osmFadeRated);
  useEffect(() => {
    // The bubbles follow through CSS: a bubble of rated places fades like its dots do.
    map.current?.getContainer().classList.toggle('map--fade-rated', osmFadeRated);
    if (fade.current === osmFadeRated) return;
    fade.current = osmFadeRated;
    const zoom = map.current?.getZoom() ?? 15;
    for (const { marker, rating } of osmMarkers.current.values()) {
      if (rating !== 'none') marker.setStyle(osmStyle(rating, zoom, osmFadeRated));
    }
  }, [osmFadeRated]);

  // Ring around the selected OSM place, and bring it into view.
  useEffect(() => {
    const m = map.current;
    const layer = osm.current;
    if (!m || !layer) return;
    const marker = selectedOsmId ? osmMarkers.current.get(selectedOsmId)?.marker : undefined;
    const place = marker?.getLatLng();
    if (!marker || !place) {
      layer.ring.remove();
      return;
    }
    layer.ring.setLatLng(place).addTo(m);
    // Hidden inside a bubble: zoom in until it is its own dot.
    if (layer.group.hasLayer(marker) && !m.hasLayer(marker)) {
      layer.group.zoomToShowLayer(marker);
      return;
    }
    const inset = panelInset();
    const at = m.latLngToContainerPoint(place);
    const size = m.getSize();
    if (!(at.x > inset + 48 && at.x < size.x - 48 && at.y > 48 && at.y < size.y - 48)) {
      const target = m.getZoom() < 16 ? 16 : m.getZoom();
      m.setView(place, target, { animate: !reducedMotion() });
      m.panBy([-inset / 2, 0], { animate: false });
    }
  }, [selectedOsmId, osmPlaces]);

  // While a position is being picked, the next click on the map (not on a pin) reports where it was.
  useEffect(() => {
    const m = map.current;
    if (!m || !onPick) return;
    const report = (e: L.LeafletMouseEvent) => onPick(e.latlng.lat, e.latlng.lng);
    m.on('click', report);
    m.getContainer().classList.add('map--picking');
    return () => {
      m.off('click', report);
      m.getContainer().classList.remove('map--picking');
    };
  }, [onPick]);

  // Bring the selected place into view.
  useEffect(() => {
    const m = map.current;
    const entry = selectedId ? markers.current.get(selectedId) : undefined;
    if (!m || !entry) return;
    const clear = () => {
      const inset = panelInset();
      const at = m.latLngToContainerPoint(entry.marker.getLatLng());
      const size = m.getSize();
      const inView = at.x > inset + 48 && at.x < size.x - 48 && at.y > 48 && at.y < size.y - 48;
      if (!inView) {
        // Centre the pin in the part of the map the panel does not cover.
        m.panTo(m.containerPointToLatLng(at.subtract([inset / 2, 0])), { animate: !reducedMotion() });
      }
    };
    const group = pinGroup.current;
    // Hidden inside a badge or outside the view: zoom and pan until it is its own pin.
    if (clustered.current && group && group.hasLayer(entry.marker) && !m.hasLayer(entry.marker)) {
      group.zoomToShowLayer(entry.marker, clear);
    } else clear();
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
              <span>{state.kind === 'unclear' ? 'Needs a photo: street photo not enough' : pinLabel(state).split(',')[0]}</span>
            </li>
          ))}
          <li>
            <Pin state={{ kind: 'none', verified: false }} />
            <span>Needs a photo: none found yet</span>
          </li>
        </ul>
        <p>
          <strong>Outline</strong> = AI suggestion. <strong>Filled</strong> = human-verified.
        </p>
        {pois.length > CLUSTER_FROM && (
          <p>
            <strong>Dark badge</strong> = several of these places; zoom in to see them. <strong>Green number</strong> = how many have an AI draft.
          </p>
        )}
        {osmPlaces && (
          <>
            <h2 className="legend-sub">Small dots: OpenStreetMap tag</h2>
            <ul className="legend-osm">
              {OSM_LEGEND.map((r) => (
                <li key={r}>
                  <OsmDot rating={r} />
                  <span>{OSM_RATING_LABEL[r]}</span>
                </li>
              ))}
            </ul>
            <p>
              <strong>Numbered bubble</strong> = several places. Colour = most common rating, ring = the mix.
            </p>
          </>
        )}
      </div>
    </section>
  );
}
