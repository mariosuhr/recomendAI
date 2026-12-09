"""Gera um pequeno artefato sintético para exercitar a API local."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from recomendai.recommendation.factorization import catalog_digest


# Filmes reais. O volume de avaliações e os fatores (ficção científica, comédia)
# são valores sintéticos escolhidos para demonstrar o ranking e seus filtros.
MOVIES = (
    ("inception", "Inception", 2010, 148, 80_000, ["Science Fiction", "Action"], (0.87, 0.00)),
    ("interstellar", "Interstellar", 2014, 169, 90_000, ["Science Fiction", "Drama"], (0.91, -0.25)),
    ("the-matrix", "The Matrix", 1999, 136, 78_000, ["Science Fiction", "Action"], (0.82, 0.10)),
    ("groundhog-day", "Groundhog Day", 1993, 101, 35_000, ["Comedy", "Fantasy"], (-0.48, 0.77)),
    ("office-space", "Office Space", 1999, 90, 31_000, ["Comedy"], (-0.63, 0.87)),
    ("arrival-2016", "Arrival", 2016, 116, 50_000, ["Science Fiction", "Drama"], (0.97, -0.28)),
    ("blade-runner-2049", "Blade Runner 2049", 2017, 164, 54_000, ["Science Fiction", "Drama"], (0.86, -0.35)),
    ("the-martian", "The Martian", 2015, 141, 58_000, ["Science Fiction", "Adventure"], (0.72, 0.12)),
    ("edge-of-tomorrow", "Edge of Tomorrow", 2014, 114, 32_000, ["Science Fiction", "Action"], (0.60, 0.27)),
    ("moon", "Moon", 2009, 97, 16_000, ["Science Fiction", "Drama"], (0.69, -0.25)),
    ("her", "Her", 2013, 126, 38_000, ["Science Fiction", "Romance"], (0.30, -0.10)),
    ("past-lives", "Past Lives", 2023, 106, 28_000, ["Drama", "Romance"], (-0.21, 0.10)),
    ("world-of-tomorrow", "World of Tomorrow", 2015, 17, 13_000, ["Animation", "Science Fiction"], (0.82, 0.03)),
)


def build_model(output_dir: Path) -> None:
    movies = []
    factors = []
    for slug, title, year, runtime, rating_count, genres, vector in MOVIES:
        movies.append({
            "id": slug,
            "title": title,
            "year": year,
            "runtime_minutes": runtime,
            "letterboxd_rating_count": rating_count,
            "genres": genres,
            "content_kind": "film",
        })
        factors.append(vector)

    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(f"Já existe um diretório ou arquivo em {output_dir}.")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir.parent, prefix=".demo-") as temporary:
        bundle = Path(temporary) / "bundle"
        bundle.mkdir()
        weights = bundle / "model.npz"
        size = len(movies)
        mean_rating = 3.25
        np.savez(
            weights,
            Q=np.array(factors, dtype=np.float32),
            itembias=np.zeros(size, dtype=np.float32),
            fallback=np.full(size, mean_rating, dtype=np.float32),
            count=np.full(size, 100, dtype=np.int32),
            mu=mean_rating,
        )
        metadata = {
            "format": 2,
            "algorithm": "matrix_factorization",
            "version": "demo-synthetic-v1",
            "factors": len(factors[0]),
            "reg": 0.2,
            "min_train_support": 20,
            "movies": movies,
            "catalog_sha256": catalog_digest(movies),
            "weights_sha256": hashlib.sha256(weights.read_bytes()).hexdigest(),
        }
        (bundle / "metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        bundle.rename(output_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("artifacts/demo-synthetic"),
        help="Diretório para model.npz e metadata.json (padrão: %(default)s).",
    )
    args = parser.parse_args()
    try:
        build_model(args.output_dir)
    except FileExistsError:
        parser.exit(1, f"O caminho {args.output_dir} já existe. Reutilize o bundle ou escolha outro com --output-dir.\n")
    print(f"Modelo de demonstração gerado em {args.output_dir}")


if __name__ == "__main__":
    main()
