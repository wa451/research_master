"""Offline preparation and verification of the GPT-6.2 Sol evaluation-7 grid."""
from __future__ import annotations

from contextlib import contextmanager
import ast
import fcntl
from itertools import product
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
from uuid import uuid4

from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import NAME14, verify_14_preparation
from src.behavior_pattern_mining.generation_release import (
    atomic_write_text, check_release, digest, read_json, sha256, snapshot_manifest,
)
from src.behavior_pattern_mining.llm import pattern_extractor
from src.behavior_pattern_mining.llm.client import (
    LLMRuntimeConfig, approximate_bedrock_input_tokens, build_bedrock_messages,
)
from src.behavior_pattern_mining.llm.prompt_states import table_state_ids
from src.behavior_pattern_mining.llm.provenance import generation_contract, request_payload

ORIGIN = "artifacts/evaluation7_gpt62_sol/d243a2b55c528bf367c8b356c97330deb72a4f3c439ad4f48abf88f43cc16806"
ORIGIN_SHA = "d243a2b55c528bf367c8b356c97330deb72a4f3c439ad4f48abf88f43cc16806"
WORKSPACE = "artifacts/evaluation7_gpt62_sol"
PROTOCOL = "configs/evaluation7_gpt62_sol.json"
MODEL = "us.openai.gpt-6.2-sol"
OPUS_MODEL = "us.anthropic.claude-opus-5-5"
MODEL_PROTOCOLS = {
    MODEL: ("evaluation7_gpt62_sol_v1", PROTOCOL, WORKSPACE),
    OPUS_MODEL: ("evaluation7_opus55_v1", "configs/evaluation7_opus55.json", "artifacts/evaluation7_opus55"),
}
SCOPE = "evaluation7_generation"
MAX_WORKERS = 4
EXPECTED_REQUESTS = 560
OPUS_PRIORITY_CONDITION = (15, 0)
PREPROCESSING_PREFIXES = tuple(
    f"src/behavior_pattern_mining/{directory}/"
    for directory in ("config", "data", "states", "network", "visualization")
)
PREPROCESSING_FILES = {
    "experiment_config.py", "configs/default.yaml",
    "scripts/prepare_evaluation7_generation.py", "scripts/prepare_aruba_offline.py",
    "scripts/run_build_network_from_labeled_casas.py",
    "src/behavior_pattern_mining/evaluation/aruba_formal_inputs.py",
    "src/behavior_pattern_mining/evaluation/adl.py",
    "src/behavior_pattern_mining/config.py",
}
UNRELATED_TO_14_DAY_PREPARATION = {
    "src/behavior_pattern_mining/evaluation/aruba_formal_inputs.py": {
        "coalesce_adjacent_states", "prepare_154_inputs", "selected_14_preparation", "verify_evaluation5_reuse",
    },
    "src/behavior_pattern_mining/evaluation/adl.py": {
        "find_pattern_occurrences", "find_exact_occurrences", "_exact_occurrences",
    },
}


def write_json(path, value):
    """Publish one complete status or contract file atomically."""
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


@contextmanager
def exclusive_lock(path):
    """Keep the lock held across an optional descriptor handoff to a child."""
    with Path(path).open("a+b") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("同じreleaseの操作がすでに進行中です。") from exc
        yield stream.fileno()


def protocol_of(release):
    return release["payload"]["protocol"]


def runtime_config(protocol):
    return LLMRuntimeConfig(model_name=protocol["models"][0], **protocol["runtime"])


def conditions(protocol):
    return product(protocol["aruba"]["n_states"], protocol["aruba"]["hamming_thresholds"])


def condition_name(k, h):
    return f"aruba_individual_{k}_{h}_14days"


def data_root(directory, release):
    return Path(directory) / protocol_of(release)["protocol_id"]


