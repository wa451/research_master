# 現在のチェックポイント

更新日: 2026-11-29。対象は評価Webアプリのモデル選択と前処理の再利用。

- 正式生成の明示指示まではBedrock・Gemini・CountTokens・接続確認を含む外部APIを使用しない。旧LLM応答は新しい正式実験の成果物にしない。Hestiaは保留。
- GPT-6.2 Sol `us.openai.gpt-6.2-sol`、Claude Opus 5.5 `us.anthropic.claude-opus-5-5` はユーザー提供ID。実API・権限・料金・推論設定の対応は未確認。
- 旧モデル向けrelease `7fe18bcab143109678da24de6e9c92603f3cd272d89f13621fd21e6f6ddf40b4` と560件の未送信計画は `artifacts/evaluation7_generation_checkpointfix_20261129/` に保存。モデルとソースを変更した現在の作業ツリーでは凍結照合に失敗する。上書きせず、新モデル用のprotocol・release・契約が必要。
- Webの検証付き再利用は [preparation_cache.py](../app/preparation_cache.py) と [操作手順](../docs/operations/dashboard.md)。状態表・STNおよびstate-series-onlyに限定し、入力・条件・コード・環境・出力を照合する。検証記録がない旧出力は自動採用・上書きしない。LLM成果物と評価結果はこのキャッシュで共有しない。
- 画面動作・dry-run・再利用異常系は [test_dashboard_preparation_cache.py](../tests/test_dashboard_preparation_cache.py)、[test_dashboard_model_selection.py](../tests/test_dashboard_model_selection.py)、[test_dashboard_background_batches.py](../tests/test_dashboard_background_batches.py) を参照。モデル利用権限や実推論の成否は確認していない。
- 旧 `picture/` と修正後の14日準備入力は、28条件すべてで状態表・全4帯STNの組が完全一致しなかった。存在だけを根拠に正式入力として再利用しない。
