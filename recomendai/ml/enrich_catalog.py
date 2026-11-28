"""Enrich a NEW serving bundle from the global Letterboxd catalog snapshot.

No training interactions are filtered and model.npz is copied byte for byte.
PyArrow is imported only by read_catalog(), never by the serving policy.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
from recomendai.recommendation.candidate_policy import CandidatePolicy, valid_number
from recomendai.recommendation.factorization import catalog_digest

DEFAULT_SOURCE = "artifacts/letterboxd-factorization"
DEFAULT_CATALOG = "experiments/letterboxd-v1/data/catalog.parquet"
DEFAULT_OUTPUT = "artifacts/letterboxd-factorization-mainstream-v3"
CLASSIFIER_VERSION = "conservative-concert-v3"
# Curated distributor evidence handles titles that have no performance marker.
CURATED_CONCERTS = {
    "stop-making-sense": ("https://a24films.com/films/stop-making-sense", "Distributor identifies a concert film"),
    "homecoming-a-film-by-beyonce": ("https://www.netflix.com/title/81013626/", "Distributor genres include Concerts; Coachella performance"),
    "bts-permission-to-dance-on-stage-la": ("https://press.disneyplus.com/media-kits/bts-permission-to-dance-on-stage-la", "Distributor identifies a stage-focused concert film"),
    "taylor-swift-the-eras-tour": ("https://www.disneyplus.com/whats-on/entity-48f31304-ed30-47af-8c7e-83f825129b10", "Distributor identifies the Eras Tour concert film"),
}
# Exact source-backed additions. Topic/title resemblance never establishes extras.
CURATED_CONTENT = {
    "grounded-ii-making-the-last-of-us-part-ii": {
        "content_kind": "extra", "source_kind": "primary_game_developer",
        "source": "https://www.youtube.com/watch?v=SC3C7GMMfDU",
        "source_issuer": "Naughty Dog",
        "reason": "Official Naughty Dog making-of documentary about developing The Last of Us Part II, also included with the game",
    },
    "twenty-one-pilots-more-than-we-ever-imagined": {
        "content_kind": "concert", "source_kind": "primary_distributor",
        "source": "https://trafalgar-releasing.com/events/twenty-one-pilots-more-than-you-ever-imagined/",
        "title_corroboration_source": "https://www.amctheatres.com/movies/twenty-one-pilots-more-than-we-ever-imagined-82290",
        "reason": "Distributor describes the Mexico City Clancy World Tour concert film; exhibitor corroborates the catalog title variant More Than We Ever Imagined",
    },
    "no-half-measures-creating-the-final-season-of-breaking-bad": {
        "content_kind": "extra", "source_kind": "primary_press_release_reprint",
        "source": "https://whysoblu.com/breaking-bad-the-complete-series-arrives-on-blu-ray-and-dvd-63/",
        "source_issuer": "Sony Pictures Home Entertainment", "source_issued_on": "2014-04-07",
        "reason": "Sony press release reprinted by Why So Blu identifies this exact documentary as a Blu-ray-exclusive bonus feature about making the final season",
    },
    "the-office-retrospective": {
        "content_kind": "extra", "source_kind": "primary_broadcaster_parent",
        "source": "https://corporate.comcast.com/news-information/news-feed/cast-of-the-office-reflects-on-nine-successful-seasons",
        "source_issued_on": "2013-05-16",
        "reason": "Comcast identifies the one-hour retrospective with interviews, writers-room footage and auditions, separately from the narrative finale",
    },
}
NARRATIVE_GENRES = {"drama", "comedy", "romance", "thriller", "horror", "action", "adventure", "fantasy", "science fiction", "animation", "crime", "mystery"}
TITLE_MARKER = re.compile(r"\b(?:live (?:at|in|from)|concert|MTV Unplugged)\b", re.I)


def classify_content(row, override=None):
    """Return honest classifications: no match means unknown, never non-concert.

    Heuristics require Music, no narrative genre, and an explicit performance
    title cue. Concert topic tags describe music documentaries too and never
    establish a recording type. Music/Documentary alone is insufficient evidence.
    """
    if override is not None:
        if override.get("content_kind") not in ("concert", "extra", "film", "unknown") or not override.get("reason") or not override.get("source"):
            raise ValueError("Overrides require content_kind, reason and source")
        kind = override["content_kind"]
        return kind, None if kind == "unknown" else kind == "concert", [{"method": "curated_override", **override}]
    slug = row.get("film_slug", row.get("id"))
    if slug in CURATED_CONTENT:
        record = CURATED_CONTENT[slug]
        kind = record["content_kind"]
        return kind, kind == "concert", [{"method": "curated_source", **record, "source_checked_on": "2026-11-24"}]
    if slug in CURATED_CONCERTS:
        source, reason = CURATED_CONCERTS[slug]
        return "concert", True, [{"method": "curated_distributor", "source": source, "reason": reason, "source_checked_on": "2026-11-24"}]
    genres = {g.casefold() for g in (row.get("genres") or [])}
    if "music" in genres and not genres.intersection(NARRATIVE_GENRES):
        title = row.get("title") or ""
        match = TITLE_MARKER.search(title)
        if match:
            evidence = {"method": "heuristic", "rule": "music_performance_title",
                        "genres": sorted(genres), "classification_confidence": "heuristic"}
            evidence.update({"title": title, "matched_text": match.group()})
            if slug == "the-beatles-get-back-the-rooftop-concert":
                evidence["corroborating_source"] = "https://www.thebeatles.com/celebrating-beatles-rooftop-performance-imax-screenings"
            return "concert", True, [evidence]
    return "unknown", None, [{"method": "unclassified", "reason": "No reliable type field or sufficient concert evidence in snapshot"}]


def candidate_movie_attributes(movies, catalog_rows, overrides=None):
    """Join by slug in original movie order; never align by parquet row index."""
    by_slug = {}
    for row in catalog_rows:
        slug = row["film_slug"]
        if slug in by_slug:
            raise ValueError(f"Duplicate catalog slug: {slug}")
        by_slug[slug] = row
    overrides = overrides or {}
    result = []
    for movie in movies:
        row = by_slug.get(movie["id"], {})
        kind, concert, evidence = classify_content({**row, "id": movie["id"]}, overrides.get(movie["id"]))
        numeric = {}
        for field in ("runtime_minutes", "letterboxd_rating_count"):
            value = row.get(field)
            numeric[field] = int(value) if valid_number(value) and float(value).is_integer() else None
        result.append({**movie, **numeric, "genres": list(row.get("genres") or []),
                       "content_kind": kind, "is_concert": concert,
                       "is_extra": None if kind == "unknown" else kind == "extra", "content_kind_evidence": evidence})
    return result


def read_catalog(path):
    import pyarrow.parquet as pq
    return pq.read_table(path, columns=["film_slug", "title", "runtime_minutes", "letterboxd_rating_count", "genres", "nanogenres"]).to_pylist()


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def enrich_bundle(source=DEFAULT_SOURCE, catalog=DEFAULT_CATALOG, output=DEFAULT_OUTPUT, overrides=None):
    source, catalog, output = Path(source).resolve(), Path(catalog).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError("Output already exists; choose a new bundle directory")
    metadata_path = source / "metadata.json"
    meta = json.loads(metadata_path.read_text(encoding="utf8"))
    if meta.get("format") != 2 or meta.get("algorithm") != "matrix_factorization":
        raise ValueError("Expected format-2 matrix factorization bundle")
    if catalog_digest(meta["movies"]) != meta["catalog_sha256"]:
        raise ValueError("Source catalog checksum mismatch")
    weights_sha = file_sha256(source / "model.npz")
    if weights_sha != meta["weights_sha256"]:
        raise ValueError("Source weights checksum mismatch")
    override_data = json.loads(Path(overrides).read_text(encoding="utf8")) if overrides else {}
    movies = candidate_movie_attributes(meta["movies"], read_catalog(catalog), override_data)
    meta = {**meta, "movies": movies, "catalog_sha256": catalog_digest(movies),
            "version": meta["version"] + "-catalog-v1", "catalog_enrichment_version": 1,
            "catalog_enrichment": {"source_bundle": str(source), "source_metadata_sha256": file_sha256(metadata_path),
                "catalog_path": str(catalog), "catalog_file_sha256": file_sha256(catalog),
                "rating_count_semantics": "global Letterboxd snapshot letterboxd_rating_count; not train support",
                "classifier_version": CLASSIFIER_VERSION,
                "classifier_limitations": "Conservative concert title heuristic plus sourced exact concert/extra overrides; unknown types remain eligible for concert/extra filters; incomplete recall possible; no generic extras heuristic",
                "curated_concerts": CURATED_CONCERTS, "curated_content": CURATED_CONTENT, "overrides": override_data,
                "weights_unchanged": True, "default_policy_diagnostics": CandidatePolicy().evaluate(movies)[1]}}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".catalog-enrichment-") as folder:
        stage = Path(folder) / "bundle"
        stage.mkdir()
        shutil.copyfile(source / "model.npz", stage / "model.npz")
        if file_sha256(stage / "model.npz") != weights_sha:
            raise ValueError("Copied weights checksum mismatch")
        (stage / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
        stage.rename(output)
    return {"output": str(output), "version": meta["version"], "weights_sha256": weights_sha,
            **CandidatePolicy().evaluate(movies)[1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--catalog", default=DEFAULT_CATALOG)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--overrides", help="JSON slug -> content_kind/reason/source overrides")
    args = parser.parse_args()
    print(json.dumps(enrich_bundle(args.source, args.catalog, args.output, args.overrides), indent=2))


if __name__ == "__main__":
    main()
