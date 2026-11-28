from contextlib import asynccontextmanager
import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from threadpoolctl import threadpool_limits
from recomendai.errors import AppError
from recomendai.integrations.tmdb import MovieDetails
from recomendai.recommendation.factorization import load_model, DEFAULT_MODEL_DIR
from .routes import router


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

    app.include_router(router)
    return app


app = create_app()
