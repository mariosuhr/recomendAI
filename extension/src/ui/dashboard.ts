import './dashboard.css';
import type { summary } from '../collection/state';
import { dismissDetails, positionDetails, renderCards } from './cards';

type Summary = ReturnType<typeof summary>;
let current: Summary = null;
let recommendationPage = 1;
let rankingKey: string | null = null;
const query = new URLSearchParams(location.search);
const name = query.get('profile')?.toLowerCase();
const profileFromPage = name && /^[a-z0-9_]{1,40}$/.test(name) ? name : undefined;
const embedded = query.get('embedded') === '1';
const embedToken = query.get('embedToken');
const technicalWarningPrefixes = [
  'Há recomendações com pontuações fora da escala',
  'Metadados necessários aos filtros estão ausentes',
  'Há filmes importados que não puderam ser identificados com segurança',
];
function selectedProfile() {
  return profileFromPage && embedded ? profileFromPage :
    element<HTMLInputElement>('username').value.trim().toLowerCase() || profileFromPage;
}

let busy = false;
let genresState: 'idle' | 'loading' | 'ready' | 'error' = 'idle';
const selectedGenres = new Set<string>();
let collapsedJob: string | undefined;
function updateGenreSelection() {
  for (const chip of element('genres').querySelectorAll<HTMLButtonElement>('button')) {
    chip.setAttribute('aria-pressed', String(selectedGenres.has(chip.value)));
  }
  element('clear-genres').hidden = selectedGenres.size === 0;
  element('genres-help').textContent = selectedGenres.size
    ? `${selectedGenres.size} selecionado(s): ${[...selectedGenres].join(', ')}. Os filmes podem pertencer a qualquer um deles.`
    : 'Todos os gêneros. Clique nas opções para selecionar um ou vários.';
}
function element<T extends HTMLElement>(id: string) { return document.getElementById(id)! as T; }
const messages: Record<string, string> = {
  collecting: 'Coletando as páginas na aba dedicada…', paused: 'Coleta pausada. Continuar lê a próxima página sem refazer as já aceitas.',
  challenge: 'Verificação de segurança. Abra a aba de coleta e confirme manualmente uma vez. Se a página já carregou, clique em Continuar.',
  ready: 'Coleta completa: paginação encerrada e total de filmes conferido. Você pode baixar o diagnóstico ou iniciar outro perfil. A nova coleta apaga os dados anteriores.',
  error: 'Coleta interrompida. O histórico parcial foi descartado. Confira o motivo abaixo.',
};
const errors: Record<string, string> = {
  SOURCE_BLOCKED: 'A verificação se repetiu. Encerre esta tentativa; não continue marcando o desafio.',
  SOURCE_LAYOUT_CHANGED: 'O conteúdo da página não foi reconhecido. Precisamos conferir o extrator no DOM real.',
  SOURCE_COUNT_MISMATCH: 'A quantidade de filmes não corresponde ao total anunciado.',
  SOURCE_COUNT_CHANGED: 'O total do perfil mudou durante a coleta. Inicie uma nova tentativa.',
  SOURCE_PRIVATE_DATA: 'A página indica dados privados. A prova coleta somente informações públicas.',
  SOURCE_TIMEOUT: 'A página não foi validada em dois minutos. A coleta foi interrompida.',
  SOURCE_BUSY: 'Encerre a coleta atual antes de iniciar outra.',
  COLLECTOR_CLOSED: 'A aba dedicada foi fechada antes de concluir.',
  COLLECTOR_UNAVAILABLE: 'A aba de coleta não está disponível. Encerre e tente novamente.',
  PROFILE_STORAGE_FAILED: 'Não foi possível salvar a coleta. Apague dados antigos de outro perfil e tente novamente.',
  INVALID_USERNAME: 'Informe somente o usuário, sem link.',
  API_UNAVAILABLE: 'Não foi possível acessar a API. A coleta foi preservada; tente gerar novamente.',
  API_TIMEOUT: 'A API demorou para responder. A coleta foi preservada; tente gerar novamente.',
  UPLOAD_TOO_LARGE: 'O histórico excede o limite de 4 MB. Nenhum filme foi removido para reduzir o envio.',
  NO_RATINGS: 'O perfil não tem notas públicas suficientes para enviar ao modelo.',
  API_INVALID_RESPONSE: 'A resposta da API não foi reconhecida. Tente novamente mais tarde.',
  API_BUSY: 'Já existe uma geração de recomendações em andamento.',
  INVALID_FILTERS: 'Confira o perfil e a quantidade entre 1 e 50.',
};
async function command(type: string, extra: Record<string, unknown> = {}) {
  const profile = selectedProfile();
  const reply = await chrome.runtime.sendMessage({ type, jobId: current?.id, ...(profile ? { profile } : {}), ...extra });
  if (!reply?.ok) throw new Error(reply?.code ?? 'EXTENSION_UNAVAILABLE');
  return reply.data as Summary;
}
function render(data: Summary) {
  const profile = selectedProfile();
  if (profile && data?.username !== profile) data = null;
  current = data;
  const saved = element('saved-profile');
  saved.hidden = !data?.collectedAt;
  if (data?.collectedAt) {
    const date = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' }).format(data.collectedAt);
    element('collected-at').textContent = date;
    const film = data.lastWatched;
    element('last-watched').textContent = film
      ? film.title + (film.year ? ` (${film.year})` : '')
      : 'Sem registro público disponível';
  }
  if (data?.status === 'ready' && collapsedJob !== data.id) { element<HTMLDetailsElement>('collection-controls').open = false; collapsedJob = data.id; }
  else if (!data || ['collecting', 'paused', 'challenge', 'error'].includes(data.status)) element<HTMLDetailsElement>('collection-controls').open = true;
  element('status').textContent = data ? messages[data.status] ?? data.status : 'Nenhuma coleta ativa. Os dados podem ter expirado ou sido removidos.';
  element('progress-section').hidden = !data;
  element('recommend-section').hidden = data?.status !== 'ready';
  element('challenge-help').hidden = data?.status !== 'challenge' && data?.code !== 'SOURCE_BLOCKED';
  if (data?.status === 'ready' && genresState === 'idle') void loadGenres();
  element('profile').textContent = data?.username ?? '—';
  element('pages').textContent = String(data?.pages ?? 0);
  element('watched').textContent = data ? `${data.watched} / ${data.expected ?? 'total ainda não lido'}` : '0';
  element('ratings').textContent = String(data?.ratings ?? 0);
  element('error').textContent = data?.code ? errors[data.code] ?? (data.code === 'MANUAL_CONFIRMATION' ? '' : data.code) : '';
  const running = !!data && ['collecting', 'paused', 'challenge'].includes(data.status);
  element<HTMLButtonElement>('start-button').disabled = busy || running;
  element('start-button').textContent = data?.collectedAt ? 'Atualizar dados' : 'Iniciar coleta de dados';
  element<HTMLInputElement>('username').disabled = busy || running;
  element<HTMLButtonElement>('show').hidden = !data || data.tabId === -1;
  element<HTMLSelectElement>('navigation').disabled = busy || running;
  element<HTMLButtonElement>('pause').disabled = busy || data?.status !== 'collecting';
  element<HTMLButtonElement>('resume').disabled = busy || !data || !['paused', 'challenge'].includes(data.status);
  for (const id of ['show', 'cancel', 'report']) element<HTMLButtonElement>(id).disabled = busy || !data;
  element<HTMLButtonElement>('recommend-button').disabled = busy || data?.status !== 'ready' || !!data.api?.requestId;
  element('recommend-button').textContent = data?.api?.requestId ? 'Gerando recomendações…' : 'Gerar recomendações';
  const api = data?.api;
  element('api-status').textContent = api?.error ? errors[api.error] ?? `A API não concluiu o envio (${api.error}). A coleta está preservada.`
    : api?.requestId ? 'Enviando o histórico completo e preparando recomendações…'
    : api?.result ? `Recomendações para ${data?.username}. ${api.result.diagnostics.ratings_used} notas usadas e ${api.result.diagnostics.movies_matched} filmes identificados.` : '';
  element('warnings').replaceChildren();
  for (const warning of api?.result?.warnings ?? []) {
    if (technicalWarningPrefixes.some((prefix) => warning.startsWith(prefix))) continue;
    const li = document.createElement('li'); li.textContent = warning; element('warnings').append(li);
  }
  renderRanking(data);
  element('empty-state').hidden = !!api?.result || !!api?.requestId;
  element('empty-title').textContent = data?.status === 'ready' ? 'Tudo pronto para recomendar.' : data?.status === 'collecting' ? 'Montando seu perfil…' : 'Seu próximo filme começa aqui.';
  element('empty-copy').textContent = data?.status === 'ready' ? 'Escolha os filtros na coluna ao lado e clique em Gerar recomendações.' : data?.status === 'collecting' ? 'Acompanhe a coleta na coluna ao lado. Os filmes aparecem aqui após a geração.' : 'Importe as avaliações do perfil pelos controles ao lado. Depois, escolha os filtros e gere suas recomendações.';
  if (data) {
    element('profile-home').textContent = data.username;
    element<HTMLAnchorElement>('profile-home').href = `https://letterboxd.com/${data.username}/`;
  }
  if (api?.result && !api.result.recommendations.length) element('api-status').textContent += ' Nenhum candidato encontrado com estes filtros.';
}
function renderRanking(data: Summary, focusControl?: string) {
  const ranking = data?.api?.result;
  const key = ranking ? `${data.id}:${data.api?.startedAt}` : null;
  if (key !== rankingKey) {
    recommendationPage = 1;
    rankingKey = key;
  }
  const total = ranking?.recommendations.length ?? 0;
  // Older saved rankings were returned as a single page.
  const pageSize = ranking?.pageSize ?? (total || 1);
  const pageCount = Math.ceil(total / pageSize);
  const start = (recommendationPage - 1) * pageSize;
  const grid = element<HTMLOListElement>('recommendations');
  grid.start = start + 1;
  renderCards(document, ranking ? { ...ranking, recommendations: ranking.recommendations.slice(start, start + pageSize) } : null, data?.id, data?.username, key);
  element('result-count').textContent = ranking
    ? total > 0 ? `${start + 1}–${Math.min(start + pageSize, total)} de ${total} filmes` : '0 filmes'
    : '';
  element('page-status').textContent = pageCount > 1 ? `Página ${recommendationPage} de ${pageCount}` : '';

  const pagination = element('recommend-pagination');
  pagination.hidden = pageCount < 2;
  const controlsKey = `${pageCount}:${recommendationPage}`;
  if (pagination.dataset.controlsKey === controlsKey) return;
  pagination.dataset.controlsKey = controlsKey;
  pagination.replaceChildren();
  if (pageCount < 2) return;

  function control(label: string, page: number, id: string, disabled = false) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.dataset.control = id;
    button.disabled = disabled;
    if (id === String(page)) {
      button.setAttribute('aria-label', `Página ${page}`);
      if (page === recommendationPage) button.setAttribute('aria-current', 'page');
    }
    button.addEventListener('click', () => {
      recommendationPage = page;
      renderRanking(current, id);
    });
    pagination.append(button);
  }
  control('Anterior', recommendationPage - 1, 'previous', recommendationPage === 1);
  for (let page = 1; page <= pageCount; page++) control(String(page), page, String(page));
  control('Próxima', recommendationPage + 1, 'next', recommendationPage === pageCount);
  if (focusControl) {
    (pagination.querySelector<HTMLButtonElement>(`[data-control="${focusControl}"]:not(:disabled)`) ??
      pagination.querySelector<HTMLButtonElement>('[aria-current="page"]'))?.focus();
  }
}
async function run(type: string, extra: Record<string, unknown> = {}) {
  if (busy) return;
  busy = true;
  render(current);
  try { render(await command(type, extra)); }
  catch (error) { element('error').textContent = errors[(error as Error).message] ?? 'Não foi possível concluir a ação. Reabra o painel da extensão.'; }
  finally { busy = false; renderControls(); }
}
function renderControls() {
  // Keep an action error visible while restoring controls.
  const text = element('error').textContent;
  render(current);
  if (text) element('error').textContent = text;
}
if (embedded) {
  document.documentElement.classList.add('embedded');
  const main = document.querySelector('main')!;
  const height = (port?: MessagePort) => {
    const style = getComputedStyle(main);
    window.parent.postMessage({ type: 'RECOMENDAI_HEIGHT', token: embedToken, height: main.offsetHeight + parseFloat(style.marginTop || '0') + parseFloat(style.marginBottom || '0') + 16 }, 'https://letterboxd.com', port ? [port] : []);
  };
  if (embedToken && window.parent !== window) {
    const channel = new MessageChannel();
    channel.port1.onmessage = (event) => {
      if (event.data?.type === 'RECOMENDAI_DISMISS_DETAILS') dismissDetails(document);
    };
    height(channel.port2);
    new ResizeObserver(() => height()).observe(main);
  }
}
if (name && /^[a-zA-Z0-9_]{1,40}$/.test(name)) {
  element('profile-home').textContent = name;
  element<HTMLAnchorElement>('profile-home').href = `https://letterboxd.com/${name}/`;
}

