# table_eval8_frequency_final

| Model | Method | Band | n | Patterns/run | Occurrence coverage | Truth coverage | P | R | F1 | Weighted F1 | Count range |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-5.6-sol | LLM-only | Low | 5 | 5.600 ± 0.894 | 0.865 ± 0.141 | 0.747 ± 0.089 | 0.438 ± 0.058 | 0.535 ± 0.192 | 0.456 ± 0.119 | 0.605 ± 0.082 | 1–40 |
| gpt-5.6-sol | LLM-only | Middle | 5 | 5.000 ± 0.707 | 1.000 ± 0.000 | 0.967 ± 0.075 | 0.665 ± 0.049 | 0.645 ± 0.051 | 0.623 ± 0.040 | 0.678 ± 0.031 | 19–84 |
| gpt-5.6-sol | LLM-only | High | 5 | 5.000 ± 0.707 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.818 ± 0.083 | 0.930 ± 0.071 | 0.829 ± 0.065 | 0.896 ± 0.092 | 82–2181 |
| gpt-5.6-sol | Proposed | Low | 5 | 4.000 ± 0.707 | 0.653 ± 0.106 | 1.000 ± 0.000 | 0.613 ± 0.157 | 0.588 ± 0.139 | 0.597 ± 0.143 | 0.862 ± 0.232 | 0–544 |
| gpt-5.6-sol | Proposed | Middle | 5 | 3.200 ± 0.447 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.797 ± 0.106 | 0.861 ± 0.079 | 0.850 ± 0.079 | 217–3853 |
| gpt-5.6-sol | Proposed | High | 5 | 3.200 ± 0.447 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.908 ± 0.085 | 0.939 ± 0.057 | 0.984 ± 0.016 | 3563–30399 |
| claude-fable-5 | LLM-only | Low | 5 | 8.600 ± 0.548 | 0.608 ± 0.085 | 0.533 ± 0.125 | 0.180 ± 0.095 | 0.242 ± 0.099 | 0.201 ± 0.095 | 0.458 ± 0.212 | 0–23 |
| claude-fable-5 | LLM-only | Middle | 5 | 8.400 ± 0.548 | 0.975 ± 0.056 | 0.833 ± 0.093 | 0.714 ± 0.044 | 0.760 ± 0.051 | 0.706 ± 0.031 | 0.752 ± 0.050 | 8–80 |
| claude-fable-5 | LLM-only | High | 5 | 7.800 ± 0.447 | 1.000 ± 0.000 | 0.975 ± 0.056 | 0.855 ± 0.105 | 0.873 ± 0.041 | 0.834 ± 0.041 | 0.950 ± 0.026 | 69–2181 |
| claude-fable-5 | Proposed | Low | 5 | 6.400 ± 0.548 | 0.771 ± 0.152 | 0.971 ± 0.064 | 0.593 ± 0.184 | 0.588 ± 0.150 | 0.566 ± 0.170 | 0.694 ± 0.144 | 0–403 |
| claude-fable-5 | Proposed | Middle | 5 | 6.200 ± 0.447 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.807 ± 0.092 | 0.928 ± 0.061 | 0.833 ± 0.074 | 0.847 ± 0.078 | 310–3209 |
| claude-fable-5 | Proposed | High | 5 | 6.000 ± 0.707 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.986 ± 0.032 | 0.899 ± 0.038 | 0.923 ± 0.025 | 0.976 ± 0.014 | 2447–30399 |

Equal-weight run means; sample SD (ddof=1), not pooled patterns. N/A excluded, never zero-imputed; SD is N/A when n<2.

Saved end-to-end ADL set consistency; no_occurrence=0; matched/no_adl_overlap excluded; no scorer or ADL logic changes.

Exploratory two-sided Student-t interval of run-index-paired F1 differences: mean +/- t(0.975,n-1)*SD/sqrt(n). No bootstrap, no multiplicity correction. Assumes approximately normal, independent run differences; n=5 cannot establish these assumptions.

Only common completed runs. Matching run indices are not common random seeds or matched episodes/participants. CI describes generation-run variability on one fixed dataset, not population/generalization uncertainty or a causal input-representation effect in Full.

within-method frequency stratification: tertiles independently assigned within each method x run. Proposed Low and LLM-only Low are NOT the same absolute frequency range. Stable ID ordering splits ties; ranges can overlap.

Saved own-ID deduplicated counts use the full 220-day state series; ADL scores/coverage use Eval6 holdout test (Days 155-220). This is a post-hoc descriptive analysis, not test-only frequency or prospective evaluation.

Occurrence coverage = test-matched patterns / all patterns in band; truth coverage = truth-defined patterns / test-matched patterns (legacy 0 when denominator=0). Neither measures recall of all real-world activities.

Within each run/band: sum(saved pattern F1 * corrected occurrence count) / sum(eligible corrected counts); exclude truth-undefined records, N/A if positive weight absent. Then equal-weight mean across valid runs, not a harmonic mean of aggregate P/R.

