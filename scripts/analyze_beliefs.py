"""Audit the actual official Beliefs release, without using predicted beliefs as ratings."""
import hashlib
import json
from pathlib import Path
import zipfile
import pandas as pd

path=Path('.data/ml_belief_2024_data_release_2.zip')
cutoff=pd.Timestamp(json.loads(Path('reports/movielens32m/analysis.json').read_text())['dataset']['last_rating_utc'])
output={'source':'https://files.grouplens.org/datasets/movielens/ml_belief_2024_data_release_2.zip','tables':[]}
with zipfile.ZipFile(path) as archive:
    movies=pd.read_csv(archive.open('data_release/movies.csv'))
    release=movies.title.str.extract(r'\((\d{4})\)\s*$')[0].astype('Int64')
    recent_ids=set(movies.loc[release.ge(2024).fillna(False),'movieId'])
    all_users=set();all_movies=set();total=0;after_total=0;recent_total=0;recent_movies=set()
    for name in ['user_rating_history.csv','ratings_for_additional_users.csv']:
        md5=hashlib.md5()
        with archive.open('data_release/'+name) as source:
            while chunk:=source.read(1024*1024):md5.update(chunk)
        users=set();ids=set();n=0;after=0;recent=0;first=None;last=None;years={};raw_rows=0;invalid_values={}
        with archive.open('data_release/'+name) as file:
            for chunk in pd.read_csv(file,chunksize=500_000):
                raw_rows+=len(chunk)
                valid=chunk.rating.between(.5,5)&(chunk.rating*2%1==0)
                for value,count in chunk.loc[~valid,'rating'].value_counts(dropna=False).items():
                    key=str(value);invalid_values[key]=invalid_values.get(key,0)+int(count)
                chunk=chunk.loc[valid]
                if chunk.empty:continue
                dates=pd.to_datetime(chunk.tstamp,utc=True)
                n+=len(chunk);after+=int(dates.gt(cutoff).sum())
                selected=chunk.movieId.isin(recent_ids)
                recent+=int(selected.sum());recent_movies.update(chunk.loc[selected,'movieId'].unique())
                users.update(chunk.userId.unique().tolist());ids.update(chunk.movieId.unique().tolist())
                first=dates.min() if first is None else min(first,dates.min())
                last=dates.max() if last is None else max(last,dates.max())
                for year,count in dates.dt.year.value_counts().items():years[int(year)]=years.get(int(year),0)+int(count)
        output['tables'].append({'table':name,'md5':md5.hexdigest(),'raw_rows':raw_rows,'invalid_ratings_excluded':invalid_values,'ratings':n,'users':len(users),'movies':len(ids),'first_rating':first.isoformat(),'last_rating':last.isoformat(),'ratings_after_32m_end':after,'ratings_for_release_year_2024_or_newer':recent,'ratings_by_year':years,'user_ids_overlapping_previous_table':len(users&all_users)})
        all_users.update(users);all_movies.update(ids);total+=n;after_total+=after;recent_total+=recent
output['combined']={'ratings':total,'users':len(all_users),'movies':len(all_movies),'ratings_after_32m_end':after_total,'movies_released_2024_or_newer_with_ratings':len(recent_movies),'ratings_for_release_year_2024_or_newer':recent_total}
output['notes']=['Actual archive uses tstamp date strings, differing from online README schema.', 'No merging with MovieLens 32M performed; user identifiers must not be assumed compatible.', 'belief_data predictions were intentionally excluded.', 'Rows outside the 0.5 to 5 rating scale were excluded and counted; -1 is not treated as an opinion.']
Path('reports/movielens32m/beliefs_analysis.json').write_text(json.dumps(output,indent=2),encoding='utf8')
print(json.dumps(output,indent=2))
