"""Optional numerical regression against the original notebook's held-out result."""
import io
import os
import zipfile
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from recomendai.ml.prepare import prepare
from recomendai.recommendation.legacy import Model
from recomendai.api import create_app

DATASET = os.getenv('MOVIELENS_ZIP')
pytestmark = pytest.mark.skipif(not DATASET,reason='Set MOVIELENS_ZIP to run reference regression')

def test_reference_and_full_api(tmp_path):
    fitted=prepare(DATASET,tmp_path)
    with zipfile.ZipFile(DATASET) as archive:
        def read(name):
            return pd.read_csv(io.BytesIO(archive.read('ml-100k/'+name)),sep='\t',names=['user_id','item_id','rating','timestamp'])
        train,test=read('u1.base'),read('u1.test')
    pred,_=fitted.predict(test)
    assert np.sqrt(np.mean((test.rating.to_numpy()-pred)**2))==pytest.approx(.9410394212638097,abs=1e-12)
    model=Model(tmp_path)
    # Real trained model + CSV parser + API, with no network access.
    data=b'Date,Name,Year,Letterboxd URI,Rating\n2026-11-23,Toy Story,1995,https://boxd.it/2a11,4.5\n'
    with TestClient(create_app(model)) as client:
        response=client.post('/api/v1/recommendations',files={'ratings_file':('ratings.csv',data,'text/csv')})
        assert response.status_code==200
        body=response.json()
        assert len(body['recommendations'])==10
        assert body['diagnostics']['ratings_used']==1
        assert all(movie['id']!=1 for movie in body['recommendations'])