def validate_protocol(protocol):
    aruba = protocol["aruba"]
    model = protocol["models"][0]
    expected = (
        protocol.get("release_scope") == SCOPE
        and model in MODEL_PROTOCOLS
        and protocol["protocol_id"] == MODEL_PROTOCOLS[model][0]
        and protocol["models"] == [model]
        and aruba["selection_model"] == MODEL
        and protocol.get("selection_authority", {}).get("model", MODEL) == MODEL
        and (model != OPUS_MODEL or protocol.get("selection_authority", {}).get(
            "opus_results_may_select_downstream_condition") is False)
        and protocol["runtime"] == dict(provider="bedrock", region_name="us-east-2", temperature=None, max_tokens=8192)
        and protocol["transport"] == dict(read_timeout=600, connect_timeout=60, retry_mode="standard", total_max_attempts=1)
        and aruba["sensor_representation"] == "individual" and aruba["generation_days"] == 14
        and aruba["smoothing_window_sec"] == 5
        and aruba["n_states"] == [10, 15, 20, 25, 30, 35, 40] and aruba["hamming_thresholds"] == [0, 1, 2, 3]
        and protocol["run_ids"] == [1, 2, 3, 4, 5]
        and protocol["time_bands"] == ["Morning", "Daytime", "Night", "Midnight"]
        and protocol["completion"]["application_attempt_limit"] == 2
    )
    if not expected:
        raise ValueError("評価7用の固定モデル・実行条件が一致しません。")


def _preprocessing_ast(path, excluded):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    tree.body = [node for node in tree.body if not (
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in excluded
    )]
    return ast.dump(tree, include_attributes=False)


def _preprocessing_compatible(repo, origin_dir, old_files, current_files):
    """Permit only an unrelated module edit when the reused verifier is unchanged."""
    for name in set(old_files) | set(current_files):
        if name not in PREPROCESSING_FILES and not name.startswith(PREPROCESSING_PREFIXES):
            continue
        if old_files.get(name) == current_files.get(name):
            continue
        excluded = UNRELATED_TO_14_DAY_PREPARATION.get(name)
        if (excluded and _preprocessing_ast(origin_dir / "source" / name, excluded)
                == _preprocessing_ast(repo / name, excluded)):
            continue
        raise ValueError(f"再利用元から前処理コードが変化しました: {name}")


def _snapshot(repo, destination, protocol_path=PROTOCOL):
    head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    with subprocess.Popen(
        ["git", "-C", str(repo), "archive", head, "app", "src", "scripts", "tests", "configs",
         "prompts", "experiment_config.py", "pyproject.toml", "uv.lock", "master-research-dashboard.app"],
        stdout=subprocess.PIPE,
    ) as process:
        with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
            archive.extractall(destination, filter="data")
        if process.wait():
            raise RuntimeError("Gitの凍結ソースを展開できません。")
    return snapshot_manifest(destination, protocol_path, head)


def _prompts(directory, protocol):
    expected = {f"state_transition_{band}.json" for band in protocol["time_bands"]}
    modes = {path.name: path for path in pattern_extractor.find_mode_json_files(directory)}
    if set(modes) != expected:
        raise ValueError(f"{directory.name}: 時間帯別STNの集合が一致しません。")
    return {name: pattern_extractor.build_mode_user_message(path) for name, path in modes.items()}


def _contract(directory, release, snapshot, k, h, prompts):
    table = directory / "states.txt"
    preparation = directory / NAME14
    table_text = table.read_text(encoding="utf-8")
    allowed = table_state_ids(table_text) + (["その他"] if "その他\t" in table_text else [])
    context = {"days": 14, "K": k, "h": h, "max_parse_retries": pattern_extractor.MAX_PARSE_RETRIES,
               "allowed_state_ids": allowed, "state_table": str(table), "state_table_sha256": sha256(table),
               "input_preparation": str(preparation), "input_preparation_sha256": sha256(preparation)}
    return generation_contract(runtime_config(protocol_of(release)), prompts, context,
                               source_root=snapshot, release=release)


