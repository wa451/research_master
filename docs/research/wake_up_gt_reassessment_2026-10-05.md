# Wake-up Ground Truth修正と保存済みパターンによる再評価

確認日: 2026-10-05。対象はGPT-5.6 Sol / Claude Fable 5の現在の掲載結果。評価側の正解定義だけを修正した。LLM・STN・状態・候補パターンは再生成せず、元結果を保持して [新結果](../../results/wake_up_gt_reassessment_20261005/) を分離した。

## 元の問題と修正

primary mapはトイレ/衛生行動を無条件にWake-upへ変換し、集合mapもBed_to_Toilet / Bathroom / Personal_HygieneにWake-upを含めていた。後段のSleep終了後の文脈判定は無条件付与を取り除かなかった。評価5にも集合mapの重複があった。

| raw label | 文脈なしの集合 | 既存ルールでprimary Wake-upになった場合 |
|---|---|---|
| Bed_to_Toilet | {Toileting} | {Toileting, Wake-up} |
| Bathroom / Personal_Hygiene / Bathing | {Hygiene} | {Hygiene, Wake-up} |
| Meal_Preparation | {Meal} | {Meal, Wake-up} |
| Sleeping | {Sleep} | 起床候補ではない |
| Wash_Dishes | {Meal, Housework} | 既存仕様のまま |

- [adl.py](../../src/behavior_pattern_mining/evaluation/adl.py): primary/raw集合mapを修正。`apply_wake_up_rule()`の候補集合、Sleep終了後30分、窓境界は不変。
- [adl_correspondence.py](../../src/behavior_pattern_mining/evaluation/adl_correspondence.py): 評価5のraw集合mapを共通mapから構築。primary追加・Other_ADL・独自map対応は維持。
- [Strict採点](../../scripts/evaluate_6_strict_ablation.py): 古いprimaryカテゴリのCSVを優先せず元CASAS注釈からGTだけを作る。別の採点出力先・GT出典を指定/記録できるようにした。
- 評価6 Full / 7は共有GT loader/集合変換を使用し、今回は元CASAS注釈を明示指定。評価8は修正後の評価6明細を読む。旧GT CSVや旧評価6明細の単なる再利用を「修正後GT」と呼ばない。
- 評価4〜8の文書、既知の不一致、`ai/`を同期。評価4の旧結果自体は依頼範囲外で再採点していない。

## 実データで指標が変わらなかった理由

[GT監査](../../results/wake_up_gt_reassessment_20261005/ground_truth_audit.json): Arubaの6,476 raw区間中、Bed_to_Toilet **157区間すべて**が変更していないSleep終了後30分ルールに該当した。Bathroom / Personal_Hygiene / Bathingの注釈は0区間。Meal_Preparation 1,606区間中336区間も従来どおり文脈Wake-upになる。実データの正解集合の前後差は0で、再採点値も不変だった。

通常時・睡眠中・文脈なしのトイレ/衛生行動でWake-upが消えることは人工fixtureで確認した。**夜間のSleep終了直後にもWake-upを付ける既存ルールは維持**している。夜間覚醒と朝の起床の区別、promptの夜間トイレ指示との意味差は未解決。数値不変は無条件付与の仕様が正しかったことを意味しない。

元注釈1571331行の終了が開始より後でないSleepingは、既存parserと同じ警告・除外を維持した。raw datasetは編集していない。

## A/B/C分類と実行範囲

| 評価 | 分類 | 今回の実行 |
|---|---|---|
| 評価5 | A: GT集合を使用 | 両モデル各5 runと全保存比較手法を再採点。FP/遷移baselineも既存cacheのみ |
| 評価6 Full | A | 両モデル、LLM-only/提案手法、各5 runのtestを再採点 |
| 評価6 Strict | A | 両モデル、両手法、各5 runのtestを再採点 |
| 評価7 Sol | A | 保存28条件×5 runのvalidationを最初に再採点・順位照合 |
| 評価7 Fable | Aだが全探索成果物なし | 全探索未実行。新規探索の生成部分はCなので禁止。Sol選定条件の既存成果物のみ後続で使用 |
| 評価8 | A: 評価6のGT由来指標 | 両モデルfixed / tertileを再集計。自身の状態ID・全220日頻度軸・帯・集計規則は不変 |
| 評価9 | B: 別のGT | 未実行。Hestiaの`truth/activities.json`から独立した活動ラベルを使用 |
| 評価10 | B: 正解ADLなし | 未実行。固定train候補の未来test再出現のみ |
| 上流prepare/extract・STN生成・Hestia全工程 | C: 再生成を伴い得る | 未実行。Hestiaの広いsource fingerprintを偽装更新して既存prepareを通すこともしていない |

評価9の根拠は [metrics.py](../../Hestia/src/smart_home_sim/experiments/metrics.py) の`activity["label"]`、評価10は [evaluation10_switchbot.py](../../src/behavior_pattern_mining/evaluation/evaluation10_switchbot.py) の`ground_truth_used=False`。

## 評価7の停止判定

[判定記録](../../results/wake_up_gt_reassessment_20261005/eval7_gate.json)・[28条件順位比較](../../results/wake_up_gt_reassessment_20261005/eval7_rank_comparison.csv): bestは **K=10, h=2 → K=10, h=2**、validation F1は **0.7830769230769231 → 0.7830769230769231**、差0。全28条件の順位変化0、各5 run完備。元の正式manifestは不変で、新条件の伝播なし。Fableにモデル固有の正式全探索結果があるとは主張しない。

## 修正前→修正後の主要比較

元CSVと新CSVからの平均値（表示時のみ丸め）。P/R/F1/Jaccardはいずれも前後同値。FullとStrictは別の入力条件であり、混ぜて集計していない。

