# C1・H7・H3オフライン監査（2026-10-29）

入口は`scripts/audit_c1_h7_h3.py`。既存パターンだけを使い、LLM生成・条件選定manifestの更新は行わない。実行時のaudit hookでnetwork、子process、監査先以外への書込みを拒否する。既存データ・成果物の全ファイルSHA-256を前後で比較する。監査先は`results/reviewer_c1_h7_h3_audit/`、旧結果と区別し、Git管理しない。

```bash
.venv/bin/python scripts/audit_c1_h7_h3.py --source-commit <監査コードのcommit> --stage all
```

`c1`, `score`, `report`, `verify`を順に個別実行もできる。`verify`は必ず最後に実行する。新しい監査には別の`--output-dir results/reviewer_c1_h7_h3_audit_<識別子>`を使う。同じ監査内のstage再実行はその監査出力だけを更新する。

- C1: 保存済み状態表・センサ順・K/h・5秒平滑化固定。14日28条件と存在する154日条件の各時間帯STNについて、本番kernel/exporterと独立oracleの一致を検証する。修正前回数は旧JSON再現が確認できた条件だけ示す。保存済みSTN差と当時の送信request証跡は区別する。
- H7: Evaluation 6 Full/StrictのSol/Fable、Evaluation 7の保存済みSol28条件各5 runを再採点。旧照合+旧10カテゴリ→修正照合+旧10カテゴリ→修正照合+9カテゴリの順に変更を分離する。高速indexの代表系列を本番exact照合とassert照合する。strictはcomplete metadata必須、欠損はunavailableへ明示する。
- H3: [イベント定義](wakeup_event_definition.md)。旧30分proxy、9カテゴリ、独立イベント指標を保存し、新10カテゴリ統合F1はN/A。testの結果からアンカー・閾値を選ばない。
- Evaluation 8: 本来のown-ID所有権・重複排除・fixed/tertile bin・run平均を呼び出して、保存済みFullパターンの感度を集計する。頻度検索は本来通り全期間、品質スコアはtest期間。Evaluation 9/10は独自照合でありH7/H3へ直接依存しないため無理に再採点しない。

`audit_manifest.json`はcommit・コード/入力hash・期間・定義・制約、`c1_stn_diff.md/csv`はSTN差、`h7_matching_diff.csv`はpattern/run/time-band別の出現・正解集合・P/R/F1・N/A、`h3_wakeup_diff.csv`は独立イベント指標と旧10/9カテゴリF1を記録する。`scores_by_run.csv`→`score_summary.csv`は既存のrun平均（sample SD）を維持する。`eval7_rank_comparison.csv`は既存tie-breakを使う。`saved_baseline_reproduction.csv`で旧再構築の保存済みF1一致を確認し、不一致を修正効果と断定しない。

`evaluation_impact_summary.md`と`final_report.md`にA–Fの結論、`preservation_check.json`に旧成果物の保持確認を保存する。今回の値は修正STN入力で再生成した最終性能ではない。再生成・再選定・下流再評価は別工程である。
