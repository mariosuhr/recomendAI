from typing import Annotated, Literal
from fastapi import APIRouter, Request, UploadFile, File, Form
from recomendai.errors import AppError
from recomendai.recommendation.candidate_policy import CandidatePolicy
from recomendai.recommendation.letterboxd import DEFAULT_POLICY, recommend_from_letterboxd
from .schemas import RecommendationResponse, ErrorResponse

router = APIRouter()
MAINSTREAM_POLICY = CandidatePolicy(profile="mainstream")
UNRESTRICTED_POLICY = CandidatePolicy(profile="unrestricted")


@router.get("/health")
def health(request: Request):
    fitted = request.app.state.model
    return {
        "status": "ok",
        "model_version": fitted.metadata["version"],
        "algorithm": fitted.metadata["algorithm"],
        "catalog_movies": len(fitted.catalog.movies),
        "personalized_movies": int(fitted.eligible.sum()),
    }


@router.get("/api/v1/genres", response_model=list[str])
def genres(request: Request):
    return request.app.state.genres


@router.get("/api/v1/movies/{slug}")
def movie_details(slug: str, request: Request):
    local = request.app.state.model.catalog.by_id.get(slug)
    if local is None:
        raise AppError("MOVIE_NOT_FOUND", "Filme ausente do catálogo.", 404)
    return request.app.state.movie_details.get(slug, local)


@router.post(
    "/api/v1/recommendations",
    response_model=RecommendationResponse,
    summary="Recomendar a partir do ZIP ou CSVs exportados do Letterboxd",
    responses={413: {"model": ErrorResponse}},
)
def recommend(
    request: Request,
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
    pages: Annotated[int, Form(ge=1, le=5, description="Número máximo de páginas a preparar.")] = 1,
    profile: Annotated[
        Literal["mainstream", "unrestricted"] | None,
        Form(
            description=f"Perfil de candidatos: {DEFAULT_POLICY.profile} por padrão; unrestricted desativa os filtros, salvo overrides explícitos."
        ),
    ] = None,
    min_runtime_minutes: Annotated[
        int | None,
        Form(
            ge=0,
            le=600,
            description=(
                "Duração mínima em minutos; omitido usa "
                f"{MAINSTREAM_POLICY.min_runtime_minutes} no mainstream ou "
                f"{UNRESTRICTED_POLICY.min_runtime_minutes} no unrestricted."
            ),
        ),
    ] = None,
    min_letterboxd_ratings: Annotated[
        int | None,
        Form(
            ge=0,
            le=1_000_000_000,
            description=(
                "Mínimo de avaliações globais do Letterboxd; omitido usa "
                f"{MAINSTREAM_POLICY.min_letterboxd_ratings} no mainstream ou "
                f"{UNRESTRICTED_POLICY.min_letterboxd_ratings} no unrestricted."
            ),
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
            description=(
                "Excluir shows/concertos identificados; omitido usa "
                f"{str(MAINSTREAM_POLICY.exclude_concerts).lower()} no mainstream ou "
                f"{str(UNRESTRICTED_POLICY.exclude_concerts).lower()} no unrestricted. "
                "Classificação desconhecida permanece elegível."
            )
        ),
    ] = None,
    exclude_extras: Annotated[
        bool | None,
        Form(
            description=(
                "Excluir extras de produção identificados por fontes; omitido usa "
                f"{str(MAINSTREAM_POLICY.exclude_extras).lower()} no mainstream ou "
                f"{str(UNRESTRICTED_POLICY.exclude_extras).lower()} no unrestricted. "
                "Documentários e tipos desconhecidos permanecem elegíveis."
            )
        ),
    ] = None,
):
    try:
        return recommend_from_letterboxd(
            request.app.state.model,
            request.app.state.genres,
            ratings_file=ratings_file.file if ratings_file is not None else None,
            letterboxd_zip=letterboxd_zip.file if letterboxd_zip is not None else None,
            watched_file=watched_file.file if watched_file is not None else None,
            limit=limit,
            pages=pages,
            profile=profile,
            min_runtime_minutes=min_runtime_minutes,
            min_letterboxd_ratings=min_letterboxd_ratings,
            max_letterboxd_ratings=max_letterboxd_ratings,
            genres=genres,
            exclude_concerts=exclude_concerts,
            exclude_extras=exclude_extras,
        )
    finally:
        for upload in (ratings_file, watched_file, letterboxd_zip):
            if upload is not None:
                upload.file.close()
