import hashlib
import json
from pathlib import Path
import numpy as np
import pytest
from recomendai.recommendation.candidate_policy import CandidatePolicy, candidate_mask
from recomendai.ml.enrich_catalog import candidate_movie_attributes, classify_content, enrich_bundle
from recomendai.recommendation.factorization import catalog_digest


def movie(**updates):
    return {"id": "film", "title": "Film", "year": 2000, "runtime_minutes": 60,
            "letterboxd_rating_count": 10000, "genres": ["Drama"], **updates}


def test_defaults_inclusive_bounds_and_global_count():
    policy = CandidatePolicy()
    rows = [movie(), movie(runtime_minutes=59), movie(letterboxd_rating_count=9999),
            movie(letterboxd_rating_count=10000, count=0, num_ratings=0),
            movie(letterboxd_rating_count=1, count=999999, num_ratings=999999)]
    mask, diag = policy.evaluate(rows)
    assert mask.tolist() == [True, False, False, True, False]
    assert diag["candidate_total"] == 5
    assert diag["candidate_eligible"] == 2
    assert diag["excluded_by_reason"]["ratings_below_minimum"] == 2
    assert policy.settings() == dict(profile="mainstream", min_runtime_minutes=60,
                                    min_letterboxd_ratings=10000, exclude_concerts=True, exclude_extras=True)


def test_unrestricted_and_explicit_overrides():
    rows = [{"id": "old"}, movie(is_concert=True)]
    assert CandidatePolicy("unrestricted").mask(rows).all()
    assert CandidatePolicy(min_runtime_minutes=0, min_letterboxd_ratings=0, exclude_concerts=False).mask(rows).all()
    assert CandidatePolicy("unrestricted", exclude_concerts=True).mask(rows).tolist() == [True, False]
    assert CandidatePolicy("unrestricted", min_runtime_minutes=60).mask(rows).tolist() == [False, True]
    assert candidate_mask(rows, CandidatePolicy("unrestricted"))[0].dtype == np.bool_


@pytest.mark.parametrize("kwargs", [dict(profile="other"), dict(min_runtime_minutes=-1),
    dict(min_runtime_minutes=1.5), dict(min_runtime_minutes=True), dict(min_letterboxd_ratings="10000"),
    dict(min_letterboxd_ratings=float("inf")), dict(exclude_concerts=1), dict(exclude_extras=1)])
def test_validation(kwargs):
    with pytest.raises(ValueError):
        CandidatePolicy(**kwargs)


def test_missing_invalid_metadata_and_overlap():
    rows = [{"id": "old"}, movie(runtime_minutes=float("nan")),
            movie(letterboxd_rating_count=True), movie(runtime_minutes=-1),
            movie(runtime_minutes=None, letterboxd_rating_count=None)]
    mask, diag = CandidatePolicy().evaluate(rows)
    assert not mask.any()
    assert diag["excluded_by_reason"]["runtime_missing"] == 4
    assert diag["excluded_by_reason"]["ratings_missing"] == 3
    assert diag["candidate_excluded"] == 5
    assert sum(diag["excluded_by_reason"].values()) > 5


def test_concert_unknown_and_music_fiction():
    rows = [movie(content_kind="concert"), movie(is_concert=True),
            movie(content_kind="unknown", is_concert=None), movie(genres=["Music", "Drama"])]
    mask, diag = CandidatePolicy().evaluate(rows)
    assert mask.tolist() == [False, False, True, True]
    assert diag["concert_status_unknown"] == 2
    assert classify_content({"film_slug": "whiplash", "title": "Whiplash", "genres": ["Drama", "Music"],
                             "nanogenres": ["Concert, Singing", "Concert, Drums"]})[:2] == ("unknown", None)
    assert classify_content({"title": "A Music Documentary", "genres": ["Music", "Documentary"]})[:2] == ("unknown", None)


