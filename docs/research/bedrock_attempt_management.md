# Bedrock送信試行の管理

対象は正式releaseのBedrock Converse生成。実API接続は正式なパターン生成の明示指示まで禁止し、既定の`BPM_ALLOW_EXTERNAL_API`無効を維持する。CountTokensも外部APIであり、別の明示的な許可と`BPM_ALLOW_EXTERNAL_TOKEN_COUNT=1`がない場合はローカル概算を使う。Geminiの旧互換経路や正式releaseを指定しない旧実験の再現を、正式Bedrockの送信台帳と混同しない。

| 層・状態 | 扱い |
| --- | --- |
| Botocore / HTTP | `Config(retries={mode: standard, total_max_attempts: 1})`。1は初回を含むためSDK再送0回。`AWS_MAX_ATTEMPTS`・`AWS_RETRY_MODE`より明示Configが優先。独自の`BEDROCK_MAX_ATTEMPTS`は1以外、`BEDROCK_RETRY_MODE`はstandard以外を拒否する。 |
| 要求単位 | 同じモデル・prompt・run・時間帯・生成契約の初回を含め最大2試行。`requests/`に試行番号、request、release、結果を保持し、再起動後も消費済み分を数える。 |
| 明示的な拒否 | HTTP 429のThrottling/TooManyRequestsと、Fableの所定のdata-retention routingに関するHTTP 400 ValidationExceptionのみ、拒否の記録後に残予算で同一要求を再送する。Sol・Fableに共通の上限を適用する。その他の明示エラーは記録して停止する。 |
| 送信前の失敗 | 認証情報の不足、ローカル引数検証、API既定無効などは`pre_send_failure`として残し自動再送しない。試行枠は保守的に消費するため、送信回数0でも記録が1件になる場合がある。 |
| 状態不明 | 応答待ちtimeout・切断・異常終了や、応答取得後に保存できなかった場合はpendingを保持し停止する。送信済みか不明な要求は自動再送しない。 |
| 保存済み正常応答 | 原子的に保存された応答を再検証して再利用。保存後pending消去前に停止した場合も、対応する完全な応答と要求を照合してからpendingを解消する。壊れた応答は停止する。 |
| 並行実行 | 要求ごとのプロセス間lockでpending確認、予算確認、送信、記録を直列化し、正常応答を重複送信しない。 |

手動調査時はpending・request・応答ファイルとAWS側で確認できる記録を保存する。pendingの削除、履歴の書換え、別releaseを使った再送によって予算をリセットする操作は実装していない。送信状態が確定できない場合は未解決のまま停止し、追加送信の要否と課金上限を別途明示的に決定する。

ローカルで確認した依存はboto3 1.43.98、botocore 1.43.98、urllib3 2.6.3。SDK実装はurllib3側も`Retry(False)`を指定する。Botocoreの実際の再試行処理を通し、HTTP送信層だけをモックしたテストで送信回数と永続記録を照合した。実API・実サービスの処理回数や課金額は未検証で、ネットワークやAWS内部における重複処理・課金の完全な防止は保証できない。AWS側の確認可能な請求・リクエスト記録と照合する必要がある。

送信経路は、提案手法・評価9/10が`pattern_extractor → recorded_call → call_llm → call_bedrock`、Full直接入力とStrictがそれぞれ同じ`recorded_call`へ合流する。評価10にはcheckpoint再開用の外側ループがあるが、正式モードの状態不明エラーは即停止する。形式違反は既存どおり終端失敗であり、Fableだけに有利な修復や再生成を追加しない。`scripts/test_llm_pattern_response.py`の旧互換の直接呼出しや正式release未指定のBedrock推論は、送信台帳を通らないため拒否する。API既定無効も維持する。CountTokensは推論とは別のAPIである。Geminiの旧互換SDK内の再試行は正式Bedrockの対象外で、今回の作業では実行していない。

Bedrockが`stopReason=max_tokens`を返した応答は、たとえ本文が有効なJSON配列でも生成途中で打ち切られたものとして扱う。本文・使用量・停止理由は送信記録に保存し、正式な完了として受理せず、自動再送もしない。再開時にも同じ停止理由を検査する。この変更は出力形式違反の修復方針を定めるものではない。

正式Bedrock応答は`end_turn`だけを正常な停止理由として受理する。停止理由なし、`tool_use`、`stop_sequence`、guardrail/filter、malformed、context上限、未知の理由はJSONが有効でも停止する。`requests/`へraw本文・外側書式処理後本文・操作・検査結果・失敗分類と理由・モデル・手法・run・帯・契約hash・usageを保存し、形式違反による自動再送は行わない。送信状態不明や契約・保存の不整合は直ちに停止する。保存済みのJSON違反・未知ID・出力打切り・非テキスト応答は、要求・応答・試行記録を照合した上で独立した残りの帯・runを継続する。guardrail/filter等のprovider停止は安全側で全体を停止する。`generation_failures.json`は失敗一覧、`generation_status.json`は全要求の処理終了と全要求の正常生成を別々に表す。失敗runに正式な統合出力は作らない。
