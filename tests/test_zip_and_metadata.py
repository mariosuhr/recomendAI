import io
import json
from zipfile import ZipFile
import httpx
import pytest
from recomendai.importers.letterboxd_zip import read_export, MAX_FILE_BYTES
from recomendai.errors import AppError
from recomendai.integrations.tmdb import MovieDetails
from fastapi.testclient import TestClient
from recomendai.api import create_app
from recomendai.recommendation.catalog import Catalog

RATINGS = b"Name,Year,Rating\nHistory,2000,4.5\n"
WATCHED = b"Name,Year\nWatched,2000\n"


def archive(entries):
    data = io.BytesIO()
    with ZipFile(data, "w") as z:
        for name, content in entries:
            z.writestr(name, content)
    return data.getvalue()


def test_nested_export_ignores_other_files():
    assert read_export(
        archive(
            [
                ("export/ratings.csv", RATINGS),
                ("export/watched.csv", WATCHED),
                ("diary.csv", b"ignored"),
            ]
        )
    ) == (RATINGS, WATCHED)


@pytest.mark.parametrize(
    "entries",
    [
        [("watched.csv", WATCHED)],
        [("a/ratings.csv", RATINGS), ("b/ratings.csv", RATINGS)],
        [("../ratings.csv", RATINGS)],
    ],
)
def test_unsafe_or_incomplete(entries):
    with pytest.raises(AppError):
        read_export(archive(entries))


def test_corrupt_and_oversized():
    with pytest.raises(AppError):
        read_export(b"not zip")
    with pytest.raises(AppError) as error:
        read_export(archive([("ratings.csv", b"x" * (MAX_FILE_BYTES + 1))]))
    assert error.value.status == 413


class Stub:
    metadata = {"version": "test"}
    catalog = Catalog([{"id": "history", "title": "History", "year": 2000}])

    def recommend(self, films, limit, **options):
        return {
            "model_version": "test",
            "recommendations": [],
            "warnings": [],
            "diagnostics": {
                "watched_collected": len(films),
                "ratings_found": 1,
                "movies_matched": len(films),
                "ratings_used": 1,
                "unmatched": [],
            },
        }


def test_http_equivalence_and_invalid_combinations(tmp_path, monkeypatch):
    monkeypatch.setenv("MOVIE_INDEX", str(tmp_path / "absent"))
    with TestClient(create_app(Stub())) as c:
        direct = c.post(
            "/api/v1/recommendations",
            files={
                "ratings_file": ("ratings.csv", RATINGS),
                "watched_file": ("watched.csv", WATCHED),
            },
        )
        zipped = c.post(
            "/api/v1/recommendations",
            files={
                "letterboxd_zip": (
                    "export.zip",
                    archive([("ratings.csv", RATINGS), ("watched.csv", WATCHED)]),
                )
            },
        )
        assert direct.status_code == zipped.status_code == 200
        assert direct.json() == zipped.json()
        assert c.post("/api/v1/recommendations").status_code == 422
        assert (
            c.post(
                "/api/v1/recommendations",
                files={
                    "ratings_file": ("ratings.csv", RATINGS),
                    "letterboxd_zip": ("export.zip", b"x"),
                },
            ).status_code
            == 422
        )
        assert c.get("/api/v1/movies/unknown").status_code == 404
        assert c.get("/api/v1/movies/history").json()["metadata_status"] == "local"


@pytest.mark.parametrize(
    ("files", "code"),
    [
        (
            {"letterboxd_zip": ("export.zip", b"invalid"), "ratings_file": ("ratings.csv", b"")},
            "INVALID_UPLOAD",
        ),
        ({"letterboxd_zip": ("export.zip", b"invalid")}, "INVALID_ZIP"),
        ({"ratings_file": ("ratings.csv", b"")}, "INVALID_FILTERS"),
    ],
)
def test_recommendation_validates_upload_and_filters_in_order(files, code):
    with TestClient(create_app(Stub())) as client:
        response = client.post(
            "/api/v1/recommendations", data={"max_letterboxd_ratings": "0"}, files=files
        )

    assert response.status_code == 422
    assert response.json()["code"] == code


