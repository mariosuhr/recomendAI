"""ASGI entry point: uvicorn recomendai.api:app."""

from .app import app, create_app

__all__ = ["app", "create_app"]
