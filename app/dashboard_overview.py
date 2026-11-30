"""Experiment routes and the prerequisites exposed by the dashboard."""

from dataclasses import dataclass
from pathlib import Path

import streamlit as st

from app.evaluation7_selection import MANIFEST_PATH
from app.utils import redact_text


@dataclass(frozen=True)
class Evaluation:
    title: str
    dataset: str
    purpose: str
    dependency: str | None
    conditions: str
    generation: str


EVALUATIONS = {
    "評価4": Evaluation("ADL区間検出", "Aruba", "検出した区間を正解ADL区間と照合", None,
                        "評価4のCLI設定", "ステップ実行"),
    "評価5": Evaluation("パターン品質", "Aruba", "有用性・断片化・文脈のない出力を評価", "評価7",
                        "154日・提案手法", "評価8と共用"),
    "評価6": Evaluation("ADLラベル集合", "Aruba", "提案手法とLLM単独のADLラベル集合を比較", "評価7",
                        "学習14日・テスト Day 155–220", "Full LLM単独 / Strict"),
    "評価7": Evaluation("K・hの選定", "Aruba", "検証期間の集合F1で代表状態数と距離閾値を選定", None,
                        "学習14日・検証 Day 15–154", "28条件 × 5 run × 4時間帯"),
    "評価8": Evaluation("頻度帯別のADL整合性", "Aruba", "頻度帯ごとの整合性を集計", "評価7",
                        "154日単独、または評価6の14日比較", "154日版は評価5と共用"),
    "評価9": Evaluation("合成ログの系列回収", "Hestia", "既知の系列とADLを合成ログから回収", None,
                        "選択した実験プリセット", "ステップ実行"),
    "評価10": Evaluation("実宅での将来再現性", "SwitchBot", "過去から抽出したパターンの未来期間での再出現を測る",
                         "評価7", "選択したスナップショットの時系列分割", "5 run × 4時間帯"),
}

FORMAL_MODEL = "us.openai.gpt-6.2-sol"


@st.cache_data(ttl=60, show_spinner=False)
def read_selection(root: str, manifest_mtime: int, completion_mtime: int):
    from app.evaluation7_selection import verified_selection
    return verified_selection(Path(root))


def get_selection(root: Path, verifier=None):
    manifest = root / MANIFEST_PATH
    completion = manifest.with_name("evaluation7_completion.json")
    verify = verifier or read_selection
    return verify(str(root), manifest.stat().st_mtime_ns, completion.stat().st_mtime_ns)


def selection_for_display(root, verifier=None):
    import subprocess

    try:
        return get_selection(root, verifier), None
    except FileNotFoundError:
        return None, "評価7の正式選定待ち"
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        return None, redact_text(str(exc))


def render_overview(repo, settings, activities, open_evaluation):
    st.header("実験の全体像")
    st.caption(f"選択中のモデル　{settings['model_label']}")
    selection, reason = selection_for_display(repo)
    if selection:
        st.success(f"評価7の選定済み条件　K={selection[1]}、h={selection[2]}")
    else:
        st.info("評価7でパターン生成・採点を完了すると、評価5・6・8・10が選定条件を参照できます。評価4・9は独立しています。")
        if reason != "評価7の正式選定待ち":
            with st.expander("選定記録の確認"):
                st.text(reason)
    formal = settings["model_id"] == FORMAL_MODEL
    if not formal:
        st.caption("この画面の正式生成には GPT-6.2 Sol を使用します。")

    ordered = ("評価7", "評価4", "評価9", "評価5", "評価6", "評価8", "評価10")
    for start in range(0, len(ordered), 2):
        for number, column in zip(ordered[start:start + 2], st.columns(2)):
            evaluation = EVALUATIONS[number]
            with column, st.container(border=True):
                st.markdown(f"#### {number}　{evaluation.title}")
                st.write(evaluation.purpose)
                st.caption(f"{evaluation.dataset} · {evaluation.conditions} · {settings['model_label']}")
                if number in {"評価4", "評価9"}:
                    next_action = "条件と入力を確認"
                elif not formal:
                    next_action = "正式実験のモデルを選択"
                elif evaluation.dependency and not selection:
                    next_action = "評価7の選定記録を確認"
                else:
                    next_action = "評価画面で準備状況を確認"
                st.write(f"次の操作　{next_action}")
                if number == "評価8":
                    st.caption("14日比較は評価6の詳細結果を入力に使用します。")
                latest = {}
                model = settings["model_label"].removesuffix("（既定）")
                for job in activities:
                    if number in job.evaluations and job.model.removesuffix("（既定）") == model:
                        latest.setdefault(job.title, job.state)
                st.caption(f"生成　{evaluation.generation}")
                recent = " · ".join(f"{title} {state}" for title, state in latest.items())
                st.caption(recent or "このモデルの実行記録なし")
                st.button(f"{number}を開く", type="primary" if number == "評価7" and not selection else "secondary",
                          key=f"overview_{number}", on_click=open_evaluation, args=(number,))
