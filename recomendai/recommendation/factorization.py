"""NumPy-only serving for the selected explicit matrix-factorization model."""
import hashlib
import json
from pathlib import Path
import numpy as np
from recomendai.recommendation.catalog import Catalog
from recomendai.errors import AppError
from recomendai.recommendation.candidate_policy import CandidatePolicy
from recomendai.recommendation.franchise_diversity import diversify_ranking, franchise_key
from recomendai.recommendation.serving_exclusions import AUDITED_EXCLUDED_SLUGS

DEFAULT_MODEL_DIR = 'artifacts/letterboxd-factorization-mainstream-v3'


def catalog_digest(movies):
    return hashlib.sha256(json.dumps(movies,ensure_ascii=False,separators=(',',':')).encode('utf8')).hexdigest()


class FactorizationModel:
    def __init__(self,path):
        path=Path(path)
        self.metadata=json.loads((path/'metadata.json').read_text(encoding='utf8'))
        meta=self.metadata
        if meta['format']!=2 or meta['algorithm']!='matrix_factorization':raise ValueError('Unsupported factorization artifact')
        movies=meta['movies'];n=len(movies)
        if not n or any(not isinstance(m['id'],str) or not m['id'] or '/' in m['id'] or m['year'] is None for m in movies):
            raise ValueError('Invalid Letterboxd catalog')
        if len({m['id'] for m in movies})!=n:raise ValueError('Duplicate catalog IDs')
        if catalog_digest(movies)!=meta['catalog_sha256']:raise ValueError('Catalog checksum mismatch')
        if hashlib.sha256((path/'model.npz').read_bytes()).hexdigest()!=meta['weights_sha256']:raise ValueError('Weights checksum mismatch')
        with np.load(path/'model.npz',allow_pickle=False) as data:
            self.Q=data['Q'].copy();self.itembias=data['itembias'].copy()
            self.fallback=data['fallback'].copy();self.count=data['count'].copy();self.mu=float(data['mu'])
        self.reg=float(meta['reg']);self.fold_in_reg=float(meta.get('fold_in_reg',self.reg));self.min_support=int(meta['min_train_support'])
        if self.Q.shape!=(n,meta['factors']) or any(a.shape!=(n,) for a in [self.itembias,self.fallback,self.count]):
            raise ValueError('Artifact dimensions')
        if not all(np.isfinite(a).all() for a in [self.Q,self.itembias,self.fallback,self.count]) or not np.isfinite(self.mu):
            raise ValueError('Non-finite artifact')
        if not np.issubdtype(self.count.dtype,np.integer) or (self.count<0).any() or not np.isfinite(self.reg) or self.reg<=0 or not np.isfinite(self.fold_in_reg) or self.fold_in_reg<=0 or self.min_support<1:
            raise ValueError('Invalid factorization parameters')
        self.eligible=self.count>=self.min_support
        if not self.eligible.any():raise ValueError('No movies meet training support')
        self.catalog=Catalog(movies,letterboxd_slugs=True)
        self.positions={m['id']:i for i,m in enumerate(movies)}
        self.franchises = tuple(map(franchise_key, movies))
        self.audited_exclusions = np.array(
            [self.positions[slug] for slug in AUDITED_EXCLUDED_SLUGS if slug in self.positions],
            dtype=int,
        )

    def score(self,ids,ratings):
        # Same regularized fold-in and dtype/operation order as the evaluated model.
        selected=self.eligible[ids];ids=ids[selected];ratings=ratings[selected]
        out=self.fallback.copy()
        if not len(ids):return out
        x=np.column_stack([self.Q[ids],np.ones(len(ids),dtype='float32')])
        y=ratings-self.mu-self.itembias[ids]
        penalty=np.eye(self.Q.shape[1]+1,dtype='float32')*self.fold_in_reg
        solution=np.linalg.solve(x.T@x+penalty,x.T@y)
        out[self.eligible]=self.mu+self.itembias[self.eligible]+self.Q[self.eligible]@solution[:-1]+solution[-1]
        return out

    def recommend(self,films,limit,*,profile='mainstream',min_runtime_minutes=None,min_letterboxd_ratings=None,exclude_concerts=None,exclude_extras=None,max_letterboxd_ratings=None,genres=None):
        policy=CandidatePolicy(profile=profile,min_runtime_minutes=min_runtime_minutes,
            min_letterboxd_ratings=min_letterboxd_ratings,exclude_concerts=exclude_concerts,exclude_extras=exclude_extras,
            max_letterboxd_ratings=max_letterboxd_ratings,genres=genres or ())
        watched=set();ratings={};ignored=[]
        for film in films:
            movie_id,reason=self.catalog.match(film)
            if reason:
                ignored.append({'title':film.title,'year':film.year,'reason':reason});continue
            index=self.positions[movie_id];watched.add(index)
            if film.rating is not None:ratings[index]=film.rating
        if not ratings:
            raise AppError('INSUFFICIENT_HISTORY','Nenhuma avaliação identificada no catálogo Letterboxd.',422)
        ids=np.array(sorted(ratings),dtype=int);values=np.array([ratings[i] for i in ids],dtype='float32')
        used=int(self.eligible[ids].sum())
        if not used:
            raise AppError('INSUFFICIENT_HISTORY','As avaliações identificadas não têm suporte suficiente no treino para personalizar. Importe mais avaliações.',422)
        scores=self.score(ids,values)
        if not np.isfinite(scores).all():raise AppError('MODEL_ERROR','O modelo não conseguiu calcular recomendações válidas.',500)
        # Policy applies only to outputs. All matched, supported ratings above contribute to fold-in.
        candidate_mask,filters=policy.evaluate(self.catalog.movies)
        # This serving restriction also applies with unrestricted filters.
        excluded_by_audit = int(candidate_mask[self.audited_exclusions].sum())
        candidate_mask[self.audited_exclusions] = False
        filters['candidate_eligible'] -= excluded_by_audit
        filters['candidate_excluded'] += excluded_by_audit
        filters['excluded_by_reason']['audited_exclusion'] = int(self.audited_exclusions.size)
        candidate_mask[list(watched)]=False
        filters['candidate_unseen']=int(candidate_mask.sum())
        filters['candidate_watched']=filters['candidate_eligible']-filters['candidate_unseen']
        # Stable catalog-order tie-break, including the unrestricted offline-evaluator ranking.
        candidates=np.flatnonzero(candidate_mask & np.isfinite(scores))
        ranked = candidates[np.lexsort((candidates, -scores[candidates]))]
        chosen = (diversify_ranking(ranked, self.franchises, limit)
                  if profile == 'mainstream' else ranked[:limit])
        outside_scale=(scores<.5)|(scores>5)
        raw_scores_outside_scale=int(outside_scale[candidates].sum())
        estimated_ratings_clipped=int(outside_scale[chosen].sum())
        recommendations=[]
        for index in chosen:
            movie=self.catalog.movies[index]
            recommendations.append({key:movie[key] for key in ('id','title','year')})
            recommendations[-1].update({'letterboxd_url':f"https://letterboxd.com/film/{movie['id']}/",
                'score':float(scores[index]),'estimated_rating':float(np.clip(scores[index],.5,5)),
                'fallback':not bool(self.eligible[index])})
        found=sum(f.rating is not None for f in films)
        warnings=[]
        if len(chosen) < min(limit, len(ranked)):
            warnings.append('Os candidatos disponíveis não preenchem a lista sem exceder o limite de filmes da mesma franquia.')
        if estimated_ratings_clipped:
            warnings.append('Há recomendações com pontuações fora da escala de 0,5 a 5. A nota estimada é limitada à escala e não representa confiança na previsão.')
        if not len(candidates):warnings.append('Nenhum candidato atende aos filtros após excluir os assistidos; os filtros não foram relaxados. Consulte filters para contagens e motivos.')
        if any(value for reason,value in filters['excluded_by_reason'].items() if 'missing' in reason):
            warnings.append('Metadados necessários aos filtros estão ausentes em parte do catálogo; esses candidatos foram excluídos.')
        if ignored:warnings.append('Há filmes importados que não puderam ser identificados com segurança; consulte diagnostics.unmatched. A exclusão de assistidos se aplica aos filmes identificados.')
        if used<5:warnings.append('Poucas avaliações com suporte no treino: baixa evidência para personalização.')
        if used/found<.5:warnings.append(f'Apenas {used} de {found} avaliações foram usadas na personalização; cobertura baixa.')
        if used<len(ratings):warnings.append(f'{len(ratings)-used} avaliações identificadas não atingem o suporte mínimo no treino e não foram usadas para calcular o perfil.')
        return {'model_version':self.metadata['version'],'recommendations':recommendations,
            'diagnostics':{'watched_collected':len(films),'ratings_found':found,'movies_matched':len(watched),
                'ratings_matched':len(ratings),'ratings_used':used,'ratings_without_support':len(ratings)-used,
                'match_ratio':len(ratings)/found,'personalization_ratio':used/found,
                'raw_scores_outside_scale':raw_scores_outside_scale,'estimated_ratings_clipped':estimated_ratings_clipped,'unmatched':ignored},
            'warnings':warnings,'filters':filters}


def load_model(path):
    return FactorizationModel(path)
