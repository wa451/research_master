# 日本語論文の完成報告

2026-10-08。対象は `iot2026_submission_ja/main_ja.tex`。編集開始時HEADは `f794e3d`。成果物は**検証待ちの完成ドラフト**であり、確定性能を示す投稿承認済み原稿ではない。

## 実施範囲と監査結果

論文執筆・表示・出典照合のみを実施した。**LLM API calls = 0、パターン再生成 = 0、実験／採点の再実行 = 0**。評価コード、prompt、データ、既存評価結果は変更していない。保存CSVの読み取りと表示丸めを用い、未知の値・未実施評価を補完していない。

以下の6回の査読対応commit、各変更記録、現行TeX/BibTeXを確認した。

| commit | 既に整備された内容 | 今回の対応 |
| --- | --- | --- |
| `4364a98` | 評価5のpairなしN/A、Structural Groundedness | 修正版の表へ移行。定義と他の品質数値は保持 |
| `bed6198` | 保存Eval6 Full/Strict・Eval8の統計表 | Full/Strictを別表のまま照合。Strict CIとEval8三分位を反映 |
| `3a2eb25` | 3 RQと評価章・考察・結論の構成 | RQ構成を保持し、変更した結果と対応を整合 |
| `644f6dd` | Methodの34次元・具体例・TikZ図・再現情報 | 図・具体例を保持。境界問題への直接言及だけ内部へ移管 |
| `42fe285` | 関連研究とbaselineの位置付け | 基本的に保持。文献を増やすための引用追加はしない |
| `433630b` | 匿名Human Evaluation基盤 | 実装済み／採点未完了を区別して本文へ反映 |

以前の数値監査記録 `main_ja_update_2026-10-05_sources.json` と最終校閲 `3b9140c` の位置付けも確認した。旧 `SOURCE_FILES_USED.md`・`AUTHOR_TODO.md`・READMEにはGemini/K=15,h=0、旧語彙、旧7ページ等の記述が残っていた。今回の正本は本報告の成果物一覧であり、READMEとAUTHOR_TODOは現状へ置換した。旧ソース一覧は過去版の記録として保存し、現在の出典として使わない。

## 修正した箇所

- **Title / Abstract**：「解釈可能」の品質保証を連想させるタイトルから「系列候補の抽出と解釈」へ調整。Fullの改善量とStrictのF1、候補選択とADL付与を合わせた指標であることを明示。表紙に検証待ち内部ドラフトと表示。
- **Introduction**：3 RQと既存貢献を維持し、入力表現の用語を統一。ADL集合、説明、人の生活行動全体の検出を混同しない。
- **Related Work**：査読対応済みの位置付けと11引用を維持。今回新たな原著全文の網羅的レビューを完了したとはしない。
- **Method**：既存の図・定義・説明用event／保存P002の区別を保持。図の直後と各小節に重複していた4工程の列挙を簡潔にした。
- **Evaluation**：評価5のN/A、評価6の探索的対応差CI、評価7のFable全条件未確認、評価8のLow/Middle/Highと実出現範囲を反映。評価9・10の数値・集計単位を保存CSVと照合。
- **Discussion / Limitations**：頻度層別の解釈を表7と一致させ、同じ絶対頻度での比較と区別。境界以外のGT、生成完了条件、単一住宅、合成条件、実宅ADL正解不足、人手未採点、usage不備を維持。
- **Conclusion**：RQ1はFull、RQ2はStrict全5組の正の差、RQ3は条件依存・相対頻度・低い系列回収・実宅再出現という対応に整理。
- **組版**：Keywordsを有効化、見出しの重複句点とPDFタイトルの改行警告を整理。標準余白・文字サイズを維持し、二段組表に下部配置も許可。最終ページの自動段組均等化による微小なvbox超過を避けるため、acmartの `balance=false` を使用。

境界問題の元文10箇所と評価5のソース注記1箇所は [内部記録](stn_boundary_pending_validation.md) に編集前行番号・移管理由・検証後の復帰／更新条件付きで保存した。本文に新たな「境界処理は正しい」「影響なし」「修正済み」という断定は追加していない。実宅の既存の照合仕様説明は、STN問題解決の宣言ではない。

## RQ・評価・結論の対応

