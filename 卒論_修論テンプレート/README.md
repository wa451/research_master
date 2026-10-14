# 修士論文の執筆ディレクトリ

2026-10-14に、最新の[日本語論文](../iot2026_submission_ja/main_ja.tex)（commit `04837a6`）の内容を移植しました。今後の修論執筆は[main.tex](main.tex)と下記の章別ファイルで行います。元の日本語論文との自動同期は行いません。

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

章に合わせて見出し階層を1段上げ、図表番号を章別にしています。概要・本文・評価数値・引用・付録の内容は保持しました。参考文献の表示は元の[sieicej.bst](sieicej.bst)を使用します。ACMの会議情報・匿名著者欄・CCS・keywordsは修論本文へ移していません。[resume.tex](resume.tex)も最新概要と修士用の著者・専攻に更新しましたが、試問日時・場所は未定の欄を保持しています。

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

移植元と章別ソースを照合し、概要・6章・付録・助成謝辞・表9点・参考文献11件・F1の共通マクロの保持を確認しました。本文の移植に伴う研究仕様、指標、結果、データの変更はありません。元の`jgraduate.sty`・`resume.sty`・`sieicej.bst`・余白設定・ビルド設定、および`iot2026_submission_ja/`内の原稿・PDF・参考文献・画像が変更されていないことを確認しました。移植元のREADMEは新しい執筆先への案内のみ更新しています。

PDFは48ページ（表紙・概要・目次5ページ、本文・謝辞・参考文献・付録43ページ）です。全48ページを描画して配置を確認し、pLaTeXのエラー、未解決引用・参照、Overfull hbox/vboxはありません。日本語のメタデータ・しおり、図表参照、章別の図表番号も確認しています。`caption`が独自スタイルを認識せず既定値を使用する警告は残ります。試問予稿も1ページでコンパイル・描画確認済みです。研究上の未検証事項は、移植元の記述と[完成報告](../docs/research/manuscript_completion_report.md)を引き継ぎます。

## Copyright, License

Copyright (c) 2015-2020, Shigemi ISHIDA

**DO NOT REDISTRIBUTE THIS PROGRAM NOR A PART OF THIS PROGRAM.**
