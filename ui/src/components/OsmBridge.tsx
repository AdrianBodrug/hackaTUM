import { useEffect, useRef, useState } from 'react';
import { previewBridge, sendable, sendBridge, type BridgePlace, type BridgePreview, type BridgeResult } from '../data/osmBridge';
import type { LoadedPoi } from '../data/source';
import { Pin } from './Pin';
import './osmBridge.css';

type State =
  | { step: 'loading' }
  | { step: 'failed'; message: string }
  | { step: 'preview'; preview: BridgePreview }
  | { step: 'sending'; preview: BridgePreview }
  | { step: 'sent'; result: BridgeResult };

function Places({ places, sent }: { places: BridgePlace[]; sent: boolean }) {
  return (
    <ul className="bridge__places">
      {places.map((place) => (
        <li key={place.poi_id}>
          <span className="bridge__place">
            <strong>{place.name || place.poi_id}</strong>
            {place.rating && place.action !== 'skipped' ? <Pin state={{ kind: place.rating, verified: true }} label /> : null}
          </span>
          <span className="muted small">
            {sent && place.sandbox_url ? (
              <a href={place.sandbox_url} target="_blank" rel="noreferrer">
                Open in the sandbox<span className="visually-hidden"> (opens in a new tab)</span>
              </a>
            ) : (
              place.detail
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}

/**
 * The step from "a human confirmed it" to OpenStreetMap, on OSM's test server (the sandbox).
 * It first shows exactly what would be sent; nothing leaves before the reviewer presses Send.
 */
export function OsmBridge({ pois, mock, onClose }: { pois: LoadedPoi[]; mock: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [state, setState] = useState<State>({ step: 'loading' });
  const count = sendable(pois).length;

  useEffect(() => {
    dialog.current?.showModal();
    let alive = true;
    if (count === 0) return;
    previewBridge(pois).then(
      (preview) => alive && setState({ step: 'preview', preview }),
      (e: unknown) => alive && setState({ step: 'failed', message: e instanceof Error ? e.message : String(e) }),
    );
    return () => {
      alive = false;
    };
    // The reviews as they were when the dialog opened.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const send = async (preview: BridgePreview) => {
    setState({ step: 'sending', preview });
    try {
      setState({ step: 'sent', result: await sendBridge(pois) });
    } catch (e) {
      setState({ step: 'failed', message: e instanceof Error ? e.message : String(e) });
    }
  };

  const preview = state.step === 'preview' || state.step === 'sending' ? state.preview : null;
  const going = preview?.places.filter((p) => p.action !== 'skipped') ?? [];
  const left = preview?.places.filter((p) => p.action === 'skipped') ?? [];

  return (
    <dialog ref={dialog} className="bridge" aria-labelledby="bridge-title" onClose={onClose}>
      <h2 id="bridge-title">Send to OpenStreetMap</h2>
      <p className="bridge__target">
        <strong>Test server.</strong> This goes to OpenStreetMap's sandbox, a separate copy for trying things out. The real
        map is not changed.
      </p>

      <div aria-live="polite">
        {count === 0 && <p>No place has a rating confirmed or corrected by a human yet. Review some places first.</p>}
        {count > 0 && state.step === 'loading' && <p className="muted">Checking {count} reviewed place{count === 1 ? '' : 's'} against the sandbox…</p>}
        {state.step === 'failed' && <p className="bridge__error" role="alert">{state.message}</p>}

        {preview && (
          <>
            <h3>
              {going.length} rating{going.length === 1 ? '' : 's'} would be sent
            </h3>
            {going.length > 0 && <Places places={going} sent={false} />}
            {left.length > 0 && (
              <details>
                <summary>
                  {left.length} place{left.length === 1 ? ' is' : 's are'} left out
                </summary>
                <Places places={left} sent={false} />
              </details>
            )}
            <p className="small muted">
              Only ratings a human confirmed or corrected are sent, as the tag <code>wheelchair</code>. AI drafts never are.
              A rating the sandbox already has is not replaced.
            </p>
            {mock ? (
              <p className="bridge__setup small">
                <strong>This is the mock dataset.</strong> Its reviews are invented, so they are shown here but not sent.
              </p>
            ) : preview.connected ? (
              <p className="small">
                Connected to the sandbox{preview.account ? <> as <strong>{preview.account}</strong></> : null}. Ready to send.
              </p>
            ) : (
              <p className="bridge__setup small">
                <strong>Not connected yet.</strong> Sending needs a sandbox account and an access token on this computer.
                The five setup steps are at the top of <code>pipeline/osm_bridge.py</code>.
              </p>
            )}
          </>
        )}

        {state.step === 'sent' && (
          <>
            <h3>
              {state.result.changes > 0
                ? `Sent: ${state.result.changes} rating${state.result.changes === 1 ? '' : 's'} in changeset ${state.result.changeset}`
                : 'Nothing to send: the sandbox already has these ratings'}
            </h3>
            {state.result.changeset_url && (
              <p>
                <a href={state.result.changeset_url} target="_blank" rel="noreferrer">
                  Open the changeset in the sandbox<span className="visually-hidden"> (opens in a new tab)</span>
                </a>
              </p>
            )}
            <Places places={state.result.places.filter((p) => p.action !== 'skipped')} sent />
          </>
        )}
      </div>

      <div className="bridge__buttons">
        {preview && (
          <button
            type="button"
            className="btn btn--primary"
            disabled={state.step === 'sending' || going.length === 0 || !preview.connected || mock}
            onClick={() => void send(preview)}
          >
            {state.step === 'sending' ? 'Sending…' : `Send ${going.length} rating${going.length === 1 ? '' : 's'} to the sandbox`}
          </button>
        )}
        <button type="button" className="btn" onClick={() => dialog.current?.close()}>
          {state.step === 'sent' ? 'Done' : 'Cancel'}
        </button>
      </div>
    </dialog>
  );
}
