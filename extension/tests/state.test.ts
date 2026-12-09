import { describe, expect, it } from 'vitest';
import { acceptPage, challenge, newJob } from '../src/collection/state';
import type { FilmPage } from '../src/collection/types';

export function samplePage(number: number, total = 3): FilmPage {
  return { path: number === 1 ? '/fixture/films/' : `/fixture/films/page/${number}/`, expected: total,
    next: number === total ? null : `/fixture/films/page/${number + 1}/`,
    films: [{ url: `https://letterboxd.com/film/fixture-${number}/`, title: `Filme ${number}`, year: 2001, rating: number === 2 ? null : 4.5 }] };
}
describe('completude e checkpoints', () => {
  it('conclui três páginas e mantém assistidos sem nota', () => {
    let job = newJob('fixture', 'id', 0, 'automatic');
    for (let i = 1; i <= 3; i++) job = acceptPage(job, samplePage(i), 1000);
    expect(job.status).toBe('ready');
    expect(job.pages).toHaveLength(3);
    expect(Object.values(job.films).map((f) => f.rating)).toEqual([4.5, null, 4.5]);
  });
  it('não tem teto artificial de doze páginas', () => {
    let job = newJob('fixture', 'id', 0, 'automatic');
    for (let i = 1; i <= 23; i++) job = acceptPage(job, samplePage(i, 23), i * 1000);
    expect(job.status).toBe('ready');
    expect(job.pages).toHaveLength(23);
  });
  it('ignora uma mensagem de página já aceita sem duplicar filmes', () => {
    const job = acceptPage(newJob('fixture', 'id', 0, 'automatic'), samplePage(1), 1);
    expect(acceptPage(job, samplePage(1), 2)).toBe(job);
    expect(Object.keys(job.films)).toHaveLength(1);
  });
  it('rejeita página ausente, mudança no total e fim prematuro sem modificar checkpoint', () => {
    const job = acceptPage(newJob('fixture', 'id', 0, 'automatic'), samplePage(1), 1);
    expect(() => acceptPage(job, samplePage(3), 2)).toThrow('UNEXPECTED_PAGE');
    expect(() => acceptPage(job, samplePage(2, 4), 2)).toThrow('SOURCE_COUNT_CHANGED');
    expect(() => acceptPage(job, { ...samplePage(2), next: null }, 2)).toThrow('SOURCE_COUNT_MISMATCH');
    expect(job.pages).toHaveLength(1);
  });
  it('interrompe duplicata conflitante e nota inválida', () => {
    const first = samplePage(1);
    const job = acceptPage(newJob('fixture', 'id', 0, 'automatic'), first, 1);
    expect(() => acceptPage(job, { ...samplePage(2), films: first.films }, 2)).toThrow('SOURCE_INVALID_FILM');
    const invalid = samplePage(2);
    invalid.films[0]!.rating = 4.7;
    expect(() => acceptPage(job, invalid, 2)).toThrow('SOURCE_INVALID_FILM');
  });
  it('expira e interrompe desafios repetidos sem devolver histórico parcial', () => {
    let job = acceptPage(newJob('fixture', 'id', 0, 'automatic'), samplePage(1), 1);
    expect(() => acceptPage(job, samplePage(2), job.expiresAt)).toThrow('SOURCE_EXPIRED');
    job = challenge(job);
    expect(job.status).toBe('challenge');
    job = challenge(job);
    expect(job.status).toBe('error');
    expect(job.films).toEqual({});
  });
});
