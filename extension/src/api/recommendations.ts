import { validFilm } from '../collection/state';
import { CollectionError, type Job } from '../collection/types';

declare const __API_BASE__: string;
export const API_BASE = __API_BASE__;
export const REQUEST_TIMEOUT = 20_000;
export const RECOMMENDATION_PAGES = 5;
export interface Options {
  profile: 'mainstream' | 'unrestricted'; limit: number; genres?: string[];
  min_runtime_minutes?: number; min_letterboxd_ratings?: number; max_letterboxd_ratings?: number;
  exclude_concerts?: boolean; exclude_extras?: boolean;
}
export interface Result {
  pageSize?: number;
  model_version: string;
  recommendations: { id: string; title: string; year: number | null }[];
  warnings: string[];
  diagnostics: { movies_matched: number; ratings_used: number; watched_collected: number; ratings_found: number };
}
export function options(value: unknown): Options {
  const data = value as Options | null;
  if (!data || !['mainstream', 'unrestricted'].includes(data.profile) || !Number.isInteger(data.limit) || data.limit < 1 || data.limit > 50) throw new CollectionError('INVALID_FILTERS');
  const clean: Options = { profile: data.profile, limit: data.limit };
  for (const key of ['min_runtime_minutes', 'min_letterboxd_ratings', 'max_letterboxd_ratings'] as const) {
    const n = data[key];
    if (n !== undefined) {
      if (!Number.isInteger(n) || n < 0 || n > (key === 'min_runtime_minutes' ? 600 : 1_000_000_000)) throw new CollectionError('INVALID_FILTERS');
      clean[key] = n;
    }
  }
  if (clean.max_letterboxd_ratings !== undefined && clean.max_letterboxd_ratings < (clean.min_letterboxd_ratings ?? (clean.profile === 'mainstream' ? 10000 : 0))) throw new CollectionError('INVALID_FILTERS');
  for (const key of ['exclude_concerts', 'exclude_extras'] as const) {
    if (data[key] !== undefined) {
      if (typeof data[key] !== 'boolean') throw new CollectionError('INVALID_FILTERS');
      clean[key] = data[key];
    }
  }
  if (data.genres !== undefined) {
    if (!Array.isArray(data.genres) || data.genres.length > 50 || !data.genres.every((g) => typeof g === 'string' && g.length > 0 && g.length <= 100)) throw new CollectionError('INVALID_FILTERS');
    clean.genres = [...new Set(data.genres)];
  }
  return clean;
}
const cell = (value: string | number | null) => '"' + String(value ?? '').replaceAll('"', '""') + '"';
export function upload(job: Job, filters: Options): FormData {
  const films = Object.values(job.films);
  if (job.status !== 'ready' || job.expected !== films.length || job.acceptedWatched !== films.length || !films.every(validFilm)) throw new CollectionError('SOURCE_INCOMPLETE');
  if (!films.some((film) => film.rating !== null)) throw new CollectionError('NO_RATINGS');
  const watched = ['Name,Year,Letterboxd URI'];
  const rated = ['Name,Year,Letterboxd URI,Rating'];
  for (const f of films) {
    const row = [f.title, f.year, f.url].map(cell).join(',');
    watched.push(row);
    if (f.rating !== null) rated.push(row + ',' + cell(f.rating));
  }
  const ratings = new Blob([rated.join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' });
  const history = new Blob([watched.join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' });
  if (ratings.size + history.size > 4_000_000) throw new CollectionError('UPLOAD_TOO_LARGE');
  const form = new FormData();
  form.append('ratings_file', ratings, 'ratings.csv');
  form.append('watched_file', history, 'watched.csv');
  form.append('profile', filters.profile); form.append('limit', String(filters.limit));
  form.append('pages', String(RECOMMENDATION_PAGES));
  for (const [key, value] of Object.entries(filters)) {
    if (key === 'profile' || key === 'limit') continue;
    if (key === 'genres') (value as string[]).forEach((genre) => form.append('genres', genre));
    else form.append(key, String(value));
  }
  return form;
}
export function result(value: unknown): Result {
  const data = value as Result | null;
  if (!data || typeof data.model_version !== 'string' || data.model_version.length > 200 ||
      !Array.isArray(data.recommendations) || data.recommendations.length > 50 * RECOMMENDATION_PAGES ||
      !Array.isArray(data.warnings) || data.warnings.length > 100 ||
      !data.warnings.every((w) => typeof w === 'string' && w.length < 4000) || !data.diagnostics ||
      !['movies_matched', 'ratings_used', 'watched_collected', 'ratings_found'].every((key) => {
        const n = data.diagnostics[key as keyof Result['diagnostics']]; return Number.isSafeInteger(n) && n >= 0;
      })) throw new CollectionError('API_INVALID_RESPONSE');
  const recommendations = data.recommendations.map((film) => {
    if (!film || typeof film.id !== 'string' || !/^[a-zA-Z0-9-]+$/.test(film.id) ||
        typeof film.title !== 'string' || film.title.length > 512 || !film.title.trim() ||
        (film.year !== null && (!Number.isInteger(film.year) || film.year < 1000 || film.year > 9999))) throw new CollectionError('API_INVALID_RESPONSE');
    return { id: film.id, title: film.title, year: film.year };
  });
  // Do not copy the API's unmatched history list into the panel/result cache.
  const { movies_matched, ratings_used, watched_collected, ratings_found } = data.diagnostics;
  return { model_version: data.model_version, recommendations, warnings: data.warnings,
    diagnostics: { movies_matched, ratings_used, watched_collected, ratings_found } };
}
export async function recommend(job: Job, filters: Options): Promise<Result> {
  const body = upload(job, filters);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT);
  try {
    const response = await fetch(API_BASE + '/api/v1/recommendations', {
      method: 'POST', body, credentials: 'omit', redirect: 'error', cache: 'no-store', signal: controller.signal,
    });
    if (!response.ok) throw new CollectionError(response.status === 413 ? 'UPLOAD_TOO_LARGE' : 'API_HTTP_' + response.status);
    const ranking = result(await response.json());
    if (ranking.recommendations.length > filters.limit * RECOMMENDATION_PAGES) throw new CollectionError('API_INVALID_RESPONSE');
    return { ...ranking, pageSize: filters.limit };
  } catch (error) {
    if (error instanceof CollectionError) throw error;
    throw new CollectionError(controller.signal.aborted ? 'API_TIMEOUT' : 'API_UNAVAILABLE');
  } finally { clearTimeout(timer); }
}