def test_generic_concert_heuristic_and_curated_sources():
    kind, flag, evidence = classify_content({"title": "Artist: Live at Stadium", "genres": ["Music"]})
    assert (kind, flag) == ("concert", True)
    assert evidence[0]["method"] == "heuristic"
    assert classify_content({"title": "Live at Home", "genres": ["Drama", "Music"]})[0] == "unknown"
    assert classify_content({"genres": ["Music"], "nanogenres": ["Concert, Singing"]})[0] == "unknown"
    assert classify_content({"genres": ["Music"], "nanogenres": ["Concert, Singing", "Concert, Tune"]})[0] == "unknown"
    assert classify_content({"film_slug": "stop-making-sense"})[2][0]["source"].startswith("https://a24films.com/")
    assert classify_content({}, {"content_kind": "film", "reason": "Reviewed", "source": "test fixture"})[:2] == ("film", False)
    with pytest.raises(ValueError):
        classify_content({}, {"content_kind": "film"})


def test_alignment_unknown_and_duplicate_catalog():
    movies = [movie(id="b"), movie(id="a"), movie(id="absent")]
    rows = [{"film_slug": "a", "runtime_minutes": 120, "letterboxd_rating_count": 20000},
            {"film_slug": "b", "runtime_minutes": 50, "letterboxd_rating_count": 5000}]
    enriched = candidate_movie_attributes(movies, rows)
    assert [m["id"] for m in enriched] == ["b", "a", "absent"]
    assert [m["runtime_minutes"] for m in enriched] == [50, 120, None]
    assert enriched[2]["is_concert"] is None
    assert CandidatePolicy().mask(enriched).tolist() == [False, True, False]
    assert enriched == candidate_movie_attributes(movies, list(reversed(rows)))
    with pytest.raises(ValueError, match="Duplicate"):
        candidate_movie_attributes(movies, rows + rows)