| RQ／補助軸 | 問いと対応評価 | 主要な保存結果 | 言えること／言えないこと |
| --- | --- | --- | --- |
| RQ1 | 提案処理系全体は直接代表状態時系列入力を改善するか：評価6 Full | Sol F1 0.645→0.784、Fable 0.602→0.770。丸め前平均差は+0.139／+0.169 | 候補選択とADL付与を合わせた集合整合性の改善。prompt・後処理を含み、STN単独の因果効果ではない |
| RQ2 | 共通条件下でSTN入力表現は寄与するか：評価6 Strict | Sol 0.662→0.864、Fable 0.586→0.759。対応差+0.201±0.089／+0.173±0.073、各5組すべて正 | 評価した条件で構造化入力の寄与を支持。固定候補へのラベル付与だけの効果、各STN要素の効果、説明の忠実性は分離しない |
| RQ3・パラメータ | K/hでどう変わるか：評価7 | Sol全28条件×5 run、validation F1 0.567–0.783。K=10,h=2を選定 | Solの条件選定。独立test値でもFable固有最適化でもない |
| RQ3・頻度 | 抽出系列の頻度と集合整合性はどう関係するか：評価8 | Low/Middle/HighでSol直接0.456/0.623/0.829、提案0.597/0.861/0.939。Fable直接0.201/0.706/0.834、提案0.566/0.833/0.923 | within-method frequency stratificationによる事後的関連。同一絶対頻度での比較、頻度の因果効果、生活行動全体の網羅性ではない |
| RQ3・住宅構造 | 合成構造・揺らぎ・期間で系列回収がどう変わるか：評価9 | 14日overall系列F1はFreq 0.189、Sol 0.066、Fable 0.071。6条件中corridor/baseのみ両モデルがFreq超え | exact sequence recoveryの限定的な診断。評価6のADL集合整合性や実住宅全般の頑健性と同一視しない |
| RQ3・実宅 | 抽出状態系列が未来に再出現するか：評価10 | Sol抽出1.0、FRR 0.125（定義可4 run）。Fable抽出9.4、FRR 0.389（5 run） | 同一実宅の未来再出現。完全ADL正解がなく、ADL認識精度や別住宅汎化は言えない |
| 補助 | 出力集合内の品質・断片化：評価5 | 有用率0.731／0.725。両提案ともN/A (no comparable pairs)、有効0/N/A 5 | pairがないので断片化抑制は評価不能。Rule-M/Sの有効な0とは異なる |
| 未実施 | 名称・根拠のHuman Evaluation | 基盤のみ、実採点未完了 | 評点・一致度・説明の忠実性の結果は存在しない |

Strictの95% CIは対応run差の両側Student-t区間（df=4）、Sol [0.091,0.312]、Fable [0.082,0.264]。run番号は共通乱数・同一観測エピソードではなく、5差の独立性・近似正規性は確証されない。住宅・居住者への一般化、未知期間の不確実性、モデル間優劣の検定としては使わない。bootstrap・多重比較補正は行っていない。

## 各評価で引用した保存成果物

すべてリポジトリ基準の相対パス。`<model>` は `gpt-5.6-sol` と `claude-fable-5`。今回これらへの書き込みはない。

