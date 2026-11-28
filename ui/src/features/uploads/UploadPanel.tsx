import { useEffect, useId, useRef, useState } from 'react';
import { findJudgeService, type JudgeService } from '../../data/judge';
import type { Rating } from '../../data/types';
import { inspectPhoto, judgeUpload, uploadPhoto } from '../../data/uploads';
import type { ExtensionPanelProps } from '../registry';
import { matchRows, parseTable } from './table';

interface Item {
  id: number;
  file: File;
  preview: string;
  lat: number | null;
  lon: number | null;
  /** Where the position came from, shown to the user. */
  from: 'photo' | 'map' | 'device' | 'table' | null;
  name: string;
  category: string;
  rating: Rating | null;
  state: 'ready' | 'saving' | 'saved' | 'failed';
  message: string;
}

const FROM_TEXT = { photo: 'from the photo', map: 'picked on the map', device: 'your location', table: 'from the table' };
let nextId = 1;

/**
 * An organisation adds its own photos as new places: several photos at once, positions from the
 * photos' GPS data, a click on the map, or a table (CSV) with one row per photo.
 */
export function UploadPanel({ pois, onReload, onPickLocation }: ExtensionPanelProps) {
  const [service, setService] = useState<JudgeService | null | undefined>(undefined);
  const [items, setItems] = useState<Item[]>([]);
  const [tableNote, setTableNote] = useState('');
  const [judgeNow, setJudgeNow] = useState(true);
  const [picking, setPicking] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const photosId = useId();
  const tableId = useId();
  const itemsRef = useRef(items);
  itemsRef.current = items;

  useEffect(() => {
    let alive = true;
    void findJudgeService().then((found) => alive && setService(found));
    return () => {
      alive = false;
      itemsRef.current.forEach((item) => URL.revokeObjectURL(item.preview));
    };
  }, []);
  // Stop waiting for a map click when the panel goes away (and only then: the parent hands over a new
  // function on every render, so this must not depend on it).
  const pickRef = useRef(onPickLocation);
  pickRef.current = onPickLocation;
  useEffect(() => () => pickRef.current(null), []);

  const patch = (id: number, change: Partial<Item>) =>
    setItems((all) => all.map((item) => (item.id === id ? { ...item, ...change } : item)));

  const addPhotos = async (files: FileList | null) => {
    if (!files?.length) return;
    const added: Item[] = [...files].map((file) => ({
      id: nextId++, file, preview: URL.createObjectURL(file), lat: null, lon: null, from: null,
      name: '', category: '', rating: null, state: 'ready', message: '',
    }));
    setItems((all) => [...all, ...added]);
    setStatus(`${added.length} photo${added.length === 1 ? '' : 's'} added. Reading their positions…`);
    let withPosition = 0;
    for (const item of added) {
      try {
        const facts = await inspectPhoto(item.file);
        if (facts.lat !== null && facts.lon !== null) {
          withPosition++;
          patch(item.id, { lat: facts.lat, lon: facts.lon, from: 'photo' });
        }
      } catch (e) {
        patch(item.id, { state: 'failed', message: e instanceof Error ? e.message : String(e) });
      }
    }
    setStatus(`${withPosition} of ${added.length} photos carry a position. Set the others on the map.`);
  };

  const addTable = async (file: File | undefined) => {
    if (!file) return;
    const table = parseTable(await file.text());
    if (table.problems.length) return setTableNote(table.problems.join(' '));
    const match = matchRows(table.rows, itemsRef.current.map((item) => item.file.name));
    setItems((all) =>
      all.map((item) => {
        const row = match.matched.get(item.file.name);
        if (!row) return item;
        const position = row.lat !== null && row.lon !== null ? { lat: row.lat, lon: row.lon, from: 'table' as const } : {};
        return { ...item, ...position, name: row.name || item.name, category: row.category || item.category, rating: row.rating ?? item.rating };
      }),
    );
    const bad = table.rows.filter((row) => row.problems.length);
    setTableNote(
      [
        `${match.matched.size} of ${table.rows.length} rows matched a photo.`,
        match.rowsWithoutPhoto.length ? `No photo chosen for: ${match.rowsWithoutPhoto.map((r) => r.filename).slice(0, 5).join(', ')}.` : '',
        match.photosWithoutRow.length ? `No row for: ${match.photosWithoutRow.slice(0, 5).join(', ')}.` : '',
        bad.length ? `Check line ${bad.map((r) => `${r.line} (${r.problems.join(', ')})`).slice(0, 3).join('; ')}.` : '',
      ].filter(Boolean).join(' '),
    );
  };

  const pickOnMap = (id: number) => {
    setPicking(id);
    setStatus('Click the place on the map where this photo was taken.');
    onPickLocation((lat, lon) => {
      patch(id, { lat, lon, from: 'map' });
      setPicking(null);
      onPickLocation(null);
      setStatus('Position set.');
    });
  };

  const useDevice = (id: number) => {
    if (!('geolocation' in navigator)) return setStatus('This browser cannot share a location. Pick the place on the map.');
    setStatus('Asking the browser for your location…');
    navigator.geolocation.getCurrentPosition(
      (position) => {
        patch(id, { lat: position.coords.latitude, lon: position.coords.longitude, from: 'device' });
        setStatus('Position set to your location.');
      },
      () => setStatus('Your location could not be found. Pick the place on the map.'),
      { timeout: 10000 },
    );
  };

  const remove = (id: number) =>
    setItems((all) => all.filter((item) => (item.id === id ? (URL.revokeObjectURL(item.preview), false) : true)));

  const ready = items.filter((item) => item.state !== 'saved' && item.lat !== null && item.lon !== null);
  const waiting = items.filter((item) => item.state !== 'saved' && (item.lat === null || item.lon === null));

  const save = async () => {
    setBusy(true);
    let saved = 0;
    for (const [n, item] of ready.entries()) {
      setStatus(`Saving photo ${n + 1} of ${ready.length}${judgeNow ? ' and asking the AI' : ''}…`);
      patch(item.id, { state: 'saving', message: '' });
      try {
        await uploadPhoto(item.file, { lat: item.lat!, lon: item.lon!, name: item.name.trim(), category: item.category.trim(), rating: item.rating, judge: judgeNow });
        patch(item.id, { state: 'saved' });
        saved++;
      } catch (e) {
        patch(item.id, { state: 'failed', message: e instanceof Error ? e.message : String(e) });
      }
    }
    setItems((all) => all.filter((item) => (item.state === 'saved' ? (URL.revokeObjectURL(item.preview), false) : true)));
    setBusy(false);
    setStatus(`${saved} place${saved === 1 ? '' : 's'} added to the map.${saved < ready.length ? ' Some photos failed, see below.' : ''}`);
    onReload();
  };

  const undrafted = pois.filter((p) => !p.ai && p.candidates.length > 0);
  const draftAll = async () => {
    setBusy(true);
    let done = 0;
    for (const [n, place] of undrafted.entries()) {
      setStatus(`The AI is looking at place ${n + 1} of ${undrafted.length}…`);
      try {
        await judgeUpload(place.poi_id);
        done++;
      } catch (e) {
        setStatus(e instanceof Error ? e.message : String(e));
        break;
      }
    }
    setBusy(false);
    if (done) setStatus(`${done} AI draft${done === 1 ? '' : 's'} added.`);
    onReload();
  };

  if (service === undefined) return <p className="muted small">Looking for the photo service…</p>;
  if (service === null) {
    return (
      <section className="uploads">
        <h2>Add your own photos</h2>
        <p className="small">
          Uploading needs the photo service on this computer. Start it with <code>python vision/judge_server.py</code>{' '}
          and open this view again.
        </p>
      </section>
    );
  }

  return (
    <section className="uploads" aria-labelledby="uploads-heading">
      <h2 id="uploads-heading">Add your own photos</h2>
      <p className="small">
        Each photo becomes a place on this map. Its position is read from the photo if the camera stored one;
        otherwise you set it. Photos stay on this computer
        {service.backend === 'anthropic' ? '; for an AI draft a photo is sent to the AI service.' : '.'}
      </p>

      <div className="uploads__choose">
        <label htmlFor={photosId} className="btn btn--primary btn--small uploads__pick">
          Choose photos
        </label>
        <input id={photosId} className="visually-hidden" type="file" multiple accept="image/jpeg,image/png,image/webp"
          onChange={(e) => { void addPhotos(e.target.files); e.target.value = ''; }} />
        <label htmlFor={tableId} className="btn btn--small uploads__pick" aria-disabled={items.length === 0}>
          Add details from a table (CSV)
        </label>
        <input id={tableId} className="visually-hidden" type="file" accept=".csv,text/csv,text/plain" disabled={items.length === 0}
          onChange={(e) => { void addTable(e.target.files?.[0]); e.target.value = ''; }} />
      </div>
      <p className="muted small">
        Table columns: <code>filename</code>, <code>lat</code>, <code>lon</code>, <code>name</code>, <code>category</code>,{' '}
        <code>rating</code> (yes, limited or no). One row per photo; only <code>filename</code> is required. Choose the
        photos first.
      </p>
      {tableNote && <p className="uploads__note small">{tableNote}</p>}
      <p className="uploads__status small" aria-live="polite">{status}</p>

      {items.length > 0 && (
        <ul className="uploads__items">
          {items.map((item) => (
            <li key={item.id} className="uploads__item">
              <img src={item.preview} alt="" />
              <div className="uploads__fields">
                <p className="uploads__file small">
                  <strong>{item.file.name}</strong>
                  <button type="button" className="uploads__remove" onClick={() => remove(item.id)} disabled={busy}>
                    Remove<span className="visually-hidden"> {item.file.name}</span>
                  </button>
                </p>
                <p className="small">
                  {item.lat !== null && item.lon !== null ? (
                    <>Position: {item.lat.toFixed(5)}, {item.lon.toFixed(5)} ({FROM_TEXT[item.from ?? 'photo']})</>
                  ) : (
                    <strong>{picking === item.id ? 'Waiting for your click on the map…' : 'No position yet.'}</strong>
                  )}
                </p>
                <p className="uploads__row">
                  <button type="button" className="btn btn--small" onClick={() => pickOnMap(item.id)} disabled={busy}>
                    Pick on map
                  </button>
                  <button type="button" className="btn btn--small" onClick={() => useDevice(item.id)} disabled={busy}>
                    Use my location
                  </button>
                </p>
                <label className="small">
                  Name
                  <input type="text" value={item.name} placeholder="e.g. Bäckerei Müller" onChange={(e) => patch(item.id, { name: e.target.value })} />
                </label>
                <label className="small">
                  Kind of place
                  <input type="text" value={item.category} placeholder="e.g. bakery" onChange={(e) => patch(item.id, { category: e.target.value })} />
                </label>
                <label className="small">
                  Rating you already know
                  <select value={item.rating ?? ''} onChange={(e) => patch(item.id, { rating: (e.target.value || null) as Rating | null })}>
                    <option value="">None</option>
                    <option value="yes">Accessible</option>
                    <option value="limited">Partly accessible</option>
                    <option value="no">Not accessible</option>
                  </select>
                </label>
                {item.state === 'failed' && <p className="uploads__error small" role="alert">{item.message}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}

      {items.length > 0 && (
        <div className="uploads__save">
          <label className="small uploads__check">
            <input type="checkbox" checked={judgeNow} onChange={(e) => setJudgeNow(e.target.checked)} />
            Let the AI draft a rating for each photo now
          </label>
          <button type="button" className="btn btn--primary" onClick={() => void save()} disabled={busy || ready.length === 0}>
            Add {ready.length} place{ready.length === 1 ? '' : 's'} to the map
          </button>
          {waiting.length > 0 && (
            <p className="small muted">{waiting.length} photo{waiting.length === 1 ? ' has' : 's have'} no position yet and will be left out.</p>
          )}
        </div>
      )}

      {undrafted.length > 0 && items.length === 0 && (
        <p className="uploads__row">
          <button type="button" className="btn btn--small" onClick={() => void draftAll()} disabled={busy}>
            Let the AI draft {undrafted.length} place{undrafted.length === 1 ? '' : 's'} without a rating
          </button>
        </p>
      )}
    </section>
  );
}
