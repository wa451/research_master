#!/usr/bin/env python3
"""Read-only historical-input audit; builds interval STNs only in a new audit directory.

No SDK/client imports, network, child processes, production entry points or LLM calls.
Reconstructed application requests are explicitly candidates, never sent-request evidence.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.audit_support.stn_boundary import (BANDS, band_at, bedrock_candidate, compare_json,
    artificial_edges, corrected_stats, diff, dump, full_prompt, legacy_stats, payload, request_verdict, sha, strict_prompt)
from src.behavior_pattern_mining.evaluation.adl import (
    _load_mapped_binary_events, _build_one_second_sensor_updates, _build_delayed_off_intervals_by_sensor)
from src.behavior_pattern_mining.states.state_mapping import load_state_mapping, map_vector_to_state

MODELS = ("gpt-5.6-sol", "claude-fable-5")
MODEL_IDS = {"gpt-5.6-sol": "us.openai.gpt-5.6-sol", "claude-fable-5": "us.anthropic.claude-fable-5"}


def read(path):
    return json.loads(Path(path).read_text())


def file_sha(path):
    import hashlib
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def protected_snapshot():
    # Entire existing artifact trees, including unrelated results, are protected.
    return {str(p.relative_to(ROOT)): file_sha(p) for name in ("results", "output", "picture", "state")
            for p in sorted((ROOT/name).rglob("*")) if p.is_file() and "stn_boundary_input_audit" not in p.parts
            and "__pycache__" not in p.parts}


def install_guard(output):
    counts = dict(network_attempts=0, process_attempts=0, denied_writes=0, api_calls=0)
    def hook(event, args):
        if event in ("socket.connect", "socket.connect_ex", "socket.getaddrinfo", "http.client.connect"):
            counts["network_attempts"] += 1
            raise RuntimeError("offline audit forbids network")
        if event in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"):
            counts["process_attempts"] += 1
            raise RuntimeError("offline audit forbids child processes")
        if event == "open":
            target, mode, flags = args
            write = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if write and isinstance(target, (str, bytes, os.PathLike)) and not Path(target).resolve().is_relative_to(output):
                counts["denied_writes"] += 1
                raise RuntimeError(f"audit write outside destination: {target}")
    sys.addaudithook(hook)
    return counts


def definitions(table):
    columns, mapping = load_state_mapping(table)
    defs = {label: [sensor for sensor, active in zip(columns, vector) if active]
            for vector, label in mapping.items()}
    defs["その他"] = []
    return columns, mapping, defs


def raw_points(events, columns, mapping, h, days, smoothing, start=None, vector_cache=None):
    cache_key=(tuple(columns),days,smoothing)
    if vector_cache is not None and cache_key in vector_cache:
        vectors,end=vector_cache[cache_key]
        return map_points(vectors,end,mapping,h)
    start0, end, updates = _build_one_second_sensor_updates(events, days)
    if start is not None and start != start0:
        raise ValueError("observation start mismatch")
    on_intervals = _build_delayed_off_intervals_by_sensor(columns, updates, start0, end, smoothing)
    boundary = defaultdict(dict)
    for sensor, intervals in on_intervals.items():
        for left, right in intervals:
            boundary[left][sensor] = 1
            if right < end:
                boundary[right][sensor] = 0
    state = dict.fromkeys(columns, 0)
    vectors, previous = [], None
    for time in sorted(set(boundary) | {start0}):
        state.update(boundary[time])
        vector = tuple(state[s] for s in columns)
        if vector != previous:
            vectors.append((time, vector))
            previous = vector
    if vector_cache is not None:
        vector_cache[cache_key]=(vectors,end)
    return map_points(vectors,end,mapping,h)


def map_points(vectors,end,mapping,h):
    cache = {}
    points = []
    for time, vector in vectors:
        if vector not in cache:
            cache[vector] = map_vector_to_state(vector, mapping, h)
        points.append((time, cache[vector]))
    intervals = [(time, points[i+1][0] if i+1 < len(points) else end, label)
                 for i, (time, label) in enumerate(points)]
    return points, intervals


def csv_events(source, columns, tie_order="stable"):
    values_on = {"ON", "OPEN", "PRESENT"}
    events = []
    with Path(source).open(newline="") as stream:
        for n, row in enumerate(csv.reader(stream)):
            if row[3] not in values_on | {"OFF", "CLOSE", "ABSENT"} or row[2] not in columns:
                continue
            events.append((datetime.fromisoformat(row[0]+"T"+row[1]), n, row[2], int(row[3] in values_on)))
    if tie_order == "visualizer":
        # Production load_data sorts timestamps with pandas' default quicksort.
        # Hestia has simultaneous ON/OFF of one sensor: source-order sorting
        # changes vectors. Preserve that existing preprocessing, however odd.
        import pandas as pd
        frame=pd.DataFrame(events,columns=["timestamp","order","sensor","value"])
        return list(frame.sort_values("timestamp").itertuples(index=False,name=None))
    return sorted(events, key=lambda e: (e[0], e[1]))


class Audit:
    def __init__(self, output, commit):
        self.output, self.commit = output, commit
        self.stn_rows, self.llm_rows, self.details, self.sources = [], [], [], {}
        self.unavailable = []

    def source(self, path):
        path = Path(path)
        if path.is_file():
            self.sources[str(path.relative_to(ROOT))] = file_sha(path)

    def add_input(self, *, evaluation, model, condition, band, stn, table, points, intervals,
                  llm_dir, runs=5, template=None, strict=False, hestia=False, occurrence_pairs=None,
                  evidence=None, corrected_pair_order=False):
        old_raw = stn.read_bytes()
        before = json.loads(old_raw)
        _, _, defs = definitions(table)
        durations, pairs, days = corrected_stats(intervals, band)
        candidate = payload(defs, durations, pairs, days, pair_order=corrected_pair_order)
        # Preserve each saved producer's trailing-newline convention.
        new_raw = dump(candidate, newline=old_raw.endswith(b"\n"))
        olddur, oldpairs, olddays, artificial = legacy_stats(points, band)
        artificial = artificial_edges(points, intervals, band)
        if occurrence_pairs is not None:
            artificial = []  # Eval10 does not use the legacy filtered-change-point joins.
            oldpairs = occurrence_pairs
            legacy_match = "not_applicable_eval10_sample_counts"
            old_verified = True  # train segments verify edge counts below; dwell rebuilt independently.
            probabilities = payload(defs, durations, oldpairs, days, pair_order=True)["edges"]
            if before["edges"] != probabilities:
                old_verified = False
        else:
            legacy_match = compare_json(old_raw, dump(payload(defs, olddur, oldpairs, olddays)))
            old_verified = legacy_match in ("Byte-for-byte identical", "Semantic JSON identical")
        result = compare_json(old_raw, new_raw) if old_verified else "Comparison impossible"
        # Do not present a modelled B as verified boundary-only if A cannot be reproduced.
        rel = Path("corrected_stn")/model/condition/f"state_transition_{band}.json"
        destination = self.output/rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(new_raw)
        detail = diff(before, candidate, oldpairs if old_verified else None, pairs)
        detail.update(artificial_edge_examples=artificial[:8], artificial_transition_occurrences=len(artificial),
                      occurrence_count_source="reconstructed; original STN exports no counts",
                      legacy_reproduction=legacy_match, observation_days_before=olddays, observation_days_after=days)
        categories = []
        if artificial and old_verified and occurrence_pairs is None:
            categories.extend(["day_boundary", "excluded_time_band_join"])
        if detail["dwell_changes"]: categories.append("dwell_time")
        if detail["probability_changes"]: categories.append("probability")
        if before != candidate: categories.append("JSON_content")
        if before == candidate and old_raw != new_raw: categories.append("serialization")
        key = f"{evaluation}/{model}/{condition}/{band}"
        row = dict(evaluation=evaluation, model=model, condition=condition, time_band=band,
                   stn_comparison=result, legacy_reproduction=legacy_match,
                   before_path=str(stn.relative_to(ROOT)), after_path=str(rel),
                   before_sha256=sha(old_raw), after_sha256=sha(new_raw),
                   before_semantic_sha256=sha(json.dumps(before,ensure_ascii=False,sort_keys=True).encode()),
                   after_semantic_sha256=sha(json.dumps(candidate,ensure_ascii=False,sort_keys=True).encode()),
                   node_count_before=detail["node_count_before"], node_count_after=detail["node_count_after"],
                   edge_count_before=detail["edge_count_before"], edge_count_after=detail["edge_count_after"],
                   removed_edges=len(detail["removed_edges"]), added_edges=len(detail["added_edges"]),
                   probability_changes=len(detail["probability_changes"]), dwell_changes=len(detail["dwell_changes"]),
                   artificial_transition_occurrences=detail["artificial_transition_occurrences"], causes=";".join(categories),
                   state_table=str(table.relative_to(ROOT)), audit_source_commit=self.commit,
                   historical_code_commit="UNKNOWN (file hashes where available)")
        self.stn_rows.append(row)
        self.details.append(dict(key=key, **detail))
        template = template or ROOT/"prompts/pattern_extraction_prompt.md"
        for source in (stn, table, template): self.source(source)
        before_prompt = strict_prompt(template.read_text(),table.read_text(),old_raw.decode(),band) if strict else full_prompt(template.read_text(),old_raw.decode(),band,hestia)
        after_prompt = strict_prompt(template.read_text(),table.read_text(),new_raw.decode(),band) if strict else full_prompt(template.read_text(),new_raw.decode(),band,hestia)
        # No saved actual requests for these research checkpoints. Metadata/fingerprints
        # do not establish system/user bytes, retries or SDK serialization.
        for run in range(1,runs+1):
            metadata = llm_dir/f"run_{run}_metadata.json" if strict else llm_dir/f"llm_mode_records_run{run}"/f"state_transition_{band}_metrics.json"
            if not metadata.exists():
                self.unavailable.append(dict(evaluation=evaluation,model=model,condition=condition,run=run,band=band,reason="checkpoint metadata missing",path=str(metadata.relative_to(ROOT))))
            self.source(metadata)
            self.source(llm_dir/"model_metadata.json")
            meta = read(metadata) if metadata.exists() else {}
            identity = meta.get("model", {}) if strict else {}
            model_id = (identity.get("model_id") if isinstance(identity,dict) else None) or meta.get("model") or MODEL_IDS[model]
            max_tokens = meta.get("max_tokens") or 8192
            req_a = bedrock_candidate(model_id,before_prompt,max_tokens)
            req_b = bedrock_candidate(model_id,after_prompt,max_tokens)
            self.llm_rows.append(dict(evaluation=evaluation,model=model,method="proposed",condition=condition,run=run,time_band=band,
                historical_prompt_comparison="INDETERMINATE", historical_request_comparison="INDETERMINATE",
                verdict=request_verdict(None,req_b), candidate_prompt_equal=before_prompt==after_prompt,
                candidate_payload_comparison=compare_json(req_a,req_b), stn_comparison=result,
                historical_raw_request_sha256="", historical_prompt_sha256="",
                reconstructed_before_prompt_sha256=sha(before_prompt.encode()), corrected_prompt_sha256=sha(after_prompt.encode()),
                reconstructed_before_request_sha256=sha(req_a), corrected_candidate_request_sha256=sha(req_b),
                metadata_path=str(metadata.relative_to(ROOT)), model_id=model_id,
                successful_attempt=meta.get("attempt", "unknown"),
                input_evidence=evidence or "current artifact, no historical STN/request binding",
                reconstruction="current pure prompt builders + saved STN; application kwargs only; first attempt",
                system_message="none in current converse builder; historical unverified",
                generation_parameters=f"maxTokens={max_tokens}; temperature omitted for Sol/Fable by current client",
                audit_source_commit=self.commit))

    def direct(self, evaluation, model, condition, directory, runs=5):
        # Boundary-only STN change does not touch this branch; exact historical bytes absent.
        for run in range(1,runs+1):
            metadata = directory/(f"run_{run}_metadata.json" if "strict_ablation" in str(directory) else f"llm_direct_run{run}_metadata.json")
            self.source(metadata)
            for band in BANDS:
                base = {key:"" for key in self.llm_rows[0]}
                base.update(evaluation=evaluation,model=model,method="llm_only",condition=condition,run=run,time_band=band,
                            historical_prompt_comparison="INDETERMINATE",historical_request_comparison="INDETERMINATE",
                            verdict="INDETERMINATE",candidate_prompt_equal="not_reconstructed",
                            candidate_payload_comparison="not_reconstructed",stn_comparison="NOT_APPLICABLE",
                            metadata_path=str(metadata.relative_to(ROOT)),input_evidence="no STN; branch unchanged by this audit",
                            reconstruction="no historical request retained; direct state input branch untouched",
                            audit_source_commit=self.commit)
                self.llm_rows.append(base)


def run_audit(audit):
    aruba_map = read(ROOT/"configs/aruba_sensor_map_individual.json")
    audit.source(ROOT/"configs/aruba_sensor_map_individual.json")
    audit.source(ROOT/"new_labeled_data/aruba.txt")
    # Share events/smoothed raw boundaries across all K/h conditions, never reselect reps.
    all_conditions = sorted({p.name for model in MODELS for p in (ROOT/"results"/model).glob("aruba_individual_*_14days")})
    all_conditions += ["aruba_individual_10_2_154days"]
    event_cache,vector_cache={},{}
    for condition in all_conditions:
        pieces = condition.split("_"); h=int(pieces[-2]); days=int(pieces[-1].replace("days",""))
        table=ROOT/"state"/(condition+".txt")
        cols,mapping,_=definitions(table)
        if tuple(cols) not in event_cache:
            event_cache[tuple(cols)]=_load_mapped_binary_events(ROOT/"new_labeled_data/aruba.txt",aruba_map,cols)
        events=event_cache[tuple(cols)]
        points,intervals=raw_points(events,cols,mapping,h,days,5,vector_cache=vector_cache)
        print(f"Aruba {condition}: {len(points)} raw change points",flush=True)
        for model in MODELS:
            llm_dir=ROOT/"results"/model/condition
            if not llm_dir.exists(): continue
            evals = ["5"] if days==154 else (["6 Full","8"] if condition=="aruba_individual_10_2_14days" else [])
            if model=="gpt-5.6-sol" and days==14: evals.append("7")
            for evaluation in evals:
                for band in BANDS:
                    audit.add_input(evaluation=evaluation,model=model,condition=condition,band=band,
                        stn=ROOT/"picture"/condition/f"state_transition_{band}.json",table=table,points=points,intervals=intervals,llm_dir=llm_dir)
            if condition=="aruba_individual_10_2_14days":
                strict_dir=ROOT/"results"/model/"6_strict_ablation"/(condition+"_holdout_test")
                audit.source(strict_dir/"manifest.json")
                for band in BANDS:
                    audit.add_input(evaluation="6 Strict",model=model,condition=condition,band=band,
                        stn=ROOT/"picture"/condition/f"state_transition_{band}.json",table=table,points=points,intervals=intervals,
                        llm_dir=strict_dir/"proposed",strict=True,template=ROOT/"prompts/evaluation6_strict_ablation_prompt.md",
                        evidence="manifest binds source/state-table/prompt hashes, not STN or actual request")
                audit.direct("6 Strict",model,condition,strict_dir/"llm_only")
                for evaluation in ("6 Full","8"):
                    audit.direct(evaluation,model,condition,ROOT/"results"/model/("llm_direct_"+condition+"_time_split"))
    for model in MODELS:
        for prepared in sorted((ROOT/"output"/model/"9_hestia").glob("**/prepared.json")):
            run_dir=prepared.parent; analysis=run_dir/"analysis"
            if not (analysis/"train.csv").exists(): continue
            relative=run_dir.relative_to(ROOT/"output"/model/"9_hestia")
            exp=relative.parts[0]
            llm_dir=ROOT/"results"/model/"9_hestia"/exp/"artifacts"/Path(*relative.parts[1:])/"predictions/llm"
            if not (llm_dir/"request.json").exists():
                audit.unavailable.append(dict(evaluation="9",model=model,condition=str(relative),reason="no generated LLM request fingerprint"))
                continue
            plan=read(run_dir/"run.json")["plan"]
            table=analysis/"states.txt";cols,mapping,_=definitions(table)
            events=csv_events(analysis/"train.csv",cols,tie_order="visualizer")
            points,intervals=raw_points(events,cols,mapping,plan["hamming_threshold"],plan["train_days"],plan["smoothing_window_sec"])
            bound=read(prepared); fingerprint=read(llm_dir/"request.json")
            verified=fingerprint["prepared_sha256"]==file_sha(prepared)
            for band in BANDS:
                stn=analysis/"networks"/f"state_transition_{band}.json"
                verified=verified and bound["files"].get(f"analysis/networks/{stn.name}")==file_sha(stn)
            for path in (prepared,run_dir/"run.json",analysis/"train.csv",analysis/"llm_settings.json",llm_dir/"request.json"):
                audit.source(path)
            changed_code=[p for p,digest in bound["research"]["files"].items() if (ROOT/p).is_file() and file_sha(ROOT/p)!=digest]
            audit.details.append(dict(key=f"9/{model}/{relative}/provenance",prepared_fingerprint_verified=verified,
                                      current_code_hash_mismatches=changed_code))
            print(f"Hestia {model}/{relative}: fingerprint={verified}",flush=True)
            for band in BANDS:
                audit.add_input(evaluation="9",model=model,condition="hestia/"+str(relative),band=band,
                    stn=analysis/"networks"/f"state_transition_{band}.json",table=table,points=points,intervals=intervals,
                    llm_dir=llm_dir,runs=plan["llm_runs"],template=analysis/"prompt.md",hestia=True,
                    evidence=f"prepared/STN hash chain verified={verified}; request.json is fingerprint, not payload")
    for model in MODELS:
        base=ROOT/"output"/model/"10_real_home_temporal_generalization/2026-08-19_2026-09-19"
        preparation=read(base/"preparation.json");params=preparation["parameters"]
        table=base/"state_table.tsv";cols,mapping,_=definitions(table)
        events=csv_events(ROOT/"data/switchbot/2026-08-19_2026-09-19/events.csv",cols)
        points,intervals=raw_points(events,cols,mapping,params["hamming_threshold"],21,params["smoothing_window_sec"])
        audit.source(ROOT/"data/switchbot/2026-08-19_2026-09-19/events.csv")
        audit.source(base/"preparation.json");audit.source(base/"train_state_segments.json")
        result_dir=ROOT/"results"/model/"10_real_home_temporal_generalization/2026-08-19_2026-09-19"
        audit.source(result_dir/"evaluation10_manifest.json")
        llm_dirs=list((result_dir/"llm").iterdir())
        if len(llm_dirs)!=1: raise ValueError("ambiguous Evaluation10 llm directory")
        segments=read(base/"train_state_segments.json")
        for band in BANDS:
            pairs=Counter((a,b) for segment in segments if segment["time_band"]==band
                          for a,b in zip(segment["sequence"],segment["sequence"][1:]))
            audit.add_input(evaluation="10",model=model,condition="switchbot_21d_train",band=band,
                stn=base/"network"/f"state_transition_{band}.json",table=table,points=points,intervals=intervals,
                llm_dir=llm_dirs[0],occurrence_pairs=pairs,corrected_pair_order=True,
                evidence="preparation fingerprint directory; prompt/state hashes in evaluation manifest; no actual request")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,default=ROOT/"results/stn_boundary_input_audit")
    parser.add_argument("--source-commit",required=True)
    args=parser.parse_args()
    output=args.output_dir.resolve()
    if output.exists(): raise FileExistsError("refusing to overwrite audit output")
    if output != ROOT/"results/stn_boundary_input_audit": raise ValueError("use designated isolated audit directory")
    protected=protected_snapshot()
    output.mkdir(parents=True)
    guard=install_guard(output)
    audit=Audit(output,args.source_commit)
    run_audit(audit)
    current=protected_snapshot()
    if protected!=current: raise RuntimeError("existing artifacts changed")
    for name,rows in (("stn_diff_summary.csv",audit.stn_rows),("llm_input_diff_summary.csv",audit.llm_rows)):
        with (output/name).open("w",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator="\n");writer.writeheader();writer.writerows(rows)
    (output/"stn_diff_details.json").write_bytes(dump(audit.details,True))
    (output/"protected_artifacts_sha256.json").write_bytes(dump(protected,True))
    source_paths=["scripts/audit_stn_boundary_inputs.py","scripts/audit_support/stn_boundary.py",
                  "src/behavior_pattern_mining/visualization/state_transition_visualizer.py",
                  "src/behavior_pattern_mining/network/transitions.py","src/behavior_pattern_mining/llm/pattern_extractor.py",
                  "src/behavior_pattern_mining/llm/client.py","scripts/run_evaluation6_strict_ablation.py",
                  "src/behavior_pattern_mining/evaluation/evaluation10_switchbot.py"]
    for path in source_paths:audit.source(ROOT/path)
    manifest=dict(schema_version=1,created_at=datetime.now(timezone.utc).isoformat(),audit_source_commit=args.source_commit,
        safety=guard,protected_artifact_count=len(protected),protected_artifacts_unchanged=True,
        stn_comparisons=len(audit.stn_rows),llm_input_rows=len(audit.llm_rows),source_sha256=audit.sources,
        unavailable=audit.unavailable,request_reconstruction_scope="first-attempt application kwargs only, NOT historical request",
        normalization="object keys sorted; all arrays preserve order",raw_historical_requests_found=0,
        excluded_request_files="API smoke tests are different calls; Hestia request.json is fingerprint only",
        representative_states="fixed saved table; K/h/smoothing/sensor mapping unchanged",
        boundary_policy="split half-open known intervals by calendar date/time band; carry-in; no gap joins; dwell clipping",
        coverage_note="all available 14d Aruba conditions, Eval5 154d, saved Hestia generated runs, both Eval10 models; missing metadata listed")
    (output/"audit_manifest.json").write_bytes(dump(manifest,True))
    print(json.dumps({k:manifest[k] for k in ("stn_comparisons","llm_input_rows","protected_artifact_count","safety")},indent=2))


if __name__=="__main__": main()
