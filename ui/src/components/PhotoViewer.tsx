import { useCallback, useEffect, useRef, useState } from 'react';

// The photo in the detail panel. Click it to make the panel wider (and the photo bigger); click again
// to go back. The + and − buttons zoom inside the frame; while zoomed, drag the photo to move it.
// "Wider" is remembered, so a reviewer who likes big photos keeps them from place to place.

const ZOOMS = [1, 1.5, 2, 3];
const WIDE_KEY = 'wheelmap-photo-wide';
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

export function PhotoViewer({ src, alt }: { src: string; alt: string }) {
  const [wide, setWide] = useState(() => localStorage.getItem(WIDE_KEY) === '1');
  const [level, setLevel] = useState(0);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const img = useRef<HTMLImageElement>(null);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const zoom = ZOOMS[level];

  useEffect(() => {
    setLevel(0);
    setPan({ x: 0, y: 0 });
  }, [src]);

  const toggleWide = () => {
    setWide((w) => {
      localStorage.setItem(WIDE_KEY, w ? '0' : '1');
      return !w;
    });
  };

  /** Keep the photo inside its frame. */
  const bound = useCallback((x: number, y: number, z: number) => {
    const el = img.current;
    if (!el || z <= 1) return { x: 0, y: 0 };
    const maxX = ((z - 1) * el.offsetWidth) / 2;
    const maxY = ((z - 1) * el.offsetHeight) / 2;
    return { x: clamp(x, -maxX, maxX), y: clamp(y, -maxY, maxY) };
  }, []);

  const setZoomLevel = (next: number) => {
    const l = clamp(next, 0, ZOOMS.length - 1);
    const k = ZOOMS[l] / zoom;
    setLevel(l);
    setPan((p) => bound(p.x * k, p.y * k, ZOOMS[l]));
  };

  return (
    <div className={`photo-frame${wide ? ' photo-frame--wide' : ''}${zoom > 1 ? ' is-zoomed' : ''}`}>
      <img
        ref={img}
        src={src}
        alt={alt}
        draggable={false}
        style={zoom > 1 ? { transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` } : undefined}
        onPointerDown={(e) => {
          if (zoom <= 1) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY, moved: false };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) return;
          const dx = e.clientX - d.x;
          const dy = e.clientY - d.y;
          d.x = e.clientX;
          d.y = e.clientY;
          if (dx || dy) d.moved = true;
          setPan((p) => bound(p.x + dx, p.y + dy, zoom));
        }}
        onPointerUp={() => {
          drag.current = null;
        }}
        onClick={() => {
          // A click (not the end of a drag) on an unzoomed photo makes it bigger or smaller.
          if (zoom === 1) toggleWide();
        }}
      />
      <div className="photo-tools">
        <button type="button" onClick={toggleWide} aria-pressed={wide} title={wide ? 'Smaller photo' : 'Bigger photo'}>
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
            {wide ? (
              <path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
            ) : (
              <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
            )}
          </svg>
          <span className="visually-hidden">{wide ? 'Smaller photo' : 'Bigger photo'}</span>
        </button>
        <button type="button" onClick={() => setZoomLevel(level - 1)} disabled={level === 0} title="Zoom out">
          <span aria-hidden="true">−</span>
          <span className="visually-hidden">Zoom out</span>
        </button>
        <output aria-live="polite">{Math.round(zoom * 100)}%</output>
        <button type="button" onClick={() => setZoomLevel(level + 1)} disabled={level === ZOOMS.length - 1} title="Zoom in">
          <span aria-hidden="true">+</span>
          <span className="visually-hidden">Zoom in</span>
        </button>
      </div>
    </div>
  );
}
