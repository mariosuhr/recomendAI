import { afterEach, expect, it, vi } from 'vitest';
import { details } from '../src/api/metadata';
afterEach(() => vi.unstubAllGlobals());
it('aceita apenas pôster do CDN TMDB e normaliza informações usadas no card', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ title: 'Filme', year: 2000,
    poster_url: 'https://evil.test/tracker.jpg', overview: 'Sinopse', directors: [{ name: 'Diretor' }], cast: [{ name: 'Atriz' }],
    genres: ['Drama'], runtime_minutes: 90, letterboxd_rating: 4.5, tmdb_rating: 8.1 }) })));
  expect(await details('safe-film')).toMatchObject({ poster_url: null, directors: ['Diretor'], cast: ['Atriz'], genres: ['Drama'] });
  await expect(details('https://evil.test')).rejects.toThrow('INVALID_FILM');
});
