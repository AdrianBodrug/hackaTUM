// Bridge to the OpenStreetMap sandbox, through the local service (vision/judge_server.py, which uses
// pipeline/osm_bridge.py). The service holds the access token and only ever writes to the sandbox.

import { reviewRow } from './exportReviews';
import type { LoadedPoi } from './source';
import { SERVICE_URL } from './uploads';

export interface BridgePlace {
  poi_id: string;
  name: string | null;
  rating: 'yes' | 'limited' | 'no' | null;
  action: 'create' | 'modify' | 'skipped';
  /** A plain sentence: what happens to this place, or why it is left out. */
  detail: string;
  /** After sending: where the place is in the sandbox. */
  sandbox_url?: string;
}

export interface BridgePreview {
  target: string;
  /** The service holds a token the sandbox accepts for editing. */
  connected: boolean;
  /** Name of the sandbox account, if the token may read it. */
  account: string | null;
  changes: number;
  places: BridgePlace[];
}

export interface BridgeResult extends Omit<BridgePreview, 'account' | 'connected'> {
  changeset: number | null;
  changeset_url: string | null;
}

/** Only what a human confirmed or corrected is ever handed over. */
export function sendable(pois: LoadedPoi[]): LoadedPoi[] {
  return pois.filter((p) => (p.review.status === 'confirmed' || p.review.status === 'corrected') && p.review.rating);
}

async function call<T>(path: string, pois: LoadedPoi[]): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${SERVICE_URL}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(sendable(pois).map(reviewRow)),
    });
  } catch {
    throw new Error('The local service is not running. Start it with: python vision/judge_server.py');
  }
  const body = (await response.json().catch(() => null)) as (T & { error?: string }) | null;
  if (!response.ok || !body) throw new Error(body?.error || `The local service answered with HTTP ${response.status}.`);
  return body;
}

/** What would be sent. Reads from the sandbox and from OpenStreetMap; writes nothing. */
export const previewBridge = (pois: LoadedPoi[]) => call<BridgePreview>('/osm/preview', pois);

/** Sends the ratings to the sandbox as one changeset. */
export const sendBridge = (pois: LoadedPoi[]) => call<BridgeResult>('/osm/send', pois);
