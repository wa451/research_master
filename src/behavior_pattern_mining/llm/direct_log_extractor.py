"""
代表状態抽出までを行ったセンサログを直接プロンプトに入れてパターンを抽出する。
"""
from __future__ import annotations

import csv
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, List, Tuple

import pandas as pd
from src.behavior_pattern_mining.llm.formal_generation import InvalidGenerationResponse

from experiment_config import (
    BEDROCK_ESTIMATED_OUTPUT_TOKENS,
    BEDROCK_MAX_TOKENS,
    BEDROCK_MODEL_ID,
    BEDROCK_REGION,
    DATASET_NAME,
    DAYS,
    HAMMING_THRESHOLD,
    LLM_MAX_RETRIES_PER_RUN,
    LLM_MODEL_NAME,
    LLM_PROVIDER,
    LLM_RUNS_DEFAULT,
    LLM_TEMPERATURE,
    N_STATES,
    ROOT_DIR,
    SMOOTHING_WINDOW_SEC,
    TIME_MODES,
)
from src.behavior_pattern_mining.evaluation.adl import load_sensor_id_map
from src.behavior_pattern_mining.evaluation.adl_interpretation_set import (
    time_band_for_timestamp,
)
from src.behavior_pattern_mining.llm.client import (
    call_llm,
    load_dotenv,
    parse_pattern_records,
    resolve_llm_runtime_config,
)
from src.behavior_pattern_mining.llm.cost_estimator import print_bedrock_cost_estimate
from src.behavior_pattern_mining.llm.result_paths import (
    ensure_model_artifact_directory,
    model_identity,
    model_result_path,
)
from src.behavior_pattern_mining.states.state_mapping import (
    load_state_mapping,
    map_vector_to_state,
)
from src.behavior_pattern_mining.visualization import state_transition_visualizer as stv


# =============================
# ユーザー設定（必要に応じて変更）
# =============================
ENV_FILE_PATH = ROOT_DIR / ".env"
PROMPT_FILE_PATH = ROOT_DIR / "prompts" / "direct_log_pattern_extraction_prompt.md"
MODEL_NAME = LLM_MODEL_NAME
TEMPERATURE = LLM_TEMPERATURE
# 解析に使うログ日数
LOG_DAYS = DAYS
# プロンプトに入れる最大行数（0で無制限）
MAX_ROWS = 0
# 実行回数（同じ入力で複数回生成）
RUNS = LLM_RUNS_DEFAULT
# 1回の実行で失敗した場合の最大リトライ回数
MAX_RETRIES_PER_RUN = LLM_MAX_RETRIES_PER_RUN
# 入力ログ。現在の評価ではラベル付きCASASを入力元にし、activity begin/endは使わずセンサーイベントのみを抽出する。
INPUT_LOG_PATH = ROOT_DIR / "new_labeled_data" / f"{DATASET_NAME}.txt"
SENSOR_MAP_PATH = ROOT_DIR / "configs" / "aruba_sensor_map.json"
DIRECT_METRICS_FIELDNAMES = [
    "run",
    "time_period",
    "status",
    "model",
    "backend",
    "duration_sec",
    "prompt_tokens",
    "response_tokens",
    "total_tokens",
    "attempts",
    "num_patterns",
]

LLM_ONLY_TIME_MODES = ("split", "legacy")


def load_direct_metrics_by_run(path: Path) -> dict[int, dict]:
    """Load existing successful-run metrics so incremental runs do not erase them."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    by_run: dict[int, dict] = {}
    for row in rows:
        try:
            run = int(row.get("run", ""))
        except (TypeError, ValueError):
            continue
        by_run[run] = {field: row.get(field) for field in DIRECT_METRICS_FIELDNAMES}
    return by_run


def write_direct_metrics_by_run(path: Path, rows_by_run: dict[int, dict]) -> None:
    """Write one durable metrics row per successful direct-log run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=DIRECT_METRICS_FIELDNAMES)
        writer.writeheader()
        for run in sorted(rows_by_run):
            writer.writerow(rows_by_run[run])


def load_direct_metrics_by_run_and_period(path: Path) -> dict[tuple[int, str], dict]:
    """Read time-period metrics while remaining compatible with legacy one-row runs."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    result: dict[tuple[int, str], dict] = {}
    for row in rows:
        try:
            run = int(row.get("run", ""))
        except (TypeError, ValueError):
            continue
        time_period = str(row.get("time_period") or "All")
        result[(run, time_period)] = {
            field: row.get(field) for field in DIRECT_METRICS_FIELDNAMES
        }
    return result


def write_direct_metrics_by_run_and_period(
    path: Path,
    rows_by_key: dict[tuple[int, str], dict],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=DIRECT_METRICS_FIELDNAMES)
        writer.writeheader()
        for run, time_period in sorted(rows_by_key):
            row = rows_by_key[(run, time_period)]
            writer.writerow({field: row.get(field) for field in DIRECT_METRICS_FIELDNAMES})

PROMPT_TEMPLATE = """
あなたはスマートホームのデータサイエンティストであり、人間の行動分析のエキスパートです。
以下の入力は、ある単身高齢者宅のセンサログ（{DATASET}）から抽出された「代表状態の時系列」です。

## 状態の定義（デバイス対応表）
各状態がどのデバイスをON/OFFにしているかを以下の表に示します。
セルの値は 0（OFF）または 1（ON）です。

{STATE_TABLE}

## 入力データの背景
- 元のセンサログは、複数の状態パターンに圧縮・要約されています
- 各行は日時と、その時点での代表状態を示しています
- 状態は「状態1」「状態2」...「状態{N_STATES}」のように番号付けされています（ただしすべてが表れるとは限りません）

## ADL系列ラベル
各パターンには、解釈に対応するADLラベル集合を `ADL系列ラベル` として付けてください。
使用できるラベルは次の10種類だけです。

```text
Sleep
Wake-up
Meal
Relax
Outing
Hygiene
Housework
Other
Noise
Ambiguous
```

ラベルの意味:
- `Sleep`: 睡眠、就寝、ベッド上での長時間休息
- `Wake-up`: 起床直後の移動、朝の身支度、起床後の家内移動
- `Meal`: 食事準備、調理、食事、食後の片付け
- `Relax`: リビングや椅子での休息、くつろぎ
- `Outing`: 外出、帰宅、玄関を中心とする移動
- `Hygiene`: トイレ、浴室、洗面などの衛生行動
- `Housework`: 掃除、洗濯、片付け、換気などの家事
- `Other`: 上記に分類できるが明確でない行動
- `Noise`: 生活文脈を持たない無意味な往復やノイズ
- `Ambiguous`: 複数候補があり、ADLとして明確に判断できないもの

## 入力データ（状態の時系列）
{LOG_DATA}

## 実行タスク
以下の3つのステップに沿って内部で推論してください。
ただし、最終回答にはStep 1 / Step 2の説明文を一切出力しないでください。
最終回答はStep 3のJSON配列のみです。

