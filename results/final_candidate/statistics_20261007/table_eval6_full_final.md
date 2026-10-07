# table_eval6_full_final

| Model | Method | n | P | R | F1 | Jaccard | Exact Match |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-5.6-sol | LLM-only | 5 | 0.650 ± 0.034 | 0.712 ± 0.050 | 0.645 ± 0.042 | 0.573 ± 0.046 | 0.362 ± 0.075 |
| gpt-5.6-sol | Proposed | 5 | 0.852 ± 0.062 | 0.752 ± 0.085 | 0.784 ± 0.077 | 0.752 ± 0.085 | 0.659 ± 0.106 |
| claude-fable-5 | LLM-only | 5 | 0.606 ± 0.036 | 0.648 ± 0.049 | 0.602 ± 0.031 | 0.547 ± 0.033 | 0.394 ± 0.064 |
| claude-fable-5 | Proposed | 5 | 0.792 ± 0.042 | 0.802 ± 0.045 | 0.770 ± 0.043 | 0.716 ± 0.045 | 0.554 ± 0.056 |

Equal-weight run means; sample SD (ddof=1), not pooled patterns. N/A excluded, never zero-imputed; SD is N/A when n<2.

Saved end-to-end ADL set consistency; no_occurrence=0; matched/no_adl_overlap excluded; no scorer or ADL logic changes.

