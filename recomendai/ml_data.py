"""Immutable, user-disjoint experiment data; no service artifacts are modified."""
import hashlib,json
from pathlib import Path
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy import sparse

SEED=42

def dump(path,value):
    def clean(x):
        if isinstance(x,np.generic):x=x.item()
        if isinstance(x,float) and not np.isfinite(x):return None
        if isinstance(x,dict):return {str(k):clean(v) for k,v in x.items()}
        if isinstance(x,(list,tuple)):return [clean(v) for v in x]
        return x
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(clean(value),indent=2,default=str,allow_nan=False))
    temp.replace(path)

def partition(n,seed=SEED):
    order=np.random.default_rng(seed).permutation(n)
    splits=np.empty(n,dtype=np.uint8)
    a=int(n*.8);b=a+int(n*.1)
    splits[order[:a]]=0;splits[order[a:b]]=1;splits[order[b:]]=2
    return splits

def prepare(source,out):
    source=Path(source);out=Path(out)
    if (out/'manifest.json').exists():
        manifest=json.loads((out/'manifest.json').read_text())
        if not (out/'catalog_review.parquet').exists():
            raw=pq.read_table(source/'films.parquet')
            review=raw.filter(pc.is_null(raw['year']))
            pq.write_table(review,out/'catalog_review.parquet',compression='zstd')
            manifest['review_catalog_movies']=len(review);dump(out/'manifest.json',manifest)
        return manifest
    if out.exists() and any(out.iterdir()):raise ValueError('Incomplete output exists; choose a new directory')
    out.mkdir(parents=True,exist_ok=True)
    films=pq.read_table(source/'films.parquet')
    review=films.filter(pc.is_null(films['year']))
    pq.write_table(review,out/'catalog_review.parquet',compression='zstd')
    keep=pc.greater_equal(films['year'],1965).fill_null(False)
    films=films.filter(keep).sort_by([('film_slug','ascending')])
    slugs=films['film_slug'].combine_chunks()
    pf=pq.ParquetFile(source/'ratings.parquet')
    n=max(pf.metadata.row_group(i).column(0).statistics.max for i in range(pf.num_row_groups))+1
    splits=partition(n)
    values=[];indices=[];counts=np.zeros(n,dtype=np.int64)
    for batch in pf.iter_batches(batch_size=1_000_000):
        ix=pc.index_in(batch.column('film_slug'),value_set=slugs)
        selected=pc.is_valid(ix)
        ids=pc.filter(ix,selected).to_numpy().astype('int32')
        u=pc.filter(batch.column('user_id'),selected).to_numpy()
        r=pc.filter(batch.column('rating'),selected).to_numpy()
        indices.append(ids);values.append((r*2).astype('uint8'))
        counts+=np.bincount(u,minlength=n)
    matrix=sparse.csr_matrix((np.concatenate(values),np.concatenate(indices),np.r_[0,np.cumsum(counts)]),shape=(n,len(films)))
    if not matrix.has_sorted_indices:raise ValueError('Source must be sorted by user and film slug')
    sparse.save_npz(out/'history.npz',matrix)
    np.save(out/'splits.npy',splits)
    pq.write_table(films,out/'catalog.parquet',compression='zstd')
    manifest={'seed':SEED,'split_unit':'user','users':n,'split_counts':[int((splits==i).sum()) for i in range(3)],'catalog':len(films),'review_catalog_movies':len(review),'ratings':matrix.nnz,'min_year':1965,'min_train_support':20,'source':json.loads((source/'provenance.json').read_text())}
    dump(out/'manifest.json',manifest)
    return manifest

class Data:
    def __init__(self,path):
        self.path=Path(path)
        self.manifest=json.loads((self.path/'manifest.json').read_text())
        self.R=sparse.load_npz(self.path/'history.npz')
        self.splits=np.load(self.path/'splits.npy')
        self.catalog=pq.read_table(self.path/'catalog.parquet').to_pandas()
    def training_users(self,pilot=False,fraction=1.):
        if not 0<fraction<=1:raise ValueError('Training fraction must be in (0, 1]')
        users=np.flatnonzero(self.splits==0)
        if fraction<1:
            users=np.sort(np.random.default_rng(SEED).choice(users,max(1,int(len(users)*fraction)),replace=False))
        if pilot:
            users=np.sort(np.random.default_rng(SEED).choice(users,max(1,int(len(users)*.05)),replace=False))
        return users
    def training_summary(self,pilot=False,fraction=1.,matrix=None):
        users=self.training_users(pilot,fraction)
        r=self.R[users] if matrix is None else matrix
        counts=np.asarray((r!=0).sum(axis=0)).ravel()
        return {'fraction_of_train_users':fraction,'pilot_fraction':.05 if pilot else 1.,
                'users':len(users),'ratings':r.nnz,'collaborative_items':int((counts>=20).sum()),
                'catalog_items':r.shape[1],'user_ids_sha256':hashlib.sha256(users.astype('<i8').tobytes()).hexdigest(),
                'split_sha256':hashlib.sha256(self.splits.tobytes()).hexdigest(),'seed':SEED}
    def train(self,pilot=False,fraction=1.):
        r=self.R[self.training_users(pilot,fraction)].astype('float32');r.data/=2
        return r
    def episodes(self,split=1,limit=None):
        users=np.flatnonzero(self.splits==split)
        # Fixed randomized order avoids evaluating only the first/most convenient IDs.
        users=np.random.default_rng(SEED+split).permutation(users)
        yielded=0
        for u in users:
            row=self.R.getrow(u);n=row.nnz
            if n<10:continue
            order=np.random.default_rng(SEED+int(u)).permutation(n)
            cut=int(n*.8)
            if cut<5 or n-cut<5:continue
            context=order[:cut];hidden=order[cut:]
            yield int(u),row.indices[context],row.data[context].astype('float32')/2,row.indices[hidden],row.data[hidden].astype('float32')/2
            yielded+=1
            if limit and yielded>=limit:break
