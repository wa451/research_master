# 評価7生成の最終確認

2026-11-29の確認。形式違反後の既存継続方針とAPI既定無効化を維持した。外部APIへの実際の呼び出しは0回。生成開始の明示指示前には実行しない。

## 修正とrelease

生成後、checkpointのrecords保存直後に中断するとraw・metricsが未保存でも再開時に成功扱いになり得た。人工データで再現し、保存済み正式応答と要求を照合し、一致するrecordsから欠落ファイルを復元するように修正した。元応答がない場合や既存ファイルが応答と矛盾する場合は再送せず停止する。関連74テストが外部通信遮断下で成功した。

- 修正commit `8ba0ebe4c639517bc5435f673acd8623eeb8c708`。以前のreleaseはソースの不一致を検知して停止するため使用しない。
- 新release `7fe18bcab143109678da24de6e9c92603f3cd272d89f13621fd21e6f6ddf40b4`。manifestは `artifacts/evaluation7_generation_checkpointfix_20261129/freeze_manifest.json`。
- 元データから前回独立再生成した未送信の入力は、旧入力検証記録・入力ファイル・元データのハッシュを再検証して新しい保存先へ引き継いだ。各新入力記録に元の検証記録hashと旧release hashを保持。LLM応答や旧生成契約は流用せず、新releaseで契約を再作成した。
- 28条件×5 run×4時間帯の560要求について重複・欠落なし、Solのみ、全件未送信、pending・応答・生成結果なし。新release、契約、入力hash、実際のprompt builderと要求hashを再照合。前回の送信予定メッセージと全件一致し、入力token概算合計19,754,345も変化なし。

生成専用バッチ `scripts/run_evaluation7_generation_batch.py` は元作業ツリーから起動し、同じ作業ツリーの `src/behavior_pattern_mining/llm/` を同一Pythonプロセス内でimportする。生成用の子CLI・子プロセスは起動しない。バッチの導入commit `ea2a549` は凍結ソースcommitの祖先で、バッチファイルの内容は凍結commitと一致する。`.venv/bin/python` は `/Users/wataru/miniconda3/bin/python3.12` へのリンクで、依存は `.venv` のboto3/botocore 1.43.98等。release検査はソース・prompt・設定と依存バージョンを照合し、通常の作業ツリー変更を検出して停止する。物理的に書き込み禁止のコピーではないため、生成中はコード・prompt・設定・依存環境を変更しない。依存パッケージ内容の同一バージョン内変更や同時変更の完全な排除はこの方式の保証外。

## 正式生成コマンド

次のコマンドは、開始の明示指示後にのみ使用する。今回は実行していない。560要求の生成と保存だけを行い、採点・選定・集計・下流生成を実行しない。

```bash
BPM_GENERATION_RELEASE="$PWD/artifacts/evaluation7_generation_checkpointfix_20261129/freeze_manifest.json" \
LLM_PROVIDER=bedrock BEDROCK_MODEL_ID=us.openai.gpt-5.6-sol AWS_REGION=us-east-2 \
BPM_ALLOW_EXTERNAL_API=1 \
.venv/bin/python scripts/run_evaluation7_generation_batch.py \
  --inputs-root "$PWD/artifacts/evaluation7_generation_checkpointfix_20261129/regeneration_20261030_v1/inputs" \
  --results-root "$PWD/artifacts/evaluation7_generation_checkpointfix_20261129/regeneration_20261030_v1/results" \
  --batch-status "$PWD/artifacts/evaluation7_generation_checkpointfix_20261129/batch_status.json"
```

中断は実行端末のCtrl+Cで可能だが、送信中ならAWS側の処理は中断できたと保証できず、pendingが残り得る。pendingのある要求は自動再送せず状態を調査する。同じコマンドで再開すると、保存済みの正常応答と形式失敗を検証し再送を避ける。全体の `processing_complete` と `generation_complete` は `batch_status.json` に分けて保存する。ガードレールや未知配送状態、契約・保存・試行管理の異常は停止する。

## ローカルの進捗確認

