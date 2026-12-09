// @vitest-environment node
import { afterEach, describe, expect, it, vi } from 'vitest';
import { options, recommend, result, upload } from '../src/api/recommendations';
import { newJob } from '../src/collection/state';

function ready() {
  const job = newJob('fixture', 'id', Date.now(), 'automatic');
  job.status = 'ready'; job.expected = 2; job.acceptedWatched = 2;
  job.films = {
    a: { url: 'https://letterboxd.com/film/a/', title: 'Um "filme", com vírgula\ne quebra', year: 2001, rating: 4.5 },
    b: { url: 'https://letterboxd.com/film/b/', title: 'Mesmo título', year: null, rating: null },
  };
  return job;
}
const filters = { profile: 'mainstream' as const, limit: 10 };
const response = { model_version: 'fixture', recommendations: [{ id: 'safe-slug', title: 'Filme', year: 2000 }], warnings: [],
  diagnostics: { movies_matched: 2, ratings_used: 1, watched_collected: 2, ratings_found: 1, unmatched: [{ title: 'sensitive' }] } };
afterEach(() => vi.unstubAllGlobals());
describe('envio do histórico completo', () => {
  it('valida limites combinados e envia gêneros repetidos como multipart e overrides explícitos', () => {
    const filters = options({ profile: 'unrestricted', limit: 10, genres: ['Drama', 'Comedy'], min_runtime_minutes: 90,
      min_letterboxd_ratings: 1000, max_letterboxd_ratings: 20000, exclude_extras: false });
    const form = upload(ready(), filters);
    expect(form.getAll('genres')).toEqual(['Drama', 'Comedy']);
    expect(form.get('exclude_extras')).toBe('false');
    expect(form.get('min_runtime_minutes')).toBe('90');
    expect(() => options({ profile: 'mainstream', limit: 10, max_letterboxd_ratings: 100 })).toThrow('INVALID_FILTERS');
    expect(() => options({ profile: 'mainstream', limit: 10, genres: ['x'.repeat(101)] })).toThrow('INVALID_FILTERS');
  });
  it('gera CSVs UTF-8 com escape e inclui assistidos sem nota somente em watched', async () => {
    const form = upload(ready(), filters);
    const ratings = await (form.get('ratings_file') as File).text();
    const watched = await (form.get('watched_file') as File).text();
    expect(ratings).toContain('"Um ""filme"", com vírgula\ne quebra"');
    expect(ratings).not.toContain('https://letterboxd.com/film/b/');
    expect(watched).toContain('"Mesmo título","","https://letterboxd.com/film/b/"');
    expect(form.get('profile')).toBe('mainstream');
    expect(form.get('limit')).toBe('10');
    expect(form.get('pages')).toBe('5');
    expect(form.get('letterboxd_username')).toBeNull();
  });
  it('não envia coleta incompleta, sem notas ou acima do limite', () => {
    const job = ready(); job.status = 'collecting';
    expect(() => upload(job, filters)).toThrow('SOURCE_INCOMPLETE');
    job.status = 'ready'; job.films.a!.rating = null;
    expect(() => upload(job, filters)).toThrow('NO_RATINGS');
    job.films = Object.fromEntries(Array.from({ length: 6000 }, (_, i) => [i, { url: `https://letterboxd.com/film/a-${i}/`, title: 'x'.repeat(500), year: 2000, rating: 4 }]));
    job.expected = job.acceptedWatched = 6000;
    expect(() => upload(job, filters)).toThrow('UPLOAD_TOO_LARGE');
  });
  it('usa destino fixo, sem cookies, e devolve apenas resultados normalizados', async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify(response)));
    vi.stubGlobal('fetch', fetcher);
    const value = await recommend(ready(), filters);
    expect(fetcher).toHaveBeenCalledWith('https://recomendai-ashen.vercel.app/api/v1/recommendations', expect.objectContaining({ credentials: 'omit', redirect: 'error', method: 'POST' }));
    expect(value.diagnostics).not.toHaveProperty('unmatched');
    expect(value.pageSize).toBe(10);
  });
  it('trata erro HTTP e rejeita links ou filtros arbitrários', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 413 })));
    await expect(recommend(ready(), filters)).rejects.toThrow('UPLOAD_TOO_LARGE');
    expect(() => options({ profile: 'mainstream', limit: 100 })).toThrow('INVALID_FILTERS');
    expect(() => result({ ...response, recommendations: [{ id: 'https://evil.test', title: 'X', year: null }] })).toThrow('API_INVALID_RESPONSE');
  });
});
