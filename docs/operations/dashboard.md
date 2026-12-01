# 研究評価ダッシュボード操作マニュアル

Python + Streamlitで評価4〜10とHestia Studioをローカル利用するWebアプリです。評価は既存の研究ロジックを変更せず、画面上で設定した値から既存CLIコマンドを組み立てて `subprocess` で実行します。Hestia Studioだけは同じプロセスのPythonサービスを直接呼び出します。

## 起動方法

初回は依存関係を同期します。

```bash
uv sync
```

評価画面とHestia Studioを同じStreamlitアプリとして起動します。

```bash
uv run streamlit run app/streamlit_app.py
```

macOSでは、リポジトリ直下の `start_dashboard.command` をダブルクリックして起動することもできます。Dockからワンクリックで起動するには、Finderで同じ階層の `master-research-dashboard.app` をDockへドラッグします。この `.app` はリポジトリ直下の `uv` 環境から直接ダッシュボードを起動するため、リポジトリ直下に置いたままにしてください。ダブルクリック時は、このリポジトリの既存ダッシュボードだけを停止して最新ソースで再起動し、既定のブラウザを開きます。ポート8501を別アプリが使っている場合は停止せず、エラーを表示します。

## 画面の使い方

| 画面 | 確認・操作できること |
|---|---|
| 全体像 | 評価4〜10の目的、データ、モデル、実験条件、直近の処理、次の操作。初回は評価7で選定条件を整える。評価4・9は独立して開始できる。 |
| 評価 | サイドバーまたは全体像から評価を選択。正式経路では準備、パターン生成、評価・採点の順に進む。過去の設定や個別CLIは「従来の実験・互換手順」から開く。 |
| 実行管理 | 前処理、パターン生成、採点、一括実行の進捗と結果。詳細欄で費用、usage、時間、ログを確認する。 |
| 結果 | 選択した評価のCSV・JSON・図と出所。モデル別の集計、複数runの詳細、査読対応の既存資料も開ける。 |
| 研究ツール | Hestia Studio、コマンド履歴、1要求のAPIテスト。 |

### 評価を選んで実行する

1. 「全体像」から評価を開き、モデル・データ・選定条件を確認する。
2. 「実行準備をする」を押す。前処理の作成・再利用が必要な評価は、画面に表示される手順を先に進める。「準備完了」のボタンにチェックが付く。
3. パターン生成が必要な場合は、要求数・並列数・見積もりを確認する。「保存先と確認コード」を開き、チェック欄と確認コードを入力して「パターン生成のみを開始・再開」を押す。
4. 正常完了したら「評価・採点のみを実行」を押す。処理状況は「実行管理」、保存済みの数値は「結果」で確認する。

正式生成ではオンライン送信への明示許可が必要です。準備と「保存記録の再検証」はオフラインです。外部APIを使わずに起動するには `BPM_EVALUATION7_OFFLINE=1 uv run streamlit run app/streamlit_app.py` を使用します。この起動方法でも前処理や採点の実行ボタンは利用できるため、プレビューだけ行うときはサイドバーの「詳細設定」で「実行プレビューのみ（dry-run）」を選びます。

| 評価 | 実行手順 |
|---|---|
| 評価4 | 「入力・条件の設定」でArubaの入力と既存パターンを確認。「評価・採点のみ」または「前処理・生成から採点まで」を選ぶ。 |
| 評価5 | 評価7の正式選定後、154日入力を作成または検証済み入力を再利用。「実行準備をする」で20要求を準備し、生成後に「評価・採点のみを実行」。 |
| 評価6 | 評価7の正式選定後、「Full LLM単独」20要求または「Strict」40要求を選択し、準備・生成する。生成済みの両手法を使う採点のみを実行できる。Fullでは同一モデルの評価7提案手法releaseも指定する。 |
| 評価7 | 準備済みなら保存済みの実験条件を使用。学習14日、全28条件×5 run×4時間帯で生成し、Day 15–154の検証でK・hを選定する。 |
| 評価8 | 154日版は評価5と生成結果を共用し、評価8の「評価・採点のみを実行」で三分位・固定回数帯を集計する。14日版は対応する評価6の詳細結果が必要。 |
| 評価9 | 「正式パターン生成」で凍結release、モデル、固定済みの学習期間、並列数を選び、dry-runで契約を検証する。確認欄とreleaseの末尾8文字を入力して生成のみを開始・再開する。従来の評価CLIは「従来の実験・互換手順」にある。 |

Hestia正式生成の進捗は保存済み応答とpendingを読み直すため、ブラウザを再読み込みしても確認できる。新規releaseは評価7の検証済み選定K=15/h=0を用い、開始・検証時に選定manifestとの一致を確認する。中断要求後は新規送信を止め、送信中の応答の保存を待つ。形式違反とpendingは正常な空配列と区別する。正式releaseの準備が済むまでは開始できない。
| 評価10 | 評価7の選定後、14日スナップショットと学習条件を確認。「前処理」、入力の再検証または再利用、「実行準備をする」、20要求の生成、「評価・採点のみを実行」の順に進む。 |

### 実行する工程の選択

評価4・9や従来の互換手順では、プルダウン「実行範囲」から選択します。個別工程には入出力とコマンドのプレビューがあります。

| 表示名 | 実行範囲 |
|---|---|
| 前処理・生成のみ | 足りない中間成果物の作成を行い、採点工程の前で終了する。 |
| 評価・採点のみ | 保存済みの中間成果物を参照して採点する。 |
| 前処理・生成から採点まで | 中間成果物の不足工程を順に実行して採点する。 |
| 前処理を検証して再利用し、採点まで | 対応する前処理をハッシュ検証して再利用し、採点へ進む。 |
| 既存出力を含めて全工程を再実行 | 各工程のCLIを既存出力がある場合も起動する。開始前に出力先とCLIの上書き条件を確認する。 |

