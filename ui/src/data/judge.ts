// Door photo check: send one photo to the local judge service (vision/judge_server.py) and get an
// AI answer in the contract's `ai` format. The service holds the API key; the browser never does.

import type { AiAssessment } from './types';

export interface JudgeService {
  /** "anthropic" = the photo is sent to the Claude API. "ollama" = it stays on this computer. */
  backend: string;
  model: string;
}

export interface JudgeResult {
  ai: AiAssessment;
  /** A hint for the photographer ("Too far away. Stand 3 to 5 m from the door."), or null. */
  feedback: string | null;
  quality_issues: string[];
  seconds: number;
}

const base = (import.meta.env.VITE_JUDGE_URL ?? 'http://localhost:8787').replace(/\/+$/, '');

/** The running service, or null if there is none (the UI then falls back to plain instructions). */
export async function findJudgeService(): Promise<JudgeService | null> {
  try {
    const response = await fetch(`${base}/health`, { signal: AbortSignal.timeout(2500) });
    if (!response.ok) return null;
    const info = (await response.json()) as Partial<JudgeService> & { ok?: boolean };
    return info.ok && info.backend && info.model ? { backend: info.backend, model: info.model } : null;
  } catch {
    return null;
  }
}

export async function judgePhoto(photo: File, placeName: string, category: string): Promise<JudgeResult> {
  const query = new URLSearchParams({ name: placeName, type: category });
  let response: Response;
  try {
    response = await fetch(`${base}/judge?${query}`, {
      method: 'POST',
      headers: { 'Content-Type': photo.type || 'application/octet-stream' },
      body: photo,
    });
  } catch {
    throw new Error('The photo check could not be reached. Is it still running on this computer?');
  }
  const body = (await response.json().catch(() => null)) as (JudgeResult & { error?: string }) | null;
  if (!response.ok || !body || !body.ai) {
    throw new Error(body?.error || `The photo check failed (HTTP ${response.status}).`);
  }
  return body;
}
