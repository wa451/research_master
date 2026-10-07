# Eval6/8 保存結果の統計再集計と論文表（2026-10-07）

## 範囲・再現条件

Wake-up GT修正後の `results/wake_up_gt_reassessment_20261005/<model>/eval6_full/`, `eval6_strict/`, `eval8/tertile/` を正本に、GPT-5.6 Sol / Claude Fable 5の保存済みスコアを再集計した。採点し直していない。K=10/h=2、individual、生成Day 1–14、validation Day 15–154、test Day 155–220を固定。pattern JSON、prompt、STN、ADL scorer、Eval7–10の成果物には書き込まない。旧結果・旧表は保持し、論文TeXは今回は編集していない。

新しいCLIは `.env`・LLM SDK・生成器・scorerをimportしない。通信と子プロセスを拒否し、新規出力ディレクトリ外へのファイル書込みを拒否した状態で実行した。**API calls=0、通信/子プロセス試行=0、出力先外書込み試行=0**。過去の公開値に対応するsource hashと今回の入力・保存済みpattern・Strict完了metadata・再集計コードを含む215ファイルを読込後・出力後に検証した。

## 論文用成果物

CSVは丸め前の平均・SD・有効/N/A run数を保持し、Markdownは小数3桁のmean ± SD。SDは標本SD（ddof=1）、runは等重み。F1は保存済みpatternスコアの平均で、平均P/Rの調和平均ではない。

- Eval6 Full: [Markdown](../../results/final_candidate/statistics_20261007/table_eval6_full_final.md) / [CSV](../../results/final_candidate/statistics_20261007/table_eval6_full_final.csv)
- Eval6 Strict: [Markdown](../../results/final_candidate/statistics_20261007/table_eval6_strict_final.md) / [CSV](../../results/final_candidate/statistics_20261007/table_eval6_strict_final.csv)
- Eval8 frequency: [Markdown](../../results/final_candidate/statistics_20261007/table_eval8_frequency_final.md) / [CSV](../../results/final_candidate/statistics_20261007/table_eval8_frequency_final.csv)
- モデル別改善量: [Markdown](../../results/final_candidate/statistics_20261007/table_cross_model_improvement.md) / [CSV](../../results/final_candidate/statistics_20261007/table_cross_model_improvement.csv)
- [Strict run別ΔF1](../../results/final_candidate/statistics_20261007/eval6_strict_paired_differences.csv)、[入力hash・統計定義・sanity check・offline監査](../../results/final_candidate/statistics_20261007/summary_metadata.json)

## Eval6の結果

全指標でrun別値から再計算した平均・SDが既存CSV/JSON summaryと一致した（許容誤差: abs=1e-12, rel=1e-10）。両モデル・両手法ともFullは5 run、Strictは共通完了run 1–5。欠損runなし、指標N/Aなし。P/R/Jaccard/Exact Matchは上記Full/Strict表を参照。

| Model | Track | LLM-only F1 | Proposed F1 | ΔF1 |
| --- | --- | --- | --- | --- |
| Sol | Full | 0.645 ± 0.042 | 0.784 ± 0.077 | +0.139 |
| Fable 5 | Full | 0.602 ± 0.031 | 0.770 ± 0.043 | +0.169 |
| Sol | Strict | 0.662 ± 0.074 | 0.864 ± 0.031 | +0.201 |
| Fable 5 | Strict | 0.586 ± 0.072 | 0.759 ± 0.055 | +0.173 |

| Model | Strict paired ΔF1 mean ± SD | min / max | 正のrun数 | 探索的95% CI |
| --- | --- | --- | --- | --- |
| Sol | 0.201 ± 0.089 | 0.058 / 0.298 | 5/5 | [0.091, 0.312] |
| Fable 5 | 0.173 ± 0.073 | 0.081 / 0.259 | 5/5 | [0.082, 0.264] |

