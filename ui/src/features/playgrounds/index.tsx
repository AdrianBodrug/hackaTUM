import { FEATURES } from '../../config/features';
import type { Extension } from '../registry';
import './config';
import './playgrounds.css';
import { PreviewPanel } from './PreviewPanel';

/** Second checklist type: the normal review tool on sample playgrounds (mock/playgrounds.json). */
export const playgroundsExtension: Extension = {
  id: 'playgrounds',
  label: 'Playgrounds',
  enabled: FEATURES.playgrounds,
  notice: 'Preview, sample data',
  collection: 'playgrounds',
  Panel: PreviewPanel,
};
