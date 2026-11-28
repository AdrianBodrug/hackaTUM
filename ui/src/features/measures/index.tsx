import { FEATURES } from '../../config/features';
import type { Extension } from '../registry';

/** Placeholder until the feature is built. */
export const measuresExtension: Extension = {
  id: 'measures',
  label: 'Measures',
  enabled: FEATURES.measures,
  Panel: () => <p className="muted">Not built yet.</p>,
};
