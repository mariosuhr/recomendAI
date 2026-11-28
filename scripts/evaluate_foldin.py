"""Bounded validation-only study of inference ridge strength; never trains weights.

Ranking uses raw predictions and a fixed external candidate mask. Hidden-item
RMSE covers every hidden rating, including items outside that candidate mask.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sys
import time

import numpy as np
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SELECTION_RULE = {
    "primary": "maximize eligible-domain validation NDCG@10 with eligible-domain Recall@10 guardrail",
    "recall_absolute_tolerance": 0.002,
    "ndcg_absolute_tolerance": 0.001,
    "tie_break": "minimum raw hidden RMSE among candidates within NDCG tolerance of best",
    "fallback": "original training lambda if no guarded candidate remains",
    "diagnostics_only": "out-of-range rate, top10 saturation and latent signal never select lambda",
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        while chunk := stream.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def foldin(model, ids, ratings, reg):
    """Preserve serving's float32 Gram and float64 residual operation order."""
    if not np.isfinite(reg) or reg <= 0:
        raise ValueError("reg must be finite and positive")
    keep = model.eligible[ids]
    ids, ratings = ids[keep], ratings[keep]
    if not len(ids):
        return None
    x = np.column_stack([model.Q[ids], np.ones(len(ids), dtype="float32")])
    y = ratings - model.mu - model.itembias[ids]
    penalty = np.eye(model.Q.shape[1] + 1, dtype="float32") * reg
    return np.linalg.solve(x.T @ x + penalty, x.T @ y)


def predict_items(model, solution, target):
    out = model.fallback[target].copy()
    if solution is not None:
        keep = model.eligible[target]
        chosen = target[keep]
        out[keep] = model.mu + model.itembias[chosen] + model.Q[chosen] @ solution[:-1] + solution[-1]
    return out


def rank_candidates(candidate_ids, scores, context, k=10):
    keep = ~np.isin(candidate_ids, context)
    ids, values = candidate_ids[keep], scores[keep]
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite raw ranking score")
    n = min(k, len(ids))
    if not n:
        return ids, values
    threshold = np.partition(values, len(values) - n)[-n]
    selected = np.flatnonzero(values >= threshold)
    selected = selected[np.lexsort((ids[selected], -values[selected]))[:n]]
    return ids[selected], values[selected]


def ranking_metrics(rank, hidden, truth):
    # Full hidden relevant set is retained: filtering cannot inflate denominators.
    relevant = hidden[truth >= 4]
    if not len(relevant):
        return None, None
    hits = np.isin(rank, relevant)
    dcg = np.sum(hits / np.log2(np.arange(len(rank)) + 2))
    ideal = np.sum(1 / np.log2(np.arange(min(10, len(relevant))) + 2))
    return float(dcg / ideal), float(hits.sum() / len(relevant))


def mean_ci(values):
    values = np.asarray(values, dtype=float)
    if not len(values):
        return [None, None]
    rng = np.random.default_rng(42)
    means = [values[rng.integers(len(values), size=len(values))].mean() for _ in range(1000)]
    return np.quantile(means, [0.025, 0.975]).tolist()


def choose(results, baseline):
    original = results[str(baseline)]
    guarded = [(reg, r) for reg, r in results.items()
               if r["eligible_recall10"] is not None and r["eligible_recall10"] >= original["eligible_recall10"] - SELECTION_RULE["recall_absolute_tolerance"]]
    if not guarded:
        return baseline
    best = max(r["eligible_ndcg10"] for _, r in guarded)
    tied = [(reg, r) for reg, r in guarded if r["eligible_ndcg10"] >= best - SELECTION_RULE["ndcg_absolute_tolerance"]]
    return float(min(tied, key=lambda item: (item[1]["raw_rmse"], float(item[0])))[0])


