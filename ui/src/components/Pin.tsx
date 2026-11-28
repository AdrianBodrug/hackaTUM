import { pinLabel, pinSvg, type PinState } from '../rating';

/** The same symbol as on the map, for use in text. `label` adds the meaning as visible text. */
export function Pin({
  state,
  size = 20,
  label = false,
  subject,
}: {
  state: PinState;
  size?: number;
  label?: boolean;
  subject?: string;
}) {
  const text = pinLabel(state, subject);
  return (
    <span className="pin-inline">
      <span dangerouslySetInnerHTML={{ __html: pinSvg(state, size) }} />
      {label ? <span>{text}</span> : <span className="visually-hidden">{text}</span>}
    </span>
  );
}
