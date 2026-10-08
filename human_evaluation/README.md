# Human Evaluation 基盤

今回は基盤のみ。最終sample・実際のrating・Human Evaluation結果は未作成である。最終samplingはSTN日・時間帯境界を修正し、LLM成果物と実験条件を確定した後に行う。現在の保存patternを最終評価セットとして使用しない。

Python標準ライブラリのみで動作し、追加依存は不要。LLM client・extractor・既存scorerをimportせず、APIを呼ぶ機能を持たない。LLMに人手採点を代行させる機能もない。

## ファイル

- `rating_instructions.md`: 評価者向けの5基準・1–5のanchor・Cannot judge。
- `generate_blind_items.py`: 確定manifestから匿名項目を作るCLI。
- `rating_template.csv`: ヘッダのみ。ID・ratingは未記入で、最終sampleではない。
- `manifest.example.json`: 実行不能の雛形（確認flagはfalse、sourceなし）。
- `aggregate_ratings.py`: 実際の人手CSVを検証し、記述統計・一致度を集計するCLI。
- `tests/test_human_evaluation.py`: 合成fixtureだけによる単体・CLI検証。
- 共通実装: `src/behavior_pattern_mining/evaluation/human.py`。

## 最終成果物の入力契約（後日）

manifestを内部保管場所へコピーし、以下を記録する。確認flagは運用者の明示的宣言であり、コードがSTN境界修正や実験の妥当性を検証したという証明ではない。

```json
{
  "artifact_set_id": "YOUR_CONFIRMED_FINAL_ARTIFACT_VERSION",
  "final_patterns_confirmed": true,
  "stn_boundary_corrected": true,
  "sources": [
    {
      "model": "YOUR_MODEL_ID",
      "method": "YOUR_METHOD",
      "run_id": "1",
      "pattern_path": "relative/path/to/final_patterns.json",
      "context_path": "relative/path/to/reviewer_context.json"
    }
  ]
}
```

全model×method×runの対象ファイルを明示列挙する。パスはmanifestのディレクトリ基準で解決する。ディレクトリ自動探索や現在の成果物を使う既定値はない。run IDは文字列、seedではない。FullとStrict等の異なる実験contractは混ぜず、別manifest/packageにする。

pattern JSONはFullの統合形式（`sequence`と`time_band_interpretations`）またはStrictのflat形式（`time_band`, `state_sequence`, `pattern_name`, `adl_sequence`, `rationale`）を受け付ける。Fullの日本語キーにも対応する。時間帯はMorning/Daytime/Night/Midnightのいずれかを明示する。不正recordを黙って除外しない。

ADLの表記・順序を保存し、既存scorerの集合化・unknown変換を使わない。`adl_sequence`という生成field名は維持するが、既存出力でカテゴリ集合として使われている場合、時刻付き正解行動順を保証する名称ではない。未知ラベルや空の名前・根拠・ADLも生成内容として保持し、良い出力だけを選別しない。根拠不足を人間が判断するための基盤である。

context JSONは運用者が最終入力・センサ設定から照合して準備する。形式例は以下（実データではない）。

```json
{
  "states": {
    "S1": {"active_sensors": ["SENSOR_A"], "description": "確認済みのセンサ所在のみ"},
    "S2": {"active_sensors": [], "description": "全成分0"}
  },
  "time_bands": {
    "Morning": {"evidence": ["両手法に共通の、出典を照合済みの観測情報"]}
  }
}
```

`description`は省略可。全使用状態の`active_sensors`と各使用時間帯の`evidence`は必須で、空配列は許容する。出現頻度・遷移・時刻順の観測を示す場合、同じ評価対象に対しmodel/method間で共通の根拠パッケージを用い、出典と集計範囲を内部記録する。LLMが見ていない証拠を与えて入力への忠実性と混同しない。必要な支持情報を揃えられなければCannot judgeとする。センサの用途・ADL正解を推測で補完しない。個人情報を除去し、internal metric・採点済みラベルを入れない。

## Blind化とsampling

- 出力`public/`はanonymous ID、時間帯、状態列、当該状態のセンサcontext、名前、生成ADL、根拠だけ。`items.json`とブラウザでローカル閲覧できる`items.html`、未採点`rating_template.csv`を作る。
- model/method/run・source path/index・重複元・hash・seed・層別件数は`private/`だけに保持。private directoryは0700、fileは0600。これはローカル保護であり、共有先のACLの代替ではない。
- 評価者へは**public/とrating_instructions.mdだけ**を渡す。private/、manifest、元pattern、内部集計は渡さない。JSON/HTML表示内容と公開filenameを人間が配布前に確認する。
- allowlistによるfield投影に加え、生成自由文/context内の既知model/method/provider・run・内部指標等の語を検知したら全処理を拒否する。自由文の完全なblind保証はできず、漏洩語一覧にも限界がある。検出内容を自動で改変・削除・スキップしない。追加の匿名表示加工が必要なら別途protocolを決める。
- 単位は**1生成解釈×1時間帯**。全表示内容が完全一致する項目はmodel/runをまたいでも一度だけ採用する。同じ状態列でも名前・ADL・根拠・contextが異なれば別項目。元patternは変更せず、重複元の全対応をprivateに残す。
- model×method×time_bandのjoint stratumで、残り候補がある層のうち採用数最小の層を優先するgreedy sampling。固定seed（既定20261008）、sorted候補、無復元抽出。入力列挙順にも依存しない。最後に順序をshuffleし匿名IDを付ける。
- 完全均等を保証する最適化ではない。不足層・空層・重複共有により均等化できない場合、private metadataのavailable/selectedを報告する。要求数が全体のunique数を超える場合はエラーとし、重複で埋めない。
- 同じ内容が複数条件から生成されている場合、抽出時の割当条件と全重複元を記録する。単独条件に固有の成果とみなして因果的なmodel/method比較をしない。空出力・失敗runの率はこの項目評価の外であり、生成済み解釈だけを評価する選択範囲を報告する。

