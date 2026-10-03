# 保存済み研究結果の自動集計

## 実装前調査（2026-10-03）

調査対象は `results/` の22,794ファイル。上位にはGemini 2.5 Pro（1,851）、
GPT-5.6 Sol（6,561）、Claude Fable 5（5,301）、保存snapshot（9,045）、
モデル比較の派生表（36）がある。snapshotにはhard linkも含まれるため、
作業出力とsnapshotを同じ標本として数えてはいけない。

| 評価 | 読み取る正本 | 観測単位・注意 |
|---|---|---|
| 6 Full | `evaluation6_method_comparison_by_run.csv` + `evaluation6_comparison_summary.json` | method × run。保存済みrun平均指標。手法ごとの欠損除外はKI-09として未決 |
| 6 Strict | `evaluation6_strict_ablation_by_run.csv` + 同summary JSON | 両手法の完了runの積集合。Fullとは別実験 |
| 7 | `evaluation7_condition_summary_by_run.csv` + `evaluation7_summary.json` | K × h × days × run。Solの14日28条件各5 runとGeminiの旧30日探索・top10反復が共存 |
| 8 | `evaluation8_by_frequency_band_by_run.csv` + `evaluation8_summary.json` | method × run × frequency_band。fixed/tertile、旧出現数方式/own-ID修正版を分離。empty_bandは指標未定義 |
| 9 | `evaluation9[_duration]_summary.json` のruns | condition × seed × run。seed内平均後にseed間平均・標本std。不完全seedは除外 |

評価6〜8はADLラベル集合のPrecision/Recall/F1/Jaccard。conditionalと
end-to-endは分母が異なる。旧mean列の意味は保存metadataを参照し、metadataが
なければ `saved_primary` とする。評価9のPrecision/Recall/F1はcanonical goldの
系列集合exact matchで、ADL macro-F1は別指標。Jaccardは保存されない。
これらを同一の性能指標として横断平均しない。

評価6/7の時間帯別CSVは全run詳細をpoolした指標で、run別指標ではない。
Morning=06–10時、Daytime=10–18時、Night=18–24時、Midnight=00–06時。
時間帯別保存表はその粒度を保持し、run間stdを作らない。

設定は6〜8のsummary JSONに入力パス、閾値、K/h、days、run IDs、split境界等を保存。
9の実験計画は通常 `output/<model>/9_hestia/.../experiment.json`、
採点側JSONにprotocolと採点ソースhashを保存。現行configの既定値を過去結果へ補完しない。
6〜8のrun番号はLLM反復でseedではない。9のseedは合成ログ生成seed、run_idはLLM反復。

予測は提案法の `llm_sequences_modes_*_<run>.json`（sequenceと時間帯別ADL解釈）、
direct-logの `<run>.json`、Strictの `run_<run>.json`、Hestiaの `llm_<run>.json`。
予測・詳細行からF1を再計算せず、採点済み指標のみを読む。

使用量は `llm_modes_metrics_*run*.csv`、`llm_direct_metrics*.csv` にrun/時間帯ごとに
保存される。checkpointの `*_metrics.json` にusage、model、backend、duration_sec、
一部にexecuted_atがある。CSVとcheckpointは同じ呼出しなので二重計上しない。
`duration_sec` はAPI応答時間であり、全工程execution timeではない。
失敗・retry全体を網羅する請求台帳ではない。Geminiはtotalに思考tokenを含む。
Solの一部記録はprompt_tokens=2等でtotalと内訳が不整合。保存値を修復・推測しない。
モデルIDはsummary.model、行のmodel、近傍model_metadata.jsonで確認でき、
ディレクトリは短縮名。metadataのrecorded_atは実験実行timestampとして使わない。
実請求額は確認できず、既存 `llm/pricing.py` と `configs/llm_pricing.json` は
Bedrockの設定単価による見積もり。現在料金として保証せず単価の出所を記録する。

実装根拠: 評価6〜9の各docs、`scripts/evaluate_6_compare_adl_interpretation_set.py`
のsummarize_runs、評価7のcondition_summary_from_runs、評価8のmean_run_summaries、
`Hestia/src/smart_home_sim/experiments/{evaluation,duration}.py` の集計。
6〜8の単一run stdは既存実装が0、9はnull。この差も保持する。

評価5・10も調査して追加対応した。評価5は
`evaluation5_summary_by_method_by_run.csv` のUseful / Fragmentation / Contextlessを読む。
静的baselineは保存された `baseline_run_policy` に従う1観測で、5回へ複製しない。
評価10は `evaluation10_summary_by_run.csv` のFRR・日単位再現率・遷移被覆率と、
`evaluation10_by_time_band.csv` / `evaluation10_by_pattern_length.csv` のrun別内訳を読む。
正解ADLのない評価10をPrecision/Recallとして表示しない。

