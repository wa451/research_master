# 正式再生成の凍結記録

準備1〜4の[実行・評価protocol](../../docs/research/regeneration_protocol_2026-10-30.md)と[機械可読条件](../../configs/regeneration_protocol_20261030.json)を、生成用commit `a15078538956cbce520adaad1c49cd21f9fe4024`で固定した。

- [freeze_manifest.json](freeze_manifest.json)：216個のコード・公開設定・prompt・lockのSHA-256、Python 3.12.2、主要依存バージョン、protocol全文。データ・秘密情報・LLM応答は含まない。
- release SHA-256：`c4d5129c19b0224dc37500323b1a459428e814ab0cd5fddde84b13fa93f16d61`。
- 2026-10-30検証：親445 unittest、Hestia130 pytest成功。対象argparse CLI help・新規Python構文・prompt本文/組立ての固定テストも成功。
- 両モデルの凍結runtime設定と、4時間帯のformal generation contractを一時ディレクトリでread-only検査した。API呼出し・パターン生成・旧成果物の更新は0。未コミットの論文編集はこの凍結の対象外。

```bash
.venv/bin/python scripts/freeze_generation_release.py check \
  --manifest artifacts/regeneration_release_20261030/freeze_manifest.json

export BPM_GENERATION_RELEASE="$PWD/artifacts/regeneration_release_20261030/freeze_manifest.json"
```

コード・設定・prompt・Python/依存環境が変わると検査で停止する。変更後の値を既存manifestへ書き換えない。正式実行は新namespace `regeneration_20261030_v1`を使い、全5 run・全時間帯を確認する。旧CLIの既定値はこのprotocolの代替ではない。

次に行うのは準備5（正式入力の実例確認）と6（別途依頼する実APIの小規模通し確認）。新しいK/hの選定、正式な性能評価、人手評価は未実施である。
