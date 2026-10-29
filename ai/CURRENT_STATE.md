# 現在のチェックポイント

更新日: 2026-10-29。対象: `codex/fix-stn-boundaries`、main未マージ。

- [C1/H7/H3監査結果・再実行計画](../docs/research/reviewer_c1_h7_h3_audit.md)を正本とする。C1検証`568130f`、H7 carry-in補修`e034a8b`、H3イベント/9カテゴリ`c26e3ff`、後続commitでオフライン監査を追加。
- C1: Aruba116 STNすべて値が変化、代表状態/センサ不変。本番kernelと独立oracle一致。過去request証跡不足で再利用証明なし。
- 保存済みパターン180 runを診断採点。旧36集計F1は保存値を再現。Eval7 best=10/2/14日は維持、下流へ条件反映なし。
- ダッシュボードの旧30分欄を無効化、6/7はnineを明示。関連44テスト成功、ライブUI未操作。
- 新Wake-upは[主睡眠終了イベント](../docs/research/wakeup_event_definition.md)。旧30分はlegacy感度のみ。新10カテゴリ統合は未決、9カテゴリと独立イベント指標を分離。
- 出力は`results/reviewer_c1_h7_h3_audit/`。親423 unittest/Hestia130 pytest成功、旧34879ファイルhash一致、API呼出し0。
- 残作業: 修正STN入力でのLLM再生成・再選定・下流再採点。Fable全探索、Hestia C1入力差分、H5/H6などの研究判断は未解決。今回の診断値を修正入力での正式性能としない。
- 開始時からある修論フォルダの未追跡ファイルには触れていない。