def test_bundle_freezes_weights_and_preserves_original(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    weights = b"unchanged weight archive bytes"
    (source / "model.npz").write_bytes(weights)
    movies = [movie(id="b"), movie(id="a")]
    metadata = {"format": 2, "algorithm": "matrix_factorization", "version": "v1", "movies": movies,
                "catalog_sha256": catalog_digest(movies), "weights_sha256": hashlib.sha256(weights).hexdigest()}
    raw_meta = json.dumps(metadata)
    (source / "metadata.json").write_text(raw_meta)
    catalog = tmp_path / "catalog.parquet"
    catalog.write_bytes(b"test catalog snapshot")
    monkeypatch.setattr("recomendai.ml.enrich_catalog.read_catalog", lambda path: [
        {"film_slug": "a", "runtime_minutes": 120, "letterboxd_rating_count": 30000}])
    out = tmp_path / "new"
    report = enrich_bundle(source, catalog, out)
    enriched = json.loads((out / "metadata.json").read_text())
    assert (out / "model.npz").read_bytes() == weights
    assert (source / "metadata.json").read_text() == raw_meta
    assert enriched["version"] == "v1-catalog-v1"
    assert enriched["catalog_enrichment"]["weights_unchanged"] is True
    assert enriched["catalog_sha256"] == catalog_digest(enriched["movies"])
    assert report["candidate_eligible"] == 1
    assert [m["id"] for m in enriched["movies"]] == ["b", "a"]
    with pytest.raises(ValueError, match="already exists"):
        enrich_bundle(source, catalog, out)


def test_mask_before_topk_contract():
    scores = np.array([5., 4., 3., 2.])
    rows = [movie(runtime_minutes=10), movie(is_concert=True), movie(), movie()]
    eligible = np.flatnonzero(CandidatePolicy().mask(rows))
    chosen = eligible[np.lexsort((eligible, -scores[eligible]))[:2]]
    assert chosen.tolist() == [2, 3]
    assert scores.tolist() == [5., 4., 3., 2.]


@pytest.mark.parametrize("row", [
    {"film_slug": "20-feet-from-stardom", "title": "20 Feet from Stardom (2013)",
     "runtime_minutes": 89, "letterboxd_rating_count": 14955, "genres": ["Music", "Documentary"],
     "nanogenres": ["Singing, Concert, Tribute", "Tune, Vocals, Voices", "Singing, Tear-Jerker, Loves",
        "Lyrics, Fame, America", "Singing, Lovely, Joy", "Tune, Concert, Musically", "Musical, Popular, Fashion",
        "Singing, Biography, Historical", "Heartfelt, America, 1970s", "Emotional, Artists, Dream"]},
    {"film_slug": "the-bee-gees-how-can-you-mend-a-broken-heart",
     "title": "The Bee Gees: How Can You Mend a Broken Heart (2020)", "runtime_minutes": 111,
     "letterboxd_rating_count": 14340, "genres": ["Documentary", "Music"],
     "nanogenres": ["Musical, Popular, Fame", "Singing, Biography, Historical", "Lyrics, Culture, Club",
        "Tune, Vocals, Voices", "Tune, Embarrassing, Popular", "Tune, Concert, Joy", "Band, Lyrics, Fame",
        "Songs, Culture, Popular", "1960s, Popular, Historical", "Singing, Concert, Artists"]},
    {"film_slug": "the-velvet-underground-2021", "title": "The Velvet Underground (2021)",
     "runtime_minutes": 121, "letterboxd_rating_count": 37456, "genres": ["Music", "Documentary"],
     "nanogenres": ["Tune, Band, Vocals", "Musical, Fame, Fascinating", "Tune, Concert, Musically",
        "Musician, Raw, Fascinating", "Friendship, Crazy, 1990s", "Songs, 1960s, Youth", "Musical, Popular, Fashion",
        "Songs, Genius, 1970s", "Songs, Culture, Popular", "Singing, Concert, Player"]},
])
def test_real_music_documentaries_with_concert_topics_remain_eligible(row):
    # Exact catalog snapshot rows. Concert topics establish subject matter,
    # not whether a film is a concert recording. No per-film exemptions apply.
    enriched = candidate_movie_attributes([movie(id=row["film_slug"])], [row])
    assert enriched[0]["content_kind"] == "unknown"
    assert enriched[0]["is_concert"] is None
    assert enriched[0]["content_kind_evidence"][0]["method"] == "unclassified"
    assert CandidatePolicy().mask(enriched).tolist() == [True]


@pytest.mark.parametrize("slug,title,runtime,count,kind", [
    ("twenty-one-pilots-more-than-we-ever-imagined", "Twenty One Pilots: More Than We Ever Imagined (2026)", 119, 18258, "concert"),
    ("no-half-measures-creating-the-final-season-of-breaking-bad", "No Half Measures: Creating the Final Season of Breaking Bad (2013)", 136, 229215, "extra"),
    ("the-office-retrospective", "The Office Retrospective (2013)", 60, 31566, "extra"),
    ("grounded-ii-making-the-last-of-us-part-ii", "Grounded II: Making The Last of Us Part II (2024)", 121, 20000, "extra"),
])
def test_sourced_content_kinds_are_excluded_with_auditable_evidence(slug, title, runtime, count, kind):
    row = {"film_slug": slug, "title": title, "runtime_minutes": runtime,
           "letterboxd_rating_count": count, "genres": ["Music", "Documentary"] if kind == "concert" else ["Documentary"], "nanogenres": None}
    enriched = candidate_movie_attributes([movie(id=slug)], [row])
    assert enriched[0]["content_kind"] == kind
    assert enriched[0]["is_extra"] == (kind == "extra")
    assert enriched[0]["is_concert"] == (kind == "concert")
    evidence = enriched[0]["content_kind_evidence"][0]
    assert evidence["method"] == "curated_source"
    assert evidence["source"].startswith("https://")
    if slug.startswith("no-half-measures"):
        assert evidence["source_kind"] == "primary_press_release_reprint"
    mask, diag = CandidatePolicy().evaluate(enriched)
    assert not mask[0]
    assert diag["excluded_by_reason"]["extra" if kind == "extra" else "concert"] == 1
    assert CandidatePolicy("unrestricted").mask(enriched).all()
    assert CandidatePolicy(exclude_concerts=False, exclude_extras=False).mask(enriched).all()


@pytest.mark.parametrize("slug,title,runtime,count,genres", [
    ("my-chemical-romance-life-on-the-murder-scene", "My Chemical Romance: Life on the Murder Scene (2006)", 120, 15603, ["Documentary", "Music"]),
    ("attack-on-titan-the-final-chapters-special-2", "Attack on Titan The Final Chapters: Special 2 (2023)", 85, 121918, ["Animation"]),
    ("making-of-2023", "Making Of (2023)", 119, 10231, ["Drama", "Comedy"]),
    ("whiplash-2014", "Whiplash (2014)", 107, 4678247, ["Drama", "Music", "Thriller"]),
])
def test_real_narratives_and_music_documentary_survive_extras_policy(slug, title, runtime, count, genres):
    row = {"film_slug": slug, "title": title, "runtime_minutes": runtime,
           "letterboxd_rating_count": count, "genres": genres, "nanogenres": None}
    enriched = candidate_movie_attributes([movie(id=slug)], [row])
    assert enriched[0]["content_kind"] == "unknown"
    assert enriched[0]["is_extra"] is None
    assert CandidatePolicy().mask(enriched).all()


def test_extra_overrides_and_independent_switches():
    assert CandidatePolicy().exclude_extras is True
    assert CandidatePolicy("unrestricted").exclude_extras is False
    rows = [movie(content_kind="extra"), movie(is_extra=True), movie(content_kind="unknown")]
    assert CandidatePolicy().mask(rows).tolist() == [False, False, True]
    assert CandidatePolicy(exclude_extras=False).mask(rows).all()
    assert CandidatePolicy("unrestricted", exclude_extras=True).mask(rows).tolist() == [False, False, True]
    row = {"film_slug": "override", "runtime_minutes": 90, "letterboxd_rating_count": 20000}
    enriched = candidate_movie_attributes([movie(id="override")], [row],
        {"override": {"content_kind": "extra", "source": "test fixture", "reason": "Verified bonus material"}})
    assert enriched[0]["is_extra"] is True
    assert enriched[0]["is_concert"] is False
    assert not CandidatePolicy().mask(enriched)[0]
    # No generic making-of or retrospective title rule.
    assert classify_content({"title": "An Unrelated Making Of Retrospective", "genres": ["Documentary"]})[0] == "unknown"


@pytest.mark.parametrize("slug,title", [
    ("the-beatles-get-back-the-rooftop-concert", "The Beatles: Get Back - The Rooftop Concert"),
    ("alice-in-chains-mtv-unplugged", "Alice in Chains: MTV Unplugged"),
])
def test_bounded_performance_title_cues_require_music_without_narrative(slug, title):
    row = {"film_slug": slug, "title": title, "genres": ["Music", "Documentary"]}
    kind, flag, evidence = classify_content(row)
    assert (kind, flag) == ("concert", True)
    assert evidence[0]["method"] == "heuristic"
    assert classify_content({**row, "genres": ["Music", "Drama"]})[:2] == ("unknown", None)
    assert classify_content({**row, "genres": ["Documentary"]})[:2] == ("unknown", None)


def test_maximum_ratings_and_genres_apply_to_candidates():
    rows = [movie(genres=['Drama']), movie(letterboxd_rating_count=20000, genres=['Comedy']),
            movie(letterboxd_rating_count=20001), movie(letterboxd_rating_count=None), movie(genres=None)]
    policy = CandidatePolicy(max_letterboxd_ratings=20000, genres=('Drama', 'Comedy'))
    mask, diagnostics = policy.evaluate(rows)
    assert mask.tolist() == [True, True, False, False, False]
    assert diagnostics['excluded_by_reason']['ratings_above_maximum'] == 1
    assert diagnostics['excluded_by_reason']['genre_mismatch'] == 1
    assert CandidatePolicy('unrestricted', max_letterboxd_ratings=0).mask([movie(letterboxd_rating_count=0), movie(letterboxd_rating_count=1)]).tolist() == [True, False]


@pytest.mark.parametrize('options', [dict(max_letterboxd_ratings=9999), dict(max_letterboxd_ratings=True), dict(max_letterboxd_ratings=1.5), dict(genres='Drama'), dict(genres=[''])])
def test_invalid_discovery_filters(options):
    with pytest.raises(ValueError):
        CandidatePolicy(**options)
