import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { DetailPanel } from './components/DetailPanel';
import { ErrorBoundary } from './components/ErrorBoundary';
import { Filters, matches, NO_FILTER } from './components/Filters';
import { MapView } from './components/MapView';
import { PlaceList } from './components/PlaceList';
import { ReviewBar } from './components/ReviewBar';
import { StatsBar } from './components/StatsBar';
import { exportReviews } from './data/exportReviews';
import { dataSource, type Dataset, type LoadedPoi } from './data/source';
import type { Rating, Review } from './data/types';
import { profileTypeOf } from './config/profileTypes';
import { EXTENSIONS } from './features/registry';
import { confirmableRating, entranceNotVisible, isReviewable, rate, reviewQueue, UNREVIEWED } from './review';

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function App() {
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
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const [filter, setFilter] = useState(NO_FILTER);
  const [direction, setDirection] = useState<'forward' | 'back'>('forward');
  // Review mode is on while `queue` is set. The order is fixed when the mode starts.
  const [queue, setQueue] = useState<string[] | null>(null);
  const [session, setSession] = useState<{ startedAt: number | null; done: number }>({ startedAt: null, done: 0 });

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
    setError(null);
  };

  const pois = useMemo(() => dataset?.pois ?? [], [dataset]);
  // Filters decide what the map and the list show. Review mode always covers every unreviewed place.
  const visible = useMemo(
    () => pois.filter((p) => matches(p, filter)).sort((a, b) => a.name.localeCompare(b.name)),
    [pois, filter],
  );
  const selected = pois.find((p) => p.poi_id === selectedId) ?? null;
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
    if ((e.target as HTMLElement).closest('input, select, textarea, .leaflet-container')) return;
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
        <h1>Wheelmap pre-label review</h1>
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
          ) : (
            !panelView && reviewBar
          )}
          {/* The extension's panel stays mounted while a place is open, so its state survives. */}
          {dataset && extension && ExtensionPanel && (
            <div hidden={selected !== null}>
              <ErrorBoundary key={extension.id} name={extension.label}>
                <ExtensionPanel pois={pois} mock={dataset.mock} onSelect={setSelectedId} onHighlight={setHighlight} />
              </ErrorBoundary>
            </div>
          )}
          {dataset && !selected && !panelView && (
            <PlaceList pois={visible} total={pois.length} onSelect={setSelectedId} />
          )}
        </aside>
        {/* After the panel in the page, so keyboard users reach the list before 30+ map pins. */}
        <MapView
          pois={panelView ? pois : visible}
          selectedId={selectedId}
          onSelect={setSelectedId}
          highlightIds={highlightSet}
        />
      </main>
    </div>
  );
}
