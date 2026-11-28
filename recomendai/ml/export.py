"""Export a trusted, selected local experiment into safe NumPy/JSON serving files."""
import argparse
import hashlib
import json
from io import BytesIO
from .serialization import load_trained_model
from pathlib import Path
import tempfile
import numpy as np
from recomendai.recommendation.factorization import FactorizationModel,catalog_digest


DEFAULT_EXPORT_DIR = 'artifacts/letterboxd-factorization'

def export_factorization(root,output):
    import pyarrow.parquet as pq
    root=Path(root).resolve();output=Path(output)
    selection=json.loads((root/'reports/selection.json').read_text())
    complete=json.loads((root/'reports/complete.json').read_text())
    if selection['winner']!='factorization' or complete['winner']!='factorization':raise ValueError('Factorization is not the selected model')
    config=json.loads((root/'final/factorization/configuration.json').read_text())
    raw=(root/'final/factorization/model.pkl').read_bytes();source_sha=hashlib.sha256(raw).hexdigest()
    recovery=root/'reports/recovery.json'
    if recovery.exists() and json.loads(recovery.read_text())['model_sha256']['factorization']!=source_sha:
        raise ValueError('Selected model checksum mismatch')
    # Only the trusted local training artifact is unpickled, never an API input.
    model=load_trained_model(BytesIO(raw))
    if model.name!='factorization' or model.net is not None:raise ValueError('Expected a completed inference model')
    reference=root/'data_reference.json'
    data=Path(json.loads(reference.read_text())['path']) if reference.exists() else root/'data'
    catalog=pq.read_table(data/'catalog.parquet',columns=['film_slug','title','year']).to_pylist()
    movies=[]
    for row in catalog:
        suffix=f" ({row['year']})";title=row['title']
        if title.endswith(suffix):title=title[:-len(suffix)]
        movies.append({'id':row['film_slug'],'title':title,'year':int(row['year'])})
    if len(movies)!=len(model.count):raise ValueError('Catalog/model alignment mismatch')
    if output.exists():raise ValueError('Output already exists; reuse it or choose a new directory')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent,prefix='.factorization-export-') as folder:
        stage=Path(folder)/'bundle';stage.mkdir()
        np.savez_compressed(stage/'model.npz',Q=model.Q,itembias=model.itembias,fallback=model.fallback,count=model.count,mu=model.mu)
        metadata={'format':2,'algorithm':'matrix_factorization',
            'version':f'letterboxd-2026-mf{model.factors}-{source_sha[:8]}-v1','id_namespace':'letterboxd_film_slug',
            'factors':model.factors,'reg':model.reg,'min_train_support':20,'min_year':1965,
            'rating_min':.5,'rating_max':5,'movies':movies,'catalog_sha256':catalog_digest(movies),
            'weights_sha256':hashlib.sha256((stage/'model.npz').read_bytes()).hexdigest(),
            'source_model_sha256':source_sha,'source':config['source'],'training_data':config['training_data'],
            'epochs_completed':model.epoch,'selected_on':'validation','experiment':str(root)}
        (stage/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,separators=(',',':')),encoding='utf8')
        FactorizationModel(stage) # Validate the complete bundle before making it visible.
        stage.rename(output)
    return {k:metadata[k] for k in ['version','factors','source_model_sha256']}


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',default='experiments/letterboxd-v2-item20');p.add_argument('--output',default=DEFAULT_EXPORT_DIR)
    a=p.parse_args();print(json.dumps(export_factorization(a.root,a.output),indent=2))


if __name__=='__main__':main()