def _rows(protocol, k, h, contract):
    config = runtime_config(protocol)
    for band in protocol["time_bands"]:
        prompt = contract["payload"]["requests"][f"state_transition_{band}.json"]
        messages = build_bedrock_messages(prompt)
        request = digest(request_payload(config, prompt))
        estimated = approximate_bedrock_input_tokens(messages)
        for run in protocol["run_ids"]:
            yield {"K": k, "h": h, "run": run, "time_band": band,
                   "generation_contract_sha256": contract["sha256"], "request_sha256": request,
                   "estimated_input_tokens": estimated, "sent": False}


def _input_record(repo, old_dir, directory, origin, release, k, h):
    record = verify_14_preparation(old_dir, origin, state_series=old_dir / "state_series.csv", n_states=k, h=h)
    source = repo / "new_labeled_data/aruba.txt"
    sensor_map = repo / "configs/aruba_sensor_map_individual.json"
    if (record["source"], record["sensor_map"], record["state_table"]) != (
        str(source), str(sensor_map), str(old_dir / "states.txt")
    ):
        raise ValueError(f"{old_dir.name}: 入力の生成元が一致しません。")
    protocol = protocol_of(release)
    filenames = ["states.txt", "state_series.csv", *(f"state_transition_{b}.json" for b in protocol["time_bands"])]
    directory.mkdir()
    hashes = {str(path): record["files"][str(path)] for path in (source, sensor_map)}
    for name in filenames:
        target = directory / name
        shutil.copyfile(old_dir / name, target)
        expected = record["files"][str(old_dir / name)]
        if sha256(target) != expected:
            raise ValueError(f"{old_dir.name}/{name}: コピー後のハッシュが一致しません。")
        hashes[str(target)] = expected
    write_json(directory / NAME14, {
        **record, "release": release["sha256"], "state_table": str(directory / "states.txt"),
        "state_series": str(directory / "state_series.csv"), "files": hashes,
        "reused_from_release": origin["sha256"], "reused_preparation_sha256": sha256(old_dir / NAME14),
    })


def prepare_release(repo, model=MODEL):
    """Reuse the audited inputs and publish a freshly frozen model-specific release."""
    repo = Path(repo).resolve()
    if model not in MODEL_PROTOCOLS:
        raise ValueError("unsupported Evaluation 7 model")
    protocol_id, protocol_path, workspace_name = MODEL_PROTOCOLS[model]
    workspace = repo / workspace_name
    workspace.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(workspace / "prepare.lock"), tempfile.TemporaryDirectory(dir=workspace) as temporary:
        snapshot = Path(temporary)
        release = _snapshot(repo, snapshot, protocol_path)
        check_release_files = release["payload"]["files"]
        protocol = protocol_of(release)
        validate_protocol(protocol)
        origin_dir = repo / ORIGIN
        origin = read_json(origin_dir / "freeze_manifest.json")
        if digest(origin["payload"]) != ORIGIN_SHA or origin.get("sha256") != ORIGIN_SHA:
            raise ValueError("再利用元の正式release IDが一致しません。")
        old_protocol = protocol_of(origin)
        for key, value in old_protocol["aruba"].items():
            if key != "selection_model" and protocol["aruba"][key] != value:
                raise ValueError(f"再利用元と前処理・研究条件が異なります: {key}")
        old_files = origin["payload"]["files"]
        _preprocessing_compatible(repo, origin_dir, old_files, check_release_files)
        destination = workspace / release["sha256"]
        if (destination / "ready.json").is_file():
            verify_release(destination)
            return destination
        if destination.exists():
            destination.rename(workspace / f".incomplete-{destination.name}-{uuid4().hex}")

        # Contracts contain absolute final input paths. The ready marker is written
        # last, so other sessions cannot see a partially prepared release as usable.
        destination.mkdir()
        try:
            source = destination / "source"
            snapshot.rename(source)
            write_json(destination / "freeze_manifest.json", release)
            old_data = data_root(origin_dir, origin)
            old_plan = read_json(old_data / "generation_plan.json")
            old_rows = {(row["K"], row["h"], row["run"], row["time_band"]): row for row in old_plan["cells"]}
            if (old_plan["release"] != origin["sha256"] or len(old_rows) != EXPECTED_REQUESTS
                    or len(old_plan["cells"]) != EXPECTED_REQUESTS):
                raise ValueError("再利用元の560要求計画が一致しません。")
            base = data_root(destination, release)
            for name in ("inputs", "results"):
                (base / name).mkdir(parents=True)
            cells = []
            for k, h in conditions(protocol):
                name = condition_name(k, h)
                directory = base / "inputs" / name
                _input_record(repo, old_data / "inputs" / name, directory, origin, release, k, h)
                old_contract = read_json(old_data / "results" / name / "generation_contract.json")
                old_payload = old_contract["payload"]
                prompts = _prompts(directory, protocol)
                if (old_contract["sha256"] != digest(old_payload)
                        or old_payload["formal_release_sha256"] != origin["sha256"]
                        or old_payload["context"]["input_preparation_sha256"] != sha256(old_data / "inputs" / name / NAME14)
                        or old_payload["requests"] != prompts):
                    raise ValueError(f"{name}: 再利用元の契約・前処理・現在のプロンプトが一致しません。")
                contract = _contract(directory, release, source, k, h, prompts)
                target = base / "results" / name
                target.mkdir()
                write_json(target / "generation_contract.json", contract)
                for row in _rows(protocol, k, h, contract):
                    old = old_rows[k, h, row["run"], row["time_band"]]
                    old_request = digest(request_payload(runtime_config(old_protocol),
                        prompts[f"state_transition_{row['time_band']}.json"]))
                    if (old["generation_contract_sha256"] != old_contract["sha256"]
                            or old["request_sha256"] != old_request or old["sent"] is not False):
                        raise ValueError(f"{name}: 再利用元の要求ハッシュが一致しません。")
                    cells.append(row)
            write_json(base / "generation_plan.json", {"release": release["sha256"], "cells": cells})
            verify_release(destination)
            write_json(destination / "ready.json", {"release": release["sha256"], "origin": origin["sha256"],
                       "state_tables": 28, "state_series": 28, "networks": 112, "prompts": 112, "requests": 560})
        except BaseException:
            shutil.rmtree(destination)
            raise
    return destination


