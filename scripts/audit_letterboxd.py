"""Stream all public ratings; audit data integrity without fitting a model."""
import json
from pathlib import Path
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

folder=Path('.data/letterboxd2026')
films=pq.read_table(folder/'films.parquet',columns=['film_slug','year','num_ratings','tmdb_id']).sort_by([('film_slug','ascending')])
slugs=films['film_slug'].combine_chunks()
assert len(pc.unique(slugs))==len(slugs) and slugs.null_count==0
expected=films['num_ratings'].to_numpy()
years=films['year'].to_numpy()
pf=pq.ParquetFile(folder/'ratings.parquet')
assert set(pf.schema_arrow.names)=={'user_id','film_slug','rating'}
user_position=pf.schema_arrow.get_field_index('user_id')
max_user=max(pf.metadata.row_group(i).column(user_position).statistics.max for i in range(pf.num_row_groups))
counts=np.zeros(len(films),dtype=np.int64);users=np.zeros(max_user+1,dtype=np.int64)
scores=np.zeros(10,dtype=np.int64)
previous=-1;total=0
for batch in pf.iter_batches(batch_size=1_000_000):
    assert all(batch.column(i).null_count==0 for i in range(batch.num_columns))
    u=batch.column('user_id').to_numpy().astype(np.int64)
    column=pc.index_in(batch.column('film_slug'),value_set=slugs)
    assert column.null_count==0,'Rating refers to an unknown film'
    i=column.to_numpy().astype(np.int64)
    r=batch.column('rating').to_numpy()
    assert ((r>=.5)&(r<=5)&np.isfinite(r)&(r*2%1==0)).all(),'Invalid explicit rating'
    key=u*(len(films)+1)+i
    assert int(key[0])>previous and np.all(key[1:]>key[:-1]),'Unsorted or duplicate user/film pair'
    previous=int(key[-1])
    counts+=np.bincount(i,minlength=len(films));users+=np.bincount(u,minlength=len(users))
    scores+=np.bincount((r*2).astype(int)-1,minlength=10)
    total+=len(batch)
    if total%10_000_000==0:print('Audited:',total,flush=True)
assert np.array_equal(counts,expected),'Metadata rating counts disagree with actual table'
assert total==141455748 and int((users>0).sum())==263100
assert int(counts.min())>=20
keep=(years>=1965)&(counts>=20)
result={'source_revision':json.loads((folder/'provenance.json').read_text())['revision'],
        'ratings':total,'users':int((users>0).sum()),'films':len(films),
        'rating_distribution':{str((i+1)/2):int(n) for i,n in enumerate(scores)},
        'integrity':{'all_rows_scanned':True,'no_nulls':True,'rating_scale_valid':True,
                     'sorted_unique_user_film_pairs':True,'all_films_match_catalog':True,
                     'metadata_counts_match':True,'minimum_user_ratings':int(users[users>0].min()),
                     'minimum_movie_ratings':int(counts.min())},
        'selected_policy':{'min_year':1965,'min_ratings':20,'collaborative_movies':int(keep.sum()),
                           'collaborative_ratings':int(counts[keep].sum()),'unknown_year_catalog_only':int(np.isnan(years).sum()),
                           'rare_movies_unavailable_in_source':True},
        'limitations':['No rating timestamps in the published table.',
                       'Human identity and profession cannot be verified from pseudonymous IDs and ratings.',
                       'No model has been fitted or evaluated by this audit.']}
out=Path('reports/letterboxd2026');out.mkdir(parents=True,exist_ok=True)
(out/'ratings_audit.json').write_text(json.dumps(result,indent=2),encoding='utf8')
print(json.dumps(result,indent=2))
