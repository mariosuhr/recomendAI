import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import urllib.request
import zipfile
import numpy as np
import pandas as pd
from recomendai.ml.item_item import ItemItemCF

SHA256 = "50d2a982c66986937beb9ffb3aa76efe955bf3d5c6b761f4e3a7cd717c6a3229"
URL = "https://files.grouplens.org/datasets/movielens/ml-100k.zip"

def prepare(dataset, output):
    raw = Path(dataset).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256: raise ValueError("Checksum inválido do MovieLens 100K")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        train = pd.read_csv(io.BytesIO(z.read("ml-100k/u1.base")), sep="\t", names=["user_id","item_id","rating","timestamp"])
        movies = []
        for line in z.read("ml-100k/u.item").decode("latin1").splitlines():
            parts = line.split("|")
            match = re.match(r"^(.*) \((\d{4})\)$", parts[1])
            movies.append({"id":int(parts[0]),"title":match[1] if match else parts[1],"year":int(match[2]) if match else None})
    model = ItemItemCF(k=50, shrinkage=25, n_items=len(movies)).fit(train)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(output/"model.npz",sim=model.sim,bi=model.bi,mu=model.mu)
    (output/"metadata.json").write_text(json.dumps({"format":1,"version":"movielens-100k-u1base-k50-a25-v1","dataset_sha256":SHA256,"k":50,"shrinkage":25,"reg_user":15,"movies":movies},ensure_ascii=False),encoding="utf8")
    return model

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default=".data/ml-100k.zip")
    parser.add_argument("--output", default="artifacts")
    parser.add_argument("--download", action="store_true", help="Baixar o dataset da fonte oficial")
    args = parser.parse_args()
    if args.download:
        path = Path(args.dataset); path.parent.mkdir(parents=True,exist_ok=True)
        with urllib.request.urlopen(URL,timeout=60) as response: path.write_bytes(response.read())
    prepare(args.dataset,args.output)
    print(f"Modelo preparado em {args.output}")

if __name__ == "__main__": main()
