"""
まだ言い切れない答えが, あと何件足せば言い切れそうかを見積もるモジュール

行を足して測り直すたびに, 言い切る線は厳しくなる (theme_looks). そこで, 今の線ではな
く, もう 1 回足した後の線で見積もる. 今の線で見積もると, 言われた件数を足しても言い切
れない

値と差は今のままで, 幅だけが件数の平方根に反比例して縮むとみなす. 値の偏りに合わせて片
側だけ長くしてある幅は, 件が増えると偏りも薄まるので, 長いほうをもっと縮める. 割合の値
の幅は, 増えた件数で求め直す. 縮めた幅は, 答えを決める関数 (settled_reply) にそのまま
渡す. こうすると, 使ってよい線, しきい値, 前のモデルや並べたほかのモデルとの差のうち, ど
れが答えを止めていても, 測り直したときと同じ決まりで見積もれる

見積もれないときの理由は 2 つある. 値や差が線にとても近くて, 件数を MAX_TIMES 倍にしても
言い切れないときと, 測れない値があるなど, 件数のほかに理由があるとき. 画面で伝えることが
違うので, 分けて返す
"""

import logging
import math
from bisect import bisect_left
from collections.abc import Iterator, Mapping
from functools import lru_cache
from typing import Any, NamedTuple, Optional

from ml_quest import USABLE_NAMES
from ml_quest.measurement import (
    MAX_EFFECTIVE,
    crossing,
    leaned_point,
    rate_ends,
    t_point,
)
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError
from ml_studio.theme_candidates import (
    CURRENT_SIDE,
    PLAIN_ANSWER,
    Candidates,
    settled_reply,
    side_with,
)
from ml_studio.theme_drafts import mapping
from ml_studio.theme_looks import LOOKS_KEY, PICKED_KEY, Spread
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

# 割合の幅から逆算する, 実質の件の数の下限. まとまりが 2 つか 3 つだけだと 1 件に満たない
LEAST_EFFECTIVE = 1e-3

# 見積もった件数の, 0 でない桁の数. 値は足すと動くので, 細かい数を出しても当たらない
SHOWN_DIGITS = 2

# 差がちょうど 0 のときに, 幅を縮めきった差の代わりに置く値. 0 のままだと, 差の向きが決
# まらないことと, ほかに言い切れない理由があることを見分けられない
TINY_GAP = 1e-12


