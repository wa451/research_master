# Hestia 正式生成バックエンド引き継ぎ（2026-11-30）

生成は未開始。外部API呼び出しは0回。モデル構成の承認は生成開始やAPI使用の許可を意味しない。

- 凍結ソース `cb34db8b1f6ac938ed4f0354508adb167cbc235c`、worktree `/Users/wataru/.codex/worktrees/hestia-opus-formal/master-research`。
- release `4823662e4707e12bb82f7e9969f4518236490ff472024508395f9c4b30824138`、manifest `/Users/wataru/Desktop/master-research/artifacts/hestia_opus_20261130/freeze_manifest.json`。
- H-1 rawログ `output/hestia_h1_frozen_5411191_20261129` から別保存先へ再前処理。入力 `/Users/wataru/Desktop/master-research/output/hestia_opus_20261130/inputs` の72条件について、旧候補の代表状態表・状態系列・4時間帯STNと各ファイルのSHA-256がすべて一致。入力162,444イベントは学習期間内で、正解ラベル列を含まない。
- 契約と保存先 `/Users/wataru/Desktop/master-research/results/hestia_opus_20261130`。144契約、各モデル1,440要求・計2,880要求。576のモデル・条件・帯の組合せに重複なし。要求、応答、pending、試行、run statusはいずれも0件。
- GPT-6.2 Sol `us.openai.gpt-6.2-sol`、Claude Opus 5.5 `us.anthropic.claude-opus-5-5`、`us-east-2`、maxTokens 8192、temperature未指定。Opusのadaptive thinkingとeffortはサービス既定のまま。実際のモデルの利用可否・リージョン対応・上限・課金は未確認。
- Python 3.12.2、boto3/botocore 1.43.98等、依存バージョンはmanifest参照。親とworkerは正式worktreeの `.venv/bin/python` を使用。`sitecustomize.py` は明示的許可設定がない時にネットワークを遮断する。manifestの検査はパッケージのバージョンを確認するが、venv内の全ファイルや `sitecustomize.py` 自体をハッシュ固定しないため、正式開始前にも環境の完全性確認が必要。

## 生成コマンド（未実行、明示許可後のみ）

同一resultsに対する排他lockを取得し、指定モデルの72条件を順次処理する。両モデルは同じ保存先を使用して順に起動する。現行runnerには並列数設定はなく、一括並列実行は未対応。同じresultsに対する同時起動はlockで拒否される。

```sh
cd /Users/wataru/.codex/worktrees/hestia-opus-formal/master-research
BPM_GENERATION_RELEASE=/Users/wataru/Desktop/master-research/artifacts/hestia_opus_20261130/freeze_manifest.json \
BPM_ALLOW_EXTERNAL_API=1 LLM_PROVIDER=bedrock AWS_REGION=us-east-2 \
BEDROCK_MODEL_ID=us.openai.gpt-6.2-sol PYTHONPATH="$PWD:$PWD/Hestia/src" \
.venv/bin/python scripts/run_hestia_generation.py --stage extract --allow-api \
  --model-id us.openai.gpt-6.2-sol \
  --inputs /Users/wataru/Desktop/master-research/output/hestia_opus_20261130/inputs \
  --results /Users/wataru/Desktop/master-research/results/hestia_opus_20261130
```

Opusでは `BEDROCK_MODEL_ID` と `--model-id` を両方 `us.anthropic.claude-opus-5-5` に変更する。runnerは契約・release・入力を照合し、生成と保存のみを行い、採点やK・h選定を呼ばない。既存のBedrock送信管理はSDK総試行1回、アプリ管理は初回を含む最大2回、pending保存と不明状態の停止を維持する。

## Webアプリへの接続

Web側で実験ロジックを複製せず、上記runnerを子プロセスとして起動する。保存先を変更せず、各 `generation_run_status_*.json` の `processing_complete` と `generation_complete` および `time_bands` を区別して表示する。`*_response.json` に元応答・usage・停止理由、要求記録に試行があり、`*.pending` は送信状態不明として停止する。処理済み失敗と正常な空結果を混同しない。ファイルの一時更新中の読み取りエラーは再確認する。

中断時はプロセスを停止し、pendingと保存エラーを確認する。同じrelease・モデル・入出力先で再開すれば保存済みの応答は自動再送されない。pendingや不整合は無条件に削除・再送しない。runner終了コードや過去のstatusだけで成功・継続を判断しない。Web側が明示的な開始許可を受けるまでは `BPM_ALLOW_EXTERNAL_API` を設定しない。

## 検証と残件

別checkout・通信遮断下で、実H-1データから実workerの前処理を行い、両モデルに対するモック応答、形式違反後の独立run継続、raw・metrics復旧、再送防止を確認した。OpusのreasoningContentと最終テキストの分離は別の送信層モック試験で確認した。正式releaseの全72条件・実契約に対する `--stage extract` バッチ全体のモック統合検証は未実施。H-1専用venvが正式worktreeにないため、同worktreeでH-1隔離テスト5件が起動失敗した（以前の別環境では成功）。正式環境のvenv全体の改変検出、モデルのAWS側利用条件、実トークン・料金も未検証。したがって正式生成の判定はNO-GOであり、これらを解決・確認したうえでユーザーの明示的な開始許可を待つ。
