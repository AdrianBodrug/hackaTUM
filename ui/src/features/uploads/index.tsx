import { FEATURES } from '../../config/features';
import { registerCollectionUrl } from '../../data/collections';
import { UPLOADS_URL } from '../../data/uploads';
import type { Extension } from '../registry';
import { UploadPanel } from './UploadPanel';
import './uploads.css';

// Uploaded places live with the local photo service, not next to results.json. If the service is
// not running the view opens empty and explains how to start it.
registerCollectionUrl('uploads', UPLOADS_URL, true);

/** An organisation adds its own photos as new places to review. */
export const uploadsExtension: Extension = {
  id: 'uploads',
  label: 'Uploads',
  enabled: FEATURES.uploads,
  collection: 'uploads',
  Panel: UploadPanel,
};
