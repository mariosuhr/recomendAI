import { CollectionError } from './types';

export const BASE = 'https://letterboxd.com';
export function username(value: string): string {
  const name = value.trim().toLowerCase();
  if (!/^[a-z0-9_]{1,40}$/.test(name)) throw new CollectionError('INVALID_USERNAME');
  return name;
}
export function filmPath(link: string, name: string, transientQuery = false): string {
  const url = new URL(link, BASE);
  if (url.origin !== BASE || url.username || url.password || url.hash ||
      (!transientQuery && url.search) ||
      !new RegExp(`^/${username(name)}/films/(?:page/[1-9][0-9]*/)?$`).test(url.pathname)) {
    throw new CollectionError('UNSAFE_PAGE');
  }
  return url.pathname;
}
export function profileFromUrl(link: string): string | null {
  try {
    const url = new URL(link);
    const match = url.pathname.match(/^\/([a-zA-Z0-9_]{1,40})\/(?:(?:films|watchlist|diary|reviews|lists|likes|following|followers|activity|tags)(?:\/[a-zA-Z0-9_-]+)*\/)?$/);
    return url.origin === BASE && match ? username(match[1]!) : null;
  } catch { return null; }
}