検証付き再利用には、ダッシュボード自体をプロジェクトの `.venv` で起動し、Python実行方法に `.venv/bin/python` を選ぶ。対応範囲は `run_build_network_from_labeled_casas.py` による状態表・STN作成と、`evaluate_adl_labels.py --state-series-only` による状態系列単独作成で、入力ログ・センサmap・生成条件をすべて明示する。記録は `output/.evaluation_dashboard_cache/` に保存し、状態表、全時間帯STN、全体STN、図、状態系列の各出力も照合する。モデルIDは状態表・STNを変えないため、入力と条件が一致する場合は異なるモデル間でこの前処理を共有できる。初回実行より前に作られたファイルは、検証記録がないため自動的には再利用せず、上書きもせず停止する。処理中断時は同じ入力・条件の作業記録を確認して再開する。LLM応答や評価結果はこの前処理キャッシュで共有しない。従来の「不足ファイル」モードはファイルの存在による判定であり、入力・条件の一致を保証しない。

評価5の査読修正版は既定出力が `5_pattern_quality_reviewer_fixed`（room表現は `_room` 付き）で、既存結果への上書きを拒否する。モデル比較は新出力を優先して、有効/N/A run数と理由を表示し、新出力がなければlegacy結果を読む。比較可能pair=0の新率は空欄/N/A、旧率0はlegacyとして区別する。LLM再生成なしの再集計には[評価5の専用入口](../evaluations/evaluation_5_adl_correspondence.md)を使い、一括生成ステップは実行しない。

### 実行中の確認と復旧

「実行管理」は約4秒ごとに保存記録を読み直します。別評価に切り替えたり、ブラウザを読み直したりしても、ディスクに保存された実行記録を表示できます。進捗の分母は正式生成では要求数、一括実行では工程数です。

- **正式生成を中断する**場合は「中断を要求」を押します。新規送信を止め、送信済みの応答の保存を待ちます。同じ実験条件の評価画面から再開できます。
- **前処理・互換手順の一括実行を中断する**場合は、現在の子CLIにも停止信号を送ります。途中の成果物が残る場合があるため、ログと保存先を確認してから再開します。
- **一部失敗・配送状態不明**の場合は、詳細の失敗・pending件数とログを確認します。全要求が処理済みでも、失敗や未確認要求がある状態は正常完了と区別します。空配列は正常に保存された空結果として扱います。
- **時間・費用**の応答時間は、保存されたAPI応答の合計と平均です。実行の経過時間は開始から現在または終了までの長さです。並列実行では値が異なります。usageがない試行は件数を表示し、費用は記録済みusageに基づく参考額です。


## 共通設定

| 項目 | 説明 |
|---|---|
| 評価 | 評価4〜10を選択する。APIテストは「研究ツール」から開く。 |
| 実行LLMモデル | GPT-6.2 Sol（`us.openai.gpt-6.2-sol`）を既定とし、Claude Opus 5.5（`us.anthropic.claude-opus-5-5`）も選択できる。モデルIDはユーザー提供値で、利用権限・モデル仕様・料金は未確認。生成・評価のモデル別成果物は `output/<model>/` と `results/<model>/` に分離する。旧モデル向け正式releaseや旧LLM応答を新モデルの正式成果物として使用しない。 |
| Python実行方法 | READMEの既定に合わせて `uv run python` を既定にしています。`.app` / `start_dashboard.command` 起動時は `uv` の絶対パスを子プロセスにも引き継ぐため、テスト実行でも `uv` を見失いません。 |
| run名 | ログディレクトリ名に使います。CLI引数には渡しません。 |
| チャタリング除去時間（秒） | 代表状態・状態遷移ネットワーク作成時の遅延OFF窓幅。既定は `5` 秒で、`0` は無効。評価4〜7と評価10の前段CLIへ渡す。 |
| 実行プレビューのみ（dry-run） | 互換手順ではコマンドを記録する。正式経路では送信と採点を無効にする。 |

モデル選択は、画面が起動する子プロセスにだけ `LLM_PROVIDER` とモデルIDを渡します。リポジトリ直下の `.env` は変更しません。Bedrockモデルでは `.env` または通常のAWS認証チェーンに有効なAWS認証情報とリージョンを、Geminiでは `GEMINI_API_KEY` をあらかじめ設定してください。GPT-6.2 SolとClaude Opus 5.5では従来の正式生成条件に合わせて任意の `temperature` を送らず、サービス既定値を使います。両モデルの設定・対応可否、料金、アカウント利用権限は実APIでは検証していません。料金が未登録のモデルのコスト見積もりは停止します。画面上の入力JSON・中間出力・ログの既定値は `output/<model>/`、LLM出力と評価結果の既定値は `results/<model>/` へ切り替わります。

評価5・6・8・10の正式経路は、検証済みの評価7選定条件を参照します。評価4と旧モデルの互換手順には従来の既定値が残っています。

`seed` や `overwrite` は対象CLIに実在する引数がないため、UI項目として追加していません。

チャタリング除去時間を変更しても既存成果物のファイル名は変わらない。既存条件を別の秒数で作り直す場合は「全ステップを再実行」を使うか、入力・出力パスを条件別に分ける。評価8は既存の評価6詳細CSV、提案手法JSON、state seriesを読む後段分析なので、この値を再適用しない。評価8では入力成果物を生成したときの値と合わせる。

