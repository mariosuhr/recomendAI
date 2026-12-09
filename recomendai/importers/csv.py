"""Read Letterboxd exports locally; URLs are identifiers, never fetched."""
import csv
from decimal import Decimal, InvalidOperation
import io
import re
from urllib.parse import urlsplit
from recomendai.recommendation.catalog import Film
from recomendai.errors import AppError

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 100_000


def invalid(message):
    return AppError("INVALID_CSV", message, 422)


def read_csv(data: bytes, *, ratings: bool) -> list[Film]:
    if len(data) > MAX_FILE_BYTES:
        raise AppError("FILE_TOO_LARGE", "Cada CSV pode ter no máximo 10 MiB.", 413)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise invalid("O CSV deve estar em UTF-8. Use o arquivo original exportado pelo Letterboxd.") from exc
    if "\x00" in text:
        raise invalid("Arquivo inválido: envie CSV, não ZIP ou arquivo binário.")
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        raw_headers = next(reader, [])
        headers = [header.strip() for header in raw_headers]
        required = {"Name", "Year"} | ({"Rating"} if ratings else set())
        if not required.issubset(headers) or len(headers) != len(set(headers)):
            raise invalid("Cabeçalho inválido. Colunas necessárias: " + ", ".join(sorted(required)) + ".")
        films = []
        for values in reader:
            if not values or all(not value.strip() for value in values):
                continue
            if len(films) >= MAX_ROWS:
                raise invalid("O CSV ultrapassa o limite de 100.000 registros.")
            if len(values) != len(headers):
                raise invalid(f"Quantidade de colunas inválida na linha {reader.line_num}.")
            row = dict(zip(headers, (value.strip() for value in values)))
            title = row["Name"]
            if not title or len(title) > 512:
                raise invalid(f"Nome de filme inválido na linha {reader.line_num}.")
            year = row["Year"]
            if year and not re.fullmatch(r"[1-9][0-9]{3}", year):
                raise invalid(f"Ano inválido na linha {reader.line_num}.")
            rating = None
            if ratings and row["Rating"]:
                try:
                    value = Decimal(row["Rating"])
                except InvalidOperation as exc:
                    raise invalid(f"Nota inválida na linha {reader.line_num}.") from exc
                if not value.is_finite() or not Decimal("0.5") <= value <= 5 or value % Decimal("0.5"):
                    raise invalid(f"A nota deve estar entre 0,5 e 5 em passos de 0,5 (linha {reader.line_num}).")
                rating = float(value)
            identifier = row.get("Letterboxd URI") or row.get("LetterboxdURI") or f"csv:{reader.line_num}"
            films.append(Film(identifier, title, int(year) if year else None, rating))
    except csv.Error as exc:
        raise invalid("CSV malformado: confira aspas e delimitador por vírgula.") from exc
    return films


def import_history(ratings_data: bytes, watched_data: bytes | None = None) -> list[Film]:
    # Ratings override watched entries. Within ratings, the last nonblank rating
    # wins; an unrated duplicate must never erase an existing rating.
    watched = read_csv(watched_data, ratings=False) if watched_data is not None else []
    rated = read_csv(ratings_data, ratings=True)
    def canonical(film):
        try:
            uri = urlsplit(film.source_id)
            match = re.fullmatch(r'/film/([a-zA-Z0-9-]+)/?', uri.path)
            if (uri.scheme in {'http', 'https'} and uri.netloc in {'letterboxd.com', 'www.letterboxd.com'}
                    and not uri.query and not uri.fragment and match):
                return match[1]
        except ValueError:
            pass
        return None

    def title_key(film):
        return (" ".join(film.title.casefold().split()), film.year)

    canonical_ids = {}
    for film in watched + rated:
        slug = canonical(film)
        if slug:
            canonical_ids.setdefault(title_key(film), set()).add(slug)
    merged = {}
    for film in watched + rated:
        slug = canonical(film)
        candidates = canonical_ids.get(title_key(film), set())
        if slug is None and len(candidates) == 1:
            slug = next(iter(candidates))
        key = ('slug', slug) if slug else ('title', title_key(film))
        previous = merged.get(key)
        if previous is None or film.rating is not None:
            # Retain the known ID when a later CSV without a URL supplies a rating.
            if slug:
                film = Film(f'https://letterboxd.com/film/{slug}/', film.title, film.year, film.rating)
            merged[key] = film
    return list(merged.values())
