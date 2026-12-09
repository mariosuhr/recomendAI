import type { Result } from '../api/recommendations';
import type { Details } from '../api/metadata';

type Film = Result['recommendations'][number];
type Card = ReturnType<typeof createCard> & { state: 'idle' | 'loading' | 'ready' | 'failed' };
type View = { key: string; current: Card[]; pages: Map<string, Card[]>; pending: number };
type DetailsReply = { ok: true; data: Details } | { ok: false; code?: string };
const views = new WeakMap<HTMLElement, View>();
const MAX_PENDING_DETAILS = 3;

function actionIcon(doc: Document, pathData: string) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = doc.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const path = doc.createElementNS(ns, 'path');
  path.setAttribute('d', pathData);
  svg.append(path);
  return svg;
}

function letterboxdLink(doc: Document, href: string, label: string) {
  const link = doc.createElement('a');
  link.href = href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.textContent = label;
  return link;
}

function createCard(doc: Document, container: HTMLElement, film: Film) {
  const card = doc.createElement('li'); card.className = 'movie-card';
  const picture = doc.createElement('div'); picture.className = 'poster-fallback'; picture.textContent = 'Carregando pôster…';
  const slug = encodeURIComponent(film.id);
  const filmUrl = `https://letterboxd.com/film/${slug}/`;
  const label = film.title + (film.year ? ` (${film.year})` : '');
  const title = letterboxdLink(doc, filmUrl, '');
  title.className = 'poster-link'; title.setAttribute('aria-label', label);
  title.append(picture);

  const caption = doc.createElement('span'); caption.className = 'poster-caption'; caption.textContent = label;
  caption.setAttribute('aria-hidden', 'true'); // The linked poster already has the same accessible name.
  const open = doc.createElement('button'); open.type = 'button'; open.title = 'Ver detalhes do filme';
  open.className = 'poster-details'; open.setAttribute('aria-label', `Ver detalhes de ${film.title}`);
  open.setAttribute('aria-expanded', 'false');
  open.append(actionIcon(doc, 'M12 11v5m0-8h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z'));
  const info = doc.createElement('div'); info.hidden = true;
  info.className = 'film-details'; info.textContent = 'Carregando detalhes…';
  info.tabIndex = -1;
  info.id = `poster-details-${slug}`;
  info.setAttribute('aria-label', `Detalhes de ${film.title}`);
  info.setAttribute('role', 'region');
  open.setAttribute('aria-controls', info.id);
  open.addEventListener('click', () => {
    const opening = info.hidden;
    dismissDetails(container);
    if (!opening) return;
    info.hidden = false;
    open.setAttribute('aria-expanded', 'true');
    positionDetails(info);
    info.focus({ preventScroll: true });
  });
  const filmPage = letterboxdLink(doc, filmUrl, '');
  filmPage.title = 'Ir para a página do filme';
  filmPage.setAttribute('aria-label', `Abrir ${film.title} no Letterboxd (nova aba)`);
  filmPage.append(actionIcon(doc, 'M13 5h6v6m0-6-9 9m7-1v5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1h5'));
  const actions = doc.createElement('div'); actions.className = 'poster-actions';
  actions.append(open, filmPage);
  const frame = doc.createElement('div'); frame.className = 'poster-frame';
  frame.append(title, caption, actions);
  card.append(frame, info);
  return { film, card, picture, info };
}

function showDetails(doc: Document, entry: Card, details: Details) {
  entry.picture.textContent = 'Pôster indisponível';
  if (details.poster_url) {
    const img = doc.createElement('img');
    img.alt = `Pôster de ${entry.film.title}`;
    img.referrerPolicy = 'no-referrer';
    img.loading = 'lazy';
    img.decoding = 'async';
    img.addEventListener('error', () => {
      entry.picture.textContent = 'Pôster indisponível';
      entry.state = 'failed';
    }, { once: true });
    img.src = details.poster_url;
    entry.picture.replaceChildren(img);
  }
  const note = doc.createElement('p'); note.className = 'hint';
  note.textContent = [details.runtime_minutes ? `${details.runtime_minutes} min` : '', details.letterboxd_rating !== null ? `Letterboxd ${details.letterboxd_rating.toFixed(1)}/5 · snapshot 2026` : '', details.tmdb_rating !== null ? `TMDB ${details.tmdb_rating.toFixed(1)}/10` : ''].filter(Boolean).join(' · ');
  entry.info.replaceChildren(note);
  for (const text of [details.overview ?? 'Sinopse indisponível.', details.directors.length ? `Direção: ${details.directors.join(', ')}` : '', details.cast.length ? `Elenco: ${details.cast.slice(0, 10).join(', ')}` : '', details.genres.join(', ')]) {
    if (text) { const p = doc.createElement('p'); p.textContent = text; entry.info.append(p); }
  }
  if (!entry.info.hidden) positionDetails(entry.info);
}

