import { useEffect, useState } from 'react';
import { MapView } from './components/MapView';
import { dataSource, type Dataset } from './data/source';

export function App() {
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    dataSource.load().then(setDataset, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const pois = dataset?.pois ?? [];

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
      <main className="main">
        <MapView pois={pois} selectedId={selectedId} onSelect={setSelectedId} />
        <aside className="side" aria-label="Place details">
          {!dataset && !error && <p role="status">Loading places…</p>}
        </aside>
      </main>
    </div>
  );
}
