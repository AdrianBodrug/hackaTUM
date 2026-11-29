import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { DetailPanel } from './components/DetailPanel';
import { ErrorBoundary } from './components/ErrorBoundary';
import { Filters, matches, NO_FILTER } from './components/Filters';
import { MapView } from './components/MapView';
import { OsmBridge } from './components/OsmBridge';
import { FEATURES } from './config/features';
import { PlaceList } from './components/PlaceList';
import { ReviewBar } from './components/ReviewBar';
import { StatsBar } from './components/StatsBar';
import { exportReviews } from './data/exportReviews';
import { dataSource, type Dataset, type LoadedPoi } from './data/source';
import type { Rating, Review } from './data/types';
import { profileTypeOf } from './config/profileTypes';
import { EXTENSIONS } from './features/registry';
import { loadOsmLayer, type OsmLayer } from './osm/data';
import { DEFAULT_OSM_FILTER, matchesOsm } from './osm/filter';
import { OsmDetail } from './osm/OsmDetail';
import { OsmPanel } from './osm/OsmPanel';
import { confirmableRating, entranceNotVisible, isReviewable, rate, reviewQueue, UNREVIEWED } from './review';

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

interface AppProps {
  /** Who is signed in on the demo sign-in screen, if that screen is used. */
  account?: string | null;
  onSignOut?: () => void;
}