def verify_release(directory):
    directory = Path(directory).resolve()
    source = directory / "source"
    release = check_release(directory / "freeze_manifest.json", source)
    if directory.name != release["sha256"]:
        raise ValueError("保存先のrelease IDが一致しません。")
    protocol = protocol_of(release)
    validate_protocol(protocol)
    base = data_root(directory, release)
    plan = read_json(base / "generation_plan.json")
    expected = []
    names = {condition_name(k, h) for k, h in conditions(protocol)}
    for parent in (base / "inputs", base / "results"):
        if {entry.name for entry in parent.iterdir()} != names:
            raise ValueError(f"{parent}: 条件ディレクトリの重複・不足・想定外のファイルがあります。")
    for k, h in conditions(protocol):
        name = condition_name(k, h)
        inputs = base / "inputs" / name
        record = verify_14_preparation(inputs, release, state_series=inputs / "state_series.csv", n_states=k, h=h)
        if record.get("reused_from_release") != ORIGIN_SHA or not record.get("reused_preparation_sha256"):
            raise ValueError(f"{name}: 前処理引き継ぎ元が一致しません。")
        if record["state_table"] != str(inputs / "states.txt"):
            raise ValueError(f"{name}: 状態表のパスが一致しません。")
        contract = _contract(inputs, release, source, k, h, _prompts(inputs, protocol))
        if read_json(base / "results" / name / "generation_contract.json") != contract:
            raise ValueError(f"{name}: 現在の入力・プロンプトと生成契約が一致しません。")
        expected.extend(_rows(protocol, k, h, contract))
    if len(expected) != EXPECTED_REQUESTS or plan != {"release": release["sha256"], "cells": expected}:
        raise ValueError("560要求計画の重複・欠落、またはハッシュの不一致があります。")
    return release, plan