## 実行方法

標準Pythonのみ。依存追加、モデルAPI、再採点、入力書換えはない。
リポジトリ直下から実行する。`scripts/summarize_results.py` も同じCLIである。

```bash
python3 summarize_results.py
python3 summarize_results.py --experiment 7 --output results_summary/eval7
python3 summarize_results.py --experiment 7 --model gpt-5.6-sol --format csv --output results_summary/sol7
python3 summarize_results.py --experiment 6 --method proposed --dataset aruba --format markdown latex --output results_summary/proposed6
python3 summarize_results.py --experiment 9 --seed 11 --format json --output results_summary/seed11
python3 summarize_results.py --results results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout --expected-runs 5 --output results_summary/check7
python3 summarize_results.py --help
```

既存出力を上書きしないため `--output` は未作成のディレクトリを指定する。
初回の既定値は `results_summary/`。実験成果物の `results/`, `output/`, `picture/`, `state/`
配下への出力を拒否する。再実行には新しい出力先を指定する。

`--experiment` は評価5〜10（省略時は全対応評価）、`--model` は短縮名または保存された
完全model ID、`--method`, `--dataset`, `--seed`, `--run` は完全一致filter。
model/method/dataset/seed/runは繰り返し指定できる。`aruba_individual` はdataset=`aruba`、
sensor_representation=`individual`へ分ける。ディレクトリ名をモデル短縮名として採用しても、
完全model IDやproviderは推測しない。

`--expected-runs N` はrun ID 1..Nを検査する明示override、`--expected-seeds N` は
完全seed数の検査。通常は保存metadataのrequested run IDsを使い、
期待値がないものに「5 run」を自動適用しない。overrideは入力tree全体を検査するので、
上の例のように `--results` で対象実験を限定する。
filterは検査後の表示・集計対象を絞るため、元treeの欠損警告も残る。
seed/run filterを適用しても評価9の完全seed規則は維持し、反復の一部だけから
主集計を作らない。単一seedの値は出せるがstdはnull。

snapshot/model_comparison/reviewer_response/api_smoke_tests/invalid_completedは既定探索から
除き、除外したファイル数をauditに記録する。snapshotを読むときはその必要な
モデル別artifact/results部分を `--results` として明示し、通常結果と一緒に数えない。
異なる旧探索・修正版・model・期間・条件・分母・採点ソースhashは別group。
モデル比較表に並んでも同一条件での比較可能性を保証するものではない。

## 出力と統計契約

```text
results_summary/
  README.md
  raw_results.csv           # 統一ResultRecord。record_type=metric/usage
  summary.csv               # metricごとのn/mean/std/min/max
  api_usage.csv             # モデルごとの既知値合計、既知/欠損記録数
  warnings.csv
  audit.json                # 常時出力。SHA-256、探索範囲、filter、警告、除外
  results.json              # raw/summary/usage + audit
  saved_aggregates.json      # 保存済みの集計表を出所付きで保持（filter対象外）
  tables/evaluation5.md     # 対応する評価5〜10の各md/tex
  tables/evaluation5.tex
  tables/seed_run_variability.md
  tables/time_bands_pooled.md
  models/model_comparison.md
  parameters/parameter_sensitivity.md
```

`--format csv|markdown|latex|json` は複数指定可能。既定の `all` は全形式。
`audit.json` とREADMEは全形式で必ず出す。CSVだけを選んだときも欠損を見落とさない。
CSV/JSONは丸めず、表示表だけ小数4桁。LaTeXはgraphicxを使うtable断片で、
文書へ `\input{...}` できる（プリアンブルには `\usepackage{graphicx}`）。
ソース条件はLaTeXコメント、元実験名は表の列に保持する。

例えばrunの保存F1が0.2、0.4なら、`f1_n=2`, `f1_mean=0.3`,
`f1_std=0.141421356...`, `f1_min=0.2`, `f1_max=0.4`。
表示は `0.3000 ± 0.1414 (2)`。平均Precision/RecallからF1を再計算しない。
stdは標本標準偏差（ddof=1）。単一runは評価5〜8の既存仕様に合わせ0、評価9/10はnull。
評価9のmin/max/stdはseed内平均値の分布であり、生runの分布ではない。
raw CSVには元runも保持する。