## 評価4のステップ

参照ドキュメント: `docs/evaluations/evaluation_4_labeled_casas_adl.md`

1. 代表状態・状態遷移ネットワークを作成  
   `scripts/run_build_network_from_labeled_casas.py` を実行します。入力は `--labeled-casas`, `--sensor-map`, `--days`, `--n-states`, `--hamming-threshold`, `--smoothing-window-sec` です。

2. 提案手法LLMパターンを抽出  
   `scripts/run_llm_extraction.py` を実行します。APIキーを使う重い処理です。

3. 評価4を実行  
   `scripts/evaluate_adl_labels.py` を実行します。主な出力は `pattern_occurrences.csv`, `pattern_adl_mapping.csv`, `filtered_predictions.csv`, `adl_metrics_iou_*.csv`, `boundary_metrics_iou_*.csv`, `adl_interval_hit_metrics.csv`, `evaluation_summary.json`, `state_series.csv` です。

## 評価5のステップ

参照ドキュメント: `docs/evaluations/evaluation_5_adl_correspondence.md`

1. 代表状態・状態遷移ネットワークを作成  
   `scripts/run_build_network_from_labeled_casas.py` を評価5条件で実行します。`state/aruba_{K}_{hamming}_{days}days.txt` と `picture/aruba_{K}_{hamming}_{days}days/state_transition_all.json` を作成します。

2. 提案手法LLM出力を生成  
   `scripts/run_llm_extraction.py` を実行し、評価5で使う proposed JSON を作成します。APIキーを使う重い処理です。

3. 評価5用 `state_series_220days.csv` を作成
   `scripts/evaluate_adl_labels.py` を `--state-series-preprocessing network-equivalent --smoothing-window-sec 5 --state-series-days 220 --state-series-only` で実行し、抽出側と同じ1秒粒度化、遅延OFF平滑化、固定代表状態写像、同一状態圧縮を適用した評価5専用の中間出力 `output/<model>/5_adl_evaluation_15_0_154days_fixed/state_series_220days.csv` を作成します。K、ハミング距離、代表状態の構築日数を変えた場合は、それらを含む別ディレクトリを使います。

4. 評価5を実行  
   抽出時と同じ1秒粒度化・遅延OFF・代表状態写像・同一状態圧縮で評価用state seriesを作成し、`scripts/evaluate_adl_correspondence.py` を実行します。代表状態定義から算出するlow-information ratioは診断値であり、UsefulとContextlessには使用しません。主な出力は `evaluation5_summary_by_method.csv`, `evaluation5_summary_by_method_by_run.csv`, `evaluation5_pattern_details.csv`, `evaluation5_summary.json` です。

変更可能な主な引数は、run数、train/test split、grounded/useless閾値、assigned ADL閾値、FP-Growth設定、transition_probability設定、baseline cache設定、fragmentation閾値、Other状態・Other ADLの扱いです。low-information閾値はCLI互換のため受理されますが無視され、診断用ratioだけが保存されます。評価5画面の `runs` は既定で5です。`runs=5` にすると、`run_llm_extraction.py --runs 5` で提案手法JSONを5回分作成し、評価本体も `--runs 5` で `evaluation5_summary_by_method.csv` に平均と標準偏差、`evaluation5_summary_by_method_by_run.csv` にrun別summaryを出力します。frequency / rule / FP-Growth / transition_probability はrun非依存のため最初の評価runだけで評価し、2回目以降は提案手法だけを評価します。FP-Growth / transition_probability の生成済みパターンは、既定で `output/<model>/5_adl_correspondence_baselines_fixed/` に保存して再利用します。複数run用テンプレート欄では、評価に使うrun別LLM JSONの存在確認も表示します。

結果タブでは `evaluation5_summary_by_method.csv` を選ぶと、`useful_non_redundant_pattern_rate`, `fragmentation_rate`, `contextless_useless_rate` を手法別に表示・グラフ化できます。`evaluation5_summary_by_method_by_run.csv` ではrunごとの対象数、比較可能pair数、比較可能な子パターン数、Fragmentationのばらつきを確認できます。`evaluation5_pattern_details.csv` では各パターンの `run`, `is_adl_grounded`, `is_low_information`, `is_contextless_useless`, `is_fragmented`, `comparable_fragment_parent_ids`, `fragment_parent_ids`, `is_useful_non_redundant` を確認できます。

## 評価6のステップ

参照ドキュメント: `docs/evaluations/evaluation_6_adl_interpretation_set.md`

1. 14日版の代表状態・状態遷移ネットワークを作成
   `scripts/run_build_network_from_labeled_casas.py --days 14` を実行します。

2. 提案手法LLM出力を生成  
   `scripts/run_llm_extraction.py --days 14` を実行します。`--runs` で複数runを生成できます。

3. 評価6用 `state_series.csv` を作成  
   `scripts/evaluate_adl_labels.py --state-series-preprocessing network-equivalent` で、先頭14日から作成した代表状態定義を固定し、network構築と同じ遅延OFF平滑化で全220日を写像した比較用の照合系列を `output/<model>/6_adl_evaluation_aruba_individual_10_2_14days/state_series.csv` へ保存します。`--state-series-days` は指定しません。`14days` は抽出・LLM入力条件であり、照合期間は全220日です。部屋統合を選んだ場合だけ既存互換の `aruba_` 名を使います。

4. LLM単独ベースラインを生成  
   既定では `scripts/run_direct_log_baseline.py --log-days 14 --llm-only-time-mode split --extract-only` を実行します。既存の Morning / Daytime / Night / Midnight ごとに代表状態系列を分け、各時間帯を独立してLLMへ入力します。画面の「LLM-only input」で `Split by time period (default)` またはIoT2026再現用の `Legacy unsplit` を選べます。

