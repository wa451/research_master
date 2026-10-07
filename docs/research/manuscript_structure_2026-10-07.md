# 日本語稿の査読対応構成（2026-10-07）

対象: [main_ja.tex](../../iot2026_submission_ja/main_ja.tex)。基準commitは `bed6198`。文章構成・主張・表の配置のみを変更し、LLM API、実験、再採点、統計再集計、pattern生成は実行していない。表の評価数値は変更していない。

## GitHubと保存結果の確認

`git ls-remote origin HEAD refs/heads/main` と `git fetch --no-tags origin main` で、GitHub `wa451/research_master` のmainを `f449aa500aa423f2da5c410bc4bfac1bf5237bf2` と確認した。編集前のローカルは7 commit先で、remote-only commitは0。push・merge・resetはしていない。

- GitHubの[評価6仕様](https://github.com/wa451/research_master/blob/f449aa500aa423f2da5c410bc4bfac1bf5237bf2/docs/evaluations/evaluation_6_adl_interpretation_set.md)でFull/Strict、期間分離、共通完了run、ADL集合の分母を確認した。
- GitHubの[評価8仕様](https://github.com/wa451/research_master/blob/f449aa500aa423f2da5c410bc4bfac1bf5237bf2/docs/evaluations/evaluation_8_frequency_stratified_adl_consistency.md)と[結果の読み方](https://github.com/wa451/research_master/blob/f449aa500aa423f2da5c410bc4bfac1bf5237bf2/docs/research/results_guide.md)を確認した。Full/Strict、固定帯/tertile、legacy/N/A集計を区別する方針は公開側にもある。
- 現在の日本語稿と新しい再集計表はこのremote commitにはない。ローカルの[保存結果再集計](saved_statistics_2026-10-07.md)、[評価5意味論修正](evaluation5_reviewer_semantics_2026-10-07.md)、評価5/6/8/9/10文書、元論文の[数値出所](main_ja_update_2026-10-05_sources.json)を照合した。GitHubに未反映の結果を「公開済みの最新表」とは扱わない。
- 前回の集計metadataにある215入力hashと9出力hash、および両モデルの評価5 reviewer-fixed summaryのhashが一致した。照合は読取りのみで、再集計CLIは実行していない。

## 中心主張とRQの変更

中心は「直接的な時系列入力に対する、STNとして構造化した入力による生活行動系列の解釈改善」。直接入力も同じ代表状態表を使う時刻順系列であり、生センサログとの前処理差を測る比較ではない。ADL集合F1は候補選択とカテゴリ付与の複合結果で、固定系列へのラベル付与だけやADL順序一致の指標ではない。

| RQ | 旧稿 | 査読対応構成 |
| --- | --- | --- |
| RQ1 | 同一LLMへのSTN入力と代表状態系列直接入力のADL集合整合性 | Full-pipeline全体は直接入力パイプラインより整合性を改善するか（評価6 Full） |
| RQ2 | 出現頻度とADL集合整合性の関係 | 共通prompt・出力処理等の統制下でSTN representationが改善に寄与するか（評価6 Strict） |
| RQ3 | ADL支持・無文脈・断片化で測るパターン品質の比較 | パラメータ・頻度・住宅構造/行動揺らぎ・実環境の将来期間への条件依存性（評価7/8/9/10） |

結論をRQ1/2/3の回答別に分け、数値を再入力せず対応表を参照する形にした。Abstractと表で重複するFull/StrictのF1は8個のmacroへ集約し、元の数値文字列をそのまま保持した。

## 評価章の構成

旧13 subsectionを次の9節へ統合した。出現照合・GT生成・比較法・指標は4.3へ、Hestia/SwitchBot設定は4.2へまとめた。

| 節 | 内容 | 役割 |
| --- | --- | --- |
| 4.1 | リサーチクエスチョンと評価プロトコル | RQ対応、run、暫定結果の範囲 |
| 4.2 | データセットと実験条件 | Aruba、Hestia、SwitchBotの分割・条件 |
| 4.3 | 比較手法と評価指標 | ADL集合、補助品質、GT、分母 |
| 4.4 | End-to-End比較：パイプライン全体の有効性 | RQ1 / Full、品質診断は下位の補助分析 |
| 4.5 | Strict Ablation：STN入力表現の寄与 | RQ2 / 共通条件、paired差 |
| 4.6 | パラメータ・頻度依存性 | RQ3 / validation選定、固定頻度帯 |
| 4.7 | 合成環境の頑健性と実宅の将来再出現 | RQ3 / 別指標としての条件診断 |
| 4.8 | 説明評価：測定範囲と未完了項目 | 人手評価の結果は未報告 |
| 4.9 | 効率とスケーラビリティ：現時点の評価範囲 | 現モデルの完全記録による効率比較は未完了 |

Full/Strictの統合表をそれぞれ独立した表へ分割した（`tab:adl-comparison`, `tab:adl-strict`）。表の全8行の件数・P/R/F1は元と同じ。既存の固定頻度帯表をtertile表へ置き換えたり、新しい95% CIを本文へ追加したりしていない。

## Fragmentation・過剰主張・Limitations

- 品質・非冗長性を独立した主要貢献/RQから外し、評価5/9の補助診断へ移した。導入の主要課題からfragmentationを外した。旧稿にも「断片化抑制は未検証」という留保はあり、もともと存在しなかった「解消を実証した」という文を削除したとは報告しない。
- 評価5の現在の正式仕様はpairなし=N/A。しかし今回は数値変更禁止のため、表の旧0±0は残し、列見出し・caption・本文にlegacyであることと現行解釈はN/Aであることを明記した。比較可能対があるRule-M/Sの真の0と混同しない。評価9のpotential集合分母は評価5とは異なり、新たなfragmentation値は追加していない。
- Fullでprompt/JSONがすべて統一されているように読めるLLM-only説明を修正し、統制条件をStrictへ限定した。Full単独からSTNの因果効果を主張しない。
- Structural Groundednessは構造制約遵守であり、semantic groundedness/rationale faithfulnessとは別。Strictに20%閾値を転用せず、未測定Structural Validityの数値も書かない。
- Hestiaはcontrolled synthetic robustness evaluation。SwitchBotは同一実宅内のreal-home temporal recurrence/generalizationで、実宅ADL recognition accuracyではない。
- Limitationsを、STN境界、GT/生成完了条件、住宅・居住者/合成環境、実宅GT、説明/モデル範囲へ分けた。Arubaは単一住宅・単一居住者、Hestiaは合成・単身・観測ノイズなし、SwitchBotは完全ADL GTなし、人手評価未完了、2 LLMではモデル非依存性を証明できないことを明記した。

## 今後の数値差替え箇所

TeXの `RESULT_SLOT` コメントを入口とする。値だけを置き換えて古い方向性の説明を残さず、対応段落・考察・RQ回答も同時に再確認する。

| 優先/対象 | 差替え箇所 | 注意 |
| --- | --- | --- |
| 境界修正後に先行：評価7 | 4.2の採用条件、4.6のvalidation説明と `tab:sensitivity` | 新しいbest K/hを確認してから依存評価の条件を確定 |
| 評価6 Full | 4.4と `tab:adl-comparison`、Full用F1 macro、F1差の段落 | 手法別prompt/後処理を含む比較のまま維持 |
| 評価6 Strict | 4.5と `tab:adl-strict`、Strict用F1 macro、paired差 | 共通完了runを再確認。macro更新はAbstractへ反映 |
| 評価8 | 4.6と `tab:frequency`、5.3の頻度解釈 | 現表はfixed。within-method tertileへの無断差替え不可。全期間頻度/testスコアの期間も確認 |
| 評価5 | 4.4補助分析と `tab:quality`、品質の考察 | legacyゼロ→N/Aの表示移行自体は境界修正・LLM再生成を要しない。境界修正後の実スコア更新とは分離 |
| 評価9 | 4.2の条件、4.7と `tab:hestia` / `tab:hestia-duration` | 評価7とは別の固定条件・canonical定義・seed集計を維持して再検証 |
| 評価10 | 4.2/4.7と `tab:home-recurrence` | 独自境界処理のため一律再生成とはしない。評価7由来K/hが変わる場合は依存を確認 |
| 未完了評価 | 4.8の人手評価、4.9の効率 | 実測が完了した場合だけ追加。空欄を推測で埋めない |
| 最終整合 | Abstract、5章、6章のRQ回答 | 結論は表参照を維持し、支持方向・制約が変化していないか確認 |

## 検証と成果物

- TeXの評価表について、macro展開後の数値列を変更前commitと照合。評価5、6 Full/Strict、7、8、9、10の計45データ行が一致。表の見出し/行名、ソースの新しい節対応も確認した。
- 評価章は9 subsection。重複labelなし。実コンパイル後は全参照・11文献が解決し、overfull boxなし。
- 内蔵エディタでソースを開いた。内蔵TectonicはHiraginoフォントへのアクセス制約で失敗し、外部画像・BibTeXを含む既存プロジェクトの検証にはローカルLuaLaTeX + BibTeXを使用した。フォント指定を含む既存環境設定は変更していない。
- LuaLaTeX（TeX Live 2026、acmart v2.16）で参考文献込み9ページ。全9ページをPNG描画して目視確認し、表の欠落・切れ・重なりなし。既存の8ページ想定へ収める文章量調整は今後の作業であり、投稿可能な最終ページ数だとは主張しない。
- PDFスキルのrender/verify手順に従い、表移動で生じた浮動配置を修正した。数値セルは変更せず、旧 `main_ja.pdf` を上書きせずに新規ビルド先へ保存した。
- acmartの既存警告（keywords、ACM reference format、図のアクセシビリティ記述など）は残る。今回の構成整理と別の投稿形式確認として扱う。

検証用PDF: [査読対応構成版](../../iot2026_submission_ja/reviewer_structure_20261007/main_ja.pdf)。ソースと本報告を独立commitに含め、ビルド中間物・描画画像・評価成果物を追加変更しない。

```bash
cd iot2026_submission_ja
latexmk -quiet -lualatex -interaction=nonstopmode -halt-on-error \
  -no-shell-escape -outdir=reviewer_structure_20261007 main_ja.tex
```
