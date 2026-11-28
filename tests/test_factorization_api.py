import hashlib
import json
from recomendai.ml.serialization import load_trained_model
from pathlib import Path
import numpy as np
import pytest
from fastapi.testclient import TestClient
from threadpoolctl import threadpool_limits
from recomendai.api import create_app
from recomendai.recommendation.catalog import Film
from recomendai.errors import AppError
from recomendai.recommendation.factorization import FactorizationModel,load_model,catalog_digest


@pytest.fixture
def bundle(tmp_path):
    movies=[{'id':slug,'title':title,'year':year} for slug,title,year in [
        ('inception','Inception',2010),('whiplash-2014','Whiplash',2014),
        ('parasite-2019','Parasite',2019),('rare','Rare',2026),('arrival-2016','Arrival',2016)]]
    np.savez(tmp_path/'model.npz',Q=np.array([[.2,.4],[.8,.1],[.3,.5],[0,0],[.1,.9]],dtype='float32'),
        itembias=np.array([.1,.2,.15,0,.3]),fallback=np.array([3.6,3.7,3.65,3.4,3.8]),
        count=np.array([30,40,25,2,30]),mu=3.5)
    metadata={'format':2,'algorithm':'matrix_factorization','version':'letterboxd-test','factors':2,
        'reg':.001,'min_train_support':20,'movies':movies,'catalog_sha256':catalog_digest(movies),
        'weights_sha256':hashlib.sha256((tmp_path/'model.npz').read_bytes()).hexdigest()}
    (tmp_path/'metadata.json').write_text(json.dumps(metadata))
    return tmp_path


def test_api_factorization_upload_and_exclude_unrated_watched(bundle,monkeypatch):
    monkeypatch.setenv('MODEL_DIR',str(bundle))
    ratings=b'Name,Year,Rating,Letterboxd URI\nInception,2010,4.5,https://letterboxd.com/film/inception/\nRare,2026,4,\nUnknown,2025,3,\n'
    watched=b'Name,Year\nWhiplash,2014\n'
    with TestClient(create_app()) as client:
        health=client.get('/health').json()
        assert health['algorithm']=='matrix_factorization' and health['personalized_movies']==4
        response=client.post('/api/v1/recommendations',files={'ratings_file':('ratings.csv',ratings),'watched_file':('watched.csv',watched)},data={'profile':'unrestricted'})
        assert response.status_code==200
        data=response.json();ids={r['id'] for r in data['recommendations']}
        assert ids=={'parasite-2019','arrival-2016'}
        assert data['model_version']=='letterboxd-test'
        diag=data['diagnostics']
        assert diag['movies_matched']==3 and diag['ratings_matched']==2
        assert diag['ratings_used']==1 and diag['ratings_without_support']==1
        assert diag['match_ratio']==pytest.approx(2/3) and diag['personalization_ratio']==pytest.approx(1/3)
        assert diag['unmatched'][0]['title']=='Unknown'
        assert any('cobertura baixa' in w for w in data['warnings'])
        assert not any('MovieLens' in w or 'Sem watched.csv' in w for w in data['warnings'])
        assert all(r['letterboxd_url']==f"https://letterboxd.com/film/{r['id']}/" for r in data['recommendations'])
        assert all(not r['fallback'] and .5<=r['estimated_rating']<=5 for r in data['recommendations'])


def test_canonical_uri_matches_translation_and_checks_year(bundle):
    catalog=FactorizationModel(bundle).catalog
    assert catalog.match(Film('https://letterboxd.com/film/inception/','A Origem',2010,4))==('inception',None)
    assert catalog.match(Film('https://letterboxd.com/film/inception/','A Origem',None,4))==('inception',None)
    assert catalog.match(Film('https://letterboxd.com/film/inception/','A Origem',2011,4))==(None,'metadata_conflict')
    assert catalog.match(Film('https://evil.test/film/inception/','A Origem',2010,4))==(None,'not_found')
    assert catalog.match(Film('https://boxd.it/short','Inception',2010,4))==('inception',None)
    assert catalog.match(Film('https://boxd.it/short','Inception',2020,4))==(None,'not_found')


def test_rare_candidate_uses_fallback_and_all_seen_is_empty(bundle):
    model=FactorizationModel(bundle)
    result=model.recommend([Film('x','Inception',2010,4)],50,profile='unrestricted')
    rare=next(r for r in result['recommendations'] if r['id']=='rare')
    assert rare['fallback'] and rare['score']==pytest.approx(3.4)
    films=[Film(m['id'],m['title'],m['year'],4 if i==0 else None) for i,m in enumerate(model.catalog.movies)]
    assert model.recommend(films,10,profile='unrestricted')['recommendations']==[]


