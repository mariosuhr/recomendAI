import { CollectionError, type Film, type FilmPage, type Job } from './types';
import { BASE, filmPath } from './paths';

export const TTL = 60 * 60 * 1000;
export function newJob(name: string, id: string, now: number, navigation: Job['navigation']): Job {
  return { id, username: name, tabId: -1, status: 'collecting', startedAt: now,
    expiresAt: now + TTL, timeoutAt: null, path: `/${name}/films/`, pages: [], expected: null,
    films: {}, acceptedWatched: 0, acceptedRatings: 0, code: null, challengePath: null, navigation };
}
export function acceptPage(job: Job, page: FilmPage, now: number): Job {
  if (now >= job.expiresAt) throw new CollectionError('SOURCE_EXPIRED');
  if (job.status !== 'collecting' && job.status !== 'challenge') throw new CollectionError('INVALID_STATE');
  filmPath(page.path, job.username);
  if (job.pages.includes(page.path)) return job;
  if (page.path !== job.path) throw new CollectionError('UNEXPECTED_PAGE');
  if (!Number.isSafeInteger(page.expected) || page.expected < 0 || page.expected > 100_000 ||
      (job.expected !== null && page.expected !== job.expected)) throw new CollectionError('SOURCE_COUNT_CHANGED');
  if (!Array.isArray(page.films) || page.films.length > 1000 || (!page.films.length && page.expected)) throw new CollectionError('SOURCE_INCOMPLETE');
  const films = { ...job.films };
  for (const film of page.films) {
    if (!validFilm(film) || films[film.url]) throw new CollectionError('SOURCE_INVALID_FILM');
    films[film.url] = film;
  }
  const next = page.next === null ? null : filmPath(page.next, job.username);
  if (next && (next === page.path || job.pages.includes(next))) throw new CollectionError('SOURCE_REPEATED_PAGE');
  const count = Object.keys(films).length;
  if (count > page.expected || (!next && count !== page.expected) || (next && count === page.expected)) throw new CollectionError('SOURCE_COUNT_MISMATCH');
  return { ...job, expected: page.expected, films, pages: [...job.pages, page.path],
    acceptedWatched: count, acceptedRatings: Object.values(films).filter((f) => f.rating !== null).length,
    path: next ?? page.path, status: next ? 'collecting' : 'ready', timeoutAt: null, code: null };
}
export function validFilm(value: unknown): value is Film {
  if (!value || typeof value !== 'object') return false;
  const f = value as Film;
  return typeof f.url === 'string' && /^https:\/\/letterboxd\.com\/film\/[a-zA-Z0-9-]+\/$/.test(f.url) &&
    typeof f.title === 'string' && f.title.trim().length > 0 && f.title.length <= 512 &&
    (f.year === null || (Number.isInteger(f.year) && f.year >= 1000 && f.year <= 9999)) &&
    (f.rating === null || (Number.isFinite(f.rating) && f.rating >= .5 && f.rating <= 5 && f.rating * 2 % 1 === 0));
}
export function challenge(job: Job): Job {
  if (job.challengePath === job.path) return { ...job, status: 'error', code: 'SOURCE_BLOCKED', films: {} };
  return { ...job, status: 'challenge', challengePath: job.path, code: 'MANUAL_CONFIRMATION' };
}
export function summary(job: Job | null) {
  if (!job) return null;
  return { id: job.id, tabId: job.tabId, username: job.username, status: job.status, code: job.code,
    pages: job.pages.length, watched: job.acceptedWatched, expected: job.expected,
    ratings: job.acceptedRatings,
    collectedAt: job.collectedAt ?? null, lastWatched: job.lastWatched ?? null,
    startedAt: job.startedAt, navigation: job.navigation, api: job.api ?? null };
}
