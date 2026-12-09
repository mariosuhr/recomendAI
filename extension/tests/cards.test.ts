import { afterEach, expect, it, vi } from 'vitest';
import { positionDetails, renderCards } from '../src/ui/cards';
const result = { model_version: 'test', warnings: [], diagnostics: { movies_matched: 1, ratings_used: 1, watched_collected: 1, ratings_found: 1 }, recommendations: [{ id: 'film', title: 'Filme', year: 2000 }] };
const details = { poster_url: 'https://image.tmdb.org/t/p/w500/poster.jpg', overview: '<script>texto</script>',
  directors: ['Diretor'], cast: ['Atriz'], genres: ['Drama'], runtime_minutes: 90, letterboxd_rating: 4, tmdb_rating: 8 };
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
it('mostra detalhes e substitui imagem com falha sem repetir requisições ao renderizar o mesmo resultado', async () => {
  document.body.innerHTML = '<ol id="recommendations"></ol>';
  const sendMessage = vi.fn(async () => ({ ok: true, data: details }));
  vi.stubGlobal('chrome', { runtime: { sendMessage } });
  renderCards(document, result, 'id', 'fixture');
  await vi.waitFor(() => expect(document.querySelector('img')).not.toBeNull());
  renderCards(document, result, 'id', 'fixture');
  expect(sendMessage).toHaveBeenCalledTimes(1);
  expect(document.querySelector('script')).toBeNull();
  const actions = document.querySelector<HTMLElement>('.poster-actions')!;
  expect([...actions.children].map((entry) => entry.getAttribute('title'))).toEqual(['Ver detalhes do filme', 'Ir para a página do filme']);
  expect(actions.querySelector('a')?.getAttribute('href')).toBe('https://letterboxd.com/film/film/');
  const detailsButton = actions.querySelector('button')!;
  detailsButton.click();
  const panel = document.querySelector<HTMLElement>('.film-details')!;
  expect(panel.hidden).toBe(false);
  expect(document.activeElement).toBe(panel);
  expect(detailsButton.getAttribute('aria-expanded')).toBe('true');
  document.querySelector('img')!.dispatchEvent(new Event('error'));
  expect(document.querySelector('.poster-fallback')!.textContent).toBe('Pôster indisponível');
});
it.each([
  { poster: [20, 100, 100, 110], width: 260, left: '0px', top: '116px', cap: '196px' },
  { poster: [508, 245, 100, 120], width: 260, left: '-160px', top: '-186px', cap: '231px' },
  { poster: [20, 125, 90, 180], width: 260, left: '96px', top: '0px', cap: '404px' },
  { poster: [280, 125, 90, 180], width: 300, left: '0px', top: '-117px', cap: '111px' },
])('encaixa o painel na área disponível do iframe (%j)', ({ poster, width, left, top, cap }) => {
  document.body.innerHTML = '<div class="movie-card"><div class="film-details"></div></div>';
  const card = document.querySelector<HTMLElement>('.movie-card')!;
  const panel = document.querySelector<HTMLElement>('.film-details')!;
  vi.spyOn(document.documentElement, 'clientWidth', 'get').mockReturnValue(620);
  vi.spyOn(document.documentElement, 'clientHeight', 'get').mockReturnValue(420);
  vi.spyOn(card, 'getBoundingClientRect').mockReturnValue(new DOMRect(...poster));
  vi.spyOn(panel, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, width, 180));
  positionDetails(panel);
  expect(panel.style.left).toBe(left);
  expect(panel.style.top).toBe(top);
  expect(panel.style.maxHeight).toBe(cap);
});
it('reaproveita o mesmo elemento de imagem ao voltar à página anterior', async () => {
  document.body.innerHTML = '<ol id="recommendations"></ol>';
  const sendMessage = vi.fn(async () => ({ ok: true, data: details }));
  vi.stubGlobal('chrome', { runtime: { sendMessage } });
  renderCards(document, result, 'id', 'fixture', 'ranking');
  await vi.waitFor(() => expect(document.querySelector('img')).not.toBeNull());
  const firstPoster = document.querySelector('img');
  const secondPage = { ...result, recommendations: [{ id: 'other', title: 'Outro filme', year: 2001 }] };
  renderCards(document, secondPage, 'id', 'fixture', 'ranking');
  await vi.waitFor(() => expect(document.querySelector('img')).not.toBeNull());

  renderCards(document, result, 'id', 'fixture', 'ranking');
  expect(document.querySelector('img')).toBe(firstPoster);
  expect(sendMessage).toHaveBeenCalledTimes(2);
});

it('tenta novamente se o TMDB falhar ao abrir um ranking salvo', async () => {
  vi.useFakeTimers();
  document.body.innerHTML = '<ol id="recommendations"></ol>';
  const sendMessage = vi.fn()
    .mockResolvedValueOnce({ ok: true, data: { ...details, poster_url: null, retryable: true } })
    .mockResolvedValueOnce({ ok: true, data: details });
  vi.stubGlobal('chrome', { runtime: { sendMessage } });
  renderCards(document, result, 'saved', 'fixture', 'ranking');
  expect(document.querySelector('.poster-fallback')?.textContent).toBe('Carregando pôster…');
  await vi.advanceTimersByTimeAsync(500);
  expect(document.querySelector('img')?.src).toBe(details.poster_url);
  expect(sendMessage.mock.calls.map(([message]) => message.type)).toEqual(['DETAILS', 'DETAILS']);
});
it('não deixa detalhes atrasados reaparecerem após trocar de perfil', async () => {
  document.body.innerHTML = '<ol id="recommendations"></ol>';
  let finish!: (data: unknown) => void;
  vi.stubGlobal('chrome', { runtime: { sendMessage: () => new Promise((resolve) => { finish = resolve; }) } });
  renderCards(document, result, 'old');
  renderCards(document, null, 'new');
  finish({ ok: true, data: {} });
  await Promise.resolve();
  expect(document.getElementById('recommendations')!.children).toHaveLength(0);
});
