import { inject, Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
export interface Movie {
  id: string;
  title: string;
  year: number | null;
  score: number;
  estimated_rating: number;
  fallback: boolean;
  letterboxd_url?: string;
}
export interface Details {
  id: string;
  title: string;
  year: number | null;
  poster_url: string | null;
  backdrop_url: string | null;
  overview: string | null;
  original_title: string | null;
  genres: string[];
  runtime_minutes: number | null;
  directors: { name: string }[];
  cast: { name: string; character?: string }[];
  countries: string[];
  languages: string[];
  tmdb_rating: number | null;
  tmdb_vote_count: number | null;
  letterboxd_rating: number | null;
  letterboxd_rating_count: number | null;
  metadata_status: 'local' | 'tmdb' | 'cached' | 'unavailable';
  tmdb_url: string | null;
}
export interface Result {
  model_version: string;
  recommendations: Movie[];
  warnings: string[];
  diagnostics: {
    watched_collected: number;
    ratings_found: number;
    movies_matched: number;
    ratings_used: number;
    personalization_ratio?: number;
    unmatched: { title: string; year: number | null; reason: string }[];
  };
  filters?: { candidate_unseen: number } | null;
}
export interface ImportSource {
  id: string;
  label: string;
}
export const LETTERBOXD: ImportSource = { id: 'letterboxd', label: 'Letterboxd' };
@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  recommend(body: FormData) {
    return this.http.post<Result>('/api/v1/recommendations', body);
  }
  genres() {
    return this.http.get<string[]>('/api/v1/genres');
  }
  details(id: string) {
    return this.http.get<Details>('/api/v1/movies/' + encodeURIComponent(id));
  }
}
