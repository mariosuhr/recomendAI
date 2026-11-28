# Fold-in regularization: fixed lambda 1 confirmed

Use **inference ridge lambda 1.0**, independently of the unchanged training
lambda 0.0001. No model weights were trained or modified by this study.

The first 2,000 deterministic validation episodes selected lambda 1 from
`{0.0001, 0.01, 0.1, 1, 10}` under the predeclared ranking-first rule.
Lambda 10 had lower RMSE but worse NDCG/Recall than lambda 1, and was not selected.
The selected lambda was then frozen and compared against the original lambda on
all **24,308 disjoint remaining validation episodes**, skipping the selection
prefix. Confirmation completed in 159.3 seconds with no budget truncation.

| Confirmation metric | Original 0.0001 | Fixed 1.0 | Change |
|---|---:|---:|---:|
| Eligible-domain NDCG@10 | 0.0664735 | 0.0729983 | +9.82% |
| Eligible-domain Recall@10 | 0.0132056 | 0.0168721 | +27.76% |
| All-hidden NDCG@10 | 0.0664129 | 0.0729136 | +9.79% |
| All-hidden Recall@10 | 0.0123156 | 0.0158312 | +28.55% |
| Raw hidden RMSE | 0.867572 | 0.698921 | lower |
| Clipped hidden RMSE | 0.757989 | 0.696898 | lower |
| Unseen candidate raw score outside [0.5,5] | 6.43% | 0.817% | lower |
| Top-10 raw scores >=5 | 79.77% | 68.34% | substantial saturation remains |
| Mean personalization signal standard deviation | 0.7690 | 0.4004 | still nonzero |

Paired bootstrap 95% absolute delta intervals: eligible NDCG
`[0.00599308, 0.00703508]`; eligible Recall `[0.00333080, 0.00400455]`.
Bootstrap uses 1,000 resamples with seed 42. This is conditional validation
confirmation after pilot selection, not a fresh test estimate. Split 2 was not
evaluated, and the historical test-use status of frozen experiments is unchanged.

Every lambda uses the same 13,546 candidates: runtime at least 60 minutes,
global Letterboxd rating count at least 10,000, conservative concert exclusion
v2, unknown concert status retained, missing required numeric metadata excluded.
Ranking uses raw scores without clipping. All supported context ratings remain
available for fold-in, including short films and excluded candidate types.
Primary relevance denominators include only eligible hidden ratings >=4;
all-hidden denominator metrics are also reported. Confirmation retains 89.77%
of hidden positives; 24,291 users have eligible positives and 17 have none.
RMSE covers every one of the 2,405,767 hidden ratings.

The candidate mask is reconstructed from the source catalog before evaluation
and checked against its saved `.npy` representation. The config records catalog,
enriched catalog, mask, classifier/policy/evaluator code and weights hashes.
Weights SHA256 remains
`1ec7360a5473a7339e9c053b599b6cad36d54b5ba0faa0bbc9c11da9c8435b37`.
Ordered episode-user hashes are recorded without persisting ratings or history.

Evidence: `foldin_pilot_v2.json`, `foldin_pilot_v2_config.json`,
`foldin_confirmation_v2.json`, `foldin_confirmation_v2_config.json`.
The original v1 pilot is preserved and explicitly marked superseded because
its concert classifier excluded some legitimate music documentaries.
Evaluator validation: 11 tests passed, including ridge-equation parity,
candidate-only prediction parity, raw ranking, relevance denominators,
ranking-first selection and disjoint sampling windows.
