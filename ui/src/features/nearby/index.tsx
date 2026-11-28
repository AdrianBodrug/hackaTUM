import { FEATURES } from '../../config/features';
import type { Extension } from '../registry';

/** Placeholder until the feature is built. */
export const nearbyExtension: Extension = {
  id: 'nearby',
  label: 'Needs a photo',
  enabled: FEATURES.nearby,
  Panel: () => <p className="muted">Not built yet.</p>,
};