次は通信しない読み取り専用の確認例。リポジトリのルートから `.venv/bin/python` で実行する。`success` には正常な空配列も含み、`empty` はその内数。`pending` は他の値と重複し得る。`recorded_attempts` はローカルの要求記録数で、未送信で停止した記録も含み得る。実HTTP送信回数や課金回数とは異なる。usageの欠損、保留中要求、未知状態、利用日・キャッシュ等による料金差は費用へ含まれない。費用は暫定のSol Geo CRIS料金に基づく参考額で、実課金額ではない。最初の保存済みusageがあればその入力token数を該当計画のローカル概算と並べる。生成中の読み取りはファイル更新と競合し得るため、一時的な読み取りエラーは再確認する。

```python
from collections import Counter
from pathlib import Path
import json

base = Path('artifacts/evaluation7_generation_checkpointfix_20261129/regeneration_20261030_v1')
plan = json.loads((base / 'generation_plan.json').read_text(encoding='utf-8'))
counts = Counter()
input_tokens = output_tokens = 0
estimated_usd = 0.0
first = None
for cell in plan['cells']:
    directory = base / 'results' / f"aruba_individual_{cell['K']}_{cell['h']}_14days" / 'requests'
    group = f"run{cell['run']}_state_transition_{cell['time_band']}"
    pending = directory / f'{group}.pending'
    attempts = [p for p in directory.glob(f'{group}_attempt*.json') if not p.name.endswith('_response.json')]
    responses = sorted(directory.glob(f'{group}_attempt*_response.json'))
    counts['recorded_attempts'] += len(attempts)
    counts['pending'] += pending.exists()
    if not attempts and not responses and not pending.exists():
        counts['unstarted'] += 1
    terminal = []
    for path in responses:
        try:
            row = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            counts['unreadable_response_files'] += 1
            continue
        if row.get('status') != 'response_received':
            continue
        terminal.append(row)
        usage = row.get('usage') or {}
        a, b = usage.get('prompt_tokens'), usage.get('response_tokens')
        if isinstance(a, int) and isinstance(b, int):
            input_tokens += a
            output_tokens += b
            estimated_usd += (a * (4.4 if a <= 272000 else 8.8) + b * (22 if a <= 272000 else 33)) / 1_000_000
            item = (path.stat().st_mtime_ns, cell, a, b)
            if first is None or item[0] < first[0]:
                first = item
        else:
            counts['missing_usage_responses'] += 1
    if len(terminal) > 1:
        counts['multiple_received'] += 1
    elif terminal:
        status = terminal[0].get('format_processing', {}).get('status')
        if status == 'accepted':
            counts['success'] += 1
            try:
                counts['empty'] += json.loads(terminal[0]['processed_response']) == []
            except (KeyError, ValueError, TypeError):
                counts['unreadable_accepted'] += 1
        elif status == 'rejected':
            counts['rejected'] += 1
        else:
            counts['unclassified_received'] += 1
keys = ('unstarted', 'success', 'empty', 'rejected', 'pending', 'recorded_attempts',
        'missing_usage_responses', 'unreadable_response_files', 'unreadable_accepted',
        'multiple_received', 'unclassified_received')
print('planned', len(plan['cells']), {key: counts[key] for key in keys})
print('recorded_usage_input', input_tokens, 'output', output_tokens, 'estimated_usd', round(estimated_usd, 4))
if first is not None:
    cell, actual_input = first[1], first[2]
    print('first_response', {k: cell[k] for k in ('K', 'h', 'run', 'time_band')},
          'local_estimate', cell['estimated_input_tokens'], 'actual_input', actual_input)
```

モデル利用権限はAWSの対象アカウント・us-east-2のBedrockモデルカタログ／モデルアクセス画面、クォータはService QuotasのAmazon Bedrockで該当モデル・推論プロファイルのトークン／リクエスト上限を確認する。料金と実績はBedrock料金表およびBilling／Cost Explorerで確認する。画面名や表示の有無はアカウントによって異なり、請求実績には遅延がある。実行日時点の料金、Converse要求サイズ上限、モデル固有の正確なtoken数、AWS側の実推論回数と課金額は未確認。
