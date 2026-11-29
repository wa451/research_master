# Hestia正式生成準備の中間記録

この記録は準備完了や生成開始の許可を示さない。外部API、実推論、採点、条件選定は実行していない。

## 既存計画と規模

正式再生成プロトコルは評価7に依存しない固定条件で、compact・corridor・branchedの各住宅にbase・large variabilityの2条件、seed 11・22・33、K=10、h=2、平滑化5秒、学習3・7・14・28日、共通test Day 29–35、各5 runを定める。生成手法はSTNを用いる提案手法。形式上の生成予定はモデルごとに6×3×4×5×4=1,440要求、2モデルなら2,880要求である。これは計画からの算術値であり、生成契約の作成・照合を完了した数ではない。

ユーザーが指定した新モデルIDは `us.openai.gpt-6.2-sol` と `us.anthropic.claude-opus-5-5`。既存の機械可読プロトコルは旧モデルIDのままなので、新モデル用の正式プロトコルとreleaseを改めて用意する必要がある。旧Full 21日計画の追加可否は独断で決めない。正式CLIの `generate` は正式releaseでは拒否され、共通testを使うduration経路を要求する。

## 確認事項

- `.venv/bin/python` の `hestia-cleanroom-sim` は元作業ツリーの `Hestia` をeditable installしている。凍結作業ツリーとの分離は未実装・未検証であり、正式実行不可。
- `output/gpt-5.6-sol/9_hestia/duration_regeneration_20261030_final` にraw 18件、期間別window 72件が存在する。raw 18件の `generated.json` に記載されたファイルは全て実ファイルとハッシュ一致した。ただし旧記録に新release IDはなく、現行のformal guardは別releaseとして拒否する。ハッシュ一致だけで新実験への再利用を許可しない。
- `results/reviewer_pre_generation_20261030/formal_preparation_duration.json` は旧準備のsource commitを `5411191e7fa2e5a795a4ed1118c046abbab3a3e2` と記録する。データと全設定の新releaseへの引き継ぎ・実際のworkerのimport元検証は未完了。
- raw 18件の生成ソース記録は全件同一で、記録された21ファイルのハッシュは上記commit内の該当ソースと一致する。計画記録の6条件、seed 11/22/33、28+7日、K=10、h=2、平滑化5秒、5 runも現行計画と一致した。ただし、記録から当時の実import元・依存環境までは確証できていない。新releaseへの正式な引き継ぎも未実装のため、再利用の可否は未確定。
- 旧Hestia workerは既に削除済みの「単身高齢者宅」という記述を必須としており、現行promptの入力準備はそこで失敗する。共有promptをそのまま使用し、旧属性が再登場した場合に拒否するよう修正した。抽出指示と研究条件は変更していない。
- Hestiaの `research.extract` は旧互換経路に不正な完了出力を退避して該当checkpointを消す処理を持つ。正式モードではこの処理を拒否し、元応答・checkpoint・pendingを残して停止するようにした。独立要求の継続・再送防止について、実際の共通生成処理と組み合わせた確認が必要である。

## 未完了

凍結環境の分離と実worker検証、全入力の生成元・状態系列・STN対応、共通修正と失敗継続の統合検証、新モデル用release・正式契約の作成、使用量・費用の算出、生成専用の実行手順は未完了。旧入力に新しいrelease情報を付けることで形式的に完了扱いにしてはならない。AWS側のモデル利用権限、クォータ、実token数、現行料金も未確認。

評価7の既存release・旧成果物は変更していない。外部API呼び出しは0回。
