# 既知の不一致・未解決事項

2026-11-30のユーザー確認により、評価9の新規生成は評価7の検証済み選定と同じK=15/h=0を使用する。旧releaseはK=10/h=2のまま保持する。条件が異なる既存前処理・契約を新条件の成果物として使わない。
Claude Opus 5.5の評価7は参考生成のみとし、評価5・6・8・9・10のK/h選定authorityはGPT-6.2 Solの正式評価7 manifestに固定する。Opus評価7の出力から下流条件を選ぶことはできない。Opusの実API送信およびAWS上のモデル利用条件は未確認。

Hestiaの並列生成は新しい凍結releaseと、それに結び付いた入力・契約が必要。既存releaseや旧prepared記録を変更後のコードにそのまま流用しない。モデル利用条件や正式生成は未確認。

評価7の正式完了記録は評価10で入力・出力ハッシュとrun別選定を再検証する。採点開始前と終了後に入力ハッシュを照合する。照合時以外に変更され元に戻った場合や完了記録と全成果物の同時改変は検出できない。評価6 Full・Strictも正式実行時に評価7の完了記録を検証し、完了記録に入力・明細・集計のハッシュと手法別runを記録する。評価8の14日Full比較でも同記録を検証する。14日STNとstate seriesも同一状態表の準備記録を介して照合する。154日scopeと評価5では、同一元ログ・状態表からSTNとstate seriesを準備し、状態区間の一致と生成契約を検証する。

154日入力の照合では、STN側に連続する同一代表状態が分割されて現れる場合がある。隣接区間のみ結合して系列と比較する。実データの確認では結合後390,206区間が一致した。STNとstate series自体は変更していない。

2026-10-30の新規正式実験は[再生成protocol](regeneration_protocol_2026-10-30.md)を採用する。生成用commit・コード/設定/prompt/依存環境を凍結し、Full/Strict・評価7は全5 run×4時間帯の完了を必須にする。これは正式releaseを指定した実行に限る新しい集計前提であり、旧Fullの手法別欠損除外（KI-09）や過去結果を変更しない。Wake-upは生成時の起床後行動文脈と、主睡眠終了時点の補助診断を区別し、条件選定には9カテゴリ集合F1のみを使う。

この文書は、現在の実装・テスト・設定・既存文書を照合して見つかった、研究上または互換性上の判断が必要な不一致を記録する。ここに記す挙動は、意図した仕様として確定したものではない。修正する場合は、過去結果への影響を確認し、研究条件として採用する挙動を明示してから、実装・テスト・文書を同時に更新する。

