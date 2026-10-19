# 修士論文の執筆ディレクトリ

2026-10-14に、最新の[日本語論文](../iot2026_submission_ja/main_ja.tex)（commit `04837a6`）の内容を移植しました。今後の修論執筆は[main.tex](main.tex)と下記の章別ファイルで行います。元の日本語論文との自動同期は行いません。

同日の[研究ストーリーレビュー](../docs/research/thesis_story_review_2026-10-14.md)で、移植版（commit `e274bae`）の研究目的・RQ・評価・考察・結論を整理しました。主要指標を出力候補の選択とADL付与を合わせた整合性と明示し、RQ3を条件・頻度、合成canonical回収、同一実宅の将来再出現の三つへ分けています。評価章はvalidation条件選定→Full→Strict→頻度→合成→実宅の順とし、評価5の詳細・全結果は付録Bに保持しています。

## 書式と表紙

元の`jreport`＋[jgraduate.sty](jgraduate.sty)を維持し、A4・12pt・1段組、左右27 mm・上下45 mmの余白、行間、表紙・概要・目次・章見出し・ヘッダー・フッターの書式を保持しています。長い題目と概要全文をそれぞれ1ページに収めるため、題目は表紙内だけ`\LARGE`、概要はその範囲だけ`\small`としました。表と構成図は本文幅に収め、段落の先頭・末尾1行だけが別ページへ送られるのを防いでいます。

著者は福田 航、所属は九州大学大学院 システム情報科学府・修士課程・情報理工学専攻、コース名はなしです。ユーザー指定の提出期限2027年2月15日を、表紙では「令和9年2月15日」としています。

## 本文の構成

| ファイル | 内容 |
|---|---|
| [main.tex](main.tex) | 表紙・概要・共通設定・章の読込み |
| [intro.tex](intro.tex) | 第1章 はじめに |
| [research.tex](research.tex) | 第2章 関連研究 |
| [proposal.tex](proposal.tex) | 第3章 提案手法・構成図・具体例 |
| [experiment.tex](experiment.tex) | 第4章 評価・条件・指標・結果表 |
| [analysis.tex](analysis.tex) | 第5章 考察・限界 |
| [conclu.tex](conclu.tex) | 第6章 結論と今後の課題 |
| [ack.tex](ack.tex) | 最新日本語稿のSCAT助成謝辞 |
| [bib/my.bib](bib/my.bib) | 最新日本語稿と同一の参考文献11件 |
| [appendix.tex](appendix.tex) | 付録A 実装と保存成果物の再現性情報 |
| [appendix_quality.tex](appendix_quality.tex) | 付録B 評価5の定義・比較手法・品質診断の全結果 |

章に合わせて見出し階層を1段上げ、図表番号を章別にしています。移植時は概要・本文・評価数値・引用・付録の内容を保持しました。その後のレビューでは説明と構成を改訂し、既存の数値・引用・付録Aを保持しています。参考文献の表示は元の[sieicej.bst](sieicej.bst)を使用します。ACMの会議情報・匿名著者欄・CCS・keywordsは修論本文へ移していません。[resume.tex](resume.tex)も最新概要と修士用の著者・専攻に更新しましたが、試問日時・場所は未定の欄を保持しています。

## ビルド

TeX Live 2026のpLaTeX・pBibTeX・dvipdfmx・latexmkで確認しています。[latexmkrc](latexmkrc)と[Makefile](Makefile)は元の設定を保持しました。日本語PDFのメタデータ・しおりには`pxjahyper`を使用します。このディレクトリ内で以下を実行すると、補助ファイルを一時ディレクトリへ出力し、完成PDFだけを保存できます。

```sh
thesis_build_dir="$(mktemp -d "${TMPDIR:-/tmp}/master-thesis.XXXXXX")"
latexmk -interaction=nonstopmode -halt-on-error -no-shell-escape -outdir="$thesis_build_dir" main.tex
cp "$thesis_build_dir/main.pdf" main.pdf
latexmk -c -bibtex-cond1 -outdir="$thesis_build_dir" main.tex
```

試問予稿のコンパイル対象は`resume.tex`です。元の画像・サンプルPDF・未使用のテンプレート例は保持していますが、現在の修論本文は外部画像を参照しません。

## 確認結果

移植時は元稿の概要・6章・付録・助成謝辞・表9点・参考文献11件を保持し、48ページで確認しました。今回のレビューでは、保存CSVとの367個の数値成分が一致し、既存の数値表8点・F1マクロ・構成図・11件の引用を保持しました。RQ対応表を更新し、測定範囲表を追加したため、現稿の表は10点です。採用した結果の出典17ファイルのSHA-256は作業前と一致しています。[照合記録](../docs/research/thesis_story_review_2026-10-14_audit.json)に今回の範囲とPDFのhashを記載しています。評価コード・prompt・データ・保存結果の変更、LLM API実行・実験・再採点はありません。