5. 評価6の手法間比較を実行  
   `scripts/evaluate_6_compare_adl_interpretation_set.py` をholdout（Day 155–220）で実行します。split選択時は両手法を `sequence × time_period` 単位で評価し、LLM-onlyの出現検索もpattern自身の時間帯だけに制限します。主な出力は `evaluation6_method_comparison.csv`, `evaluation6_method_comparison_by_run.csv`, `evaluation6_llm_usage_comparison.csv`, `evaluation6_pattern_set_details_by_method.csv`, `evaluation6_by_*_by_method.csv`, `evaluation6_comparison_summary.json` です。

Evaluation 7のbest-condition manifestを指定した場合、DashboardはK/h・sensor representation・期間境界の手入力がmanifestと一致することを確認し、比較・生成の成果物パスはmanifest条件のcanonical pathへ解決する。不一致のK/hや表現はコマンド実行前に停止する。Strict Ablationでは、選定済みGPT-5.6 Sol manifestをClaude Fable 5など別の生成モデルの条件ソースとして選べる。この場合も生成・state series・Strict結果は選択した生成モデルの名前空間に保存し、manifest出所をmetadataへ残す。Strictトラックの画面はstate table/STN確認、state series作成、LLM生成、holdout採点の順に表示する。「不足ファイル生成のみ」は指定した全runについて両手法の`run_<N>.json`を確認し、不足runを生成する。採点は「不足ファイル生成 + 評価本体」または個別ステップで実行する。

評価6・7画面では旧sentinelラベルの選択欄を表示しない。`no_occurrence`, `no_adl_overlap`, `prediction missing`, `unknown` は評価ロジックで固定された別状態であり、conditional/end-to-end指標とcoverage/rateへ一貫して反映される。旧CLI引数は既存コマンドとの互換性のため受理されるが、アプリが新規生成するコマンドには付与しない。

アプリの標準条件は、評価7の選定結果に合わせて代表状態数 `K=10`、ハミング距離閾値 `2` です。個別センサ既定の中間出力には `output/<model>/6_adl_evaluation_aruba_individual_10_2_14days/` を使い、Kやハミング距離を変えた場合も `output/<model>/6_adl_evaluation_aruba_individual_{K}_{hamming}_{days}days/` を使います。部屋統合を選んだ場合だけ既存互換の `aruba_` 名を使います。

## GPT-6.2 Solの評価7選定の引き継ぎ

GPT-6.2 SolまたはClaude Opus 5.5の評価5・6・8・10画面では、GPT-6.2 Solの正式評価7の選定manifestと完了記録を凍結ソースから検証する。
選定済みK/hを評価5・6・8の初期値にし、評価6・10には検証済みmanifestのパスを初期表示する。検証できない場合は旧値にフォールバックせず停止する。
評価9のHestiaは独立した事前固定条件を使用する。
各評価の正式経路は評価・モデル別の凍結releaseと保存先を用意する。評価5・6・8・10のOpus protocolはそれぞれ `configs/evaluation5_opus55.json`、`evaluation6_opus55.json`、`evaluation8_opus55.json`、`evaluation10_opus55.json` に固定され、Solのreleaseと契約を共有しない。

評価7はGPT-6.2 SolとClaude Opus 5.5のどちらも選択できる。Opus版は28条件×5 run×4時間帯の560要求を生成・保存する参考実験であり、評価7本体やK/h選定を起動しない。評価5・6・8・9・10はGPT-6.2 Solの正式manifestをK/hの唯一の選定元として検証し、評価9は既存の専用releaseを使う。

評価5・8の「154日・提案手法のパターン生成」では、評価・モデル別releaseの作成、154日入力の準備または検証済み入力の再利用、20要求の契約作成とdry-runを行う。生成は1〜4並列を選択し、既定は1並列とする。明示的な送信許可とrelease IDの確認を必要とする。停止は新規送信を止め、進行中の応答の保存を待つ。生成開始では評価・採点を実行しない。生成完了後は評価5または評価8の「評価・採点のみを実行」で、保存済みrunを検証して採点する。

評価6の「14日・Full LLM単独のパターン生成」では、GPT-6.2 Solの親releaseによる選定と14日入力を検証し、20要求の契約を準備する。「14日・Strictのパターン生成」は同じ選定入力から両手法の40要求を準備する。Opusは独立した評価6 release・契約・保存先を使う。dry-runはCountTokensを使わず契約と入力を照合する。生成は1〜4並列を選択し、既定は1並列とする。明示的な送信許可とrelease IDの確認を必要とする。

評価10の「SwitchBotのパターン生成」では、既存snapshotの前処理を再構築して検証する。互換性とハッシュを確認できる場合は別releaseの検証記録を再利用できる。20要求の契約を作成し、1〜4並列で生成する。既定は1並列で、送信には明示的な許可とrelease IDの確認を必要とする。OpusはGPT-6.2 Sol選定を検証した独立releaseを使う。評価・採点は実行しない。

下流生成の並列処理はrun・時間帯ごとの独立要求を送信し、各応答を永続台帳へ保存した後、従来の生成処理がrun別ファイルを順次組み立てる。Strictは手法ごとに要求を処理する。中断や重大異常では新規割り当てを止め、送信中の要求の応答保存を待つ。再開前に送信状態不明のpending、契約、保存済み応答とcheckpointを検証する。