| モデル・トラック | 手法 | Precision | Recall | F1（前→後） | Jaccard |
|---|---|---:|---:|---:|---:|
| Sol Full | LLM-only | 0.649778 | 0.711769 | 0.644517→0.644517 | 0.572820 |
| Sol Full | 提案手法 | 0.851624 | 0.751795 | 0.783960→0.783960 | 0.751795 |
| Fable Full | LLM-only | 0.605909 | 0.647576 | 0.601667→0.601667 | 0.546818 |
| Fable Full | 提案手法 | 0.791620 | 0.801877 | 0.770455→0.770455 | 0.716452 |
| Sol Strict | LLM-only | 0.709549 | 0.658897 | 0.662406→0.662406 | 0.618772 |
| Sol Strict | 提案手法 | 0.948333 | 0.825899 | 0.863881→0.863881 | 0.825899 |
| Fable Strict | LLM-only | 0.566407 | 0.667467 | 0.585992→0.585992 | 0.522402 |
| Fable Strict | 提案手法 | 0.798348 | 0.781852 | 0.759206→0.759206 | 0.703338 |

提案手法−LLM-onlyの平均F1差（前→後）: Sol Full **+0.139443→+0.139443**、Fable Full **+0.168788→+0.168788**、Sol Strict **+0.201475→+0.201475**、Fable Strict **+0.173214→+0.173214**。Strictの対応差SDは0.089225 / 0.073242、各5組すべて正。**両モデル・両トラックの平均F1で提案手法>LLM-onlyという記述的結論は維持**された。統計的有意差・全頻度帯での優位・STN修正後の性能の確認ではない。

機械可読な根拠:

- [main_results.csv](../../results/wake_up_gt_reassessment_20261005/main_results.csv): 丸め前のP/R/F1/Jaccard、前後、平均差、Strict対応差。
- [metric_comparison.csv](../../results/wake_up_gt_reassessment_20261005/metric_comparison.csv): 指標・件数・順位・時間帯/true-label別等**15,902項目、数値差0**。
- [label_binary_comparison.csv](../../results/wake_up_gt_reassessment_20261005/label_binary_comparison.csv): Wake-up / Toileting / HygieneのTP/FP/FN・P/R/F1/Jaccard、前後差0。matchedかつGT定義済みrecordをrun間poolしたone-vs-rest診断であり、平均pattern-set F1とは別指標。分母0は空欄で保持し0点に補完しない。
- [comparison_summary.json](../../results/wake_up_gt_reassessment_20261005/comparison_summary.json): 分類・元集計方法・新CSVのSHA-256。時間帯/ADL表等も保存。pooling等の既知の集計規則は今回変更していない。

## API禁止・保護・再現

[offline runner](../../scripts/rescore_wake_up_ground_truth.py) は許可した5つの採点CLIだけを実行し、network接続・名前解決・subprocess・元repo成果物への書込/削除/renameを実行時に拒否。評価5は全保存パターン/cacheを先に検査し、生成関数も禁止した。provider/model環境変数は出所識別だけに使用した。

[保護検証](../../results/wake_up_gt_reassessment_20261005/preservation_check.json): **33,722ファイル / 8,481,810,965 bytes**の前後inventory SHA-256一致、変更・削除0、API呼出し0。対象は元results/output/picture/state/artifacts、prompt/config、Aruba注釈、生成・状態・network・可視化source等。新採点ディレクトリは検査対象外。

実行順: capture → 評価7の7つのK分割（h集合・5 runは不変）→ 元関数でmerge → gate → A評価 → report → verify。実引数は各出力の`offline_command.json`。完了済み採点先への再実行は拒否するため、消して再実行しない。将来は別の新出力先を明示的に用意する。全ファイル台帳とLaTeX補助ファイル/previewはローカル検証用で、Gitには新CSV・採点metadata・小さな検証証拠だけを保存した。

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/summarize_wake_up_reassessment.py report
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/rescore_wake_up_ground_truth.py verify
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/verify_wake_up_manuscript.py
```

上記は新集計・検証ファイルだけを更新する。抽出・prepare・STN生成・SwitchBot処理は含まない。

## テスト・論文・残る問題

- 親の既存を含む **339 unittest成功**、Hestiaの既存 **127 pytest成功**。API関連はmock/fixtureのみ。通常時/直後/睡眠中/深夜、30分境界、Sleep・Meal_Preparation・Wash_Dishes・他ADL集合、評価5・Strict GT、offline禁止処理、集計/表の追加テストを含む。
- [main_ja.tex](../../iot2026_submission_ja/main_ja.tex) のabstract、結果の位置付け、正解集合生成、Limitations、結論を更新。確定した再採点値が同値なので表の数値は変更していない。評価9/10の数値も未変更。
- [本文・表照合](../../results/wake_up_gt_reassessment_20261005/manuscript_check.json): **338項目成功**、元の数値出所40ファイルhash一致。Sol/Fable・Full/Strict・評価5/6/7/8の行列/有効run数、本文の差・abstract F1を照合。
- LuaLaTeX/BibTeX成功、**8ページ**、未解決参照/引用0、Overfull box 0。全8ページと表をrenderして確認。[新PDF](../../results/wake_up_gt_reassessment_20261005/manuscript/main_ja.pdf) は新出力先のみ。元PDF保持。日本語斜体フォント・ACM投稿体裁等の既存警告は残る。
- **未修正:** STN日境界・時間帯境界（[監査C1](reliability_audit_2026-10-04.md)）。修正後はSTN・LLM入力・パターン再生成・条件再選定が必要になり得るため今回実行していない。checkpoint provenance、空予測/不正record、run/seed・pooling等の別監査事項も解決したと主張しない。
