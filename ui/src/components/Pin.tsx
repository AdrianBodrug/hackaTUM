import { pinLabel, pinSvg, type PinState } from '../rating';

/** The same symbol as on the map, for use in text. `label` adds the meaning as visible text. */
export function Pin({ state, size = 20, label = false }: { state: PinState; size?: number; label?: boolean }) {
  return (
    <span className="pin-inline">
      <span dangerouslySetInnerHTML={{ __html: pinSvg(state, size) }} />
      {label ? <span>{pinLabel(state)}</span> : <span className="visually-hidden">{pinLabel(state)}</span>}
    </span>
  );
}
