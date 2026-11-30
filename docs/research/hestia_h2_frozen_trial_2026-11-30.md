# Hestia凍結worker試行（2026-11-30）

正式生成準備は未完了。試験release・試験応答は正式成果物ではない。外部API使用、採点、評価、K・h選定は行っていない。

親repo `a5858bc` から別worktree `/Users/wataru/.codex/worktrees/hestia-h2-isolation/master-research` を作り、既存 `.venv` のsite-packagesを新規venvにコピーし、editable `.pth` を除去した。通信遮断下で凍結CLIを使用し、試験release `7795d3466b4d66acbaac8d76f5cef42d409abd5b931f53e56e61160afcebc24f` を `/tmp/hestia_h2_test_release_20261130.json` に作成した。既存評価7 releaseは変更していない。

H-1の `full/runs/compact_base/seed_11` から `_materialize_run` で3日学習・7日testの試験window `/tmp/hestia_h2_test_window_20261130` を生成し、凍結worktreeの実 `research_worker.py prepare` を `BPM_GENERATION_RELEASE` 指定下で実行した。状態表、state seriesと4時間帯STNを生成し、`analysis/states.txt` と `analysis/networks/states.txt` が同一であることを確認した。生成されたwindowは新releaseへの正式なraw provenance接続を実装したものではない。

同workerのextract処理を `runpy` から実行し、`pattern_extractor.call_llm` のみを `[]` を返すモックに差し替えた。試験releaseの既存モデルID `us.openai.gpt-5.6-sol`・`us.anthropic.claude-fable-5` それぞれについて、4時間帯の契約・要求・応答・usage・checkpointを `/tmp/hestia_h2_mock/regeneration_20261030_v1/` に保存できた。同一処理を再度実行し、モックに送信が発生しないことを確認した。正常空配列のみの試行であり、GPT-6.2、形式違反、途中中断、異常系やHestiaの親CLIバッチの動作は未検証。

同成果物の一時コピーを用い、Morningのraw・metricsを削除してextractを再開した。両モデルとも保存済み応答から二つを復元し、モック送信を呼ばなかった。その後recordsを改変すると両モデルとも `ValueError` で停止した。これはrecords保存後の復旧についての局所検証であり、送信前・pending・形式失敗後の中断を網羅した統合テストではない。

別の一時出力では、最初の時間帯に不正JSON、残りに空配列を返すモックを使用した。旧Sol・Fableとも4時間帯の要求処理後に不完全として終了し、再開時にどの要求も再送しないことを確認した。検証対象はworker内部の共通extractorであり、異常を子プロセス越しに受け取るHestia親バッチの継続は未実装。

初回のextractは出力先に正式protocol名がなく `formal generation must use the new protocol namespace` で拒否された。試験用の新しい名前空間付き保存先へ変更して再実行した。API許可環境変数は設定していない。

残課題: H-1 rawの生成元を検証し、既存の正式release照合と矛盾しない新規window・prepared記録を作成する経路、形式違反後の親バッチ継続と重大異常の判別、永続的な統合テスト、72条件、モデル承認を反映した候補release・契約、費用・実行手順。形式違反を一般的な子プロセスエラーとしてのみ扱う現在のHestiaバッチは正式生成に使用できない。
