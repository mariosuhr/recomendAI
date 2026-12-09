import { BASE, filmPath, profileFromUrl, username } from '../collection/paths';
import { acceptPage, challenge, newJob, summary } from '../collection/state';
import { CollectionError, type FilmPage, type Job } from '../collection/types';
import { options, recommend, REQUEST_TIMEOUT } from '../api/recommendations';
import { details, apiGet, type Details } from '../api/metadata';

const KEY = 'recomendai.collection.v1';
const TIMEOUT = 'recomendai.page-timeout';
const EXPIRY = 'recomendai.expiry';
const dashboard = chrome.runtime.getURL('dashboard.html');
const METADATA_CACHE_KEY = 'recomendai.public-metadata.v1';
const METADATA_TTL = 24 * 60 * 60 * 1000;
const METADATA_LIMIT = 150;
type MetadataCache = Record<string, { data: Details; expiresAt: number }>;
const pendingDetails = new Map<string, Promise<Details>>();

// Serializes events within one worker instance. The job itself lives in session
// storage, so worker suspension does not discard the accepted-page checkpoint.
let queue: Promise<unknown> = Promise.resolve();
function serial<T>(fn: () => Promise<T>): Promise<T> {
  const next = queue.then(fn, fn);
  queue = next.catch(() => undefined);
  return next;
}
async function readMetadataCache(): Promise<MetadataCache> {
  const stored = await chrome.storage.local.get(METADATA_CACHE_KEY).catch(() => ({}));
  return (stored as Record<string, MetadataCache>)[METADATA_CACHE_KEY] ?? {};
}
function getMovieDetails(slug: string): Promise<Details> {
  const pending = pendingDetails.get(slug);
  if (pending) return pending;

  const request = (async () => {
    const cached = (await readMetadataCache())[slug];
    if (cached && cached.expiresAt > Date.now()) return cached.data;

    const data = await details(slug);
    if (data.poster_url) await serial(async () => {
      const now = Date.now();
      const cache = await readMetadataCache();
      const fresh = Object.entries(cache).filter(([key, item]) => key !== slug && item.expiresAt > now);
      fresh.push([slug, { data, expiresAt: now + METADATA_TTL }]);
      await chrome.storage.local.set({ [METADATA_CACHE_KEY]: Object.fromEntries(fresh.slice(-METADATA_LIMIT)) });
    }).catch(() => undefined);
    return data;
  })().finally(() => pendingDetails.delete(slug));
  pendingDetails.set(slug, request);
  return request;
}
async function save(job: Job) { await chrome.storage.session.set({ [KEY]: job }); }
async function load(): Promise<Job | null> {
  const job = (await chrome.storage.session.get(KEY))[KEY] as Job | undefined;
  if (!job) return null;
  if (Date.now() >= job.expiresAt) {
    await chrome.storage.session.remove(KEY);
    await chrome.alarms.clear(TIMEOUT);
    return null;
  }
  if (job.api?.requestId && Date.now() - job.api.startedAt > REQUEST_TIMEOUT + 5000) {
    job.api = { ...job.api, requestId: null, error: 'API_TIMEOUT' };
    await save(job);
  }
  return job;
}
const profileKey = (name: string) => 'recomendai.profile.v1.' + name;
async function savedProfile(profile: unknown): Promise<Job | null> {
  if (typeof profile !== 'string' || !/^[a-z0-9_]{1,40}$/.test(profile)) return null;
  const key = profileKey(profile);
  const job = (await chrome.storage.local.get(key))[key] as Job | undefined;
  if (job?.api?.requestId && Date.now() - job.api.startedAt > REQUEST_TIMEOUT + 5000) {
    job.api = { ...job.api, requestId: null, error: 'API_TIMEOUT' };
  }
  return job ?? null;
}
async function forProfile(profile: unknown, active: Job | null): Promise<Job | null> {
  if (profile === undefined) return active;
  if (active?.username === profile && active.status !== 'error') return active;
  return await savedProfile(profile) ?? (active?.username === profile ? active : null);
}
async function saveProfile(job: Job) {
  await chrome.storage.local.set({ [profileKey(job.username)]: { ...job, tabId: -1 } });
}
async function saveRecommendation(job: Job, active: Job | null) {
  if (job.collectedAt) await saveProfile(job);
  if (active?.id === job.id) await save(job);
}
async function fail(job: Job, code: string) {
  await chrome.alarms.clear(TIMEOUT);
  const failed: Job = { ...job, status: 'error', code, films: {}, timeoutAt: null };
  await save(failed);
  return summary(failed);
}
function trustedPanel(sender: chrome.runtime.MessageSender) {
  return sender.id === chrome.runtime.id &&
    sender.url?.split('?')[0] === dashboard;
}
function trustedCollector(sender: chrome.runtime.MessageSender, job: Job) {
  try {
    return sender.id === chrome.runtime.id && sender.frameId === 0 &&
      sender.tab?.id === job.tabId && !!sender.url &&
      filmPath(sender.url, job.username, true) === job.path;
  } catch { return false; }
}
async function armTimeout(job: Job) {
  const timeoutAt = Math.min(Date.now() + 120_000, job.expiresAt);
  await save({ ...job, timeoutAt });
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
  }
  catch { throw new CollectionError('COLLECTOR_UNAVAILABLE'); }
}
async function handle(message: unknown, sender: chrome.runtime.MessageSender) {
  if (!message || typeof message !== 'object') throw new CollectionError('INVALID_MESSAGE');
  const msg = message as Record<string, unknown>;
  let job = await load();
  if (trustedPanel(sender)) {
    const active = job;
    job = await forProfile(msg.profile, active);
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
        await save(job);
        await chrome.alarms.create(EXPIRY, { when: job.expiresAt });
        await navigate(job);
      } catch {
        if (previous) {
          await save(previous);
          await chrome.alarms.create(EXPIRY, { when: previous.expiresAt });
        } else await chrome.storage.session.remove(KEY);
        await chrome.tabs.remove(tab.id).catch(() => undefined);
        throw new CollectionError('STORAGE_OR_NAVIGATION_FAILED');
      }
      if (previous && previous.tabId !== tab.id) await chrome.tabs.remove(previous.tabId).catch(() => undefined);
      return summary(job);
    }
    if (msg.type === 'CANCEL') {
      if (job && msg.jobId !== job.id) throw new CollectionError('NO_COLLECTION');
      // Only a tab created for this job is closed; normal user tabs are untouched.
      if (job) await chrome.storage.local.remove(profileKey(job.username));
      if (job && active?.id === job.id) {
        await chrome.storage.session.remove(KEY);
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
      await save(job);
      await chrome.alarms.clear(TIMEOUT);
      return summary(job);
    }
    if (msg.type === 'RESUME' && ['paused', 'challenge'].includes(job.status)) {
      job = { ...job, status: 'collecting' };
      await save(job);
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
  if (msg.type === 'DIARY_CONTEXT' || msg.type === 'LATEST_DIARY') {
    const profile = sender.url && profileFromUrl(sender.url);
    if (sender.id !== chrome.runtime.id || sender.frameId !== 0 || !profile || msg.profile !== profile) {
      throw new CollectionError('UNTRUSTED_SENDER');
    }
    const cached = await savedProfile(profile);
    if (!cached?.collectedAt || cached.status !== 'ready' || cached.lastWatched) return null;
    if (msg.type === 'DIARY_CONTEXT') return { jobId: cached.id };
    if (msg.jobId !== cached.id) return null;

    const entry = msg.entry as Job['lastWatched'];
    if (!entry || typeof entry.title !== 'string' || !entry.title.trim() || entry.title.length > 512 ||
        (entry.year !== null && (!Number.isInteger(entry.year) || entry.year < 1000 || entry.year > 9999))) return null;
    const lastWatched = { title: entry.title.trim(), year: entry.year };
    await saveProfile({ ...cached, lastWatched });
    if (job?.id === cached.id) await save({ ...job, lastWatched });
    return null;
  }
  if (!job || !trustedCollector(sender, job)) throw new CollectionError('UNTRUSTED_SENDER');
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
      await save(accepted);
      await chrome.alarms.clear(TIMEOUT);
      if (accepted.status === 'collecting') {
        if (accepted.navigation === 'manual') {
          accepted.status = 'paused';
          await save(accepted);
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
    await save(blocked);
    if (blocked.status === 'error') await chrome.alarms.clear(TIMEOUT);
    return summary(blocked);
  }
  if (msg.type === 'PAGE_ERROR') {
    const allowed = ['SOURCE_LAYOUT_CHANGED', 'SOURCE_INCOMPLETE', 'SOURCE_PRIVATE_DATA', 'SOURCE_LIMIT_EXCEEDED', 'UNSAFE_PAGE'];
    return fail(job, allowed.includes(String(msg.code)) ? String(msg.code) : 'SOURCE_LAYOUT_CHANGED');
  }
  throw new CollectionError('INVALID_MESSAGE');
}
async function dispatch(msg: unknown, sender: chrome.runtime.MessageSender) {
  if ((msg as { type?: string } | null)?.type === 'GENRES') {
    if (!trustedPanel(sender)) throw new CollectionError('UNTRUSTED_SENDER');
    const data = await apiGet('/api/v1/genres');
    if (!Array.isArray(data) || data.length > 200 || !data.every((g) => typeof g === 'string' && g.length > 0 && g.length <= 100)) throw new CollectionError('API_INVALID_RESPONSE');
    return data;
  }
  if ((msg as { type?: string } | null)?.type === 'DETAILS') {
    const message = msg as { jobId?: string; profile?: string; slug?: string };
    const allowed = await serial(async () => {
      if (!trustedPanel(sender)) throw new CollectionError('UNTRUSTED_SENDER');
      const job = await forProfile(message.profile, await load());
      if (!job || job.id !== message.jobId || typeof message.slug !== 'string' ||
          !job.api?.result?.recommendations.some((film) => film.id === message.slug)) throw new CollectionError('INVALID_FILM');
      return message.slug;
    });
    return getMovieDetails(allowed);
  }
  if ((msg as { type?: string } | null)?.type !== 'RECOMMEND') return serial(() => handle(msg, sender));
  const message = msg as { jobId?: string; profile?: string; options?: unknown };
  const prepared = await serial(async () => {
    if (!trustedPanel(sender)) throw new CollectionError('UNTRUSTED_SENDER');
    const active = await load();
    const job = await forProfile(message.profile, active);
    if (!job || job.id !== message.jobId) throw new CollectionError('NO_COLLECTION');
    if (job.status !== 'ready') throw new CollectionError('SOURCE_INCOMPLETE');
    if (job.api?.requestId && Date.now() - job.api.startedAt <= REQUEST_TIMEOUT + 5000) throw new CollectionError('API_BUSY');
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
    const active = await load();
    const job = await forProfile(prepared.job.username, active);
    if (!job || job.id !== prepared.job.id || job.api?.requestId !== prepared.requestId) return summary(job);
    job.api = { requestId: null, startedAt: prepared.job.api!.startedAt, error: code, result: value };
    await saveRecommendation(job, active);
    return summary(job);
  });
}
chrome.runtime.onMessage.addListener((msg: unknown, sender, respond) => {
  void dispatch(msg, sender).then(
    (data) => respond({ ok: true, data }),
    (error: unknown) => respond({ ok: false, code: error instanceof CollectionError ? error.message : 'COLLECTION_FAILED' }),
  );
  return true;
});
chrome.action.onClicked.addListener((tab) => {
  const name = tab.url ? profileFromUrl(tab.url) : null;
  void chrome.tabs.create({ url: dashboard + (name ? `?profile=${encodeURIComponent(name)}` : '') });
});
chrome.tabs.onRemoved.addListener((tabId) => {
  void serial(async () => {
    const job = await load();
    if (job?.tabId === tabId && !['error', 'ready'].includes(job.status)) await fail(job, 'COLLECTOR_CLOSED');
  });
});
chrome.alarms.onAlarm.addListener((alarm) => {
  void serial(async () => {
    const job = await load();
    if (alarm.name === EXPIRY && !job) await chrome.storage.session.remove(KEY);
    // A previously fired alarm can already be queued when a page is accepted,
    // paused or resumed. Only the deadline in the current checkpoint may fail it.
    if (alarm.name === TIMEOUT && job && job.timeoutAt !== null &&
        alarm.scheduledTime === job.timeoutAt && Date.now() >= job.timeoutAt &&
        ['collecting', 'challenge'].includes(job.status)) await fail(job, 'SOURCE_TIMEOUT');
  });
});
