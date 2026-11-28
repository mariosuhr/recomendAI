"""Vercel entry point; copied to the generated deployment as app.py."""

import gzip
import json
import os
from pathlib import Path
import shutil
import tempfile

BASE = Path(__file__).resolve().parent
manifest = json.loads((BASE / "model" / "manifest.json").read_text())
runtime = Path(tempfile.gettempdir()) / ("recomendai-" + manifest["metadata_sha256"][:16])
runtime.mkdir(exist_ok=True)
for name in ("metadata.json", "movie-index.json"):
    target = runtime / name
    if not target.exists():
        with (
            gzip.open(BASE / "model" / (name + ".gz"), "rb") as source,
            target.open("wb") as output,
        ):
            shutil.copyfileobj(source, output)
weights = runtime / "model.npz"
if not weights.exists():
    shutil.copyfile(BASE / "model" / "model.npz", weights)
os.environ.setdefault("MODEL_DIR", str(runtime))
os.environ.setdefault("MOVIE_INDEX", str(runtime / "movie-index.json"))
os.environ.setdefault("TMDB_CACHE", str(runtime / "tmdb.sqlite3"))
os.environ.setdefault("MODEL_THREADS", "1")

from recomendai.api import app  # noqa: E402; configure runtime paths before constructing the app.
