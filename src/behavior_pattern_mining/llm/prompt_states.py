"""Render examples from the actual state definition, never hard-coded IDs."""
import json
import re


def table_state_ids(table):
    rows = [line.split("\t", 1)[0].strip() for line in table.splitlines()[1:] if line.strip()]
    return [row for row in rows if row and row != "その他"]


def fill_state_examples(prompt, state_ids):
    ids = [str(value) for value in state_ids if str(value).strip() and value != "その他"]
    if len(set(ids)) < 2:
        prompt = prompt.replace("{OUTPUT_EXAMPLE}", "[]")
        return re.sub(r"```json\s*\{[^`]*\{EXAMPLE_STATE_1\}[^`]*\}\s*```",
                      "```json\n[]\n```", prompt, flags=re.DOTALL)
    first = ids[0]
    second = next(value for value in ids[1:] if value != first)
    example = [{"パターン名": "入力に基づくパターンの例", "ADL系列ラベル": ["Other"],
                "解釈の根拠": "入力に基づく根拠を記述する。", "遷移のパターン": [first, second]}]
    return (prompt.replace("{OUTPUT_EXAMPLE}", json.dumps(example, ensure_ascii=False, indent=2))
            .replace("{EXAMPLE_STATE_1}", first).replace("{EXAMPLE_STATE_2}", second))
