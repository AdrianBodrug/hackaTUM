// The one place where extensions plug into the app: one import and one array entry each.
// An extension lives in its own folder under src/features/ and is switched in src/config/features.ts.
// With every flag off this list is empty and the app is the plain review tool.

import type { ComponentType } from 'react';
import type { LoadedPoi } from '../data/source';
import { doorPhotosExtension } from './doorphotos';
import { measuresExtension } from './measures';
import { nearbyExtension } from './nearby';
import { playgroundsExtension } from './playgrounds';
import { uploadsExtension } from './uploads';

export interface ExtensionPanelProps {
  /** Every place of the current dataset, with the latest reviews. Not filtered. */
  pois: LoadedPoi[];
  /** true = the data is invented. */
  mock: boolean;
  /** Opens the normal detail panel for a place (or closes it with null). */
  onSelect: (poiId: string | null) => void;
  /** Pins to emphasise on the map; all others are dimmed. null = no emphasis. */
  onHighlight: (poiIds: string[] | null) => void;
  /** Loads the current dataset again, after the extension changed it (for example an upload). */
  onReload: () => void;
  /**
   * Ask for a position on the map: the next click on the map is passed to `receive`.
   * Pass null to stop waiting.
   */
  onPickLocation: (receive: ((lat: number, lon: number) => void) | null) => void;
}

export interface Extension {
  id: string;
  /** Text on the view switcher. */
  label: string;
  enabled: boolean;
  /** Shown as a tag in the header while this view is open, e.g. "Preview, sample data". */
  notice?: string;
  /**
   * A second dataset in the results.json format, stored next to it as `<collection>.json`.
   * With a collection the view is the normal review tool (list, detail, review mode) on that data.
   * Without one, the view shows `Panel` beside the map of the normal places.
   */
  collection?: string;
  /** Side panel content. Optional for a collection view, where it sits above the list. */
  Panel?: ComponentType<ExtensionPanelProps>;
}

export const EXTENSIONS: Extension[] = [
  measuresExtension,
  nearbyExtension,
  doorPhotosExtension,
  uploadsExtension,
  playgroundsExtension,
].filter(
  (extension) => extension.enabled,
);
