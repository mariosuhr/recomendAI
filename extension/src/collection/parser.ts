import { BASE, filmPath } from './paths';
import { CollectionError, type Film, type FilmPage } from './types';

export function isChallenge(doc: Document): boolean {
  return /just a moment|checking your browser|um momento/i.test(doc.title) ||
    !!doc.querySelector('#challenge-form, #challenge-running, script#cf-chl-script') ||
    [...doc.scripts].some((s) => s.textContent?.includes('_cf_chl_opt'));
}

export function parseLatestDiary(doc: Document, name: string): Pick<Film, 'title' | 'year'> | null {
  const owner = doc.body?.dataset.owner ?? doc.querySelector('.profile-header[data-person]')?.getAttribute('data-person');
  if (owner?.toLowerCase() !== name || isChallenge(doc)) return null;

  const isDiaryFilm = new RegExp(`^/(?:${name}/)?film/[a-zA-Z0-9-]+/(?:[1-9][0-9]*/)?$`, 'i');
  const rows = doc.querySelectorAll('#diary-table tbody tr.diary-entry-row');
  for (const row of rows) {
    const mode = row.querySelector('.col-mode, .td-mode');
    if (row.matches('[data-policy-code]:not([data-policy-code="public"])') ||
        row.querySelector('[data-policy-code]:not([data-policy-code="public"]), .policy-icon.-you, .policy-icon.-friends') ||
        (mode?.firstElementChild && !mode.querySelector('[data-policy-code="public"]'))) continue;

    const production = row.querySelector('.col-production, .td-film-details') ?? row;
    const link = [...production.querySelectorAll<HTMLAnchorElement>('a[href]')]
      .find((anchor) => isDiaryFilm.test(anchor.getAttribute('href') ?? ''));
    const poster = production.querySelector('[data-item-slug]');
    const fullTitle = link?.textContent?.trim() || poster?.getAttribute('data-item-full-display-name')?.trim() ||
      poster?.getAttribute('data-item-name')?.trim() || link?.querySelector('img[alt]')?.getAttribute('alt')?.trim();
    if (!fullTitle) return null;

    const titleAndYear = fullTitle.match(/^(.+) \(([1-9][0-9]{3})\)$/);
    const title = titleAndYear?.[1] ?? fullTitle;
    const year = row.querySelector('.col-releaseyear, .td-released')?.textContent?.trim() || titleAndYear?.[2];
    if (title.length > 512) return null;
    return { title, year: year && /^[1-9][0-9]{3}$/.test(year) ? Number(year) : null };
  }
  return null;
}
function fail(code = 'SOURCE_LAYOUT_CHANGED'): never { throw new CollectionError(code); }
export function parsePage(doc: Document, url: string, name: string): FilmPage {
  if (isChallenge(doc)) fail('SOURCE_BLOCKED');
  const path = filmPath(url, name, true);
  const owner = doc.body?.dataset.owner ?? doc.querySelector('.profile-header[data-person]')?.getAttribute('data-person');
  if (owner?.toLowerCase() !== name) fail();
  const heading = doc.querySelector('h1.section-heading');
  const counts = new Set<number>();
  for (const el of [heading, ...doc.querySelectorAll('h1.section-heading *')]) {
    if (!el) continue;
    for (const attr of ['title', 'data-original-title', 'data-bs-original-title', 'aria-label']) {
      const match = el.getAttribute(attr)?.match(/^([0-9][0-9,\s]*)\s+films?$/i);
      if (match) counts.add(Number(match[1]!.replace(/[,\s]/g, '')));
    }
  }
  if (counts.size !== 1) fail();
  const expected = [...counts][0]!;
  if (!Number.isSafeInteger(expected) || expected > 100_000) fail('SOURCE_LIMIT_EXCEEDED');
  const grids = doc.querySelectorAll('ul.grid');
  if (grids.length !== 1) fail();
  const films = [...grids[0]!.children].map((item) => {
    const poster = item.querySelector('[data-item-slug]');
    const viewing = item.querySelector('.poster-viewingdata[data-item-uid]');
    if (!viewing) fail();
    // A private or friends-only indicator cannot be exported as public data.
    if (item.querySelector('.policy-icon.-you, .policy-icon.-friends, [data-policy-code="you"], [data-policy-code="friends"]')) fail('SOURCE_PRIVATE_DATA');
    const links = [...item.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')!)
      .filter((href) => /^\/film\/[a-zA-Z0-9-]+\/$/.test(href));
    const slug = poster?.getAttribute('data-item-slug');
    const declaredLink = poster?.getAttribute('data-item-link');
    const link = declaredLink ?? links[0];
    if (!link || !/^\/film\/[a-zA-Z0-9-]+\/$/.test(link)) fail();
    if (slug && link !== `/film/${slug}/`) fail();
    if (links.some((candidate) => candidate !== link)) fail();
    const fullName = poster?.getAttribute('data-item-name') ?? poster?.getAttribute('data-item-full-display-name') ??
      item.querySelector('img[alt]')?.getAttribute('alt');
    if (!fullName?.trim() || fullName.length > 520) fail();
    const match = fullName.match(/^(.+) \(([1-9][0-9]{3})\)$/);
    const title = (match?.[1] ?? fullName).trim();
    if (title.length > 512) fail();
    const stars = viewing.querySelectorAll('.rating');
    let rating = null;
    if (stars.length) {
      const values = stars[0]!.className.match(/\brated-([0-9]+)\b/g);
      if (stars.length !== 1 || values?.length !== 1) fail();
      const value = Number(values[0]!.slice(6));
      if (!Number.isInteger(value) || value < 1 || value > 10) fail();
      rating = value / 2;
    }
    return { url: BASE + link, title, year: match ? Number(match[2]) : null, rating };
  });
  if (films.length > 1000 || (expected > 0 && films.length === 0)) fail('SOURCE_INCOMPLETE');
  const nextLinks = doc.querySelectorAll('.pagination a.next');
  if (nextLinks.length > 1) fail();
  const nextHref = nextLinks[0]?.getAttribute('href');
  if (nextLinks.length && !nextHref) fail();
  return { path, expected, films, next: nextHref ? filmPath(nextHref, name) : null };
}
