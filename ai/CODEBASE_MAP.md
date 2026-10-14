# 作業入口の索引

初回確認: 2026-09-09。結果閲覧・執筆の入口更新: 2026-10-01。該当行から必要な参照だけ読む。詳細仕様はリンク先docsに置く。

| 作業 | 最初の参照・実装 | 最小テスト |
|---|---|---|
| 評価1〜10 | [評価番号別ルート](EVALUATION_ROUTES.md) の該当節 | 同じ節に記載 |
| 前処理・Sample-and-Hold・遅延OFF | [pipeline](../docs/architecture/pipeline.md) → [state_vectors.py](../src/behavior_pattern_mining/data/state_vectors.py) | [test_state_vector_and_transition_utils.py](../tests/test_state_vector_and_transition_utils.py) |
| 代表状態・ハミング写像 | [state_mapping.py](../src/behavior_pattern_mining/states/state_mapping.py)、代表状態の抽出は下行の統括クラス | [test_state_mapping.py](../tests/test_state_mapping.py) |
| 遷移・network・図/JSON出力 | [transitions.py](../src/behavior_pattern_mining/network/transitions.py)、統括 [state_transition_visualizer.py](../src/behavior_pattern_mining/visualization/state_transition_visualizer.py) | [test_state_vector_and_transition_utils.py](../tests/test_state_vector_and_transition_utils.py)、出力統括は [test_core_logic.py](../tests/test_core_logic.py) |
| ラベル付きCASASからnetwork構築 | [run_build_network_from_labeled_casas.py](../scripts/run_build_network_from_labeled_casas.py) | [test_run_build_network_from_labeled_casas.py](../tests/test_run_build_network_from_labeled_casas.py) |
| baseline | [frequency.py](../src/behavior_pattern_mining/baselines/frequency.py)、[transition_probability.py](../src/behavior_pattern_mining/baselines/transition_probability.py)。FP-Growth系は [adl_correspondence.py](../src/behavior_pattern_mining/evaluation/adl_correspondence.py)、direct-logは評価3 | [test_core_logic.py](../tests/test_core_logic.py)、評価5は [test_adl_correspondence.py](../tests/test_adl_correspondence.py) |
| LLM抽出・応答解析・prompt | [run_llm_extraction.py](../scripts/run_llm_extraction.py) → [pattern_extractor.py](../src/behavior_pattern_mining/llm/pattern_extractor.py)、共通解析 [client.py](../src/behavior_pattern_mining/llm/client.py) の `parse_pattern_records`。編集前に [保全判断](DECISIONS.md) | [test_llm_response_parsing.py](../tests/test_llm_response_parsing.py)、[test_llm_prompt_files_unchanged.py](../tests/test_llm_prompt_files_unchanged.py) |
| Web・Streamlit | [dashboard文書](../docs/operations/dashboard.md) → [streamlit_app.py](../app/streamlit_app.py) UI、[command_builder.py](../app/command_builder.py) の `build_evaluationN_steps`、[utils.py](../app/utils.py) 実行支援 | 評価ルートのテスト。UI一般の専用テストは未整備 |
| 設定・既定値 | [設定の注意](../docs/architecture/code_inventory.md#共通設定の注意) → [default.yaml](../configs/default.yaml) → [config.py](../src/behavior_pattern_mining/config.py) → [experiment_config.py](../experiment_config.py)。全CLIに伝播するとは限らない | [test_core_logic.py](../tests/test_core_logic.py) |
| 成果物・再現手順 | [artifact_policy](../docs/operations/artifact_policy.md)、[experiment_reproduction](../docs/operations/experiment_reproduction.md)、[paper_parameters](../docs/research/paper_parameters.md) | 対象producer/consumerのテスト |
| 人向け結果閲覧・論文執筆 | [引継ぎ](RESULTS_AND_WRITING.md) → [人向け入口](../docs/research/README.md)、[catalog](../docs/research/result_catalog.json)、[viewer](../support/research_browser.py)、[HTML](../assets/research_browser.html) | [test_research_browser.py](../tests/test_research_browser.py)、`python3 support/research_browser.py --check` |
| 修士論文の本文・組版 | [修論README](../卒論_修論テンプレート/README.md) → [main.tex](../卒論_修論テンプレート/main.tex)と章別TeX。最新日本語論文を移植、A4・12pt・元テンプレートの書式を維持 | READMEのpLaTeX＋pBibTeX＋dvipdfmxビルド、引用・参照・図表の確認。研究実験は不要 |
| Hestia・合成データ接続 | 評価9ルート → 必要時 [hestia_dataset_integration](../docs/integrations/hestia_dataset_integration.md)。`Hestia/` は親Git管理外の独立repo、通常探索に含めない | 評価9ルート |
| SwitchBot実宅ログ | 評価10ルート → [switchbot_logger](../docs/integrations/switchbot_logger.md)。`data/switchbot/` と派生成果物はGit管理外 | 評価10ルート |

## 流れと探索境界

- 通常CSV → [run_build_network.py](../scripts/run_build_network.py) → `StateTransitionVisualizer.main` → 前処理 → 代表状態抽出・写像 → 遷移集計 → 状態表・時間帯別JSON → LLM / baseline → 評価。
- `data/`・`new_labeled_data/` は入力、`state/` は状態表、`picture/` は図とLLM入力の遷移JSON、`output/<model>/` はbaseline・中間物・state series・ログ、`results/<model>/` はLLM出力・checkpoint・後段評価。成果物を確認する時だけ対象runの必要なファイルを読む。
- `scripts/` は実行入口だが評価5〜8には入出力・集計も残る。`src/` だけ検索して調査完了としない。全体像が不足する場合のみ [code_inventory](../docs/architecture/code_inventory.md)、全Python台帳が必要な時のみ [python_file_inventory](../docs/architecture/python_file_inventory.md)。
- 旧入口 `run_build_network.py`、`run_baselines.py`、`run_all.py`、`run_llm_eval_batch.py` は引数を解析せず実処理へ進む。`--help` による安全確認は禁止。他の入口も委譲先・import時処理を確認してから実行する。

## 確認コマンド

- 対象テスト1件: `uv run python -m unittest discover -s tests -p 'test_adl_correspondence.py'`（ファイル名を対象に置換）。全体テストは必要時のみ `uv run python -m unittest discover -s tests`。
- メモ/skill参照の検査: `python3 .agents/skills/codex-memory-maintenance/scripts/check_context.py`。内容の正しさ・研究仕様・外部URLの到達性は検証しない。
