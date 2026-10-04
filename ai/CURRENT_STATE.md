# 現在のチェックポイント

更新日: 2026-10-04。対象は研究コードの信頼性・再現性監査。以前の集計機能・閲覧整備を再実装する作業ではない。

- **監査完了**: [報告書](../docs/research/reliability_audit_2026-10-04.md)にpipeline、評価6〜9、保存形式、重要度別の根拠、再実験範囲、投稿前チェックリストを集約。対象codeは `dd3444ce6098eb41dd39ada484ef144c17acdc26`。
- **最優先**: C1の時間帯networkが日を跨ぐgapをduration/edgeへ算入。選定Aruba成果物でも確認。H1のcheckpoint provenance、H2の空予測/不正record、H3のWake-up定義も再生成前に解決方針が必要。
- **再集計で対応**: H4の評価9比較表はseed内run平均を省略、H5の評価6/7時間帯表はpattern pooling。修正と再実験の区別は報告書の一覧を参照。
- **検証**: 親321・Hestia127 tests成功、追跡Python171ファイル構文成功。既存resultsのread-only集計は3,694 records / 789 groups / 1,105 warnings。results全22,794ファイルのhash変更・欠損0。snapshot9,041ファイルはhash一致だが元と同inode（H10）。
- **変更範囲**: 監査文書・再現資料・研究入口・本メモだけ。研究コード、テスト、dataset、既存resultsは未変更。実API呼出しなし。
- **残作業**: ユーザーと研究上の定義を確定し、修正・新出力先での再実験・掲載表更新を行う。本監査では未実施。人手採点・論文執筆等も完了と推測しない。
- **作業ツリー**: 開始時からの未追跡 `state/` 生成物は触らず、stageしない。Hestiaは現在親repoに追跡されており、独立repoとする旧memoryは実態と異なる。