| 評価 | 採用ファイル／補助照合 | 用途 |
| --- | --- | --- |
| 5 | `results/<model>/5_pattern_quality_reviewer_fixed/evaluation5_summary_by_method.csv`、同 `evaluation5_summary_by_method_by_run.csv`、`evaluation5_summary.json`、`offline_audit.json` | 修正版N/A、全品質値・件数・比較対 |
| 6 Full | `results/final_candidate/statistics_20261007/table_eval6_full_final.csv` | 5 runのP/R/F1 |
| 6 Strict | 同 `table_eval6_strict_final.csv`、`eval6_strict_paired_differences.csv`、`summary_metadata.json` | Strict値、全10差の正符号、Student-t区間・条件 |
| 6 件数 | `results/wake_up_gt_reassessment_20261005/<model>/eval6_full/evaluation6_method_comparison.csv`、`eval6_strict/evaluation6_strict_ablation_summary.csv` | 抽出数／end-to-end評価数 |
| 7 | `results/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/evaluation7_condition_summary.csv`、同 `evaluation7_condition_summary_by_run.csv`、`evaluation7_best_condition_manifest.json` | Sol全28条件、上位10条件と選定K/h。Wake-up修正後の不変性は `results/wake_up_gt_reassessment_20261005/eval7_rank_comparison.csv` と `comparison_summary.json` |
| 8 | `results/final_candidate/statistics_20261007/table_eval8_frequency_final.csv`、`summary_metadata.json` | Low/Middle/High、5 runのF1・件数・実頻度範囲・coverage |
| 8 元表 | `results/wake_up_gt_reassessment_20261005/<model>/eval8/tertile/` | 集計の出典。全220日own-ID頻度／test指標であり、旧154日単独scopeや固定帯表を混在させない |
| 9 Sol | `results/gpt-5.6-sol/9_hestia/duration/evaluation9_duration_summary.csv`、同JSON | 条件別14日と3/7/14/28日のoverall、系列F1・被覆率・ADL macro-F1 |
| 9 Fable | `results/claude-fable-5/9_hestia/duration_54f94fee_6ae9208d/evaluation9_duration_summary.csv`、同JSON | 同じduration条件。別のfull実験を混在させない |
| 10 | `results/<model>/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_summary.csv`、`evaluation10_summary_by_run.csv`、`evaluation10_manifest.json` | 抽出数、FRR、日単位再現率、空run除外の分母、実験期間 |
| Method例 | `state/aruba_individual_10_2_14days.txt`、`picture/aruba_individual_10_2_14days/state_transition_Morning.json`、`results/gpt-5.6-sol/aruba_individual_10_2_14days/llm_sequences_modes_10_2_14days_1.json` | 既存P002と3確率。event列だけは説明用の構成例 |
| Human | `human_evaluation/README.md`、`rating_template.csv` | 基盤実装の所在と未採点。旧62サンプルを最終採点済み集合とは扱わない |

評価5〜8の定義文書、保存統計の集計規則、評価8の `assign_frequency_bands` を照合した。スコアラーや生成器は実行していない。Method例は既存監査で記録された3ファイルのhashと一致を確認した。

## 図表と生成方法

現稿は図1点・表9点。いずれも `main_ja.tex` 内にあり、外部画像に依存しない。

| 番号／label | 内容 | 今回の変更 |
| --- | --- | --- |
| 図1 `fig:architecture` | 8段階のFullパイプライン（TikZ） | 内容維持、初出節の次ページに配置 |
| 表1 `tab:worked-vector` | 説明用eventの34次元写像 | 維持 |
| 表2 `tab:rq-evaluation-map` | RQと評価番号 | 維持 |
| 表3 `tab:adl-comparison` | Sol/Fable Full | 数値維持・照合、配置改善 |
| 表4 `tab:quality` | 修正版評価5 | legacy 0±0をN/Aへ置換、理由と0/5 runを明記 |
| 表5 `tab:adl-strict` | Sol/Fable Strict | 数値維持・照合、本文に対応差CI、配置改善 |
| 表6 `tab:sensitivity` | Sol評価7上位10条件 | 数値維持、全条件28×5とFable未確認を本文に明示 |
| 表7 `tab:frequency` | 評価8 Low/Middle/High | 固定帯表から保存済み三分位表へ置換。12群のF1・SD・抽出数・実頻度範囲 |
| 表8 `tab:hestia` | 評価9条件別／期間別 | 数値・seed集計維持、配置改善 |
| 表9 `tab:home-recurrence` | 評価10抽出数／FRR | 数値・欠損分母維持、配置改善 |

`img/generate_state_transition_Daytime_zoom.py` は既存EPSのbboxと座標を変更する旧図切り出しコードであり、現在のTeXはその画像を使用していない。実行・変更しなかった。表7の新実験・再集計は行わず、保存済みCSV値を3桁へ整形してTeXに転記した。

## 確認結果