### Step 1: 代表状態の解釈（内部推論のみ）
上記の状態定義表を参考に、各状態がどのような生活シーン（例: 就寝、起床、食事など）に対応するかを推測してください。
各状態のON/OFF状態の組み合わせから、居住者がどこで何をしているのかを推測します。

### Step 2: 頻出する行動パターンの抽出（内部推論のみ）
状態の時系列から、居住者がどのような意図を持って行動しているか、
ストーリーとして解釈できるパターンを抽出してください。
【厳守事項】
1. 各パターンの長さは必ず「2〜4個」の範囲内。
2. 同じ状態が連続するもの（状態1→状態1）は圧縮されているため除外。
3. 上記の条件を満たす意味のある行動ルートは、件数の制限を設けず、網羅的にすべて抽出してください。

### Step 3: JSONフォーマットでの最終出力（絶対厳守）
Step 2で抽出した「すべて」のパターンについて、後続のプログラムで読み込むためのJSON配列として出力してください。

出力ルール:
- 最終回答はJSON配列だけにしてください。
- Markdownのコードブロック（```json ... ```）は禁止です。
- JSON配列の前後に説明文、見出し、注釈、謝罪、箇条書き、自然言語を絶対に付けないでください。
- 各要素は必ず以下の4つのキーだけを持つJSONオブジェクトにしてください。
  - `パターン名`
  - `ADL系列ラベル`
  - `解釈の根拠`
  - `遷移のパターン`
- `ADL系列ラベル` は必ず文字列配列にしてください。単一ADLでも `["Sleep"]` のように配列にしてください。
- `ADL系列ラベル` には上記10種類の許可ラベル以外を入れないでください。
- `順序タイプ` や `ラベル信頼度` は出力しないでください。
- `遷移のパターン` は必ず文字列配列にしてください。例: `["状態4", "状態6"]`
- 末尾カンマ、コメント、未エスケープの改行、JSON以外の文字は禁止です。
- 抽出できるパターンがない場合も、空配列 `[]` だけを返してください。

出力例：
[
  {{
    "パターン名": "深夜のトイレ往復行動",
    "ADL系列ラベル": ["Sleep", "Hygiene"],
    "解釈の根拠": "就寝状態から廊下を経てトイレへ行き戻っているため。",
    "遷移のパターン": ["状態4", "状態6", "状態5", "状態1"]
  }},
  {{
    "パターン名": "起床から朝食までのルーチン",
    "ADL系列ラベル": ["Wake-up", "Meal"],
    "解釈の根拠": "寝室の反応から洗面所、キッチンへ移動しているため。",
    "遷移のパターン": ["状態4", "状態10", "状態13"]
  }}
]
""".strip()


def load_prompt_template(prompt_path: Path, fallback: str) -> str:
    """Require the maintained prompt; the historical embedded copy is stale."""
    if prompt_path.exists():
        return prompt_path.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(f"generation prompt is missing: {prompt_path}")


PROMPT_TEMPLATE = load_prompt_template(PROMPT_FILE_PATH, PROMPT_TEMPLATE)


def read_event_log(csv_path: Path) -> pd.DataFrame:
    """イベントログCSVを読み込み、timestamp/sensor/value に正規化する。"""
    if not csv_path.exists():
        raise FileNotFoundError(f"Input CSV not found: {csv_path}")

    # イベントログ形式（4列）/ 簡易形式（3列）の両対応
    df = pd.read_csv(csv_path, header=None)
    if len(df.columns) < 3:
        raise ValueError("Unsupported CSV format. Expected at least 3 columns.")

    if len(df.columns) >= 4:
        df = df.iloc[:, :4].copy()
        df.columns = ["date", "time", "sensor", "value"]
        df["timestamp"] = pd.to_datetime(
            df["date"].astype(str) + " " + df["time"].astype(str),
            format="mixed", errors="raise",
        )
    else:
        df = df.iloc[:, :3].copy()
        df.columns = ["timestamp", "sensor", "value"]
        df["timestamp"] = pd.to_datetime(df["timestamp"], format="mixed", errors="raise")

    if df[["timestamp", "sensor", "value"]].isna().any().any():
        raise ValueError("event log contains missing timestamp/sensor/value")
    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
    return df[["timestamp", "sensor", "value"]]


def convert_labeled_casas_to_event_csv(
    labeled_casas_path: Path,
    output_csv_path: Path,
    sensor_map_path: Path,
) -> int:
    """Extract sensor events from labeled CASAS txt, dropping activity labels."""
    sensor_map = load_sensor_id_map(sensor_map_path if sensor_map_path.exists() else None)
    output_csv_path.parent.mkdir(parents=True, exist_ok=True)
    row_count = 0
    with labeled_casas_path.open("r", encoding="utf-8") as src:
        with output_csv_path.open("w", encoding="utf-8", newline="") as dst:
            writer = csv.writer(dst)
            for raw_line in src:
                parts = raw_line.strip().split()
                if len(parts) < 4:
                    continue
                value = parts[3].strip().upper()
                if value not in {"ON", "OFF", "OPEN", "CLOSE", "PRESENT", "ABSENT"}:
                    continue
                sensor = sensor_map.get(parts[2].strip(), parts[2].strip())
                writer.writerow([parts[0], parts[1], sensor, value])
                row_count += 1
    return row_count


def is_labeled_casas_path(path: Path) -> bool:
    return path.suffix.lower() == ".txt"


def records_have_adl_sequence_labels(records: list[dict]) -> bool:
    return all(
        isinstance(record.get("ADL系列ラベル"), list)
        and bool(record.get("ADL系列ラベル"))
        for record in records
    )


def output_has_adl_sequence_labels(path: Path) -> bool:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(payload, list) and records_have_adl_sequence_labels(payload)


def direct_output_is_reusable(path: Path) -> bool:
    """Match the normal execution condition for skipping a direct-log run."""
    return path.exists() and output_has_adl_sequence_labels(path)


def split_direct_output_is_reusable(path: Path) -> bool:
    """Return whether a prior result is a complete split-time direct output."""
    if not path.exists():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (
        isinstance(payload, list)
        and records_have_adl_sequence_labels(payload)
        and all(record.get("time_period") in TIME_MODES for record in payload)
    )


def verify_formal_direct_run(directory, run, prompts, config, release, allowed_state_ids):
    """Verify a completed run against its durable responses before skipping it."""
    from src.behavior_pattern_mining.generation_release import digest
    from src.behavior_pattern_mining.llm.formal_generation import prepare_call
    from src.behavior_pattern_mining.llm.provenance import request_payload

    directory = Path(directory)
    metadata = json.loads((directory / f"llm_direct_run{run}_metadata.json").read_text(encoding="utf-8"))
    if (metadata.get("run"), metadata.get("model_id"), metadata.get("llm_only_time_mode"), metadata.get("status")) != (
        run, config.model_name, "split", "complete"
    ):
        raise ValueError("formal direct checkpoint metadata mismatch")
    periods = metadata.get("time_periods", [])
    if len(periods) != len(prompts) or {item.get("time_period") for item in periods} != set(prompts):
        raise ValueError("formal direct checkpoint time bands mismatch")
    expected = []
    for band, prompt in prompts.items():
        group = f"run{run}_{band}"
        if (directory / "requests" / f"{group}.pending").exists():
            raise RuntimeError("formal direct checkpoint has an unresolved pending request")
        saved = prepare_call(directory, f"{group}_attempt1", release, digest(request_payload(config, prompt)),
                             allowed_state_ids)
        if saved is None:
            raise ValueError("formal direct checkpoint lacks a saved response")
        records = parse_pattern_records(saved["processed_response"])
        expected.extend(attach_time_period_to_records(records, band, len(expected) + 1))
        row = next(item for item in periods if item["time_period"] == band)
        if row.get("status") != ("success" if records else "empty_prediction"):
            raise ValueError("formal direct checkpoint status mismatch")
    if json.loads((directory / f"{run}.json").read_text(encoding="utf-8")) != expected:
        raise ValueError("formal direct checkpoint differs from saved responses")


def prepare_input_csv(
    input_path: Path,
    sensor_map_path: Path = SENSOR_MAP_PATH,
    dataset_name: str = DATASET_NAME,
) -> tuple[Path, tempfile.TemporaryDirectory | None, int | None]:
    """Return an event CSV path, converting labeled CASAS txt when needed."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input log not found: {input_path}")
    if not is_labeled_casas_path(input_path):
        return input_path, None, None

    tmpdir = tempfile.TemporaryDirectory()
    converted_csv = Path(tmpdir.name) / f"{dataset_name}.csv"
    event_count = convert_labeled_casas_to_event_csv(
        labeled_casas_path=input_path,
        output_csv_path=converted_csv,
        sensor_map_path=sensor_map_path,
    )
    return converted_csv, tmpdir, event_count


