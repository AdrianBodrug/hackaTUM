import maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import './login.css';

const STYLE_URL = 'https://tiles.openfreemap.org/styles/liberty';
/** Marienplatz, Munich: the flight circles the old town. */
const START = { center: [11.5755, 48.1374] as [number, number], zoom: 15.7, pitch: 72, bearing: -20 };
const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

type Stage = 'idle' | 'checking' | 'welcome' | 'leaving';

/**
 * Demo sign-in screen. It accepts any email and password and sends nothing anywhere; it is here to show
 * where an organisation's own workspace would begin. Behind the card, the camera circles Munich's old
 * town; on sign-in it dives down into the flat map the app works on.
 */
export function Login({ onSignIn }: { onSignIn: (email: string) => void }) {
  const [stage, setStage] = useState<Stage>('idle');
  const [email, setEmail] = useState('');
  const [mapReady, setMapReady] = useState(false);
  const mapBox = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const timers = useRef<number[]>([]);
  const diving = useRef(false);

  useEffect(() => {
    const still = reducedMotion();
    let m: maplibregl.Map;
    try {
      m = new maplibregl.Map({ container: mapBox.current!, style: STYLE_URL, ...START, maxPitch: 80, interactive: false, attributionControl: false });
    } catch {
      return; // No WebGL: the painted background alone is shown.
    }
    map.current = m;
    const circle = () => {
      if (!diving.current) m.easeTo({ bearing: m.getBearing() + 90, duration: 90_000, easing: (t) => t });
    };
    m.once('load', () => {
      // Evening light: warm buildings under a soft sky. Cosmetic only, so a failure is ignored.
      try {
        m.setPaintProperty('building-3d', 'fill-extrusion-color', '#fffaf3');
        m.setPaintProperty('building-3d', 'fill-extrusion-opacity', 0.96);
        m.setLight({ anchor: 'map', color: '#fff0dc', intensity: 0.28, position: [1.4, 230, 35] });
        m.setSky({
          'sky-color': '#7fb4f5', 'horizon-color': '#ffe2c2', 'fog-color': '#f4dcc6',
          'sky-horizon-blend': 0.7, 'horizon-fog-blend': 0.6, 'fog-ground-blend': 0.35,
        });
      } catch {
        // keep the style's own look
      }
      setMapReady(true);
      if (!still) {
        circle();
        m.on('moveend', circle);
      }
    });
    m.on('error', () => {}); // A missing tile must not show up as an error on the sign-in screen.
    return () => {
      timers.current.forEach(window.clearTimeout);
      map.current = null;
      m.remove();
    };
  }, []);

  const later = (ms: number, run: () => void) => timers.current.push(window.setTimeout(run, ms));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (stage !== 'idle') return;
    const still = reducedMotion();
    setStage('checking');
    later(still ? 150 : 850, () => {
      setStage('welcome');
      later(still ? 250 : 750, () => {
        setStage('leaving');
        const m = map.current;
        if (m && !still) {
          diving.current = true;
          m.easeTo({ pitch: 0, bearing: 0, zoom: 12.6, duration: 1500, easing: (t) => 1 - Math.pow(1 - t, 3) });
        }
        later(still ? 200 : 1250, () => onSignIn(email.trim()));
      });
    });
  };

  const busy = stage !== 'idle';
  return (
    <div className={`login login--${stage}`}>
      <div ref={mapBox} className={`login__map${mapReady ? ' login__map--ready' : ''}`} aria-hidden="true" />
      <div className="login__wash" aria-hidden="true" />
      <main className="login__card" aria-labelledby="login-title">
        <div className="login__mark" aria-hidden="true">
          <svg viewBox="0 0 48 48" width="56" height="56">
            <circle className="login__ring" cx="24" cy="24" r="20" />
            <path className="login__tick" d="M14.5 24.8l6.4 6.4 12.6-14" />
          </svg>
        </div>
        <h1 id="login-title" className="brand">
          Ramp<span className="brand__up">Up</span>{' '}
          <span className="login__tagline">Wheelchair-entrance review</span>
        </h1>
        <p className="login__lead">
          {stage === 'welcome' || stage === 'leaving' ? 'Welcome back. Opening your map…' : "Sign in to your organisation's workspace."}
        </p>
        <form onSubmit={submit} className="login__form">
          <label>
            <span>Work email</span>
            <input
              type="email" name="email" required autoFocus autoComplete="off" placeholder="you@organisation.org"
              value={email} onChange={(e) => setEmail(e.target.value)} disabled={busy}
            />
          </label>
          <label>
            <span>Password</span>
            <input type="password" name="password" required autoComplete="off" placeholder="Any password" disabled={busy} />
          </label>
          <button type="submit" className="login__submit" disabled={busy} aria-live="polite">
            {stage === 'idle' && 'Sign in'}
            {stage === 'checking' && (<><span className="login__spinner" aria-hidden="true" /> Signing in…</>)}
            {(stage === 'welcome' || stage === 'leaving') && 'Signed in'}
          </button>
        </form>
        <p className="login__demo">
          <strong>Demo sign-in.</strong> Any email and password work. Nothing is sent or saved.
        </p>
      </main>
      <p className="login__credit">Map: OpenFreeMap, © OpenMapTiles, data © OpenStreetMap contributors</p>
    </div>
  );
}
