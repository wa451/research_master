# オフライン採点ガード

`scripts/offline_scoring_guard.py` は、採点専用のPythonプロセスが使うための補助機能である。`install(output_directory)` は以後のネットワークソケット、子プロセス、指定先以外へのファイル変更を監査フックで拒否し、`BPM_ALLOW_EXTERNAL_API=0` を設定する。監査フックはプロセス終了まで解除できないため、親プロセスやStreamlitプロセスではなく、採点処理専用のプロセスで採点コードの読み込み前に導入する。

これはPython内の事故防止策であり、OSレベルの完全なサンドボックスではない。入力のrelease・モデル・条件・ハッシュや、採点の研究上の正当性を検証するものでもない。評価ごとの入力検証と成果物の前後照合は下記の採点経路で行う。

## 保存済みパターンの採点

ダッシュボードの正式実験の「評価・採点のみを実行」は、別プロセスで次のCLIを起動する。採点先はリポジトリの `results/` 配下の未作成パスを使う。終了時の `offline_scoring_receipt.json` は、採点を完走し、対象入力のファイル一覧・ハッシュが開始前と一致した場合に保存される。途中で停止した場合は実行ログを確認し、再試行には別の保存先を使う。

```bash
.venv/bin/python -I -B scripts/run_saved_pattern_scoring.py \
  <5|6-full|6-strict|7|8|9|10> <凍結releaseディレクトリ> <新しい保存先> <採点引数>
```

- 評価5・8は正式画面の「採点条件とコマンド」で入力を確認できる。評価5の共用baselineは `--baseline-manifest <baseline_manifest.json>` と `--enable-fp-growth-baseline` で指定する。現在の正式入力と抽出条件を照合してからfrequency、rule 3種、FP-Growth 2種、既定のtransition_probabilityを読む。空欄のlow-information真偽列と診断用ratioは従来どおり。
- Opus評価5が評価8の154日パターンを使う場合、位置引数の凍結releaseに生成元の評価8を指定し、`--equivalent-evaluation5-release` に対象の評価5 releaseディレクトリを指定する。状態系列・状態定義・パターン引数には評価8側の検証済み入力を使い、出力先は `evaluation5_opus55_v1` 配下の新規パスとする。両方の凍結計画や元応答を照合できない場合は採点を中止する。
- 評価6 Fullは選定manifest、同一モデルの評価7提案手法release、両手法のrun 1、状態系列、ラベル元ログを指定する。Strictは選定manifestと `--saved-strict-dir` で一対の手法を指定する。どちらも5 runを確認し、採点をDay 155–220に限定する。正式な保存済み経路は観測された末尾まで採点する。日付境界までの感度比較は `--end-policy calendar-reference` を使い、別の保存先を指定する。
- 評価7は追加の採点引数を取らない。凍結済みの28条件×5 runを直接読み、Solの既存選定先は変更しない。Opusの最適条件は参考値で、下流で使うSolの選定記録と区別する。
- 評価9は当該releaseの `source/.venv/bin/python` を使い、`--model-id` を指定する。3/7/14/28日ごとに18条件×5 runを照合し、保存済みLLM結果の集計と診断を新しい保存先に書く。共用frequencyの比較には `--method both --frequency-root <共用baselineディレクトリ>` を渡す。
- 評価10は `--inputs`、`--verification`、`--generated` と `--method llm|both|frequency` を渡す。`both` は保存済みfrequency候補も採点する。

## 評価5・9の非LLM baseline準備

準備は採点と別のプロセスで行う。保存先には `results/` 配下の新規ディレクトリを指定する。評価5の `ARUBA_INPUTS` は凍結済みの `input_preparation_154.json` があるディレクトリ。評価9はrelease内の正本 `inputs/` を使い、3/7/14/28日ごとに18条件のfrequencyと完了記録を書く。

```bash
.venv/bin/python -I -B scripts/prepare_saved_baselines.py \
  5 "$ARUBA_RELEASE" "$ARUBA_BASELINES" --preparation "$ARUBA_INPUTS"
"$HESTIA_RELEASE/source/.venv/bin/python" -I -B scripts/prepare_saved_baselines.py \
  9 "$HESTIA_RELEASE" "$HESTIA_BASELINES"
```

正式画面の共用baseline参照先は、評価5が `results/offline_baselines/evaluation5/aruba_154_<K>_<h>/`、評価9が `results/offline_baselines/evaluation9/<release ID>/`。入力が揃えば同じbaselineを各モデルの採点コマンドに指定できる。各モデルのLLMパターンと出力はモデル別に保存する。

## 採点を保留する条件

評価6 Fullの旧互換経路は欠損runを手法ごとに除外し、カテゴリ・時間帯の結果を全詳細行からpoolする。たとえば片方の手法だけで難しいrunが欠損すると、手法別の平均は異なる試行を比較する。共通runによるpaired比較はその差を抑えるが、両手法が成功した試行に対象が偏る。全予定runを分母にする集計は失敗も評価に反映できるが、欠損を0点にする場合は解釈と罰則を事前に決める必要がある。完全runを求める現行の正式経路を主比較の前提とし、欠損の扱いは [KI-09](../research/known_issues.md#ki-09) で扱う。評価8の比較表示で使う詳細行も集計単位を混同しない。

評価6の設定上のDay 155–220は維持する。正式採点の実効終端は、元ログの最終センサー記録と予定の日付境界の早い方。Arubaでは2011-06-11 23:58:10.004834から翌日0時までの109.995166秒を除く。正解ADLと状態系列には同じ半開区間を適用し、観測内の未ラベル区間には従来の `no_adl_overlap` を適用する。評価8の旧30日scopeは互換用途で、今回の154日正式結果と比較しない。9カテゴリADL、own-IDによる照合、同一物理区間の一意化、run内の三分位と固定帯の集計は既存仕様を使用する。