def evaluate_grid(model, episodes, candidates, regs, budget=600):
    start = time.monotonic()
    records = {str(reg): [] for reg in regs}
    counters = {str(reg): dict(se=0., clipped_se=0., hidden=0, outside=0, predictions=0, saturated=0, top=0) for reg in regs}
    completed = 0
    user_hash = hashlib.sha256()
    for user, ids, ratings, hidden, truth in episodes:
        if time.monotonic() - start >= budget:
            break
        episode_rows = {}
        for reg in regs:
            key = str(reg)
            solution = foldin(model, ids, ratings, reg)
            scores = predict_items(model, solution, candidates)
            raw = predict_items(model, solution, hidden)
            rank, top = rank_candidates(candidates, scores, ids)
            ndcg, recall = ranking_metrics(rank, hidden, truth)
            in_domain = np.isin(hidden, candidates)
            eligible_ndcg, eligible_recall = ranking_metrics(rank, hidden[in_domain], truth[in_domain])
            unseen = scores[~np.isin(candidates, ids)]
            counter = counters[key]
            counter["se"] += float(np.sum((raw - truth) ** 2))
            counter["clipped_se"] += float(np.sum((np.clip(raw, .5, 5) - truth) ** 2))
            counter["hidden"] += len(hidden)
            counter["outside"] += int(np.sum((unseen < .5) | (unseen > 5)))
            counter["predictions"] += len(unseen)
            counter["saturated"] += int(np.sum(top >= 5))
            counter["top"] += len(top)
            supported = model.eligible[candidates]
            signal = scores[supported] - model.mu - model.itembias[candidates[supported]]
            episode_rows[key] = dict(ndcg=ndcg, recall=recall, eligible_ndcg=eligible_ndcg,
                eligible_recall=eligible_recall, original_positives=int(np.sum(truth>=4)),
                eligible_positives=int(np.sum((truth>=4)&in_domain)), context=len(ids),
                latent_norm=float(np.linalg.norm(solution[:-1])) if solution is not None else 0.,
                bias=float(solution[-1]) if solution is not None else 0.,
                personal_signal_std=float(np.std(signal)),
                max_raw=float(unseen.max()) if len(unseen) else None)
        for key, row in episode_rows.items():
            records[key].append(row)
        completed += 1
        user_hash.update(np.asarray([user],dtype="<i8").tobytes())
        if completed % 100 == 0:
            print(f"validation episodes={completed}; elapsed={time.monotonic()-start:.1f}s", flush=True)
    results = {}
    baseline = records[str(regs[0])]
    for key, rows in records.items():
        counter = counters[key]
        def avg(field):
            vals = [r[field] for r in rows if r[field] is not None]
            return float(np.mean(vals)) if vals else None
        result = dict(users=completed, relevant_users=sum(r["ndcg"] is not None for r in rows),
            ndcg10=avg("ndcg"), recall10=avg("recall"),
            eligible_ndcg10=avg("eligible_ndcg"), eligible_recall10=avg("eligible_recall"),
            users_with_eligible_positives=sum(r["eligible_ndcg"] is not None for r in rows),
            users_without_eligible_positives=sum(r["eligible_ndcg"] is None for r in rows),
            relevant_item_retention=sum(r["eligible_positives"] for r in rows)/max(1,sum(r["original_positives"] for r in rows)),
            raw_rmse=float(np.sqrt(counter["se"] / counter["hidden"])) if counter["hidden"] else None,
            clipped_rmse=float(np.sqrt(counter["clipped_se"] / counter["hidden"])) if counter["hidden"] else None,
            hidden_ratings=counter["hidden"], candidate_predictions=counter["predictions"],
            raw_outside_fraction=counter["outside"] / max(1,counter["predictions"]),
            top10_saturation_fraction=counter["saturated"] / max(1,counter["top"]),
            mean_latent_norm=avg("latent_norm"), mean_user_bias=avg("bias"),
            mean_personal_signal_std=avg("personal_signal_std"), mean_max_raw=avg("max_raw"))
        for field in ["ndcg", "recall", "eligible_ndcg", "eligible_recall"]:
            deltas = [r[field]-b[field] for r,b in zip(rows,baseline) if r[field] is not None]
            result[field+"_paired_delta"] = float(np.mean(deltas)) if deltas else None
            result[field+"_paired_delta_95ci"] = mean_ci(deltas)
            base = [b[field] for b in baseline if b[field] is not None]
            base_mean = float(np.mean(base)) if base else 0.
            result[field+"_relative_delta"] = result[field+"_paired_delta"]/base_mean if base_mean else None
        results[key] = result
    return results, dict(completed_episodes=completed, seconds=time.monotonic()-start,
                         budget_seconds=budget, stopped_by_budget=time.monotonic()-start >= budget,
                         ordered_user_ids_sha256=user_hash.hexdigest())


def episode_window(episodes, skip, limit):
    """Skip the fixed selection prefix before taking a disjoint confirmation window."""
    return itertools.islice(episodes, skip, skip+limit)


def candidate_provenance(model, supplied_mask, catalog_path):
    from recomendai.recommendation import candidate_policy
    from recomendai.ml import enrich_catalog
    movies = enrich_catalog.candidate_movie_attributes(model.metadata["movies"], enrich_catalog.read_catalog(catalog_path))
    policy = candidate_policy.CandidatePolicy()
    recomputed, diagnostics = policy.evaluate(movies)
    if not np.array_equal(recomputed, supplied_mask):
        raise ValueError("Supplied mask differs from catalog-enrichment-policy reconstruction")
    return dict(catalog_parquet_sha256=sha256(catalog_path),
        input_artifact_catalog_sha256=model.metadata["catalog_sha256"],
        enriched_catalog_sha256=enrich_catalog.catalog_digest(movies),
        classifier_version=enrich_catalog.CLASSIFIER_VERSION,
        enrichment_code_sha256=sha256(enrich_catalog.__file__),
        candidate_policy_code_sha256=sha256(candidate_policy.__file__),
        overrides=None, mask_recomputed_equal=True, policy=diagnostics)



