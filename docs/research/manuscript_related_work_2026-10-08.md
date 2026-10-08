# Related Work・Baselineの査読対応（2026-10-08）

対象: `iot2026_submission_ja/main_ja.tex`。文献の位置付けと文章・表示名のみ変更した。実験、評価、LLM API呼出し、pattern生成はいずれも0回。既存bibの11件を使用し、新規文献の追加は行っていない。

## Related Workの構成

| 節 | 既存引用 | 既存研究と本研究との差 |
| --- | --- | --- |
| 系列パターンマイニング | Agrawal/Srikant、Han/Pei/Yin、ProUM | 頻出・高効用探索と、STNからの候補選択・ADL解釈を区別。ProUMの効用を本稿のADL支持と混同しない。 |
| スマートホームの習慣・ADL mining | CASAS、Wuら | 活動分類後の習慣抽出と、代表状態→STN→LLMの構成を区別。集合整合性は時刻ごとの活動認識精度ではない。 |
| スマートホーム推薦・個人化 | Rasch、Dilekhら、Aliら | サービス・機器操作の推薦やコールドスタート個人化と、状態系列の解釈を区別。推薦受容性の結果を主張しない。 |
| スマートホームでのLLM利用と説明生成 | Rey-Jouanchicotら、Peña-Cáceresら | LLM利用自体ではなく、長期履歴をSTNとして与える入力表現に焦点を置く。説明の忠実性・理解しやすさを検証済みとしない。 |

各節末に相違を明示した。旧「本研究の位置付け」は短いparagraphへ統合し、Full/Strictが主要比較、抽出基準比較は補助分析であることを整理した。推薦器・活動分類器・系列探索法全般への優越性は主張しない。

## Baselineの採用理由と引用

| 表示名 | 採用理由・現行実装 | 定義近傍の参照 |
| --- | --- | --- |
| Frequency (Freq) | 圧縮状態列の連続長2–4系列を出現回数で順位付け。頻度だけの候補選択と比較する。 | `agrawal1995sequential`。一般のgapを許す逐次探索の再現ではない。 |
| Rule-L/M/S | Freqに本研究独自のノイズ・反復除去を段階追加し、規則追加の影響を比較する。 | Dilekhを文脈依存推薦の背景として引用。引用先の規則の再現ではないと明示し、実装参照を併記。 |
| FP-Growth-inspired (FP-inspired) | 日付×時間帯に属するtransactionのうち系列を含む割合で順位付けし、単なる反復回数と比較する。 | `han2000fpgrowth`。原著のFP-tree・多アイテム集合探索は行わない。 |
| FP-inspired+filter | 上記に本研究の構造・時間条件を追加する。 | FP-inspiredの定義と公開実装を参照。 |
| Transition probability (Transition) | 隣接遷移の条件付き確率の積による経路順位付け。局所遷移だけの強さを比較する。 | 定義直後に公開実装参照。適切な学術文献は現bibにないためTODOとし、無関係な文献で補わない。 |
| LLM-only | 同一モデル・共通の前処理/状態表に対する直接入力との比較。 | ReyをLLM利用の背景として引用し、Full direct/Strictの公開promptを定義箇所で参照。本研究で構成した対照であり、引用先の制御システムの再現ではない。 |

FP-inspiredは長さ2–4系列を一つのアイテムとして扱い、開始時刻の日付・時間帯へ割り当てる。系列全体がbucket内に収まると説明しない。最小支持度0.05・上位50・追加filter・採点・条件は一切変更していない。本文・評価5表の表示名だけを変更し、実装/成果物の識別子 `fp_growth` 等は維持した。

コード照合先: `src/behavior_pattern_mining/evaluation/adl_correspondence.py` の `count_contiguous_sequences`、`keep_rule_light/medium/strong`、`build_fp_growth_baseline_patterns`、`build_transition_probability_baseline_patterns`。これら6関数は本文の公開snapshot `f449aa500aa423f2da5c410bc4bfac1bf5237bf2` とローカル実装で一致する。リンクは現在のローカル全文が公開済みとの主張ではない。

## 文献確認の範囲と不足

Project内の現行bib・本文・`iot2026_submission_ja/SOURCE_FILES_USED.md` の過去確認記録を優先した。過去記録にあるDownloadsの元bib/Project原資料は今回読み取りが完了せず、すべてのProject原著を再読了したとは扱わない。既存文献とユーザー指定文献に限定して一次公開資料を確認した。新しい候補文献を探索・採用する作業はしていない。

