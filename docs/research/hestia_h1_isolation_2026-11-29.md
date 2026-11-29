# Hestia raw生成環境の固定

H-1の対象はセンサログのローカル生成のみ。LLM、API、採点、評価、条件選定は実行していない。旧成果物と評価7 releaseは変更していない。

`scripts/hestia_h1_isolated.py` は、親リポジトリのコミット `5411191e7fa2e5a795a4ed1118c046abbab3a3e2` のHestiaソースと期間計画をGitから独立コピーし、Git blobと実ファイルを照合する。専用venvを新規作成し、既存環境の依存ライブラリをオフラインで別ディレクトリへコピーする。editable installの `.pth` はコピーしない。依存ファイルのSHA-256とバージョン、ソースの全blobを記録し、実workerの処理前後に照合する。`-I -B` でPythonを起動し、PYTHONPATHとユーザーsiteを使わない。親はHestiaをimportせず、workerがsnapshotのimport元を検査する。socket通信は禁止する。

workerの正常経路、開発ツリーのPYTHONPATH混入、別Python、ソース変更、ソースmanifestの変更、依存バージョンの不一致をテストした。workerは実際のHestia `experiments.artifacts.generate` を実行し、モックしていない。これはrawシミュレーション用workerであり、後続のLLM前処理用 `research_worker.py` の隔離確認はH-2以降に残る。

## 今回生成したrawログ

生成先: `output/hestia_h1_frozen_5411191_20261129/full/runs/`。正式入力候補はcompact・corridor・branchedのbase/variableの6条件×seed 11/22/33、35日間の18件。先に2日smokeと35日1条件を別ディレクトリで検証した。センサログは計109,404行である。

新旧18件の `generated.json` と、同記録が列挙する全ファイルのハッシュが一致した。センサイベントの日時・ID・値・順序、活動ログ、scenario、run設定もファイル単位で完全一致する。旧ログ自体は当時のimport元・依存環境の記録が不十分なため正式入力とせず、新環境で再生成したログを正式入力候補とする。

生成情報は同じディレクトリの `provenance.json`、`environment.json`、`full_worker.json`、`comparison.json` と各 `generated.json` に保存。実行時のランナーは `runner_used.py` に保存した。これはリポジトリにコミットしたランナーの整形前の版で、生成後にlint向けの整形・import順序の変更を行った。環境はPython 3.12.2、pydantic 2.13.4、pydantic-core 2.46.4、simpy 4.1.2、PyYAML 6.0.3、networkx 3.6.1、typing-extensions 4.16.0。

再現手順は `python scripts/hestia_h1_isolated.py init --directory <未使用の絶対パス>` の後、`run --directory <同じパス> --mode smoke`、`first`、`full`。各出力は既存の場合に上書きを拒否する。H-2の成果物検証・形式違反後の継続、H-3の正式releaseと生成契約は含まない。OS・Python本体のバイナリと標準ライブラリはコピーしておらず、他のマシンでの同一環境は未検証。
