# 現在のチェックポイント

更新日 2026-12-01。状況と保存先は[採点記録](../docs/research/offline_scoring_readiness_2026-12-01.md)。

- 評価5は7種、評価9は72条件の非LLM baselineを両モデルで共用。準備は [prepare_saved_baselines.py](../scripts/prepare_saved_baselines.py)、採点は [run_saved_pattern_scoring.py](../scripts/run_saved_pattern_scoring.py)。[オフライン手順](../docs/operations/offline_scoring_guard.md)を参照。
- Solは評価5・9の比較採点済み。Opusのパターン完了は評価5が0/5 run、評価9が143/360 run。残りのLLM成果物が正式に揃えば、同じbaselineで採点できる。
- 評価6は実観測終端でSol Full・StrictとOpus Strictを正式採点済み。Opus Fullは同モデルの14日提案5 runが未充足。
