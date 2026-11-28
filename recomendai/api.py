from contextlib import asynccontextmanager
import os
from typing import Annotated, Literal
from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from .errors import AppError
from .import_zip import read_export, MAX_ZIP_BYTES
from .movie_details import MovieDetails
from .factorization_model import load_model, DEFAULT_MODEL_DIR
from threadpoolctl import threadpool_limits
from .import_csv import import_history, MAX_FILE_BYTES


class Recommendation(BaseModel):
    id: str | int
    title: str
    year: int | None
    score: float
    estimated_rating: float
    fallback: bool
    letterboxd_url: str | None = None


class Unmatched(BaseModel):
    title: str
    year: int | None
    reason: str


class Diagnostics(BaseModel):
    watched_collected: int
    ratings_found: int
    movies_matched: int
    ratings_used: int
    ratings_matched: int | None = None
    ratings_without_support: int | None = None
    match_ratio: float | None = None
    personalization_ratio: float | None = None
    raw_scores_outside_scale: int | None = None
    estimated_ratings_clipped: int | None = None
    unmatched: list[Unmatched]


class CandidateFilters(BaseModel):
    profile: Literal["mainstream", "unrestricted"]
    min_runtime_minutes: int
    min_letterboxd_ratings: int
    exclude_concerts: bool
    exclude_extras: bool
    max_letterboxd_ratings: int | None = None
    genres: list[str] = []
    candidate_total: int
    candidate_eligible: int
    candidate_excluded: int
    candidate_unseen: int
    candidate_watched: int
    excluded_by_reason: dict[str, int]
    reason_counts_overlap: bool
    concert_status_unknown: int


class RecommendationResponse(BaseModel):
    model_version: str
    filters: CandidateFilters | None = None
    recommendations: list[Recommendation]
    diagnostics: Diagnostics
    warnings: list[str]


class ErrorResponse(BaseModel):
    code: str
    message: str