評価5・6・8・10の生成欄では、選択したrelease・生成契約・要求一覧を照合し、準備済みなら再準備不要と表示する。進捗バーは保存済み応答とpendingから約4秒ごとに更新し、run出力の完了記録も確認する。生成開始・再開時は送信許可のチェックとrelease ID末尾8文字を入力し、「パターン生成のみを開始・再開」を押す。入力欄だけを個別に送信する操作は不要である。

同じ下流releaseでは生成・契約準備・dry-runが同じロックを使用する。処理中に別の操作が競合した場合は、進行中の処理を継続し、画面に競合を表示する。

## 保存済みパターンの採点

評価5・6 Full/Strict・7・8・9・10の正式画面には、保存済み成果物の採点専用ボタンがある。CLIの引数、完了記録、評価ごとの不足条件は[オフライン採点の手順](offline_scoring_guard.md)を参照する。

評価5は別工程で作成した共用baseline manifestを表示する。評価9では同一releaseのfrequency完了記録が72件揃うと、比較採点を選べる。ボタンの動作は保存済み入力の検証と採点に限定する。

Opus評価5の専用パターンが未完了の場合、同じ凍結コードで完了した評価8の154日パターンがあれば参照先を表示する。採点CLIが両releaseの計画・実入力と元応答を照合し、評価5の保存先に結果を書く。

## 評価7のステップ

### OpusのK=15・h=0を優先生成する

1. 「評価7」でClaude Opus 5.5を選び、「実験条件の詳細」で優先条件に対応した凍結releaseを選ぶ。「生成する条件」で「K=15、h=0のみ（20要求）」を選ぶ。
2. 「保存記録の再検証」から「オフラインで検証」を押し、20要求の計画と保存済み台帳の件数を確認する。ここまでの操作にはAPI送信がない。
3. 実際に生成を許可した回に、送信許可をチェックし、表示されたrelease末尾8文字を入力して「パターン生成のみを開始・再開」を押す。保存先はその評価7 release内のK=15、h=0条件。
4. 完了後は「評価6」でClaude Opus 5.5と「Full」を選び、既存のLLM-onlyが完了したreleaseを選ぶ。「Full提案手法の評価7 release」で手順1と同じreleaseを選び、「評価・採点のみを実行」を押す。正式値には既定の実観測終端を使う。
5. 残りを生成するときは、評価7で手順1と同じreleaseを選び、「全28条件を開始・再開」を選ぶ。優先条件の20応答と5 runの完了を検証して再利用し、残り27条件は540要求。正式K・hの選定元はSolのまま。

### GPT-6.2 Solの正式パターン生成

既存の `master-research-dashboard.app` を開き、評価7と GPT-6.2 Sol を選ぶ。
「実行準備をする」は、以前の未送信評価7入力から状態表28件、状態系列28件、STN112件をコピーする。
元データ、センサマップ、前処理コード、入力ハッシュ、復元したプロンプトと旧要求を照合し、差異がある場合は理由を表示する。
新releaseはコミット済みソースのコピーとPython環境情報を固定し、`artifacts/evaluation7_gpt62_sol/<release-id>/` に保存する。
保存場所に含まれるパスは生成契約にも記録するため、準備後のディレクトリは移動しない。
通常起動はBedrock送信無効。準備・検証とdry-runでは推論やCountTokensを使用しない。

正式生成では、条件の一覧、並列数（1〜4、既定1）、検証結果、保存先、費用を確認する。
有料送信の許可を選び、release ID末尾8文字を入力して「パターン生成のみを開始・再開」を押す。
Webは凍結ソースの生成専用バッチを独立プロセスとして起動する。各workerは別のK/h条件を担当し、runと時間帯は条件内で順次処理する。
同時に実行できる正式releaseは1つで、同じreleaseの複数タブからの起動もロックで防ぐ。
画面の「従来の実験・互換手順」から従来の設定と操作を開ける。
正式生成専用バッチは採点、集計、K/h選定や後続生成を起動しない。

進捗は保存済み送信台帳から読み直すため、ブラウザの切断や再読み込み後も確認できる。
「安全に中断」は新規の送信割り当てを止め、送信済みの応答を可能な限り保存する。
AWS側のキャンセルを保証する操作ではない。再開時は元応答、チェックポイント、成功・失敗記録とpendingを照合する。
配送不明のpendingで停止した場合は、台帳を残したまま原因を調査する。
料金は変更可能なBedrock US Geo標準単価と保存済みusageによる参考額で、レートは入力272,000 tokens超で切り替える。
任意の概算停止額は次の送信を止める判断に使う。並列の処理中要求、usage欠損、キャッシュを含む請求額との差がある。
初期値は [AWSのGPT-6.2 Solモデルカード](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-6-2-sol.html) を参照。

### 正式生成後の評価7本体

正式生成の560要求が正常完了したreleaseを選び、「評価・採点のみを実行してK・hを選定」を押す。
評価は凍結済み評価CLIと生成時の状態系列・run成果物を使用し、全28条件×5 runをDay 15–154のvalidationで比較する。
release、保存済み応答、全時間帯の完了、および入力hashを開始前に検証する。LLM APIは呼び出さない。
dry-run中は評価を開始しない。評価はバックグラウンドで動作し、終了時に選定manifestと正式完了記録を保存する。
結果とログは画面に表示する。部分出力が残っている場合は再実行を停止し、ログを確認する。
評価7の選定manifestはreleaseの凍結ソース内の `results/gpt-6.2-sol/evaluation7_gpt62_sol_v1/7_param_search_14d_5runs_individual_holdout/` に保存される。
後続評価に渡すmanifestとその正式releaseは画面に表示されるものを使用する。後続の正式生成・評価環境は別途準備する。

