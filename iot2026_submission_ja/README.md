# 日本語論文：検証待ちの完成ドラフト

2026-10-08。`main_ja.tex` と `references.bib` がソース、`main_ja.pdf` が確認用PDFです。図1はTeX内のTikZ、表9点も同じTeX内にあります。外部画像やLLM APIはビルドに不要です。

本稿は保存済み評価結果を使う内部ドラフトです。正式な投稿許可・研究検証完了を意味しません。

- [完成報告と採用成果物](../docs/research/manuscript_completion_report.md)
- [STN検証待ちの内部記録](../docs/research/stn_boundary_pending_validation.md)
- [投稿前TODO](AUTHOR_TODO.md)

## 確認済みコンパイル手順

このディレクトリで実行します。TeX Live 2026のXeLaTeX、BibTeX、latexmk、acmart v2.16とmacOSのHiraginoを使用しました。

```sh
latexmk -xelatex -interaction=nonstopmode -halt-on-error -no-shell-escape -outdir=build main_ja.tex
cp build/main_ja.pdf main_ja.pdf
latexmk -c -bibtex-cond1 -outdir=build main_ja.tex
```

既存のLuaLaTeX用分岐も維持していますが、今回の検証はXeLaTeXのみです。別環境では日本語フォントとTeX依存パッケージが必要です。ビルドは評価や生成処理を呼びません。

## 論文ファイルの整理

2026-10-14に、原稿と過去の査読版に付随する再生成可能なビルド補助ファイル（`.aux`、`.log`、`.bbl`、`.blg`、`.fls`、`.fdb_latexmk`、`.out`、`.xdv`）、PDF確認用PNG、図のPNGプレビュー、`.DS_Store`を削除しました。原稿の`.tex`と`.pdf`は内容を変えず保持しています。上記の最後のコマンドは、PDF保存後に`build/`内の補助ファイルを削除します。

`references.bib`は参考文献の再生成に必要です。英語稿・旧査読稿が使う`img/`内のPDF・EPS画像、図の再生成スクリプト、執筆・出典・TODOの記録も保持します。`.bbl`はBibTeXで再生成できるため保存不要です。

## 検証結果と投稿制約

PDFは11ページ、US Letter、sigconf二段組。未定義引用・参照、Overfull hbox/vboxは0です。引用11件と保存表の数値を照合し、全ページを目視確認しました。フォント代替と内部稿用のACM reference block非表示に関する警告は残ります。

[IoT 2026公式CFP](https://iot-conference.org/iot2026/call-for-papers/)は英語・本文図表8ページ以内・参考文献別枠です（2026-10-08確認）。日本語稿はこの制限に未適合で、正式英語稿の作成と圧縮、付録の扱い・投稿トラックの確認が残ります。GitHubソースリンクの著者識別性も査読版で再確認してください。

旧 `SOURCE_FILES_USED.md`、`RESULTS_DISCUSSION_MAP.md`、`RQ_EVIDENCE_MAP.md`、英語稿、過去の査読PDFは過去版の資料です。今回の出典・RQ対応・TODOは完成報告を参照してください。内部作業記録やローカルパスを投稿ZIPへ含めないでください。
