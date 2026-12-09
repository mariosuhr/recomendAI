import { BASE, filmPath, username } from '../collection/paths';
import { acceptPage, challenge, newJob, summary } from '../collection/state';
import { CollectionError, type FilmPage, type Job } from '../collection/types';
import {
  markStaleRecommendation, readActiveJob, removeActiveJob, removeSavedProfile,
  resolveProfileJob, saveActiveJob, saveProfile, serial,
} from './storage';

const TIMEOUT = 'recomendai.page-timeout';
const EXPIRY = 'recomendai.expiry';

export async function loadActiveCollection(): Promise<Job | null> {
  const job = await readActiveJob();
  if (!job) return null;
  if (Date.now() >= job.expiresAt) {
    await removeActiveJob();
    await chrome.alarms.clear(TIMEOUT);
    return null;
  }
  if (markStaleRecommendation(job)) await saveActiveJob(job);
  return job;
}

async function fail(job: Job, code: string) {
  await chrome.alarms.clear(TIMEOUT);
  const failed: Job = { ...job, status: 'error', code, films: {}, timeoutAt: null };
  await saveActiveJob(failed);
  return summary(failed);
}

async function armTimeout(job: Job) {
  const timeoutAt = Math.min(Date.now() + 120_000, job.expiresAt);
  await saveActiveJob({ ...job, timeoutAt });
  await chrome.alarms.create(TIMEOUT, { when: timeoutAt });
}

async function navigate(job: Job) {
  // The caller has already committed the next-page checkpoint before this API.
  await armTimeout(job);
  await chrome.tabs.update(job.tabId, { url: BASE + filmPath(job.path, job.username) });
}

async function requestRead(job: Job) {
  await armTimeout(job);
  try {
    const reply = await chrome.tabs.sendMessage(job.tabId, { type: 'READ_PAGE', path: job.path });
    if (!reply?.received || typeof reply.url !== 'string' || filmPath(reply.url, job.username, true) !== job.path) {
      throw new CollectionError('COLLECTOR_UNAVAILABLE');
    }
  } catch {
    throw new CollectionError('COLLECTOR_UNAVAILABLE');
  }
}

export async function handlePanelCollection(msg: Record<string, unknown>, active: Job | null) {
  let job = await resolveProfileJob(msg.profile, active);
  if (msg.type === 'STATUS') return summary(job);
  if (msg.type === 'START') {
    if (active && ['collecting', 'paused', 'challenge'].includes(active.status)) throw new CollectionError('SOURCE_BUSY');
    if (job && msg.jobId !== job.id) throw new CollectionError('NO_COLLECTION');
    if (typeof msg.username !== 'string') throw new CollectionError('INVALID_USERNAME');
    if (msg.navigation !== 'automatic' && msg.navigation !== 'manual') throw new CollectionError('INVALID_MESSAGE');
    const name = username(msg.username);
    const previous = active;
    job = newJob(name, crypto.randomUUID(), Date.now(), msg.navigation);
    // Create a neutral tab first: no Letterboxd document can arrive before
    // the job and its dedicated tab ID have been committed.
    const tab = await chrome.tabs.create({ url: 'about:blank', active: false });
    if (tab.id === undefined) throw new CollectionError('COLLECTOR_UNAVAILABLE');
    job.tabId = tab.id;
    try {
      await saveActiveJob(job);
      await chrome.alarms.create(EXPIRY, { when: job.expiresAt });
      await navigate(job);
    } catch {
      if (previous) {
        await saveActiveJob(previous);
        await chrome.alarms.create(EXPIRY, { when: previous.expiresAt });
      } else await removeActiveJob();
      await chrome.tabs.remove(tab.id).catch(() => undefined);
      throw new CollectionError('STORAGE_OR_NAVIGATION_FAILED');
    }
    if (previous && previous.tabId !== tab.id) await chrome.tabs.remove(previous.tabId).catch(() => undefined);
    return summary(job);
  }
  if (msg.type === 'CANCEL') {
    if (job && msg.jobId !== job.id) throw new CollectionError('NO_COLLECTION');
    // Only a tab created for this job is closed; normal user tabs are untouched.
    if (job) await removeSavedProfile(job.username);
    if (job && active?.id === job.id) {
      await removeActiveJob();
      await chrome.alarms.clear(TIMEOUT);
      await chrome.alarms.clear(EXPIRY);
      await chrome.tabs.remove(job.tabId).catch(() => undefined);
    }
    return null;
  }
  if (!job || msg.jobId !== job.id) throw new CollectionError('NO_COLLECTION');
  if (msg.type === 'SHOW_TAB') {
    await chrome.tabs.update(job.tabId, { active: true });
    return summary(job);
  }
  if (msg.type === 'PAUSE' && job.status === 'collecting') {
    job = { ...job, status: 'paused', timeoutAt: null };
    await saveActiveJob(job);
    await chrome.alarms.clear(TIMEOUT);
    return summary(job);
  }
  if (msg.type === 'RESUME' && ['paused', 'challenge'].includes(job.status)) {
    job = { ...job, status: 'collecting' };
    await saveActiveJob(job);
    try {
      // A page may already have loaded while the job was paused. Reading it
      // first avoids a redundant navigation that could trigger a new challenge.
      await requestRead(job);
    } catch {
      try { await navigate(job); } catch { return fail(job, 'COLLECTOR_UNAVAILABLE'); }
    }
    return summary(job);
  }
  throw new CollectionError('INVALID_STATE');
}

