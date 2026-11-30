# Hestia凍結worker試行（2026-11-30）

正式生成準備は未完了。試験release・試験応答は正式成果物ではない。外部API使用、採点、評価、K・h選定は行っていない。

親repo `a5858bc` から別worktree `/Users/wataru/.codex/worktrees/hestia-h2-isolation/master-research` を作り、既存 `.venv` のsite-packagesを新規venvにコピーし、editable `.pth` を除去した。通信遮断下で凍結CLIを使用し、試験release `7795d3466b4d66acbaac8d76f5cef42d409abd5b931f53e56e61160afcebc24f` を `/tmp/hestia_h2_test_release_20261130.json` に作成した。既存評価7 releaseは変更していない。

H-1の `full/runs/compact_base/seed_11` から `_materialize_run` で3日学習・7日testの試験window `/tmp/hestia_h2_test_window_20261130` を生成し、凍結worktreeの実 `research_worker.py prepare` を `BPM_GENERATION_RELEASE` 指定下で実行した。状態表、state seriesと4時間帯STNを生成し、`analysis/states.txt` と `analysis/networks/states.txt` が同一であることを確認した。生成されたwindowは新releaseへの正式なraw provenance接続を実装したものではない。

同workerのextract処理を `runpy` から実行し、`pattern_extractor.call_llm` のみを `[]` を返すモックに差し替えた。試験releaseの既存モデルID `us.openai.gpt-5.6-sol`・`us.anthropic.claude-fable-5` それぞれについて、4時間帯の契約・要求・応答・usage・checkpointを `/tmp/hestia_h2_mock/regeneration_20261030_v1/` に保存できた。同一処理を再度実行し、モックに送信が発生しないことを確認した。正常空配列のみの試行であり、GPT-6.2、形式違反、途中中断、異常系やHestiaの親CLIバッチの動作は未検証。

同成果物の一時コピーを用い、Morningのraw・metricsを削除してextractを再開した。両モデルとも保存済み応答から二つを復元し、モック送信を呼ばなかった。その後recordsを改変すると両モデルとも `ValueError` で停止した。これはrecords保存後の復旧についての局所検証であり、送信前・pending・形式失敗後の中断を網羅した統合テストではない。

別の一時出力では、最初の時間帯に不正JSON、残りに空配列を返すモックを使用した。旧Sol・Fableとも4時間帯の要求処理後に不完全として終了し、再開時にどの要求も再送しないことを確認した。検証対象はworker内部の共通extractorであり、異常を子プロセス越しに受け取るHestia親バッチの継続は未実装。

初回のextractは出力先に正式protocol名がなく `formal generation must use the new protocol namespace` で拒否された。試験用の新しい名前空間付き保存先へ変更して再実行した。API許可環境変数は設定していない。

試行時点の残課題は、H-1 rawの新規window・prepared記録への接続、親バッチの失敗判別、永続的な統合テスト、72条件、候補release・契約、費用・実行手順だった。後続の対応状況は以下に記す。

その後、親バッチには、workerの専用終了コードを受けたときにrelease・状態表・実入力から再構築した要求・各応答・pendingを照合してから独立runを継続する処理を追加した。共通の `confirmed_failure` と `prepare_call` を使用し、不完全な実験は非ゼロ終了する。人工データによる回帰テストは追加済みだが、正式凍結版での親バッチ全体のモック通し検証は未実施。

`experiments.h1_source.materialize_h1_window` は、active releaseに固定されたH-1生成元記録・raw marker・内容を検証し、新しい期間窓のみにreleaseと元rawのハッシュを記録する。旧rawの記録は変更しない。人工データの正常・改変・上書き拒否を検証した。候補protocolへの固定、正式prepare CLIおよび後続検証への接続、72条件の生成は未完了である。

`scripts/prepare_hestia_h1_windows.py` は、H-1に紐付いたreleaseを前提に既存workerで72条件の期間窓を順に準備し、同一release・入力の再開時には各成果物を再照合する。API許可が設定されている環境では起動を拒否する。72条件の制御・再開は人工データで確認したが、正式入力72条件の準備や後続の契約作成はまだ行っていない。

さらに、コミット `c074179` を含む別worktreeで試験用protocolとrelease `69946cd622e1dd703a147ba07689973c30c9065c10f73f422bfe7e6beb77843b` を作成した。H-1のcompact_base・seed 11から3日窓を新releaseに紐付け、正式モードの親処理から実workerを実行して前処理した。GPT-6.2 SolとFableそれぞれで、最初のモック応答を不正JSON、残りを空配列とし、5 run×4時間帯の20要求が処理された後に不完全終了することを確認した。成功runのraw・metricsを削除して再開した場合、完了記録内のmetrics原本と保存済み応答から元のバイト列を復旧し、いずれのモデルでもモック送信数は20のままだった。試験環境の `sitecustomize.py` は外部通信を拒否し、LLM呼び出しのみをモックした。試験用releaseは正式releaseではない。

候補protocol `configs/hestia_candidate_20261130_v1.json` は両候補モデルとH-1生成元ハッシュを含むが承認待ちである。契約作成・生成専用の `scripts/run_hestia_generation.py` を追加し、72条件の検証・144契約・2,880要求の集計と再実行を人工データで確認した。候補releaseではextractを拒否する。実データ72条件と最新版の凍結版での契約生成・正式CLIの統合確認は未完了である。

再実行可能な統合テスト `tests/test_hestia_frozen_e2e.py` は、ローカルH-1 rawがある場合、独立checkout・venv・試験releaseを作り、実前処理worker、両候補モデルのモック、形式違反後の継続、完了済みraw・metricsの正確な復旧と再送防止を一時ディレクトリで検証する。通信は試験venvで遮断し、試験用成果物を正式成果物に使用しない。

`scripts/estimate_hestia_generation_cost.py` は全144契約を実ファイルから照合し、各要求の文字数・バイト数・ローカルトークン概算を再計算したうえで、モデル・期間・住宅条件別の出力と費用シナリオを計算する。単価JSONは手動で指定し、省略時は料金未確定となる。通常出力は既定で1,000 token/要求という仮定であり、変更可能。任意の入力規模境界と高低単価が指定された場合は、要求ごとのローカル概算で区分する。実トークン数・料金区分・AWS請求額は保証しない。