CIは対応run差の両側Student-t区間 `mean ± t(0.975,4) × SD/√5`。bootstrapは使っていない。生成run差の独立性・近似正規性を仮定する参考区間で、5 runだけで仮定を確証できない。同じrun番号は共通乱数seedや共通の観測エピソードを意味せず、区間の大きさはこの組合せにも依存する。母集団の居住者・住宅への一般化、未知期間の不確実性、モデル間優劣の有意差を示す区間ではない。多重比較補正やモデル間検定は実施していない。

FullではFable 5の改善量が大きく、StrictではSolの改善量が大きい。従って一律の「優れたモデル」ではなく、両モデルでLLM-only比の改善が再現した点を主に述べる。Fullはpipeline全体の比較であり、入力表現だけの因果効果と解釈しない。

## Eval8の結果と注意

以下はF1平均（詳細表にはSD、pattern count、occurrence/truth coverage、P/R、weighted F1も掲載）。各セルの有効run数は5、N/A=0。

| Model | Method | Low F1 | Middle F1 | High F1 |
| --- | --- | --- | --- | --- |
| Sol | LLM-only | 0.456 | 0.623 | 0.829 |
| Sol | Proposed | 0.597 | 0.861 | 0.939 |
| Fable 5 | LLM-only | 0.201 | 0.706 | 0.834 |
| Fable 5 | Proposed | 0.566 | 0.833 | 0.923 |

両モデル・両手法で相対的な頻度帯が高いほどF1平均が高い。3帯ともProposedのF1平均がLLM-onlyより高いが、**within-method frequency stratification**であり同じ絶対頻度で調整した比較ではない。例えばSolのLowはLLM-onlyが1–40回、Proposedが0–544回。固定頻度範囲に揃えてProposedが優れる、という主張へ置き換えない。

coverageも一律にProposedが高いわけではない。Sol Lowのoccurrence coverageはProposed 0.653対LLM-only 0.865。一方truth coverageは1.000対0.747。F1・coverage・パターン数は異なる側面を測る。Highのweighted F1はSolでLLM-only 0.896 / Proposed 0.984、Fable 5で0.950 / 0.976だが、頻出パターンに重みが集中した記述値であり低頻度行動の品質保証ではない。

頻度は従来どおり全220日から再構築済みのown-ID一意出現数、score/coverageはtest期間に由来する。その保存済み値だけを使い、今回頻度をtest-onlyに変更していない。論文には「全期間頻度による事後的な層別分析」と注記する。Occurrence coverageは帯内パターン中のtest出現あり割合、truth coverageはtest出現あり中の正解定義可能割合で、生活行動全体の網羅性ではない。weighted F1は正解未定義を除いたpattern F1の出現数加重平均をrunごとに作り、run間で等重み平均する。

## 検証・再実行

新規15テストと既存Eval6/Strict/Eval8/reviewer-responseテストを合わせて**76テスト成功**。範囲外/非有限値、N/A除外と真の0保持、SD、モデル混在、重複/欠損run、共通完了run、t区間、安定tertileとtie、weighted F1、summary不一致、既存出力拒否、通信/書込みガードを検証。実ファイル統合テストは新規一時出力で2回実行し、全CSV/Markdown/metadataのバイト一致を確認した。入力非配置環境ではこの統合テストのみskipする。

```bash
.venv/bin/python scripts/reaggregate_paper_statistics.py --help
.venv/bin/python -m unittest discover -s tests -p test_saved_result_statistics.py
.venv/bin/python scripts/reaggregate_paper_statistics.py \
  --output-dir results/final_candidate/statistics_new_run
```

既存の `statistics_20261007` へ再実行するとエラーで停止し、上書きしない。主コードは[集計関数](../../src/behavior_pattern_mining/evaluation/saved_result_statistics.py)、[CLI](../../scripts/reaggregate_paper_statistics.py)、[テスト](../../tests/test_saved_result_statistics.py)。新規表と監査metadataのみをこの変更の固定成果物として保存し、LLM生成物はGitへ追加しない。
