export function item(slug = 'fixture-film', rating: number | null = 9, mutated = false) {
  const poster = mutated
    ? `<a href="/film/${slug}/"><img alt="Filme &amp; exemplo (2001)"></a>`
    : `<div data-item-slug="${slug}" data-item-link="/film/${slug}/" data-item-name="Filme &amp; exemplo (2001)"></div>`;
  return `<li class="griditem">${poster}<p class="poster-viewingdata" data-item-uid="film:1">${rating === null ? '' : `<span class="rating rated-${rating}">stars</span>`}</p></li>`;
}
export function page(items = item(), count = 1, next: string | null = null, mutated = false) {
  return `<html><head><title>Filmes</title></head><body data-owner="fixture"><h1 class="section-heading"><span ${mutated ? 'data-original-title' : 'title'}="${count} films">Watched</span></h1><ul class="grid">${items}</ul><div class="pagination">${next ? `<a class="next" href="${next}">Older</a>` : '<span class="next">Older</span>'}</div></body></html>`;
}
export const doc = (html: string) => new DOMParser().parseFromString(html, 'text/html');
