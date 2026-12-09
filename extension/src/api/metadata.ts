import { API_BASE, REQUEST_TIMEOUT } from './recommendations';
import { CollectionError } from '../collection/types';
export interface Details {
  title: string; year: number | null; poster_url: string | null; overview: string | null;
  runtime_minutes: number | null; genres: string[]; directors: string[]; cast: string[];
  letterboxd_rating: number | null; tmdb_rating: number | null;
  retryable?: boolean;
}
export async function apiGet(path: string): Promise<unknown> {
  const controller = new AbortController(); const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT);
  try {
    const response = await fetch(API_BASE + path, { credentials: 'omit', redirect: 'error', signal: controller.signal });
    if (!response.ok) throw new CollectionError('API_HTTP_' + response.status);
    return await response.json();
  } catch (error) {
    throw error instanceof CollectionError ? error : new CollectionError('API_UNAVAILABLE');
  } finally { clearTimeout(timer); }
}
const texts = (value: unknown) => Array.isArray(value) ? value.filter((s): s is string => typeof s === 'string' && s.length < 200).slice(0, 50) : [];
const people = (value: unknown) => Array.isArray(value) ? texts(value.map((p) => p?.name)) : [];
const rating = (value: unknown, max: number) => typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= max ? value : null;
export async function details(slug: string): Promise<Details> {
  if (!/^[a-zA-Z0-9-]{1,200}$/.test(slug)) throw new CollectionError('INVALID_FILM');
  const value = await apiGet('/api/v1/movies/' + slug) as Record<string, unknown>;
  if (!value || typeof value.title !== 'string') throw new CollectionError('API_INVALID_RESPONSE');
  let poster = null;
  if (typeof value.poster_url === 'string' && /^https:\/\/image\.tmdb\.org\/t\/p\/[a-zA-Z0-9/_\.\-]+$/.test(value.poster_url)) poster = value.poster_url;
  return { title: value.title.slice(0, 512), year: Number.isInteger(value.year) ? value.year as number : null, poster_url: poster,
    overview: typeof value.overview === 'string' ? value.overview.slice(0, 15000) : null,
    runtime_minutes: typeof value.runtime_minutes === 'number' && Number.isFinite(value.runtime_minutes) ? value.runtime_minutes : null,
    genres: texts(value.genres), directors: people(value.directors), cast: people(value.cast),
    letterboxd_rating: rating(value.letterboxd_rating, 5), tmdb_rating: rating(value.tmdb_rating, 10),
    retryable: value.metadata_status === 'unavailable' };
}
