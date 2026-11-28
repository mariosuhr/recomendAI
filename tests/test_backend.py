import json
import numpy as np
import pytest
from fastapi.testclient import TestClient
from recomendai.api import create_app
from recomendai.recommendation.catalog import Film, Catalog
from recomendai.errors import AppError
from recomendai.recommendation.legacy import Model
from recomendai.importers.csv import read_csv, import_history, MAX_FILE_BYTES

@pytest.fixture
def model(tmp_path):
    movies=[{"id":1,"title":"Toy Story","year":1995},{"id":2,"title":"GoldenEye","year":1995},{"id":3,"title":"Four Rooms","year":1995}]
    (tmp_path/'metadata.json').write_text(json.dumps({"format":1,"version":"test","k":50,"reg_user":15,"movies":movies}))
    np.savez(tmp_path/'model.npz',sim=np.array([[0,.5,0],[.5,0,0],[0,0,0]]),bi=np.array([.2,.1,0]),mu=3.)
    return Model(tmp_path)

def test_external_formula_and_exclusion(model):
    result=model.recommend([Film('toy-story','Toy Story',1995,4.5)],10)
    recs={r['id']:r for r in result['recommendations']}
    bu=(4.5-3-.2)/16
    assert set(recs)=={2,3}
    assert recs[2]['score']==pytest.approx(3+bu+.1+(4.5-3-bu-.2))
    assert recs[3]['score']==pytest.approx(3+bu)
    assert recs[3]['fallback'] and not recs[2]['fallback']
    assert result['diagnostics']['ratings_used']==1
    result=model.recommend([Film('a','Toy Story',1995,.5),Film('b','Four Rooms',1995,None)],10)
    assert [r['id'] for r in result['recommendations']]==[2]

def test_empty_candidates(model):
    result=model.recommend([Film('a','Toy Story',1995,4),Film('b','Four Rooms',1995,None),Film('c','GoldenEye',1995,None)],10)
    assert result['recommendations']==[]

def test_insufficient_history(model):
    with pytest.raises(AppError,match='Nenhuma avaliação'): model.recommend([Film('x','New Movie',2026,5)],10)

def test_catalog_conservative():
    cat=Catalog([{'id':1,'title':'Birds, The','year':1963},{'id':2,'title':'Dune','year':1984},{'id':3,'title':'Dune','year':1984}])
    assert cat.match(Film('a','The Birds',1963,None))==(1,None)
    assert cat.match(Film('b','Dune',1984,4))==(None,'ambiguous')
    assert cat.match(Film('b','Dune',2021,4))==(None,'not_found')
    assert cat.match(Film('c','Os Pássaros',1963,4))==(None,'not_found')
    assert cat.match(Film('c','The Birds',None,4))==(None,'missing_metadata')

def test_invalid_artifacts(tmp_path,monkeypatch):
    monkeypatch.setenv('MODEL_DIR',str(tmp_path))
    with pytest.raises(RuntimeError,match='recomendai-prepare'):
        with TestClient(create_app()): pass



RATINGS = b'Date,Name,Year,Letterboxd URI,Rating\n2026-11-23,Toy Story,1995,https://boxd.it/toy-story,4.5\n'
WATCHED = b'Date,Name,Year,Letterboxd URI\n2026-11-23,Toy Story,1995,https://boxd.it/toy-story\n2026-11-23,GoldenEye,1995,https://boxd.it/goldeneye\n'


def upload(client,ratings=RATINGS,watched=None,limit=10):
    files={'ratings_file':('ratings.csv',ratings,'text/csv')}
    if watched is not None: files['watched_file']=('watched.csv',watched,'text/csv')
    return client.post('/api/v1/recommendations',files=files,data={'limit':str(limit)})


def test_import_export_format():
    films=import_history(RATINGS,WATCHED)
    assert len(films)==2
    assert films[0].title=='Toy Story' and films[0].rating==4.5
    assert films[1].title=='GoldenEye' and films[1].rating is None


def test_unicode_bom_quotes_and_reordered_columns():
    data='\ufeffRating,Year,Name,Date,Letterboxd URI\r\n0.5,1984,"Paris, Texas",2026-11-23,https://boxd.it/x\r\n5,1963,Os Pássaros,,\r\n'.encode()
    films=read_csv(data,ratings=True)
    assert films[0].title=='Paris, Texas' and films[0].rating==.5
    assert films[1].title=='Os Pássaros'