def selection_origin(path, reason, chosen, config):
    """Bind a policy revision to its original selection, without reselecting."""
    if not reason or not reason.strip():
        raise ValueError("Selection origin requires a policy revision reason")
    path = Path(path)
    config_path = path.with_name(path.stem + "_config.json")
    report = json.loads(path.read_text())
    original = json.loads(config_path.read_text())
    if report["config"] != original or original["phase"] != "selection":
        raise ValueError("Selection origin report/config mismatch or phase")
    if chosen != report["chosen_lambda"] or chosen not in original["lambdas"]:
        raise ValueError("Fixed confirmation lambda differs from original selection")
    for key in ("split", "test_split_evaluated", "seed", "episode_order_seed", "protocol", "artifact_weights_sha256", "training_lambda"):
        if config[key] != original[key]:
            raise ValueError("Selection origin protocol/weights mismatch: " + key)
    if original["split"] != 1 or original["test_split_evaluated"] or original["skipped_selection_episodes"] != 0 or original.get("fixed_confirmation_lambda") is not None or report["runtime"]["stopped_by_budget"]:
        raise ValueError("Selection origin must be a complete validation selection prefix")
    if config["skipped_selection_episodes"] != report["runtime"]["completed_episodes"]:
        raise ValueError("Confirmation must skip exactly the original selection prefix")
    return {"report": {"path": str(path), "sha256": sha256(path)},
            "config": {"path": str(config_path), "sha256": sha256(config_path)},
            "reason": reason.strip(), "chosen_lambda": chosen}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", default="artifacts/letterboxd-factorization")
    parser.add_argument("--data", default="experiments/letterboxd-v1/data")
    parser.add_argument("--candidate-mask", required=True, help="Boolean .npy mask in artifact movie order")
    parser.add_argument("--candidate-policy", required=True)
    parser.add_argument("--output", default="reports/mainstream/foldin_pilot")
    parser.add_argument("--limit", type=int, default=2000)
    parser.add_argument("--budget", type=float, default=600)
    parser.add_argument("--regs", type=float, nargs="+", default=[.0001,.01,.1,1.,10.])
    parser.add_argument("--confirmation-lambda", type=float, help="Previously selected lambda; compare only, never reselect")
    parser.add_argument("--selection-origin", help="Original pilot report for an explicit candidate-policy revision")
    parser.add_argument("--selection-origin-reason", help="Reason for confirming the fixed original selection under the revised policy")
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--audit-pilot", help="Existing pilot output prefix; append a retrospective provenance audit without modifying its predeclared config")
    args = parser.parse_args()
    if not 0 < args.budget <= 600 or args.limit <= 0 or args.skip < 0:
        parser.error("pilot requires positive limit and budget <=600 seconds")
    from recomendai.recommendation.factorization import FactorizationModel
    from recomendai.ml.data import Data, dump
    model = FactorizationModel(args.artifact)
    baseline = float(model.metadata["reg"])
    regs = [baseline] + [reg for reg in args.regs if reg != baseline]
    if len(set(regs)) != len(regs) or any(not np.isfinite(reg) or reg <= 0 for reg in regs):
        parser.error("regularization values must be distinct, finite and positive")
    if args.confirmation_lambda is not None and set(regs) != {baseline,args.confirmation_lambda}:
        parser.error("confirmation requires only baseline and the previously selected lambda")
    if (args.selection_origin or args.selection_origin_reason) and (not args.selection_origin or args.confirmation_lambda is None):
        parser.error("selection origin requires a report and fixed confirmation lambda")
    mask = np.load(args.candidate_mask, allow_pickle=False)
    if mask.dtype != np.bool_ or mask.shape != model.eligible.shape or not mask.any():
        raise ValueError("candidate mask must be nonempty boolean array in artifact order")
    artifact_hash = sha256(Path(args.artifact)/"model.npz")
    provenance = candidate_provenance(model, mask, Path(args.data)/"catalog.parquet")
    config = dict(split=1, test_split_evaluated=False, seed=42, episode_order_seed=43,
        protocol="Data.episodes(split=1); 80% context, 20% hidden; relevant >=4; primary eligible-domain denominators plus all-hidden denominators; all supported context retained",
        requested_episodes=args.limit, skipped_selection_episodes=args.skip, lambdas=regs, selection_rule=SELECTION_RULE,
        candidate_policy=args.candidate_policy, candidate_count=int(mask.sum()),
        candidate_mask_sha256=sha256(args.candidate_mask), artifact_weights_sha256=artifact_hash,
        training_lambda=baseline, score_clipping_for_ranking=False, threads=1,
        phase="confirmation" if args.confirmation_lambda is not None else "selection",
        fixed_confirmation_lambda=args.confirmation_lambda, candidate_provenance=provenance)
    config["evaluator_code_sha256"] = sha256(__file__)
    if args.selection_origin:
        config["selection_origin"] = selection_origin(args.selection_origin, args.selection_origin_reason, args.confirmation_lambda, config)
    for path in (args.output+"_config.json", args.output+".json", args.output+".md"):
        if Path(path).exists():
            raise ValueError("Output already exists: " + path)
    if args.audit_pilot:
        original = json.loads(Path(args.audit_pilot+"_config.json").read_text())
        if original["candidate_mask_sha256"] != config["candidate_mask_sha256"] or original["artifact_weights_sha256"] != artifact_hash:
            raise ValueError("Pilot audit inputs differ from original config")
        dump(args.audit_pilot+"_provenance_audit.json", dict(retrospective_audit=True,
            predeclared_config_sha256=sha256(args.audit_pilot+"_config.json"),
            candidate_provenance=provenance, mask_sha256=config["candidate_mask_sha256"],
            correction="test_split_accessed=false in original config means test_split_evaluated=false; Data loads the shared matrix but no split2 episode was evaluated"))
    dump(args.output+"_config.json", config)  # Predeclare before opening validation data.
    data = Data(args.data)
    if data.catalog.film_slug.tolist() != [m["id"] for m in model.metadata["movies"]]:
        raise ValueError("data catalog order differs from artifact")
    with threadpool_limits(limits=1):
        episodes = episode_window(data.episodes(split=1),args.skip,args.limit)
        results, runtime = evaluate_grid(model, episodes, np.flatnonzero(mask), regs, args.budget)
    if sha256(Path(args.artifact)/"model.npz") != artifact_hash:
        raise RuntimeError("weights changed during evaluation")
    if runtime["completed_episodes"] == 0:
        raise RuntimeError("no complete validation episodes")
    chosen = args.confirmation_lambda if args.confirmation_lambda is not None else choose(results, baseline)
    report = dict(config=config, runtime=runtime, results=results, chosen_lambda=chosen,
        weights_unchanged=True, limitation=(f"Fixed-lambda confirmation skips the first {args.skip} selection episodes; conditional validation evidence after pilot selection, not a fresh test estimate. Test split is not evaluated."
            if args.confirmation_lambda is not None else "Pilot selection on validation only; confirmation on remaining/full validation recommended before serving change."))
    dump(args.output+".json", report)
    lines = ["# Fold-in regularization validation study", "", f"Phase: {config['phase']}. Split 1 only; {runtime['completed_episodes']} identical episodes; skipped selection prefix: {args.skip}; seed 42; {int(mask.sum())} fixed candidates.",
        f"Policy: {args.candidate_policy}. Raw ranking; hidden RMSE includes all hidden items. No retraining or test evaluation.", "",
        "| Lambda | Eligible NDCG@10 | Eligible Recall@10 | All-hidden NDCG | All-hidden Recall | Raw RMSE | Clipped RMSE | Outside range | Top10 >=5 | Signal std |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for reg,r in results.items():
        lines.append(f"| {reg} | {r['eligible_ndcg10']:.6f} | {r['eligible_recall10']:.6f} | {r['ndcg10']:.6f} | {r['recall10']:.6f} | {r['raw_rmse']:.6f} | {r['clipped_rmse']:.6f} | {r['raw_outside_fraction']:.3%} | {r['top10_saturation_fraction']:.3%} | {r['mean_personal_signal_std']:.4f} |")
    lines += ["", f"Predeclared choice: **lambda={chosen}**. {SELECTION_RULE}", "",
        f"Elapsed: {runtime['seconds']:.1f}s; budget {args.budget}s. Weights SHA256 unchanged: `{artifact_hash}`.",
        "Paired bootstrap 95% delta intervals are in JSON (1,000 resamples, seed42). These are pilot estimates and do not adjust for grid selection.",
        report["limitation"]]
    Path(args.output+".md").write_text("\n".join(lines)+"\n")
    print(json.dumps(dict(chosen_lambda=chosen, runtime=runtime, results=results), indent=2))


if __name__ == "__main__":
    main()