# 見積もった結果. rows は足す件数の目安 (見積もれなければ None), small は, 値や差が線に
# とても近くて, 件数を MAX_TIMES 倍にしても言い切れないか (件数のほかに理由があれば
# False)
class Needed(NamedTuple):
    rows: Optional[int]
    small: bool = False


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
        並べて比べたか, 前の問いまでに比べたモデルの数と, 行を足した回数
    """
    looks, picked = reply.get(LOOKS_KEY, 0), reply.get(PICKED_KEY)
    if picked:
        return Spread(picked, looks, True)
    models = mapping(reply.get(LINEUP_KEY)).get("models", 1)
    spread = Spread(models, looks)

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


@lru_cache(maxsize=1024)
def rate_count(rate: float, width: float) -> float:
    """
    割合の幅の広さから, 実質の件の数を逆算する関数

    まとまりのある行では, 測った件の数より少ない. 返事には件の数しか残っていないので, 幅か
    ら求める

    Parameters
    ----------
    rate: float
        割合 (0 から 1)
    width: float
        今の幅の上の端から下の端を引いた値 (広げる前のもの)

    Returns
    ----------
    count: float
        ML-Quest の rate_ends に渡すと, 同じ広さの幅になる件の数
    """

    def narrow(power: float) -> bool:
        low, high = rate_ends(rate, math.exp(power))
        return bool(high - low <= width)

    ends = math.log(LEAST_EFFECTIVE), math.log(MAX_EFFECTIVE)
    count = math.exp(crossing(narrow, *ends))

    return count


@lru_cache(maxsize=4096)
def grown_ends(rate: float, width: float, times: float) -> tuple[float, float]:
    """
    件数が増えたときの, 割合の幅を求め直す関数

    1 に近い割合の幅は, 件が少ないと上の側だけ狭く, 件が増えると左右がそろう. 平方根で縮め
    ると, 狭い側では要る件数を少なく, 広い側では多く見積もってしまう

    Parameters
    ----------
    rate: float
        割合 (0 から 1)
    width: float
        rate_count と同じ
    times: float
        件数が何倍になるか

    Returns
    ----------
    ends: tuple[float, float]
        幅の両端 (広げる前のもの). 線や問い方を替えても同じなので, 覚えておく
    """
    ends: tuple[float, float] = rate_ends(
        rate, rate_count(rate, width) * times
    )

    return ends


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
        件数が何倍になるか. math.inf なら, 幅を値と同じ所まで縮める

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
        if math.isinf(times):
            return {**entry, "low": value, "high": value}
        stretch = stretch_of(after.parts(), entry["groups"])
        if entry["form"] == RATE_FORM:
            low, high = grown_ends(value, high - low, times)
            plain = {**entry, "low": low, "high": high}
            return stretched_entry(plain, stretch)
        plain = {**entry, "low": low, "high": high}
        as_ratio = entry["form"] == ROOT_FORM and low > 0
        plain = evened_ends(plain, as_ratio, times)
        return stretched_entry(plain, stretch / math.sqrt(times))

    def gap_of(gap: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
        if not gap:
            return None
        if math.isinf(times):
            if None in (gap["value"], gap["low"], gap["high"]):
                return dict(gap)
            end = gap["value"] or TINY_GAP
            return {**gap, "low": end, "high": end}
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

    値はそのままで幅だけが縮むので, 一度言い切れれば, 件数を増やしても言い切れる. なので二
    分法で探す. ただし, 気にしない差の範囲を決めてあると, 片方を選ぶと言い切れていたもの
    が, 件数を増やすと「差が無い」になり, もう片方のしきい値を待つことがある. 一番少ない件数
    を見落とさないように, 小さい順に全て試す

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
        needed_items の rows
    """

    def settles(count: int) -> bool:
        grown = grown_reply(reply, (rows + count) / rows)
        return is_settled(settled_reply(grown, asked))

    counts = [*round_counts(rows * (MAX_TIMES - 1))]
    if asked.margin is None:
        counts = counts[bisect_left(counts, True, key=settles) :]
    needed = next(filter(settles, counts), None)

    return needed


def is_too_small(reply: Mapping[str, Any], asked: Asked) -> bool:
    """
    件数を増やしても言い切れない理由が, 違いの小ささだけかを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        grown_reply の reply. needed_count が None になったもの
    asked: Asked
        書きかけの問い方と線と範囲

    Returns
    ----------
    small: bool
        幅が無くなれば言い切れるなら True. 測れない値があるなど, 幅のほかに理由があれば
        False
    """
    small = is_settled(settled_reply(grown_reply(reply, math.inf), asked))

    return small


def judged_need(reply: Mapping[str, Any], asked: Asked, rows: int) -> Needed:
    """
    あと何件足せば言い切れそうかと, 見積もれない理由を, 1 件ごとの数を読まずに決める関数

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
    needed: Needed
        needed_items の値
    """
    count = needed_count(reply, asked, rows)
    needed = Needed(count, count is None and is_too_small(reply, asked))

    return needed


async def needed_items(
    candidates: Candidates, reply: Mapping[str, Any], asked: Asked, rows: int
) -> Needed:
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
    needed: Needed
        rows は足す件数の目安 (頭の 2 桁に丸めたもの). 足した件でも値が今と同じだとした
        ときの数なので, 足しても言い切れないことはある. 値がたまに大きく外れて, 幅の片側
        が上限まで伸びていれば, 少なめになりやすい. 今の MAX_TIMES 倍にしても言い切れな
        いか, 件数のほかに言い切れない理由があれば None で, 前のほうなら small が True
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
            return Needed(None)
    # 割合の幅は求め直すのに時間がかかるので, ほかの応答を待たせない
    needed = await run_in_threadpool(judged_need, seen, asked, rows)

    return needed
