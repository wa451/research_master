"""状態系列の圧縮と遷移確率計算を行う純粋関数。"""

from __future__ import annotations

from collections import Counter, defaultdict
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Generic, Hashable, Iterable, Sequence, TypeVar


StateT = TypeVar("StateT", bound=Hashable)


@dataclass(frozen=True)
class TransitionStatistics(Generic[StateT]):
    """圧縮済み状態系列から得た出現回数と条件付き遷移確率。"""

    occurrences: dict[StateT, int]
    probabilities: dict[StateT, dict[StateT, float]]


def compress_consecutive_states(state_sequence: Sequence[StateT]) -> list[StateT]:
    """連続する同一状態を1状態へ圧縮し、元の出現順で返す。

    自己連続遷移を遷移ネットワークのエッジとして数えないための処理である。
    非連続に再出現する状態は削除しない。時刻を持たない補助関数なので、
    STNの境界処理には ``compute_interval_statistics`` を使う。
    """
    return [
        state
        for index, state in enumerate(state_sequence)
        if index == 0 or state != state_sequence[index - 1]
    ]


def compute_transition_statistics(
    compressed_sequence: Sequence[StateT],
) -> TransitionStatistics[StateT]:
    """圧縮済み系列の出現回数と遷移元ごとの確率を計算する。

    状態の出現回数は系列中の各状態を数える。遷移確率は隣接する状態対を
    数え、各遷移元から出る全遷移数を分母として正規化する。辞書は系列で
    最初に現れた状態・遷移の順に挿入し、JSON出力とLLM入力の順序を変えない。
    """
    occurrences = dict(Counter(compressed_sequence))
    transition_counts: defaultdict[StateT, defaultdict[StateT, int]] = defaultdict(
        lambda: defaultdict(int)
    )

    for index in range(len(compressed_sequence) - 1):
        from_state = compressed_sequence[index]
        to_state = compressed_sequence[index + 1]
        transition_counts[from_state][to_state] += 1

    probabilities: dict[StateT, dict[StateT, float]] = {}
    for from_state, to_states in transition_counts.items():
        total = sum(to_states.values())
        probabilities[from_state] = {
            to_state: count / total
            for to_state, count in to_states.items()
        }

    return TransitionStatistics(
        occurrences=occurrences,
        probabilities=probabilities,
    )


def compute_state_durations(
    state_sequence: Sequence[StateT],
    timestamps: Sequence[datetime],
    known_states: Iterable[StateT],
    final_duration_seconds: float = 1.0,
) -> dict[StateT, float]:
    """状態変化点の時刻差から状態ごとの総滞在秒数を計算する。

    ``state_sequence`` と ``timestamps`` は同じ位置が対応する圧縮済み系列である。
    各状態は次の変化時刻まで滞在したものとし、最後の状態だけは既存仕様の
    ``final_duration_seconds``（既定1秒）を加える。``known_states`` の順序で
    0秒の状態も初期化し、JSON node順と欠損状態の扱いを維持する。
    """
    # 出現しない状態は従来どおり整数0のまま保持し、内部スナップショットも変えない。
    durations = {state: 0 for state in known_states}
    for index, state in enumerate(state_sequence):
        if index < len(timestamps) - 1:
            duration = (timestamps[index + 1] - timestamps[index]).total_seconds()
        else:
            duration = final_duration_seconds
        durations[state] += duration
    return durations


@dataclass(frozen=True)
class StateInterval(Generic[StateT]):
    """既知の状態が持続する半開区間 [start, end)。"""

    start: datetime
    end: datetime
    state: StateT


@dataclass(frozen=True)
class IntervalStatistics(Generic[StateT]):
    occurrences: dict[StateT, int]
    probabilities: dict[StateT, dict[StateT, float]]
    durations: dict[StateT, float]
    num_days: int
    sequence: list[StateT]


