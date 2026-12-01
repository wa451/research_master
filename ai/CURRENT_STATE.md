# 現在のチェックポイント

更新日 2026-12-01。状況と保存先は[採点記録](../docs/research/offline_scoring_readiness_2026-12-01.md)。

- 評価5は7種、評価9は72条件の非LLM baselineを両モデルで共用。準備は [prepare_saved_baselines.py](../scripts/prepare_saved_baselines.py)、採点は [run_saved_pattern_scoring.py](../scripts/run_saved_pattern_scoring.py)。[オフライン手順](../docs/operations/offline_scoring_guard.md)を参照。
- Solは評価5・9の比較採点済み。Opus評価5も、専用releaseと同等の凍結計画を持つ評価8の20応答・5 runと共用baselineで正式採点済み。Opus評価9は143/360 run。
- 評価6は実観測終端でSol Full・StrictとOpus Strictを正式採点済み。Opus FullはLLM-onlyの20応答を検証済みで、14日提案の5 run×4帯が未充足。Opus評価8・10の既存正式結果も再照合済み。
