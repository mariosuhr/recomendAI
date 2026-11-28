"""Local metadata plus optional TMDB enrichment; never receives user history."""

from functools import lru_cache
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
import httpx


@lru_cache(maxsize=1)
def load_index(path):
    return json.loads(path.read_text()) if path.exists() else {}


class MovieDetails:
    def __init__(self):
        path = Path(os.getenv("MOVIE_INDEX", ".data/movie-index.json"))
        self.index = load_index(path)
        self.token = os.getenv("TMDB_READ_ACCESS_TOKEN", "").strip()
        self.cache = Path(os.getenv("TMDB_CACHE", ".cache/tmdb.sqlite3"))
        self.slots = threading.BoundedSemaphore(4)

    def _cached(self, slug):
        try:
            with sqlite3.connect(self.cache) as db:
                row = db.execute(
                    "SELECT payload FROM movies WHERE slug=? AND expires>?", (slug, time.time())
                ).fetchone()
                payload = json.loads(row[0]) if row else None
                return payload if isinstance(payload, dict) else None
        except (sqlite3.Error, OSError, json.JSONDecodeError):
            return None

    def _save(self, slug, value):
        try:
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(self.cache) as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS movies (slug TEXT PRIMARY KEY, payload TEXT, expires REAL)"
                )
                db.execute("DELETE FROM movies WHERE expires<?", (time.time(),))
                db.execute(
                    "INSERT OR REPLACE INTO movies VALUES (?,?,?)",
                    (slug, json.dumps(value), time.time() + 7 * 86400),
                )
        except (sqlite3.Error, OSError):
            pass  # Cache failure must not hide recommendations.

    def get(self, slug, local):
        base = {**local, **self.index.get(slug, {})}
        result = {
            "id": slug,
            "title": local["title"],
            "year": local.get("year"),
            "letterboxd_url": "https://letterboxd.com/film/" + slug + "/",
            "runtime_minutes": base.get("runtime_minutes"),
            "genres": (base.get("genres") or []),
            "directors": (base.get("directors") or []),
            "cast": (base.get("actors") or [])[:20],
            "countries": (base.get("countries") or []),
            "languages": (base.get("languages") or []),
            "letterboxd_rating": base.get("letterboxd_rating"),
            "letterboxd_rating_count": base.get("letterboxd_rating_count"),
            "letterboxd_rating_source": "Snapshot do dataset Letterboxd 2026",
            "tmdb_id": base.get("tmdb_id"),
            "metadata_status": "local",
            "poster_url": None,
            "backdrop_url": None,
            "overview": None,
            "original_title": None,
            "tmdb_rating": None,
            "tmdb_vote_count": None,
            "tmdb_url": None,
        }
        cached = self._cached(slug)
        if cached:
            return {**result, **cached, "metadata_status": "cached"}
        if not self.token or not base.get("tmdb_id"):
            return result
        try:
            movie_id = int(base["tmdb_id"])
            movie_url = f"https://api.themoviedb.org/3/movie/{movie_id}"
            headers = {"Authorization": f"Bearer {self.token}"}
            with self.slots, httpx.Client(timeout=5) as client:
                response = client.get(
                    movie_url,
                    headers=headers,
                    params={"language": "pt-BR", "append_to_response": "credits"},
                )
                response.raise_for_status()
                data = response.json()
                if not data.get("overview"):
                    try:
                        fallback = client.get(
                            movie_url,
                            headers=headers,
                            params={"language": data.get("original_language", "en")},
                        )
                        if fallback.is_success:
                            data["overview"] = fallback.json().get("overview")
                    except (httpx.HTTPError, ValueError):
                        # Translation is optional; retain the metadata already fetched.
                        pass

            def image(path, size):
                return (
                    "https://image.tmdb.org/t/p/" + size + path
                    if isinstance(path, str) and path.startswith("/")
                    else None
                )

            extra = {
                "original_title": data.get("original_title"),
                "overview": data.get("overview"),
                "poster_url": image(data.get("poster_path"), "w500"),
                "backdrop_url": image(data.get("backdrop_path"), "w1280"),
                "runtime_minutes": data.get("runtime") or result["runtime_minutes"],
                "genres": [g["name"] for g in data.get("genres", [])] or result["genres"],
                "directors": [
                    {"name": p["name"]}
                    for p in data.get("credits", {}).get("crew", [])
                    if p.get("job") == "Director"
                ]
                or result["directors"],
                "cast": [
                    {"name": p["name"], "character": p.get("character")}
                    for p in data.get("credits", {}).get("cast", [])[:20]
                ]
                or result["cast"],
                "countries": [p["name"] for p in data.get("production_countries", [])]
                or result["countries"],
                "languages": [
                    p.get("english_name", p.get("name")) for p in data.get("spoken_languages", [])
                ]
                or result["languages"],
                "tmdb_rating": data.get("vote_average"),
                "tmdb_vote_count": data.get("vote_count"),
                "tmdb_url": f"https://www.themoviedb.org/movie/{movie_id}",
            }
            self._save(slug, extra)
            return {**result, **extra, "metadata_status": "tmdb"}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {**result, "metadata_status": "unavailable"}