- 保存表とTeXの数値248項目を機械照合して一致。評価5 N/Aと有効0/5、評価6の8行のP/R/F1・件数、Strict全10差、評価7全28条件各5 runと上位10、評価8の12群、評価9の両モデル条件／期間、評価10の空runと分母を確認。
- 既存監査metadata等が示す236ファイルのSHA-256を編集前後で照合し、一致。これは照合対象の不変性を示し、全データ・全履歴・実装正当性を保証するものではない。
- 本文引用11キー＝BibTeX 11キー。重複キー・未使用entry・未定義引用・未定義参照なし。BibTeXは既存内容を保持してGitへ追加し、追跡されていなかったビルド依存を保存。
- XeLaTeX / BibTeX（latexmk、TeX Live 2026、acmart v2.16）でコンパイル成功。今回LuaLaTeXの再試行はせず、直前の査読対応と同じXeLaTeX手順を使用。
- PDFは **11ページ、US Letter、sigconf二段組**。本文・結論はp.10まで、参考文献はp.10、付録はp.10–11。参考文献を除いても8ページ以内には収まらない。
- 全ページをPNGにレンダリングし目視確認。数式・表・図の欠けや重なり、不自然な空白ページなし。表3–6はp.7、表7–8はp.8、表9はp.9へ集約し、初出説明と同ページまたは隣接ページに配置。
- 最終ログの未定義引用／参照、Overfull hbox/vboxは0。日本語斜体・数式太字のフォント代替警告と、内部稿でACM reference blockを非表示にする警告は残る。欠字警告はない。投稿用英語版ではテンプレート既定の書体・metadata・reference blockを再確認する。
- PDF上の著者・所属・謝辞とAuthor metadataは匿名化されているが、ソース参照のGitHub URLは著者を推測可能にするため、査読版としての完全匿名性は未達。

詳細な出典hashと検査数は [照合記録](manuscript_completion_audit.json)。一時コンパイル出力を最終 `iot2026_submission_ja/main_ja.pdf` へ保存した。古い査読PDFと英語稿は更新していない。

## 投稿要件と残るTODO

[IoT 2026公式CFP](https://iot-conference.org/iot2026/call-for-papers/)を2026-10-08に確認した。研究論文は英語、ACM sigconf二段組で本文・図表8ページ以内、参考文献はページ数別枠、double-blind。過去の「参考文献込み8ページ」は今回確認したCFPの記述と異なる。これは現候補先の規定確認であり、ユーザーの投稿トラックや採否・camera-ready段階を推定したものではない。

1. **STN検証待ち**：[内部記録](stn_boundary_pending_validation.md) の完了条件を確認する。未完了なら必要な限界説明を本文へ戻すか投稿を保留する。現在の文章完成を検証完了と扱わない。
2. **ページ数・言語**：日本語内容確認版は11ページで現行の8ページ制約に未適合。正式英語稿の作成と、重複説明／再現情報の配置を整理した投稿版の圧縮が必要。図表・字・余白を無理に縮めて適合扱いにしない。付録／補足資料の提出可否・ページ算入、具体的投稿トラックは確認待ち。
3. **Human Evaluation**：成果物確定後のsample、評価者と基準・倫理手続き・採点・一致度が未完了。今回評価値なし。
4. **他の未実施評価**：Fable正式全条件感度分析、同一候補集合へのラベル付与比較、複数実住宅／居住者、観測ノイズ、評価9・10の同条件LLM-only、完全ADL正解の実宅評価、完全usage・時間・費用比較。追加必須かは研究範囲に応じ著者判断し、未実施なら限定を維持。
5. **生成・評価のprovenance**：Fullの過去prompt hash、再試行・再開履歴、Strict空出力の選択バイアス、Wake-up夜間覚醒の意味差は未解決。新たな正当化はしない。
6. **公開用成果物**：個人情報・配布条件を確認したmanifest・入力要約・出力・hashを準備し、本文参照の公開commitと採用結果を対応付ける。GitHub URLの匿名化を含め査読版／最終版を分ける。今回push・公開・投稿なし。
7. **書誌・投稿metadata**：既存Related Work監査の原著未取得／追加候補（PrefixSpan、rIoT、Transitionの背景文献）を必要に応じ確認。引用11件のキー整合と原著全文の意味照合は別である。rights、DOI、ISBN、submission ID、CCSの正式生成、AI執筆支援開示、データ・実宅の倫理手続きは通知・方針に照らして確定する。

## STN検証後の更新対象

MethodのSTN定義・図1・保存P002例、実験条件と評価7選定、評価5〜9の対応する表と本文、依存K/hが変わる場合の評価10、Abstractの共有F1、Strictの差・CI・全5組の方向、Discussion・Limitations・Conclusion・付録manifestを同一成果物版へ揃える。評価5のN/A規則は保持し、Human Evaluationの未実施状態を検証完了だけで変更しない。