`summary.n` は完了観測単位数で、**各指標の分母は `<metric>_n`** を使う。
nullを0へ変換しない。評価8のempty_bandはrawに残し、指標統計から除外する。
評価6/7のpooled時間帯値はrawと専用表にだけ保持し、run summaryへ投入しない。
conditional、end_to_end、occurrence_weighted、旧saved_primaryは別groupである。
古いaliasの意味は推測しない。KI-09のFull-pipeline分母の未決はこのツールでは解決しない。
評価5のcount・評価9の追加診断などはrawのextra_metricsや保存集計表にも残る。

sequence_lengthは保存された系列長別集計がある場合だけ値を持つ。
入力系列の全長、許可系列長の範囲、抽出pattern長を同一視せず、範囲設定はparametersへ保存。
全体指標しかない実験から長さ別F1を生成しない。通常評価9ではresults側にtrain日数や
K/hがない実験もあり、その場合nullである。現在のconfigやディレクトリの推測値で補わない。

同一group・seed・runの同一観測は1つにし警告する。値の競合があるduplicateは全件を
統計から除外して警告する。別実験ディレクトリは独立した出所として残すため、
任意にコピーした実験を追加した場合は採用元を明示して利用する。
JSON構文不正、schema不正、CSV不正、NaN/Infinity、負数、率の範囲外、欠損・不完全run、
期待seed不足、期待条件/手法欠損、未対応評価をwarningにする。
空帯や定義上のnullも可視化し、失敗と区別できるcodeを付ける。
端末にはcode別件数と代表例、audit/warningsには全件を保存する。
`--strict` はwarningがあれば出力後に終了コード2、通常は0。CLI入力エラーは2。

## API使用量と費用

usage CSVを正本とする独立ledgerを作る。checkpoint JSONはtimestampの補助情報としてのみ
使い、同じ呼出しのtokenを二重に足さない。usage CSV内の同一run/時間帯重複も検査する。
評価6の保存済みrun usage、評価7の明示prediction pathに対応するmetricsが確実に結べる場合は
metric recordにもusageを添付するが、**モデル別合計はrecord_type=usageだけ**から作る。
評価6の保存summaryにあるusageが元CSVへ結び付かない場合もその値は保持するが、
独立ledgerの費用合計には追加しない。移行前outputパスを近似一致で結び直さない。
filter時に選んだmetricと明示リンクされたusageは一緒に出す（usage自体のevaluationはnullもあり得る）。

execution_timeの単位は秒、scopeは `api_response_seconds`。全工程時間は取得できない。
request_countは保存された時間帯呼出し数で、失敗retryの総数ではない。
no_inputだけはproducerがAPI未呼出しと明示するので0とする。
モデル合計の `*_known_sum`, `*_n_known`, `*_n_missing` を併読し、不完全な実験の総請求とみなさない。

費用は既存pricing helperと `--pricing` 指定JSONを再利用する。単価ファイルのパス・hashを保存。
新しい料金のハードコード、APIでの価格照会、最新料金の保証はしない。
Bedrockかつtoken内訳が整合し、同一model IDの単価が設定された完全runだけ見積もる。
Geminiの思考token、cache/retry内訳不足、未設定モデルは費用null。
actual_cost_usdは既存結果で実請求額を確認できないためnull。
今回のSolの不整合tokenやFableの未設定単価を既定料金で埋めない。

## 検証

```bash
python3 -m unittest discover -s tests -p 'test_result_summary.py'
python3 -m compileall -q src/behavior_pattern_mining/evaluation/result_summary
python3 scripts/summarize_results.py --help
```

fixtureは一時ディレクトリ内に作り、実験結果に書き込まない。
parser、階層集計、欠損・不正値・重複、CLI filter、読取専用性、決定性、
CSV/JSON/Markdown/LaTeX、静的baseline、FRR、API費用の保守的な扱いを検証する。

実データ検証（2026-10-03）では3,694 record（指標2,923、usage 771）から789 groupを生成。
評価5〜10の既存集計CSV/JSONとmean/stdを4,180項目照合し、不一致0件。
`results/` 全22,794ファイルの実行前後SHA-256が一致した。
CSV/JSONのrecord数・列、LaTeXのtable/tabular対応・エスケープを検査した。
LaTeXの実コンパイル・誌面レイアウトまでは検証していない。
検証時の主要な不足は旧評価8のrun CSV 5件、Gemini一部usageの時間帯不足4件、
旧パス参照、定義上の空帯・欠測、token内訳不整合、モデル単価未設定。
実行timestamp、seed（評価5〜8/10）、一部のK/hや日数、全工程時間、実請求額は
保存されていない範囲をnullとした。今後はproducer側のusage/実行時metadataの記録充実、
移行元・先の明示manifest、実験採用集合の指定、追加schema adapterが改善候補である。
