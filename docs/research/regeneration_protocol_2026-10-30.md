# 再生成前に固定する条件（2026-10-30）

依頼された準備1〜4の正本。機械可読条件は[protocol JSON](../../configs/regeneration_protocol_20261030.json)、凍結検査は[CLI](../../scripts/freeze_generation_release.py)。パターン生成、モデルAPI呼出し、過去結果の上書きはこの準備に含まない。

## 1. コード・設定・環境の固定

`freeze`は関連するPython、公開config、prompt、依存lockの未コミット・未追跡ファイルを拒否する。各ファイルのSHA-256、source commit、protocol全文、実際のPythonと主要依存バージョンをmanifestへ保存する。秘密情報や`.env`は読まず、含めない。既存manifestは上書きしない。

```bash
.venv/bin/python scripts/freeze_generation_release.py freeze \
  --manifest artifacts/regeneration_release_20261030/freeze_manifest.json

.venv/bin/python scripts/freeze_generation_release.py check \
  --manifest artifacts/regeneration_release_20261030/freeze_manifest.json
```

正式な生成・採点のプロセスでは、次の変数でこのmanifestを指定する。

```bash
export BPM_GENERATION_RELEASE="$PWD/artifacts/regeneration_release_20261030/freeze_manifest.json"
```

正式モードでは`generation_contract`と各アプリケーション要求の前に凍結内容を確認する。モデルID、Bedrock Converse、`us-east-2`、温度未指定、最大出力8192、通信timeout/retry設定を照合する。モデルごとの秘密の認証設定は従来の仕組みで供給し、このmanifestへ記録しない。モデル内部の版・既定温度・計算量の一致まで保証するものではない。

結果は`results/<model>/regeneration_20261030_v1/`以下へ、対応する中間物は`output/<model>/regeneration_20261030_v1/`以下へ置く。生成契約にrelease SHA-256を追加する。旧結果へ新しいprovenanceを後付けしない。

変数未指定のCLIは従来の互換挙動を保つ。正式実験の端末・workerへ変数を継承し、開始前に`check`を実行する。Hestiaの別Python環境で検査する場合も、manifestのPython・依存バージョンが一致することが必要である。異なる実行環境を暗黙に許容しない。

## 2. 条件選定と実行順序

| 順序 | 対象 | 固定する内容 |
| --- | --- | --- |
| A | Aruba・Solのvalidation | individual、生成Day 1–14、validation Day 15–154、test Day 155–220。平滑化5秒。Kの7値×hの4値の全28条件、各5 run・4時間帯。9カテゴリの既存end-to-end集合F1で選定。tie-breakは現行実装を維持。 |
| B | Aruba Full・Strict | Aで新しく選んだK/h・状態表を、両モデル・両手法へ共有。選定manifestにはrelease SHA・namespace・採点条件を記録する。旧10/2が選ばれるとは仮定しない。 |
| C | 評価8・補助品質評価 | 新しい評価6 detailsから評価8を集計する。154日生成の補助品質評価は14日生成の主要比較と分け、選定後のK/hを使用する。 |
| D | SwitchBot | 新しいAruba選定manifestの確定後に、そのK/hを適用する。既存の70/30分割と未ラベルFRR評価を維持する。 |

Fable・LLM-onlyそれぞれの個別最適化は今回の正式実験に追加しない。「Solで選んだ共通条件下の入力比較」として報告する。testを見てK/h・閾値・採用runを選び直さない。

**Hestiaは独立した事前固定の制御実験**とする。K=10/h=2/平滑化5秒、6住宅・行動条件、seed 11/22/33、各5 LLM run、学習3/7/14/28日、共通test Day 29–35を使う。Arubaの最適値の転用実験とは呼ばない。このため凍結後はAと独立に準備できる。旧K=15/h=0/平滑化0秒/3 runの保存結果と新条件を混ぜない。

この準備では新best manifestを作らない。新入力からの生成・validation採点が終わるまでK/hは未選定である。正式採点のguardは旧manifest、別release、legacy10、欠損runスキップ、部分的な条件探索を拒否する。

評価7では既存の`--artifact-namespace regeneration_20261030_v1`を明示し、`--output-dir`にも同じnamespaceを含める。Full/Strictにはその評価7が書いた`--best-condition-manifest`を渡す。生成には新しい`--output-dir`と監査済みの`--input-modes-dir`を明示する。無引数の旧既定値を正式手順に使わない。具体的な入力ディレクトリは、次の正式入力確認で確定する。

## 3. Wake-upの生成と採点の意味

