# Fold-in regularization validation study

Phase: confirmation. Split 1 only; 24308 identical episodes; skipped selection prefix: 2000; seed 42; 13539 fixed candidates.
Policy: mainstream-v3. Raw ranking; hidden RMSE includes all hidden items. No retraining or test evaluation.

| Lambda | Eligible NDCG@10 | Eligible Recall@10 | All-hidden NDCG | All-hidden Recall | Raw RMSE | Clipped RMSE | Outside range | Top10 >=5 | Signal std |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.0001 | 0.068210 | 0.013527 | 0.068149 | 0.012616 | 0.867572 | 0.757989 | 6.420% | 79.494% | 0.7690 |
| 1.0 | 0.075137 | 0.017393 | 0.075050 | 0.016321 | 0.698921 | 0.696898 | 0.810% | 67.901% | 0.4004 |

Predeclared choice: **lambda=1.0**. {'primary': 'maximize eligible-domain validation NDCG@10 with eligible-domain Recall@10 guardrail', 'recall_absolute_tolerance': 0.002, 'ndcg_absolute_tolerance': 0.001, 'tie_break': 'minimum raw hidden RMSE among candidates within NDCG tolerance of best', 'fallback': 'original training lambda if no guarded candidate remains', 'diagnostics_only': 'out-of-range rate, top10 saturation and latent signal never select lambda'}

Elapsed: 140.7s; budget 600.0s. Weights SHA256 unchanged: `1ec7360a5473a7339e9c053b599b6cad36d54b5ba0faa0bbc9c11da9c8435b37`.
Paired bootstrap 95% delta intervals are in JSON (1,000 resamples, seed42). These are pilot estimates and do not adjust for grid selection.
Fixed-lambda confirmation skips the first 2000 selection episodes; conditional validation evidence after pilot selection, not a fresh test estimate. Test split is not evaluated.