def create_app(model=None):
    @asynccontextmanager
    async def lifespan(app):
        threads = int(os.getenv("MODEL_THREADS", "8"))
        if not 1 <= threads <= 64:
            raise ValueError("MODEL_THREADS deve estar entre 1 e 64")
        with threadpool_limits(limits=threads):
            try:
                app.state.model = (
                    model
                    if model is not None
                    else load_model(os.getenv("MODEL_DIR", DEFAULT_MODEL_DIR))
                )
            except (OSError, ValueError, KeyError, TypeError) as e:
                raise RuntimeError(
                    "Artefatos ausentes ou inválidos. Execute recomendai-export-factorization para o modelo Letterboxd; recomendai-prepare prepara apenas o legado MovieLens."
                ) from e
            app.state.movie_details = MovieDetails()
            app.state.genres = sorted(
                {
                    genre
                    for movie in app.state.model.catalog.movies
                    for genre in (movie.get("genres") or [])
                }
            )
            yield

    app = FastAPI(title="RecomendAI experimental", version="0.4.0", lifespan=lifespan)

    @app.exception_handler(AppError)
    async def error_handler(request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status, content={"code": exc.code, "message": exc.message}
        )

    @app.get("/health")
    def health():
        fitted = app.state.model
        eligible = getattr(fitted, "eligible", None)
        return {
            "status": "ok",
            "model_version": fitted.metadata["version"],
            "algorithm": fitted.metadata.get("algorithm", "item_item"),
            "catalog_movies": len(fitted.catalog.movies),
            "personalized_movies": (
                int(eligible.sum()) if eligible is not None else len(fitted.catalog.movies)
            ),
        }

    @app.get("/api/v1/genres", response_model=list[str])
    def genres():
        return app.state.genres

    @app.get("/api/v1/movies/{slug}")
    def movie_details(slug: str):
        local = app.state.model.catalog.by_id.get(slug)
        if local is None:
            raise AppError("MOVIE_NOT_FOUND", "Filme ausente do catálogo.", 404)
        return app.state.movie_details.get(slug, local)

    @app.post(
        "/api/v1/recommendations",
        response_model=RecommendationResponse,
        summary="Recomendar a partir do ZIP ou CSVs exportados do Letterboxd",
        responses={413: {"model": ErrorResponse}},
    )
    def recommend(
        ratings_file: Annotated[
            UploadFile | None, File(description="ratings.csv exportado pelo Letterboxd")
        ] = None,
        letterboxd_zip: Annotated[
            UploadFile | None, File(description="ZIP completo exportado pelo Letterboxd")
        ] = None,
        watched_file: Annotated[
            UploadFile | None,
            File(description="watched.csv opcional para excluir assistidos sem nota"),
        ] = None,
        limit: Annotated[int, Form(ge=1, le=50, description="Quantidade por página.")] = 10,
        pages: Annotated[
            int, Form(ge=1, le=5, description="Número máximo de páginas a preparar.")
        ] = 1,
        profile: Annotated[
            Literal["mainstream", "unrestricted"] | None,
            Form(
                description="Perfil de candidatos: mainstream por padrão no modelo Letterboxd; unrestricted desativa os filtros, salvo overrides explícitos. O modelo legado aceita apenas opções omitidas."
            ),
        ] = None,
        min_runtime_minutes: Annotated[
            int | None,
            Form(
                ge=0,
                le=600,
                description="Duração mínima em minutos; omitido usa 60 no mainstream ou 0 no unrestricted.",
            ),
        ] = None,
        min_letterboxd_ratings: Annotated[
            int | None,
            Form(
                ge=0,
                le=1_000_000_000,
                description="Mínimo de avaliações globais do Letterboxd; omitido usa 10000 no mainstream ou 0 no unrestricted.",
            ),
        ] = None,
        max_letterboxd_ratings: Annotated[int | None, Form(ge=0, le=1_000_000_000)] = None,
        genres: Annotated[
            list[str] | None,
            Form(description="Gêneros do catálogo; aceita qualquer um dos selecionados."),
        ] = None,
        exclude_concerts: Annotated[
            bool | None,
            Form(
                description="Excluir shows/concertos identificados; omitido usa true no mainstream ou false no unrestricted. Classificação desconhecida permanece elegível."
            ),
        ] = None,
        exclude_extras: Annotated[
            bool | None,
            Form(
                description="Excluir extras de produção identificados por fontes; omitido usa true no mainstream ou false no unrestricted. Documentários e tipos desconhecidos permanecem elegíveis."
            ),
        ] = None,
    ):
        try:
            has_zip = letterboxd_zip is not None
            has_csv = ratings_file is not None
            if (not has_zip and not has_csv) or (has_zip and (has_csv or watched_file is not None)):
                raise AppError(
                    "INVALID_UPLOAD", "Envie o ZIP ou ratings.csv com watched.csv opcional.", 422
                )
            if letterboxd_zip is not None:
                ratings_data, watched_data = read_export(
                    letterboxd_zip.file.read(MAX_ZIP_BYTES + 1)
                )
            else:
                ratings_data = ratings_file.file.read(MAX_FILE_BYTES + 1)
                watched_data = (
                    watched_file.file.read(MAX_FILE_BYTES + 1) if watched_file is not None else None
                )
            effective_minimum = (
                min_letterboxd_ratings
                if min_letterboxd_ratings is not None
                else (0 if profile == "unrestricted" else 10000)
            )
            if max_letterboxd_ratings is not None and max_letterboxd_ratings < effective_minimum:
                raise AppError(
                    "INVALID_FILTERS",
                    "O máximo de avaliações deve ser maior ou igual ao mínimo.",
                    422,
                )
            if genres and not set(genres).issubset(app.state.genres):
                raise AppError("INVALID_FILTERS", "Selecione gêneros disponíveis no catálogo.", 422)
            films = import_history(ratings_data, watched_data)
            fitted = app.state.model
            options = {
                "profile": profile or "mainstream",
                "min_runtime_minutes": min_runtime_minutes,
                "min_letterboxd_ratings": min_letterboxd_ratings,
                "exclude_concerts": exclude_concerts,
                "exclude_extras": exclude_extras,
            }
            if max_letterboxd_ratings is not None:
                options["max_letterboxd_ratings"] = max_letterboxd_ratings
            if genres:
                options["genres"] = genres
            if fitted.metadata.get("format") == 2:
                result = fitted.recommend(films, limit * pages, **options)
            else:
                if any(
                    value is not None
                    for value in (
                        profile,
                        min_runtime_minutes,
                        min_letterboxd_ratings,
                        exclude_concerts,
                        exclude_extras,
                        max_letterboxd_ratings,
                        genres,
                    )
                ):
                    raise AppError(
                        "FILTERS_UNSUPPORTED",
                        "Filtros de candidatos exigem um artefato Letterboxd enriquecido; o modelo legado não oferece esses metadados.",
                        422,
                    )
                result = fitted.recommend(films, limit * pages)
            if watched_data is None:
                result["warnings"].append(
                    "Sem watched.csv: filmes assistidos sem nota e ausentes de ratings.csv podem ser recomendados."
                )
            return result
        finally:
            for upload in (ratings_file, watched_file, letterboxd_zip):
                if upload is not None:
                    upload.file.close()

    return app


app = create_app()
