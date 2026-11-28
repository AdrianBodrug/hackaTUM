// How a place is shown: which rating, and whether a human has verified it.
// Shape and symbol carry the rating, so colour is never the only signal:
//   yes = circle + check, limited = triangle + "!", no = square + cross, unclear = diamond + "?"
// AI suggestion = white shape with a coloured outline. Human-verified = filled shape.

import type { LoadedPoi } from './data/source';
import type { AiRating } from './data/types';

export type PinKind = AiRating | 'none';

export interface PinState {
  kind: PinKind;
  verified: boolean;
  /** Only for kind 'none': there is a street photo, but the AI has not looked at it yet. */
  unchecked?: boolean;
}

export const KIND_LABEL: Record<PinKind, string> = {
  yes: 'Accessible',
  limited: 'Partly accessible',
  no: 'Not accessible',
  unclear: 'Unclear',
  none: 'No photo yet',
};

/** The same kinds as the rating filter names them: both grey kinds are a request for a photo. */
export const FILTER_LABEL: Record<PinKind, string> = {
  ...KIND_LABEL,
  unclear: 'Needs a photo: street photo not enough',
  none: 'Needs a photo: none found yet',
};

const COLOR: Record<PinKind, string> = {
  yes: '#1a7f37',
  limited: '#b35900',
  no: '#c62828',
  unclear: '#4f5964',
  none: '#6e7781',
};

export function pinState(poi: LoadedPoi): PinState {
  const { status, rating } = poi.review;
  if ((status === 'confirmed' || status === 'corrected') && rating) return { kind: rating, verified: true };
  if (status === 'entrance_not_visible') return { kind: 'unclear', verified: true };
  if (poi.ai) return { kind: poi.ai.rating, verified: false };
  return { kind: 'none', verified: false, unchecked: poi.candidates.length > 0 };
}

/** `subject` is what the photo should show: "entrance" for places, "playground" for playgrounds. */
export function pinLabel(state: PinState, subject = 'entrance'): string {
  // No AI answer: almost always because there is no street photo of the place at all.
  if (state.kind === 'none') {
    return state.unchecked ? 'Photo not checked by the AI yet' : `No photo yet: needs a photo of the ${subject}`;
  }
  if (state.verified && state.kind === 'unclear') return `${subject[0].toUpperCase()}${subject.slice(1)} not visible, checked by a human`;
  // The AI abstaining is not a rating: it means the photo does not show enough.
  if (state.kind === 'unclear') return `AI could not judge this photo: needs a photo of the ${subject}`;
  return `${KIND_LABEL[state.kind]}, ${state.verified ? 'human-verified' : 'AI suggestion'}`;
}

/** SVG markup for a pin. Used for map markers, the legend and badges. */
export function pinSvg({ kind, verified }: PinState, size = 28): string {
  const color = COLOR[kind];
  const fill = verified ? color : '#ffffff';
  const ink = verified ? '#ffffff' : color;
  const outline = `fill="${fill}" stroke="${color}" stroke-width="3" stroke-linejoin="round"`;
  const stroke = `fill="none" stroke="${ink}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"`;
  const body: Record<PinKind, string> = {
    yes: `<circle cx="12" cy="12" r="9.5" ${outline}/><path d="M7.5 12.4l3.1 3.1 5.9-6.6" ${stroke}/>`,
    limited: `<path d="M12 2.5 22.5 21h-21Z" ${outline}/><path d="M12 9.5v5.2" ${stroke}/><circle cx="12" cy="17.7" r="1.4" fill="${ink}"/>`,
    no: `<rect x="2.5" y="2.5" width="19" height="19" rx="2.5" ${outline}/><path d="M8 8l8 8M16 8l-8 8" ${stroke}/>`,
    unclear: `<path d="M12 1.5 22.5 12 12 22.5 1.5 12Z" ${outline}/><text x="12" y="16.6" text-anchor="middle" font-family="Arial, sans-serif" font-size="12.5" font-weight="700" fill="${ink}">?</text>`,
    none: `<circle cx="12" cy="12" r="7.5" fill="#ffffff" stroke="${color}" stroke-width="2.5"/><circle cx="12" cy="12" r="2.2" fill="${color}"/>`,
  };
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true" focusable="false">${body[kind]}</svg>`;
}
