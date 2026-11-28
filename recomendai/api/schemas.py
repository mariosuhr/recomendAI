from typing import Literal
from pydantic import BaseModel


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