def verify_saved(directory, release, plan, *, repair=False):
    """Preflight every ledger before any condition can send, including on resume."""
    from src.behavior_pattern_mining.llm.formal_generation import InvalidGenerationResponse, prepare_call
    from src.behavior_pattern_mining.llm.provenance import confirmed_failure, formal_send_gate

    protocol = protocol_of(release)
    base = data_root(directory, release)
    config = runtime_config(protocol)
    limit = protocol["completion"]["application_attempt_limit"]
    groups = {}
    completed = set()
    for cell in plan["cells"]:
        groups.setdefault((cell["K"], cell["h"]), []).append(cell)

    def refuse_send():
        raise RuntimeError("送信済みチェックポイントの復旧中に新規送信を要求しました。")

    token = formal_send_gate.set(refuse_send)
    try:
        for (k, h), cells in groups.items():
            name = condition_name(k, h)
            target = base / "results" / name
            allowed = read_json(target / "generation_contract.json")["payload"]["context"]["allowed_state_ids"]
            known = {".failure-index.lock"}
            outcomes = {}
            for cell in cells:
                run, band = cell["run"], cell["time_band"]
                stem = f"state_transition_{band}"
                group = f"run{run}_{stem}"
                requests = target / "requests"
                pending = requests / f"{group}.pending"
                known.update((pending.name, f"{group}.lock"))
                saved = []
                found_orphan = False
                for attempt in range(1, limit + 1):
                    request = requests / f"{group}_attempt{attempt}.json"
                    response = requests / f"{group}_attempt{attempt}_response.json"
                    known.update((request.name, response.name))
                    if request.exists():
                        body = read_json(request)
                        if body["sha256"] != cell["request_sha256"] or digest(body["payload"]) != body["sha256"]:
                            raise ValueError(f"{name}/{group}: 要求ハッシュが一致しません。")
                    if response.exists():
                        if found_orphan or not request.exists() or len(saved) != attempt - 1:
                            raise ValueError(f"{name}/{group}: 台帳の試行順序が不正です。")
                        saved.append(read_json(response))
                    elif request.exists():
                        found_orphan = True  # A crash before pending publication permits reuse of this request record.
                if pending.exists():
                    try:
                        record = read_json(pending)
                    except (ValueError, OSError) as exc:
                        raise RuntimeError(f"{name}/{group}: pendingの記録を読めず送信状態が不明です。") from exc
                    expected = dict(request=f"{group}_attempt{len(saved)}", request_sha256=cell["request_sha256"],
                                    formal_release_sha256=release["sha256"])
                    if found_orphan or not saved or record != expected:
                        raise RuntimeError(f"{name}/{group}: 送信状態不明のpendingがあります。自動再送を停止しました。")
                if len([row for row in saved if row["status"] == "response_received"]) > 1 or any(
                    row["status"] == "response_received" for row in saved[:-1]
                ):
                    raise ValueError(f"{name}/{group}: 終端応答後の試行があります。")
                failure = None
                try:
                    success = prepare_call(target, f"{group}_attempt1", release, cell["request_sha256"], allowed)
                except InvalidGenerationResponse:
                    failure = confirmed_failure(target, f"{group}_attempt1", release, read_only=True,
                                                allow_durable_pending=True)
                    success = None
                outcomes[run, band] = (failure, success)
                mode = base / "inputs" / name / f"{stem}.json"
                paths = pattern_extractor.mode_checkpoint_paths(target, run, mode)
                if any(path.exists() for path in paths.values()):
                    if success is None:
                        raise ValueError(f"{name}/{group}: チェックポイントに対応する正常な応答がありません。")
                    if paths["records"].exists() and read_json(paths["records"]) != pattern_extractor.parse_pattern_records(
                        success["processed_response"]
                    ):
                        raise ValueError(f"{name}/{group}: 保存済みパターンが元応答と一致しません。")
                    if paths["raw"].exists() and paths["raw"].read_text(encoding="utf-8") != success["raw_response"]:
                        raise ValueError(f"{name}/{group}: 保存済みrawが元応答と一致しません。")
                    if paths["metrics"].exists():
                        metrics = read_json(paths["metrics"])
                        identity = {"run": run, "mode_file": mode.name, "model": config.model_name,
                                    "provider": config.provider, "region": config.region_name,
                                    "temperature": config.temperature, "max_tokens": config.max_tokens,
                                    "backend": success["backend"], "usage": success["usage"],
                                    "attempt": success["attempt"], "status": "success"}
                        if any(metrics.get(key) != value for key, value in identity.items()):
                            raise ValueError(f"{name}/{group}: 保存済みmetricsが元応答と一致しません。")
                    if repair and paths["records"].exists():
                        pattern_extractor.recover_formal_mode_checkpoint(target, run, mode, config)
            if _verify_run_outputs(target, k, h, protocol, config, outcomes):
                completed.add((k, h))
            requests = target / "requests"
            if requests.is_dir() and any(path.name not in known for path in requests.iterdir()):
                raise ValueError(f"{name}: 計画外の送信台帳があります。")
    finally:
        formal_send_gate.reset(token)
    return completed