## Ratingと集計

CSVは1行=1 item×1 rater。各criterionに1–5整数、`Cannot judge`、空欄のいずれかを入力する。空欄は未回答、Cannot judgeは判断不能として区別し、0に変換しない。commentは自由記述。重複item/rater、未知ID、rater未記入、誤ったヘッダ、6や2.5等の範囲外/非整数を拒否する。

集計はcriterion別にpooled item/raterのmean・標本SD・median・1–5件数・numeric/Cannot judge/missing件数をJSON/CSVへ保存する。numeric 0件はmean/median=null、2件未満はSD=null（CSVでは空欄）。無回答のitem/rater行も計画grid上の欠損に含める。`--rater-ids`で予定評価者を指定すれば全行未提出の評価者も検出できる。指定しなければCSVに現れた評価者だけが分母となる。

一致度はcriterionごとに全rater pairの**線形重み付きCohen κ**を出す。尺度を常に1–5に固定し、重み付き不一致`|a-b|/4`、各評価者の周辺分布による期待不一致を使い、`κ=1-observed/expected`とする。[公式referenceのlinear weighting](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.cohen_kappa_score.html)と対応するが、scikit-learn依存は追加しない。双方が数値回答した共通itemだけを使う。2組未満・期待不一致0はnullと理由を記録する。

3人以上でもpair別の結果であり、global multi-rater係数ではない。項目/評価者間の依存を独立反復と扱わず、有意差、CI、モデル順位、Likert間隔の等距離性を自動主張しない。mean/SDは便宜的な記述統計として、ordinalのmedian・分布・判断不能率と一緒に解釈する。全員の同一item集合への独立回答を基本とし、評価者間で採点前に相談しない。

## 最終確定後だけ実行するコマンド

下記は手順例であり、今回は実データに対して実行していない。sample-sizeはprotocol承認後に設定する（60は例示であり、正式数ではない）。出力先は存在しない新directoryを指定する。既存directoryは空でも拒否する。

```bash
python human_evaluation/generate_blind_items.py \
  --manifest /path/to/internal/final_manifest.json \
  --sample-size 60 --seed 20261008 \
  --output-dir results/private/human_evaluation/final_v1
```

評価者ごとにpublic/rating_template.csvを複製し、全行へ同じ匿名rater IDを入力して採点する。評価後:

```bash
python human_evaluation/aggregate_ratings.py \
  --items results/private/human_evaluation/final_v1/public/items.json \
  --ratings /path/to/ratings_R1.csv /path/to/ratings_R2.csv \
  --rater-ids R1 R2 \
  --output-dir results/private/human_evaluation/ratings_summary_v1
```

旧`scripts/run_reviewer_response_pipeline.py`は現在patternから旧sampleを作る別workflowであり、今回実行しない。旧`scripts/aggregate_human_evaluation.py`のCSV契約も変更しない。新基盤のCSVは旧scriptへ渡さない。論文はHuman Evaluation未完了のままで、結果表・主張を更新しない。

検証（fixtureのみ、APIなし）:

```bash
python -m unittest discover -s human_evaluation/tests -v
python human_evaluation/generate_blind_items.py --help
python human_evaluation/aggregate_ratings.py --help
```

最終実施前TODO: 成果物版/hash・対象条件・sample-size・共通根拠範囲・評価者資格と人数・同意/必要な倫理手続き・練習項目（本評価とは別）・割当/提示順を決め、protocolを固定する。最終抽出・採点は人間の承認後の別作業とする。

## 基盤の実装確認（2026-10-08）

新規27 unittestが成功（全て合成fixture）。旧workflowの6 regression testも既存`.venv/bin/python`で成功した。既定pythonでは旧testに必要なpandasがなくimport失敗したため、依存を追加せず既存環境を使用した。新基盤のテスト・CLI自体は標準ライブラリのみで成功する。

両CLIのargparse `--help`、構文検査、blind allowlist・自由文漏洩拒否・HTML escape、4時間帯の層別抽出、重複防止、入力列挙順に依存しない固定seed、package byte一致、入力不変/上書き拒否、数値範囲/欠損/Cannot judge、予定評価者の未提出、κの独立に算出したfixture値を確認した。network connectionを禁止したfixture検証でも動作する。

今回生成したのはヘッダのみのCSVと実行不能manifest雛形だけであり、CLI通し検証の合成項目・合成評点・合成集計はTemporaryDirectory内で終了時に破棄した。実際の保存patternをsamplingに使用せず、最終sample、実rating、Human Evaluation結果は生成していない。論文・既存scorer・旧script・prompt・成果物に変更はない。変更はこの基盤とtests/docsだけを独立commitへまとめる。
