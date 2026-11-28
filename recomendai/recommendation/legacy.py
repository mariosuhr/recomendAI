import json
from pathlib import Path
import numpy as np
from recomendai.recommendation.catalog import Catalog
from recomendai.errors import AppError

class Model:
    def __init__(self, path):
        path = Path(path)
        metadata = json.loads((path / "metadata.json").read_text())
        if metadata["format"] != 1: raise ValueError("Unsupported artifact format")
        self.metadata = metadata
        self.catalog = Catalog(metadata["movies"])
        self.ids = np.array([m["id"] for m in metadata["movies"]])
        with np.load(path / "model.npz", allow_pickle=False) as data:
            self.sim = data["sim"].copy()
            self.bi = data["bi"].copy()
            self.mu = float(data["mu"])
        n = len(self.ids)
        if not np.array_equal(self.ids, np.arange(1, n+1)): raise ValueError("Non-contiguous catalog")
        if self.sim.shape != (n,n) or self.bi.shape != (n,): raise ValueError("Artifact dimensions")
        if not np.isfinite(self.sim).all() or not np.isfinite(self.bi).all() or not np.isfinite(self.mu):
            raise ValueError("Non-finite artifact")

    def recommend(self, films, limit):
        watched, ratings, ignored = set(), {}, []
        for film in films:
            movie_id, reason = self.catalog.match(film)
            if reason:
                ignored.append({"title":film.title,"year":film.year,"reason":reason})
                continue
            watched.add(movie_id)
            if film.rating is not None: ratings[movie_id] = film.rating
        if not ratings:
            raise AppError("INSUFFICIENT_HISTORY", "Nenhuma avaliação identificada no catálogo MovieLens 100K.", 422)
        seen = np.array(sorted(ratings)) - 1
        r = np.array([ratings[i+1] for i in seen])
        bu = float(np.sum(r-self.mu-self.bi[seen]) / (len(seen)+self.metadata["reg_user"]))
        residual = r-self.mu-bu-self.bi[seen]
        targets = np.array([i for i in range(len(self.ids)) if i+1 not in watched], dtype=int)
        weights = self.sim[np.ix_(targets, seen)]
        k = min(self.metadata["k"], len(seen))
        order = np.argpartition(-weights, kth=k-1, axis=1)[:, :k]
        w = np.take_along_axis(weights, order, axis=1)
        total = w.sum(axis=1)
        correction = np.divide((w*residual[order]).sum(axis=1), total, out=np.zeros(len(targets)), where=total>0)
        scores = self.mu+bu+self.bi[targets]+correction
        rank = sorted(range(len(targets)), key=lambda p:(-scores[p], int(targets[p])))[:limit]
        recommendations = []
        for p in rank:
            movie = self.catalog.movies[targets[p]]
            recommendations.append({**movie,"score":float(scores[p]),"estimated_rating":float(np.clip(scores[p],.5,5)),"fallback":bool(total[p]==0)})
        return {"model_version":self.metadata["version"],"recommendations":recommendations,
                "diagnostics":{"watched_collected":len(films),"ratings_found":sum(f.rating is not None for f in films),
                               "movies_matched":len(watched),"ratings_used":len(ratings),"unmatched":ignored},
                "warnings":(["Poucas avaliações identificadas: baixa evidência para personalização."] if len(ratings)<5 else [])+
                           ["Catálogo experimental antigo: MovieLens 100K; estimativas não calibradas para Letterboxd."]}
