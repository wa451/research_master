# 論文Method・図・再現性情報の監査（2026-10-08）

対象は `iot2026_submission_ja/main_ja.tex`。実験・採点・LLM呼出し・pattern再生成は行わず、手法と保存成果物の説明だけを変更した。既存の結果、状態表、STN、prompt、生成処理には変更を加えていない。

## 現行実装との照合

- `configs/aruba_sensor_map_individual.json` はM001–M031とD001/D002/D004の34個を別々の列名に対応付ける。部屋単位の集約ではない。
- `src/behavior_pattern_mining/data/state_vectors.py`: event以上の最初のサンプルへ反映、sample-and-hold、初期値0、現在を含む過去5行のrolling max、連続同一ベクトルの圧縮。従来の本文「OFF後5秒保持」は厳密な実装説明ではないため、5サンプル窓の式へ置換した。コードは変更していない。
- `src/behavior_pattern_mining/visualization/state_transition_visualizer.py`: `create_state_vectors` の列順は変換後センサ名の辞書順。`extract_representative_states` は圧縮後出現数上位Kを抽出する。`main` は代表状態表を一度作り、`compute_transition_matrix_by_modes` で同じ表を各時間帯へ適用する。時間帯別に次元や状態IDを変更しない。
- `src/behavior_pattern_mining/states/state_mapping.py`: 完全一致、閾値内最近傍、同距離なら状態表の先頭側、範囲外はその他。
- `src/behavior_pattern_mining/network/transitions.py`: 自己連続を圧縮後、出発状態ごとの全出遷移数を分母に確率化。時間帯抽出後の不連続箇所を接続する既知問題は未修正。平均滞在時間も妥当な生活時間の例として引用しない。

## 具体例と図

例はSol Full run 1のP002、Morningの `状態7 → 状態3 → 状態9 → 状態1`。

- event列（07:00:00 M019 ON、07:00:10 M015 ON、07:00:20 M019 OFF、07:00:30 M015 OFF、他は0）は説明用に構成したものであり、実測エピソードでも新しい実験結果でもない。
- 実際の状態表では第14成分がKitchen_M015、第18成分がKitchen_M019。状態7=e18、状態3=e14+e18、状態9=e14、状態1=0。平滑化後の変化時刻は00、10、24、34秒。センサ名以上の用途は付与していない。
- 保存済みMorning STNの3エッジは0.387、0.284、0.443。これらは14日間の集計であり、説明用4 eventから求めた確率ではない。
- P002のMorning出力は「キッチン内での朝食準備と退出」、ADL集合 `[Meal]`。根拠を本文で要約し、朝食・退出は直接観測ではなくLLMの解釈仮説と明示した。連結したSTNパスだけでは実測エピソードの存在を保証しない。
- 旧図1は部屋名のログから直接LLMへ向かう比較矢印とSTNの概念図で、中間表現・共有状態表・時間帯・出力schemaを追えなかった。外部 `img/system.pdf` は保持し、本文内TikZの8段階図に置換した。評価処理を含めず、34次元・共通状態表・4時間帯・JSON・出力を示す。

具体例の保存ファイルとSHA-256:

| ファイル | SHA-256 |
| --- | --- |
| `state/aruba_individual_10_2_14days.txt` | `4f0dbf0ba3554db0a0de28d41d124b72835c53ac6815a793840be68aaee0607a` |
| `picture/aruba_individual_10_2_14days/state_transition_Morning.json` | `a92cdb96d200a018af464247a62c3546c3b3a0926675beb740111b22d5f49d5a` |
| `results/gpt-5.6-sol/aruba_individual_10_2_14days/llm_sequences_modes_10_2_14days_1.json` | `4e628013fe97419e278aa8b82b875abc57b9ff801474ab0c47a4c166ca7e50ff` |

## モデル・schemaの根拠

両モデルの以下の `model_metadata.json` を照合した。