### 従来の評価7ステップ


参照ドキュメント: `docs/evaluations/evaluation_7_parameter_sensitivity_adl_interpretation.md`

1. 条件別の代表状態・状態遷移ネットワークを作成  
   `scripts/run_build_network_from_labeled_casas.py` を条件ごとに実行します。`state/aruba_{K}_{hamming}_{days}days.txt` や `picture/aruba_{K}_{hamming}_{days}days/state_transition_all.json` がない場合に使います。

2. 条件別の提案手法LLM run 1--5を生成
   `scripts/run_llm_extraction.py --runs 5` を条件ごとに実行します。正式条件は14日、K=`10,15,20,25,30,35,40`、hamming=`0,1,2,3` の全28条件です。

3. 条件別の `state_series.csv` を作成  
   `scripts/evaluate_adl_labels.py --write-state-series --state-series-preprocessing network-equivalent` を、network構築と同じ平滑化値で条件ごとに実行します。固定した14日版state tableを全220日に適用し、Day 15–154だけを評価7のK,h選択に使います。個別センサ既定では `output/<model>/6_adl_evaluation_aruba_individual_{K}_{hamming}_{days}days/state_series.csv` がない場合に使います。

4. 全28条件をrun 1--5で評価
   `scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py --days 14 --runs 5 --split-mode holdout` を実行し、Day 15–154の各条件の平均と標準偏差から最適条件を選びます。

主な出力は `evaluation7_condition_summary.csv`, `evaluation7_condition_summary_by_run.csv`, `evaluation7_pattern_set_details.csv`, `evaluation7_by_pred_label.csv`, `evaluation7_by_true_label.csv`, `evaluation7_by_time_band.csv`, `evaluation7_summary.json` です。

Streamlit画面は正式条件（14日・全28条件・各5 run）を固定で表示する。一括実行の「不足ファイル生成 + 評価本体」は、条件ごとの不足runだけを生成して全条件を5回平均する。個別センサ既定の新しい結果は `results/<model>/7_param_search_14d_5runs_individual_holdout/` に保存し、旧30日・二段階探索の成果物を上書きしない。

## APIテスト

サイドバーの「評価・テストを選択」で `APIテスト` を選ぶ。任意の正式K/h条件・1時間帯（既定: `K=10, hamming=2, Morning`）を選び、明示許可後に**実APIを1回だけ**呼び出せます。通常抽出と同じプロンプトとLLM adapterを使うが、retryやcheckpoint再利用は行わず、JSON配列・4必須キー・許可ADLラベル・系列長の厳密な契約を検証します。結果は `results/<model>/api_smoke_tests/` に分離され、評価4〜10の入力・checkpoint・集計には使いません。

## 評価8のステップ

参照ドキュメント: `docs/evaluations/evaluation_8_frequency_stratified_adl_consistency.md`

評価8ではラジオボタンで「154日: 提案手法のみ」（既定）または「14日: 提案手法 vs LLM単独ベースライン」を選択して実行する。代表状態数K（既定10）、ハミング距離閾値（既定2）、runs（既定5）を変更できる。旧モデルの14日比較をK=10、h=2、14日で選ぶと、個別センサの既存Full-pipeline評価6詳細CSV `results/<model>/6_adl_match_individual_holdout_test_direct_time_split/evaluation6_pattern_set_details_by_method.csv` と対応する `output/<model>/6_adl_evaluation_aruba_individual_10_2_14days/state_series.csv` を既定として入力する。新モデルまたは他条件では入力欄を空にし、選定条件に対応する評価6詳細CSVとstate-seriesを明示指定する。154日scopeのstate-series既定パスには画面のK/hを反映する。頻度帯方式は選択式ではなく、三分位と固定回数帯を一度のコマンドで両方実行する。各pattern ID自身の出現だけを取得し、同じ物理区間を一意化した後の件数からrunごとに帯を再割当てする。比較scopeでも評価6詳細CSVの旧出現数をそのまま使わず、画面で指定した同条件のstate-series CSVからown-ID出現数を再構築する。入力評価は重複実行せず、同じ評価レコードから2方式を集計し、指定したoutput directoryの `tertile/` と `fixed/` に分けて保存する。固定帯の下限（既定`0,1,10,100,1000,10000`）は変更できる。154日・提案手法のみの`fixed/`には、帯別の平均パターン数分布とPrecision / Recall / F1図も保存できる。修正版の標準出力先は `results/<model>/8_proposed_own_id_fixed/` と `results/<model>/8_vs_llm_own_id_fixed/` で、run別CSV、修正前後件数、重複監査、重み総和検証を保存する。

## 評価10のステップ

参照ドキュメント: `docs/evaluations/evaluation_10_switchbot_holdout.md`

1. `events.csv` と `manifest.json` を検証し、前半trainだけで代表状態表、時間帯別network、frequencyパターンを生成する。
2. API許可時だけ、train側networkから既存提案手法のLLMパターンを抽出する。
3. 固定した状態表で後半testを採点し、再出現割合、日単位再現率、遷移被覆率を出力する。

互換手順の一括実行でも、LLM APIは送信を許可した場合だけ呼ぶ。GPT-6.2 Solの正式経路は、凍結ソースで検証したGPT-6.2 Solの評価7選定を引き継ぐ。旧モデルの互換設定は旧選定記録を使用する。前処理の期待出力が揃っている場合、「不足ファイル生成 + 評価本体」はステップ1を再実行せず、LLM抽出から再開する。入力hashまたはこのmanifestのhashが準備時から変わっている場合、後段CLIは停止する。