if (profileFromPage) {
  const input = element<HTMLInputElement>('username');
  input.value = profileFromPage;
  input.readOnly = embedded;
}
element('username').addEventListener('change', () => { void refresh(); });
element<HTMLFormElement>('start').addEventListener('submit', (event) => {
  event.preventDefault();
  void run('START', { username: element<HTMLInputElement>('username').value, navigation: element<HTMLSelectElement>('navigation').value });
});
element<HTMLFormElement>('recommend').addEventListener('submit', (event) => {
  event.preventDefault();
  const filters: Record<string, unknown> = {
    profile: 'mainstream',
    limit: Number(element<HTMLInputElement>('recommend-limit').value),
    exclude_concerts: element<HTMLSelectElement>('concerts').value === 'true',
    exclude_extras: element<HTMLSelectElement>('extras').value === 'true',
  };
  const genres = [...selectedGenres];
  if (genres.length) filters.genres = genres;
  for (const [id, key] of [['min-runtime', 'min_runtime_minutes'], ['min-ratings', 'min_letterboxd_ratings'], ['max-ratings', 'max_letterboxd_ratings']] as const) {
    const input = element<HTMLInputElement>(id); if (input.value !== '') filters[key] = Number(input.value);
  }
  void run('RECOMMEND', { options: filters });
});
async function loadGenres() {
  if (genresState === 'loading' || genresState === 'ready') return;
  genresState = 'loading';
  element('genres-status').hidden = false;
  element('genres-status').textContent = 'Carregando gêneros…';
  element('genres').setAttribute('aria-busy', 'true');
  const button = element<HTMLButtonElement>('load-genres'); button.disabled = true;
  try {
    const response = await chrome.runtime.sendMessage({ type: 'GENRES' });
    if (!response?.ok) throw new Error('genres');
    const container = element('genres');
    container.replaceChildren();
    for (const genre of response.data as string[]) {
      const chip = document.createElement('button'); chip.type = 'button'; chip.value = genre; chip.textContent = genre;
      chip.setAttribute('aria-pressed', String(selectedGenres.has(genre)));
      chip.addEventListener('click', () => {
        if (selectedGenres.has(genre)) selectedGenres.delete(genre); else selectedGenres.add(genre);
        updateGenreSelection();
      });
      container.append(chip);
    }
    genresState = 'ready';
    element('genres-status').textContent = `${response.data.length} gêneros disponíveis. Selecione com um clique.`;
    updateGenreSelection();
    element('genres-error').textContent = '';
    button.hidden = true;
  } catch { genresState = 'error'; button.hidden = false; element('genres-status').textContent = 'Gêneros indisponíveis.'; element('genres-error').textContent = 'Não foi possível carregar os gêneros. Tente novamente ou gere sem esse filtro.'; }
  finally { button.disabled = false; element('genres').setAttribute('aria-busy', 'false'); }
}
element('load-genres').addEventListener('click', () => { void loadGenres(); });
element('clear-genres').addEventListener('click', () => { selectedGenres.clear(); updateGenreSelection(); });
for (const [id, type] of [['show', 'SHOW_TAB'], ['pause', 'PAUSE'], ['resume', 'RESUME'], ['cancel', 'CANCEL']] as const) {
  element(id).addEventListener('click', () => { void run(type); });
}
element('report').addEventListener('click', () => {
  if (!current) return;
  const report = { version: chrome.runtime.getManifest().version, date: new Date().toISOString(),
    status: current.status, code: current.code, pages: current.pages, watched: current.watched,
    ratings: current.ratings, expected: current.expected, navigation: current.navigation,
    durationSeconds: Math.round((Date.now() - current.startedAt) / 1000), historyIncluded: false };
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2) + '\n'], { type: 'application/json' }));
  const anchor = document.createElement('a');
  anchor.href = url; anchor.download = 'recomendai-diagnostico.json'; anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
async function refresh() {
  if (busy) return;
  try {
    const profile = selectedProfile();
    const data = await command('STATUS');
    if (profile === selectedProfile() && !busy) render(data);
  }
  catch { element('error').textContent = 'Extensão indisponível. Reabra este painel após recarregar a extensão.'; }
}
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'session' || (area === 'local' && Object.keys(changes).some((key) => key.startsWith('recomendai.profile.v1.')))) void refresh();
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(); });
void refresh();

window.addEventListener('resize', () => {
  const panel = document.querySelector<HTMLElement>('.film-details:not([hidden])');
  if (panel) positionDetails(panel);
});
document.addEventListener('click', (event) => {
  if (event.target instanceof Element && !event.target.closest('.film-details, .poster-actions')) dismissDetails(document);
});
const filterLabels = document.querySelectorAll('.filter-label');
for (const label of filterLabels) {
  const help = label.querySelector('.filter-help')!;
  const reopen = () => label.removeAttribute('data-help-dismissed');
  help.addEventListener('pointerenter', reopen);
  help.addEventListener('focus', reopen);
  help.addEventListener('click', reopen);
}
document.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return;
  dismissDetails(document, true);
  for (const label of filterLabels) label.setAttribute('data-help-dismissed', '');
});
