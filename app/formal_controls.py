"""Shared Streamlit controls for offline preparation and paid generation."""
import os
import subprocess

import streamlit as st

from app.utils import redact_text
from src.behavior_pattern_mining.evaluation.evaluation7_monitor import Rates, expected_cost
from src.behavior_pattern_mining.generation_release import read_json
from src.behavior_pattern_mining.llm.client import approximate_bedrock_input_tokens, build_bedrock_messages


PREPARATION_ERRORS = (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError)


def api_disabled(settings):
    return settings["dry_run"] or os.environ.get("BPM_EVALUATION7_OFFLINE") == "1"


def release_picker(choices, key, title="実験条件の詳細"):
    if not choices:
        return None
    with st.expander(title):
        return st.selectbox("凍結済みの実験条件", choices, format_func=lambda path: path.name, key=key)


def prepare_action(key, action, *, ready=False, busy=False, disabled=False):
    label = "準備完了" if ready else "準備中" if busy else "実行準備をする"
    if st.button(label, key=key, type="secondary" if ready or busy else "primary",
                 disabled=ready or busy or disabled, icon=":material/check:" if ready else None):
        try:
            with st.spinner("入力と実験条件をオフラインで確認中"):
                action()
            st.rerun()
        except PREPARATION_ERRORS as exc:
            st.error(redact_text(str(exc)))


@st.fragment(run_every=4)
def refresh_at_finish(lock):
    from app.run_activity import lock_in_use

    if not lock_in_use(lock):
        st.rerun()


def generation_confirmation(release, key, settings, plans, running, results, *, completed=False):
    if not plans:
        return None
    if completed:
        st.success("パターン生成が完了しました。既存の保存結果を利用できます。")
        return None
    rates = Rates()
    cells = []
    max_tokens = None
    for _, directory, mode_names, requests in plans:
        contract = read_json(directory / "generation_contract.json")["payload"]
        max_tokens = contract["runtime"]["max_tokens"]
        prompts = contract["requests"]
        estimates = {band: approximate_bedrock_input_tokens(build_bedrock_messages(prompt))
                     for band, prompt in prompts.items()}
        for cell in requests:
            band = cell["time_band"]
            prompt_key = f"state_transition_{band}.json" if mode_names else band
            cells.append({"estimated_input_tokens": estimates[prompt_key]})
    estimate = expected_cost({"cells": cells}, rates, 1000, max_tokens)
    st.caption(f"{estimate['requests']}要求 · 入力概算 {estimate['input_tokens']:,} tokens")
    st.caption(f"全要求を送信した場合の概算　出力1,000 tokens/件で {estimate['normal_usd']:,.2f} USD、"
               f"最大出力で {estimate['max_output_usd']:,.2f} USD、最大2試行の想定で {estimate['two_attempts_usd']:,.2f} USD。")
    if api_disabled(settings):
        st.caption("外部APIは無効です。")
    with st.form(f"{key}_start_{release.name}_{results.name}", clear_on_submit=True):
        workers = st.number_input("同時に処理する要求数の上限", min_value=1, max_value=4, value=1, step=1,
                                  help="1は順次送信。上限を増やすと同時に送る要求が増え、APIの利用枠に早く達する場合があります。")
        st.caption(f"参考単価（USD/100万 tokens）入力 {rates.input:.2f} / 出力 {rates.output:.2f}。"
                   f"入力が272,000 tokens超の要求は入力 {rates.long_input:.2f} / 出力 {rates.long_output:.2f}。")
        confirmed = st.checkbox("実験条件と費用を確認し、有料API送信を許可する", disabled=api_disabled(settings))
        with st.expander("保存先と確認コード"):
            st.code(str(results), language="text")
            code = st.text_input(f"確認コード　{release.name[-8:]}", disabled=api_disabled(settings))
        if st.form_submit_button("パターン生成のみを開始・再開", type="primary",
                                 disabled=running or api_disabled(settings)):
            if confirmed and code.strip() == release.name[-8:] and not api_disabled(settings):
                return workers
            st.error("有料送信の許可と確認コードを入力してください。")
    return None
