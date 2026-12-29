"""
まだ言い切れない答えが, あと何件足せば言い切れそうかを見積もるモジュール

行を足して測り直すたびに, 言い切る線は厳しくなる (theme_looks). そこで, 今の線ではな
く, もう 1 回足した後の線で見積もる. 今の線で見積もると, 言われた件数を足しても言い切
れない

値と差は今のままで, 幅だけが件数の平方根に反比例して縮むとみなす. 値の偏りに合わせて片
側だけ長くしてある幅は, 件が増えると偏りも薄まるので, 長いほうをもっと縮める. 縮めた幅
は, 答えを決める関数 (settled_reply) にそのまま渡す. こうすると, 使ってよい線, 守る線, 前のモデ
ルや並べたほかのモデルとの差のうち, どれが答えを止めていても, 測り直したときと同じ決ま
りで見積もれる
"""

import logging
import math
from collections.abc import Iterator, Mapping
from functools import lru_cache
from typing import Any, Optional

from ml_quest import USABLE_NAMES
from ml_quest.measurement import crossing, leaned_point, t_point

from ml_studio.stages import StageError
from ml_studio.theme_candidates import (
    CURRENT_SIDE,
    PLAIN_ANSWER,
    Candidates,
    settled_reply,
    side_with,
)
from ml_studio.theme_drafts import mapping
from ml_studio.theme_looks import LOOKS_KEY, Spread
from ml_studio.theme_rejudge import CURRENT_GAP
from ml_studio.theme_reports import LINEUP_KEY
from ml_studio.theme_results import Asked
from ml_studio.theme_rivals import EDGE_KEY
from ml_studio.theme_widths import (
    PLAIN_KEY,
    RATE_FORM,
    ROOT_FORM,
    stretch_of,
    stretched_entry,
    stretched_gap,
)

LOGGER = logging.getLogger(__name__)

# 並べたモデルの行にある差 (前のモデルとの差と, 選んだモデルとの差)
ROW_GAPS = ("previous", "against")

# 今の件数の何倍になるまで探すか. これより多く要るのは, 気にならないほど小さい違いのとき
MAX_TIMES = 100

# 見積もった件数の, 0 でない桁の数. 値は足すと動くので, 細かい数を出しても当たらない
SHOWN_DIGITS = 2


def round_counts(most: int) -> Iterator[int]:
    """
    頭の 2 桁だけが 0 でない件数を, 小さい順に返す関数

    Parameters
    ----------
    most: int
        返す件数の上限

    Yields
    ----------
    count: int
        1, 2, ..., 99, 100, 110, ..., 990, 1000, 1100, ... の値
    """
    count, step = 1, 1
    while count <= most:
        yield count
        count += step
        if count >= step * 10**SHOWN_DIGITS:
            step *= 10


def spread_of(reply: Mapping[str, Any]) -> Spread:
    """
    返事の幅を広げてある元の数を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        settled_reply を通した返事

    Returns
    ----------
    spread: Spread
        並べて比べたモデルの数と, 行を足した回数
    """
    models = mapping(reply.get(LINEUP_KEY)).get("models", 1)
    spread = Spread(models, reply.get(LOOKS_KEY, 0))

    return spread


@lru_cache(maxsize=1024)
def lean_of(ratio: float, freedom: int) -> float:
    """
    幅の長いほうが短いほうの何倍かから, 値の偏りを逆算する関数

    Parameters
    ----------
    ratio: float
        長いほうを短いほうで割った値 (1 以上)
    freedom: int
        自由度 (1 以上)

    Returns
    ----------
    lean: float
        ML-Quest の leaned_point に渡す偏り. 伸ばせる上限まで伸ばしてあれば, 上限にな
        る一番小さい偏り (本当の偏りは, もっと大きいかもしれない)
    """
    point = float(t_point(freedom))
    # 計算の誤差で, 上限に届かないとみなさないように, ごくわずかに短くする
    longest = min(ratio * point, -leaned_point(-point, 1.0)) * (1 - 1e-9)
    lean = float(
        crossing(lambda x: -leaned_point(-point, x) >= longest, 0.0, 1.0)
    )

    return lean


