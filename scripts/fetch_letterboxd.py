"""Download a pinned public dataset release and verify both file hashes."""
import hashlib
import json
from pathlib import Path
import urllib.request

REPO='titouann/letterboxd-140M-movies-ratings-2026'
REVISION='e4f689e73dbf6fc51cbe21672a1806f676376900'
FILES={'films.parquet':('66d3e5530fc0be699131e7ea6e28d3d040bfecce28d5deb22f0f8f44a3350a76',50733640),
       'ratings.parquet':('2b06c91137f27082ada630a59a97b94fcb821a2aefd334598d530b2921f3ee79',828386511)}
folder=Path('.data/letterboxd2026');folder.mkdir(parents=True,exist_ok=True)
for name,(expected,size) in FILES.items():
    path=folder/name
    if not path.exists():
        url=f'https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/data/{name}'
        partial=path.with_suffix('.parquet.part')
        digest=hashlib.sha256();downloaded=0;reported=0
        with urllib.request.urlopen(url,timeout=60) as response, partial.open('wb') as target:
            while chunk:=response.read(1024*1024):
                target.write(chunk);digest.update(chunk);downloaded+=len(chunk)
                if downloaded//(128*1024*1024)>reported:
                    reported=downloaded//(128*1024*1024);print(name,round(downloaded/1024**2),'MiB',flush=True)
        if downloaded!=size or digest.hexdigest()!=expected:raise RuntimeError(f'Hash or size mismatch: {name}')
        partial.replace(path)
    else:
        digest=hashlib.sha256()
        with path.open('rb') as source:
            while chunk:=source.read(1024*1024):digest.update(chunk)
        if path.stat().st_size!=size or digest.hexdigest()!=expected:raise RuntimeError(f'Existing file mismatch: {name}')
    print('Verified:',name,flush=True)
(folder/'provenance.json').write_text(json.dumps({'repository':REPO,'revision':REVISION,'files':{name:{'sha256':sha,'bytes':size} for name,(sha,size) in FILES.items()}},indent=2))