| ID | 対象 | 現在観測される挙動 | 影響と必要な判断 | 主な確認箇所 |
|---|---|---|---|---|
| <a id="ki-01"></a>KI-01 | 共通の `h` | `configs/default.yaml` と一部の無引数実行は `h=1`、論文採用条件と一部の正式評価手順は `h=0` を使う。 | 無引数実行を論文結果の再現手順とみなせない。各評価の正式条件と共通既定値を統一するか、用途別に維持するかを決める。 | `configs/default.yaml`, `scripts/run_all.py`, `docs/research/paper_parameters.md` |
| <a id="ki-02"></a>KI-02 | 評価2のrun | **実装修正（2026-10-29）**: batchはrun IDを抽出入口へ明示し、生成契約を検証してrun別checkpointを再利用する。 | 旧成果物の独立性は未検証。新実装の修正を過去5 runの独立性の証拠としない。[確認](implementation_readiness_2026-10-29.md)。 | `src/behavior_pattern_mining/pipelines/llm_eval_batch.py`, `src/behavior_pattern_mining/llm/pattern_extractor.py` |
| <a id="ki-03"></a>KI-03 | 評価2の集計 | Excelにはrun別Precision/Recall/F1と平均が出力されるが、標準偏差や出力パターン数は出力されない。 | 文書上の研究要件に標準偏差を含めるか、現在の出力契約を正式とするかを決める。 | `src/behavior_pattern_mining/pipelines/llm_eval_batch.py` |
| <a id="ki-04"></a>KI-04 | 評価3・6のLLM-only写像 | **Resolved / 採用仕様（2026-09-26）**: direct-log/LLM-onlyは `map_vector_to_state` を再利用し、完全一致後に閾値内の最近傍Hamming写像、同距離はstate table順、範囲外は `その他` とする。h=0は完全一致のみで従来互換。評価6のsplitは時間帯分割後に写像済みの連続同一状態も圧縮し、提案ネットワークの自己遷移除去と揃える。legacyはIoT2026再現の1入力系列を維持する。この写像は評価3だけでなく、評価6のsplit/legacy LLM-only生成にも共通である。 | 提案法とLLM-onlyのK,h・state table・写像規則を揃える。過去のLLM-only成果物は旧完全一致写像またはsplitの写像後圧縮前であるため、正式比較には再生成が必要。テスト: `tests/test_direct_log_time_split.py`。 | `src/behavior_pattern_mining/llm/direct_log_extractor.py`, `src/behavior_pattern_mining/states/state_mapping.py` |
| <a id="ki-05"></a>KI-05 | 評価3の条件と集計 | 評価側の入力パスはK=15を固定し、頻度baselineはh=1を参照する。Excelはrun別行のみで平均行を持たない。 | 非既定K/hで異なる条件の成果物を比較し得る。可変条件の伝播方法と集計行の契約を決める。 | `src/behavior_pattern_mining/evaluation/direct_log.py`, `scripts/run_direct_log_baseline.py` |
| <a id="ki-06"></a>KI-06 | 評価6・7の状態系列 | **Resolved / 採用仕様（2026-09-26）**: 評価6・7の正式command builderは `network-equivalent` とnetwork構築と同一の遅延OFFsmoothing値を明示する。固定した14日版state tableを全220日へ適用し、holdoutでは評価7がDay 15–154、評価6がDay 155–220だけを採点する。`evaluate_adl_labels.py` 単体のevent-driven既定と `split-mode legacy` は互換用途として残す。 | 前処理が変わるため旧event-driven state seriesの指標・K,h選択は正式結果として再利用しない。テスト: `tests/test_dashboard_model_selection.py`, `tests/test_evaluation7_staged_workflow.py`。 | `app/command_builder.py`, `scripts/evaluate_adl_labels.py`, `src/behavior_pattern_mining/evaluation/adl.py` |
| <a id="ki-07"></a>KI-07 | 評価4の期間・分類、共通Wake-up GT | **H3実装更新（2026-10-29）**: [主睡眠終了イベント](wakeup_event_definition.md)を独立採点。評価6/7既定はWake-upなし9カテゴリ、旧30分proxyはlegacy10感度用。新10カテゴリ統合は未確定。評価4の既定splitなし・全期間照合は未変更。 | 旧GT採点値は保存済みpatternから別出力先へ再採点する。旧primary CSVを正本としない。評価4の位置付け・期間分離は未解決。STN境界の実装修正と未完了の結果移行はKI-17を参照。テスト: `tests/test_wake_up_ground_truth.py`。 | `src/behavior_pattern_mining/evaluation/adl.py`, `scripts/evaluate_6_strict_ablation.py`, `scripts/evaluate_adl_labels.py` |
| <a id="ki-08"></a>KI-08 | 評価6のCLI既定 | **Resolved / 採用仕様（2026-09-27）**: 正式holdoutはEvaluation 7のbest-condition manifestを正本とし、K/h・sensor representation・生成日数・期間境界・canonical成果物パスを同時に解決する。manifestなしのholdoutはK/hの明示を要求する。legacyは従来の互換既定を維持する。summaryには解決済み条件・入力パス・manifest pathを保存する。 | 過去の曖昧な無引数holdout結果は正式結果として再利用しない。テスト: `tests/test_evaluation_holdout_periods.py`, `tests/test_evaluation6_default_days.py`。 | `scripts/evaluate_6_compare_adl_interpretation_set.py`, `src/behavior_pattern_mining/evaluation/evaluation6_manifest.py`, `app/command_builder.py` |
| <a id="ki-09"></a>KI-09 | 評価6のrun集計 | Full-pipeline比較では欠損runを手法ごとに独立して除外し、LLM使用量も手法別のcomplete runで平均する。ラベル別・時間帯別値は全run詳細をpoolして再集計する。Strict Ablation（2026-09-29追加）は両手法が全時間帯で完走したrunの積集合だけを採点し、paired F1差も保存する。 | Full-pipelineの正式分母は引き続き未決。Strict結果とFull-pipeline結果を混在させない。 | `scripts/evaluate_6_compare_adl_interpretation_set.py`, `scripts/evaluate_6_strict_ablation.py`, `src/behavior_pattern_mining/evaluation/llm_usage.py` |
| <a id="ki-10"></a>KI-10 | 評価8の30日scope | `comparison_30days` は互換読込用として存在するが、scope名と入力detailsの期間を検証しない。14日scopeと既定出力先も共有する。 | 期間検証を追加するか、互換scopeのまま別出力先を運用上必須にするかを決める。 | `scripts/evaluate_8_frequency_stratified_adl_consistency.py` |
| <a id="ki-11"></a>KI-11 | 成果物管理 | 2026-09-28から生成物はすべてモデル名で分離する。前処理・baseline・state series・ログは `output/<model>/`、LLM生成物・checkpoint・metrics・評価結果は `results/<model>/` である。Geminiの旧ルート出力は `scripts/migrate_legacy_output_namespace.py --cleanup-verified`、旧結果は `scripts/migrate_gemini_results.py --cleanup-verified` がSHA-256一致後にだけ削除する。一方 `.gitignore` は引き続き `output/`, `picture/`, `results/` を除外する。 | モデル間混同はpath/metadata検証で防止したが、論文値の外部正本は未確定。既存成果物を一括追加して解決しない。 | `.gitignore`, `docs/operations/artifact_policy.md`, `scripts/migrate_legacy_output_namespace.py` |
| <a id="ki-12"></a>KI-12 | prompt fallback | 通常読む外部promptと、欠落時の埋め込みfallbackで許可ADLラベル集合が一致しない。 | fallbackを再現契約に含めるか、prompt欠落をエラーとするかを決める。LLM条件を変えるため文書だけでは解決しない。 | `src/behavior_pattern_mining/llm/pattern_extractor.py`, `docs/operations/experiment_reproduction.md` |
| <a id="ki-13"></a>KI-13 | 遷移確率の解釈 | 遷移確率0.2以上はfrom状態内の相対頻度条件であり、「複数日で反復」を直接保証しない。 | 論文上の反復性の説明を維持するなら、別の根拠または指標が必要である。 | `src/behavior_pattern_mining/baselines/transition_probability.py`, `docs/research/paper_parameters.md` |
| <a id="ki-14"></a>KI-14 | 設定ファイルの適用範囲 | `dataset.input_csv` や一部の出力ディレクトリ設定を参照せず、スクリプト内の固定パスを使う入口がある。 | 設定を正本にするか、入口ごとの固定パスを互換仕様として維持するかを決める。 | `configs/default.yaml`, `scripts/run_build_network.py` |
| <a id="ki-15"></a>KI-15 | Arubaセンサ表現間の比較 | 2026-09-25から既定は物理センサ34個を個別に保持する `individual`、従来の10部屋・場所ラベル統合は `room` として選択できる。個別成果物は `aruba_individual_*`、従来成果物は互換の `aruba_*` に分離する。 | 特徴量数が違うため、hamming閾値の絶対値や既存のh=0採用結果を表現間で直接比較できない。各表現で同じ評価範囲・run集合による感度分析を行い、表現自体を実験条件として報告する必要がある。 | `configs/aruba_sensor_map*.json`, `scripts/run_build_network_from_labeled_casas.py`, `scripts/run_llm_extraction.py`, `scripts/evaluate_adl_labels.py` |
| <a id="ki-16"></a>KI-16 | 評価10の妥当性範囲 | **Resolved / 採用仕様（2026-09-29）**: 実宅ログの正式評価はEval7 manifest固定のK=10/h=2、時系列70/30 split、train-only STN、同時間帯完全一致FRR、GPT-5.6 Solの5 runとする。旧 `10_switchbot` はパイロットとして保持し、正式成果物は新namespaceへ分離する。 | Ground Truth ADLがないため、FRRは将来再現性だけを示す。ADL解釈・行動検出精度・一般化を主張しない。2026-10-01にSol/Fable各5 runの保存済み比較表を確認したが、この限界は残る。主指標とoverviewの列名の不一致は[結果の読み方](results_guide.md)を参照。 | `docs/evaluations/evaluation_10_switchbot_holdout.md`, `scripts/evaluate_10_switchbot.py`, `src/behavior_pattern_mining/evaluation/evaluation10_switchbot.py` |

