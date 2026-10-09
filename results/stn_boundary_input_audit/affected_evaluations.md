# 評価ごとの由来と再利用条件

歴史的LLM requestの判定は全対象INDETERMINATE。下表の「再生成」は修正後入力に対応した結果を主張する場合の対応条件であり、今回は一切実行しない。

| Evaluation | 保存パターンの由来 | 再生成が必要か / 維持条件 |
| --- | --- | --- |
| 5 | 両モデル aruba_individual_10_2_154days / picture同条件の4帯STN。修正版fragmentationは同じpatternsを参照 | STN差のあるProposed時間帯は原則再生成後に再採点。ルール/頻度の保存patternsはLLM再生成対象外。STN由来Transitionは修正後STNでoffline再抽出・再採点を検討。 |
| 6 Full | 両モデル aruba_individual_10_2_14days。directはllm_direct同条件time_split | Proposedは差のある帯/runが対象。LLM-onlyはSTN変更だけなら維持可。 |
| 6 Strict | 同じK10h2/14日STN＋共通state table/prompt。Proposedとdirect各5run | Proposedは差のある帯/runで原則必要。directはrepresentation系列/promptを固定する限り維持可。 |
| 7 | Solの保存14日K/h条件。各conditionのpicture STNと生成checkpoint | 差のある条件・帯が対象。今回の比較でK/hを再選択しない。Fable全条件正式評価は未実施。 |
| 8 | 両モデル8_vs_llm_own_id_fixed/tertile, fixedはEvaluation6 Fullのdetails/occurrencesを参照 | 独立LLM生成はない。Eval6 Proposed更新時は所有ID照合とfrequency層をoffline再集計。direct維持ならその入力は再生成不要。 |
| 9 | 両モデルHestia duration/fullのgenerated fingerprints。preparedが各network/promptをhashで固定 | 差のある条件・seed・train日数・時間帯・LLMrunを原則再生成。frequency等non-LLMは個別に境界依存を確認し、必要時offline再抽出/再採点。 |
| 10 | 両モデル21日trainの別実装network、preparation fingerprint e04c8b945960b93eの5run | STN/候補prompt一致を確認できた帯では境界修正のみを理由とする再生成は不要。歴史的request完全一致の証明は未達。 |

保存入力の差があってもLLM出力差を断言しない。正規化一致でも同じ出力を保証しない。Comparison impossible条件はlegacy再構築の不一致原因を先に追跡する。状態表を変えない今回の境界処理だけでは、LLM-onlyの既存系列・ADL採点を変更する理由はない。ただしProposedとの比較表はProposed更新後に対応runで再集計する。

再採点だけで済む範囲は、新LLM出力を必要としない既存direct/non-LLMパターンの評価集約、Evaluation8の再集計等である。STNに基づくTransition baselineはLLM不要だが候補のoffline再抽出が必要になる場合がある。Evaluation10一致条件、STNを使わないdirect条件は入力・評価規則を固定すれば再実験なしで維持可能。ただしこれを未確認のrequest EXACT_MATCHと表示しない。

本番修正・LLM再生成・再採点・論文更新は本監査では未実施。
