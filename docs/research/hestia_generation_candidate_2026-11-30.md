# Hestia パターン生成候補の準備記録（2026-11-30）

実API呼び出し、正式パターン生成、採点、評価、K・h選定は行っていない。これはモデル承認待ちの候補であり、実行許可ではない。評価7のrelease・成果物・環境は変更していない。

## 凍結と入力

- 候補release: `24072584862bf5ce0b9e20180ca0c3871a78fb73b756153dbd531ee79103663e`
- manifest: `/Users/wataru/Desktop/master-research/artifacts/hestia_candidate_20261130_v2/freeze_manifest.json`
- 凍結ソース: `a12d446d0c91865a0f1e2873de8d1e3a8a3de630`、checkout: `/Users/wataru/.codex/worktrees/hestia-candidate-v2/master-research`
- H-1ソース: `5411191e7fa2e5a795a4ed1118c046abbab3a3e2`; 入力: `/Users/wataru/Desktop/master-research/output/hestia_h1_frozen_5411191_20261129`。元rawは変更していない。
- 入力準備先: `/Users/wataru/Desktop/master-research/output/hestia_candidate_20261130_v2/inputs`。6条件×3 seed×4学習期間=72条件。K=10、h=2、平滑化5秒。
- Python 3.12.2、pandas 3.0.0、numpy 2.4.2、networkx 3.6.1、scipy 1.17.0、boto3/botocore 1.43.98。完全な依存情報と各固定ファイルのハッシュはmanifestに記録。
- 全72条件についてrun.jsonの条件・seed・期間・K・h・平滑化、学習入力162,444イベントの日時範囲と4列形式、状態表の同一性、各4時間帯STNの存在を確認。生成入力には正解ラベル列を渡していない。内容・由来は既存の `verify_prepared` とrelease結合で照合する。

並行入力準備中に1条件のworkerが重複起動したため一方を停止した。該当 `compact_variable/seed_22/train_28d` を別一時ディレクトリでH-1から独立再作成し、前処理成果物11ファイルのSHA-256がすべて一致した。その後、全72条件を既存の準備CLIで再検証した。

## 契約と条件

結果先 `/Users/wataru/Desktop/master-research/results/hestia_candidate_20261130_v2` の `contract_preparation.json` に72条件×4帯×2モデルの576行、各5 runの合計2,880要求を記録。生成契約ファイルは144個で、行の重複は0。pending・要求送信記録・元応答・完了記録は0件。各run、state table、STN、構成および送信予定メッセージは契約に結びつけられる。

候補モデルは `us.openai.gpt-6.2-sol` と `us.anthropic.claude-fable-5`、各1,440要求。リージョン `us-east-2`、最大出力8,192、temperature未指定、SDK総試行1回・アプリケーション管理の初回を含む最大2試行。モデルIDの実利用可否、アカウント権限、リージョン対応、クォータ、実トークン数、入出力上限と料金は未確認。モデル構成の最終承認も未了。

## 入力サイズと試算

契約を実ファイルから再照合した結果、モデルごとの総入力概算16,785,275 token、最大13,112 token/要求、最大7,265文字・11,051 UTF-8 bytes。ローカル概算はシリアライズしたUTF-8 bytesの110%＋32であり、モデルtokenizerではなく上限適合の保証ではない。最大出力は11,796,480 token/モデル。通常出力は実測ではなく1,000 token/要求と仮定し、1,440,000 token/モデル。

Fableについては、ユーザー提供の2026-11-29時点の暫定Geo CRIS単価、入力11ドル・出力55ドル/100万tokenを条件とすると、通常出力1送信 $263.84、最大出力1送信 $833.44、通常出力2送信 $527.68、最大出力2送信 $1,666.89。2026-11-30実行時点の単価や実際の請求額は未確認。GPT-6.2の単価は確認できないため費用は未確定。旧GPT-5.6の単価を流用しない。各モデル別・住宅別・学習期間別の計算と式は `artifacts/hestia_candidate_20261130_v2/cost_estimate_provisional.json`、単価指定は同ディレクトリ `provisional_rates.json`。2送信の数値はシナリオであり実請求の上限保証ではない。

## 生成経路と再開

`scripts/run_hestia_generation.py --stage contracts` は検査・契約作成のみ。`--stage extract` は採点や選定を呼ばず、1モデルずつ保存する。ただし現在の候補protocolは `pending_model_and_formal_generation_authorization` であり、extractは明示的に拒否される。承認後に正式なprotocol・環境・release・そのreleaseに紐付く入力と契約を改めて準備・照合する必要がある。現在の候補venvには外部通信遮断も入っており、そのまま正式生成環境として用いない。生成用の承認・実行環境整備・再凍結を済ませた後に、該当release、入力、結果の各絶対パスを設定したうえで次の形を使用する。**以下は未実行の例であり、候補releaseには使用できない。**

```sh
BPM_GENERATION_RELEASE=/path/to/approved/freeze_manifest.json \
LLM_PROVIDER=bedrock BEDROCK_MODEL_ID=APPROVED_MODEL_ID AWS_REGION=us-east-2 \
BPM_ALLOW_EXTERNAL_API=1 /path/to/approved/python scripts/run_hestia_generation.py \
  --stage extract --allow-api --model-id APPROVED_MODEL_ID \
  --inputs /path/to/approved/inputs --results /path/to/approved/results
```

結果内の `generation_run_status_*.json` の `processing_complete` と `generation_complete`、各time bandのstatus、`*.pending`、要求・元応答・usage・停止理由を照合する。保存済み応答は自動再送せず、受信済み形式違反は確認後に独立した要求を継続、pending・契約/保存不整合・重大異常は停止する。中断時は同じrelease・モデル・保存先で再開し、pendingがあれば自動再送しない。入力準備をworker途中で中断した場合、部分ディレクトリは自動修復されないため保持し、原因と整合性を確認してから別の新規保存先で準備する。

## 試験と判定

通信遮断下の `tests/test_hestia_frozen_e2e.py` では、隔離checkout・venvから実workerを起動し、H-1実ログを前処理後、両候補モデルごとに20件のモック応答を通し、形式違反後の継続、保存、欠落したraw・metricsの正確な復旧と再送防止を確認した。追加の関連回帰と合わせ32件成功、警告4件（Python multiprocessing forkのDeprecationWarning）。初回のpytest実行は依存パス優先順の衝突で収集失敗したが、隔離venvの依存を優先して再実行し成功した。実APIは0回。

H-2のローカル実装・対象試験は完了。H-3は候補release・72条件・2,880未送信要求と費用計算まで完了し、正式release・環境・契約は未完成。現在の正式生成判定は **NO-GO**。モデル承認・ユーザーによる生成開始許可、正式releaseと契約の再作成・照合、実行環境の整備、AWS権限・クォータ・モデル上限・料金の確認が必要。
