// Uploads by an organisation: photos become new places in the "uploads" collection, kept by the local
// photo service (vision/judge_server.py). See docs/data-contract.md, "Uploads".

import { readAccount } from './account';
import type { Rating } from './types';

export const SERVICE_URL = (import.meta.env.VITE_JUDGE_URL ?? 'http://localhost:8787').replace(/\/+$/, '');
export const UPLOADS_URL = `${SERVICE_URL}/uploads.json`;

export interface PhotoFacts {
  lat: number | null;
  lon: number | null;
  captured_at: string | null;
}

export interface UploadFields {
  lat: number;
  lon: number;
  name: string;
  category: string;
  rating: Rating | null;
  /** Let the AI draft a rating right away. Takes a few seconds per photo (longer with the local model). */
  judge: boolean;
}

async function post(path: string, body?: Blob): Promise<Response> {
  try {
    return await fetch(`${SERVICE_URL}${path}`, {
      method: 'POST',
      headers: body ? { 'Content-Type': body.type || 'application/octet-stream' } : undefined,
      body,
    });
  } catch {
    throw new Error('The photo service could not be reached. Is it still running on this computer?');
  }
}

async function answer<T>(response: Response): Promise<T> {
  const body = (await response.json().catch(() => null)) as (T & { error?: string }) | null;
  if (!response.ok || !body) throw new Error(body?.error || `The photo service answered with HTTP ${response.status}.`);
  return body;
}

/** Position and date stored inside the photo (phones usually add them), or nulls. Nothing is saved. */
export async function inspectPhoto(photo: File): Promise<PhotoFacts> {
  return answer<PhotoFacts>(await post('/uploads/inspect', photo));
}

/** Saves one photo as a place. Returns the place's id. */
export async function uploadPhoto(photo: File, fields: UploadFields): Promise<string> {
  const query = new URLSearchParams({ lat: String(fields.lat), lon: String(fields.lon), name: fields.name, category: fields.category });
  if (fields.rating) query.set('rating', fields.rating);
  if (fields.judge) query.set('judge', '1');
  const uploader = readAccount(); // who is signed in on the demo sign-in screen, shown as the photo's credit
  if (uploader) query.set('uploader', uploader);
  return (await answer<{ poi_id: string }>(await post(`/uploads?${query}`, photo))).poi_id;
}

/** Lets the AI draft a rating for a place that was uploaded without one. */
export async function judgeUpload(poiId: string): Promise<void> {
  await answer<{ poi_id: string }>(await post(`/uploads/judge?${new URLSearchParams({ poi_id: poiId })}`));
}