def build_log_text(df: pd.DataFrame, max_rows: int) -> Tuple[str, bool]:
    truncated = False
    if max_rows > 0 and len(df) > max_rows:
        df = df.head(max_rows).copy()
        truncated = True

    # プロンプトに入れるタブ区切りログを構築
    lines = []
    for _, row in df.iterrows():
        ts = row["timestamp"]
        sensor = str(row["sensor"])
        value = str(row["value"])
        lines.append(f"{ts}\t{sensor}\t{value}")

    return "\n".join(lines), truncated


def build_prompt(
    dataset_name: str,
    days: int,
    log_text: str,
    truncated: bool,
    time_period: str | None = None,
) -> str:
    header = f"{dataset_name} / {days} days"
    log_section = log_text
    if truncated:
        # 入力が途中で切れていることを明示
        log_section = "[注: ログは先頭のみ抜粋]\n" + log_section

    prompt = (
        PROMPT_TEMPLATE
        .replace("{DATASET}", header)
        .replace("{LOG_DATA}", log_section)
    )
    if time_period is not None:
        start, end = TIME_MODES[time_period]
        prompt += (
            "\n\n## 入力時間帯\n"
            f"この入力は {time_period} ({start}–{end}) の代表状態系列だけです。"
            "他の時間帯の状態を仮定・連結せず、この時間帯内で完結する系列だけを抽出してください。"
        )
    return prompt


def find_state_file(dataset_name: str, n_states: int, hamming_threshold: int, num_days: int) -> Path:
    """
    state フォルダから対応する状態定義ファイルを探す
    
    ファイル名パターン: {DATASET_NAME}_{N_STATES}_{HAMMING_THRESHOLD}_{num_days}days.txt
                   または {DATASET_NAME}_{N_STATES}_{HAMMING_THRESHOLD}.txt
    
    Returns:
    --------
    Path
        見つかった状態ファイルのパス
        
    Raises:
    -------
    FileNotFoundError
        対応するファイルが見つからない場合
    """
    state_dir = ROOT_DIR / "state"
    
    # パターン1: {DATASET}_{N_STATES}_{H}_{days}days.txt
    pattern1 = state_dir / f"{dataset_name}_{n_states}_{hamming_threshold}_{num_days}days.txt"
    if pattern1.exists():
        return pattern1
    
    # パターン2: {DATASET}_{N_STATES}_{H}.txt
    pattern2 = state_dir / f"{dataset_name}_{n_states}_{hamming_threshold}.txt"
    if pattern2.exists():
        return pattern2
    
    raise FileNotFoundError(
        f"状態定義ファイルが見つかりません。"
        f"以下のファイルを確認してください:\n"
        f"  - {pattern1}\n"
        f"  - {pattern2}"
    )


def load_state_definition(state_file: Path) -> Tuple[dict, dict]:
    """
    状態定義ファイルを読み込み、状態ラベルと状態ベクトル(タプル)をマッピングする。
    提案法と同じ共有loaderを使い、未知状態行は最近傍探索の候補から除外する。
    
    ファイル形式（TSV）:
    状態    Sensor1  Sensor2  ...
    状態1   0        1        ...
    状態2   1        0        ...
    ...
    
    Returns:
    --------
    Tuple[dict, dict]
        (state_label_to_vector, vector_to_label)
        - state_label_to_vector: "状態1" -> (0, 1, 0, ...) のマッピング
        - vector_to_label: (0, 1, 0, ...) -> "状態1" のマッピング
    """
    _, vector_to_label = load_state_mapping(state_file, unknown_state="その他")
    state_label_to_vector = {
        state_label: vector for vector, state_label in vector_to_label.items()
    }
    return state_label_to_vector, vector_to_label


def state_table_to_text(state_file: Path) -> str:
    """
    状態定義ファイルをテキスト形式に変換（プロンプト用）
    
    Parameters:
    -----------
    state_file : Path
        状態定義ファイルのパス
    
    Returns:
    --------
    str
        TSV形式のテーブルテキスト
    """
    with open(state_file, "r", encoding="utf-8") as f:
        return f.read()


