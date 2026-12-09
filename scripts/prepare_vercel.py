"""Package the API and selected local model for Vercel."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".deploy" / "vercel"


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            result.update(chunk)
    return result.hexdigest()


def prepare(force=False):
    bundle = ROOT / "artifacts/letterboxd-factorization-mainstream-v3"
    index = ROOT / ".data/movie-index.json"
    for path in (bundle / "metadata.json", bundle / "model.npz", index):
        if not path.is_file():
            raise FileNotFoundError(f"Required deployment input missing: {path}")
    metadata = json.loads((bundle / "metadata.json").read_text())
    if digest(bundle / "model.npz") != metadata["weights_sha256"]:
        raise ValueError("Model checksum mismatch")
    if OUTPUT.exists() and not force:
        raise FileExistsError("Deployment package exists. Use --force to replace generated output.")
    OUTPUT.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT.parent) as temporary:
        stage = Path(temporary) / "package"
        stage.mkdir()
        serving = stage / "recomendai"
        serving.mkdir()
        for name in ("__init__.py", "errors.py"):
            shutil.copyfile(ROOT / "recomendai" / name, serving / name)
        for package in ("api", "integrations", "recommendation"):
            shutil.copytree(
                ROOT / "recomendai" / package,
                serving / package,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        # Package the API's importers even when the workspace has local research modules.
        importers = serving / "importers"
        importers.mkdir()
        for name in ("__init__.py", "csv.py", "letterboxd_url.py", "letterboxd_zip.py"):
            shutil.copyfile(ROOT / "recomendai" / "importers" / name, importers / name)
        shutil.copyfile(ROOT / "deployment/vercel_app.py", stage / "app.py")
        assets = stage / "model"
        assets.mkdir()
        shutil.copyfile(bundle / "model.npz", assets / "model.npz")
        for source in (bundle / "metadata.json", index):
            with (
                source.open("rb") as stream,
                gzip.open(assets / (source.name + ".gz"), "wb", compresslevel=6) as output,
            ):
                shutil.copyfileobj(stream, output)
        (assets / "manifest.json").write_text(
            json.dumps(
                {
                    "model_version": metadata["version"],
                    "metadata_sha256": digest(bundle / "metadata.json"),
                    "weights_sha256": metadata["weights_sha256"],
                    "movie_index_sha256": digest(index),
                },
                indent=2,
            )
        )
        # Vercel runs the ASGI app directly. Uvicorn is for local execution.
        config = tomllib.loads((ROOT / "pyproject.toml").read_text())
        dependencies = [
            dependency
            for dependency in config["project"]["dependencies"]
            if not dependency.startswith("uvicorn")
        ]
        project = (
            '[project]\nname = "recomendai-deployment"\nversion = "0.4.0"\nrequires-python = ">=3.12,<3.13"\ndependencies = '
            + json.dumps(dependencies)
            + '\n\n[tool.vercel]\nentrypoint = "app:app"\n'
        )
        (stage / "pyproject.toml").write_text(project)
        (stage / ".python-version").write_text("3.12\n")
        (stage / ".vercelignore").write_text(".vercel/\n__pycache__/\n*.pyc\n.env*\n")
        (stage / "vercel.json").write_text(
            json.dumps(
                {
                    "$schema": "https://openapi.vercel.sh/vercel.json",
                    "framework": "fastapi",
                    "functions": {"app.py": {"maxDuration": 60, "includeFiles": "model/**"}},
                },
                indent=2,
            )
        )
        if OUTPUT.exists():
            shutil.rmtree(OUTPUT)
        stage.rename(OUTPUT)
    print(
        json.dumps(
            {
                "directory": str(OUTPUT),
                "files": sum(p.is_file() for p in OUTPUT.rglob("*")),
                "bytes": sum(p.stat().st_size for p in OUTPUT.rglob("*") if p.is_file()),
                "model_version": metadata["version"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    prepare(**vars(parser.parse_args()))
