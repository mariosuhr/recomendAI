import { Injectable } from '@angular/core';

export interface DiscoverySettings {
  limit: number;
  profile: 'mainstream' | 'unrestricted';
  min_runtime_minutes: number;
  min_letterboxd_ratings: number;
  max_letterboxd_ratings: number | null;
  exclude_concerts: boolean;
  exclude_extras: boolean;
  genres: string[];
}
export interface DiscoveryProfile {
  name: string;
  settings: DiscoverySettings;
}
const STORAGE_KEY = 'recomendai.discovery-profiles.v1';

function validSettings(value: unknown): value is DiscoverySettings {
  if (!value || typeof value !== 'object') return false;
  const s = value as Record<string, unknown>;
  const integer = (n: unknown, min: number, max: number): n is number =>
    typeof n === 'number' && Number.isInteger(n) && n >= min && n <= max;
  return (
    (s['profile'] === 'mainstream' || s['profile'] === 'unrestricted') &&
    integer(s['limit'], 1, 50) &&
    integer(s['min_runtime_minutes'], 0, 600) &&
    integer(s['min_letterboxd_ratings'], 0, 1_000_000_000) &&
    (s['max_letterboxd_ratings'] === null ||
      integer(s['max_letterboxd_ratings'], s['min_letterboxd_ratings'], 1_000_000_000)) &&
    typeof s['exclude_concerts'] === 'boolean' &&
    typeof s['exclude_extras'] === 'boolean' &&
    Array.isArray(s['genres']) &&
    s['genres'].length <= 50 &&
    s['genres'].every((g) => typeof g === 'string' && g.length > 0 && g.length <= 100)
  );
}

@Injectable({ providedIn: 'root' })
export class DiscoveryProfiles {
  read(): DiscoveryProfile[] {
    try {
      const data: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
      if (!Array.isArray(data)) return [];
      return data
        .filter(
          (p): p is DiscoveryProfile =>
            p &&
            typeof p.name === 'string' &&
            p.name.trim().length > 0 &&
            p.name.length <= 40 &&
            validSettings(p.settings),
        )
        .slice(0, 20);
    } catch {
      return [];
    }
  }
  write(profiles: DiscoveryProfile[]): void {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(profiles));
  }
}
