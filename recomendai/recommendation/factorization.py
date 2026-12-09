"""NumPy-only serving for the selected explicit matrix-factorization model."""

from collections.abc import Sequence
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from recomendai.errors import AppError
from recomendai.recommendation.candidate_policy import CandidatePolicy
from recomendai.recommendation.catalog import Catalog, Film
from recomendai.recommendation.franchise_diversity import diversify_ranking, franchise_key
from recomendai.recommendation.serving_exclusions import AUDITED_EXCLUDED_SLUGS


DEFAULT_MODEL_DIR = "artifacts/letterboxd-factorization-mainstream-v3"


@dataclass
class _MatchedHistory:
    watched: set[int]
    ratings: dict[int, float]
    unmatched: list[dict[str, str | int | None]]


def catalog_digest(movies: list[dict[str, Any]]) -> str:
    serialized = json.dumps(movies, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf8")).hexdigest()


class FactorizationModel:
    def __init__(self, path: str | Path):
        path = Path(path)
        self.metadata = json.loads((path / "metadata.json").read_text(encoding="utf8"))
        meta = self.metadata
        if meta["format"] != 2 or meta["algorithm"] != "matrix_factorization":
            raise ValueError("Unsupported factorization artifact")

        movies = meta["movies"]
        n = len(movies)
        if not n or any(
            not isinstance(movie["id"], str)
            or not movie["id"]
            or "/" in movie["id"]
            or movie["year"] is None
            for movie in movies
        ):
            raise ValueError("Invalid Letterboxd catalog")
        if len({movie["id"] for movie in movies}) != n:
            raise ValueError("Duplicate catalog IDs")
        if catalog_digest(movies) != meta["catalog_sha256"]:
            raise ValueError("Catalog checksum mismatch")

        weights_path = path / "model.npz"
        if hashlib.sha256(weights_path.read_bytes()).hexdigest() != meta["weights_sha256"]:
            raise ValueError("Weights checksum mismatch")
        with np.load(weights_path, allow_pickle=False) as data:
            self.Q = data["Q"].copy()
            self.itembias = data["itembias"].copy()
            self.fallback = data["fallback"].copy()
            self.count = data["count"].copy()
            self.mu = float(data["mu"])

        self.reg = float(meta["reg"])
        self.fold_in_reg = float(meta.get("fold_in_reg", self.reg))
        self.min_support = int(meta["min_train_support"])
        item_vectors = (self.itembias, self.fallback, self.count)
        if self.Q.shape != (n, meta["factors"]) or any(
            vector.shape != (n,) for vector in item_vectors
        ):
            raise ValueError("Artifact dimensions")
        if not all(np.isfinite(array).all() for array in (self.Q, *item_vectors)) or (
            not np.isfinite(self.mu)
        ):
            raise ValueError("Non-finite artifact")
        if (
            not np.issubdtype(self.count.dtype, np.integer)
            or (self.count < 0).any()
            or not np.isfinite(self.reg)
            or self.reg <= 0
            or not np.isfinite(self.fold_in_reg)
            or self.fold_in_reg <= 0
            or self.min_support < 1
        ):
            raise ValueError("Invalid factorization parameters")

        self.eligible = self.count >= self.min_support
        if not self.eligible.any():
            raise ValueError("No movies meet training support")
        self.catalog = Catalog(movies, letterboxd_slugs=True)
        self.positions = {movie["id"]: index for index, movie in enumerate(movies)}
        self.franchises = tuple(map(franchise_key, movies))
        self.audited_exclusions = np.array(
            [self.positions[slug] for slug in AUDITED_EXCLUDED_SLUGS if slug in self.positions],
            dtype=int,
        )

    def score(
        self, ids: NDArray[np.integer], ratings: NDArray[np.floating]
    ) -> NDArray[np.floating]:
        # Same regularized fold-in and dtype/operation order as the evaluated model.
        selected = self.eligible[ids]
        ids = ids[selected]
        ratings = ratings[selected]
        out = self.fallback.copy()
        if not len(ids):
            return out

        x = np.column_stack([self.Q[ids], np.ones(len(ids), dtype="float32")])
        y = ratings - self.mu - self.itembias[ids]
        penalty = np.eye(self.Q.shape[1] + 1, dtype="float32") * self.fold_in_reg
        solution = np.linalg.solve(x.T @ x + penalty, x.T @ y)
        out[self.eligible] = (
            self.mu
            + self.itembias[self.eligible]
            + self.Q[self.eligible] @ solution[:-1]
            + solution[-1]
        )
        return out

    def recommend(
        self,
        films: Sequence[Film],
        limit: int,
        *,
        profile: str = CandidatePolicy().profile,
        min_runtime_minutes: int | None = None,
        min_letterboxd_ratings: int | None = None,
        exclude_concerts: bool | None = None,
        exclude_extras: bool | None = None,
        max_letterboxd_ratings: int | None = None,
        genres: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        policy = CandidatePolicy(
            profile=profile,
            min_runtime_minutes=min_runtime_minutes,
            min_letterboxd_ratings=min_letterboxd_ratings,
            exclude_concerts=exclude_concerts,
            exclude_extras=exclude_extras,
            max_letterboxd_ratings=max_letterboxd_ratings,
            genres=genres or (),
        )

        history = self._match_history(films)
        scores, used = self._score_history(history.ratings)

        # Filters apply to outputs. All supported history ratings contribute to fold-in.
        candidate_mask, filters = self._candidate_mask(policy, history.watched)
        # Ties follow catalog order, as in the unrestricted offline evaluation.
        candidates = np.flatnonzero(candidate_mask & np.isfinite(scores))
        ranked = candidates[np.lexsort((candidates, -scores[candidates]))]
        chosen = (
            diversify_ranking(ranked, self.franchises, limit)
            if profile == "mainstream"
            else ranked[:limit]
        )

        outside_scale = (scores < 0.5) | (scores > 5)
        raw_scores_outside_scale = int(outside_scale[candidates].sum())
        estimated_ratings_clipped = int(outside_scale[chosen].sum())
        recommendations = [self._recommendation(index, scores[index]) for index in chosen]
        found = sum(film.rating is not None for film in films)
        matched = len(history.ratings)
        diagnostics = {
            "watched_collected": len(films),
            "ratings_found": found,
            "movies_matched": len(history.watched),
            "ratings_matched": matched,
            "ratings_used": used,
            "ratings_without_support": matched - used,
            "match_ratio": matched / found,
            "personalization_ratio": used / found,
            "raw_scores_outside_scale": raw_scores_outside_scale,
            "estimated_ratings_clipped": estimated_ratings_clipped,
            "unmatched": history.unmatched,
        }
        warnings = _warnings(
            diagnostics,
            filters["excluded_by_reason"],
            diversity_shortfall=len(chosen) < min(limit, len(ranked)),
            has_candidates=bool(len(candidates)),
        )
        return {
            "model_version": self.metadata["version"],
            "recommendations": recommendations,
            "diagnostics": diagnostics,
            "warnings": warnings,
            "filters": filters,
        }

    def _match_history(self, films: Sequence[Film]) -> _MatchedHistory:
        watched = set()
        ratings = {}
        unmatched = []
        for film in films:
            movie_id, reason = self.catalog.match(film)
            if movie_id is None:
                unmatched.append({"title": film.title, "year": film.year, "reason": reason})
                continue
            index = self.positions[movie_id]
            watched.add(index)
            if film.rating is not None:
                ratings[index] = film.rating
        return _MatchedHistory(watched, ratings, unmatched)

    def _score_history(self, ratings: dict[int, float]) -> tuple[NDArray[np.floating], int]:
        if not ratings:
            raise AppError(
                "INSUFFICIENT_HISTORY",
                "Nenhuma avaliação identificada no catálogo Letterboxd.",
                422,
            )
        ids = np.array(sorted(ratings), dtype=int)
        values = np.array([ratings[index] for index in ids], dtype="float32")
        used = int(self.eligible[ids].sum())
        if not used:
            raise AppError(
                "INSUFFICIENT_HISTORY",
                "As avaliações identificadas não têm suporte suficiente no treino para "
                "personalizar. Importe mais avaliações.",
                422,
            )

        scores = self.score(ids, values)
        if not np.isfinite(scores).all():
            raise AppError(
                "MODEL_ERROR", "O modelo não conseguiu calcular recomendações válidas.", 500
            )
        return scores, used

    def _candidate_mask(
        self, policy: CandidatePolicy, watched: set[int]
    ) -> tuple[NDArray[np.bool_], dict[str, Any]]:
        mask, filters = policy.evaluate(self.catalog.movies)

        # Audited exclusions apply to every profile. Reason counts may overlap.
        excluded_by_audit = int(mask[self.audited_exclusions].sum())
        mask[self.audited_exclusions] = False
        filters["candidate_eligible"] -= excluded_by_audit
        filters["candidate_excluded"] += excluded_by_audit
        filters["excluded_by_reason"]["audited_exclusion"] = int(self.audited_exclusions.size)

        mask[list(watched)] = False
        filters["candidate_unseen"] = int(mask.sum())
        filters["candidate_watched"] = filters["candidate_eligible"] - filters["candidate_unseen"]
        return mask, filters

    def _recommendation(self, index: np.integer, score: np.floating) -> dict[str, Any]:
        movie = self.catalog.movies[index]
        return {
            "id": movie["id"],
            "title": movie["title"],
            "year": movie["year"],
            "letterboxd_url": f"https://letterboxd.com/film/{movie['id']}/",
            "score": float(score),
            "estimated_rating": float(np.clip(score, 0.5, 5)),
            "fallback": not bool(self.eligible[index]),
        }


def _warnings(
    diagnostics: dict[str, Any],
    excluded_by_reason: dict[str, int],
    *,
    diversity_shortfall: bool,
    has_candidates: bool,
) -> list[str]:
    warnings = []
    if diversity_shortfall:
        warnings.append(
            "Os candidatos disponíveis não preenchem a lista sem exceder o limite de filmes da "
            "mesma franquia."
        )
    if diagnostics["estimated_ratings_clipped"]:
        warnings.append(
            "Há recomendações com pontuações fora da escala de 0,5 a 5. A nota estimada é "
            "limitada à escala e não representa confiança na previsão."
        )
    if not has_candidates:
        warnings.append(
            "Nenhum candidato atende aos filtros após excluir os assistidos; "
            "os filtros não foram relaxados. Consulte filters para contagens e motivos."
        )
    if any(value for reason, value in excluded_by_reason.items() if "missing" in reason):
        warnings.append(
            "Metadados necessários aos filtros estão ausentes em parte do catálogo; esses "
            "candidatos foram excluídos."
        )
    if diagnostics["unmatched"]:
        warnings.append(
            "Há filmes importados que não puderam ser identificados com segurança; consulte "
            "diagnostics.unmatched. A exclusão de assistidos se aplica aos filmes identificados."
        )

    used = diagnostics["ratings_used"]
    found = diagnostics["ratings_found"]
    without_support = diagnostics["ratings_without_support"]
    if used < 5:
        warnings.append(
            "Poucas avaliações com suporte no treino: baixa evidência para personalização."
        )
    if diagnostics["personalization_ratio"] < 0.5:
        warnings.append(
            f"Apenas {used} de {found} avaliações foram usadas na personalização; cobertura baixa."
        )
    if without_support:
        warnings.append(
            f"{without_support} avaliações identificadas não atingem o suporte mínimo "
            "no treino e não foram usadas para calcular o perfil."
        )
    return warnings


def load_model(path: str | Path) -> FactorizationModel:
    return FactorizationModel(path)
