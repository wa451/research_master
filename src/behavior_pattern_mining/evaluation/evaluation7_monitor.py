"""Read progress and estimated USD directly from the durable attempt ledger."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math

from src.behavior_pattern_mining.evaluation.evaluation7_formal import condition_name, data_root
from src.behavior_pattern_mining.generation_release import read_json


@dataclass(frozen=True)
class Rates:
    input: float = 2.20
    output: float = 11.00
    long_input: float = 4.40
    long_output: float = 16.50

    def __post_init__(self):
        if any(not math.isfinite(rate) or rate <= 0 for rate in vars(self).values()):
            raise ValueError("すべての単価に正の有限値を入力してください。")

    def cost(self, input_tokens, output_tokens):
        input_rate, output_rate = ((self.long_input, self.long_output) if input_tokens > 272_000
                                   else (self.input, self.output))
        return (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000


def expected_cost(plan, rates, assumed_output, max_tokens):
    cells = plan["cells"]
    normal = sum(rates.cost(row["estimated_input_tokens"], assumed_output) for row in cells)
    maximum = sum(rates.cost(row["estimated_input_tokens"], max_tokens) for row in cells)
    return {"requests": len(cells), "input_tokens": sum(row["estimated_input_tokens"] for row in cells),
            "normal_usd": normal, "max_output_usd": maximum, "two_attempts_usd": maximum * 2}


def ledger_progress(directory, release, plan, rates, *, running=False):
    results = data_root(directory, release) / "results"
    summaries = []
    for cell in plan["cells"]:
        k, h, run, band = (cell[name] for name in ("K", "h", "run", "time_band"))
        requests = results / condition_name(k, h) / "requests"
        group = f"run{run}_state_transition_{band}"
        pending_path = requests / f"{group}.pending"
        pending = pending_path.exists()
        result = dict(K=k, h=h, run=run, 時間帯=band, 状態="未実行", pending=int(pending),
                      attempts=0, input_tokens=0, output_tokens=0, missing_usage=0, usd=0.0)
        if pending:
            result["状態"] = "実行中" if running else "pending"
        for path in sorted(requests.glob(f"{group}_attempt*_response.json")):
            response = read_json(path)
            status = response["status"]
            if status != "pre_send_failure":
                result["attempts"] += 1
            usage = response.get("usage") or {}
            incoming, outgoing = usage.get("prompt_tokens"), usage.get("response_tokens")
            if isinstance(incoming, int) and isinstance(outgoing, int):
                result["input_tokens"] += incoming
                result["output_tokens"] += outgoing
                result["usd"] += rates.cost(incoming, outgoing)
            elif status != "pre_send_failure":
                result["missing_usage"] += 1
            if status == "response_received":
                result["状態"] = ("失敗" if response.get("failure_class") else
                                "空結果" if json.loads(response["processed_response"]) == [] else "正常")
            elif not response.get("retryable"):
                result["状態"] = "失敗"
        if result["状態"] == "未実行" and result["attempts"] >= 2:
            result["状態"] = "失敗"
        if pending:
            try:
                pending_record = read_json(pending_path)
            except (ValueError, FileNotFoundError):
                # The worker can be publishing or removing this marker during polling.
                pending_record = None
            if pending_record and not (requests / f"{pending_record.get('request')}_response.json").exists():
                result["attempts"] += 1  # Possibly sent, AWS receipt is unknown.
            if result["状態"] in {"正常", "空結果", "失敗"} and not pending_path.exists():
                result["pending"] = 0
        summaries.append(result)
    return summaries