def evened_ends(
    entry: Mapping[str, Any], as_ratio: bool, times: float
) -> dict[str, Any]:
    """
    件が増えて値の偏りが薄まる分だけ, 幅の長いほうを短くする関数

    平均の幅の短いほうは, t 分布から求めた長さで, 件数の平方根に反比例して縮む. 長いほ
    うは, 値の偏りに合わせて伸ばした長さで, 伸ばした分はもっと速く縮む. 両方を平方根で
    縮めると, 件数を多く見積もりすぎる

    Parameters
    ----------
    entry: Mapping[str, Any]
        測った項目か差 (value, low, high, groups があるもの)
    as_ratio: bool
        幅を比で取ってあるか
    times: float
        件数が何倍になるか

    Returns
    ----------
    evened: dict[str, Any]
        長いほうの端を替えた項目. 平方根で縮む分は, まだ縮めていない
    """
    value, names = entry["value"], ("low", "high")
    lengths = {
        name: abs(
            math.log(entry[name] / value) if as_ratio else entry[name] - value
        )
        for name in names
    }
    shorter, longer = sorted(names, key=lengths.__getitem__)
    if not 0 < lengths[shorter] < lengths[longer]:
        return dict(entry)
    freedom = entry["groups"] - 1
    lean = lean_of(lengths[longer] / lengths[shorter], freedom)
    point = float(t_point(freedom))
    share = leaned_point(-point, lean / math.sqrt(times)) / leaned_point(
        -point, lean
    )
    end = (
        value * (entry[longer] / value) ** share
        if as_ratio
        else value + (entry[longer] - value) * share
    )

    return {**entry, longer: end}


