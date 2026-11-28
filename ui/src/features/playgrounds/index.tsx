import { FEATURES } from '../../config/features';
import type { Extension } from '../registry';

/** Placeholder until the feature is built. The data already loads from mock/playgrounds.json. */
export const playgroundsExtension: Extension = {
  id: 'playgrounds',
  label: 'Playgrounds',
  enabled: FEATURES.playgrounds,
  notice: 'Preview, sample data',
  collection: 'playgrounds',
};
