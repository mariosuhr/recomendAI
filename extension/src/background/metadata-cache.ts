import { details, type Details } from '../api/metadata';
import { serial } from './storage';

const METADATA_CACHE_KEY = 'recomendai.public-metadata.v1';
const METADATA_TTL = 24 * 60 * 60 * 1000;
const METADATA_LIMIT = 150;
type MetadataCache = Record<string, { data: Details; expiresAt: number }>;
const pendingDetails = new Map<string, Promise<Details>>();

async function readMetadataCache(): Promise<MetadataCache> {
  const stored = await chrome.storage.local.get(METADATA_CACHE_KEY).catch(() => ({}));
  return (stored as Record<string, MetadataCache>)[METADATA_CACHE_KEY] ?? {};
}

export function getMovieDetails(slug: string): Promise<Details> {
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