export function positionDetails(panel: HTMLElement) {
  const card = panel.parentElement;
  const { clientWidth, clientHeight } = panel.ownerDocument.documentElement;
  if (!card || !clientWidth || !clientHeight) return;

  const margin = 8;
  const gap = 6;
  const viewportWidth = clientWidth - 2 * margin;
  const viewportHeight = clientHeight - 2 * margin;
  panel.style.maxWidth = `${viewportWidth}px`;
  panel.style.maxHeight = 'none';

  const anchor = card.getBoundingClientRect();
  const { width, height } = panel.getBoundingClientRect();
  const below = clientHeight - margin - anchor.bottom - gap;
  const above = anchor.top - gap - margin;
  const right = clientWidth - margin - anchor.right - gap;
  const left = anchor.left - gap - margin;
  const clamp = (value: number, max: number) => Math.max(margin, Math.min(value, max));
  let x: number;
  let y: number;
  let maxHeight: number;

  if (height > below && height > above && width <= Math.max(left, right)) {
    x = width <= right ? anchor.right + gap : anchor.left - gap - width;
    maxHeight = viewportHeight;
    y = anchor.top;
  } else {
    const opensAbove = height > below && (height <= above || above > below);
    x = anchor.left + width <= clientWidth - margin ? anchor.left : anchor.right - width;
    const available = opensAbove ? above : below;
    maxHeight = available > 0 ? available : viewportHeight;
    y = opensAbove ? anchor.top - gap - Math.min(height, maxHeight) : anchor.bottom + gap;
  }

  panel.style.left = `${clamp(x, clientWidth - margin - width) - anchor.left}px`;
  panel.style.top = `${clamp(y, clientHeight - margin - Math.min(height, maxHeight)) - anchor.top}px`;
  panel.style.maxHeight = `${maxHeight}px`;
}

export function renderCards(root: Document | ShadowRoot, value: Result | null, jobId: string | undefined, profile?: string, rankingKey?: string | null) {
  const container = root.getElementById('recommendations')!;
  if (!value || !jobId) {
    views.delete(container);
    container.replaceChildren();
    return;
  }

  const key = JSON.stringify([jobId, profile, rankingKey]);
  const saved = views.get(container);
  const view: View = saved?.key === key ? saved : { key, current: [], pages: new Map(), pending: 0 };
  views.set(container, view);
  const doc = container.ownerDocument;
  const page = JSON.stringify(value.recommendations);
  let entries = view.pages.get(page);
  if (!entries) {
    entries = value.recommendations.map((film) => ({ ...createCard(doc, container, film), state: 'idle' }));
    view.pages.set(page, entries);
  }
  if (view.current === entries) return;

  dismissDetails(container);
  view.current = entries;
  for (const entry of entries) {
    if (entry.state === 'failed') entry.state = 'idle';
  }
  container.replaceChildren(...entries.map(({ card }) => card));

  async function load(entry: Card) {
    entry.state = 'loading';
    entry.picture.textContent = 'Carregando pôster…';
    entry.info.textContent = 'Carregando detalhes…';
    view.pending++;
    const unavailable = { ok: false, code: 'API_UNAVAILABLE' } as const;
    const request = async (): Promise<DetailsReply> => {
      try {
        return await chrome.runtime.sendMessage({ type: 'DETAILS', jobId, ...(profile ? { profile } : {}), slug: entry.film.id }) ?? unavailable;
      } catch { return unavailable; }
    };
    const retryable = (reply: DetailsReply) => reply.ok ? !!reply.data.retryable :
      reply.code === 'API_UNAVAILABLE' || /^API_HTTP_(429|5\d\d)$/.test(reply.code ?? '');
    try {
      let reply = await request();
      if (retryable(reply) && views.get(container) === view && view.current.includes(entry)) {
        await new Promise((resolve) => setTimeout(resolve, 500));
        if (views.get(container) === view && view.current.includes(entry)) {
          const retry = await request();
          if (retry.ok || !reply.ok) reply = retry;
        }
      }
      if (views.get(container) !== view) return;
      if (!reply.ok) throw new Error('metadata');
      showDetails(doc, entry, reply.data);
      entry.state = retryable(reply) ? 'failed' : 'ready';
    } catch {
      entry.picture.textContent = 'Pôster indisponível';
      entry.info.textContent = 'Detalhes indisponíveis no momento. Você pode abrir o filme no Letterboxd.';
      entry.state = 'failed';
      if (!entry.info.hidden) positionDetails(entry.info);
    } finally {
      view.pending--;
      fillSlots();
    }
  }

  function fillSlots() {
    if (views.get(container) !== view) return;
    for (const entry of view.current) {
      if (view.pending >= MAX_PENDING_DETAILS) break;
      if (entry.state === 'idle') void load(entry);
    }
  }
  fillSlots();
}

export function dismissDetails(root: ParentNode, restoreFocus = false) {
  for (const panel of root.querySelectorAll<HTMLElement>('.film-details:not([hidden])')) {
    const open = panel.parentElement?.querySelector<HTMLButtonElement>('.poster-details');
    if (restoreFocus && panel.contains(panel.ownerDocument.activeElement)) open?.focus();
    panel.hidden = true;
    open?.setAttribute('aria-expanded', 'false');
  }
}
