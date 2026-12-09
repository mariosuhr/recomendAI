"""Recommend from a Letterboxd export without depending on HTTP."""

from collections.abc import Collection
from typing import BinaryIO

from recomendai.errors import AppError
from recomendai.importers.csv import MAX_FILE_BYTES, import_history
from recomendai.importers.letterboxd_zip import MAX_ZIP_BYTES, read_export
from recomendai.recommendation.candidate_policy import CandidatePolicy

DEFAULT_POLICY = CandidatePolicy()


def recommend_from_letterboxd(
    model,
    available_genres: Collection[str],
    *,
    ratings_file: BinaryIO | None,
    letterboxd_zip: BinaryIO | None,
    watched_file: BinaryIO | None,
    limit: int,
    pages: int,
    profile: str | None,
    min_runtime_minutes: int | None,
    min_letterboxd_ratings: int | None,
    max_letterboxd_ratings: int | None,
    genres: list[str] | None,
    exclude_concerts: bool | None,
    exclude_extras: bool | None,
):
    if letterboxd_zip is not None and ratings_file is None and watched_file is None:
        ratings_data, watched_data = read_export(letterboxd_zip.read(MAX_ZIP_BYTES + 1))
    elif ratings_file is not None and letterboxd_zip is None:
        ratings_data = ratings_file.read(MAX_FILE_BYTES + 1)
        watched_data = watched_file.read(MAX_FILE_BYTES + 1) if watched_file is not None else None
    else:
        raise AppError(
            "INVALID_UPLOAD", "Envie o ZIP ou ratings.csv com watched.csv opcional.", 422
        )

    profile = profile or DEFAULT_POLICY.profile
    if max_letterboxd_ratings is not None:
        effective_minimum = CandidatePolicy(
            profile=profile, min_letterboxd_ratings=min_letterboxd_ratings
        ).min_letterboxd_ratings
        if max_letterboxd_ratings < effective_minimum:
            raise AppError(
                "INVALID_FILTERS",
                "O máximo de avaliações deve ser maior ou igual ao mínimo.",
                422,
            )
    if genres and not set(genres).issubset(available_genres):
        raise AppError("INVALID_FILTERS", "Selecione gêneros disponíveis no catálogo.", 422)

    films = import_history(ratings_data, watched_data)
    result = model.recommend(
        films,
        limit * pages,
        profile=profile,
        min_runtime_minutes=min_runtime_minutes,
        min_letterboxd_ratings=min_letterboxd_ratings,
        exclude_concerts=exclude_concerts,
        exclude_extras=exclude_extras,
        max_letterboxd_ratings=max_letterboxd_ratings,
        genres=genres,
    )
    if watched_data is None:
        result["warnings"].append(
            "Sem watched.csv: filmes assistidos sem nota e ausentes de ratings.csv podem ser recomendados."
        )
    return result
