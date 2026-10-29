# 現在のチェックポイント

更新日: 2026-10-30。対象: `codex/fix-stn-boundaries`、main未マージ。

- [再生成前の最終確認](../docs/research/pre_generation_readiness_2026-10-30.md)と[正式protocol](../docs/research/regeneration_protocol_2026-10-30.md)を参照。C1/H7/H3の旧パターン診断は[追加監査](../docs/research/reviewer_c1_h7_h3_audit.md)。
- Hestia旧720 STNを全件再現、C1で全件変化、安定sortで656件追加変化。旧request本体がなく過去の実送信一致は証明不能。
- 正式入力: Hestia full36・duration144、Aruba状態系列56を新namespaceに準備。208未送信contract、両モデルHestia90組入力一致。LLM生成・再選定は未実施。
- 固定生成source=`17fab74`。worktree=`/Users/wataru/.codex/worktrees/frozen-regeneration-20261030/master-research`を保持。最終release=`results/reviewer_pre_generation_20261030/final_source_release.json`、実行前にfreeze check。
- ArubaはSol validationの9カテゴリF1で共通条件選定。Wake-upは別分母のイベント評価、旧30分はlegacy感度のみ。正式5 run完全性・再試行/空/不正/失敗をprotocolに固定。Hestia fullと共通test durationは混ぜない。
- 親448 unittest/Hestia130 pytest成功。旧35,029ファイルhash一致、API/network 0。対象外の修論編集中ファイルは保持。
- 次工程: 実API通し確認→修正入力でLLM再生成→validation再選定→共通条件の下流採点。未知のバグ不存在や修正後性能は未保証。新bestはまだ作成していない。
