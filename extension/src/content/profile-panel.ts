import { profileFromUrl } from '../collection/paths';
import { updateLatestDiary } from './diary';

const views = new WeakMap<Document, { name: string; cleanup: () => void }>();
export function mountProfilePanel(doc = document, href = location.href): void {
  const name = profileFromUrl(href);
  const header = doc.querySelector<HTMLElement>('.profile-header');
  const owner = header?.getAttribute('data-person') ?? doc.body.dataset.owner;
  const previous = views.get(doc);
  if (previous?.name === name && owner?.toLowerCase() === name && doc.getElementById('recomendai-tab')) return;
  previous?.cleanup(); views.delete(doc);
  if (!name || !header || owner?.toLowerCase() !== name) return;
  const profile = name;
  const nav = header.querySelector('ul.navlist');
  if (!nav) return;
  const network = [...nav.querySelectorAll<HTMLAnchorElement>('a')].find((a) => a.textContent?.trim() === 'Network' || a.getAttribute('href') === `/${name}/following/`);
  const after = network?.closest('li');
  if (!after || !network) return;

  // Use the site's actual element types and classes. Do not apply a separate
  // font, padding, baseline or green text to this navigation item.
  const item = after.cloneNode(false) as HTMLElement;
  item.removeAttribute('id'); item.classList.remove('-active', 'selected', 'js-page-network');
  item.dataset.recomendaiNav = 'true';
  const link = network.cloneNode(false) as HTMLAnchorElement;
  link.id = 'recomendai-tab'; link.textContent = 'RecomendAI'; link.href = '#recomendai';
  link.removeAttribute('style'); link.removeAttribute('target'); link.removeAttribute('aria-current');
  link.title = 'Recomendações neste perfil';
  item.append(link); after.after(item);

  const boundary = header.closest('.content-wrap') ?? header.closest('#content') ?? header.parentElement!;
  let branch: Element = header;
  const originals: { node: HTMLElement; display: string; priority: string }[] = [];
  while (branch !== boundary) {
    for (let node = branch.nextElementSibling; node; node = node.nextElementSibling) {
      if (node instanceof HTMLElement && !['SCRIPT', 'STYLE', 'TEMPLATE'].includes(node.tagName)) originals.push({ node, display: node.style.getPropertyValue('display'), priority: node.style.getPropertyPriority('display') });
    }
    if (!branch.parentElement || branch.parentElement === boundary) break;
    branch = branch.parentElement;
  }
  const host = doc.createElement('section'); host.id = 'recomendai-view'; host.hidden = true;
  host.setAttribute('aria-label', `Recomendações para ${name}`);
  const frame = doc.createElement('iframe'); frame.title = `RecomendAI — ${name}`;
  frame.style.cssText = 'display:block;width:100%;height:600px;border:0;background:transparent';
  host.append(frame); branch.after(host);
  const selected = [...nav.children].filter((node) => node !== item).map((node) => ({ node, classes: node.className }));
  const currentLinks = [...nav.querySelectorAll('a')].filter((node) => node !== link).map((node) => ({ node, value: node.getAttribute('aria-current') }));
  const win = doc.defaultView!;
  let embedToken: string | undefined;
  let panelPort: MessagePort | undefined;
  const extensionOrigin = chrome.runtime.getURL('').replace(/\/$/, '');
  function restore() {
    panelPort?.close();
    panelPort = undefined;
    embedToken = undefined;
    if (!host.hidden) frame.removeAttribute('src');
    host.hidden = true;
    for (const { node, display, priority } of originals) {
      if (display) node.style.setProperty('display', display, priority); else node.style.removeProperty('display');
    }
    for (const entry of selected) entry.node.className = entry.classes;
    for (const { node, value } of currentLinks) {
      if (value === null) node.removeAttribute('aria-current'); else node.setAttribute('aria-current', value);
    }
    item.classList.remove('-active', 'selected'); link.removeAttribute('aria-current');
  }
  function show() {
    for (const { node } of originals) node.style.setProperty('display', 'none', 'important');
    for (const { node } of selected) node.classList.remove('-active', 'selected');
    for (const { node } of currentLinks) node.removeAttribute('aria-current');
    item.classList.add('-active'); link.setAttribute('aria-current', 'page'); host.hidden = false;
    if (!embedToken) {
      embedToken = crypto.randomUUID();
      frame.src = chrome.runtime.getURL(`dashboard.html?profile=${encodeURIComponent(profile)}&embedded=1&embedToken=${encodeURIComponent(embedToken)}`);
      void updateLatestDiary(profile);
    }
  }
  link.addEventListener('click', (event) => {
    event.preventDefault();
    if (win.location.hash !== '#recomendai') win.history.pushState(null, '', '#recomendai');
    show(); frame.focus();
  });
  const route = () => win.location.hash === '#recomendai' ? show() : restore();
  win.addEventListener('popstate', route); win.addEventListener('hashchange', route);
  const resize = (event: MessageEvent) => {
    // Chromium can hide MessageEvent.source across extension/isolated worlds.
    // Validate the extension origin and this view's token instead of requiring it.
    if (!host.hidden && embedToken && event.origin === extensionOrigin && event.data?.token === embedToken &&
        event.data?.type === 'RECOMENDAI_HEIGHT' && Number.isFinite(event.data.height)) {
      // Use the port offered by the dashboard itself. The iframe's window
      // can change origin during navigation, even after a height message.
      panelPort ??= event.ports[0];
      frame.style.height = `${Math.max(450, Math.min(20000, event.data.height))}px`;
    }
  };
  win.addEventListener('message', resize);
  const dismissDetails = () => {
    panelPort?.postMessage({ type: 'RECOMENDAI_DISMISS_DETAILS' });
  };
  doc.addEventListener('click', dismissDetails);
  views.set(doc, { name, cleanup: () => {
    restore(); host.remove(); item.remove();
    win.removeEventListener('popstate', route); win.removeEventListener('hashchange', route); win.removeEventListener('message', resize);
    doc.removeEventListener('click', dismissDetails);
  } });
  route();
}
