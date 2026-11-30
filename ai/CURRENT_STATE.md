# 現在のチェックポイント

更新日: 2026-11-30。Hestia正式生成は未開始。外部APIは明示許可まで使用しない。

- 評価9はユーザー確認により、検証済み評価7選定値K=15/h=0・平滑化5秒を使用。選定release `d243a2b55c528bf367c8b356c97330deb72a4f3c439ad4f48abf88f43cc16806` のmanifestを画面の検証・開始時に照合する。
- 新release `540a66ea7547b445724261dd3e07f0cb21f13d99eb538ef5974aa743dd0d4fe7` は `artifacts/hestia_parallel_generation/`。72条件を新規前処理し144契約・2,880要求（両モデル各1,440）を検証。正式送信・応答・pendingは0件。旧K=10/h=2 releaseは変更せず保持。
- 評価9の操作は `app/hestia_formal_generation.py`、入口は `scripts/run_hestia_generation.py`。両モデルの実workerを通信遮断下でモック検証。AWS利用条件とvenv全体の改変検出は未確認。
- 評価5〜10のOpus対応は別worktree `hestia-parallel-generation` のコミット `0abcdca` から継続。評価9以外の画面・worker・下流release接続は未完了。下流K/hはSol評価7選定を共用する方針。
