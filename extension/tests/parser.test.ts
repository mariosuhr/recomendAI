import { describe, expect, it, vi } from 'vitest';
import { parseLatestDiary, parsePage } from '../src/collection/parser';
import { filmPath, profileFromUrl } from '../src/collection/paths';
import { doc, item, page } from './fixtures';
import { updateLatestDiary } from '../src/content/diary';

const url = 'https://letterboxd.com/fixture/films/';
describe('último filme público do Diário', () => {
  const diary = (rows: string) => doc(`<body data-owner="fixture"><table id="diary-table"><tbody>${rows}</tbody></table></body>`);
  const currentRow = `<tr class="diary-entry-row">
    <td class="col-production"><a href="/fixture/film/primeiro/2/">Primeiro filme</a><a href="/films/year/2025/">2025</a></td>
    <td class="col-releaseyear">2025</td><td class="col-mode"></td>
  </tr>`;
  it('lê o título vinculado ao perfil e o ano no layout atual, inclusive em uma reassistida', () => {
    const olderRow = `<tr class="diary-entry-row"><td class="td-film-details"><a href="/film/antigo/">Filme antigo</a></td><td class="td-released">2001</td></tr>`;
    expect(parseLatestDiary(diary(currentRow + olderRow), 'fixture')).toEqual({ title: 'Primeiro filme', year: 2025 });
    expect(parseLatestDiary(diary(olderRow), 'fixture')).toEqual({ title: 'Filme antigo', year: 2001 });
  });
  it('pula registros privados e usa o nome do pôster se o link visível ainda não foi montado', () => {
    const privateRow = currentRow.replace('class="col-mode"></td>', 'class="col-mode"><span data-policy-code="friends"></span></td>');
    const posterRow = `<tr class="diary-entry-row"><td class="col-production"><div data-item-slug="publico" data-item-full-display-name="Filme público (1999)"></div></td></tr>`;
    expect(parseLatestDiary(diary(privateRow + posterRow), 'fixture')).toEqual({ title: 'Filme público', year: 1999 });
    expect(parseLatestDiary(diary(privateRow), 'fixture')).toBeNull();
    expect(parseLatestDiary(diary(currentRow), 'other')).toBeNull();
  });
  it('preenche uma coleta salva consultando a página pública sem cookies', async () => {
    const sendMessage = vi.fn()
      .mockResolvedValueOnce({ ok: true, data: { jobId: 'saved' } })
      .mockResolvedValueOnce({ ok: true });
    const fetchDiary = vi.fn(async () => ({ ok: true, text: async () => diary(currentRow).documentElement.outerHTML }));
    vi.stubGlobal('chrome', { runtime: { sendMessage } });
    vi.stubGlobal('fetch', fetchDiary);
    try {
      await updateLatestDiary('fixture');
      expect(fetchDiary).toHaveBeenCalledExactlyOnceWith('https://letterboxd.com/fixture/diary/', expect.objectContaining({ credentials: 'omit' }));
      expect(sendMessage).toHaveBeenLastCalledWith({ type: 'LATEST_DIARY', profile: 'fixture', jobId: 'saved', entry: { title: 'Primeiro filme', year: 2025 } });
    } finally { vi.unstubAllGlobals(); }
  });
});
describe('extração de páginas de filmes', () => {
  it('preserva meias estrelas e assistidos sem nota, inclusive após mudanças no DOM', () => {
    const result = parsePage(doc(page(item('a', 9) + item('b', null), 2)), url, 'fixture');
    expect(result.films.map((f) => f.rating)).toEqual([4.5, null]);
    const mutated = parsePage(doc(page(item('a', 9, true) + item('b', null, true), 2, null, true)), url, 'fixture');
    expect(mutated).toEqual(result);
    expect(mutated.films[0]).toMatchObject({ title: 'Filme & exemplo', year: 2001, url: 'https://letterboxd.com/film/a/' });
  });
  it('interpreta milhares e espaços não separáveis no total', () => {
    const html = page().replace('1 films', '1,629\u00a0films');
    expect(parsePage(doc(html), url, 'fixture').expected).toBe(1629);
  });
  it('aceita o script opcional do Cloudflare em página válida', () => {
    const html = page() + '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>';
    expect(parsePage(doc(html), url, 'fixture').films).toHaveLength(1);
  });
  it('rejeita desafio, dados privados visíveis e marcador de nota desconhecido', () => {
    expect(() => parsePage(doc('<title>Um momento...</title>'), url, 'fixture')).toThrow('SOURCE_BLOCKED');
    expect(() => parsePage(doc(page().replace('</li>', '<span data-policy-code="you"></span></li>')), url, 'fixture')).toThrow('SOURCE_PRIVATE_DATA');
    expect(() => parsePage(doc(page().replace('rated-9', 'pending-rating')), url, 'fixture')).toThrow('SOURCE_LAYOUT_CHANGED');
  });
  it('não trata layout incompleto ou outro perfil como lista vazia válida', () => {
    expect(() => parsePage(doc(page().replace('data-owner="fixture"', 'data-owner="other"')), url, 'fixture')).toThrow('SOURCE_LAYOUT_CHANGED');
    expect(() => parsePage(doc(page('', 1)), url, 'fixture')).toThrow('SOURCE_INCOMPLETE');
    expect(() => parsePage(doc(page().replace('poster-viewingdata', 'unknown')), url, 'fixture')).toThrow('SOURCE_LAYOUT_CHANGED');
    expect(parsePage(doc(page('', 0)), url, 'fixture').films).toEqual([]);
  });
  it('impede navegar fora do perfil, origem, paginação e ordenação padrão', () => {
    for (const link of ['https://evil.test/fixture/films/', '/other/films/', '/fixture/films/by/date/', '/fixture/films/?q=filter']) {
      expect(() => filmPath(link, 'fixture')).toThrow('UNSAFE_PAGE');
    }
    expect(profileFromUrl('https://letterboxd.com/fixture/')).toBe('fixture');
    expect(profileFromUrl('https://evil.test/fixture/')).toBeNull();
    expect(() => parsePage(doc(page(item(), 2, '/other/films/page/2/')), url, 'fixture')).toThrow('UNSAFE_PAGE');
  });
});
