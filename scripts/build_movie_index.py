"""Build independent serving metadata; original model artifacts are untouched."""
import argparse
import json
from pathlib import Path
import pyarrow.parquet as pq

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', default='.data/letterboxd2026/films.parquet')
    parser.add_argument('--output', default='.data/movie-index.json')
    args = parser.parse_args()
    columns = ['film_slug', 'tmdb_id', 'runtime_minutes', 'genres', 'directors', 'actors', 'countries', 'languages', 'letterboxd_rating', 'letterboxd_rating_count']
    rows = pq.read_table(args.source, columns=columns).to_pylist()
    for row in rows:
        for field in ['actors', 'directors']:
            row[field] = [{'name': p['name']} for p in (row.get(field) or [])[:20]]
    index = {r.pop('film_slug'): r for r in rows}
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, ensure_ascii=False, separators=(',', ':')))
    print(f'{len(index)} filmes indexados em {path}')