def map_vectors_to_states(
    state_vectors_df: pd.DataFrame,
    vector_to_label: dict[tuple[int, ...], str],
    hamming_threshold: int,
    sensor_columns: list[str] | None = None,
) -> Tuple[List[str], dict]:
    """
    圧縮された状態ベクトル DataFrame の各行を、状態ラベルにマッピング
    
    Parameters:
    -----------
    state_vectors_df : pd.DataFrame
        圧縮後の状態ベクトル（行=時刻、列=センサー）
    vector_to_label : dict
        状態ベクトル(タプル) -> ラベルのマッピング
    
    Returns:
    --------
    Tuple[List[str], dict]
        (state_labels, state_labels_dict)
        - state_labels: 各行のラベル（"状態1" など）
        - state_labels_dict: デバッグ情報
    """
    if sensor_columns is not None:
        if not state_vectors_df.columns.is_unique or set(state_vectors_df.columns) != set(sensor_columns):
            raise ValueError("sensor columns differ from the fixed state table")
        state_vectors_df = state_vectors_df.loc[:, sensor_columns]
    state_labels = []
    state_labels_dict = {}
    
    for idx, row in state_vectors_df.iterrows():
        vector = tuple(int(v) for v in row.values)

        # Reuse the proposal method's exact-match / nearest-Hamming mapping.
        # Dict insertion order is the state-table's existing representative-state
        # order, which also supplies the shared tie-break rule.
        label = map_vector_to_state(
            vector,
            vector_to_label,
            hamming_threshold,
            unknown_state="その他",
        )
        
        state_labels.append(label)
        if label not in state_labels_dict:
            state_labels_dict[label] = 0
        state_labels_dict[label] += 1
    
    return state_labels, state_labels_dict


def split_state_labels_by_time_period(
    timestamps: Any,
    state_labels: List[str],
) -> dict[str, list[tuple[Any, str]]]:
    """Partition the compressed representative-state series by configured modes.

    The input order is retained inside each period and every timestamp is assigned
    once through the same configured mode mapping used by Evaluation 6.
    """
    if len(timestamps) != len(state_labels):
        raise ValueError("timestamps and state labels must have the same length")
    grouped = {mode_name: [] for mode_name in TIME_MODES}
    for timestamp, state_label in zip(timestamps, state_labels):
        grouped[time_band_for_timestamp(timestamp)].append((timestamp, state_label))
    return grouped


def state_lines_for_time_period(items: list[tuple[Any, str]]) -> list[str]:
    """Render one already-partitioned representative-state sequence for the LLM."""
    return [item if isinstance(item, str) else f"{item[0]}\t{item[1]}" for item in items]


COMPACT_SERIES_LEGEND = (
    "日付,開始時刻の行が連続区間の開始です。以降の各行は時刻,状態番号,種別です。"
    "数字nは状態n、Oはその他、Cは境界前からの継続状態（carry-in）、Sは状態を示します。"
    "Cはその時刻の新たなセンサイベントを意味しません。区間をまたいで連結しないでください。"
)


def compact_segmented_lines(lines, band):
    """Encode segment headers and state rows without losing their contents."""
    compact = []
    date = None
    for line in lines:
        if line.startswith("--- 連続区間開始 "):
            fields = line.split()
            if len(fields) != 7 or fields[3] != band or fields[2] != fields[4]:
                raise ValueError("invalid segment header")
            date, clock = fields[2], fields[5]
            compact.append(f"{date},{clock}")
            continue
        stamp, state, kind = line.split("\t")
        if date is None or not stamp.startswith(date + " "):
            raise ValueError("state outside a dated segment")
        code = "O" if state == "その他" else state.removeprefix("状態")
        if code != "O" and (not state.startswith("状態") or not code.isdecimal()):
            raise ValueError("state ID cannot be encoded losslessly")
        if kind not in ("継続状態（carry-in）", "状態"):
            raise ValueError("unknown state origin")
        compact.append(f"{stamp[11:]},{code},{'C' if kind == '継続状態（carry-in）' else 'S'}")
    if expand_compact_lines(compact, band) != lines:
        raise ValueError("compact state series is not reversible")
    return compact


def expand_compact_lines(lines, band):
    """Recover the original dated segment markers and state lines."""
    expanded = []
    date = None
    for line in lines:
        fields = line.split(",")
        if len(fields) == 2:
            date, clock = fields
            expanded.append(f"--- 連続区間開始 {date} {band} {date} {clock} ---")
        elif len(fields) == 3 and date is not None:
            clock, code, kind = fields
            if kind not in ("C", "S") or (code != "O" and not code.isdecimal()):
                raise ValueError("invalid compact state row")
            state = "その他" if code == "O" else "状態" + code
            label = "継続状態（carry-in）" if kind == "C" else "状態"
            expanded.append(f"{date} {clock}\t{state}\t{label}")
        else:
            raise ValueError("invalid compact series")
    return expanded


def segmented_time_period_lines(visualizer, state_labels):
    """Use the STN's observed intervals and split at date, band, and gaps."""
    from dataclasses import dataclass
    from src.behavior_pattern_mining.data.temporal import daily_band_key, split_state_intervals

    @dataclass(frozen=True)
    class Span:
        start_time: Any
        end_time: Any
        state_id: str
        original_start: Any

    intervals = visualizer._state_intervals(state_labels)
    spans = [Span(item.start, item.end, item.state, item.start) for item in intervals]
    grouped = {band: [] for band in TIME_MODES}
    previous = None
    for item in split_state_intervals(spans):
        date, band = daily_band_key(item.start_time)
        segment_start = (previous is None or previous.end_time != item.start_time
                         or daily_band_key(previous.start_time) != (date, band))
        output = grouped[band]
        if segment_start:
            output.append(f"--- 連続区間開始 {date} {band} {item.start_time} ---")
        if segment_start or item.state_id != previous.state_id:
            kind = "継続状態（carry-in）" if item.start_time > item.original_start else "状態"
            output.append(f"{item.start_time}\t{item.state_id}\t{kind}")
        previous = item
    return grouped


def compress_consecutive_state_labels(
    items: list[tuple[Any, str]],
) -> list[tuple[Any, str]]:
    """Keep the first timestamp of each mapped-state run within one time period.

    ``create_state_vectors`` only removes equal raw 0/1 vectors.  With a positive
    Hamming threshold, different raw vectors can still map to the same
    representative state.  The proposed time-period transition network removes
    those post-mapping self transitions, so split LLM-only input must do the same.
    Callers partition first to preserve a state run on either side of a time-period
    boundary.
    """
    return [
        item
        for index, item in enumerate(items)
        if index == 0 or item[1] != items[index - 1][1]
    ]


def attach_time_period_to_records(
    records: list[dict],
    time_period: str,
    start_index: int,
) -> list[dict]:
    """Give each direct-log pattern an independent sequence × time-period identity."""
    return [
        {
            "pattern_id": f"D{start_index + offset:03d}_{time_period}",
            "group_pattern_id": f"D{start_index + offset:03d}",
            "time_period": time_period,
            "sequence": record.get("遷移のパターン", []),
            **record,
        }
        for offset, record in enumerate(records)
    ]


def time_period_token_totals(period_metrics: list[dict]) -> dict[str, float | int | None]:
    """Sum recorded API usage across the four split-time calls for one run."""
    api_metrics = [
        metric for metric in period_metrics if metric.get("status") != "no_input"
    ]

    def total(field: str) -> float | int | None:
        if not api_metrics:
            return 0
        values = [metric.get(field) for metric in api_metrics]
        if any(value is None for value in values):
            return None
        return sum(values)

    return {
        "api_call_count": len(api_metrics),
        "prompt_tokens": total("prompt_tokens"),
        "completion_tokens": total("response_tokens"),
        "api_total_tokens": total("total_tokens"),
    }