生成語彙は従来どおり10種類で、Wake-upは「起床直後の移動・朝の身支度・睡眠から日中活動への移行」という**行動文脈**を表す。2026-11-28に承認された境界・状態ID・未分類状態・住宅属性のprompt変更と保存形式は[生成入力の改訂](generation_input_revision_2026-11-28.md)を参照し、新しい正式releaseの凍結時に反映する。抽出対象、20%指示、Strict共通条件は維持する。

主要な条件選定・手法比較はWake-upを除いた9カテゴリの集合F1で行う。別出力の`main-sleep-event-v1`は、生成Wake-up候補の出現が主睡眠終了時点を含むかという**補助的な時間対応の診断**とする。promptは睡眠終了時刻の検出を直接指示しておらず、集約STNも個々の日時を保持しないため、この値をWake-upの意味分類精度や、直接指示した時点検出器の性能とは呼ばない。条件選定・モデル選定には使わない。新10カテゴリ統合F1は作らない。

| 例：主睡眠終了07:00 | 生成ラベル | 9カテゴリ評価 | イベント診断 |
| --- | --- | --- | --- |
| 朝食準備07:01–07:10 | Wake-up＋Meal | Wake-upを除きMealを活動注釈と照合する | 07:00を含まないため、この出現は起床時点を支持しない |
| 状態変化06:59–07:01 | Wake-up | 9カテゴリのラベルは空。元の空予測規則で採点する | 07:00を含み、confirmedイベントと一対一対応すればTP |

前者のMeal集合F1が1でも、イベントTPが0となるfixtureを追加した。意味の異なる指標を統合して性能向上と主張しない。活動区間・再入眠・unknown境界の操作的定義は[Wake-up定義](wakeup_event_definition.md)を維持する。

## 4. 空出力・失敗・集計分母

| 状態 | 正式モードの扱い |
| --- | --- |
| 正常な`[]` | 完了した0予測。再生成せず再利用する。候補集合のrun平均F1は既存scorerの0を用いる。イベント分母0は既存定義どおりnullで、混ぜない。 |
| 不正JSON・schema違反・一部recordの黙示削除 | raw応答を`requests/`へ保持し、その要求は終端失敗とする。外側の空白と応答全体を囲む単一のMarkdownコードブロックだけを機械的に除去でき、その前後と操作を保存する。壊れたJSONの推測修復、record削除、形式修正の再promptは行わない。失敗応答と送信記録が確実に保存されていれば独立した残りの要求を継続し、不完全な正式比較・条件選定は停止する。 |
| 通信・サービスエラー | 同じ生成要求の送信試行は初回を含め合計2回まで。SDKの`total_max_attempts=1`で内部再試行を無効にする。明示的な429拒否とFableの所定の400拒否だけを記録後に再送する。応答待ち・切断など送信状態が不明な場合はpendingを残して停止し、自動再送しない。詳細は[送信回数管理](bedrock_attempt_management.md)。 |
| 応答受信後、checkpoint保存前に中断 | 記録した同一要求の応答を検証して再利用する。空配列も再送しない。異なるpromptの応答は再利用しない。 |
| 欠損・失敗run、時間帯不足 | 両手法とも全5 run×4時間帯が完了するまで正式比較を出さない。手法別除外・run追加・0補完で穴を埋めない。失敗状況は別に報告する。 |
| 生成済み候補の未知ADL | 形式が正しければ値を残し、既存のunknown予測採点規則を使う。未知ラベルをOtherに直したり、良い候補だけ選んだりしない。Strictの既存schema検査で受理できない場合は終端失敗として残す。 |

Full・Strictの正式比較と評価7に共通完了検査を追加する。Fullの旧手法別集計、Strictの旧共通完了run集合、旧promptの形式修正retryは、正式releaseを指定しない過去再現用として維持する。

終端失敗が出た実験は未完了として報告する。原因修正のため別releaseを作る場合も、元の失敗を残し、失敗runだけを追加抽選した集合を正式5 runとして採用しない。

## 検証と残る工程

`tests/test_generation_release.py`で未コミット拒否、凍結後変更・環境差の検出、空配列再利用、不正応答保存・再抽選拒否、再開をまたぐ通信予算、欠損run/時間帯の拒否、選定manifestの出所、Wake-upの意味差を確認する。既存の生成・Strict・評価6/7テストも実行する。

残る工程は、正式入力の確認、実行環境の分離と再凍結、その後の正式実験である。正式なパターン生成の明示指示までは小規模検証や接続確認を含む外部APIを使用しない。この文書は実験実行済みの証拠ではない。
