# 評価7生成のローカル準備

**更新** 生成チェックポイント復旧の修正に伴い、本書のreleaseと実行コマンドは使用しない。修正後のrelease、再検証、実行・監視手順は[最終確認](evaluation7_generation_preflight_2026-11-29.md)を参照する。

2026-11-29時点。正式生成、採点、K/h選定、外部API接続は実施していない。実験の生成許可前に本書のコマンドを実行しない。

## 凍結と入力

- ソースcommit `2d861042d054eeb3e6e5b113df8719c7c00cb2ee`。生成専用バッチは `ea2a549`、入力・契約準備は `2d86104`。
- release SHA-256 `eb4f666a6b29965e7e0cec2b0d65962ce1680df4e9fef7b4dc6527281180f8de`。manifestは `artifacts/evaluation7_generation_20261129/freeze_manifest.json`。
- 新workspaceは `artifacts/evaluation7_generation_20261129/regeneration_20261030_v1/`。元データから28条件の状態表、状態系列、STNを作成し、それぞれ `input_preparation_14.json` でreleaseと入力ハッシュに結び付けた。
- `results/` に28件の生成契約、`generation_plan.json` に条件×run×時間帯の560要求と送信予定メッセージのハッシュ、サイズ、未送信状態を記録。`verification_summary.json` に照合結果を保存。旧結果・旧生成契約は使用していない。
- 28条件、5 run、4時間帯の560要求について重複・欠落なし。各状態表・STN・系列、release、契約hash、実際のprompt builderの出力、要求hashを照合し、応答・pending・生成結果が存在しないことを確認した。
- モデルは `us.openai.gpt-5.6-sol`、`us-east-2`、temperature未指定、最大出力8192。SDK内部の再送を禁止し、初回を含め送信試行は最大2回。形式違反の保存済み応答は自動再送しない。

## 生成専用の実行手順

正式なパターン生成の開始指示と、下記の未確認事項の確認を前提とする。次は将来用のコマンドであり、今回実行していない。

```bash
BPM_GENERATION_RELEASE="$PWD/artifacts/evaluation7_generation_20261129/freeze_manifest.json" \
LLM_PROVIDER=bedrock BEDROCK_MODEL_ID=us.openai.gpt-5.6-sol AWS_REGION=us-east-2 \
BPM_ALLOW_EXTERNAL_API=1 \
.venv/bin/python scripts/run_evaluation7_generation_batch.py \
  --inputs-root "$PWD/artifacts/evaluation7_generation_20261129/regeneration_20261030_v1/inputs" \
  --results-root "$PWD/artifacts/evaluation7_generation_20261129/regeneration_20261030_v1/results" \
  --batch-status "$PWD/artifacts/evaluation7_generation_20261129/batch_status.json"
```

このバッチは28条件の生成のみを実行し、採点・選定・評価集計や下流生成を呼ばない。各条件内では保存済み成功・形式失敗を再送しない。形式失敗による終端例外を受けた場合、release、契約、要求、各runと時間帯、保存済み応答、pending不在を検証して次の独立条件へ進む。ガードレール、送信状態不明、契約・保存・送信管理の異常、原因不明の例外では停止する。通常のダッシュボードbatchは従来の停止挙動のまま。

中断後は同じコマンドで再開し、契約と保存済み応答を検証する。pendingが残る場合は自動再送せず停止してAWS側とローカル記録を調査する。`batch_status.json` の `processing_complete` と `generation_complete` は別の状態。各条件の `generation_failures.json`、`generation_status.json`、`requests/` の要求・応答・usage・試行番号・停止理由を確認する。形式失敗を含む結果は正式完了にも正式選定にも使用できない。

## 入力・費用の概算

実際の560要求からの概算入力合計は **19,754,345 tokens**。以前の同じ概算値と一致。最大はK=40、h=3、Daytimeでprompt本文60,096文字・68,876 UTF-8 bytes、messages JSON 79,231 bytes、概算87,187 tokens。最大出力8192を足すと概算95,379 tokens。実token数は未測定であり、ユーザー提供のSol公開context上限1,050,000 tokensとの比較は概算である。[公開モデルカード](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-56-sol.html)

旧Solの同じ14日経路の保存済みusage 560件に記録されたresponse tokens合計は1,657,726、平均約2,960。今回の出力を保証しない参考値である。最大出力設定の合計は4,587,520 tokens。Sol Geo CRISのユーザー提供単価は入力272K以下で入力4.40・出力22.00ドル、272K超で入力8.80・出力33.00ドル／100万tokens。概算上560要求すべてが272K以下だが、実token数に基づく料金区分は未確認。割引は2026-11-30までとの提供情報があり、実行日には再確認が必要。[料金情報](https://aws.amazon.com/bedrock/pricing/)

| シナリオ | 概算上すべて低単価 | すべて高単価とした参考値 |
|---|---:|---:|
| 旧usage相当の出力・1送信 | $123.39 | $228.54 |
| 最大出力・1送信 | $187.84 | $325.23 |
| 旧usage相当の出力・最大2送信 | $246.78 | $457.09 |
| 最大出力・最大2送信 | $375.69 | $650.45 |

単価を変更するときは要求ごとに `入力概算tokens×入力単価/10^6 + 仮定出力tokens×出力単価/10^6` を計算して足す。2送信欄は2回とも同じ量が課金される単純な想定であり、送信状態不明時は自動再送しない。実トークン数と課金額の上限は保証しない。

## 検証と残る確認

外部通信をsocket接続・DNS遮断で禁止し、生成専用バッチ、保存済み失敗の照合、古いstatusの拒否、重大異常での停止、既存の再送防止と送信上限、境界と契約の生成関連テスト73件が成功した。実データの28条件は別途上記の通り再生成・検証した。

正式生成前に、実token数、Converseテキスト要求サイズ上限、AWSアカウントのモデル利用権限・クォータ、実行日の料金を確認する必要がある。API禁止下ではこれらを実接続で確認できない。Step 4-BのFable、下流Full・Strict、154日、SwitchBot、汎用batch、Hestiaは対象外。正式な評価7選定と下流への引き継ぎは別途の許可と検証が必要。