export function App({ account, onSignOut }: AppProps = {}) {
  // 'review' is the core tool. Any other value is the id of an extension (src/features/registry.ts).
  const [view, setView] = useState('review');
  const extension = EXTENSIONS.find((e) => e.id === view) ?? null;
  const collection = extension?.collection ?? 'places';
  /** An extension without its own dataset shows its panel beside the map of the normal places. */
  const ExtensionPanel = extension?.Panel ?? null;
  const panelView = extension !== null && !extension.collection;
  const [datasets, setDatasets] = useState<Record<string, Dataset>>({});
  const dataset = datasets[collection] ?? null;
  const [highlight, setHighlight] = useState<string[] | null>(null);
  // An extension can ask for the next click on the map (to place an uploaded photo).
  const [mapPick, setMapPick] = useState<{ receive: (lat: number, lon: number) => void } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const [bridgeOpen, setBridgeOpen] = useState(false);
  const [filter, setFilter] = useState(NO_FILTER);
  const [direction, setDirection] = useState<'forward' | 'back'>('forward');
  // Review mode is on while `queue` is set. The order is fixed when the mode starts.
  const [queue, setQueue] = useState<string[] | null>(null);
  const [session, setSession] = useState<{ startedAt: number | null; done: number }>({ startedAt: null, done: 0 });
  // OpenStreetMap background layer: every place OSM knows, with its wheelchair tag.
  const [osmLayer, setOsmLayer] = useState<OsmLayer | null>(null);
  const [osmError, setOsmError] = useState<string | null>(null);
  const [osmFilter, setOsmFilter] = useState(DEFAULT_OSM_FILTER);
  const [selectedOsmId, setSelectedOsmId] = useState<string | null>(null);

  useEffect(() => {
    loadOsmLayer().then(setOsmLayer, (e: unknown) => setOsmError(message(e)));
  }, []);

  useEffect(() => {
    if (datasets[collection]) return;
    dataSource.load(collection).then(
      (loaded) => setDatasets((all) => ({ ...all, [collection]: loaded })),
      (e: unknown) => setError(message(e)),
    );
  }, [collection, datasets]);

  const openView = (id: string) => {
    setView(id);
    setSelectedId(null);
    setQueue(null);
    setFilter(NO_FILTER);
    setHighlight(null);
    setMapPick(null);
    setError(null);
    setSelectedOsmId(null);
  };

  const pois = useMemo(() => dataset?.pois ?? [], [dataset]);
  // Filters decide what the map and the list show. Review mode always covers every unreviewed place.
  const visible = useMemo(
    () => pois.filter((p) => matches(p, filter)).sort((a, b) => a.name.localeCompare(b.name)),
    [pois, filter],
  );
  const selected = pois.find((p) => p.poi_id === selectedId) ?? null;
  // The OSM layer belongs to the main places map, not to extension panels or other datasets.
  const osmEnabled = collection === 'places' && !panelView;
  const ourIds = useMemo(() => pois.map((p) => p.poi_id).join('|'), [pois]);
  /** OSM places that are not in our dataset (those have their own pin). */
  const osmPlaces = useMemo(() => {
    if (!osmLayer) return [];
    const ours = new Set(ourIds.split('|'));
    return osmLayer.places.filter((p) => !ours.has(p.id));
  }, [osmLayer, ourIds]);
  const osmShown = useMemo(
    () => (osmFilter.show ? osmPlaces.filter((p) => matchesOsm(p, osmFilter)) : []),
    [osmPlaces, osmFilter],
  );
  const selectedOsm = (osmEnabled && osmLayer?.places.find((p) => p.id === selectedOsmId)) || null;
  const selectPoi = useCallback((id: string | null) => {
    setSelectedOsmId(null);
    setSelectedId(id);
  }, []);
  const selectOsm = useCallback((id: string) => {
    setSelectedId(null);
    setSelectedOsmId(id);
  }, []);

  const highlightSet = useMemo(() => (panelView && highlight ? new Set(highlight) : null), [panelView, highlight]);

  const saveReview = useCallback(async (poi: LoadedPoi, review: Review, spoken: string) => {
    try {
      const saved = await dataSource.saveReview(poi.poi_id, review, collection);
      setDatasets((all) => {
        const d = all[collection];
        if (!d) return all;
        return { ...all, [collection]: { ...d, pois: d.pois.map((p) => (p.poi_id === poi.poi_id ? { ...p, review: saved } : p)) } };
      });
      setAnnouncement(`${poi.name}: ${spoken}`);
      setError(null);
      return true;
    } catch (e) {
      setError(message(e));
      return false;
    }
  }, [collection]);

  const todo = useMemo(() => reviewQueue(pois), [pois]);

  /** Review mode: go to the next unreviewed place after the current one, or back by one. */
  const step = (direction: 1 | -1, justReviewed?: string) => {
    if (!queue) return;
    setDirection(direction === 1 ? 'forward' : 'back');
    const at = selectedId ? queue.indexOf(selectedId) : -1;
    if (direction === -1) {
      if (at > 0) setSelectedId(queue[at - 1]);
      return;
    }
    const open = new Set(todo.map((p) => p.poi_id));
    if (justReviewed) open.delete(justReviewed);
    for (let i = 1; i <= queue.length; i++) {
      const id = queue[(at + i + queue.length) % queue.length];
      if (open.has(id) && id !== selectedId) {
        setSelectedId(id);
        return;
      }
    }
    if (justReviewed) setSelectedId(null); // nothing left
  };

  const startReview = () => {
    setQueue(todo.map((p) => p.poi_id));
    setSession((s) => ({ ...s, startedAt: s.startedAt ?? Date.now() }));
    setSelectedOsmId(null);
    setSelectedId(todo[0]?.poi_id ?? null);
  };
  const exitReview = () => setQueue(null);

  const review = async (poi: LoadedPoi, next: Review, spoken: string) => {
    if (!isReviewable(poi)) return;
    const wasOpen = poi.review.status === 'unreviewed';
    if (!(await saveReview(poi, next, spoken)) || !queue) return;
    if (wasOpen) setSession((s) => ({ ...s, done: s.done + 1 }));
    step(1, poi.poi_id);
  };
  const onRate = (poi: LoadedPoi, rating: Rating) => {
    const next = rate(poi, rating);
    return review(poi, next, `${next.status} as ${rating}.`);
  };
  const onNotVisible = (poi: LoadedPoi) => review(poi, entranceNotVisible(), `marked as ${profileTypeOf(poi).notVisibleLabel.toLowerCase()}.`);
  const onUndo = async (poi: LoadedPoi) => {
    if (poi.review.status === 'unreviewed') return;
    if ((await saveReview(poi, UNREVIEWED, 'review removed.')) && queue) {
      setSession((s) => ({ ...s, done: Math.max(0, s.done - 1) }));
    }
  };

  // Single-key shortcuts, only while review mode is on.
  const onKey = useRef<(e: KeyboardEvent) => void>(() => {});
  onKey.current = (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if ((e.target as HTMLElement).closest('input, select, textarea, dialog, .leaflet-container')) return;
    const key = e.key.toLowerCase();
    const ratings: Record<string, Rating> = { '1': 'yes', '2': 'limited', '3': 'no' };
    const confirmable = selected && confirmableRating(selected);
    if (key === 'escape') exitReview();
    else if (key === 'n' || key === 'arrowright') step(1);
    else if (key === 'p' || key === 'arrowleft') step(-1);
    else if (!selected) return;
    else if (key === 'c' && confirmable) void onRate(selected, confirmable);
    else if (ratings[key]) void onRate(selected, ratings[key]);
    else if (key === 'x') void onNotVisible(selected);
    else if (key === 'u') void onUndo(selected);
    else return;
    e.preventDefault();
  };
  const reviewing = queue !== null;
  useEffect(() => {
    if (!reviewing) return;
    const handler = (e: KeyboardEvent) => onKey.current(e);
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [reviewing]);

  const reviewBar = reviewing && (
    <ReviewBar
      left={todo.length}
      total={queue?.length ?? 0}
      done={session.done}
      startedAt={session.startedAt ?? Date.now()}
      finished={todo.length === 0}
      onSkip={() => step(1)}
      onBack={() => step(-1)}
      onExit={exitReview}
    />
  );

  return (
    <div className="app">
      <header className="topbar">
        <h1 className="brand">Ramp<span className="brand__up">Up</span></h1>
        {dataset?.area && <span className="tag">{dataset.area}</span>}
        {dataset?.mock && <span className="tag tag--warn">Mock data: AI answers and photos are invented</span>}
        {extension?.notice && <span className="tag tag--notice">{extension.notice}</span>}
        {dataset && !reviewing && !panelView && (
          <button type="button" className="btn btn--primary" onClick={startReview} disabled={todo.length === 0}>
            Start review ({todo.length} to do)
          </button>
        )}
        {dataset && (
          <button
            type="button"
            className="btn"
            onClick={() => setAnnouncement(`Exported ${exportReviews(pois)} reviews as a JSON file.`)}
          >
            Export reviews as JSON
          </button>
        )}
        {dataset && FEATURES.osmBridge && (
          <button type="button" className="btn" onClick={() => setBridgeOpen(true)}>
            Send to OpenStreetMap
          </button>
        )}
        {bridgeOpen && <OsmBridge pois={pois} mock={dataset?.mock ?? false} onClose={() => setBridgeOpen(false)} />}
        {account && onSignOut && (
          <span className="account">
            {account}
            <button type="button" className="btn btn--small" onClick={onSignOut}>
              Sign out
            </button>
          </span>
        )}
      </header>
      {EXTENSIONS.length > 0 && (
        <nav className="views" aria-label="Views">
          {[{ id: 'review', label: 'Review' }, ...EXTENSIONS].map((v) => (
            <button key={v.id} type="button" aria-current={view === v.id ? 'page' : undefined} onClick={() => openView(v.id)}>
              {v.label}
            </button>
          ))}
        </nav>
      )}
      {dataset && (
        <div className="subbar">
          <StatsBar pois={pois} />
          {!panelView && (
            <Filters
              filter={filter}
              shown={visible.length}
              total={pois.length}
              onChange={setFilter}
              notVisibleLabel={pois[0] ? profileTypeOf(pois[0]).notVisibleLabel : undefined}
            />
          )}
        </div>
      )}
      {error && (
        <p className="banner" role="alert">
          {error}
        </p>
      )}
      <p className="visually-hidden" role="status">
        {announcement}
      </p>
      <main className="main">
        <aside className="side" aria-label="Places and details">
          {!dataset && !error && <p role="status">Loading places…</p>}
          {selected ? (
            <DetailPanel
              poi={selected}
              mock={dataset?.mock ?? false}
              onRate={(rating) => void onRate(selected, rating)}
              onNotVisible={() => void onNotVisible(selected)}
              onUndo={() => void onUndo(selected)}
              showKeys={reviewing}
              direction={reviewing ? direction : undefined}
              onClose={() => setSelectedId(null)}
            >
              {reviewBar}
            </DetailPanel>
          ) : selectedOsm ? (
            <OsmDetail place={selectedOsm} onClose={() => setSelectedOsmId(null)} />
          ) : (
            !panelView && reviewBar
          )}
          {/* The extension's panel stays mounted while a place is open, so its state survives. */}
          {dataset && extension && ExtensionPanel && (
            <div hidden={selected !== null}>
              <ErrorBoundary key={extension.id} name={extension.label}>
                <ExtensionPanel
                  pois={pois}
                  mock={dataset.mock}
                  onSelect={setSelectedId}
                  onHighlight={setHighlight}
                  onReload={() => {
                    // Replace the data in place: the panel stays mounted and keeps its state.
                    dataSource.load(collection).then(
                      (loaded) => setDatasets((all) => ({ ...all, [collection]: loaded })),
                      (e: unknown) => setError(message(e)),
                    );
                  }}
                  onPickLocation={(receive) => setMapPick(receive ? { receive } : null)}
                />
              </ErrorBoundary>
            </div>
          )}
          {dataset && !selected && !selectedOsm && osmEnabled && !reviewing && (
            <OsmPanel
              layer={osmLayer}
              error={osmError}
              places={osmPlaces}
              shown={osmShown}
              filter={osmFilter}
              onChange={setOsmFilter}
              onSelect={selectOsm}
            />
          )}
          {dataset && !selected && !selectedOsm && !panelView && (
            <PlaceList pois={visible} total={pois.length} onSelect={selectPoi} />
          )}
        </aside>
        {/* After the panel in the page, so keyboard users reach the list before 30+ map pins. */}
        <MapView
          pois={panelView ? pois : visible}
          selectedId={selectedId}
          onSelect={selectPoi}
          highlightIds={highlightSet}
          onPick={mapPick?.receive}
          osmPlaces={osmEnabled ? osmShown : undefined}
          selectedOsmId={osmEnabled ? selectedOsmId : null}
          onSelectOsm={selectOsm}
          osmFadeRated={osmFilter.fadeRated}
        />
      </main>
    </div>
  );
}
