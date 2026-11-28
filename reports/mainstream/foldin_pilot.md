# Fold-in regularization validation pilot

Split 1 only; 2000 identical episodes; seed 42; 13535 fixed candidates.
Policy: runtime>=60min; global Letterboxd ratings>=10000; concert exclusion; missing runtime/count excluded. Raw ranking; hidden RMSE includes all hidden items. No retraining or test evaluation.

| Lambda | Eligible NDCG@10 | Eligible Recall@10 | All-hidden NDCG | All-hidden Recall | Raw RMSE | Clipped RMSE | Outside range | Top10 >=5 | Signal std |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.0001 | 0.068405 | 0.013194 | 0.068287 | 0.012378 | 0.858302 | 0.752642 | 6.688% | 80.740% | 0.7810 |
| 0.01 | 0.068704 | 0.013306 | 0.068575 | 0.012478 | 0.762471 | 0.737201 | 4.643% | 80.670% | 0.6507 |
| 0.1 | 0.070351 | 0.014669 | 0.070201 | 0.013707 | 0.726736 | 0.717649 | 2.531% | 79.765% | 0.5404 |
| 1.0 | 0.075427 | 0.017483 | 0.075226 | 0.016397 | 0.691188 | 0.688991 | 0.885% | 68.305% | 0.3994 |
| 10.0 | 0.071998 | 0.014804 | 0.071856 | 0.013843 | 0.666500 | 0.666211 | 0.203% | 30.830% | 0.2459 |

Predeclared choice: **lambda=1.0**. {'primary': 'maximize eligible-domain validation NDCG@10 with eligible-domain Recall@10 guardrail', 'recall_absolute_tolerance': 0.002, 'ndcg_absolute_tolerance': 0.001, 'tie_break': 'minimum raw hidden RMSE among candidates within NDCG tolerance of best', 'fallback': 'original training lambda if no guarded candidate remains', 'diagnostics_only': 'out-of-range rate, top10 saturation and latent signal never select lambda'}

Elapsed: 32.8s; budget 600.0s. Weights SHA256 unchanged: `1ec7360a5473a7339e9c053b599b6cad36d54b5ba0faa0bbc9c11da9c8435b37`.
Paired bootstrap 95% delta intervals are in JSON (1,000 resamples, seed42). These are pilot estimates and do not adjust for grid selection.
Pilot selection on validation only; confirmation on remaining/full validation recommended before serving change.