def _verify_run_outputs(target, k, h, protocol, config, outcomes):
    condition = {"K": k, "h": h, "days": 14}
    all_statuses = []
    for run in protocol["run_ids"]:
        observations, per_band = [], []
        for band in protocol["time_bands"]:
            failure, success = outcomes[run, band]
            if failure:
                observations.append({"time_band": band, **failure})
            elif success:
                observations.append({"time_band": band, "status": "success"})
                per_band.append((band, pattern_extractor.parse_pattern_records(success["processed_response"])))
        status = target / f"generation_run_status_{run}.json"
        if status.is_file():
            expected = {"model": config.model_name, "method": "proposed", "condition": condition,
                        "run": run, "processing_complete": True,
                        "generation_complete": len(per_band) == len(protocol["time_bands"]),
                        "time_bands": observations}
            if len(observations) != len(protocol["time_bands"]) or read_json(status) != expected:
                raise ValueError(f"{target.name}/run{run}: run完了記録が送信台帳と一致しません。")
            all_statuses.append(expected)
        output = pattern_extractor.output_path_for_run(target, run, 14, k, h)
        interpretations = target / f"all_interpretations_run{run}.json"
        if output.exists() or interpretations.exists():
            if len(per_band) != len(protocol["time_bands"]):
                raise ValueError(f"{target.name}/run{run}: 元応答が揃わない既存のrun出力があります。")
            expected_rows = [{"model_id": config.model_name, "pipeline": "standard", "method": "proposed",
                              "run": run, "time_band": band, "record": record}
                             for band, records in per_band for record in records]
            if (output.exists() and read_json(output) != pattern_extractor.merge_unique_patterns(per_band)
                    or interpretations.exists() and read_json(interpretations) != expected_rows):
                raise ValueError(f"{target.name}/run{run}: 既存のrun出力が保存済み元応答と一致しません。")
    summary = target / "generation_status.json"
    if summary.is_file():
        record = read_json(summary)
        identity = {"model": config.model_name, "method": "proposed", "condition": condition,
                    "expected_runs": protocol["run_ids"]}
        expected_failures = [{"run": item["run"], **row} for item in all_statuses
                             for row in item["time_bands"] if row["status"] == "failed"]
        # A process can die after publishing a run record and before updating its summary.
        if (any(record.get(key) != value for key, value in identity.items())
                or any(item not in expected_failures for item in record["failures"])
                or record["processing_complete"] and len(all_statuses) != len(protocol["run_ids"])
                or record["generation_complete"] and (expected_failures or not record["processing_complete"])):
            raise ValueError(f"{target.name}: 条件完了記録が送信台帳と一致しません。")
        return (record["generation_complete"] is True
                and all((target / f"llm_sequences_modes_{k}_{h}_14days_{run}.json").is_file()
                        and all(path.is_file() for band in protocol["time_bands"]
                                for path in pattern_extractor.mode_checkpoint_paths(
                                    target, run, Path(f"state_transition_{band}.json"),
                                ).values())
                        for run in protocol["run_ids"])
                and not any((target / "requests").glob("*.pending")))
    return False
