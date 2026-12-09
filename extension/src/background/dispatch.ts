import { apiGet } from '../api/metadata';
import { options, recommend } from '../api/recommendations';
import { filmPath, profileFromUrl } from '../collection/paths';
import { summary } from '../collection/state';
import { CollectionError, type Job } from '../collection/types';
import { handleCollector, handlePanelCollection, loadActiveCollection } from './collection';
import { getMovieDetails } from './metadata-cache';
import {
  readSavedProfile, RECOMMENDATION_STALE_AFTER, resolveProfileJob, saveActiveJob,
  saveProfile, saveRecommendation, serial,
} from './storage';

export const DASHBOARD_URL = chrome.runtime.getURL('dashboard.html');

function trustedPanel(sender: chrome.runtime.MessageSender) {
  return sender.id === chrome.runtime.id &&
    sender.url?.split('?')[0] === DASHBOARD_URL;
}

function trustedCollector(sender: chrome.runtime.MessageSender, job: Job) {
  try {
    return sender.id === chrome.runtime.id && sender.frameId === 0 &&
      sender.tab?.id === job.tabId && !!sender.url &&
      filmPath(sender.url, job.username, true) === job.path;
  } catch { return false; }
}

async function handleDiaryMessage(msg: Record<string, unknown>, sender: chrome.runtime.MessageSender, active: Job | null) {
  const profile = sender.url && profileFromUrl(sender.url);
  if (sender.id !== chrome.runtime.id || sender.frameId !== 0 || !profile || msg.profile !== profile) {
    throw new CollectionError('UNTRUSTED_SENDER');
  }
  const cached = await readSavedProfile(profile);
  if (!cached?.collectedAt || cached.status !== 'ready' || cached.lastWatched) return null;
  if (msg.type === 'DIARY_CONTEXT') return { jobId: cached.id };
  if (msg.jobId !== cached.id) return null;

  const entry = msg.entry as Job['lastWatched'];
  if (!entry || typeof entry.title !== 'string' || !entry.title.trim() || entry.title.length > 512 ||
      (entry.year !== null && (!Number.isInteger(entry.year) || entry.year < 1000 || entry.year > 9999))) return null;
  const lastWatched = { title: entry.title.trim(), year: entry.year };
  await saveProfile({ ...cached, lastWatched });
  if (active?.id === cached.id) await saveActiveJob({ ...active, lastWatched });
  return null;
}

async function handleCollectionMessage(message: unknown, sender: chrome.runtime.MessageSender) {
  if (!message || typeof message !== 'object') throw new CollectionError('INVALID_MESSAGE');
  const msg = message as Record<string, unknown>;
  const job = await loadActiveCollection();
  if (trustedPanel(sender)) return handlePanelCollection(msg, job);
  if (msg.type === 'DIARY_CONTEXT' || msg.type === 'LATEST_DIARY') {
    return handleDiaryMessage(msg, sender, job);
  }

  if (!job || !trustedCollector(sender, job)) throw new CollectionError('UNTRUSTED_SENDER');
  return handleCollector(msg, job);
}

async function handleRecommendation(message: Record<string, unknown>, sender: chrome.runtime.MessageSender) {
  const prepared = await serial(async () => {
    if (!trustedPanel(sender)) throw new CollectionError('UNTRUSTED_SENDER');
    const active = await loadActiveCollection();
    const job = await resolveProfileJob(message.profile, active);
    if (!job || job.id !== message.jobId) throw new CollectionError('NO_COLLECTION');
    if (job.status !== 'ready') throw new CollectionError('SOURCE_INCOMPLETE');
    if (job.api?.requestId && Date.now() - job.api.startedAt <= RECOMMENDATION_STALE_AFTER) throw new CollectionError('API_BUSY');
    const filters = options(message.options);
    const requestId = crypto.randomUUID();
    job.api = { requestId, startedAt: Date.now(), error: null, result: null };
    await saveRecommendation(job, active);
    return { job, filters, requestId };
  });
  let value = null;
  let code = null;
  try { value = await recommend(prepared.job, prepared.filters); }
  catch (error) { code = error instanceof CollectionError ? error.message : 'API_UNAVAILABLE'; }
  return serial(async () => {
    const active = await loadActiveCollection();
    const job = await resolveProfileJob(prepared.job.username, active);
    if (!job || job.id !== prepared.job.id || job.api?.requestId !== prepared.requestId) return summary(job);
    job.api = { requestId: null, startedAt: prepared.job.api!.startedAt, error: code, result: value };
    await saveRecommendation(job, active);
    return summary(job);
  });
}

export async function dispatch(msg: unknown, sender: chrome.runtime.MessageSender) {
  const message = msg as Record<string, unknown> | null;
  if (message?.type === 'GENRES') {
    if (!trustedPanel(sender)) throw new CollectionError('UNTRUSTED_SENDER');
    const data = await apiGet('/api/v1/genres');
    if (!Array.isArray(data) || data.length > 200 || !data.every((g) => typeof g === 'string' && g.length > 0 && g.length <= 100)) throw new CollectionError('API_INVALID_RESPONSE');
    return data;
  }
  if (message?.type === 'DETAILS') {
    const allowed = await serial(async () => {
      if (!trustedPanel(sender)) throw new CollectionError('UNTRUSTED_SENDER');
      const job = await resolveProfileJob(message.profile, await loadActiveCollection());
      if (!job || job.id !== message.jobId || typeof message.slug !== 'string' ||
          !job.api?.result?.recommendations.some((film) => film.id === message.slug)) throw new CollectionError('INVALID_FILM');
      return message.slug;
    });
    return getMovieDetails(allowed);
  }
  if (message?.type === 'RECOMMEND') return handleRecommendation(message, sender);
  return serial(() => handleCollectionMessage(msg, sender));
}
