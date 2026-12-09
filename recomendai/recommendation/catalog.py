from collections import defaultdict
from dataclasses import dataclass
import re
from typing import Any
import unicodedata

from recomendai.importers.letterboxd_url import film_slug


@dataclass(frozen=True)
class Film:
    source_id: str
    title: str
    year: int | None
    rating: float | None


def normalize(title: str) -> str:
    title = re.sub(r",\s*(The|A|An)$", r" \1", title, flags=re.I)
    title = unicodedata.normalize("NFKC", title.casefold())

    # Fold Latin accents without collapsing Japanese/Cyrillic/other scripts.
    characters = []
    for char in title:
        if "LATIN" in unicodedata.name(char, ""):
            char = "".join(
                c for c in unicodedata.normalize("NFD", char) if not unicodedata.combining(c)
            )
        characters.append(char)
    words = re.findall(r"[^\W_]+", "".join(characters))

    # Ignore the position of English articles, retaining the rest of the title's order.
    if words and words[0] in {"the", "a", "an"}:
        words = words[1:]
    if words and words[-1] in {"the", "a", "an"}:
        words = words[:-1]
    return " ".join(words)


class Catalog:
    def __init__(self, movies: list[dict[str, Any]], letterboxd_slugs: bool = False):
        self.movies = movies
        self.by_id = {movie["id"]: movie for movie in movies}
        self.letterboxd_slugs = letterboxd_slugs
        self.index: dict[tuple[str, int | None], list[str | int]] = defaultdict(list)
        for movie in movies:
            self.index[(normalize(movie["title"]), movie["year"])].append(movie["id"])

    def match(self, film: Film) -> tuple[str | int, None] | tuple[None, str]:
        if self.letterboxd_slugs:
            slug = film_slug(film.source_id)
            if slug is not None and slug in self.by_id:
                if film.year is not None and film.year != self.by_id[slug]["year"]:
                    return None, "metadata_conflict"
                return slug, None

        if film.year is None:
            return None, "missing_metadata"
        title = normalize(film.title)
        if not title:
            return None, "not_found"
        ids = self.index.get((title, film.year), [])
        if len(ids) == 1:
            return ids[0], None
        return None, "ambiguous" if ids else "not_found"
