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

## 実施結果

監査コードのcommitは各stageの`stage_metadata_*.json`と`audit_manifest.json`に保存した。C1・H7・H3の独立commitはそれぞれ`568130f`、`e034a8b`、`c26e3ff`。後続commitで監査のID分離・N/A表示・入力期間・証跡を補強した。mainへ未マージ。

A. C1は既存kernelを再実装せず検証、H7は正当なcarry-in一致を補修、H3は主睡眠終了イベント化と9カテゴリを実装した。新10カテゴリ統合は未決でN/A。H5のrun/pooled分母、H6の旧評価4の位置付けなど範囲外の研究判断を解消したとは扱わない。

B. C1はArubaの14日28条件と154日1条件、各4時間帯の116個の共有STNを検証（モデル別ではSol116/Fable8=124レコード）。旧kernelは保存JSONを全件byte一致で再現した。本番修正kernelと独立oracleが一致し、全116 STNの値が変わった。人工遷移は500出現→0、正式10/2/14日では13→0。代表状態・センサ定義の変更は0。2回の実行の共通集計値と修正JSON SHA-256も全件一致した。当時の送信requestはFull/Strict/LLM-onlyの対象namespace内に存在せず、実入力一致の判定は全件INDETERMINATE、再利用証明0。修正入力での正式性能には該当提案法パターンの再生成が必要。

C. 保存済み180 runに3条件を適用し、540 run集計・8697 pattern/run/time-band行を保存した。761レコード（条件・手法・期間ごとのsequence×bandでは366単位）で出現が変わり、carry-in出現10939件を追加、旧出現の除去は0。これらはrun重複を含む件数。実データで除去0だったことを境界/gap検査が不要な根拠にしない。exact/skip-otherの不正区間・gap・日/帯横断は回帰fixtureで拒否する。旧照合+旧GTの36集計F1は保存値と全件1e-12以内で一致した。Evaluation 8はnativeのfixed/tertileを使い108集計行を保存。154日単独scopeの品質は今回再採点していない。

D. 元データのSleeping400区間から終了時刻398個を一意化した。旧30分proxyは493区間、新Wake-upは218 confirmed・2 unknown。再入眠/睡眠重複の内部端点169件、非主睡眠9件を棄却した。169件を独立に注釈された夜間覚醒件数とは呼ばない。validationは138 confirmed/1 unknown、testは65 confirmed/2 unknown。イベントと区間の単位は異なる。

以下は既存パターンによる5 run平均の感度分析であり、修正STN入力で生成した最終性能ではない。旧10→H7修正のみ→新9を分離し、Wake-upイベントF1は別の分母の独立診断として併記する。

| 評価 | モデル | 手法 | 旧10 F1 | H7修正・旧10 F1 | 新9 F1 | 独立Wake-up event F1 |
|---|---|---|---|---|---|---|
| 6 Full | gpt-5.6-sol | proposed | 0.783960 | 0.783960 | 0.812422 | 0.027586 |
| 6 Full | gpt-5.6-sol | llm_only | 0.644517 | 0.644517 | 0.683480 | 0.000000 |
| 6 Full | claude-fable-5 | proposed | 0.770455 | 0.770455 | 0.770120 | 0.091726 |
| 6 Full | claude-fable-5 | llm_only | 0.601667 | 0.601667 | 0.624091 | 0.000000 |
| 6 Strict | gpt-5.6-sol | proposed | 0.863881 | 0.863881 | 0.885425 | 0.082193 |
| 6 Strict | gpt-5.6-sol | llm_only | 0.662406 | 0.662406 | 0.718162 | 0.116325 |
| 6 Strict | claude-fable-5 | proposed | 0.759206 | 0.764688 | 0.779535 | 0.134969 |
| 6 Strict | claude-fable-5 | llm_only | 0.585992 | 0.585992 | 0.611475 | 0.149803 |

Evaluation 7のbestは全3条件ともK=10/h=2/14日。validation F1は旧10=0.783077、H7修正旧10=0.783077、新9=0.827806。旧順位に対しH7のみで9条件、新9で16条件の順位が変わった。新条件を下流へ反映していない。Fableの全探索は保存されておらずモデル別の順位比較は判定不能。

E. 評価6提案法とSol評価7は修正入力で再生成し、その後再選定・再採点する。LLM-onlyはH7/H3だけなら再採点でよいが、過去の写像と入力証跡の問題は別途確認が必要。評価8は新しい評価6detailsで再集計。評価9のC1入力差は未監査で判定不能、H7/H3は独自matcher/GTのため直接変更不要。評価10は独自日/帯STNであり、K/h固定中は変更不要。生成・API呼出しは今回実行していない。

F. 親全423 unittest、Hestia全130 pytest成功。新しい回帰は`tests/test_wakeup_events.py`、`tests/test_temporal_integrity.py`、`tests/test_reviewer_c1_audit.py`、`tests/test_reviewer_c1_h7_h3_audit.py`。CLIのsafe help・構文・監査CSVのヘッダ/summary key・ガイダンス参照を確認。ダッシュボードの旧30分欄を無効化し、6 Full/Strict・7のcommandにnineを明示、関連44テストも成功。ライブStreamlit画面の操作テストは未実施。旧状態系列・データ・結果34879ファイル（約23.3GB）の前後SHA-256一致、変更0件。全監査stageでAPI calls/network/process attempts=0、保護先への書込み拒否発生0。元注釈の非正長Sleeping1件は既存parserが警告・除外する制約を残し、rawは変更していない。テスト成功は実データや全ての未知のバグの不在の証明ではない。

修正ファイルの主な経路は、C1監査の`scripts/audit_support/reviewer_c1.py`、H7の`data/temporal.py`と`evaluation/adl.py`、H3の`evaluation/wakeup.py`と`evaluation/adl_set_policy.py`、Evaluation 6 Full/Strict・7のCLI、共通parserを使う評価4/5/8のhelp・metadata、ダッシュボードの設定とcommand builderである。評価ロジックのパスはすべて`src/behavior_pattern_mining/`配下。旧30分ルールは明示legacyのみ。研究定義と旧成果物の制約は[known issues](known_issues.md)へ残す。
