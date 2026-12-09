import json
import zipfile
import numpy as np
import pytest

pd = pytest.importorskip("pandas")
pytest.importorskip('pyarrow')
pytest.importorskip('scipy')
from scipy import sparse
from recomendai.ml.dataset import prepare_dataset

@pytest.fixture
def dataset(tmp_path):
    archive=tmp_path/'source.zip'
    rows=[]
    for user in range(1,21):
        rows.extend([(user,1,4,1609459200),(user,2,.5 if user==1 else 4.5,1672531200 if user==20 else 1609459200),(user,5,5,1609459200)])
    rows.extend([(1,3,3.5,1609459200),(2,4,4,1609459200)])
    data=pd.DataFrame(rows,columns=['userId','movieId','rating','timestamp']).sort_values(['userId','movieId'])
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('ml-32m/movies.csv','movieId,title,genres\n1,Old (1964),Drama\n2,Boundary (1965),Drama\n3,Rare (2000),Drama\n4,Unknown,Drama\n5,Common (2000),Drama\n')
        z.writestr('ml-32m/links.csv','movieId,imdbId,tmdbId\n1,1,11\n2,2,22\n3,3,33\n4,4,44\n5,5,55\n')
        z.writestr('ml-32m/ratings.csv',data.to_csv(index=False))
    return archive


def test_sparse_filters_catalog_and_exact_half_stars(dataset,tmp_path):
    out=tmp_path/'prepared'
    result=prepare_dataset(dataset,out)
    catalog=pd.read_parquet(out/'catalog.parquet')
    assert set(catalog.movieId)=={2,3,4,5}
    assert catalog.loc[catalog.movieId==3,'status'].item()=='rare'
    assert catalog.loc[catalog.movieId==4,'status'].item()=='missing_release_year'
    assert result['collaborative_movies']==2 and result['collaborative_ratings']==40
    assert result['matrix_shape']==[20,2]
    matrix=sparse.load_npz(out/'ratings_x2.npz')
    assert matrix.dtype==np.uint8 and matrix.nnz==40
    assert matrix[0,0]==1 and matrix[1,0]==9
    ratings=pd.read_parquet(out/'ratings.parquet')
    assert set(ratings.movieId)=={2,5}
    assert sorted(ratings.rating_x2.unique())==[1,9,10]
    users=pd.read_parquet(out/'users.parquet')
    assert users.userId.tolist()==list(range(1,21))
    assert users.matrix_row.tolist()==list(range(20))
    assert pd.isna(catalog.loc[catalog.movieId==3,'matrix_column'].item())
    assert json.loads((out/'manifest.json').read_text())['policy']['min_year']==1965
    with pytest.raises(ValueError,match='already exists'):prepare_dataset(dataset,out)


def test_support_is_computed_only_on_train(dataset,tmp_path):
    out=tmp_path/'temporal'
    result=prepare_dataset(dataset,out,train_before='2023-01-01')
    catalog=pd.read_parquet(out/'catalog.parquet')
    assert result['collaborative_movies']==1 and result['collaborative_ratings']==20
    assert catalog.loc[catalog.movieId==2,'status'].item()=='rare'
    assert catalog.loc[catalog.movieId==2,'support_count'].item()==19
    ratings=pd.read_parquet(out/'ratings.parquet')
    assert ratings.timestamp.lt(1672531200).all()


def test_empty_dataset_fails_without_output(dataset,tmp_path):
    out=tmp_path/'empty'
    with pytest.raises(ValueError,match='No ratings'):prepare_dataset(dataset,out,min_ratings=100)
    assert not out.exists()
