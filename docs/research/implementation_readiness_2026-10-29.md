# 再生成前の実装確認（2026-10-29）

対象: `codex/fix-stn-boundaries`。STN境界修正・Hestia初期値統一に続き、論文の入力・照合・生成記録に関する指摘と[信頼性監査](reliability_audit_2026-10-04.md)を現行コードと照合した。先行実装修正後、[C1/H7/H3の追加監査](reviewer_c1_h7_h3_audit.md)で保存済みパターンの診断的再採点を追加した。LLM再生成・実API呼出し・旧結果の上書きは行わない。原稿の旧値を修正後性能へ付け替えない。

## 今回修正した実装

- **照合・期間（H7）:** exact/skip-otherとも、区間の正の長さ・時系列順・非重複を検証し、隣接区間の端点一致と同じ日・時間帯内の一致だけを受理する。CSVの欠落行・逆転・重複を黙って捨てず停止する。gapは保持して照合を切る。翌日00:00終了のNightは半開区間として許可し、翌日のMorningまで続く区間はMorning内としない。holdoutの空・逆転期間を拒否し、state/GTそれぞれの入力期間が採点期間を覆うことを検証する。GTの活動注釈の間隔を連続観測と偽定義しない。
- **生成・再開（H1）:** Full proposal、split/legacy LLM-only、Strictに `generation_contract.json` を追加。完成prompt、モデル・有効生成設定、通信timeout/retry設定、前処理設定、関連コードのSHA-256を保存して再開前に比較する。契約がない旧成果物や不一致は新しい出力先を要求し、過去応答へ現在のprovenanceを付けない。Strictでは両手法の事前検証後にmanifestを書き、生成日時も維持する。
- **空出力・不正出力（H2）:** Strictの正常な `[]` は完了として保存・再利用する。不正recordの黙示削除を監査し、部分的に有効な出力だけを採用しない。不正予測は明示的に記録し、再開で成功まで選別せず、paired採点から黙って除外することも拒否する。通信失敗の再開回数も既存retry上限内へ制限する。空出力の集合指標は既存scorerの0の扱いを使う。
- **入力（M5）:** 同時刻は元の入力行順を安定sortで維持し、同一センサーの競合は最後の入力行を採用する。混在する小数秒を解釈し、不正日時・欠落値を黙って捨てない。状態表とのセンサー列名一致・列順整列とHammingベクトル次元を検証する。
- **run・保存・表（H8/H10/H4/M7）:** 旧batchはrun IDを抽出入口へ明示し、ファイル存在だけで検証を飛ばさない。新規snapshotは別inodeのcopyとし、既存の共有inode/異内容を上書きしない。評価9比較表はnativeのcomplete-seed判定とseed内平均→seed間SDを使い、seed数・run数を区別する。overviewのFRRは正式主指標を参照する。
- **baseline再利用（H9）:** 自動生成frequency/ruleに、train状態区間・長さ・top-k・コードの入力契約を保存する。旧・不一致baselineは同じパスで再利用しない。抽出アルゴリズムと閾値は変えない。
- **旧補助指標（M4）:** Hamming引数の欠落を修正。confidenceのprefix-only区間も分母に含める。一対一の包含一致は最大matchingとし、入力配列順によるTP数の変化を解消する。包含フラグの既定値は変えない。
- **attempt記録（M1の今後分）:** 各アプリケーション呼出しのprompt・設定、raw応答、返却usage・時間・失敗を `requests/` へ保存する。SDK内部retry・実課金・providerが返さない内訳はunknownのままとし、送信HTTP bytesや過去実費の完全復元とは主張しない。

## 監査全項目の判定

