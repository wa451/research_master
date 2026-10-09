"""Scientific boundary and evidence checks, independent of LLM SDKs."""
import json
import unittest
from datetime import datetime, timedelta

from scripts.audit_support.stn_boundary import (
    artificial_edges, bedrock_candidate, compare_json, corrected_stats, dump,
    full_prompt, legacy_stats, payload, request_verdict, split_intervals,
)
from scripts.audit_stn_boundary_inputs import raw_points, file_sha


def t(value):
    return datetime.fromisoformat(value)


def test_valid_within_band_transition_survives():
    intervals=[(t("2026-01-01T07:00"),t("2026-01-01T08:00"),"A"),
               (t("2026-01-01T08:00"),t("2026-01-01T09:00"),"B")]
    durations,pairs,days=corrected_stats(intervals,"Morning")
    assert pairs=={("A","B"):1} and durations=={"A":3600,"B":3600} and days==1


def test_no_artificial_daily_join_and_gap_join():
    intervals=[(t("2026-01-01T07:00"),t("2026-01-01T08:00"),"A"),
               (t("2026-01-02T07:00"),t("2026-01-02T08:00"),"B"),
               (t("2026-01-02T09:00"),t("2026-01-02T09:30"),"C")]
    assert not corrected_stats(intervals,"Morning")[1]
    points=[(a,s) for a,_,s in intervals]
    assert legacy_stats(points,"Morning")[1]=={("A","B"):1,("B","C"):1}
    assert len(artificial_edges(points,intervals,"Morning"))==2


def test_band_clip_and_carry_in_continuation():
    intervals=[(t("2026-01-01T05:00"),t("2026-01-01T11:00"),"A"),
               (t("2026-01-01T11:00"),t("2026-01-01T12:00"),"B")]
    morning=corrected_stats(intervals,"Morning")
    assert morning[0]=={"A":14400} and not morning[1]
    daytime=corrected_stats(intervals,"Daytime")
    assert daytime[0]=={"A":3600,"B":3600} and daytime[1]=={("A","B"):1}
    assert not corrected_stats(intervals,"Midnight")[1]


def test_midnight_clip_and_exact_boundary_change():
    intervals=[(t("2026-01-01T23:00"),t("2026-01-02T01:00"),"A"),
               (t("2026-01-02T01:00"),t("2026-01-02T06:00"),"B"),
               (t("2026-01-02T06:00"),t("2026-01-02T07:00"),"C")]
    assert corrected_stats(intervals,"Night")[0]=={"A":3600}
    assert corrected_stats(intervals,"Midnight")[1]=={("A","B"):1}
    assert not corrected_stats(intervals,"Morning")[1]


def test_compressed_source_on_previous_day_is_not_automatically_artificial():
    intervals=[(t("2026-01-01T07:00"),t("2026-01-02T08:00"),"A"),
               (t("2026-01-02T08:00"),t("2026-01-02T09:00"),"B")]
    assert not artificial_edges([(a,s) for a,_,s in intervals],intervals,"Morning")


def test_json_bytes_keys_and_ordered_arrays():
    assert compare_json(b'{"a":1,"b":2}',b'{"a":1,"b":2}')=="Byte-for-byte identical"
    assert compare_json(b'{"a":1,"b":2}',b'{"b":2,"a":1}\n')=="Semantic JSON identical"
    assert compare_json(b'{"a":[1,2]}',b'{"a":[2,1]}')=="Different values"
    assert compare_json(b'{"a":1}',b'{"a":2}')=="Different values"


def test_prompt_change_detected_and_missing_original_is_indeterminate():
    a=bedrock_candidate("model",full_prompt("{MODE}\n{JSON_DATA}",'{"a":1}',"Morning"))
    b=bedrock_candidate("model",full_prompt("{MODE}\n{JSON_DATA}",'{"a":2}',"Morning"))
    assert request_verdict(a,b)=="DIFFERENT"
    assert request_verdict(None,b)=="INDETERMINATE"
    assert request_verdict(a,a)=="EXACT_MATCH"
    reordered=json.dumps(json.loads(a),sort_keys=True).encode()
    assert request_verdict(a,reordered)=="SEMANTIC_MATCH_ONLY"


def test_offline_compressed_preprocessing_equals_dense_sample_hold():
    import pandas as pd
    from src.behavior_pattern_mining.data.state_vectors import (
        build_sample_and_hold_state_vectors,apply_delayed_off_smoothing,compress_consecutive_state_vectors)
    start=t("2026-01-01T00:00")
    events=[(start+timedelta(seconds=.2),0,"s",1),
            (start+timedelta(seconds=3.2),1,"s",0),
            (start+timedelta(seconds=5.2),2,"s",1),
            (start+timedelta(seconds=8.2),3,"s",0)]
    mapping={(0,):"A",(1,):"B"}
    points,intervals=raw_points(events,["s"],mapping,0,1,5)
    frame=pd.DataFrame(events,columns=["timestamp","order","sensor_id","binary_value"])
    dense=build_sample_and_hold_state_vectors(frame,pd.date_range(start,periods=86400,freq="1s"),["s"])
    compressed=compress_consecutive_state_vectors(apply_delayed_off_smoothing(dense,5))
    expected=[(dt.to_pydatetime(),mapping[tuple(row)]) for dt,row in zip(compressed.index,compressed.values)]
    assert points==expected and intervals[-1][1]==start+timedelta(days=1)


def test_saved_audit_protects_every_existing_artifact():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    audit=root/"results/stn_boundary_input_audit"
    # Integration check after the audit completes, independent of its own comparison.
    if not (audit/"audit_manifest.json").exists():
        raise unittest.SkipTest("run offline audit first")
    manifest=json.loads((audit/"audit_manifest.json").read_text())
    hashes=json.loads((audit/"protected_artifacts_sha256.json").read_text())
    assert len(hashes)==manifest["protected_artifact_count"]
    assert all(file_sha(root/path)==digest for path,digest in hashes.items())
    assert manifest["protected_artifacts_unchanged"]
    assert manifest["safety"]==dict(network_attempts=0,process_attempts=0,denied_writes=0,api_calls=0)
    import csv
    rows=list(csv.DictReader((audit/"stn_diff_summary.csv").open()))
    assert all(row["artificial_transition_occurrences"]=="0" for row in rows if row["evaluation"]=="10")


def test_hestia_legacy_keeps_production_simultaneous_event_sorting():
    from pathlib import Path
    from scripts.audit_stn_boundary_inputs import ROOT, csv_events, definitions
    root=ROOT/"output/gpt-5.6-sol/9_hestia/duration/windows/train_14d/runs/branched_base/seed_11/analysis"
    if not root.exists():
        raise unittest.SkipTest("saved Hestia artifacts not available")
    columns,mapping,defs=definitions(root/"states.txt")
    points,intervals=raw_points(csv_events(root/"train.csv",columns,tie_order="visualizer"),columns,mapping,0,14,0)
    for band in ("Morning","Daytime","Night","Midnight"):
        durations,pairs,days,_=legacy_stats(points,band)
        before=(root/"networks"/f"state_transition_{band}.json").read_bytes()
        assert compare_json(before,dump(payload(defs,durations,pairs,days)))=="Byte-for-byte identical"


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(unittest.FunctionTestCase(function) for name,function in sorted(globals().items())
                              if name.startswith("test_") and callable(function))
