# 現在のチェックポイント

更新日: 2026-10-05。対象はWake-up Ground Truthの評価側だけの修正・保存済みパターンによる再採点。

- **完了と根拠:** [再評価報告](../docs/research/wake_up_gt_reassessment_2026-10-05.md)、[前後比較](../results/wake_up_gt_reassessment_20261005/comparison_summary.json)。rawトイレ/衛生labelからWake-upを無条件付与しない。評価5も共通map、Strictは旧GT CSVを優先しない。
- **研究条件不変:** 既存Sleep終了後30分ルール・候補集合、K/h、状態、センサー表現、smoothing、STN、prompt、extractor、保存pattern/LLM出力を変更せず、実API呼出し0。
- **再採点:** 評価7 Solの28条件×5 runを先行確認しbest K=10/h=2と全順位が不変。次にSol/Fableの評価5、6 Full/Strict、8 fixed/tertileを保存成果物だけで実行。評価9/10は別GT/ADLなしのため未実行。Fable全探索成果物はなく新規生成しない。
- **結果:** 指標等15,902比較の数値差0。Aruba Bed_to_Toilet157区間は全て既存文脈ルールに該当、対象衛生label注釈0のため実GT集合不変。両モデル・Full/Strictの平均F1で提案手法>LLM-onlyを維持。統計的有意差の確認ではない。
- **保護:** [証拠](../results/wake_up_gt_reassessment_20261005/preservation_check.json)で原成果物等33,722ファイルの前後hash一致、変更/削除0。新採点は専用results下。大きな保護台帳はローカルのみ。
- **検証:** 親339 unittest・Hestia127 pytest成功。本文/表338項目照合、元数値出所40ファイルhash一致。`main_ja.tex`はGT説明・abstract・制約・結論を更新、数値不変。8ページコンパイル・全ページ表示確認、未解決参照/引用・Overfull 0。
- **未解決:** [監査](../docs/research/reliability_audit_2026-10-04.md) C1のSTN日/時間帯境界は未修正、直すとパターン再生成が必要。30分ルールは夜間覚醒と朝の起床を区別しない。provenance・空予測・pooling等の別課題も未解決。今回の限定修正を研究全体の信頼性回復とみなさない。
- **継続:** 既存結果を削除/上書きせず新条件を伝播しない。上流修正・再生成・人手採点は別の研究判断と依頼が必要。開始時の未追跡state生成物は触らずstageしない。
