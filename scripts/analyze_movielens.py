"""Descriptive pruning audit. Does NOT train a model or claim accuracy retention.

Run: .venv/bin/python scripts/analyze_movielens.py --dataset .data/ml-32m.zip
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import zipfile
import numpy as np
import pandas as pd

THRESHOLDS = [1, 5, 10, 20, 50, 100, 200]
CUTOFF = int(datetime(2023, 1, 1, tzinfo=timezone.utc).timestamp())
DTYPES = {'userId':'uint32','movieId':'uint32','rating':'float32','timestamp':'int64'}

def analyze(dataset, output):
    started = datetime.now(timezone.utc)
    digest = hashlib.md5()
    with open(dataset,'rb') as file:
        while chunk := file.read(1024*1024): digest.update(chunk)
    with zipfile.ZipFile(dataset) as archive:
        movies = pd.read_csv(archive.open('ml-32m/movies.csv'))
        links = pd.read_csv(archive.open('ml-32m/links.csv'))
        maximum = int(movies.movieId.max())+1
        counts = np.zeros(maximum,dtype=np.int64)
        training = counts.copy()
        rating_sum = np.zeros(maximum)
        users = np.zeros(250_000,dtype=np.int64)
        minimum_time, maximum_time = 2**63-1, 0
        year_counts = {}
        total = 0
        previous_key = -1
        with archive.open('ml-32m/ratings.csv') as file:
            for chunk in pd.read_csv(file,dtype=DTYPES,chunksize=2_000_000):
                u = chunk.userId.to_numpy(dtype=np.int64)
                i = chunk.movieId.to_numpy(dtype=np.int64)
                r = chunk.rating.to_numpy()
                t = chunk.timestamp.to_numpy()
                assert i.max()<maximum and u.max()<len(users)
                assert np.isfinite(r).all() and ((r>=.5)&(r<=5)&(r*2==np.floor(r*2))).all()
                key=(u<<32)|i
                assert int(key[0])>previous_key and np.all(key[1:]>key[:-1]), 'Unexpected ordering/duplicate pair'
                previous_key=int(key[-1])
                counts+=np.bincount(i,minlength=maximum)
                training+=np.bincount(i[t<CUTOFF],minlength=maximum)
                rating_sum+=np.bincount(i,weights=r,minlength=maximum)
                users+=np.bincount(u,minlength=len(users))
                minimum_time=min(minimum_time,int(t.min()));maximum_time=max(maximum_time,int(t.max()))
                by_year=pd.to_datetime(t,unit='s',utc=True).year.value_counts()
                for year,n in by_year.items():year_counts[int(year)]=year_counts.get(int(year),0)+int(n)
                total+=len(chunk)
                print('First pass:',total,flush=True)
        ids=movies.movieId.to_numpy()
        support=counts[ids]
        release=movies.title.str.extract(r'\((\d{4})\)\s*$')[0].astype('Int64')
        assert int(support.sum())==total
        assert total==32_000_204 and int((users>0).sum())==200_948 and len(movies)==87_585
        active=users[users>0]
        def pct(value,denominator=total): return round(float(value)*100/denominator,5) if denominator else None
        def support_scenario(mask,label):
            n=int(mask.sum());rows=int(support[mask].sum())
            return {'filter':label,'movies':n,'ratings':rows,'ratings_retained_pct':pct(rows),
                    'movies_retained_pct':pct(n,len(movies)),'dense_similarity_float32_GiB':round(n*n*4/1024**3,3)}
        thresholds=[support_scenario(support>=k,f'min_{k}_ratings') for k in THRESHOLDS]
        years=[support_scenario(release.ge(year).fillna(False).to_numpy(dtype=bool),f'release_since_{year}') for year in [1950,1970,1980,1990,2000,2010]]
        buckets=[]
        for lo,hi in [(0,1),(1,5),(5,10),(10,20),(20,50),(50,100),(100,500),(500,1000),(1000,2**63-1)]:
            mask=(support>=lo)&(support<hi)
            buckets.append({'min':lo,'max_exclusive':hi,'movies':int(mask.sum()),'ratings':int(support[mask].sum())})
        # A future evaluation must choose filters from train only, never test.
        # These are candidate-availability ceilings, NOT measured model accuracy.
        masks=[training>=k for k in THRESHOLDS]
        retained_users=[np.zeros_like(users) for _ in THRESHOLDS]
        retained_test=np.zeros(len(masks),dtype=np.int64)
        retained_positive=np.zeros(len(masks),dtype=np.int64)
        test_users=np.zeros_like(users);test_total=0;test_positive=0
        with archive.open('ml-32m/ratings.csv') as file:
            for chunk in pd.read_csv(file,dtype=DTYPES,chunksize=2_000_000):
                u=chunk.userId.to_numpy(dtype=np.int64);i=chunk.movieId.to_numpy(dtype=np.int64)
                r=chunk.rating.to_numpy();t=chunk.timestamp.to_numpy()
                tr=t<CUTOFF;te=~tr;positive=te&(r>=4)
                test_total+=int(te.sum());test_positive+=int(positive.sum())
                test_users+=np.bincount(u[te],minlength=len(users))
                for pos,mask in enumerate(masks):
                    kept=mask[i]
                    retained_users[pos]+=np.bincount(u[tr&kept],minlength=len(users))
                    retained_test[pos]+=int((te&kept).sum())
                    retained_positive[pos]+=int((positive&kept).sum())
        temporal=[]
        for pos,k in enumerate(THRESHOLDS):
            eligible=retained_users[pos]
            temporal.append({'minimum_train_ratings_per_movie':k,'movies_in_train':int(masks[pos][ids].sum()),
                             'train_ratings':int(eligible.sum()),'holdout_ratings':test_total,
                             'holdout_ratings_on_retained_movies_pct':pct(retained_test[pos],test_total),
                             'holdout_relevant_on_retained_movies_pct':pct(retained_positive[pos],test_positive),
                             'holdout_users_with_at_least_5_train_ratings':int(((test_users>0)&(eligible>=5)).sum()),
                             'holdout_users_with_at_least_20_train_ratings':int(((test_users>0)&(eligible>=20)).sum())})
        quantiles=[0,.1,.25,.5,.75,.9,.95,.99,1]
        recent=[]
        for lower in [2000,2010,2015,2020]:
            rows=sum(n for year,n in year_counts.items() if year>=lower)
            recent.append({'rating_year_since':lower,'ratings':rows,'retained_pct':pct(rows)})
        result={'source':'https://files.grouplens.org/datasets/movielens/ml-32m.zip','archive_md5':digest.hexdigest(),
                'dataset':{'movies':len(movies),'rated_movies':int((support>0).sum()),'users':len(active),'ratings':total,
                           'first_rating_utc':datetime.fromtimestamp(minimum_time,timezone.utc).isoformat(),
                           'last_rating_utc':datetime.fromtimestamp(maximum_time,timezone.utc).isoformat(),
                           'missing_release_years':int(release.isna().sum()),'missing_tmdb_ids':int(links.tmdbId.isna().sum())},
                'ratings_per_movie_quantiles':dict(zip(map(str,quantiles),map(float,np.quantile(support,quantiles)))),
                'ratings_per_user_quantiles':dict(zip(map(str,quantiles),map(float,np.quantile(active,quantiles)))),
                'movie_support_buckets':buckets,'minimum_movie_support':thresholds,'release_year_filters':years,
                'rating_year_filters':recent,'ratings_by_calendar_year':year_counts,
                'temporal_audit':{'train_before':'2023-01-01T00:00:00+00:00','holdout_users':int((test_users>0).sum()),'scenarios':temporal},
                'notes':['Descriptive audit only: no model was fitted, no accuracy was measured.',
                         'Global support filters are descriptive; temporal filters use training counts only.',
                         'Holdout availability is not Recall/NDCG and does not prove quality retention.',
                         'Catalog pruning changes coverage and popularity bias; preserve metadata separately.'],
                'elapsed_seconds':(datetime.now(timezone.utc)-started).total_seconds()}
        output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(result,indent=2),encoding='utf8')
        print(json.dumps(result,indent=2),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dataset',default='.data/ml-32m.zip');parser.add_argument('--output',default='reports/movielens32m/analysis.json')
    args=parser.parse_args();analyze(args.dataset,args.output)
