"""Generate the Japanese offline audit reports from saved audit tables."""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from scripts.audit_support.stn_boundary import sha, dump

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"results/stn_boundary_input_audit"


def table(headers, rows):
    return "| "+" | ".join(headers)+" |\n| "+" | ".join(["---"]*len(headers))+" |\n"+"\n".join("| "+" | ".join(map(str,row))+" |" for row in rows)


def main():
    manifest=json.loads((OUT/"audit_manifest.json").read_text())
    stns=list(csv.DictReader((OUT/"stn_diff_summary.csv").open()))
    requests=list(csv.DictReader((OUT/"llm_input_diff_summary.csv").open()))
    details=json.loads((OUT/"stn_diff_details.json").read_text())
    ordering=[]
    for row in stns:
        a=json.loads((ROOT/row["before_path"]).read_text())
        b=json.loads((OUT/row["after_path"]).read_text())
        nodes_a=[n["state_id"] for n in a["nodes"]];nodes_b=[n["state_id"] for n in b["nodes"]]
        edges_a=[(e["from"],e["to"]) for e in a["edges"]];edges_b=[(e["from"],e["to"]) for e in b["edges"]]
        ordering.append(dict(evaluation=row["evaluation"],model=row["model"],condition=row["condition"],time_band=row["time_band"],
            node_array_order_equal=nodes_a==nodes_b,edge_array_order_equal=edges_a==edges_b,
            node_membership_equal=set(nodes_a)==set(nodes_b),edge_membership_equal=set(edges_a)==set(edges_b),
            before_edge_order_sha256=sha(json.dumps(edges_a).encode()),after_edge_order_sha256=sha(json.dumps(edges_b).encode())))
    with (OUT/"serialization_order_diff_summary.csv").open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(ordering[0]),lineterminator="\n");writer.writeheader();writer.writerows(ordering)
    fingerprint_checks=[]
    for entry in details:
        if not entry["key"].endswith("/provenance"):continue
        _,model,condition=entry["key"].split("/",2);condition=condition.removesuffix("/provenance")
        prepared=ROOT/"output"/model/"9_hestia"/condition/"prepared.json"
        saved=json.loads(prepared.read_text())
        from scripts.audit_stn_boundary_inputs import file_sha
        mismatches=[name for name,digest in saved["files"].items() if file_sha(prepared.parent/name)!=digest]
        fingerprint_checks.append(dict(model=model,condition=condition,all_prepared_artifacts_verified=not mismatches,mismatches=mismatches))
    (OUT/"prepared_artifact_verification.json").write_bytes(dump(fingerprint_checks,True))
    other_checks=[]
    provenance=[]
    for model in ("gpt-5.6-sol","claude-fable-5"):
        strict=ROOT/"results"/model/"6_strict_ablation/aruba_individual_10_2_14days_holdout_test/manifest.json"
        data=json.loads(strict.read_text())
        checks={name:file_sha(Path(data[name]))==data["prompt_sha256" if name=="prompt_path" else name+"_sha256"]
                for name in ("source_log","state_table","prompt_path")}
        other_checks.append(dict(evaluation="6 Strict",model=model,manifest=str(strict.relative_to(ROOT)),checks=checks))
        ev10=ROOT/"results"/model/"10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_manifest.json"
        data=json.loads(ev10.read_text())
        checks={name:file_sha(Path(data[name]["path"]))==data[name]["sha256"] for name in ("source_log","state_table")}
        checks["prompt"]=file_sha(Path(data["llm"]["prompt_path"]))==data["llm"]["prompt_sha256"]
        other_checks.append(dict(evaluation="10",model=model,manifest=str(ev10.relative_to(ROOT)),checks=checks))
        ev5=ROOT/"results"/model/"5_pattern_quality_reviewer_fixed/evaluation5_summary.json"
        data=json.loads(ev5.read_text())
        provenance.append(dict(evaluation="5",model=model,source=str(ev5.relative_to(ROOT)),
            patterns_by_run=data["pattern_paths_by_run"],state_definition=data["state_attributes"]["path"],
            proposed_stn="picture/aruba_individual_10_2_154days/state_transition_{band}.json"))
        for mode in ("tertile","fixed"):
            ev8=ROOT/"results"/model/f"8_vs_llm_own_id_fixed/{mode}/evaluation8_summary.json"
            data=json.loads(ev8.read_text())
            provenance.append(dict(evaluation="8",model=model,frequency_mode=mode,source=str(ev8.relative_to(ROOT)),
                                  evaluation6_details=data["evaluation6_details"],input_summary=data["input_summary"],
                                  n_states=data["n_states"],hamming_threshold=data["hamming_threshold"],days=data["days"],
                                  proposed_stn="picture/aruba_individual_10_2_14days/state_transition_{band}.json"))
    (OUT/"other_manifest_hash_verification.json").write_bytes(dump(other_checks,True))
    (OUT/"evaluation_pattern_provenance.json").write_bytes(dump(provenance,True))
    inventory=[]
    for namespace in ("results","output"):
        for model in ("gpt-5.6-sol","claude-fable-5"):
            for path in sorted((ROOT/namespace/model).rglob("request.json")):
                data=json.loads(path.read_text())
                classification="smoke_test_metadata_not_research_call" if "api_smoke_tests" in path.parts else "prepared_fingerprint_not_request_payload"
                inventory.append(dict(path=str(path.relative_to(ROOT)),sha256=sha(path.read_bytes()),keys=list(data),classification=classification))
    (OUT/"request_evidence_inventory.json").write_bytes(dump(inventory,True))
    grouped=defaultdict(Counter)
    for row in stns:grouped[(row["evaluation"],row["model"])][row["stn_comparison"]]+=1
    summary=table(["Evaluation","Model","STN比較（時間帯入力数）","差分"],[(ev,model,"; ".join(f"{k}: {n}" for k,n in counts.items()),
                  "dwell / probability / edge / carry-in / ordering" if counts.get("Different values") else "下記参照")
                 for (ev,model),counts in sorted(grouped.items())])
    reqgroups=defaultdict(Counter)
    for row in requests:reqgroups[(row["evaluation"],row["model"],row["method"])][row["verdict"]]+=1
    reqtable=table(["Evaluation","Model","Method","Prompt（当時）","Request（当時）","判定 / 入力数"],
        [(ev,model,method,"復元不能","復元不能","; ".join(f"{k}: {n}" for k,n in counts.items()))
         for (ev,model,method),counts in sorted(reqgroups.items())])
    changed=[r for r in stns if r["stn_comparison"]=="Different values"]
    example=next(r for r in details if r["key"]=="6 Full/gpt-5.6-sol/aruba_individual_10_2_14days/Morning")
    ex=json.dumps({k:example[k] for k in ("artificial_edge_examples","dwell_changes","probability_changes")},ensure_ascii=False,indent=2)
    missing=manifest["unavailable"]
    report=f"""# STN境界修正前後のLLM入力監査

## 結論と証拠の範囲

日・時間帯境界の問題は現在の共通visualizerに存在する。保存STNと監査用境界修正STNを比較した。ただし対象の生成runに対応する実request bytes / request hash / 完全な成功時promptは保存されていない。**全LLM入力判定は INDETERMINATE**。保存STNの一致と歴史的requestの完全一致を区別する。修正後入力に対応したと既存パターンを確定する根拠は得られなかった。

対象STN比較 {len(stns)} 行、LLM入力 {len(requests)} 行。意味的な保存JSON差 {len(changed)} 行。評価間で同じ入力を共有する場合も評価別の行を残す。STN JSONのキー順だけを正規化し、nodes / edges配列順は維持した。成功応答checkpointの `state_transition_*.json` はLLM出力であり、入力STNとして扱わない。

監査元commit `{manifest['audit_source_commit']}`。歴史的commitは未確定であり、Hestiaのprepared記録にはファイルSHA-256を保存している。現在のコードを当時のコードと無条件に同一視しない。全比較の原ファイル、状態表、条件、run、時間帯、コード版、再構築方法、SHA-256はCSV / manifest / detailsに保存した。歴史的request hashがない欄は空欄であり、推定値で埋めていない。`reconstructed_before_*` は再構築候補、`corrected_*` は監査用候補のハッシュである。

## A. 原因と処理追跡

1. CASASテキストの二値イベントだけをセンサー写像でCSVへ変換する (`scripts/run_build_network_from_labeled_casas.py:103`)。個別センサー表現は既存の `configs/aruba_sensor_map_individual.json` に固定した。
2. `StateTransitionVisualizer.create_state_vectors` (`src/behavior_pattern_mining/visualization/state_transition_visualizer.py:320`) が初日00:00から指定日数の1秒格子を作る。Sample-and-Holdはイベント時刻以上の最初のサンプルへ反映し、同一センサー同一秒では最後の更新を採用する。イベント前は0、列順はセンサー順を維持する。
3. `data/state_vectors.py` のtrailing rolling maxで遅延OFFを適用する。監査は既存ADLモジュールの変化点による等価計算を利用し、dense格子とのfixture一致もテストした。Hestiaの同時刻ON/OFFは現行visualizerのpandas timestamp quicksort順まで再現し、元CSVの行順へ変更しない。最初のstable-sort候補は保存Aを再現しなかったため確定比較に使用せず、この違いを解消してから再監査した。K/h、平滑化、特徴定義は変更しない。
4. 生ベクトルの連続圧縮後、現行コードは変化点頻度の上位Kを代表とする。今回は再選択せず保存状態表を固定し、完全一致、最近傍Hamming、表の順での同距離tie-break、その他への写像を維持する。
5. `_filter_by_time_mode:428` は圧縮済み変化点の時刻だけを時間帯で抽出し、境界で継続中の状態を挿入しない。`compute_transition_matrix_by_modes:626` は全日の抽出点を結合したまま再圧縮して隣接pairを数える。`network/transitions.py:35` のprobabilityは各sourceの出辺回数で正規化する。日・時間帯の連続性チェックはない。
6. 同ファイルの `compute_state_durations:65` は抽出後timestamp差を滞在時間とし、最後だけ1秒とする。除外時間帯・翌日までの時間を同じ時間帯のdwellに含める。分母も変化点がある日だけになるため、無変化日の継続状態を表せない。
7. `_build_transition_export_payload:753` は状態表順のnodesと遷移辞書の初出順のedgesを3桁丸めで出力する。edge occurrence count / 日付 / time_bandはJSON本体に保存しない。時間帯はファイル名とpromptに載る。edge countは再構築Aが保存Aと完全/意味的に一致したときだけ比較し、元JSONの保存値とは区別する。
8. `llm/pattern_extractor.py:179` はSTNテキストをJSONコードブロックとしてtemplateへ埋め込み、時間帯の名称と範囲を入れる。代表状態のactive sensors、ADL定義、出力schemaはprompt/JSON内にある。Fullの別状態表は送られない。Strictは共通prompt内に状態表・時間帯・representation説明・STNを埋め込む。
9. `llm/client.py:651,765` の現行Converseは1件のuser message、system messageなし、modelId、maxTokens。Sol/Fableではtemperatureを省略する。schemaはprompt本文で指定され、別top-level schemaはない。監査用request候補はこのapplication kwargsだけであり、SDKの実HTTP bytesではない。

単に圧縮source timestampが前日というだけで人工的edgeとは数えない。修正後の正当な区間内遷移が同じ発生時刻に存在するかを照合する。境界で同一状態が継続する場合はcarry-inとして扱い、self edgeは作らない。観測がないgapを連結しない。境界ちょうどで異なる状態へ変わる場合は物理的な変化として区間には残すが、異なる日・時間帯に属するSTN edgeを新造しない。日・時間帯内の正当な変化は保持する。

Evaluation 10は別実装 (`evaluation/evaluation10_switchbot.py:344,365,376`)。1秒格子を日・時間帯ごとに分け、segment内だけでedgeを数え、dwellはsample countから計算する。今回の共通visualizer問題をそのまま適用しない。保存train segmentsでedge countsを確認し、元の二値イベントから固定代表表へ写像した監査区間でdwellも独立に確認した。

## B. 保存STNと境界修正STN

{summary}

`Comparison impossible` は現在の再構築legacy Aが保存Aを再現できない場合であり、B候補を境界だけの確定差分と主張しない。修正後STNは `corrected_stn/` に隔離した。代表状態定義の差、追加/削除edge、個別probability、dwell、回数差を `stn_diff_details.json` に保存した。配列順と集合の一致は `serialization_order_diff_summary.csv` で別々に記録し、edge順のSHA-256も保存した。node順変化 {sum(not r['node_array_order_equal'] for r in ordering)} 行、edge順変化 {sum(not r['edge_array_order_equal'] for r in ordering)} 行（集合の増減による変化を含む）。配列順だけを並べ替えて差を消していない。

Morning / Sol / K10 h2 14日 の具体例:

```json
{ex}
```

人工的edgeの回数が減っても、同じsource/targetに正当なedgeが残る場合はedge数が減らない。逆にcarry-inの正当なedgeが増える場合がある。edge数だけで一致や影響なしを判定しない。

## C. LLM入力とrequest保存状況

{reqtable}

研究対象の実request payloadは発見できなかった。request.jsonの分類とSHA-256は `request_evidence_inventory.json`。API smoke testのprompt hashは別の呼出しであり、正式runへ流用しない。Hestiaのrequest.jsonは `prepared_sha256` とmodelIdだけのfingerprintである。preparedからSTN・prompt・コードへ至るhash chainの照合結果と現行コードとの差をdetailsに保存した。prepared配下の全保存成果物も `prepared_artifact_verification.json` で照合し、一致 {sum(r['all_prepared_artifacts_verified'] for r in fingerprint_checks)} / {len(fingerprint_checks)} 条件。これにより保存STNへの由来が強くなるが、完全request bytesは復元できない。

Full/Eval7/Eval5はcheckpoint metadataにmodel、温度、maxTokens、成功attempt等があるが、prompt/STNの送信時hashがない。Strict manifestはsource / state table / promptをhashで記録するがSTN/完成prompt/request hashはない。StrictとEval10のmanifest hashを現ファイルと照合した結果は `other_manifest_hash_verification.json`。成功済みcheckpoint再利用時にmetadataが再出力され得るため、manifest日時だけを生成時点の証明にしない。Evaluation 10のpreparation fingerprint、source/state/prompt hashも実request保存とは異なる。Evaluation5のpattern入力とEvaluation8の継承元details/occurrencesは `evaluation_pattern_provenance.json` に保存した。

first-attempt候補promptの一致/差はCSVの `candidate_prompt_equal`、候補payloadの一致は `candidate_payload_comparison` で分離した。parse retryでは前回parse error文を追加するが、そのエラーと全attempt promptは保存されない (`pattern_extractor.py:389`)。成功attemptが2以上なら現行templateとSTNが分かっても成功promptの完全復元はできない。generation paramsがmetadataに不足する場合の候補maxTokensは現行8192であり、歴史的値の確定ではない。system messageも現行コード上の記述である。

差があることからLLM出力が必ず変わるとは結論しない。小さい差や正規化後一致から同じLLM出力を保証することもない。EXACT_MATCH / SEMANTIC_MATCH_ONLYの歴史的request判定は今回は0件。

## D–F. 再利用、再生成を回避できる範囲、次の作業

詳細は `affected_evaluations.md`。共通visualizer由来で保存STNが変わった条件では、既存LLMパターンを「境界修正後入力から得た結果」として利用する根拠がない。修正後STN対応を主張するなら原則として該当時間帯/runの新入力で再生成し、集約・評価を更新する。歴史的request証跡を発見できた場合は先に再判定する。今回再生成や正式再採点は行っていない。

LLM-onlyはSTNを入力しないため、今回の境界修正による入力変更の対象外。固定状態表・代表系列・direct promptを変えない範囲では既存パターンを維持できる。ただし歴史的完全request一致判定はINDETERMINATEのまま。共通STN修正がdirect系列作成や別の境界規則まで変更する場合は別監査が必要。

Evaluation 10で保存STN内容が一致した条件は境界修正だけを理由にLLM再生成する根拠がなく、既存patterns/resultsを維持できる可能性が高い。これはhistorical request EXACT_MATCHの証明ではない。共通visualizerの修正をEval10へ統合する場合にはこの一致を再確認する。

本番修正候補はtime-band抽出前の区間化とcarry-in、日・帯ごとの遷移、dwell clipping/分母、区間終端の保持である。純粋なtransition関数単体だけの修正では、失われた境界状態や観測終端を復元できない。全期間STNも別途同じ境界仕様を確認する。今回all.jsonはLLMへ送る4帯入力ではないため比較対象外とし、本番修正していない。

## G. 安全性・再現・限界

- API calls = 0。ネットワーク試行 {manifest['safety']['network_attempts']}、子プロセス試行 {manifest['safety']['process_attempts']}。runtime audit hookで通信・外部process・指定audit root外のファイルwriteを拒否した。SDK/API clientはimportしない。
- 既存artifact {manifest['protected_artifact_count']} 件のSHA-256を監査前後で比較し一致。全results/output/picture/stateを保護し、追加のaudit rootだけを除外した。既存pattern、STN、状態表、評価5–10結果は変更なし。
- データは読取のみ。K/h、代表選択、平滑化、特徴、評価指標、seed、split変更なし。
- 再現: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/audit_stn_boundary_inputs.py --source-commit 134c793`。既存audit directoryへの上書きを拒否するため、再実行時は今回audit一式を保存・退避してから実施する。report生成は `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m scripts.audit_support.report_stn_boundary`。
- テスト: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -p test_stn_boundary_input_audit.py -v`。区間内遷移、日/gap/band境界、clip、carry-in、JSON配列順、prompt差、元入力不足、dense等価前処理、保存結果不変性を検証する。
- 未確認/不足のcheckpoint等はmanifest unavailableに {len(missing)} 件。Claudeの正式Evaluation7全条件は存在せず、実施済み扱いにしていない。HestiaのLLM未生成prepared runも利用可能パターンとは扱わない。
- 今回の監査は入力の差と証跡の調査であり、性能変化を測る実験ではない。現稿のSTN検証待ち事項を解決済みにしていない。論文/既存評価の差替えは別タスクで行う。
"""
    (OUT/"audit_report.md").write_text(report)
    affected="""# 評価ごとの由来と再利用条件

歴史的LLM requestの判定は全対象INDETERMINATE。下表の「再生成」は修正後入力に対応した結果を主張する場合の対応条件であり、今回は一切実行しない。

"""+table(["Evaluation","保存パターンの由来","再生成が必要か / 維持条件"],[
        ("5","両モデル aruba_individual_10_2_154days / picture同条件の4帯STN。修正版fragmentationは同じpatternsを参照","STN差のあるProposed時間帯は原則再生成後に再採点。ルール/頻度の保存patternsはLLM再生成対象外。STN由来Transitionは修正後STNでoffline再抽出・再採点を検討。"),
        ("6 Full","両モデル aruba_individual_10_2_14days。directはllm_direct同条件time_split","Proposedは差のある帯/runが対象。LLM-onlyはSTN変更だけなら維持可。"),
        ("6 Strict","同じK10h2/14日STN＋共通state table/prompt。Proposedとdirect各5run","Proposedは差のある帯/runで原則必要。directはrepresentation系列/promptを固定する限り維持可。"),
        ("7","Solの保存14日K/h条件。各conditionのpicture STNと生成checkpoint","差のある条件・帯が対象。今回の比較でK/hを再選択しない。Fable全条件正式評価は未実施。"),
        ("8","両モデル8_vs_llm_own_id_fixed/tertile, fixedはEvaluation6 Fullのdetails/occurrencesを参照","独立LLM生成はない。Eval6 Proposed更新時は所有ID照合とfrequency層をoffline再集計。direct維持ならその入力は再生成不要。"),
        ("9","両モデルHestia duration/fullのgenerated fingerprints。preparedが各network/promptをhashで固定","差のある条件・seed・train日数・時間帯・LLMrunを原則再生成。frequency等non-LLMは個別に境界依存を確認し、必要時offline再抽出/再採点。"),
        ("10","両モデル21日trainの別実装network、preparation fingerprint e04c8b945960b93eの5run","STN/候補prompt一致を確認できた帯では境界修正のみを理由とする再生成は不要。歴史的request完全一致の証明は未達。"),
    ])+"""

保存入力の差があってもLLM出力差を断言しない。正規化一致でも同じ出力を保証しない。Comparison impossible条件はlegacy再構築の不一致原因を先に追跡する。状態表を変えない今回の境界処理だけでは、LLM-onlyの既存系列・ADL採点を変更する理由はない。ただしProposedとの比較表はProposed更新後に対応runで再集計する。

再採点だけで済む範囲は、新LLM出力を必要としない既存direct/non-LLMパターンの評価集約、Evaluation8の再集計等である。STNに基づくTransition baselineはLLM不要だが候補のoffline再抽出が必要になる場合がある。Evaluation10一致条件、STNを使わないdirect条件は入力・評価規則を固定すれば再実験なしで維持可能。ただしこれを未確認のrequest EXACT_MATCHと表示しない。

本番修正・LLM再生成・再採点・論文更新は本監査では未実施。
"""
    (OUT/"affected_evaluations.md").write_text(affected)
    print(summary)
    print("LLM verdicts",dict(Counter(r["verdict"] for r in requests)))


if __name__=="__main__":main()
