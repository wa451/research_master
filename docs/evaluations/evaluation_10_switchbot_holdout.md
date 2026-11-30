# 評価10: SwitchBot実宅ログの将来再現性評価

評価10は、正解ADLラベルを持たない実宅SwitchBotログに対し、過去期間から得た状態遷移パターンが未来期間に同じ条件で再出現するかを測る評価である。これはADL分類精度、住人識別、行動解釈の正しさを主張する評価ではない。

旧来の `output/<model>/10_switchbot/` と `results/<model>/10_switchbot/` はパイロット成果物として保持する。正式版は必ず次へ新規保存する。

```text
output/<model>/10_real_home_temporal_generalization/<期間>/
results/<model>/10_real_home_temporal_generalization/<期間>/
```

既存成果物がある出力先への準備と評価は停止する。抽出では、同じ前処理fingerprint・モデルmetadataに紐付く完了済みrun JSONを上書きせず、未完了runだけを再開する。Bedrock接続の読取・接続タイムアウトだけは、保存済みの時間帯checkpointを再利用して1回だけ再試行する。共有Bedrock clientの標準リトライと合わせ、未完了の同一時間帯への送信は最大4回に抑える。パース・入力検証などの研究上のエラーは再試行せず停止する。通常、過去の実行を消去・上書きしてはならない。既存のLLM runを同一の検証済み前処理で再集計する必要がある場合だけ、evaluate段階に `--overwrite-results` を明示指定できる。この操作は集計CSV/JSONだけを置換し、前処理・LLM JSON・checkpointを変更せず、APIも呼ばない。

## 2026-11-29: 新しい14日版の正式評価条件（未実行）

次回の正式評価では `data/switchbot/2026-08-19_2026-09-02/` を使う。期間はAsia/Tokyoで2026-08-19 00:00以上、2026-09-02 00:00未満の14日。既存の暦日単位の70%切捨て規則により、学習は8月19日〜27日の9日、テストは8月28日〜9月1日の5日である。評価7のGPT-6.2 Sol検証済みmanifestから選んだ `K=15, h=0` を使い、従来どおり個別センサ、5秒平滑化、1秒格子、5 runとする。既存の31日版の評価結果は別条件の過去結果として保存し、14日版の結果として扱わない。

新snapshotは既存31日版の変換済み全センサ行から半開区間を切り出したもので、元snapshotの各ファイルと新CSVのSHA-256をmanifestに記録する。新CSVのSHA-256は `81c9b6b4de06c342d0ec207387e008e86a3556e5dadf7e6d83ae5eb65277089d`、センサ別行数は A001 18、L001 28、M001 122、M002 64、M003 936、合計1,168。元変換で除いたエアコン温度設定操作は含まれず、期間ごとのFirestore原文書数は特定できない。

エアコン電源の操作は学習側16件、テスト側2件で、9月2日以降にも9月4日まで3件ある。家電記録は操作コマンドであり連続的な実稼働状態ではなく、両期間の使用条件が同一とは確認できない。期間選択はその制約を伴う。新snapshotでは代表状態表・STN・頻度法パターンを前処理する。正式LLM生成と実データ評価の開始は別操作とする。Webの生成画面は選択されたsnapshotに対応する前処理が必要で、旧31日版入力や結果を自動流用しない。

## 入力と固定条件

入力snapshotは `data/switchbot/YYYY-MM-DD_YYYY-MM-DD/` の `events.csv` と `manifest.json` である。CSVはヘッダーなしの `date,time,sensor,value` 4列、manifestはSwitchBot Logger schema version 1でなければならない。source期間、出力行数、タイムゾーン、入力SHA-256を検証する。

正式版のK/hは次のEvaluation 7 manifestのみから読む。CLIの `--n-states` または `--hamming-threshold` がこの値と異なれば即時に失敗する。

```text
results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/
  evaluation7_best_condition_manifest.json
```

以下のコマンド例と `K=10`、`h=2` は過去のGPT-5.6 Sol・31日版の条件であり、新14日版には上記のGPT-6.2 Sol選定manifestを使う。LLM抽出は固定で5 runであり、run数を変更する正式実行は受け付けない。

## 時間分割と漏洩防止

snapshotの完全な現地カレンダー日を時系列順に並べ、先頭70%（端数切捨て）をtrain、残り30%をtestにする。最低1日ずつを確保し、境界は現地時刻の00:00である。`--split-at` はこの境界を明示する場合だけ使用する。

- sensor列、sample-and-hold、因果的な遅延OFF平滑化、代表状態上位K、hamming写像、状態表、STN、候補系列はtrainイベントだけから構築する。
- testベクトルはtrain状態表だけに写像する。test専用センサは表現次元や代表状態を変えず、無視件数をmanifestに記録する。
- sample-and-holdの状態は時系列順に進めるため、train最終状態をtest開始時に持ち越すが、testイベントをtrain側の代表状態・STN・LLM入力に使わない。
- testを見てK/h、閾値、候補数、プロンプトを選び直してはならない。準備後に入力snapshotまたはEval7 manifestのhashが変われば後段は停止する。
- 系列・遷移は日境界・時間帯境界をまたがない。

## 生成と採点

train状態系列から、既存Proposedと同じ時間帯別STN JSONおよび `prompts/pattern_extraction_prompt.md` をGPT-5.6 Solへ渡す。LLM入力はtrain STNのみで、test状態系列やtest統計はプロンプトに渡さない。run 1--5 は同一fingerprint下に別JSON・checkpointとして保存される。