Claude Fable 5では、評価9の「本実験」と「期間感度評価」を選んだとき、画面はそれぞれ現在のhash付き中間成果物・集計先を初期表示する。評価10も現在のSwitchBot snapshotの正式namespaceを初期表示する。これらは再開用の既存成果物であり、別のモデル・snapshot・実験条件へ切り替える場合は対応する別ディレクトリを明示する。

評価10は、現在のsnapshotにある前処理、完了済みLLM run、時間帯checkpointの件数を画面に表示する。入力欄が変更されていた場合は **現在のsnapshotの既存成果物パスへ戻す** で、既定の中間成果物・集計先を一度に復元できる。集計CSV/JSONは5 runが揃うまで作成されない。既存の5 runを同じ検証済み前処理で再集計する場合だけ、**既存の評価10集計CSV/JSONを上書きする** を明示してステップ3を実行できる。この操作は集計CSV/JSONだけを置き換え、LLM JSON・checkpoint・前処理には触れず、APIも呼ばない。

## ログとコマンド履歴

ログは以下に保存されます。

```text
output/<model>/logs/evaluation_dashboard/
```

各ステップのログはrun名付きのサブディレクトリに保存されます。一括実行では `{run名}_batch` のログディレクトリに、実行したコマンドを番号付きログで保存します。同じディレクトリの `batch_plan.json` は開始時点で固定したコマンド・入力・出力先、`batch_status.json` は実行中ステップと完了数を記録します。正式処理の開始・終了記録は `output/dashboard_activity/` に保存します。コマンド履歴は `output/<model>/logs/evaluation_dashboard/command_history.jsonl` に追記されます。

## 結果表示と過去run比較

「結果」の「評価結果」画面では、既存の `results/<model>/` と、アプリの候補パターンに一致する一部の評価6中間 `output/<model>/` からCSV/JSONを検出します。標準条件の中間ディレクトリが候補に含まれない場合は、入力欄で直接指定します。

- CSVは `st.dataframe` で表示します。
- CSVは「表示するカラム」で、見たい列だけに絞り込めます。
- JSONは整形表示します。表示中のCSV・JSON・図は「表示中の結果をダウンロード」から保存できます。
- `method` と F1 / precision / recall / Jaccard などの列があるCSVは棒グラフ表示できます。
- 「複数runの詳細」で同じ種類のCSVを選び、ファイルごとにテーブルを確認できます。
- 「実験条件・出所」を開くと、結果のパスと、同じディレクトリに保存された設定・由来情報を確認できます。
- 評価4、評価5、評価6、評価7、評価8の各READMEにある「結果の読み方」に合わせて、見るべきファイル順と読み方を結果タブ内に表示します。
- 表示ファイルのプルダウンは、READMEで推奨している確認順を優先して並べます。
- `results/gpt-5.6-sol/reviewer_response/<run>/` に査読対応版の統合summaryがある場合は、「既存の比較資料」に現在選択中の評価だけの表、生成済み図、数値に紐づく箇条書き考察を表示する。ここは既存成果物の読み取り専用であり、LLM APIやパターン生成は実行しない。
- 評価5、6、8、9、10では、新モデルまたは旧モデルの組を選んで集計CSVを表示できる。CSVの出所・release・実験条件の一致はこの表示では検証しないため、比較前に確認する。評価7の条件選定結果は選定元とvalidation条件を確認して個別に参照する。評価間で分母・期間・正解の有無が異なるため、アプリはモデルの総合順位を出さない。

## トラブルシューティング

| 症状 | 確認点 |
|---|---|
| `streamlit` が見つからない | `uv sync` 後に `uv run streamlit run app/streamlit_app.py` を使う。 |
| 入力ファイルがmissingになる | 前段ステップが未実行か、K / hamming / days の条件が入力ファイル名とずれていないか確認する。従来の評価7の互換手順では `skip-missing-conditions` を利用できる。正式経路は全条件の完了が必要。 |
| LLM抽出で失敗する | 正式releaseの試行管理では初回を含め最大2回で、SDK内部の自動再送は無効。配送状態が不明な場合はpendingを残して停止し、自動再送しない。形式違反は保存し、自動再生成しない。[送信回数管理](../research/bedrock_attempt_management.md)を参照。外部APIは明示的に許可されるまで使用しない。 |
| 評価5/6でrunが足りない | `--runs` と実在するJSON数を揃えるか、`skip-missing-runs` を有効化する。 |
| CLIでは動くが画面では動かない | コマンドプレビューをコピーし、同じworking directoryで実行して差分を見る。 |

## 既存CLIとの関係

評価4〜10は既存CLIを呼び出します。従来通り以下のようなコマンド実行も可能です。

```bash
uv run python scripts/evaluate_adl_labels.py --help
uv run python scripts/evaluate_adl_correspondence.py --help
uv run python scripts/evaluate_6_compare_adl_interpretation_set.py --help
uv run python scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py --help
uv run python scripts/evaluate_8_frequency_stratified_adl_consistency.py --help
```

## 評価9のステップ

[評価9の手順と指標](../evaluations/evaluation_9_hestia.md) を参照。`scripts/evaluate_9_hestia.py` で生成、前処理、頻度対照、LLM予算表示／抽出、採点を順に実行する。共通の平滑化設定は使わず、実験計画の設定を使う。API許可は既定OFF。評価9の一括実行は既存出力があっても各前段をCLIへ渡してhash検証・再利用する。結果は `results/<model>/9_hestia/<実験名>/evaluation9_summary.csv` と `.json`。

