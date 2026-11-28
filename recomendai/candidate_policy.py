"""NumPy-only candidate selection, independent of training support and scoring.

Apply the mask to the full catalog before top-k. Unknown concert types survive;
missing/invalid numeric metadata fails only an active positive threshold.
"""

from dataclasses import dataclass
from numbers import Integral, Real
import math
import numpy as np


def valid_number(value):
    return (
        isinstance(value, Real)
        and not isinstance(value, (bool, np.bool_))
        and math.isfinite(value)
        and value >= 0
    )


@dataclass(frozen=True)
class CandidatePolicy:
    profile: str = "mainstream"
    min_runtime_minutes: int | None = None
    min_letterboxd_ratings: int | None = None
    exclude_concerts: bool | None = None
    exclude_extras: bool | None = None

    max_letterboxd_ratings: int | None = None
    genres: tuple[str, ...] = ()

    def __post_init__(self):
        if self.profile not in ("mainstream", "unrestricted"):
            raise ValueError("profile must be mainstream or unrestricted")
        defaults = (60, 10000, True, True) if self.profile == "mainstream" else (0, 0, False, False)
        for name, default in zip(
            ("min_runtime_minutes", "min_letterboxd_ratings", "exclude_concerts", "exclude_extras"),
            defaults,
        ):
            value = getattr(self, name)
            if value is None:
                object.__setattr__(self, name, default)
            elif name in ("exclude_concerts", "exclude_extras"):
                if type(value) is not bool:
                    raise ValueError(f"{name} must be a boolean")
            elif isinstance(value, bool) or not isinstance(value, Integral) or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
            else:
                object.__setattr__(self, name, int(value))

        maximum = self.max_letterboxd_ratings
        if maximum is not None:
            if (
                isinstance(maximum, bool)
                or not isinstance(maximum, Integral)
                or maximum < self.min_letterboxd_ratings
            ):
                raise ValueError(
                    "maximum ratings must be an integer greater than or equal to minimum"
                )
            object.__setattr__(self, "max_letterboxd_ratings", int(maximum))
        if not isinstance(self.genres, (tuple, list)) or any(
            not isinstance(g, str) or not g.strip() for g in self.genres
        ):
            raise ValueError("genres must contain nonempty strings")
        object.__setattr__(self, "genres", tuple(dict.fromkeys(g.strip() for g in self.genres)))

    def settings(self):
        settings = {
            name: getattr(self, name)
            for name in (
                "profile",
                "min_runtime_minutes",
                "min_letterboxd_ratings",
                "exclude_concerts",
                "exclude_extras",
            )
        }
        if self.max_letterboxd_ratings is not None:
            settings["max_letterboxd_ratings"] = self.max_letterboxd_ratings
        if self.genres:
            settings["genres"] = list(self.genres)
        return settings

    def mask(self, movies):
        return self.evaluate(movies)[0]

    def evaluate(self, movies):
        movies = list(movies)
        reasons = {
            name: np.zeros(len(movies), dtype=bool)
            for name in (
                "runtime_below_minimum",
                "runtime_missing",
                "ratings_below_minimum",
                "ratings_missing",
                "concert",
                "extra",
            )
        }
        if self.max_letterboxd_ratings is not None:
            reasons["ratings_above_maximum"] = np.zeros(len(movies), dtype=bool)
        if self.genres:
            reasons["genre_mismatch"] = np.zeros(len(movies), dtype=bool)
        selected_genres = set(self.genres)
        unknown = 0
        for i, movie in enumerate(movies):
            for field, threshold, below, missing in (
                (
                    "runtime_minutes",
                    self.min_runtime_minutes,
                    "runtime_below_minimum",
                    "runtime_missing",
                ),
                (
                    "letterboxd_rating_count",
                    self.min_letterboxd_ratings,
                    "ratings_below_minimum",
                    "ratings_missing",
                ),
            ):
                if threshold > 0:
                    value = movie.get(field)
                    if not valid_number(value):
                        reasons[missing][i] = True
                    elif value < threshold:
                        reasons[below][i] = True
            if self.max_letterboxd_ratings is not None:
                count = movie.get("letterboxd_rating_count")
                if not valid_number(count):
                    reasons["ratings_missing"][i] = True
                elif count > self.max_letterboxd_ratings:
                    reasons["ratings_above_maximum"][i] = True
            if selected_genres:
                reasons["genre_mismatch"][i] = not selected_genres.intersection(
                    movie.get("genres") or []
                )
            concert = movie.get("is_concert") is True or movie.get("content_kind") == "concert"
            if (
                not concert
                and movie.get("is_concert") is not False
                and movie.get("content_kind") not in ("film", "fiction")
            ):
                unknown += 1
            reasons["concert"][i] = self.exclude_concerts and concert
            extra = movie.get("is_extra") is True or movie.get("content_kind") == "extra"
            reasons["extra"][i] = self.exclude_extras and extra
        excluded = np.zeros(len(movies), dtype=bool)
        for reason in reasons.values():
            excluded |= reason
        mask = ~excluded
        return mask, {
            **self.settings(),
            "candidate_total": len(movies),
            "candidate_eligible": int(mask.sum()),
            "candidate_excluded": int(excluded.sum()),
            "excluded_by_reason": {key: int(value.sum()) for key, value in reasons.items()},
            "concert_status_unknown": unknown,
            "reason_counts_overlap": True,
        }


def candidate_mask(movies, policy=None):
    return (policy or CandidatePolicy()).evaluate(movies)
