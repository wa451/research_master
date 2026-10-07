# table_eval6_strict_final

| Model | Method | n | P | R | F1 | Jaccard | Exact Match | Paired ΔF1 | min–max | All positive | Exploratory 95% CI |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-5.6-sol | LLM-only-strict | 5 | 0.710 ± 0.067 | 0.659 ± 0.075 | 0.662 ± 0.074 | 0.619 ± 0.083 | 0.488 ± 0.118 | 0.201 ± 0.089 | 0.058–0.298 | True | [0.091, 0.312] |
| gpt-5.6-sol | Proposed-strict | 5 | 0.948 ± 0.029 | 0.826 ± 0.033 | 0.864 ± 0.031 | 0.826 ± 0.033 | 0.720 ± 0.042 | 0.201 ± 0.089 | 0.058–0.298 | True | [0.091, 0.312] |
| claude-fable-5 | LLM-only-strict | 5 | 0.566 ± 0.073 | 0.667 ± 0.081 | 0.586 ± 0.072 | 0.522 ± 0.070 | 0.336 ± 0.094 | 0.173 ± 0.073 | 0.081–0.259 | True | [0.082, 0.264] |
| claude-fable-5 | Proposed-strict | 5 | 0.798 ± 0.050 | 0.782 ± 0.048 | 0.759 ± 0.055 | 0.703 ± 0.063 | 0.544 ± 0.080 | 0.173 ± 0.073 | 0.081–0.259 | True | [0.082, 0.264] |

Equal-weight run means; sample SD (ddof=1), not pooled patterns. N/A excluded, never zero-imputed; SD is N/A when n<2.

Saved end-to-end ADL set consistency; no_occurrence=0; matched/no_adl_overlap excluded; no scorer or ADL logic changes.

Exploratory two-sided Student-t interval of run-index-paired F1 differences: mean +/- t(0.975,n-1)*SD/sqrt(n). No bootstrap, no multiplicity correction. Assumes approximately normal, independent run differences; n=5 cannot establish these assumptions.

Only common completed runs. Matching run indices are not common random seeds or matched episodes/participants. CI describes generation-run variability on one fixed dataset, not population/generalization uncertainty or a causal input-representation effect in Full.

Paired Δ columns describe the method pair and are repeated on both method rows.

