# 再生成前の確認（2026-10-30）

正式条件・run完全性・再選定順序は[正式protocol](regeneration_protocol_2026-10-30.md)で確定した。続けてオフライン入力準備・監査を完了した。生成用sourceは`17fab74`、最終release SHA-256は`f187a79c268fbdc446ec574d75b9bee8391c1b7a21c06bbaa35791255014d452`。以前の`a150785`凍結記録を生成用に流用しない。

結果の詳細は[最終報告](../../results/reviewer_pre_generation_20261030/final_report.md)、機械可読の判定は[verification_results.json](../../results/reviewer_pre_generation_20261030/verification_results.json)。今回確認した範囲に再生成を妨げる既知の実装不具合は残っていないが、実API通し確認と修正入力での新性能検証は未実施。

対象ブランチは`codex/fix-stn-boundaries`。LLM API・パターン生成・旧成果物の変更を行わず、[C1/H7/H3監査](reviewer_c1_h7_h3_audit.md)後の準備を確認する。利用者が編集中の修論TeXには触れない。

## Hestia入力監査

`scripts/audit_hestia_pre_generation.py`で保存済みprepared runを全件調べる。K/h・平滑化・代表状態表・train CSVを固定し、A=旧同時刻sort＋旧STN、B=旧sort＋修正STN、C=安定sort＋修正STNを分離する。Aが保存JSONを再現した場合だけBとの差をC1単独の効果として示す。B/Cは本番kernel/exporterと独立区間oracleが一致することをassertする。

既存`generated.json`と`prepared.json`のfile hash、および存在するLLM request fingerprintのprepared hashを照合する。fingerprintを実送信requestと呼ばない。正式K=10/h=2/平滑化5秒/5 runの準備とは別であり、旧K=15/h=0/平滑化0秒/3 runへ現在の設定を後付けしない。

```bash
.venv/bin/python scripts/audit_hestia_pre_generation.py \
  --source-commit <監査コードcommit> --stage audit
.venv/bin/python scripts/audit_hestia_pre_generation.py \
  --source-commit <監査コードcommit> --stage verify
```

既定の新しい保存先は`results/reviewer_pre_generation_20261030/`。全旧成果物・入力データの前後hashを比較し、network・子process・保存先外への書込みは監査hookで拒否する。別監査には新しい`--output-dir results/reviewer_pre_generation_<識別子>`を使う。

## 評価契約と生成記録

Arubaの正式方式は9カテゴリの集合F1と、別分母の主睡眠Wake-upイベント指標とする。旧10カテゴリはlegacy感度、新10カテゴリ統合F1は使用しない。[イベントの操作的定義](wakeup_event_definition.md)を変更せず、testスコアを用いた閾値調整は行わない。Hestiaの合成GT・独自指標はこのAruba定義へ置換しない。

新規生成では完成prompt/STN・モデル/有効設定・関連コードhash・attemptごとの応答/usage/失敗を保存する。旧requestが残っていなければ、過去の送信入力の完全一致は証明できない。現在の記録を旧結果へ後付けせず、新namespaceで新結果を作る。

## 正式条件のAPIなし準備

`scripts/prepare_hestia_offline.py`は正式planそのままの18条件/seed入力をモデルごとに新しい`output/<model>/9_hestia/full_regeneration_20261030/`へ生成・prepareする。baseline・extract・evaluateは呼ばない。本番prepare worker関数を同一process内で実行し、networkと任意の子processを禁止する。再現用のローカルPython `--version`だけ許可する。許可する新しいルートは開始前に存在しないことを確認し、旧ファイル保護の検査から除くルートを`formal_preparation.json`へ記録する。既存ファイルと重なる除外は拒否する。

同時進行の未完了変更を避けるため、コミット固定の作業ツリーを使う。Python環境とartifact置場は元workspaceへリンクし、ソースは固定したツリーからimportする。作業ツリーは今後のLLM生成時の`research-root`として保持し、生成が終わるまで削除しない。旧モデルのLLMパターン・旧評価結果は一切再利用/移行しない。

## 実施結果

- Hestiaの旧180 prepared run・720 STNを監査。旧JSONは全720件byte再現、C1単独で全720件に差、安定sortで656件に追加差。人工的出現はモデル別4,806→0、代表状態定義は不変。
- 正式Hestia入力はfull21日36件、共通testの3/7/14/28日学習144件を新規保存。全180件のprepared hash・現行research provenance一致、両モデル90組の入力一致。両実験の集計は混ぜない。
- Aruba全28条件×2モデルの56状態系列と修正STN・状態表snapshotを新namespaceへ保存。比較可能な旧状態CSV29件は全てbyte一致。
- 実行元は `/Users/wataru/.codex/worktrees/frozen-regeneration-20261030/master-research` に固定。最終releaseは `results/reviewer_pre_generation_20261030/final_source_release.json`。生成完了までworktreeを保持する。
- [事前検査記録](../../results/reviewer_pre_generation_20261030/regeneration_preflight.json)に208件の未送信contract・有効モデル設定・5 run実行予定を保存。過去の実送信request不足は未解消で、新contractを過去証拠にしない。
- モデルID送信前照合、通常評価CLIの独立Wake-up出力、正式5 run完全性・namespace・採点方針照合、artifactリンク経由の保護を実装・回帰確認。
- 親448 unittest・Hestia130 pytest成功。API/network 0、旧35,029ファイルhash一致。実APIの認証・応答、LLM再生成、再選定と下流採点は次工程。

最終入力記録は `formal_preparation_final.json`、`formal_preparation_duration.json`、`formal_preparation_aruba.json`。旧 `formal_preparation.json` は経緯保存のみ。入力準備時のcommitは異なるが、最終preflightでprepared research provenanceとreleaseの一致を確認した。
