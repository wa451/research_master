# 現在のチェックポイント

更新日: 2026-10-29。対象: `codex/fix-stn-boundaries` の再生成前の実装修正。mainへ未マージ。

- 先行commit: STN境界 `49768a1`、Hestia初期値の正式条件統一 `0f0ede9`。
- 追加修正: 照合の連続性・日/帯、入力区間/holdout期間、安定sort/状態表の列整列、Full/Strict生成契約とrequest記録、空/不正Strict、旧batch run ID、自動baseline cache、独立snapshot、比較集計と旧補助指標。
- 範囲・根拠: [実装確認と監査全項目の判定](../docs/research/implementation_readiness_2026-10-29.md)。prompt指示文と組立てを保持。既存データ・成果物・数値を変更せず、実API呼出し0。
- 残る判断: H5のrun/pooled推定対象、H6の旧評価4、GTの夜間覚醒の意味、既存記録と公開版の対応、STN修正後の再生成・条件再選定・再採点。上記文書の未決事項を解消済みとみなさない。
- 開始時から存在する修論フォルダの未追跡ファイルには触れない。
- **最終検証:** 親406 unittest・Hestia130 pytest成功。構文、未定義名/再定義、対象argparse help、文書参照確認済み。既存全体lint/formatの違反は別事項。
