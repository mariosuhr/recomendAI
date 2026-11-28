"""Prepare compact collaborative data and a separate catalog; does not fit a model."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from scipy import sparse

DTYPES = {'userId':'uint32','movieId':'uint32','rating':'float32','timestamp':'uint32'}


def prepare_dataset(dataset, output, min_ratings=20, min_year=1965, train_before=None):
    if min_ratings < 1: raise ValueError('min_ratings must be positive')
    output = Path(output)
    if output.exists(): raise ValueError('Output already exists; choose a new directory')
    cutoff = None if train_before is None else int(pd.Timestamp(train_before, tz='UTC').timestamp())
    digest = hashlib.sha256()
    with open(dataset,'rb') as file:
        while chunk := file.read(1024*1024): digest.update(chunk)
    with zipfile.ZipFile(dataset) as archive:
        movies = pd.read_csv(archive.open('ml-32m/movies.csv'))
        links = pd.read_csv(archive.open('ml-32m/links.csv'))
        movies = movies.merge(links, on='movieId', how='left', validate='one_to_one')
        movies['year'] = movies.title.str.extract(r'\((\d{4})\)\s*$')[0].astype('Int16')
        size = int(movies.movieId.max())+1
        known = np.zeros(size, dtype=bool); known[movies.movieId] = True
        support = np.zeros(size, dtype=np.int64)
        max_user = 0; source_rows = 0
        def chunks():
            with archive.open('ml-32m/ratings.csv') as file:
                yield from pd.read_csv(file,dtype=DTYPES,chunksize=1_000_000)
        for frame in chunks():
            source_rows += len(frame)
            max_user = max(max_user,int(frame.userId.max()))
            ids = frame.movieId.to_numpy()
            if ids.max() >= size or not known[ids].all(): raise ValueError('Rating outside catalog')
            values = frame.rating.to_numpy()
            if not (np.isfinite(values).all() and ((values>=.5)&(values<=5)&(values*2%1==0)).all()):
                raise ValueError('Invalid rating scale')
            selected = frame if cutoff is None else frame.loc[frame.timestamp < cutoff]
            support += np.bincount(selected.movieId, minlength=size)
        movies['support_count'] = support[movies.movieId]
        old = movies.year.lt(min_year).fillna(False)
        catalog = movies.loc[~old].copy().sort_values('movieId').reset_index(drop=True)
        eligible = catalog.year.notna() & catalog.support_count.ge(min_ratings)
        catalog['collaborative_eligible'] = eligible
        catalog['status'] = np.where(catalog.year.isna(),'missing_release_year',np.where(eligible,'collaborative','rare'))
        eligible_ids = catalog.loc[eligible,'movieId'].to_numpy()
        lookup = np.full(size,-1,dtype=np.int32)
        lookup[eligible_ids] = np.arange(len(eligible_ids),dtype=np.int32)
        catalog['matrix_column'] = pd.array([int(lookup[i]) if lookup[i]>=0 else None for i in catalog.movieId],dtype='Int32')
        n = int(support[eligible_ids].sum())
        if n == 0: raise ValueError('No ratings survive the selected filters')
        indices = np.empty(n,dtype=np.int32)
        values = np.empty(n,dtype=np.uint8)
        user_counts = np.zeros(max_user+1,dtype=np.int64)
        schema = pa.schema([('userId',pa.uint32()),('movieId',pa.uint32()),('rating_x2',pa.uint8()),('timestamp',pa.uint32())])
        output.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.prepare-',dir=output.parent) as tmp:
            folder = Path(tmp)
            position = 0; previous = -1
            with pq.ParquetWriter(folder/'ratings.parquet',schema,compression='zstd') as writer:
                for frame in chunks():
                    mask = lookup[frame.movieId.to_numpy()]>=0
                    if cutoff is not None: mask &= frame.timestamp.to_numpy()<cutoff
                    frame = frame.loc[mask]
                    if frame.empty: continue
                    u = frame.userId.to_numpy(dtype=np.int64)
                    i = frame.movieId.to_numpy(dtype=np.int64)
                    keys = (u<<32)|i
                    if keys[0]<=previous or np.any(keys[1:]<=keys[:-1]): raise ValueError('Ratings must be sorted unique user/movie pairs')
                    previous = int(keys[-1])
                    count = len(frame)
                    indices[position:position+count] = lookup[i]
                    encoded = (frame.rating.to_numpy()*2).astype(np.uint8)
                    values[position:position+count] = encoded
                    user_counts += np.bincount(u,minlength=len(user_counts))
                    writer.write_table(pa.Table.from_arrays([pa.array(frame.userId),pa.array(frame.movieId),pa.array(encoded),pa.array(frame.timestamp)],schema=schema))
                    position += count
            if position != n: raise ValueError('Rating counts changed between passes')
            indptr = np.concatenate(([0],np.cumsum(user_counts)))
            matrix = sparse.csr_matrix((values,indices,indptr),shape=(len(user_counts),len(eligible_ids)))
            active_users = np.flatnonzero(user_counts)
            matrix = matrix[active_users].tocsr()
            if matrix.nnz != n or not matrix.has_sorted_indices: raise ValueError('Invalid sparse representation')
            sparse.save_npz(folder/'ratings_x2.npz',matrix,compressed=True)
            pd.DataFrame({'userId':active_users.astype('uint32'),'matrix_row':np.arange(len(active_users),dtype='uint32')}).to_parquet(folder/'users.parquet',index=False,compression='zstd')
            catalog.to_parquet(folder/'catalog.parquet',index=False,compression='zstd')
            manifest = {'format':1,'source':'MovieLens 32M','source_sha256':digest.hexdigest(),
                        'policy':{'min_year':min_year,'min_ratings':min_ratings,'train_before':train_before,
                                  'unknown_year':'catalog_only','rare_movies':'catalog_only'},
                        'source_ratings':source_rows,'source_movies':len(movies),
                        'catalog_movies':len(catalog),'removed_pre_cutoff_movies':int(old.sum()),
                        'rare_catalog_movies':int((catalog.status=='rare').sum()),'unknown_year_catalog_movies':int(catalog.year.isna().sum()),
                        'collaborative_movies':len(eligible_ids),'collaborative_users':len(active_users),'collaborative_ratings':n,
                        'matrix_shape':list(matrix.shape),'matrix_nnz':matrix.nnz,'matrix_dtype':str(matrix.dtype),
                        'rating_scale':'rating_x2 stores integer half-stars; convert to float32 and divide by 2 before model calculations',
                        'matrix_memory_bytes':matrix.data.nbytes+matrix.indices.nbytes+matrix.indptr.nbytes,
                        'evaluation_status':'prepared_only; not fitted or accuracy-tested; use train-before for temporal evaluation',
                        'created_at':datetime.now(timezone.utc).isoformat()}
            manifest['files_bytes']={p.name:p.stat().st_size for p in folder.iterdir() if p.is_file()}
            (folder/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
            folder.rename(output)
    return manifest


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset',default='.data/ml-32m.zip')
    parser.add_argument('--output',default='.data/processed/ml32m-1965-min20')
    parser.add_argument('--min-ratings',type=int,default=20)
    parser.add_argument('--min-year',type=int,default=1965)
    parser.add_argument('--train-before',help='Exclusive UTC date for train-only filtering, e.g. 2023-01-01')
    args=parser.parse_args()
    print(json.dumps(prepare_dataset(args.dataset,args.output,args.min_ratings,args.min_year,args.train_before),indent=2))

if __name__=='__main__': main()