| 対象 | 今回確認した一次資料と注意点 |
| --- | --- |
| Rasch 2014 | [出版社ページ](https://journals.sagepub.com/doi/10.3233/AIS-130242)。著者・年・誌巻頁・DOIと教師なし習慣ベース推薦の概要を照合。 |
| Dilekhほか 2024 | [出版社PDF](https://aip.vse.cz/pdfs/aip/2024/01/04.pdf)。4著者・年・誌巻頁・DOI、教師なし/教師あり学習を組み合わせた文脈依存推薦の概要を照合。 |
| Aliほか 2023 | [出版社ページ](https://link.springer.com/article/10.1007/s10209-022-00883-x)。READY、利用者参加、転移学習を確認。online 2022と掲載巻の2023を区別し、bibの2023を維持。 |
| Han/Pei/Yin 2000 | [SIGMODの原著・PDF配布ページ](https://sigmodrecord.org/2000/06/07/mining-frequent-patterns-without-candidate-generation/)。原著本文のFP-tree・頻出アイテム集合探索を確認。bibはconference版DOIを維持し、SIGMOD Record版DOIとの違いを誤りと扱わない。 |
| ProUM 2020 | [著者公開原稿](https://arxiv.org/abs/1904.07764)。6著者、utility-array/射影、journal DOIと2020巻頁を確認。2019 preprintと2020 journalを区別。 |
| Wu/Lu/Jiang 2025 | [出版社ページ](https://www.mdpi.com/1424-8220/25/7/2299)。3著者・年・DOI、1D U-NetとFP-Growth関連規則の概要を照合。 |
| Rey-Jouanchicotほか 2025 | [著者所属機関の業績一覧](https://mi.iut-blagnac.fr/?lang=fr&page_id=1194)。タイトル・6著者・会議年を照合。IEEE原著本文の取得制限があり、処理詳細の断定は削除した。 |
| Peña-Cáceresほか 2025 | [原著所在](https://peerj.com/articles/cs-3041/)。出版社本文は今回取得制限あり。既存bib/過去確認記録のタイトル・書誌に依拠する範囲へ説明を縮小し、入力項目や評価詳細の断定を削除。 |
| Agrawal/Srikant 1995、CASAS 2013、Aruba | 既存bibとProjectの過去確認記録を維持。今回出版社本文/データサイトの再取得による全内容確認は行えていない。 |

本文に新たな文献の内容を推測して引用していない。10 DOIの形式・一意性は検査したが、今回すべてのDOIで出版社本文を取得できたという意味ではない。ArubaデータサイトのbibはDOIなしのURL資料である。

### TODO: additional citation needed

- **PrefixSpan:** [著者公開の原著PDF](https://www.cs.sfu.ca/~jpei/publications/span.pdf)でpattern-growth型の逐次探索を確認したが、Project資料の版と採用書誌が未照合。2001会議版と2004拡張版を混同せず、版を確認してから既存bibへの採用を判断する。本文ソースにもTODOを残した。
- **rIoT:** [著者公開原稿](https://arxiv.org/abs/1911.01281)のcontext-aware adaptive automationを確認。Project資料との同一性、preprint年と正式掲載版を確認してから推薦・個人化節への引用を判断する。LLM研究やRIOT OSとして扱わない。本文ソースにもTODOを残した。
- **Transition:** 一次Markovモデルの経路確率による候補順位付けに対応する学術的出典が必要。現時点は自作比較実装の定義へのリンクであり、学術引用を完備したとは扱わない。
- **Rule-based:** 現規則は独自heuristicであり、Dilekhの背景引用を正確なアルゴリズム出典として使わない。原著rule-based手法との直接比較を主張するなら、対応文献と実装同等性の確認が別途必要。
- 説明のhuman評価やrationale faithfulnessを主張する場合には、その評価枠組みの文献確認と未完了評価が別途必要。今回引用を追加して検証済みと装うことはしない。

これらは文献数を20件に増やすためのTODOではなく、位置付けまたは定義の根拠を補うための不足である。Project資料の未取得と必要な追加文献調査を区別する。

## 静的・組版検証

- 編集前HEAD `644f6dd` と表の数値列60行（Method例の2行を含む）およびFull/Strict F1 macro 8個が一致。FP表示名は意図的に変更し、数値列だけを比較した。
- 本文引用11キーとbib11キーが一致。未定義引用0、未使用bib0、重複key/title/DOI 0。全entryのauthor/yearが存在し、10 DOIの形式を検査。書誌11件は変更していない。
- `results/final_candidate/statistics_20261007/summary_metadata.json` の215入力・9出力SHA-256と現物が一致。既存結果・生成patternを編集せず、再評価もしない。
- LuaLaTeXは現環境のfontloader cache判定で起動失敗。一時cache指定でも解消せず、既存ソースのXeLaTeX分岐で `latexmk -xelatex -interaction=nonstopmode -halt-on-error -no-shell-escape -outdir=reviewer_related_work_20261008 main_ja.tex` を実行して成功。
- 新PDFは `iot2026_submission_ja/reviewer_related_work_20261008/main_ja.pdf`（11ページ）。前回のPDFを上書きしない。全11ページをPNG化して確認し、変更箇所と図表に欠け・重なりなし。未解決引用/参照0、BibTeXエラー0。
- XeLaTeXには変更外のCCS・Hestia/実宅GT段落の小さなOverfull hbox、最終ページの1.166ptのvbox、フォント代替、ACM keywords/reference-format警告が残る。視認上の重なりはないが、投稿版のページ制約・テンプレート対応は未完了とする。
- ソース・生成PDFはローカル確認版であり、今回GitHubへpushしない。`references.bib` は従来からローカル未追跡/ignore対象のままで、公開済みとは扱わない。最終公開パッケージに必要なbibliographyを含める作業は別途残る。

STN境界問題・生成条件・評価値・実装・promptは未変更。今回の引用整理を、境界問題の修正や研究全体の妥当性の保証とはみなさない。
