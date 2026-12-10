import html from '../dashboard.html?raw';
import { beforeEach, describe, expect, it, vi } from 'vitest';

beforeEach(() => {
  vi.resetModules();
  document.body.innerHTML = new DOMParser().parseFromString(
    html, 'text/html',
  ).body.innerHTML;
});
describe('novo perfil depois da conclusão', () => {
  it('exibe cinco páginas e troca os filmes sem solicitar outra recomendação', async () => {
    const recommendations = Array.from({ length: 10 }, (_, i) => ({ id: `filme-${i + 1}`, title: `Filme ${i + 1}`, year: 2000 }));
    const sendMessage = vi.fn(async (message: { type: string }) => {
      if (message.type === 'GENRES') return { ok: true, data: [] };
      if (message.type === 'DETAILS') return { ok: false };
      return { ok: true, data: { id: 'job', username: 'fixture', status: 'ready', api: { startedAt: 10, result: {
        model_version: 'fixture', pageSize: 2, recommendations, warnings: [], diagnostics: { ratings_used: 2, movies_matched: 2 },
      } } } };
    });
    vi.stubGlobal('chrome', { runtime: { sendMessage }, storage: { onChanged: { addListener: vi.fn() } } });
    await import('../src/ui/dashboard');
    await vi.waitFor(() => expect(document.querySelector('#result-count')!.textContent).toBe('1–2 de 10 filmes'));
    const pager = document.getElementById('recommend-pagination')!;
    expect(pager.querySelectorAll('[aria-label^="Página "]')).toHaveLength(5);
    pager.querySelector<HTMLButtonElement>('[aria-label="Página 5"]')!.click();
    expect(document.querySelector('#result-count')!.textContent).toBe('9–10 de 10 filmes');
    expect([...document.querySelectorAll('.poster-caption')].map(el => el.textContent)).toEqual(['Filme 9 (2000)', 'Filme 10 (2000)']);
    expect(pager.querySelector('[aria-current="page"]')?.textContent).toBe('5');
    expect(pager.querySelector<HTMLButtonElement>('[data-control="next"]')!.disabled).toBe(true);
    expect(sendMessage).not.toHaveBeenCalledWith(expect.objectContaining({ type: 'RECOMMEND' }));
  });
  it('indica carregamento e seleciona vários gêneros por cliques, sem Ctrl', async () => {
    let finish!: (reply: unknown) => void;
    const ready = { id: 'job', username: 'fixture', status: 'ready', pages: 1, watched: 1, ratings: 1, expected: 1 };
    const sendMessage = vi.fn((msg: any) => msg.type === 'GENRES' ? new Promise((resolve) => { finish = resolve; }) : Promise.resolve({ ok: true, data: ready }));
    vi.stubGlobal('chrome', { runtime: { sendMessage }, storage: { onChanged: { addListener: vi.fn() } } });
    await import('../src/ui/dashboard');
    await vi.waitFor(() => expect(document.getElementById('genres')!.getAttribute('aria-busy')).toBe('true'));
    expect(document.getElementById('genres-status')!.textContent).toBe('Carregando gêneros…');
    await vi.waitFor(() => expect(finish).toBeDefined());
    finish({ ok: true, data: ['Drama', 'Comedy'] });
    await vi.waitFor(() => expect(document.querySelectorAll('#genres button')).toHaveLength(2));
    const chips = document.querySelectorAll<HTMLButtonElement>('#genres button');
    chips[0]!.click(); chips[1]!.click();
    expect(document.querySelectorAll('#genres button[aria-pressed=true]')).toHaveLength(2);
    document.getElementById('recommend')!.dispatchEvent(new Event('submit', { cancelable: true }));
    await vi.waitFor(() => expect(sendMessage).toHaveBeenCalledWith(expect.objectContaining({ type: 'RECOMMEND', options: { profile: 'mainstream', limit: 10, exclude_concerts: true, exclude_extras: true, genres: ['Drama', 'Comedy'] } })));
    document.getElementById('clear-genres')!.click();
    expect(document.querySelectorAll('#genres button[aria-pressed=true]')).toHaveLength(0);
    expect(document.getElementById('genres-help')!.textContent).toContain('Todos os gêneros');
  });
  it('começa compacto, revela progresso na coleta e só carrega gêneros quando os dados estão completos', async () => {
    let status: string | null = null;
    const sendMessage = vi.fn(async (msg: any) => ({ ok: true, data: msg.type === 'GENRES' ? ['Drama', 'Comedy'] : status ? {
      id: 'job', username: 'fixture', status, pages: 1, watched: 1, ratings: 1, expected: 1,
    } : null }));
    let changed!: () => void;
    vi.stubGlobal('chrome', { runtime: { sendMessage }, storage: { onChanged: { addListener: (callback: any) => { changed = () => callback({}, 'session'); } } } });
    await import('../src/ui/dashboard');
    await vi.waitFor(() => expect(sendMessage).toHaveBeenCalled());
    expect(document.getElementById('progress-section')!.hidden).toBe(true);
    expect(document.getElementById('recommend-section')!.hidden).toBe(true);
    expect(sendMessage).not.toHaveBeenCalledWith({ type: 'GENRES' });
    status = 'collecting'; changed();
    await vi.waitFor(() => expect(document.getElementById('progress-section')!.hidden).toBe(false));
    expect(document.getElementById('recommend-section')!.hidden).toBe(true);
    status = 'ready'; changed();
    await vi.waitFor(() => expect(document.querySelectorAll('#genres button')).toHaveLength(2));
    expect(document.getElementById('recommend-section')!.hidden).toBe(false);
    expect(document.getElementById('load-genres')!.hidden).toBe(true);
  });
  it('envia somente por ação explícita e mostra o resultado vinculado ao perfil', async () => {
    const collected = { id: 'id', username: 'fixture', status: 'ready', pages: 1, watched: 1, ratings: 1, expected: 1 };
    const sendMessage = vi.fn(async (message: any) => ({ ok: true, data: message.type === 'STATUS' ? collected : {
      ...collected, api: { requestId: null, error: null, result: { model_version: 'fixture-model', warnings: [
        'Há recomendações com pontuações fora da escala de 0,5 a 5.',
        'Metadados necessários aos filtros estão ausentes em parte do catálogo.',
        'Há filmes importados que não puderam ser identificados com segurança; consulte diagnostics.unmatched.',
        'Poucas avaliações com suporte no treino.',
      ],
        recommendations: [{ id: 'safe-film', title: '<script>texto</script>', year: 2000 }],
        diagnostics: { ratings_used: 1, movies_matched: 1 } } },
    } }));
    vi.stubGlobal('chrome', { runtime: { sendMessage }, storage: { onChanged: { addListener: vi.fn() } } });
    await import('../src/ui/dashboard');
    await vi.waitFor(() => expect((document.getElementById('recommend-button') as HTMLButtonElement).disabled).toBe(false));
    const help = document.querySelector<HTMLButtonElement>('[aria-describedby="extras-help"]')!;
    expect(help.type).toBe('button');
    expect(document.getElementById('extras-help')?.textContent).toContain('Alguns extras podem passar');
    help.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    expect(help.parentElement?.hasAttribute('data-help-dismissed')).toBe(true);
    help.dispatchEvent(new Event('focus'));
    expect(help.parentElement?.hasAttribute('data-help-dismissed')).toBe(false);
    expect(sendMessage).not.toHaveBeenCalledWith(expect.objectContaining({ type: 'RECOMMEND' }));
    document.querySelector<HTMLSelectElement>('#concerts')!.value = 'false';
    document.querySelector<HTMLInputElement>('#min-runtime')!.value = '0';
    document.getElementById('recommend')!.dispatchEvent(new Event('submit', { cancelable: true }));
    await vi.waitFor(() => expect(document.getElementById('api-status')!.textContent).toContain('Recomendações para fixture'));
    expect(document.getElementById('api-status')!.textContent).not.toContain('fixture-model');
    expect(document.getElementById('warnings')!.textContent).toBe('Poucas avaliações com suporte no treino.');
    expect(sendMessage).toHaveBeenCalledWith({ type: 'RECOMMEND', jobId: 'id', options: { profile: 'mainstream', limit: 10, min_runtime_minutes: 0, exclude_concerts: false, exclude_extras: true } });
    expect(document.querySelector('.poster-caption')!.textContent).toBe('<script>texto</script> (2000)');
    const detail = document.querySelector<HTMLButtonElement>('.poster-details')!;
    detail.click();
    const panel = document.querySelector<HTMLElement>('.film-details')!;
    expect(panel.hidden).toBe(false);
    document.getElementById('recommend-title')!.click();
    expect(panel.hidden).toBe(true);
    detail.click();
    panel.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    expect(detail.getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(detail);
    expect(document.querySelector('#recommendations script')).toBeNull();
    expect(document.querySelector('#recommendations a')!.getAttribute('href')).toBe('https://letterboxd.com/film/safe-film/');
  });
  it.each(['ready', 'error', 'collecting'])('habilita um novo envio somente em estado terminal: %s', async (status) => {
    const sendMessage = vi.fn(async (message: any) => ({ ok: true, data: message.type === 'STATUS'
      ? { id: 'anterior', username: 'fixture', status, pages: 2, watched: 144, ratings: 136, expected: 144 }
      : { id: 'nova', username: message.username, status: 'collecting', pages: 0, watched: 0, ratings: 0, expected: null } }));
    vi.stubGlobal('chrome', {
      runtime: { sendMessage }, storage: { onChanged: { addListener: vi.fn() } },
    });
    await import('../src/ui/dashboard');
    await vi.waitFor(() => expect(document.getElementById('profile')!.textContent).toBe('fixture'));
    const input = document.getElementById('username') as HTMLInputElement;
    const button = document.getElementById('start-button') as HTMLButtonElement;
    expect(document.querySelector('#start select')).toBeNull();
    expect(input.disabled).toBe(status === 'collecting');
    expect(button.disabled).toBe(status === 'collecting');
    if (status !== 'collecting') {
      input.value = 'outro';
      document.getElementById('start')!.dispatchEvent(new Event('submit', { cancelable: true }));
      await vi.waitFor(() => expect(document.getElementById('profile')!.textContent).toBe('outro'));
      expect(sendMessage).toHaveBeenLastCalledWith({ type: 'START', jobId: undefined, profile: 'outro', username: 'outro' });
      expect(button.disabled).toBe(true);
    }
  });
});
