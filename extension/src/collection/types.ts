export interface Film {
  url: string;
  title: string;
  year: number | null;
  rating: number | null;
}
export interface FilmPage {
  path: string;
  expected: number;
  films: Film[];
  next: string | null;
}
export type Status = 'collecting' | 'paused' | 'challenge' | 'ready' | 'error' | 'cancelled';
export interface Job {
  id: string;
  username: string;
  tabId: number;
  status: Status;
  startedAt: number;
  collectedAt?: number;
  lastWatched?: Pick<Film, "title" | "year">;
  expiresAt: number;
  timeoutAt: number | null;
  path: string;
  pages: string[];
  expected: number | null;
  films: Record<string, Film>;
  acceptedWatched: number;
  acceptedRatings: number;
  challengePath: string | null;
  code: string | null;
  navigation: 'automatic' | 'manual';
  api?: { requestId: string | null; startedAt: number; error: string | null; result: import('../api/recommendations').Result | null };
}
export class CollectionError extends Error {}
