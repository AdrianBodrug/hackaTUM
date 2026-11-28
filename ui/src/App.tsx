import { useCallback, useEffect, useMemo, useState } from 'react';
import { DetailPanel } from './components/DetailPanel';
import { MapView } from './components/MapView';
import { PlaceList } from './components/PlaceList';
import { dataSource, type Dataset, type LoadedPoi } from './data/source';
import type { Rating, Review } from './data/types';
import { entranceNotVisible, rate, UNREVIEWED } from './review';

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function App() {
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState('');

  useEffect(() => {
    dataSource.load().then(setDataset, (e: unknown) => setError(message(e)));
  }, []);

  const pois = useMemo(() => dataset?.pois ?? [], [dataset]);
  const visible = useMemo(() => [...pois].sort((a, b) => a.name.localeCompare(b.name)), [pois]);
  const selected = pois.find((p) => p.poi_id === selectedId) ?? null;

  const saveReview = useCallback(async (poi: LoadedPoi, review: Review, spoken: string) => {
    try {
      const saved = await dataSource.saveReview(poi.poi_id, review);
      setDataset((d) => d && { ...d, pois: d.pois.map((p) => (p.poi_id === poi.poi_id ? { ...p, review: saved } : p)) });
      setAnnouncement(`${poi.name}: ${spoken}`);
      setError(null);
      return true;
    } catch (e) {
      setError(message(e));
      return false;
    }
  }, []);

  const onRate = (poi: LoadedPoi, rating: Rating) => {
    const review = rate(poi, rating);
    return saveReview(poi, review, `${review.status} as ${rating}.`);
  };
  const onNotVisible = (poi: LoadedPoi) => saveReview(poi, entranceNotVisible(), 'marked as entrance not visible.');
  const onUndo = (poi: LoadedPoi) => saveReview(poi, UNREVIEWED, 'review removed.');

  return (
    <div className="app">
      <header className="topbar">
        <h1>Wheelmap pre-label review</h1>
        {dataset?.area && <span className="tag">{dataset.area}</span>}
        {dataset?.mock && <span className="tag tag--warn">Mock data: AI answers and photos are invented</span>}
      </header>
      {error && (
        <p className="banner" role="alert">
          {error}
        </p>
      )}
      <p className="visually-hidden" role="status">
        {announcement}
      </p>
      <main className="main">
        <MapView pois={visible} selectedId={selectedId} onSelect={setSelectedId} />
        <aside className="side" aria-label="Places and details">
          {!dataset && !error && <p role="status">Loading places…</p>}
          {selected ? (
            <DetailPanel
              poi={selected}
              mock={dataset?.mock ?? false}
              onRate={(rating) => void onRate(selected, rating)}
              onNotVisible={() => void onNotVisible(selected)}
              onUndo={() => void onUndo(selected)}
              onClose={() => setSelectedId(null)}
            />
          ) : (
            dataset && <PlaceList pois={visible} total={pois.length} onSelect={setSelectedId} />
          )}
        </aside>
      </main>
    </div>
  );
}
