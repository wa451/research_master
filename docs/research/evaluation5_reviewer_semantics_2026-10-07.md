# Evaluation 5査読対応：指標の意味論修正と保存済み成果物の再集計

## 対象と変更

2026-10-07。基準は `3b9140c`。LLM生成・STN生成・ADL照合・評価6--10の実行は行っていない。

- 旧定義は比較可能pairが0でもfragmentation=0、欠損率も集計時に0へ補完していた。
- 新定義はpair=0ならJSON null / CSV空欄、status=N/A、reason=no_comparable_pairs。pairありなら従来の `num_fragmented / num_evaluable_patterns` を使う。比較可能な子だけへ分母を変更しない。
- 平均・標本標準偏差はN/Aを除外。全N/Aなら両方null。有効/N/A run数は新列と既存互換列に保存する。
- legacy率・標準偏差は別列に保持。従来結果を保存したまま、新規ディレクトリへ出力し、既存出力への書込みを拒否する。
- `is_fragmented`、containment閾値0.7、Useful、Contextless、ADL支持の定義・値は維持する。

## 出力と結果

入力は `results/wake_up_gt_reassessment_20261005/<model>/eval5/` の修正済みGT結果。`evaluation5_summary.json` が指す既存patternを読み、詳細CSVとのID・系列・時間帯一致、正式分母、比較可能pair、断片数を確認して再集計した。FP/Transitionは保存詳細のレコードと判定を使用。再生成やADL再照合ではなく、保存済み十分統計からの意味論修正である。

- Sol: `results/gpt-5.6-sol/5_pattern_quality_reviewer_fixed/`
- Fable: `results/claude-fable-5/5_pattern_quality_reviewer_fixed/`
- 各出力: `evaluation5_summary.json`、`evaluation5_summary_by_method.csv`、`evaluation5_summary_by_method_by_run.csv`、`evaluation5_pattern_details.csv`、`offline_audit.json`

提案手法の値（平均±標本標準偏差、表示は小数6桁）：

| 指標 | GPT-5.6 Sol | Claude Fable 5 |
|---|---|---|
| Fragmentation旧定義 | 0.000000 ± 0.000000 | 0.000000 ± 0.000000 |
| Fragmentation新定義 | N/A | N/A |
| 有効/N/A runs | 0 / 5 | 0 / 5 |
| 比較可能pair（各run） | 全run 0 | 全run 0 |
| Useful non-redundant rate | 0.730602 ± 0.078657 | 0.724792 ± 0.051513 |
| Contextless useless rate | 0.147199 ± 0.023666 | 0.100708 ± 0.017315 |

決定的baselineはそれぞれ1回の評価で、両モデルで同値。有効1 / N/A 0であり、fragmentation率は frequency=0.32、rule_light=0.38095238095238093、rule_medium=0、rule_strong=0、fp_growth=0.38、fp_growth_filtered=0.3488372093023256、transition_probability=0.12244897959183673。Rule-M/Sの0は比較可能pairが存在するためN/Aへ変更しない。

新summary JSONのSHA-256：

- Sol: `1140a53e462afb5d8725b34b397517db23d071199ee5e1b7f3173eb84131f688`
- Fable: `0fda294b9ad7a26f656d41b1347c5e6eee611053bc8c2f97f510cbe7a292f9bb`

## GroundednessとStrict

系列長・自己ループ・エッジ存在・設定確率閾値を検査する旧指標は **Structural Groundedness** とする。`structural_groundedness_count/rate` と指標名を追加し、旧 `grounded_count/rate` と `check_sequence` importは維持する。自然言語根拠の正しさは測らない。

評価5の `is_adl_grounded` はHit/Purityによる **ADL support** であり、Structural Groundednessとは別物。既存の列名・閾値・関数名は保持する。

Strictは20%候補制約がない。旧checkerは `--contract strict` を採点前に拒否し、閾値付きスコアを転用しない。Structural Validityを将来報告するなら実際の入力表現での系列支持とStrictの構造条件だけを検査する。今回は新たなStrictスコアを計算せず、既存LLM成果物・評価結果へ書き込まない。

## 検証

- 関連8テストファイル107 tests成功。ペアなしN/A、有効な0、正の率、5 run中N/A除外、全N/A・単run、JSON null/CSV空欄、旧列・旧import互換、旧ファイル保護、Strict拒否、ダッシュボードの新結果優先・N/A表示を含む。
- 専用再集計CLI・正式評価5 CLI・旧名Groundedness CLIの `--help` が正常終了。
- 一時ディレクトリへの独立再集計で、各モデルの5出力ファイルがbyte単位で一致。既存出力先への再実行は拒否。
- 各モデル14入力ファイルのSHA-256を照合。元論文の40ソースとWake-up再採点の105 CSV（合計145ソース）も以前のハッシュと一致。
- 専用CLIはネットワーク・外部プロセスを監査フックで禁止。両モデルともnetwork_attempts=0、process_attempts=0、llm_api_calls=0、patterns_generated=0。

## 論文へ反映すべき点（本文は今回未変更）

1. パターン品質表の提案手法2行にあるfragmentation `0 ± 0` をN/Aへ変更し、有効0 / N/A 5 runsと理由を付記する。
2. 指標定義の「比較可能対が0でも率は0」を削除し、N/A除外の平均・標準偏差と正式分母を明示する。
3. 「断片化率0」から抑制成功を示唆せず、「比較機会がなく本出力集合では評価不能」と書く。Rule-M/Sの評価可能な0とは区別する。
4. 構造検査をGroundednessと呼ぶ箇所はStructural Groundednessとし、意味的正当性・rationale faithfulnessから区別する。ADL支持まで構造指標へ改称しない。
5. Usefulの数値は不変だが、比較対なしで非冗長性を実証したとは書かない。Strictへ20%条件を後付けしない。
6. STNの日・時間帯境界問題、名前・根拠の人手評価不足は未解決のまま。今回の修正で解決した扱いにしない。

## 変更箇所の案内

- 正式評価: `evaluation/adl_correspondence.py`, `evaluation/pattern_quality_semantics.py`, `scripts/evaluate_adl_correspondence.py`
- 保存済み再集計: `scripts/reaggregate_evaluation5_reviewer.py`
- 構造検査と互換入口: `evaluation/groundedness.py`, `evaluation/groundedness_check.py`, `scripts/run_groundedness.py`
- 査読reader: `evaluation/reviewer_response.py`（ADL割当なしも支持条件を満たせば分母へ含め、子数とpair数を区別）
- UI: `app/streamlit_app.py`
- 回帰テスト: `tests/test_adl_correspondence.py`, `tests/test_pattern_quality_semantics.py`, `tests/test_dashboard_model_selection.py`, `tests/test_reviewer_response.py`
- 仕様: 評価3・5・6文書、dashboard運用文書、known_issues、scripts一覧

再現コマンドと定義は[評価5仕様](../evaluations/evaluation_5_adl_correspondence.md)を参照する。生成結果はGitへ一括追加せず、上記のモデル別パスと入力ハッシュで追跡する。