設定画面の **3住宅のつながり** では、compact / corridor / branched の部屋と接続を横並びで確認できる。線のラベルはHestiaが生成するドアセンサーIDと移動時間を表す。base / large variability は住宅構造を変えず、行動の揺らぎだけを変える。

評価9の **実験プリセット** はPilot、本実験・小規模確認、本実験、期間感度評価を選べる。既存planを直接読み、seed一覧とLLM run数だけをGUIで上書きする。本実験は6条件・train 14日/test 7日で、Aruba正式評価と同じ14日間の履歴から系列を生成する。小規模確認は`noise_free.yaml`の6条件・14日/7日・その他全設定を維持し、seed=[11]、LLM 1反復、専用の`full_smoke`出力を既定とするため、fresh推定は24 API callsである。期間感度は同一35日rawログから3/7/14/28日trainと共通7日testを派生し、14日をbaselineとしてpaired差分を出す。raw生成18 run、LLM対象72 window、fresh推定864 callsである。期間感度を選ぶと **期間ごとの並列数**（既定4）が表示され、raw生成と最終集計は直列、prepare・頻度対照・LLM抽出は期間ごとに並列で実行する。API利用時は同時リクエスト数も増えるため、利用枠に応じて並列数を下げられる。確定した全項目は`output/<model>/logs/evaluation_dashboard/evaluation9_plans/`へ内容hash付きeffective planとして保存され、生成ステップはsource planではなくこのファイルを使う。画面にはHestia生成run数と、4時間帯・期間数を掛けたfresh API呼び出し推定、parse retry込み上限を表示する。API許可は従来どおり既定OFFである。

既存`experiment.json`とeffective plan、または既存`prepared.json`と現在の研究コード／設定の指紋が一致しない場合は実行前に停止する。新しい出力先にはeffective plan hashに加えて現在の研究コード指紋も付与するため、同じplanでコード更新後に前回失敗した出力先を再選択しない。明示確認後に既存の生成・集計ディレクトリを`output/<model>/logs/evaluation_dashboard/evaluation9_backups/`へ退避して同じパスを再利用することもできる。後者もhash検証は回避せず、元パスを空にしてから再生成する。

## Hestia Studio

上部の **Hestia Studio** タブはStreamlit Components v2として同じページ内に直接描画される。Studio用サーバー、別ポート、iframe、起動・停止操作はない。Studio内の住宅タブで compact / corridor / branched の評価9 base住宅を切り替える。3住宅は初期データとして先読みされ、住宅ごとの未保存編集はページを開いている間保持される。ブラウザまたはStreamlitページを再読み込みする前にはYAML保存する。

部屋・デバイスのドラッグ、リサイズ、入力途中の更新はJavaScript側で処理する。Pythonへ同期するのは、少し間を置いた編集状態の保存と、検証・読込・保存・export・シミュレーション実行の明示操作だけである。これらの操作はHTTP APIを経由せず、Hestiaの共通`StudioService`から既存の`Scenario`、`load_scenario`、`SimulationEngine`を直接呼び出す。

Studio内では、部屋のドラッグ・リサイズ、接続の追加・削除と移動時間、センサー／デバイスの追加・削除・所属部屋・表示位置を編集できる。所属部屋や種類はシミュレーション設定、部屋内のアイコン座標は表示専用の `editor_layout` である。編集内容はStudio上部の **YAML保存** から `Hestia/scenarios/` に保存する。

間取り画面の **論文用SVG** / **論文用PNG** から、現在の住宅を白背景の図として保存できる。図には部屋、接続、移動時間、ドアセンサーID、センサー／デバイスID、凡例を含み、ホーム設定の表示名を図タイトルに使う。SVGは拡大可能なベクター、PNGは3200 × 2000 pxである。図は論文で住宅構造を説明するための可視化であり、評価9のground truthや検出器入力ではない。

論文用図の部屋名は表示名だけとし、内部ID（例: `Bedroom`に対する`bedroom`）を重複表示しない。機器は種類を18 px、ログ照合用IDを14 pxの二段で示す。プリセットのID接頭辞は `M_`＝人感センサー、`D_`＝ドアセンサー、`L_`＝照明で、図と画面に説明を付ける。種類は接頭辞から推測せずScenarioのdevice typeを使うため、独自IDでも正しい種類を表示する。内部IDや配置・シミュレーション設定自体は変更しない。

Studio保存ファイルは通常のHestiaカスタムシナリオであり、評価9の `noise_free.yaml` やexperiment生成処理へ自動的には組み込まれない。評価9の研究条件・gold・train/test分離を意図せず変更しないための分離である。シミュレーション結果は従来どおり `Hestia/outputs/studio/<run-name>/` に保存し、同名出力を上書きしない。

## 2026-10-29: Wake-up定義の移行

旧`wake-window-minutes`欄は無効化した。評価6 Full/Strict・7の生成コマンドでは`--label-mode nine`を明示し、Wake-upを両集合から除く。主睡眠終了の時点イベントはオフライン監査で独立採点する。旧10カテゴリ感度はCLIの`legacy10`だけで指定し、新10カテゴリの統合F1とは呼ばない。評価8 comparisonは入力detailsのラベル定義を継承するため、新9カテゴリの評価6detailsを別出力先へ用意する必要がある。旧成果物が自動で新GTへ移行することはない。[定義](../research/wakeup_event_definition.md)。

正式releaseの評価6生成では、選択した評価7 manifestをFullのLLM-only生成コマンドにも渡す。選定前は生成を開始しない。

改善前の課題、画面比較、検証の範囲は [UI・UX監査報告](dashboard-ui-audit.md) を参照。