@pytest.fixture
def service(tmp_path, monkeypatch):
    p = tmp_path / "index.json"
    p.write_text(json.dumps({"film": {"tmdb_id": 42, "letterboxd_rating": 4.2}}))
    monkeypatch.setenv("MOVIE_INDEX", str(p))
    monkeypatch.setenv("TMDB_CACHE", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("TMDB_READ_ACCESS_TOKEN", "test-token")
    return MovieDetails()


LOCAL = {"title": "Film", "year": 2000}


def test_tmdb_cache_and_translation_fallback(service, monkeypatch):
    calls = []

    def handler(req):
        calls.append(req)
        assert req.headers["Authorization"] == "Bearer test-token"
        if req.url.params.get("language") == "pt-BR":
            return httpx.Response(
                200,
                json={
                    "original_language": "fr",
                    "original_title": "Film original",
                    "overview": "",
                    "poster_path": "/poster.jpg",
                    "vote_average": 8.1,
                    "vote_count": 123,
                    "credits": {
                        "crew": [{"name": "Director", "job": "Director"}],
                        "cast": [{"name": "Actor"}],
                    },
                },
            )
        return httpx.Response(200, json={"overview": "Synopsis originale"})

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)
    )
    data = service.get("film", LOCAL)
    assert data["overview"] == "Synopsis originale"
    assert data["poster_url"].endswith("/w500/poster.jpg")
    assert data["directors"] == [{"name": "Director"}]
    assert service.get("film", LOCAL)["metadata_status"] == "cached"
    assert len(calls) == 2


@pytest.mark.parametrize("status", [401, 429, 503])
def test_tmdb_errors_degrade(service, monkeypatch, status):
    original = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: original(
            transport=httpx.MockTransport(lambda req: httpx.Response(status)), **kwargs
        ),
    )
    data = service.get("film", LOCAL)
    assert data["title"] == "Film" and data["metadata_status"] == "unavailable"
    assert data["letterboxd_rating"] == 4.2


def test_tmdb_timeout_and_missing_token(service, monkeypatch):
    original = httpx.Client

    def fail(req):
        raise httpx.ReadTimeout("timeout", request=req)

    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(fail), **kwargs)
    )
    assert service.get("film", LOCAL)["metadata_status"] == "unavailable"
    service.token = ""
    assert service.get("film", LOCAL)["metadata_status"] == "local"


def test_nullable_local_lists(service):
    service.token = ""
    service.index["nullable"] = {
        "actors": None,
        "genres": None,
        "countries": None,
        "languages": None,
        "directors": None,
    }
    result = service.get("nullable", LOCAL)
    for key in ["cast", "genres", "countries", "languages", "directors"]:
        assert result[key] == []


@pytest.mark.parametrize("failure", ["timeout", "http", "json"])
def test_translation_failure_keeps_primary_metadata(service, monkeypatch, failure):
    def handler(request):
        if request.url.params.get("language") == "pt-BR":
            return httpx.Response(
                200,
                json={
                    "original_language": "fr",
                    "overview": "",
                    "poster_path": "/poster.jpg",
                    "vote_average": 8.1,
                    "vote_count": 123,
                },
            )
        if failure == "timeout":
            raise httpx.ReadTimeout("timeout", request=request)
        if failure == "json":
            return httpx.Response(200, text="invalid json")
        return httpx.Response(503)

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)
    )
    result = service.get("film", LOCAL)
    assert result["metadata_status"] == "tmdb"
    assert result["poster_url"].endswith("/poster.jpg")
    assert result["tmdb_vote_count"] == 123
    assert service.get("film", LOCAL)["metadata_status"] == "cached"


@pytest.mark.parametrize("payload", ["invalid json", "[]"])
def test_corrupt_cache_falls_back_to_local_metadata(service, payload):
    import sqlite3
    import time

    service._save("film", {})
    with sqlite3.connect(service.cache) as database:
        database.execute(
            "UPDATE movies SET payload=?, expires=? WHERE slug=?",
            (payload, time.time() + 60, "film"),
        )
    service.token = ""
    result = service.get("film", LOCAL)
    assert result["metadata_status"] == "local"
    assert result["title"] == "Film"