export async function handleCollector(msg: Record<string, unknown>, job: Job) {
  if (msg.type === 'CONTEXT') {
    if (!['collecting', 'challenge'].includes(job.status)) return null;
    return { jobId: job.id, username: job.username };
  }
  if (msg.jobId !== job.id || !['collecting', 'challenge'].includes(job.status)) return null;
  if (msg.type === 'PAGE') {
    try {
      const accepted = acceptPage(job, msg.page as FilmPage, Date.now());
      if (accepted === job) return summary(job);
      if (accepted.status === 'ready') {
        accepted.collectedAt = Date.now();
        try { await saveProfile(accepted); }
        catch { throw new CollectionError('PROFILE_STORAGE_FAILED'); }
      }
      await saveActiveJob(accepted);
      await chrome.alarms.clear(TIMEOUT);
      if (accepted.status === 'collecting') {
        if (accepted.navigation === 'manual') {
          accepted.status = 'paused';
          await saveActiveJob(accepted);
        } else await navigate(accepted);
      }
      if (accepted.status === 'ready' && accepted.expected) {
        // The diary supplies the latest viewing, including rewatches. It is
        // optional metadata and cannot invalidate a completed collection.
        await chrome.tabs.update(accepted.tabId, { url: `${BASE}/${accepted.username}/diary/` }).catch(() => undefined);
      }
      return summary(accepted);
    } catch (error) {
      return fail(job, error instanceof CollectionError ? error.message : 'STORAGE_OR_NAVIGATION_FAILED');
    }
  }
  if (msg.type === 'BLOCKED') {
    const blocked = challenge(job);
    await saveActiveJob(blocked);
    if (blocked.status === 'error') await chrome.alarms.clear(TIMEOUT);
    return summary(blocked);
  }
  if (msg.type === 'PAGE_ERROR') {
    const allowed = ['SOURCE_LAYOUT_CHANGED', 'SOURCE_INCOMPLETE', 'SOURCE_PRIVATE_DATA', 'SOURCE_LIMIT_EXCEEDED', 'UNSAFE_PAGE'];
    return fail(job, allowed.includes(String(msg.code)) ? String(msg.code) : 'SOURCE_LAYOUT_CHANGED');
  }
  throw new CollectionError('INVALID_MESSAGE');
}

export function onCollectorTabRemoved(tabId: number) {
  void serial(async () => {
    const job = await loadActiveCollection();
    if (job?.tabId === tabId && !['error', 'ready'].includes(job.status)) await fail(job, 'COLLECTOR_CLOSED');
  });
}

export function onCollectionAlarm(alarm: chrome.alarms.Alarm) {
  void serial(async () => {
    const job = await loadActiveCollection();
    if (alarm.name === EXPIRY && !job) await removeActiveJob();
    // A previously fired alarm can already be queued when a page is accepted,
    // paused or resumed. Only the deadline in the current checkpoint may fail it.
    if (alarm.name === TIMEOUT && job && job.timeoutAt !== null &&
        alarm.scheduledTime === job.timeoutAt && Date.now() >= job.timeoutAt &&
        ['collecting', 'challenge'].includes(job.status)) await fail(job, 'SOURCE_TIMEOUT');
  });
}