def main(
    log_days: int | None = None,
    state_days: int | None = None,
    output_dir: Path | None = None,
    runs: int | None = None,
    n_states: int | None = None,
    hamming_threshold: int | None = None,
    smoothing_window_sec: int = SMOOTHING_WINDOW_SEC,
    dataset_name: str = DATASET_NAME,
    sensor_map_path: Path = SENSOR_MAP_PATH,
    estimate_cost: bool = False,
    llm_only_time_mode: str = "split",
    best_condition_manifest: Path | None = None,
    prepare_only: bool = False,
    verify_only: bool = False,
    parallel_workers: int = 1,
) -> None:
    from src.behavior_pattern_mining.llm.provenance import (
        ensure_generation_contract, generation_contract, recorded_call,
    )
    effective_log_days = log_days if log_days is not None else LOG_DAYS
    if effective_log_days <= 0:
        raise ValueError("log_days must be >= 1")
    if state_days is not None and state_days <= 0:
        raise ValueError("state_days must be >= 1")
    effective_runs = runs if runs is not None else RUNS
    if effective_runs <= 0:
        raise ValueError("runs must be >= 1")
    effective_n_states = n_states if n_states is not None else N_STATES
    if effective_n_states <= 0:
        raise ValueError("n_states must be >= 1")
    effective_hamming_threshold = (
        hamming_threshold if hamming_threshold is not None else HAMMING_THRESHOLD
    )
    if effective_hamming_threshold < 0:
        raise ValueError("hamming_threshold must be >= 0")
    if smoothing_window_sec < 0:
        raise ValueError("smoothing_window_sec must be >= 0")
    if MAX_RETRIES_PER_RUN <= 0:
        raise ValueError("MAX_RETRIES_PER_RUN must be >= 1")
    if MAX_ROWS < 0:
        raise ValueError("MAX_ROWS must be >= 0")
    if llm_only_time_mode not in LLM_ONLY_TIME_MODES:
        raise ValueError(
            f"llm_only_time_mode must be one of {LLM_ONLY_TIME_MODES}: {llm_only_time_mode}"
        )

    # LLM provider設定の準備
    load_dotenv(ENV_FILE_PATH)
    llm_config = resolve_llm_runtime_config(
        default_provider=LLM_PROVIDER,
        gemini_model_name=MODEL_NAME,
        temperature=TEMPERATURE,
        bedrock_region=BEDROCK_REGION,
        bedrock_model_id=BEDROCK_MODEL_ID,
        bedrock_max_tokens=BEDROCK_MAX_TOKENS,
        bedrock_estimated_output_tokens=BEDROCK_ESTIMATED_OUTPUT_TOKENS,
    )
    identity = model_identity(llm_config.provider, llm_config.model_name)
    from src.behavior_pattern_mining.generation_release import active_release, sha256
    formal_release = active_release(llm_config)
    if (prepare_only or verify_only) and (
        not formal_release or formal_release["payload"]["protocol"].get("release_scope") != "downstream_generation"
        or llm_only_time_mode != "split" or estimate_cost or (prepare_only and verify_only)
    ):
        raise ValueError("direct preparation requires one downstream split-generation operation")
    source_log = INPUT_LOG_PATH
    selected_table = None
    if formal_release:
        from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import selected_14_preparation
        if best_condition_manifest is None:
            raise ValueError("formal direct generation requires the completed Evaluation 7 selection")
        selection, prepared = selected_14_preparation(best_condition_manifest, formal_release)
        protocol = formal_release["payload"]["protocol"]
        if (dataset_name != "aruba_individual" or llm_only_time_mode != "split"
                or effective_log_days != selection["generation_days"]
                or (state_days if state_days is not None else effective_log_days) != selection["generation_days"]
                or (effective_n_states, effective_hamming_threshold) != (selection["n_states"], selection["hamming_threshold"])
                or smoothing_window_sec != protocol["aruba"]["smoothing_window_sec"]
                or effective_runs != len(protocol["run_ids"])):
            raise ValueError("formal direct generation condition or run count mismatch")
        if protocol.get("release_scope") == "downstream_generation":
            selected_table = Path(prepared["state_table"])
            source_log = Path(prepared["source"])
        else:
            selected_table = find_state_file(dataset_name, effective_n_states, effective_hamming_threshold, selection["generation_days"])
        if (sha256(selected_table) != sha256(prepared["state_table"])
                or sha256(source_log) != sha256(prepared["source"])
                or sha256(sensor_map_path) != sha256(prepared["sensor_map"])):
            raise ValueError("formal direct generation source or state definition mismatch")

    # 入力ログに対して state_transition_visualizer の前処理を適用する。
    # ラベル付きCASAS txtを指定した場合は activity begin/end を捨て、
    # センサーイベントだけを一時CSVへ変換してから既存処理に渡す。
    csv_path, input_tmpdir, converted_event_count = prepare_input_csv(
        source_log, sensor_map_path, dataset_name
    )
    if output_dir is not None:
        effective_output_dir = output_dir
    elif (
        effective_log_days != DAYS
        or n_states is not None
        or hamming_threshold is not None
        or dataset_name != DATASET_NAME
    ):
        effective_output_dir = model_result_path(
            ROOT_DIR,
            identity,
            "llm_direct_"
            f"{dataset_name}_{effective_n_states}_{effective_hamming_threshold}_{effective_log_days}days"
            + ("_time_split" if llm_only_time_mode == "split" else ""),
        )
    else:
        effective_output_dir = model_result_path(
            ROOT_DIR,
            identity,
            f"llm_direct_{effective_log_days}"
            + ("_time_split" if llm_only_time_mode == "split" else ""),
        )

    try:
        if converted_event_count is not None:
            print(
                f"ラベル付きCASASからセンサーイベントを抽出しました: "
                f"{converted_event_count} events -> {csv_path}"
            )

        # visualizer を初期化（experiment_config から設定を取得）
        visualizer = stv.StateTransitionVisualizer(
            n_representative_states=effective_n_states,
            hamming_threshold=effective_hamming_threshold,
            data_duration_days=effective_log_days,
            smoothing_window_sec=smoothing_window_sec,
        )
    
        # load_data はイベント形式の DataFrame を返す
        events_df = visualizer.load_data(str(csv_path))
    
        # create_state_vectors で 1 秒解像度→スムージング→圧縮 を実行し、
        # self.state_vectors_df に圧縮後の時刻ごとの 0/1 ベクトルが入る
        state_vectors_df = visualizer.create_state_vectors(events_df)

        # state フォルダから対応する状態定義ファイルを読み込む
        effective_days = visualizer.effective_data_duration_days
        state_file_days = state_days if state_days is not None else effective_days
        state_file = selected_table or find_state_file(
            dataset_name,
            effective_n_states,
            effective_hamming_threshold,
            state_file_days,
        )
        print(f"状態定義ファイルを読み込み中: {state_file}")
    
        state_label_to_vector, vector_to_label = load_state_definition(state_file)
    
        # 圧縮された状態ベクトル DataFrame を状態ラベルにマッピング
        state_labels_list, state_labels_count = map_vectors_to_states(
            state_vectors_df,
            vector_to_label,
            effective_hamming_threshold,
            sensor_columns=load_state_mapping(state_file)[0],
        )
    
        print("状態マッピング完了:")
        for label, count in sorted(state_labels_count.items()):
            print(f"  {label}: {count}回")

        # マッピング後の状態パターンをテキスト形式に変換
        # 出力形式: "タイムスタンプ<TAB>状態ラベル（例: 状態1）"
        lines = []
        for timestamp, state_label in zip(visualizer.state_vectors_df.index, state_labels_list):
            lines.append(f"{timestamp}\t{state_label}")
    
        # プロンプトに共通で含める代表状態表は、提案法と同じK/h・生成期間のもの。
        state_table_text = state_table_to_text(state_file)
        from src.behavior_pattern_mining.llm.prompt_states import fill_state_examples

        if llm_only_time_mode == "split":
            if formal_release and MAX_ROWS:
                raise ValueError("formal generation forbids truncating input rows")
            segmented = segmented_time_period_lines(visualizer, state_labels_list)
            period_items = {band: compact_segmented_lines(items, band) for band, items in segmented.items()}
            prompts = {}
            for time_period, items in period_items.items():
                if items:
                    period_lines = state_lines_for_time_period(items)
                    cut = MAX_ROWS > 0 and len(period_lines) > MAX_ROWS
                    if cut:
                        period_lines = period_lines[:MAX_ROWS]
                    prompts[time_period] = fill_state_examples(build_prompt(
                        dataset_name=dataset_name, days=effective_log_days,
                        log_text=COMPACT_SERIES_LEGEND + "\n" + "\n".join(period_lines), truncated=cut, time_period=time_period,
                    ).replace("{N_STATES}", str(effective_n_states)).replace("{STATE_TABLE}", state_table_text), state_label_to_vector)
            contract_context = {
                "smoothing_window_sec": smoothing_window_sec, "h": effective_hamming_threshold,
                "time_mode": "split", "max_retries": MAX_RETRIES_PER_RUN,
                "allowed_state_ids": list(state_label_to_vector) + (["その他"] if "その他\t" in state_table_text else []),
            }
            if formal_release:
                contract_context.update({
                    "K": effective_n_states, "days": effective_log_days,
                    "state_days": state_file_days,
                    "state_table": str(state_file.resolve()), "state_table_sha256": sha256(state_file),
                    "source_log": str(source_log.resolve()), "source_log_sha256": sha256(source_log),
                    "sensor_map": str(sensor_map_path.resolve()), "sensor_map_sha256": sha256(sensor_map_path),
                    "selection_manifest": str(best_condition_manifest.resolve()),
                    "selection_manifest_sha256": sha256(best_condition_manifest),
                })
            contract = generation_contract(llm_config, prompts, contract_context)
            downstream = formal_release and formal_release["payload"]["protocol"].get("release_scope") == "downstream_generation"
            if downstream:
                from src.behavior_pattern_mining.generation_release import digest
                from src.behavior_pattern_mining.llm.provenance import request_payload
                cells = [{"run": run, "time_band": band,
                          "request_sha256": digest(request_payload(llm_config, prompts[band]))}
                         for run in range(1, effective_runs + 1) for band in formal_release["payload"]["protocol"]["time_bands"]]
                plan = {"release": formal_release["sha256"], "contract": contract["sha256"], "cells": cells}
                plan_path = effective_output_dir / "generation_plan.json"
                if plan_path.exists():
                    if json.loads(plan_path.read_text(encoding="utf-8")) != plan:
                        raise ValueError("formal direct request plan differs")
                elif not prepare_only:
                    raise ValueError("formal direct request plan has not been prepared")
                elif (list((effective_output_dir / "requests").glob("*"))
                      or list(effective_output_dir.glob("[0-9]*.json"))):
                    raise ValueError("formal direct outputs exist without a verified plan")
            existing_outputs = list(effective_output_dir.glob("[0-9]*.json"))
            if downstream:
                existing_outputs.extend((effective_output_dir / "requests").glob("*"))
            ensure_generation_contract(effective_output_dir, contract, existing_outputs,
                read_only=estimate_cost or verify_only or (downstream and not prepare_only))
            if downstream and not (effective_output_dir / "generation_contract.json").is_file():
                raise ValueError("formal direct generation contract has not been prepared")
            if downstream and (prepare_only or verify_only):
                if prepare_only and not plan_path.exists():
                    ensure_model_artifact_directory(
                        effective_output_dir, identity, temperature=llm_config.temperature,
                        region=llm_config.region_name, max_tokens=llm_config.max_tokens,
                        extra={"artifact_kind": "direct_log_llm_extraction", "llm_only_time_mode": "split",
                               "time_periods": list(TIME_MODES)},
                    )
                    from src.behavior_pattern_mining.evaluation.evaluation7_formal import write_json
                    write_json(plan_path, plan)
                if not (effective_output_dir / "generation_contract.json").is_file():
                    raise ValueError("formal direct generation contract has not been prepared")
                print(json.dumps({"release": formal_release["sha256"], "requests": len(cells),
                                  "contract": contract["sha256"]}, ensure_ascii=False))
                return
            metrics_path = effective_output_dir / f"llm_direct_metrics_{effective_log_days}days.csv"
            metrics_by_key = load_direct_metrics_by_run_and_period(metrics_path)
            mismatched_metrics = [
                row
                for row in metrics_by_key.values()
                if row.get("model") and row.get("model") != llm_config.model_name
            ]
            if mismatched_metrics:
                raise RuntimeError(f"別モデルのmetricsは再利用できません: {metrics_path}")

            if estimate_cost:
                user_messages: list[str] = []
                skipped_count = 0
                for run_idx in range(1, effective_runs + 1):
                    output_path = effective_output_dir / f"{run_idx}.json"
                    if split_direct_output_is_reusable(output_path):
                        skipped_count += sum(bool(period_items[mode]) for mode in TIME_MODES)
                        continue
                    for time_period, items in period_items.items():
                        if not items:
                            continue
                        lines_for_period = state_lines_for_time_period(items)
                        truncated = MAX_ROWS > 0 and len(lines_for_period) > MAX_ROWS
                        if truncated:
                            lines_for_period = lines_for_period[:MAX_ROWS]
                        user_messages.append(
                            fill_state_examples(build_prompt(
                                dataset_name=dataset_name,
                                days=effective_log_days,
                                log_text=COMPACT_SERIES_LEGEND + "\n" + "\n".join(lines_for_period),
                                truncated=truncated,
                                time_period=time_period,
                            ).replace("{N_STATES}", str(effective_n_states)).replace(
                                "{STATE_TABLE}", state_table_text
                            ), state_label_to_vector)
                        )
                print_bedrock_cost_estimate(
                    llm_config=llm_config,
                    user_messages=user_messages,
                    skipped_count=skipped_count,
                    run_ids=list(range(1, effective_runs + 1)),
                )
                return

            ensure_model_artifact_directory(
                effective_output_dir,
                identity,
                temperature=llm_config.temperature,
                region=llm_config.region_name,
                max_tokens=llm_config.max_tokens,
                extra={
                    "artifact_kind": "direct_log_llm_extraction",
                    "llm_only_time_mode": "split",
                    "time_periods": list(TIME_MODES),
                },
            )
            if downstream and parallel_workers > 1:
                from src.behavior_pattern_mining.llm.parallel_generation import prefetch_requests
                for run_idx in range(1, effective_runs + 1):
                    if (effective_output_dir / f"{run_idx}.json").exists():
                        verify_formal_direct_run(effective_output_dir, run_idx, prompts, llm_config, formal_release,
                                                 contract_context["allowed_state_ids"])
                prefetch_requests(effective_output_dir, contract, plan, formal_release, llm_config, call_llm,
                                  workers=parallel_workers, mode_names=False)
            for run_idx in range(1, effective_runs + 1):
                output_path = effective_output_dir / f"{run_idx}.json"
                if formal_release and output_path.exists():
                    verify_formal_direct_run(effective_output_dir, run_idx, prompts, llm_config, formal_release,
                                             contract_context["allowed_state_ids"])
                    print(f"Run {run_idx}: 保存済み応答と出力を照合しました -> {output_path}")
                    continue
                if split_direct_output_is_reusable(output_path):
                    print(f"Run {run_idx}: 時間帯別出力が既に存在するためスキップします -> {output_path}")
                    continue

                output_records: list[dict] = []
                run_period_metrics: list[dict] = []
                for time_period, items in period_items.items():
                    if not items:
                        metric = {
                            "run": run_idx,
                            "time_period": time_period,
                            "status": "no_input",
                            "model": llm_config.model_name,
                            "backend": "not_called",
                            "duration_sec": None,
                            "prompt_tokens": None,
                            "response_tokens": None,
                            "total_tokens": None,
                            "attempts": 0,
                            "num_patterns": 0,
                        }
                        metrics_by_key[(run_idx, time_period)] = metric
                        run_period_metrics.append(metric)
                        continue

                    lines_for_period = state_lines_for_time_period(items)
                    truncated = MAX_ROWS > 0 and len(lines_for_period) > MAX_ROWS
                    if truncated:
                        lines_for_period = lines_for_period[:MAX_ROWS]
                    user_message = prompts[time_period]

                    attempt = 0
                    while True:
                        try:
                            llm_text, backend, usage, duration_sec = recorded_call(
                                llm_config, user_message, effective_output_dir,
                                f"run{run_idx}_{time_period}_attempt{attempt + 1}", call_llm)
                            if not llm_text:
                                raise RuntimeError("LLMから空の応答が返されました。")
                            records = parse_pattern_records(llm_text)
                            if not records_have_adl_sequence_labels(records):
                                raise RuntimeError("LLM応答にADL系列ラベルが含まれていません。")
                            break
                        except InvalidGenerationResponse:
                            if not formal_release:
                                raise
                            from src.behavior_pattern_mining.llm.provenance import confirmed_failure
                            failure = confirmed_failure(effective_output_dir, f"run{run_idx}_{time_period}_attempt1", formal_release)
                            metric = {"run": run_idx, "time_period": time_period, "model": llm_config.model_name,
                                      "backend": "response_rejected", "duration_sec": None, "prompt_tokens": None,
                                      "response_tokens": None, "total_tokens": None, "attempts": failure["attempt"],
                                      "num_patterns": None, **failure}
                            metrics_by_key[(run_idx, time_period)] = metric
                            run_period_metrics.append(metric)
                            records = None
                            break
                        except Exception as exc:
                            if formal_release:
                                raise
                            attempt += 1
                            print(
                                f"Run {run_idx} {time_period} failed "
                                f"(attempt {attempt}/{MAX_RETRIES_PER_RUN}): {exc}"
                            )
                            if attempt >= MAX_RETRIES_PER_RUN:
                                raise

                    if records is None:
                        continue
                    output_records.extend(
                        attach_time_period_to_records(
                            records, time_period, len(output_records) + 1
                        )
                    )
                    metric = {
                        "run": run_idx,
                        "time_period": time_period,
                        "status": "empty_prediction" if not records else "success",
                        "model": llm_config.model_name,
                        "backend": backend,
                        "duration_sec": duration_sec,
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "response_tokens": usage.get("response_tokens"),
                        "total_tokens": usage.get("total_tokens"),
                        "attempts": attempt + 1,
                        "num_patterns": len(records),
                    }
                    metrics_by_key[(run_idx, time_period)] = metric
                    run_period_metrics.append(metric)

                failed_run = formal_release and any(item["status"] == "failed" for item in run_period_metrics)
                if not failed_run:
                    output_path.write_text(
                        json.dumps(output_records, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )
                (effective_output_dir / f"llm_direct_run{run_idx}_metadata.json").write_text(
                    json.dumps(
                        {
                            "run": run_idx,
                            "llm_only_time_mode": "split",
                            "provider": identity.provider,
                            "model_id": identity.model_id,
                            "model_display_name": identity.result_name,
                            "region": llm_config.region_name,
                            "temperature": llm_config.temperature,
                            "max_tokens": llm_config.max_tokens,
                            "time_periods": run_period_metrics,
                            "status": "failed" if failed_run else "complete",
                            "token_totals": time_period_token_totals(run_period_metrics),
                            "executed_at": datetime.now(timezone.utc).isoformat(),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ) + "\n",
                    encoding="utf-8",
                )
                if failed_run:
                    print(f"Run {run_idx}: 生成失敗を記録しました。完全なrun出力は作成しません。")
                else:
                    print(f"Run {run_idx}: 時間帯別LLM-only出力を保存しました ({len(output_records)} patterns) -> {output_path}")
                if formal_release:
                    from src.behavior_pattern_mining.llm.provenance import write_generation_status
                    observations = [{"time_band": item["time_period"],
                                     **({k: item[k] for k in ("status", "failure_class", "reason", "attempt") if k in item}
                                        if item["status"] == "failed" else {"status": "success"})}
                                    for item in run_period_metrics]
                    write_generation_status(effective_output_dir, run_idx, llm_config.model_name, "llm_only",
                        {"K": effective_n_states, "h": effective_hamming_threshold, "days": effective_log_days},
                        observations, formal_release["payload"]["protocol"]["run_ids"], formal_release["payload"]["protocol"]["time_bands"])

            write_direct_metrics_by_run_and_period(metrics_path, metrics_by_key)
            print(f"時間帯別トークン使用量と応答時間を保存しました: {metrics_path}")
            if formal_release:
                status_path = effective_output_dir / "generation_status.json"
                if status_path.exists() and json.loads(status_path.read_text(encoding="utf-8")).get("failures"):
                    raise RuntimeError(f"generation requests were processed but some failed: {status_path}")
            return

        log_text = "\n".join(lines)
        # legacy: prior one-prompt direct-log baseline, intentionally retained.
        log_lines = lines
        if MAX_ROWS > 0 and len(lines) > MAX_ROWS:
            log_lines = lines[:MAX_ROWS]
            log_text = "\n".join(log_lines)
            truncated = True
        else:
            truncated = False

        prompt_log_lines = len(log_lines)
        user_message = fill_state_examples(build_prompt(
            dataset_name=dataset_name,
            days=effective_log_days,
            log_text=log_text,
            truncated=truncated
        ).replace("{N_STATES}", str(effective_n_states)).replace("{STATE_TABLE}", state_table_text), state_label_to_vector)

        contract = generation_contract(llm_config, {"legacy": user_message}, {
            "smoothing_window_sec": smoothing_window_sec, "h": effective_hamming_threshold,
            "time_mode": "legacy", "max_retries": MAX_RETRIES_PER_RUN,
        })
        ensure_generation_contract(effective_output_dir, contract,
            list(effective_output_dir.glob("[0-9]*.json")), read_only=estimate_cost)
        if estimate_cost:
            run_ids = list(range(1, effective_runs + 1))
            user_messages: list[str] = []
            skipped_count = 0
            for run_idx in run_ids:
                output_path = effective_output_dir / f"{run_idx}.json"
                if direct_output_is_reusable(output_path):
                    skipped_count += 1
                else:
                    user_messages.append(user_message)
            print_bedrock_cost_estimate(
                llm_config=llm_config,
                user_messages=user_messages,
                skipped_count=skipped_count,
                run_ids=run_ids,
            )
            return

        ensure_model_artifact_directory(
            effective_output_dir,
            identity,
            temperature=llm_config.temperature,
            region=llm_config.region_name,
            max_tokens=llm_config.max_tokens,
            extra={"artifact_kind": "direct_log_llm_extraction"},
        )

        backend_name = "unknown"
        metrics_path = effective_output_dir / f"llm_direct_metrics_{effective_log_days}days.csv"
        metrics_by_run = load_direct_metrics_by_run(metrics_path)
        mismatched_metrics = [
            row
            for row in metrics_by_run.values()
            if row.get("model") and row.get("model") != llm_config.model_name
        ]
        if mismatched_metrics:
            raise RuntimeError(
                f"別モデルのmetricsは再利用できません: {metrics_path}"
            )
        for run_idx in range(1, effective_runs + 1):
            output_path = effective_output_dir / f"{run_idx}.json"
            if direct_output_is_reusable(output_path):
                print(f"Run {run_idx}: ADL系列ラベル付き出力が既に存在するためスキップします -> {output_path}")
                continue
            if output_path.exists():
                print(f"Run {run_idx}: 既存出力にADL系列ラベルが無いため再生成します -> {output_path}")

            # 選択したLLM providerに問い合わせ
            attempt = 0
            while True:
                try:
                    llm_text, backend, usage, duration_sec = recorded_call(
                        llm_config, user_message, effective_output_dir,
                        f"run{run_idx}_legacy_attempt{attempt + 1}", call_llm)

                    if not llm_text:
                        raise RuntimeError("LLMから空の応答が返されました。")

                    # 応答をJSON配列として解釈し保存
                    records = parse_pattern_records(llm_text)
                    if not records_have_adl_sequence_labels(records):
                        raise RuntimeError("LLM応答にADL系列ラベルが含まれていません。")
                    output_path.write_text(
                        json.dumps(records, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    metrics_by_run[run_idx] = {
                        "run": run_idx,
                        "model": llm_config.model_name,
                        "backend": backend,
                        "duration_sec": duration_sec,
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "response_tokens": usage.get("response_tokens"),
                        "total_tokens": usage.get("total_tokens"),
                        "attempts": attempt + 1,
                    }
                    (
                        effective_output_dir
                        / f"llm_direct_run{run_idx}_metadata.json"
                    ).write_text(
                        json.dumps(
                            {
                                "run": run_idx,
                                "provider": identity.provider,
                                "model_id": identity.model_id,
                                "model_display_name": identity.result_name,
                                "region": llm_config.region_name,
                                "temperature": llm_config.temperature,
                                "max_tokens": llm_config.max_tokens,
                                "executed_at": datetime.now(timezone.utc).isoformat(),
                                "backend": backend,
                                "duration_sec": duration_sec,
                                "usage": usage,
                                "attempts": attempt + 1,
                            },
                            ensure_ascii=False,
                            indent=2,
                        )
                        + "\n",
                        encoding="utf-8",
                    )
                    break
                except InvalidGenerationResponse:
                    raise
                except Exception as exc:
                    attempt += 1
                    print(f"Run {run_idx} failed (attempt {attempt}/{MAX_RETRIES_PER_RUN}): {exc}")
                    if attempt >= MAX_RETRIES_PER_RUN:
                        print(f"Run {run_idx} exceeded max retries. Aborting.")
                        raise

            backend_name = backend
            print("=" * 80)
            print("LLM系列抽出（状態定義ファイル利用）")
            print("=" * 80)
            print(f"入力ファイル          : {source_log}")
            if converted_event_count is not None:
                print(f"一時イベントCSV       : {csv_path}")
            print(f"対象日数              : {effective_log_days}")
            print(f"代表状態数            : {effective_n_states}")
            print(f"ハミング距離閾値      : {effective_hamming_threshold}")
            print(f"状態定義ファイル      : {state_file}")
            print(f"状態定義日数          : {state_file_days}")
            print(f"状態パターン長      : {len(state_labels_list)}")
            print(f"使用するパターン行数: {prompt_log_lines}")
            print(f"最大行数              : {MAX_ROWS}")
            print(f"モデル                : {llm_config.model_name}")
            print(f"利用SDK               : {backend}")
            print(f"出力ファイル          : {output_path}")
            print(f"抽出パターン数        : {len(records)}")
            print(f"実行回数              : {run_idx}/{effective_runs}")
            print("=" * 80)

        # メトリクスをCSVに保存
        if metrics_by_run:
            write_direct_metrics_by_run(metrics_path, metrics_by_run)
            print(f"トークン使用量と応答時間を保存しました: {metrics_path}")
    finally:
        if input_tmpdir is not None:
            input_tmpdir.cleanup()


if __name__ == "__main__":
    main()