| 指摘 | 判定・残る作業 |
|---|---|
| C1 | 共通STNを修正済み。追加監査でAruba29条件×4時間帯の全116 STNに差を確認し、本番kernelと独立oracleが一致。代表状態定義は不変。実request証跡不足で再利用は判定不能。修正入力による再生成は未実施。 |
| H1 / H2 / H7 / H8 / H9 / H10 | 上記の実装修正と回帰テストを追加。旧成果物の証跡・独立archive・再採点は別作業。 |
| H3 | [主睡眠終了の時点イベント](wakeup_event_definition.md)を実装。旧30分proxyはlegacy感度のみ。既定は9カテゴリ、Wake-upは独立イベント評価。新10カテゴリ統合定義は未決でN/A。 |
| H4 | 比較表のproducerを修正。旧表の再集計は未実施。 |
| H5 | overallのrun平均と補助表のpoolingは異なる推定対象。現行文書の区別を維持。正式分母の統一は研究判断が残り、実装修正済みとしない。 |
| H6 | 旧評価4のin-sample対応学習は保持。独立test性能へ読み替えない。正式評価6/7のholdoutとは別の評価設計。 |
| M1 | 今後の呼出しを記録。過去の欠損usage・実費・SDK内部履歴は復元不能で、未解決の記録制約として保持。 |
| M2 / M3 | Fullの手法別処理・独自baselineの候補生成定義。比較の研究設計を変える判断は未実施。 |
| M4 / M5 / M7 | 上記の実装修正。旧結果・旧overviewは未更新。 |
| M6 | 正式holdoutはmanifestを正本にして値を明示する。互換CLIの既定との差を残し、無引数実行を正式再現としない。 |
| L1 | 時間帯・interval検証を小さく共用。全評価を一つの研究定義へ統合する変更は行わない。 |
| L2 | 長期間の密なDataFrameの資源制約は残る。正確性修正とは別の性能改善事項。 |

**結論:** 依頼された照合・checkpoint・同時刻処理の既知の不具合には修正と回帰検証を追加した。ただし、研究定義・過去記録・実データの再検証まで含めて「問題が一切ない」とは確認していない。上表の未決事項を解消扱いにしない。

## 検証と再実行の順序

[時間と入力](../../tests/test_temporal_integrity.py)、[生成契約とStrict](../../tests/test_generation_provenance.py)、[保存・集計・cache](../../tests/test_artifact_integrity.py)、[補助指標](../../tests/test_legacy_metric_integrity.py)に再現fixtureを置く。promptファイルとprompt組立てのASTを修正前に固定した値と照合し、checkpoint修正のためにpromptの指示内容を変えていないことも確認する。

次に新しい出力先で状態表・STN・LLM入力を作り、必要な生成、評価7の再選定、下流の評価6 Full/Strict・評価5/8、Hestiaを確認する。照合だけの修正は原則再採点、入力が変わる修正は該当条件の再生成を要する。checkpointの新しい契約を、過去入力一致の証拠として後付けしない。

追加監査後の最終確認: 親の全423 unittest成功、Hestia全130 pytest成功。変更Pythonの構文、対象argparse CLIのhelp、ガイダンス参照検査も成功。先行修正時の未定義名チェックは先行commitに対する検査として区別する。既存全体lint/formatの違反をこの検証の成功へ読み替えない。

追加監査のH7では、境界前から継続する状態を分割し、帯内の正当なcarry-in一致を保持した。旧照合→修正照合→9カテゴリの寄与を分離し、`results/reviewer_c1_h7_h3_audit/`へ保存する。過去結果の完全性や全ての未知のバグの不在を保証するものではない。

## 2026-10-30の後続確認

[再生成前の最終確認](pre_generation_readiness_2026-10-30.md)でHestia C1/M5の全保存入力監査、新しい正式入力、未送信contract、最終source凍結まで完了した。上表H5の正式run分母・再試行方針は[protocol](regeneration_protocol_2026-10-30.md)で固定し、H3は9カテゴリ＋独立イベントを正式方式とした。実API確認と修正入力での性能検証は未実施。過去の実送信request不足は残る。