- Full proposed: `results/<model>/aruba_individual_10_2_14days/`
- Full direct: `results/<model>/llm_direct_aruba_individual_10_2_14days_time_split/`
- Strict: `results/<model>/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/{proposed,llm_only}/`

provider=bedrock、region=us-east-2、model IDs=`us.openai.gpt-5.6-sol` / `us.anthropic.claude-fable-5`、max_tokens=8192、temperature=null。`llm/client.py` はnull温度を送信しない。run IDはseedではない。記録のないprovider既定値は補完しない。

Strictの両モデルのmanifestはindividual、K=10、h=2、generation_days=14、共通の4時間帯、runs_requested=5を記録。34次元という数値はmanifestだけからは得られず、実際の状態表ヘッダと設定ファイルを照合して確認した。状態表hashは上表と一致。Strict prompt hashは `998d9d8659a3c82db5d01472427e10dd39f400ba295aa3fa9700c8a974121ccd`。

Fullの時間帯別4キー応答と統合後の3キー保存形式、Strictの5キーschemaを付録で区別した。ADL語彙は10個で共通だが、Fullの20%重点化はStrictに適用しない。

## 公開ソースと非公開成果物を区別

`git ls-remote origin refs/heads/main` とremote treeで確認した公開先は `wa451/research_master`、commit `f449aa500aa423f2da5c410bc4bfac1bf5237bf2`。本文付録のすべての `repofile` リンクについて当該tree上の存在を検査した。

公開済み: 3 prompt、individual sensor map、前処理とSTNコード、構築/抽出/Strict実行スクリプト、`docs/evaluations/evaluation_6_adl_interpretation_set.md`。これは閲覧用snapshotであり全結果の生成commitという主張ではない。公開版はローカルの評価修正より前であることも明示した。

未公開: 具体例の状態表・STN・pattern、Strict manifest、Evaluation 7 best-condition manifest。存在しないGitHubリンクは作らず、ローカル相対パスと公開準備TODOを記載した。今回の文書commit自体もpushしていない。

## 検証・残るTODO

- 編集前HEAD（3a2eb25）と評価章の数値入り表行58行、F1 macro 8個の完全一致をassert。集計を再実行していない。
- `results/final_candidate/statistics_20261007/summary_metadata.json` の215入力・9出力のSHA-256と現物の一致を確認。出力hashのキーは同ディレクトリ基準の相対パスとして解決した。
- 保存済みP002の状態列・ADL集合・STNの3確率をassert。両モデルでFull各手法5 runの存在、Strict各手法5 runの4時間帯完了、manifestと現物の状態表・prompt hash一致を確認。
- LuaLaTeX（TeX Live 2026）で10ページにコンパイル成功。`reviewer_method_20261008/main_ja.pdf` へ別保存し、全10ページをPNG化して図・表・文字の重なりや欠けがないことを確認。未解決参照・引用0、Overfull 0。評価表は既存値のまま、新しい説明表の追加による表番号変更はLaTeX参照へ任せた。9ページから10ページへ増えたため、投稿版のページ制約への調整は別途必要。
- 内蔵エディタでソースを開く操作を行ったが、内蔵TectonicはHiraginoフォント読み取り権限の制約で失敗した。フォントや環境は変更せず、既存のLuaLaTeX環境で検証した。既存ACMテンプレートのkeywords/reference-format警告、フォント代替警告は残る。
- STN境界修正後は別タスクで生成条件・状態表・STN・LLM入力・patternを版管理し、例の確率とP002の解釈を新成果物に照合して差し替える。数値だけを推測で更新しない。共通34次元・共有状態表の説明も修正後コードで再確認する。
- 最終投稿前に、配布条件を確認した公開用manifest・入力要約・出力・hash一覧を準備し、論文・コード・結果の版を固定する。Fullの過去生成時promptを現行promptと同一だと断定しない（Strictと同等のrunごとのhash記録は未確認）。
- `docs/architecture/pipeline.md` に旧room map/Gemini/fragmentationゼロの記述が残るが、本文の現行仕様の根拠には採用せず、今回のMethod限定作業では修正しなかった。