def build_state_intervals(
    state_sequence: Sequence[StateT],
    timestamps: Sequence[datetime],
    observation_spans: Sequence[tuple[datetime, datetime]],
) -> list[StateInterval[StateT]]:
    """変化点を観測範囲で切り、未観測gapへ状態を延長しない。

    spansは圧縮前のサンプル範囲（最後のサンプルの終了を含む）から渡す。
    同一状態の圧縮で失われたgap後の開始点も、この範囲から復元する。
    """
    if len(state_sequence) != len(timestamps):
        raise ValueError("states and timestamps must have the same length")
    if any(a >= b for a, b in zip(timestamps, timestamps[1:])):
        raise ValueError("timestamps must be strictly increasing")
    intervals = []
    previous_end = None
    for start, end in observation_spans:
        if end <= start or (previous_end is not None and start < previous_end):
            raise ValueError("observation spans must be positive, ordered and non-overlapping")
        previous_end = end
        index = bisect_right(timestamps, start) - 1
        if index < 0:
            raise ValueError("observation span has no initial state")
        cursor = start
        while cursor < end:
            stop = min(end, timestamps[index + 1]) if index + 1 < len(timestamps) else end
            intervals.append(StateInterval(cursor, stop, state_sequence[index]))
            cursor = stop
            index += 1
    return intervals


def _clock_minutes(value: str) -> int:
    hour, minute = map(int, value.split(":"))
    if not (0 <= hour <= 24 and 0 <= minute < 60) or (hour == 24 and minute):
        raise ValueError(f"invalid time boundary: {value}")
    return hour * 60 + minute


def compute_interval_statistics(
    intervals: Sequence[StateInterval[StateT]],
    known_states: Iterable[StateT],
    time_mode: tuple[str, str] = ("00:00", "24:00"),
) -> IntervalStatistics[StateT]:
    """日・時間帯・gapを越えず、滞在秒数と実際の隣接変化を集計する。

    開始境界のcarry-inは出現として含めるが、境界をまたぐedgeは作らない。
    日数は正の観測時間がある暦日数。日をまたぐカスタム時間帯も深夜で切る。
    辞書の初出順、出辺回数による正規化、既知状態の0秒初期化を維持する。
    """
    start_minute = _clock_minutes(time_mode[0]) % 1440
    end_minute = _clock_minutes(time_mode[1])
    if start_minute == end_minute:
        raise ValueError("time mode must have positive duration")
    windows = ([(start_minute, end_minute)] if start_minute < end_minute else
               [(0, end_minute), (start_minute, 1440)])
    durations = {state: 0 for state in known_states}
    occurrences: Counter[StateT] = Counter()
    counts: defaultdict[StateT, Counter] = defaultdict(Counter)
    days = set()
    sequence = []
    previous_piece = None
    previous_end = None
    for interval in intervals:
        if interval.end <= interval.start or (
            previous_end is not None and interval.start < previous_end
        ):
            raise ValueError("intervals must be positive, ordered and non-overlapping")
        previous_end = interval.end
        day = interval.start.replace(hour=0, minute=0, second=0, microsecond=0)
        while day < interval.end:
            for window_index, (lo, hi) in enumerate(windows):
                start = max(interval.start, day + timedelta(minutes=lo))
                end = min(interval.end, day + timedelta(minutes=hi))
                if start >= end:
                    continue
                state = interval.state
                key = (day.date(), window_index)
                days.add(day.date())
                durations[state] = durations.get(state, 0) + (end - start).total_seconds()
                connected = (previous_piece is not None and
                             previous_piece[0] == start and previous_piece[2] == key)
                if not connected or previous_piece[1] != state:
                    occurrences[state] += 1
                    sequence.append(state)
                    if connected:
                        counts[previous_piece[1]][state] += 1
                previous_piece = (end, state, key)
            day += timedelta(days=1)
    probabilities = {
        source: {target: count / sum(targets.values()) for target, count in targets.items()}
        for source, targets in counts.items()
    }
    return IntervalStatistics(dict(occurrences), probabilities, durations, len(days), sequence)
