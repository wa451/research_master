"""Schedule independent formal requests while keeping the durable request ledger authoritative."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
import re
from threading import Event, Lock

from src.behavior_pattern_mining.generation_release import digest, read_json
from src.behavior_pattern_mining.llm.formal_generation import InvalidGenerationResponse, prepare_call
from src.behavior_pattern_mining.llm.provenance import (
    confirmed_failure, formal_send_gate, recorded_call, request_payload,
)

MAX_WORKERS = 4


def prefetch_requests(directory, contract, plan, release, config, call, *, workers, mode_names, preflight_only=False):
    """Save provider responses in parallel; the existing producer assembles outputs afterwards."""
    if not 1 <= workers <= MAX_WORKERS:
        raise ValueError(f"parallel workers must be between 1 and {MAX_WORKERS}")
    directory = Path(directory)
    prompts = contract["payload"]["requests"]
    allowed = contract["payload"]["context"]["allowed_state_ids"]
    expected = {(run, band) for run in release["payload"]["protocol"]["run_ids"]
                for band in release["payload"]["protocol"]["time_bands"]}
    cells = plan["cells"]
    if {(c["run"], c["time_band"]) for c in cells} != expected or len(cells) != len(expected):
        raise ValueError("parallel plan has missing or duplicate requests")
    groups = {f"run{c['run']}_state_transition_{c['time_band']}" if mode_names
              else f"run{c['run']}_{c['time_band']}" for c in cells}
    requests = directory / "requests"
    if requests.exists():
        patterns = [re.compile(re.escape(group) + r"(?:\.(?:lock|pending)|_attempt[1-9][0-9]*(?:_response)?\.json)")
                    for group in groups]
        for path in requests.iterdir():
            if not path.name.startswith(".") and not any(pattern.fullmatch(path.name) for pattern in patterns):
                raise ValueError("request ledger contains an unexpected request or pending marker")
    parent_gate = formal_send_gate.get()
    remaining = []
    for cell in cells:
        run, band = cell["run"], cell["time_band"]
        key = f"state_transition_{band}.json" if mode_names else band
        prompt = prompts[key]
        expected_hash = digest(request_payload(config, prompt))
        if cell["request_sha256"] != expected_hash:
            raise ValueError("parallel plan request differs from the generation contract")
        group = f"run{run}_state_transition_{band}" if mode_names else f"run{run}_{band}"
        pending = directory / "requests" / f"{group}.pending"
        if pending.exists():
            pending_record = read_json(pending)
            attempt = pending_record.get("request", "")
            if (not attempt.startswith(group + "_attempt") or pending_record.get("request_sha256") != expected_hash
                    or pending_record.get("formal_release_sha256") != release["sha256"]
                    or not (directory / "requests" / f"{attempt}_response.json").is_file()):
                raise RuntimeError("formal request has unknown delivery status; manual investigation required")
        try:
            saved = prepare_call(directory, group + "_attempt1", release, expected_hash, allowed)
        except InvalidGenerationResponse:
            confirmed_failure(directory, group + "_attempt1", release, read_only=True, allow_durable_pending=pending.exists())
            if pending.exists():
                remaining.append((group, prompt))
            continue
        if saved is None or pending.exists():
            remaining.append((group, prompt))

    if preflight_only:
        return
    stopped = Event()
    failure_lock = Lock()
    first_failure = []

    def gate():
        if stopped.is_set():
            raise RuntimeError("parallel request allocation stopped")
        if parent_gate:
            parent_gate()

    def execute(group, prompt):
        token = formal_send_gate.set(gate)
        try:
            try:
                recorded_call(config, prompt, directory, group + "_attempt1", call)
            except InvalidGenerationResponse:
                confirmed_failure(directory, group + "_attempt1", release)
        except BaseException as exc:
            with failure_lock:
                if not stopped.is_set():
                    first_failure.append(exc)
                    stopped.set()
            raise
        finally:
            formal_send_gate.reset(token)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        queue = iter(remaining)
        running = set()
        fatal = None
        while True:
            while not stopped.is_set() and len(running) < workers:
                cell = next(queue, None)
                if cell is None:
                    break
                running.add(executor.submit(execute, *cell))
            if not running:
                break
            done, running = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                try:
                    future.result()
                except BaseException as exc:
                    stopped.set()
                    fatal = fatal or exc
        if fatal:
            raise first_failure[0] if first_failure else fatal


def verify_proposed_outputs(directory, inputs, release, config, *, days, n_states, h):
    """Check saved mode and merged outputs before any other cell can be sent."""
    from src.behavior_pattern_mining.llm import pattern_extractor as extractor
    directory = Path(directory)
    mode_files = extractor.find_mode_json_files(inputs)
    for run in release["payload"]["protocol"]["run_ids"]:
        records = []
        for path in mode_files:
            checkpoint = extractor.mode_checkpoint_paths(directory, run, path)["records"]
            if checkpoint.exists():
                saved, _, _, _ = extractor.recover_formal_mode_checkpoint(directory, run, path, config)
                records.append((extractor.mode_name_from_path(path), saved))
        merged = extractor.output_path_for_run(directory, run, days, n_states, h)
        interpretations = directory / f"all_interpretations_run{run}.json"
        if merged.exists() or interpretations.exists():
            if len(records) != len(mode_files):
                raise ValueError("formal merged output lacks verified mode checkpoints")
            expected = extractor.merge_unique_patterns(records)
            detailed = [{"model_id": config.model_name, "pipeline": "standard", "method": "proposed",
                         "run": run, "time_band": band, "record": record}
                        for band, items in records for record in items]
            if ((merged.exists() and read_json(merged) != expected)
                    or (interpretations.exists() and read_json(interpretations) != detailed)):
                raise ValueError("formal merged output differs from saved responses")