def grown_reply(reply: Mapping[str, Any], times: float) -> dict[str, Any]:
    """
    もう 1 回行を足して, 件数が増えたときの返事を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        settled_reply を通した返事. 今のやり方と比べたものは, CURRENT_GAP があること
    times: float
        件数が何倍になるか

    Returns
    ----------
    grown: dict[str, Any]
        値と差はそのままで, 幅だけを, もう 1 回足した後の線と増えた件数に合わせた返事.
        answer は, 幅で言い切れることだけが残るように, 決め直す前の答えに戻す
    """
    now = spread_of(reply)
    after = now._replace(looks=now.looks + 1)
    form = reply["measurement"]["metrics"][0]["form"]

    def entry_of(entry: Mapping[str, Any]) -> dict[str, Any]:
        value, ends = entry["value"], entry.get(PLAIN_KEY)
        low, high = ends or (entry["low"], entry["high"])
        if None in (value, low, high):
            return dict(entry)
        if entry["form"] == RATE_FORM:
            # 割合の幅は, 件が少ないと片側だけ狭い. 件が増えると左右がそろうので, 狭い
            # 側をそのまま縮めると, 件数を少なく見積もってしまう
            half = (high - low) / 2
            low, high = min(low, value - half), max(high, value + half)
        plain = {**entry, "low": low, "high": high}
        if entry["form"] != RATE_FORM:
            as_ratio = entry["form"] == ROOT_FORM and low > 0
            plain = evened_ends(plain, as_ratio, times)
        stretch = stretch_of(after.parts(), entry["groups"])
        return stretched_entry(plain, stretch / math.sqrt(times))

    def gap_of(gap: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
        if not gap:
            return None
        stretch = stretch_of(after.parts(), gap["groups"])
        stretch /= stretch_of(now.parts(), gap["groups"]) * math.sqrt(times)
        if form != RATE_FORM and None not in (gap["low"], gap["high"]):
            gap = evened_ends(gap, False, times)
        return stretched_gap(gap, stretch)

    def model_of(model: Mapping[str, Any]) -> dict[str, Any]:
        return {**model, "metrics": list(map(entry_of, model["metrics"]))}

    measurement = model_of(reply["measurement"])
    better = measurement["metrics"][0]["better"]
    current, edge = gap_of(reply.get(CURRENT_GAP)), reply.get(EDGE_KEY)
    grown = {
        **reply,
        "answer": reply.get(PLAIN_ANSWER),
        "measurement": measurement,
        CURRENT_GAP: current,
        CURRENT_SIDE: side_with(current, better, None) if current else None,
        LOOKS_KEY: after.looks,
    }
    if mapping(reply.get(PLAIN_ANSWER)).get("kind") == "usable":
        # 幅で決まる前の答えを「使ってよい」にして, 決め直すときに下げさせる
        grown["answer"] = {
            **reply[PLAIN_ANSWER],
            "level": "good",
            "label": USABLE_NAMES["good"],
            "reasons": [],
            "missing": [],
        }
    if mapping(reply.get("gap")).get("value") is not None:
        grown["gap"] = gap_of(reply["gap"])
    other = mapping(reply.get("other"))
    if other.get("measurement"):
        rival = model_of(other["measurement"])
        grown["other"] = {**other, "measurement": rival}
    if edge and edge.get("gap"):
        gap = gap_of(edge["gap"])
        side = side_with(gap, better, None)
        grown[EDGE_KEY] = {**edge, "gap": gap, "side": side}
    lineup = mapping(reply.get(LINEUP_KEY))
    if lineup:
        rows = [
            {**row, **{key: gap_of(row[key]) for key in ROW_GAPS}}
            for row in lineup["rows"]
        ]
        grown[LINEUP_KEY] = {**lineup, "looks": after.looks, "rows": rows}

    return grown


def is_settled(reply: Mapping[str, Any]) -> bool:
    """
    答えを言い切れているかを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        settled_reply を通した返事

    Returns
    ----------
    settled: bool
        「まだ分からない」と, 答えが無いときは False
    """
    answer = mapping(reply.get("answer"))
    settled = (answer.get("level") or answer.get("answer")) not in (
        None,
        "unknown",
    )

    return settled


def needed_count(
    reply: Mapping[str, Any], asked: Asked, rows: int
) -> Optional[int]:
    """
    あと何件足せば言い切れそうかを, 1 件ごとの数を読まずに見積もる関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        grown_reply の reply
    asked: Asked
        書きかけの問い方と線と範囲
    rows: int
        今の評価で測った件の数 (1 以上)

    Returns
    ----------
    needed: Optional[int]
        needed_items の値
    """
    for count in round_counts(rows * (MAX_TIMES - 1)):
        grown = grown_reply(reply, (rows + count) / rows)
        if is_settled(settled_reply(grown, asked)):
            return count

    return None


async def needed_items(
    candidates: Candidates, reply: Mapping[str, Any], asked: Asked, rows: int
) -> Optional[int]:
    """
    まだ言い切れない答えが, あと何件足せば言い切れそうかを返す関数

    Parameters
    ----------
    candidates: Candidates
        差の幅を求めるもの
    reply: Mapping[str, Any]
        settled_reply を通した返事
    asked: Asked
        書きかけの問い方と線と範囲
    rows: int
        今の評価で測った件の数 (1 以上)

    Returns
    ----------
    needed: Optional[int]
        足す件数の目安 (頭の 2 桁に丸めたもの). 足した件でも値が今と同じだとしたときの
        数なので, 足しても言い切れないことはある. 値がたまに大きく外れて, 幅の片側が上限
        まで伸びていれば, 少なめになりやすい. 今の MAX_TIMES 倍にしても言い切れないか,
        件数のほかに言い切れない理由があれば None
    """
    seen, spread = dict(reply), spread_of(reply)
    current = mapping(mapping(reply.get("current")).get("measurement"))
    if current and not seen.get(CURRENT_GAP):
        # 行を足していなければ, 今のやり方との差は返事に入っていない
        stages = candidates.problems.owner.for_request(
            candidates.problems.seconds
        )
        pair = (reply["measurement"]["id"], current["id"])
        metric = reply["measurement"]["metrics"][0]
        try:
            seen[CURRENT_GAP] = await candidates.gap(
                stages, {}, pair, metric, spread.parts()
            )
        except (KeyError, StageError, TypeError, ValueError) as error:
            LOGGER.warning("今のやり方との差を読めません: %r", error)
            return None
    needed = needed_count(seen, asked, rows)

    return needed