頻度法はAPI不要の診断用候補である。候補と採点の基本単位は **`(time_band, contiguous state sequence)`** である。同じ状態列が別時間帯に出ても統合しない。LLMが時間帯別の解釈を統合して返した場合も、採点時には時間帯ごとに展開する。

主指標 `test_supported_pattern_fraction`（FRR）は、生成した候補のうち対応時間帯のtestで1回以上完全一致した候補の割合である。補助指標はtest日単位再現率、test 1日当たり出現数、train/test出現率比、test遷移被覆率、および時間帯別・系列長別のpattern detailsである。LLMはrun別値と5 runの平均・標本標準偏差を保存し、欠損runを0として集計しない。

Ground Truth ADLは探索・参照・統合しない。将来に同じ状態系列が出たことは、ADL意味が正しいことの証明ではない。

## Dry-run

dry-runは実APIを呼ばず、成果物も作らない。split日数、train/test event数、trainセンサ数、代表状態数、STNノード/エッジ数、prompt token概算、5 run合計概算、API call数0、`test_prompted_to_llm=false` を表示する。

```bash
uv run python scripts/evaluate_10_switchbot.py \
  --snapshot data/switchbot/2026-08-19_2026-09-19 \
  --eval7-best-condition-manifest results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_best_condition_manifest.json \
  --dry-run
```

## 本番の段階実行

`BPM_GENERATION_RELEASE` を指定する正式再生成では、同じreleaseの評価7 validationで選定したmanifestと同じディレクトリの完了記録を検証する。評価7の入力・出力のハッシュ、条件とrunの完全性、モデル、run別結果から再計算した選定条件を照合する。旧manifestはprepareを含む全段階で拒否する。完了記録と成果物すべての同時改変には別の信頼できる固定記録が必要である。

下流生成releaseでは、親releaseの評価7選定を検証する。保存済みSwitchBot入力を同じsnapshotから再構築し、状態表・STN・状態区間等を照合してから、各ファイルのハッシュを生成契約へ結び付ける。生成専用経路は評価を呼び出さない。

正式生成の再開時は、時間帯別の保存済み応答から構成した統合runと既存の統合出力を照合し、不一致なら停止する。

下流生成画面は要求単位で1〜4並列を選べる。応答を台帳へ保存してから既存のrun出力を組み立てる。 生成完了後、画面の「生成結果を検証して評価10本体を実行」は同一release・入力検証・生成契約・20要求・成功状態・5 runとcheckpointの一致を再検査し、正式生成先の5ファイルを評価へ直接渡す。未完了・不一致の場合は停止する。旧ステップ3は従来の別保存先を参照する。

正式生成はSolとOpusを選択できる。Opusは `configs/evaluation10_opus55.json` のrelease・契約・保存先をSolから分離し、GPT-6.2 Solの評価7正式manifestから固定したK/hとSwitchBot snapshot入力を検証する。Opus評価7の出力で条件を更新しない。生成工程は評価を呼び出さず、評価10本体は別操作である。

APIなしでまずtrain側の状態表とSTNを固定する。

```bash
uv run python scripts/evaluate_10_switchbot.py \
  --snapshot data/switchbot/2026-08-19_2026-09-19 \
  --eval7-best-condition-manifest results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_best_condition_manifest.json \
  --stage prepare
```

次だけがBedrock APIを呼ぶ。train STNに対する5 runである。

```bash
uv run python scripts/evaluate_10_switchbot.py \
  --snapshot data/switchbot/2026-08-19_2026-09-19 \
  --eval7-best-condition-manifest results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_best_condition_manifest.json \
  --stage extract --allow-api
```

最後にAPIなしでtest再現性を集計する。

```bash
uv run python scripts/evaluate_10_switchbot.py \
  --snapshot data/switchbot/2026-08-19_2026-09-19 \
  --eval7-best-condition-manifest results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_best_condition_manifest.json \
  --stage evaluate --method llm
```

既存LLM runを用いて集計だけを再作成する場合は、上書きを明示する。

```bash
uv run python scripts/evaluate_10_switchbot.py \
  --snapshot data/switchbot/2026-08-19_2026-09-19 \
  --eval7-best-condition-manifest results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_best_condition_manifest.json \
  --stage evaluate --method llm --overwrite-results
```

## 出力

| パス | 内容 |
|---|---|
| `output/<model>/10_real_home_temporal_generalization/<期間>/preparation.json` | 入力・Eval7 manifest hash、時系列split、固定K/h、センサ表現、件数、STN規模。 |
| `output/.../state_table.tsv` | trainだけで決まる代表状態表。 |
| `output/.../network/` | trainだけで構築する時間帯別STN。 |
| `output/.../{train,test}_state_segments.json` | 同じtrain状態表で写像した日・時間帯別状態系列。 |
| `results/.../llm/<fingerprint>/..._1.json` -- `..._5.json` | run別のLLMパターンとcheckpoint。 |
| `results/.../evaluation10_pattern_details.csv` | run・時間帯・系列長ごとの出現と再現。 |
| `results/.../evaluation10_summary_by_run.csv` | runごとのFRR・補助指標。 |
| `results/.../evaluation10_summary.csv` | 5 run平均・標本標準偏差。 |
| `results/.../evaluation10_by_time_band.csv` | run・時間帯ごとの候補数、再出現数、FRR、平均test support。 |
| `results/.../evaluation10_by_pattern_length.csv` | run・系列長ごとの候補数、再出現数、FRR、平均test support。 |
| `results/.../evaluation10_manifest.json` | モデル、prompt hash/設定、K/h根拠、split、センサ写像、指標定義。 |
| `results/.../evaluation10_summary.json` | 再現条件と全出力パス。 |

実宅イベント、device識別子、派生成果物はGitへコミットしない。