## 2026-10-29の実装修正

照合・再開provenance・同時刻入力の修正と、監査全項目の現在の判定は[実装確認](implementation_readiness_2026-10-29.md)を参照。KI-02のrun受け渡しと監査H1/H2/H7/H9/H10、旧補助指標・比較表の不具合はコードを修正した。保存済みの成果物・表・実験履歴は未移行であり、以下の過去の観測記録を削除しない。

## 取り扱い

### <a id="ki-17"></a>KI-17: STNの日・時間帯境界

**共通構築実装を修正（2026-10-29）。[追加監査](reviewer_c1_h7_h3_audit.md)でAruba全116 STNの変化と独立oracle一致を検証、修正入力による再生成は未実施。** 圧縮前の観測範囲を保持し、日・帯・gapで切った半開区間内だけで遷移と滞在時間を計算する。carry-in、変化のない日、末尾の滞在を含める。採用する集計定義と互換性は [pipeline](../architecture/pipeline.md#stnの日時間帯境界2026-10-29修正)、回帰テストは [test_stn_boundaries.py](../../tests/test_stn_boundaries.py) を参照。

これは[監査C1](reliability_audit_2026-10-04.md#c1-時間帯フィルタ後の隣接行を結び時間帯外翌日までの時間と人工的遷移を計上する)への実装修正であり、保存済みSTN・LLM出力・評価値の訂正ではない。共有visualizerを使う経路に適用される。旧成果物、評価の期間・分母・閾値、baselineの定義、評価10独自実装、系列照合は変更していない。必要な再生成・評価7再選定・下流再評価・入力証跡の対応は[検証待ち記録](stn_boundary_pending_validation.md)に残す。

### 2026-10-07: 評価5のfragmentation意味論とGroundednessの名称

正式評価5は比較可能pair=0をnull/N/Aとして平均から除外する。従来の全評価可能パターン分母とcontainment判定は維持し、旧率はlegacy列・旧出力に保持する。正式CLI・集計・査読用readerを同じ定義に統一した。旧査読用readerが `evaluation_status=evaluated` だけを分母にし、比較可能な子数をpair数と呼んでいた不一致も修正した。詳細: [評価5](../evaluations/evaluation_5_adl_correspondence.md)。

構造検査の旧GroundednessはStructural Groundednessへ改称し、旧列/importは保持。評価5のADL支持とは別指標である。Strictの20%閾値なし条件には適用せず、Structural Validityの実スコアは未計算。STN境界問題・LLM生成条件は今回変更しない。

- 文書のみの作業では、表の挙動を「仕様」へ昇格させず、該当評価文書からこのIDを参照する。
- 実装を変更する場合は、影響する過去成果物、評価分母、K/h、run集合、CSV/JSON契約を先に特定する。
- 解消した項目は削除せず、採用した判断、変更日、対応するテストまたは結果移行方針を追記する。
