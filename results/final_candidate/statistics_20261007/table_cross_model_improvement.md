# table_cross_model_improvement

| Model | Track | n | LLM-only F1 | Proposed F1 | ΔF1 |
| --- | --- | --- | --- | --- | --- |
| gpt-5.6-sol | Full | 5 | 0.645 ± 0.042 | 0.784 ± 0.077 | 0.139 |
| gpt-5.6-sol | Strict | 5 | 0.662 ± 0.074 | 0.864 ± 0.031 | 0.201 |
| claude-fable-5 | Full | 5 | 0.602 ± 0.031 | 0.770 ± 0.043 | 0.169 |
| claude-fable-5 | Strict | 5 | 0.586 ± 0.072 | 0.759 ± 0.055 | 0.173 |

Equal-weight run means; sample SD (ddof=1), not pooled patterns. N/A excluded, never zero-imputed; SD is N/A when n<2.

Saved end-to-end ADL set consistency; no_occurrence=0; matched/no_adl_overlap excluded; no scorer or ADL logic changes.

Only common completed runs. Matching run indices are not common random seeds or matched episodes/participants. CI describes generation-run variability on one fixed dataset, not population/generalization uncertainty or a causal input-representation effect in Full.

