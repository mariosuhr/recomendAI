import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { acceptPage } from '../src/collection/state';
import type { Job, FilmPage } from '../src/collection/types';

const id = 'extension-fixture';
const base = `chrome-extension://${id}/dashboard.html`;
const panel = { id, url: base };
const KEY = 'recomendai.collection.v1';
type Listener = (msg: unknown, sender: unknown, respond: (reply: any) => void) => boolean;
let listener: Listener;
let store: Record<string, unknown>;
let fake: any;
let disk: Record<string, unknown>;
let onAlarm: (alarm: { name: string; scheduledTime: number }) => void;
function source(path = '/fixture/films/', tabId = 42) {
  return { id, frameId: 0, url: 'https://letterboxd.com' + path, tab: { id: tabId } };
}
function send(msg: unknown, sender: unknown = panel): Promise<any> {
  return new Promise((resolve) => listener(msg, sender, resolve));
}
const first: FilmPage = { path: '/fixture/films/', expected: 2, next: '/fixture/films/page/2/', films: [
  { url: 'https://letterboxd.com/film/a/', title: 'A', year: 2001, rating: 4.5 },
] };
async function start() {
  return (await send({ type: 'START', username: 'fixture' })).data.id;
}
async function worker() {
  await import('../src/background/index');
}
beforeEach(async () => {
  vi.resetModules(); store = {}; disk = {};
  fake = {
    runtime: { id, getURL: (path: string) => `chrome-extension://${id}/${path}`,
      onMessage: { addListener: (fn: Listener) => { listener = fn; } } },
    storage: { local: {
      get: vi.fn(async (key: string) => ({ [key]: structuredClone(disk[key]) })),
      set: vi.fn(async (value: object) => { Object.assign(disk, structuredClone(value)); }),
      remove: vi.fn(async (key: string) => { delete disk[key]; }),
    }, session: {
      get: vi.fn(async () => structuredClone(store)),
      set: vi.fn(async (value: object) => { Object.assign(store, structuredClone(value)); }),
      remove: vi.fn(async (key: string) => { delete store[key]; }),
    } },
    tabs: { create: vi.fn(async () => ({ id: 42 })), update: vi.fn(async () => undefined),
      remove: vi.fn(async () => undefined),
      sendMessage: vi.fn(async () => ({ received: true, url: 'https://letterboxd.com/fixture/films/' })),
      onRemoved: { addListener: vi.fn() } },
    action: { onClicked: { addListener: vi.fn() } },
    alarms: { create: vi.fn(async () => undefined), clear: vi.fn(async () => undefined), onAlarm: { addListener: (fn: typeof onAlarm) => { onAlarm = fn; } } },
  };
  vi.stubGlobal('chrome', fake);
  await worker();
});
afterEach(() => { vi.useRealTimers(); });
describe('coordenação da extensão', () => {
  it('recupera depois de perder a sessão somente a coleta do perfil consultado', async () => {
    const jobId = await start();
    await send({ type: 'PAGE', jobId, page: { ...first, expected: 1, next: null } }, source());
    store = {};
    vi.resetModules(); await worker();
    const context = await send({ type: 'DIARY_CONTEXT', profile: 'fixture' }, source('/fixture/watchlist/', 7));
    expect(context.data).toEqual({ jobId });
    const diary = { type: 'LATEST_DIARY', profile: 'fixture', jobId, entry: { title: 'Mais recente', year: 2020 } };
    expect((await send(diary, source('/other/diary/', 7))).ok).toBe(false);
    await send(diary, source('/fixture/watchlist/', 7));
    expect((await send({ type: 'DIARY_CONTEXT', profile: 'fixture' }, source('/fixture/watchlist/', 7))).data).toBeNull();
    expect((await send({ type: 'STATUS', profile: 'outro' })).data).toBeNull();
    expect((await send({ type: 'STATUS', profile: 'fixture' })).data).toMatchObject({
      id: jobId, username: 'fixture', status: 'ready', collectedAt: expect.any(Number), lastWatched: { title: 'Mais recente', year: 2020 },
    });
    await send({ type: 'CANCEL', profile: 'fixture', jobId });
    expect((await send({ type: 'STATUS', profile: 'fixture' })).data).toBeNull();
  });
  it('gera recomendações somente após conclusão, preserva a coleta em erro e permite tentar o envio novamente', async () => {
    const jobId = await start();
    const fetcher = vi.fn(async () => { throw new Error('offline'); });
    vi.stubGlobal('fetch', fetcher);
    expect((await send({ type: 'RECOMMEND', jobId, options: { profile: 'mainstream', limit: 10 } })).ok).toBe(false);
    expect(fetcher).not.toHaveBeenCalled();
    await send({ type: 'PAGE', jobId, page: { ...first, expected: 1, next: null } }, source());
    const failed = await send({ type: 'RECOMMEND', jobId, options: { profile: 'mainstream', limit: 10 } });
    expect(failed.data.api.error).toBe('API_UNAVAILABLE');
    expect(Object.keys((store[KEY] as Job).films)).toHaveLength(1);
    fetcher.mockImplementation(async () => ({ ok: true, json: async () => ({ model_version: 'fixture', recommendations: [], warnings: [],
      diagnostics: { movies_matched: 1, ratings_used: 1, watched_collected: 1, ratings_found: 1 } }) }) as any);
    const success = await send({ type: 'RECOMMEND', jobId, options: { profile: 'mainstream', limit: 10 } });
    expect(success.data.api.result.model_version).toBe('fixture');
  });
  it('descarta resposta tardia se o usuário cancelar durante o envio', async () => {
    const jobId = await start();
    await send({ type: 'PAGE', jobId, page: { ...first, expected: 1, next: null } }, source());
    let finish!: (value: unknown) => void;
    const fetcher = vi.fn(() => new Promise((resolve) => { finish = resolve; }));
    vi.stubGlobal('fetch', fetcher);
    const pending = send({ type: 'RECOMMEND', jobId, options: { profile: 'mainstream', limit: 10 } });
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalled());
    await send({ type: 'CANCEL', jobId });
    finish({ ok: true, json: async () => ({ model_version: 'fixture', recommendations: [], warnings: [],
      diagnostics: { movies_matched: 1, ratings_used: 1, watched_collected: 1, ratings_found: 1 } }) });
    expect((await pending).data).toBeNull();
    expect(store[KEY]).toBeUndefined();
  });
  it('inicia outro perfil após concluir, limpa o histórico anterior e fecha só a aba antiga', async () => {
    const jobId = await start();
    await send({ type: 'PAGE', jobId, page: { ...first, expected: 1, next: null } }, source());
    fake.tabs.create.mockResolvedValueOnce({ id: 43 });
    const result = await send({ type: 'START', jobId, username: 'outro' });
    expect(result.data).toMatchObject({ username: 'outro', status: 'collecting', watched: 0, ratings: 0, pages: 0 });
    expect((store[KEY] as Job).films).toEqual({});
    expect(fake.tabs.remove).toHaveBeenCalledWith(42);
    expect(fake.tabs.update).toHaveBeenLastCalledWith(43, { url: 'https://letterboxd.com/outro/films/' });
    expect((await send({ type: 'START', jobId, username: 'terceiro' })).ok).toBe(false);
  });
  it('preserva a coleta pronta se o novo perfil for inválido ou a nova aba falhar', async () => {
    const jobId = await start();
    await send({ type: 'PAGE', jobId, page: { ...first, expected: 1, next: null } }, source());
    const snapshot = structuredClone(store[KEY]);
    expect((await send({ type: 'START', jobId, username: 'https://invalid/' })).ok).toBe(false);
    expect(store[KEY]).toEqual(snapshot);
    fake.tabs.create.mockResolvedValueOnce({ id: 43 });
    fake.tabs.update.mockRejectedValueOnce(new Error('navigation failed'));
    expect((await send({ type: 'START', jobId, username: 'outro' })).ok).toBe(false);
    expect(store[KEY]).toEqual(snapshot);
    expect(fake.tabs.remove).toHaveBeenCalledWith(43);
    expect(fake.tabs.remove).not.toHaveBeenCalledWith(42);
  });
  it('não inicia a partir de outra página ou frame e valida a aba coletora', async () => {
    expect((await send({ type: 'START', username: 'fixture' }, { id, url: 'https://evil.test/' })).ok).toBe(false);
    const jobId = await start();
    expect(fake.tabs.create).toHaveBeenCalledTimes(1);
    expect((await send({ type: 'PAGE', jobId, page: first }, source('/fixture/films/', 9))).ok).toBe(false);
    expect((store[KEY] as Job).pages).toEqual([]);
    expect((await send({ type: 'PAGE', jobId, page: first }, { ...source(), frameId: 1 })).ok).toBe(false);
  });
  it('aceita o painel aberto em uma aba da própria extensão', async () => {
    const reply = await send({ type: 'START', username: 'fixture' }, { ...panel, tab: { id: 7 } });
    expect(reply.ok).toBe(true);
    expect(reply.data.status).toBe('collecting');
  });
  it('restaura detalhes de um ranking salvo após reiniciar sem repetir a chamada à API', async () => {
    const jobId = await start();
    await send({ type: 'PAGE', jobId, page: { ...first, expected: 1, next: null } }, source());
    const poster = 'https://image.tmdb.org/t/p/w500/poster.jpg';
    const fetcher = vi.fn(async (url: string) => ({ ok: true, json: async () => url.endsWith('/fixture-film')
      ? { title: 'Filme', poster_url: poster }
      : { model_version: 'fixture', recommendations: [{ id: 'fixture-film', title: 'Filme', year: 2000 }], warnings: [],
        diagnostics: { movies_matched: 1, ratings_used: 1, watched_collected: 1, ratings_found: 1 } } }));
    vi.stubGlobal('fetch', fetcher);
    await send({ type: 'RECOMMEND', jobId, profile: 'fixture', options: { profile: 'mainstream', limit: 10 } });
    const message = { type: 'DETAILS', jobId, profile: 'fixture', slug: 'fixture-film' };
    expect((await send(message)).data.poster_url).toBe(poster);

    store = {};
    vi.resetModules(); await worker();
    const restored = await send({ type: 'STATUS', profile: 'fixture' });
    expect(restored.data.api.result.recommendations[0].id).toBe(message.slug);
    expect((await send({ ...message, jobId: restored.data.id })).data.poster_url).toBe(poster);
    expect((await send({ ...message, profile: 'other' })).ok).toBe(false);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });
  it('persiste antes de navegar e continua após reconstruir o service worker', async () => {
    const jobId = await start();
    fake.tabs.update.mockImplementation(async () => {
      expect((store[KEY] as Job).pages).toHaveLength(1);
    });
    await send({ type: 'PAGE', jobId, page: first }, source());
    expect(fake.tabs.update).toHaveBeenLastCalledWith(42, { url: 'https://letterboxd.com/fixture/films/page/2/' });
    vi.resetModules(); await worker();
    const next = { path: '/fixture/films/page/2/', expected: 2, next: null,
      films: [{ url: 'https://letterboxd.com/film/b/', title: 'B', year: null, rating: null }] };
    const result = await send({ type: 'PAGE', jobId, page: next }, source(next.path));
    expect(result.data).toMatchObject({ status: 'ready', watched: 2, ratings: 1 });
    expect(result.data.films).toBeUndefined();
  });
  it('retoma uma coleta pausada pela versão antiga e avança automaticamente', async () => {
    const jobId = await start();
    const pending = acceptPage(store[KEY] as Job, { ...first, expected: 3 }, Date.now());
    store[KEY] = { ...pending, status: 'paused', navigation: 'manual' };
    const reply = await send({ type: 'RESUME', jobId });
    expect(reply.ok).toBe(true);
    expect(fake.tabs.update).toHaveBeenLastCalledWith(42, { url: 'https://letterboxd.com/fixture/films/page/2/' });

    const second: FilmPage = {
      path: '/fixture/films/page/2/', expected: 3, next: '/fixture/films/page/3/',
      films: [{ url: 'https://letterboxd.com/film/b/', title: 'B', year: null, rating: null }],
    };
    const result = await send({ type: 'PAGE', jobId, page: second }, source(second.path));
    expect(result.data).toMatchObject({ status: 'collecting', pages: 2, watched: 2 });
    expect(fake.tabs.update).toHaveBeenLastCalledWith(42, { url: 'https://letterboxd.com/fixture/films/page/3/' });
  });
  it('retoma uma página já carregada sem navegar novamente', async () => {
    const jobId = await start();
    await send({ type: 'PAUSE', jobId });
    fake.tabs.update.mockClear();
    await send({ type: 'RESUME', jobId });
    expect(fake.tabs.sendMessage).toHaveBeenCalled();
    expect(fake.tabs.update).not.toHaveBeenCalled();
  });
  it('descarta o parcial em bloqueio repetido e apaga dados ao encerrar', async () => {
    const jobId = await start();
    await send({ type: 'PAGE', jobId, page: first }, source());
    const sender = source('/fixture/films/page/2/');
    expect((await send({ type: 'BLOCKED', jobId }, sender)).data.status).toBe('challenge');
    expect((await send({ type: 'BLOCKED', jobId }, sender)).data).toMatchObject({ status: 'error', watched: 1, ratings: 1 });
    expect((store[KEY] as Job).films).toEqual({});
    await send({ type: 'CANCEL', jobId });
    expect(store[KEY]).toBeUndefined();
    expect(fake.tabs.remove).toHaveBeenCalledWith(42);
  });
  it('não continua se não conseguir salvar o checkpoint', async () => {
    const jobId = await start();
    fake.tabs.update.mockClear();
    fake.storage.session.set.mockRejectedValueOnce(new Error('quota'));
    await send({ type: 'PAGE', jobId, page: first }, source());
    expect(fake.tabs.update).not.toHaveBeenCalled();
    expect((store[KEY] as Job).status).toBe('error');
    expect((store[KEY] as Job).films).toEqual({});
  });
  it('ignora o prazo antigo após avançar uma página, mas aplica o prazo atual após reconstruir o worker', async () => {
    vi.useFakeTimers();
    const jobId = await start();
    const oldDeadline = (store[KEY] as Job).timeoutAt!;
    vi.setSystemTime(Date.now() + 1000);
    await send({ type: 'PAGE', jobId, page: first }, source());
    const deadline = (store[KEY] as Job).timeoutAt!;
    expect(deadline).toBeGreaterThan(oldDeadline);
    vi.resetModules(); await worker();
    vi.setSystemTime(oldDeadline);
    onAlarm({ name: 'recomendai.page-timeout', scheduledTime: oldDeadline });
    expect((await send({ type: 'STATUS' })).data.status).toBe('collecting');
    vi.setSystemTime(deadline);
    onAlarm({ name: 'recomendai.page-timeout', scheduledTime: deadline });
    expect((await send({ type: 'STATUS' })).data).toMatchObject({ status: 'error', code: 'SOURCE_TIMEOUT', watched: 1 });
    expect((store[KEY] as Job).films).toEqual({});
  });
  it('ignora alarmes disparados antes da pausa e aplica novo prazo ao retomar', async () => {
    vi.useFakeTimers();
    const jobId = await start();
    const deadline = (store[KEY] as Job).timeoutAt!;
    await send({ type: 'PAUSE', jobId });
    vi.setSystemTime(deadline);
    onAlarm({ name: 'recomendai.page-timeout', scheduledTime: deadline });
    expect((await send({ type: 'STATUS' })).data.status).toBe('paused');
    await send({ type: 'RESUME', jobId });
    expect((store[KEY] as Job).timeoutAt).toBeGreaterThan(deadline);
  });
  it('não deixa um painel antigo cancelar a coleta atual', async () => {
    const jobId = await start();
    expect((await send({ type: 'CANCEL', jobId: 'outro-id' })).ok).toBe(false);
    expect((store[KEY] as Job).id).toBe(jobId);
    expect(fake.tabs.remove).not.toHaveBeenCalled();
  });
  it('expira os dados inclusive quando o prazo vence durante uma pausa', async () => {
    vi.useFakeTimers();
    const jobId = await start();
    await send({ type: 'PAUSE', jobId });
    const expiresAt = (store[KEY] as Job).expiresAt;
    vi.setSystemTime(expiresAt);
    onAlarm({ name: 'recomendai.expiry', scheduledTime: expiresAt });
    expect((await send({ type: 'STATUS' })).data).toBeNull();
    expect(store[KEY]).toBeUndefined();
  });
});
