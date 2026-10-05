# 長期設計判断

初回確認: 2026-09-09。結果閲覧の判断追記: 2026-10-01。採用済みの結論と理由だけを保持する。研究・互換性の基本制約は [AGENTS.md](../AGENTS.md) を正本とし、ここへ複製しない。

- **段階的分離**: 前処理・写像・遷移集計は純粋関数へ分離し、`StateTransitionVisualizer` の出力統括は残す。JSON・図・状態表の契約を維持するため。一括再設計や成果物ディレクトリ統合は行っていない。詳細: [refactoring_record.md](../docs/architecture/refactoring_record.md)。
- **互換設定層**: `experiment_config.py` の定数公開を残す理由は既存モジュール互換。YAMLが全CLI・パスを支配するとはみなさない。詳細: [code_inventory.md](../docs/architecture/code_inventory.md#共通設定の注意)。
- **LLM抽出の保全**: `tests/test_llm_prompt_files_unchanged.py` はprompt 2件と抽出Python 2件のファイル全体をSHA-256で固定する。構造整理でも失敗し得るため、単なる期待ハッシュ更新で通さず変更目的・LLM条件への影響を確認する。過去にもこの制約を理由に抽出2ファイルを整理対象外にした（下記履歴、現行テストと照合済み）。
- **Wake-up GTだけの修正（2026-10-05）**: rawの排泄・衛生行動と起床文脈を分離し、既存primary補正からのみWake-upを追加する。評価5もraw集合を共用。保存済みpattern/state/networkを保持し、通信・元成果物書込みを拒否する[再採点入口](../scripts/rescore_wake_up_ground_truth.py)で別採点する。評価7best変更時は下流へ伝播しない。STN境界の修正は再生成を要するため対象外。定義: [評価6](../docs/evaluations/evaluation_6_adl_interpretation_set.md#正解adl集合)。
- **評価5のlow-information**: 比率は診断専用でUseful/Contextlessの判断に使わない。旧列は空欄、旧閾値引数は受理して無視する互換契約。元集計ではFragmentationの比較可能pairが0でも率は0で、抑制効果の実証とは解釈しない。査読対応の別集計ではN/Aなので混在させない。詳細: [評価5](../docs/evaluations/evaluation_5_adl_correspondence.md)、[査読対応集計](../docs/evaluations/reviewer_response_final_pipeline.md)。
- **結果閲覧の分離**: ユーザーは成果物整理より人向け閲覧・考察・執筆支援を優先し、評価結果削除を禁止した。既存配置を保ち、標準Pythonのread-onlyビューと人向けdocsを追加。閲覧は保存済み表の行・列表示だけを変え、指標を再計算しない。許可ファイルとmetadataを限定し、秘密情報・blind keyを配信しない。根拠・検証入口: [結果引継ぎ](RESULTS_AND_WRITING.md)。
- **メモの分担**: 安全・共通手順はAGENTS、場所はCODEBASE_MAP、評価の文書/CLI/実装/テスト対応は [EVALUATION_ROUTES](EVALUATION_ROUTES.md) の該当節、理由は本ファイル、研究上の問題の正本は既存docs。情報を二重管理しない。保守とサイズ目安は [codex-memory-maintenance](../.agents/skills/codex-memory-maintenance/SKILL.md)。
- **読込方式**: 全メモ自動添付や全体探索は避け、番号が分かれば評価節へ直行する。skillsの名前・説明は発見用に短く、本文は対象作業時だけ読む。根拠: [公式AGENTS.mdガイド](https://learn.chatgpt.com/docs/agent-configuration/agents-md)、[公式skillsガイド](https://learn.chatgpt.com/docs/build-skills)。新skillはメモ保守に限定し、通常作業の入口は増やさない。

履歴の根拠（LLM保全の理由のみ）: provider `codex`; ctx session `ca2451ee-85d5-739e-bf5b-69eefcb4d8bd`; event `ddd43ce4-8b3a-76d9-a330-fb766eaf1f1e`; provider session `019f8834-a999-7053-9977-13e4b52e16c3`。通常は再検索不要。