@pytest.mark.parametrize('title,year',[('Missing',2025),('Rare',2026)])
def test_no_personalizable_ratings_rejected(bundle,title,year):
    with TestClient(create_app(FactorizationModel(bundle))) as client:
        response=client.post('/api/v1/recommendations',files={'ratings_file':('ratings.csv',f'Name,Year,Rating\n{title},{year},4\n'.encode())})
        assert response.status_code==422 and response.json()['code']=='INSUFFICIENT_HISTORY'


@pytest.mark.parametrize('target',['weights','catalog','dimensions','nonfinite'])
def test_invalid_factorization_bundle_rejected(bundle,target):
    meta=json.loads((bundle/'metadata.json').read_text())
    if target=='catalog':meta['movies'][0]['title']='Wrong title'
    elif target=='weights':(bundle/'model.npz').write_bytes(b'corrupt')
    else:
        with np.load(bundle/'model.npz',allow_pickle=False) as data:values={k:data[k].copy() for k in data.files}
        if target=='dimensions':values['Q']=values['Q'][:-1]
        else:values['Q'][0,0]=np.nan
        np.savez(bundle/'model.npz',**values)
        meta['weights_sha256']=hashlib.sha256((bundle/'model.npz').read_bytes()).hexdigest()
    (bundle/'metadata.json').write_text(json.dumps(meta))
    with pytest.raises(ValueError):load_model(bundle)


def test_default_api_uses_exported_selected_model(monkeypatch):
    path=Path('artifacts/letterboxd-factorization')
    if not path.exists():pytest.skip('Export selected factorization to run real-model API regression')
    monkeypatch.delenv('MODEL_DIR',raising=False)
    ratings=b'Name,Year,Rating\nInception,2010,4.5\nWhiplash,2014,5\nParasite,2019,4.5\nInterstellar,2014,4\nThe Batman,2022,4\n'
    watched=b'Name,Year,Letterboxd URI\nArrival,2016,https://letterboxd.com/film/arrival-2016/\n'
    with TestClient(create_app()) as client:
        health=client.get('/health').json()
        assert health['model_version'].startswith('letterboxd-2026-mf64-')
        assert health['catalog_movies']==133231 and health['personalized_movies']==118961
        assert client.app.state.model.catalog.match(Film('https://boxd.it/unknown','Arrival',2016,None))==(None,'ambiguous')
        response=client.post('/api/v1/recommendations',files={'ratings_file':('ratings.csv',ratings),'watched_file':('watched.csv',watched)},data={'limit':'20'})
        assert response.status_code==200
        data=response.json()
        assert len(data['recommendations'])==20 and data['diagnostics']['ratings_used']==5
        assert data['diagnostics']['movies_matched']==6
        assert not {'inception','whiplash-2014','parasite-2019','interstellar','the-batman','arrival-2016'}&{r['id'] for r in data['recommendations']}
        assert not any('MovieLens' in w for w in data['warnings'])


def test_exported_model_matches_evaluated_foldin_and_ranking():
    path=Path('artifacts/letterboxd-factorization');source=Path('experiments/letterboxd-v2-item20/final/factorization/model.pkl')
    if not path.exists() or not source.exists():pytest.skip('Requires selected local experimental artifact')
    pytest.importorskip('scipy')
    from recomendai.ml.evaluation import top10
    deployed=FactorizationModel(path)
    with source.open('rb') as f:evaluated=load_trained_model(f)
    ids=np.array([deployed.positions[s] for s in ['inception','whiplash-2014','parasite-2019','interstellar']])
    values=np.array([4.5,5.,4.5,4.],dtype='float32')
    rare=np.flatnonzero(~deployed.eligible)[:1]
    with threadpool_limits(limits=8):
        for context in [ids[:1],ids,np.r_[ids,rare]]:
            ratings=np.r_[values,np.array([3.],dtype='float32')][:len(context)]
            expected=evaluated.score(context,ratings);actual=deployed.score(context,ratings)
            assert np.array_equal(actual,expected)
            assert np.array_equal(top10(actual,context),top10(expected,context))
    assert deployed.metadata['source_model_sha256']==hashlib.sha256(source.read_bytes()).hexdigest()



def test_unicode_titles_do_not_collapse_into_false_matches():
    from recomendai.recommendation.catalog import Catalog,normalize
    cat=Catalog([{'id':'monster-2023','title':'怪物','year':2023}],letterboxd_slugs=True)
    assert cat.match(Film('unknown','怪物',2023,4))==('monster-2023',None)
    assert cat.match(Film('unknown','犬',2023,4))==(None,'not_found')
    assert normalize('ガ')!=normalize('カ')
    assert normalize('Os Pássaros')==normalize('Os Passaros')
    assert cat.match(Film('unknown','...',2023,4))==(None,'not_found')
