import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

spec = importlib.util.spec_from_file_location("evaluate_foldin", Path(__file__).parents[1]/"scripts/evaluate_foldin.py")
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


def fixture_model():
    rng = np.random.default_rng(21)
    return SimpleNamespace(Q=rng.normal(size=(30, 5)).astype("float32"),
        itembias=rng.normal(size=30), fallback=rng.uniform(2, 4, 30),
        mu=3.2, eligible=np.arange(30) % 4 != 0)


@pytest.mark.parametrize("reg", [.0001, .01, .1, 1., 10.])
def test_candidate_prediction_matches_full_reference(reg):
    model = fixture_model()
    ids = np.arange(10)
    ratings = np.linspace(.5, 5, len(ids), dtype="float32")
    keep = model.eligible[ids]
    context = ids[keep]
    x = np.column_stack([model.Q[context], np.ones(len(context), dtype="float32")])
    y = ratings[keep]-model.mu-model.itembias[context]
    expected_solution = np.linalg.solve(x.T@x+np.eye(6,dtype="float32")*reg, x.T@y)
    expected = model.fallback.copy()
    expected[model.eligible] = model.mu+model.itembias[model.eligible]+model.Q[model.eligible]@expected_solution[:-1]+expected_solution[-1]
    solution = evaluation.foldin(model, ids, ratings, reg)
    np.testing.assert_array_equal(solution, expected_solution)
    candidates = np.array([0,2,7,11,16,29])
    np.testing.assert_allclose(evaluation.predict_items(model, solution, candidates), expected[candidates], rtol=1e-14, atol=1e-14)


def test_no_supported_context_uses_fallback():
    model = fixture_model()
    solution = evaluation.foldin(model, np.array([0,4]), np.array([1.,5.],dtype="float32"), 1.)
    assert solution is None
    np.testing.assert_array_equal(evaluation.predict_items(model, solution, np.arange(30)), model.fallback)


def test_raw_ranking_preserves_above_scale_order_and_stable_ties():
    ids = np.array([1,2,3,4,5])
    rank, scores = evaluation.rank_candidates(ids, np.array([6.,6.,7.,5.,4.]), np.array([3]), k=3)
    assert rank.tolist() == [1,2,4]
    assert scores.tolist() == [6.,6.,5.]


def test_relevance_denominator_and_empty_queries():
    rank = np.array([1,2])
    assert evaluation.ranking_metrics(rank, np.array([1,3]), np.array([4.,5.]))[1] == .5
    assert evaluation.ranking_metrics(rank, np.array([1]), np.array([3.])) == (None,None)


def test_selection_uses_ranking_guardrails_then_raw_rmse():
    results = {
        "0.0001": dict(eligible_ndcg10=.20, eligible_recall10=.10, raw_rmse=1.0),
        "1.0": dict(eligible_ndcg10=.2005, eligible_recall10=.099, raw_rmse=.9),
        "10.0": dict(eligible_ndcg10=.21, eligible_recall10=.09, raw_rmse=.8),
    }
    assert evaluation.choose(results, .0001) == 1.


def test_grid_scores_identical_episodes_and_candidate_domain():
    model = fixture_model()
    episode = (42,np.array([1,2,3,5,6]),np.array([2.,3.,4.,5.,2.],dtype="float32"),
               np.array([7,8,9]),np.array([4.,4.,2.],dtype="float32"))
    results, runtime = evaluation.evaluate_grid(model, [episode,episode], np.array([7,9,12]), [.0001,1.], budget=10)
    assert runtime["completed_episodes"] == 2
    assert all(r["users"] == 2 and r["hidden_ratings"] == 6 for r in results.values())
    assert results["0.0001"]["relevant_item_retention"] == .5
    assert results["0.0001"]["ndcg_paired_delta"] == 0.


def test_confirmation_window_does_not_overlap_selection_prefix():
    selection = list(evaluation.episode_window(iter(range(13)),0,5))
    confirmation = list(evaluation.episode_window(iter(range(13)),5,100))
    assert selection == list(range(5))
    assert confirmation == list(range(5,13))
    assert not set(selection).intersection(confirmation)


@pytest.mark.parametrize("corruption", [None, "lambda", "prefix", "weights", "sidecar", "reason"])
def test_selection_origin_requires_fixed_original_selection(tmp_path, corruption):
    import json
    original=dict(phase="selection", split=1, test_split_evaluated=False, seed=42,
        episode_order_seed=43, protocol="same", artifact_weights_sha256="weights", training_lambda=.0001,
        lambdas=[.0001,1.], skipped_selection_episodes=0, fixed_confirmation_lambda=None)
    report=dict(config=original,chosen_lambda=1.,runtime=dict(completed_episodes=2000,stopped_by_budget=False))
    path=tmp_path/"pilot.json";path.write_text(json.dumps(report))
    (tmp_path/"pilot_config.json").write_text(json.dumps(original if corruption!="sidecar" else {}))
    current={**original,"phase":"confirmation","skipped_selection_episodes":2000}
    chosen=10. if corruption=="lambda" else 1.
    if corruption=="prefix":current["skipped_selection_episodes"]=1999
    if corruption=="weights":current["artifact_weights_sha256"]="changed"
    reason="" if corruption=="reason" else "bounded policy revision"
    if corruption:
        with pytest.raises(ValueError):evaluation.selection_origin(path,reason,chosen,current)
    else:
        origin=evaluation.selection_origin(path,reason,chosen,current)
        assert origin["chosen_lambda"]==1.
        assert origin["report"]["sha256"]==evaluation.sha256(path)
        assert origin["config"]["sha256"]==evaluation.sha256(tmp_path/"pilot_config.json")
