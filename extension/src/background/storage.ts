import { REQUEST_TIMEOUT } from '../api/recommendations';
import type { Job } from '../collection/types';

const SESSION_KEY = 'recomendai.collection.v1';
const profileKey = (name: string) => 'recomendai.profile.v1.' + name;
export const RECOMMENDATION_STALE_AFTER = REQUEST_TIMEOUT + 5000;

// Serializes events within one worker instance. The job itself lives in session
// storage, so worker suspension does not discard the accepted-page checkpoint.
let queue: Promise<unknown> = Promise.resolve();
export function serial<T>(fn: () => Promise<T>): Promise<T> {
  const next = queue.then(fn, fn);
  queue = next.catch(() => undefined);
  return next;
}

export async function readActiveJob(): Promise<Job | null> {
  const job = (await chrome.storage.session.get(SESSION_KEY))[SESSION_KEY] as Job | undefined;
  return job ?? null;
}

export async function saveActiveJob(job: Job) {
  await chrome.storage.session.set({ [SESSION_KEY]: job });
}

export async function removeActiveJob() {
  await chrome.storage.session.remove(SESSION_KEY);
}

export function markStaleRecommendation(job: Job): boolean {
  if (job.api?.requestId && Date.now() - job.api.startedAt > RECOMMENDATION_STALE_AFTER) {
    job.api = { ...job.api, requestId: null, error: 'API_TIMEOUT' };
    return true;
  }
  return false;
}

export async function readSavedProfile(profile: unknown): Promise<Job | null> {
  if (typeof profile !== 'string' || !/^[a-z0-9_]{1,40}$/.test(profile)) return null;
  const key = profileKey(profile);
  const job = (await chrome.storage.local.get(key))[key] as Job | undefined;
  if (job) markStaleRecommendation(job);
  return job ?? null;
}

export async function resolveProfileJob(profile: unknown, active: Job | null): Promise<Job | null> {
  if (profile === undefined) return active;
  if (active?.username === profile && active.status !== 'error') return active;
  return await readSavedProfile(profile) ?? (active?.username === profile ? active : null);
}

export async function saveProfile(job: Job) {
  await chrome.storage.local.set({ [profileKey(job.username)]: { ...job, tabId: -1 } });
}

export async function saveRecommendation(job: Job, active: Job | null) {
  if (job.collectedAt) await saveProfile(job);
  if (active?.id === job.id) await saveActiveJob(job);
}

export async function removeSavedProfile(name: string) {
  await chrome.storage.local.remove(profileKey(name));
}
