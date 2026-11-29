# 正式生成に向けた事前整理

本書はStep 3未完了時点の暫定整理であり、凍結済みreleaseや実行許可を示さない。外部APIは使用していない。Hestiaは保留。採点・選定・性能比較は行わない。

## 停止事項

- 受信済みの形式違反後は単一生成CLI内の独立要求を継続するが、既存の複数CLIのバッチは非ゼロ終了後に止まる。依存関係を持つ採点等へ進まず、別CLIの独立した生成要求を継続する経路は未完成。
- Step 3変更はステージ済みだが、`git commit` は `.git/index.lock` の作成に対する `Operation not permitted` で失敗した。コミットIDとクリーンな生成コードが必要なため、正式releaseを作成していない。既存の無関係なステージ済み変更は維持した。
- モデルごとの実際のcontext上限、入力tokenizer、Converse要求サイズ、料金、inference profileの実在と地域対応は未確認。

## 生成対象と要求数

正式protocolはAruba individual、平滑化5秒、5 run×4時間帯、2モデル、出力上限8192、温度未指定。要求数はパターン数ではない。評価7のKは10, 15, 20, 25, 30, 35, 40、hは0〜3。SwitchBotは既存文書でSolの5 run、train 70%と記載される。選定後の正式manifestが必要であり旧K/hを使用しない。

| 段階 | 対象 | モデル | K/h | 必要な要求 |
|---|---|---|---|---:|
| 5-A | Aruba 14日・提案手法、評価7探索 | Sol | 28条件 | 560 |
| 5-B | Aruba 14日Full・提案手法 | Sol | 選定条件 | 0〜20追加。5-Aの正式契約と成果物が一致すれば20を再利用 |
| 5-B | Aruba 14日Full・提案手法 | Fable | 選定条件 | 20 |
| 5-B | Aruba 14日Full・LLM-only | 各モデル | 選定条件 | 各20 |
| 5-B | Aruba 14日Strict・提案手法／LLM-only | 各モデル・各手法 | 選定条件 | 各20、計80 |
| 5-B | Aruba 154日・提案手法 | 各モデル | 選定条件 | 各20 |
| 5-B | SwitchBot・提案手法 | Sol | 選定条件 | 20 |

SolのFull提案手法を安全に再利用できる場合、5-Bは200、両段階合計760要求、最大送信試行1520回。Solは660、Fableは100要求。再利用を確実にする検証は今後必要。再利用できない場合は20要求追加で、780要求・最大1560回。SwitchBotをFableでも行う正式指定は確認できておらず、この数には含めない。独立run、異なるモデル、方法、入力期間やpromptは共通化しない。

## サイズと費用

実データ28条件×4時間帯の既存オフライン計測では、評価7のSol提案手法のローカル入力token概算は5 run合計19,754,345。Full LLM-onlyのDaytimeは短縮後の最大260,808 UTF-8 bytes、概算309,213 tokens。Strict LLM-only同帯は257,339 bytes、概算305,307 tokens。各時間帯と各経路の詳細は [Step 3計測](generation_continuation_compact_2026-11-28.md)。下流の正式K/h、154日とSwitchBotの送信予定メッセージは未確定。

概算はBedrock messagesのJSONをUTF-8化したbytes×1.1を切り上げ、32を足す方法で、実token数の上限を保証しない。出力想定値は未確定。5-Aの最大出力設定合計は560×8192=4,587,520 tokens。料金を入力単価 `I`、出力単価 `O`（各100万tokensあたり）とすると、5-Aの単発送信・最大出力の計算式は `19,754,345/1,000,000×I + 4,587,520/1,000,000×O`。最大2送信の保守的な単純上限はこの式の2倍だが、token概算が保証値でなくAWS側の課金を保証しない。料金情報が確認できないため金額は未確定。

設定モデルIDは `us.openai.gpt-5.6-sol` と `us.anthropic.claude-fable-5`、リージョン `us-east-2`。前者・後者の公開資料でモデルIDとprofile IDの対応、同リージョンの入出力料金、入力・出力の各上限と合計context、Converse要求body上限を確認する必要がある。公開情報取得やCountTokensは今回実施していない。

## ローカル環境と入力の確認値

現時点のPythonは3.12.2、boto3/botocore 1.43.98、pandas 3.0.0、numpy 2.4.2、PyYAML 6.0.3。これは観測値であり、新releaseの環境固定記録ではない。

| ファイル | SHA-256 |
|---|---|
| `new_labeled_data/aruba.txt` | `32518ee833381ac9ba56b24695852bf5f547dc3ab08b19e1a480478b8f8903c4` |
| `configs/aruba_sensor_map_individual.json` | `3df0a0843dc3bd4f107464e649660ebbc2c550ccf8468849d23253eb33ba07da` |
| `configs/regeneration_protocol_20261030.json` | `35a19feb5784984fb75ff95a72ce57bd28e90aa17b72f2e452d0c5d304b79f26` |
| `prompts/pattern_extraction_prompt.md` | `a7c10d4ffd1350c51311855bab57ba7fa3341d0fa480762ab233e019543a45c6` |

正式な入力hashの一覧、SwitchBot snapshot、すべてのpromptと依存関係の固定は再凍結時に検査する。ここにある値を正式releaseの代わりに使用しない。

## 生成専用経路の現状

5-Aは `scripts/run_llm_extraction.py` の `--days 14 --n-states K --hamming-threshold H --sensor-representation individual --run-ids 1 2 3 4 5 --input-modes-dir <新releaseで検証済みSTN> --output-dir <新namespace> --expected-model-id us.openai.gpt-5.6-sol` を28条件で使う経路。releaseと入力の確定前であるため、これは実行可能な正式コマンドではない。

5-BのFull LLM-onlyは `scripts/run_direct_log_baseline.py --extract-only --best-condition-manifest <正式評価7 manifest> --log-days 14 --state-days 14 --runs 5 --output-dir <新namespace>`、Strictは `scripts/run_evaluation6_strict_ablation.py --best-condition-manifest <正式評価7 manifest> --runs 5 --input-modes-dir <検証済みSTN>`。SwitchBotは `scripts/evaluate_10_switchbot.py --stage prepare` の後に `--stage extract`。154日入力は同じ選定manifestを用いた専用準備が必要。これらは依存条件・実行パスの確認用で、正式release・入力・モデル上限の確認後にコマンドと保存先を確定する。

APIは既定で無効。正式生成開始の明示指示前には許可変数を設定しない。生成済み応答は契約と照合して再利用し、送信状態不明はpendingを残して停止する。失敗一覧・run状態は `generation_failures.json`・`generation_status.json` と要求別responseで確認する。複数CLI間の継続は上記の未完了事項を解決するまで正式手順として提示しない。

## 判定

2026-11-29の外部通信遮断下で生成関連67テストが成功した。評価専用テストは実行対象に含めていない。誤って評価関連テストを含むコマンドを起動したが、テスト実行前のMatplotlib初期化中に中断した。既存の評価専用テストの失敗は引き続き保留。

Step 3は未完了。Step 4は整理の途中であり、releaseの再凍結・生成予定契約の確定・実費見積もり・完全な正式実行手順は未完了。5-Aも5-Bも正式生成を開始できると判定しない。今回の実際の外部API呼び出しは0回。