@pytest.mark.parametrize('value',['0','5.5','4.2','NaN','Infinity','abc','-1'])
def test_invalid_rating(value):
    with pytest.raises(AppError) as exc: read_csv(f'Name,Year,Rating\nToy Story,1995,{value}\n'.encode(),ratings=True)
    assert exc.value.code=='INVALID_CSV'


@pytest.mark.parametrize('data',[b'',b'Name,Rating\nToy Story,4\n',b'Name,Year,Rating,Rating\nA,1995,4,4\n',b'Name;Year;Rating\nA;1995;4',b'Name,Year,Rating\nA,abc,4',b'Name,Year,Rating\n,1995,4',b'Name,Year,Rating\nA,1995,4,extra',b'Name,Year,Rating\n"broken,1995,4',b'Name,Year,Rating\nA,1995',b'\xff',b'PK\x00zip'])
def test_invalid_csv(data):
    with pytest.raises(AppError): read_csv(data,ratings=True)


def test_duplicate_rating_preserves_last_nonblank():
    data=b'Name,Year,Rating\nToy Story,1995,2\nToy Story,1995,4.5\nToy Story,1995,\n'
    films=import_history(data,WATCHED)
    assert len(films)==2
    assert films[0].rating==4.5


def test_blank_year_and_rating():
    films=read_csv(b'Name,Year,Rating\nUnknown,,4\nToy Story,1995,\n',ratings=True)
    assert films[0].year is None and films[1].rating is None


def test_api_csv_and_watched_exclusion(model):
    with TestClient(create_app(model)) as client:
        response=upload(client,watched=WATCHED)
        assert response.status_code==200
        data=response.json()
        assert [r['id'] for r in data['recommendations']]==[3]
        assert data['diagnostics']['watched_collected']==2
        assert data['diagnostics']['ratings_used']==1
        assert not any('Sem watched.csv' in w for w in data['warnings'])
        response=upload(client)
        assert len(response.json()['recommendations'])==2
        assert any('Sem watched.csv' in w for w in response.json()['warnings'])
        assert client.get('/health').status_code==200
        assert client.get('/docs').status_code==200


@pytest.mark.parametrize('limit',[0,51,'1.5'])
def test_api_invalid_limit(model,limit):
    with TestClient(create_app(model)) as client: assert upload(client,limit=limit).status_code==422


def test_missing_file_and_old_json_rejected(model):
    with TestClient(create_app(model)) as client:
        assert client.post('/api/v1/recommendations',json={'profile_url':'https://letterboxd.com/alice/'}).status_code==422
        assert client.post('/api/v1/recommendations',data={'limit':10}).status_code==422
        schema=client.get('/openapi.json').json()
        body=schema['paths']['/api/v1/recommendations']['post']['requestBody']['content']
        assert list(body)==['multipart/form-data']


def test_api_errors(model):
    with TestClient(create_app(model)) as client:
        assert upload(client,b'Name,Year\nToy Story,1995').json()['code']=='INVALID_CSV'
        assert upload(client,b'Name,Year,Rating\nNew Movie,2026,5').json()['code']=='INSUFFICIENT_HISTORY'
        assert upload(client,b'Name,Year,Rating\n').json()['code']=='INSUFFICIENT_HISTORY'
        assert upload(client,watched=b'bad').status_code==422
        result=upload(client,b'x'*(MAX_FILE_BYTES+1))
        assert result.status_code==413 and result.json()['code']=='FILE_TOO_LARGE'
        assert upload(client,watched=b'x'*(MAX_FILE_BYTES+1)).status_code==413


def test_api_reports_missing_metadata(model):
    data=RATINGS+b'2026-11-23,Unknown,,https://boxd.it/unknown,3\n'
    with TestClient(create_app(model)) as client:
        response=upload(client,data)
        assert response.status_code==200
        assert response.json()['diagnostics']['unmatched'][0]['reason']=='missing_metadata'


def test_row_limit(monkeypatch):
    monkeypatch.setattr('recomendai.importers.csv.MAX_ROWS',1)
    with pytest.raises(AppError): read_csv(b'Name,Year,Rating\nA,1995,4\nB,1995,3\n',ratings=True)
