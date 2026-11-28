from dataclasses import dataclass
import re
import unicodedata
from urllib.parse import urlsplit
from collections import defaultdict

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
    title = "".join("".join(c for c in unicodedata.normalize("NFD",char) if not unicodedata.combining(c))
                    if "LATIN" in unicodedata.name(char, "") else char for char in title)
    words = re.findall(r"[^\W_]+", title)
    # Ignore the position of English articles, retaining the rest of the title's order.
    if words and words[0] in {"the", "a", "an"}: words = words[1:]
    if words and words[-1] in {"the", "a", "an"}: words = words[:-1]
    return " ".join(words)

class Catalog:
    def __init__(self, movies, letterboxd_slugs=False):
        self.movies = movies
        self.by_id = {m["id"]:m for m in movies}
        self.letterboxd_slugs = letterboxd_slugs
        self.index = defaultdict(list)
        for movie in movies:
            self.index[(normalize(movie["title"]), movie["year"])].append(movie["id"])
        self.titles = {key[0] for key in self.index}

    def match(self, film):
        if self.letterboxd_slugs:
            try:
                uri=urlsplit(film.source_id)
                canonical=re.fullmatch(r'/film/([a-zA-Z0-9-]+)/?',uri.path)
                if uri.scheme in {'http','https'} and uri.hostname in {'letterboxd.com','www.letterboxd.com'} and canonical:
                    slug=canonical[1]
                    if slug in self.by_id:
                        if film.year is not None and film.year!=self.by_id[slug]['year']:return None,'metadata_conflict'
                        return slug,None
            except ValueError:pass
        if film.year is None: return None, "missing_metadata"
        title = normalize(film.title)
        if not title:return None, "not_found"
        ids = self.index.get((title, film.year), [])
        if len(ids) == 1: return ids[0], None
        return None, "ambiguous" if ids else "not_found"