現稿のPDFは54ページ（表紙・概要・目次5ページ、第1～6章37ページ、謝辞・参考文献3ページ、付録A3ページ、付録B6ページ）です。全54ページを描画して配置を確認し、未解決引用・参照、コンパイルエラー、Overfull hbox/vboxはありません。元の`caption`の独自クラスに関する警告とUnderfull hbox通知2件は残りますが、表示に重大な問題はありません。同期した試問予稿も1ページでコンパイル・描画確認済みです。

元のスタイル・余白・表紙・ビルド設定、助成謝辞、付録A、参考文献ファイル、および`iot2026_submission_ja/`の原稿・PDF・参考文献・画像は今回変更していません。STN境界処理と生成時入力の証跡、全行動の網羅性、名称・根拠の人手評価などは未解決であり、保存数値を修正後の確定性能とはしません。必要な追加検証は[レビュー報告の優先順位](../docs/research/thesis_story_review_2026-10-14.md#6-追加で改善すべき点)を参照してください。

## 箇条書き版

2026-10-18に、文章版（commit `8d7c9fc`）を基に[箇条書き版PDF](main_bullets.pdf)と[編集用ソース](main_bullets.tex)を別ファイルで作成しました。概要・6章・謝辞・両付録の説明を、原則として一つの論点ごとの項目へ分けています。既存のRQ・比較手法等のリストを保持し、468項目を追加しました。数式のみの部分は直前の説明項目に含めています。

全ての説明内容・限定条件・引用を保持し、10表・構成図・表示数式と、本文に現れる数値の並びが一致することを確認しました。研究結果の再計算や追加実験は行っていません。参考文献は共通の`bib/my.bib`を使います。文章版の原稿・PDF・章別ソースは変更していません。箇条書き版はこの時点の独立した原稿であり、その後の文章版との自動同期は行いません。

A4・12pt・1段組・元の余白を引き継ぎ、箇条書き用に行間・項目間隔・折り返しと、表紙・概要の配置を調整しました。PDFは58ページで、全ページを描画確認済みです。未解決の引用・参照、コンパイルエラー、Overfull hbox/vboxはありません。元と同じ`caption`の独自クラスに関する警告は残ります。原稿で明示されているSTN境界等の未解決事項も保持しています。

このディレクトリ内で以下を実行すると、箇条書き版だけを再ビルドできます。

```sh
bullet_build_dir="$(mktemp -d "${TMPDIR:-/tmp}/master-thesis-bullets.XXXXXX")"
latexmk -interaction=nonstopmode -halt-on-error -no-shell-escape -outdir="$bullet_build_dir" main_bullets.tex
cp "$bullet_build_dir/main_bullets.pdf" main_bullets.pdf
latexmk -c -bibtex-cond1 -outdir="$bullet_build_dir" main_bullets.tex
```

## 赤字コメント付き推敲版

2026-10-19に、箇条書き版（commit `82359ee`）を基に[推敲用PDF](main_bullets_review.pdf)と[編集用ソース](main_bullets_review.tex)を作成しました。488項目すべての直下に、内容に即した個別の赤字コメントを付けています。コメント番号はR001～R488で、「このままでよい」「説明を足す」「はっきり書く」「まとめる」「確認が必要」「表現を変える」「削ってもよい」の7分類です。各項目とそのコメントは同じページに配置しています。

黒字の本文・数式・10表・構成図・11件の引用を保持し、赤字は未反映の推敲案として区別しました。「このままでよい」は説明を残すという助言であり、実験結果を新たに検証済みとする意味ではありません。STN境界処理・生成入力の証跡、人手評価、評価範囲と主張の対応など、内容の妥当性を確認すべき点も明示しています。文章版とコメントなしの箇条書き版は変更せず、追加実験・再採点・研究コードや保存結果の変更は行っていません。

同日に488件すべてのコメントを書き直し、専門用語の省略を減らして、残す理由・直す理由・具体的な修正や確認の内容を短い文で説明しました。コメント番号と助言の趣旨は保持しています。

改訂後のPDFは81ページです。全ページの描画確認に加え、488個のコメント番号・赤字表示・本文直下での同一ページ配置と、黒字本文の保持を確認しました。未解決の引用・参照、コンパイルエラー、Overfull hbox/vboxはありません。元と同じ`caption`の独自クラスに関する警告は残ります。

再ビルドは上記の箇条書き版と同じ手順で、コンパイル対象とコピー元・コピー先を`main_bullets_review.tex` / `main_bullets_review.pdf`に変更してください。補助ファイルは一時ディレクトリに出力します。

## Copyright, License

Copyright (c) 2015-2020, Shigemi ISHIDA

**DO NOT REDISTRIBUTE THIS PROGRAM NOR A PART OF THIS PROGRAM.**
