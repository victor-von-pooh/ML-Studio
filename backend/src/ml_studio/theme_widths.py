"""
比べるモデルの数と, 行を足して測り直した回数に合わせて, 値と差の幅を広げるモジュール

ML-Quest の幅は, 1 つの値か 1 つの差が外れる確率を片側 5% に抑える. モデルをたくさん
並べて一番良いものを選ぶと, どれか 1 つがたまたま良く見える確率はそれより高くなる. 外
れる確率をモデルの数で割った幅 (ボンフェローニの方法) にすると, 選んだものを「線に届い
ている」「ほかの全てよりはっきり良い」と間違える確率は 5% に収まる

選んだものとほかの 1 つずつを比べた向きは, 組み合わせの数がモデルの数より多いので, どこ
かで間違える確率が 5% を超えることがある. 1 つを選ぶ答えは, 全てと比べた結果から出す

結果を見てから評価に行を足して測り直したときも, 言い切れる機会が増えた分だけ確率を割る
(theme_looks). ここでは, 確率をいくつに割るか (parts) だけを受け取る

幅の決め方は指標の種類で違うので, 求めてある幅の片側ずつを, 確率を割った分だけ伸ばす.
当たり外れを件ごとに比べた差だけは, 伸ばすと狭すぎることがあるので求め直す
"""

import math
from collections.abc import Mapping
from functools import lru_cache
from statistics import NormalDist
from typing import Any, Optional

import ml_quest
from ml_quest.measurement import (
    beta_share,
    common_pairs,
    counted_pairs,
    crossing,
    group_sums,
    is_hit_or_miss,
    places_of,
    score_distance,
    t_point,
)
from ml_quest.verdict import SIGNIFICANCE, binomial_tails

# t 分布の点を, 正規分布から近似してよい自由度 (ML-Quest の t_point と同じ)
LARGE_FREEDOM = 30

# 割合の指標の形と, 平方根の指標の形 (ML-Quest の METRIC_FORMS)
RATE_FORM = "rate"
ROOT_FORM = "root"

# 1 から引くと桁が落ちて, 正規分布の点を求められなくなる確率
TINY_SHARE = 1e-9

# 広げる前の幅を, 測った項目に残しておくときの名前
PLAIN_KEY = "plain"


def normal_point(share: float) -> float:
    """
    正規分布で, 上側の確率が決めた値になる点を返す関数

    Parameters
    ----------
    share: float
        上側の確率 (0 より大きく 0.5 より小さい)

    Returns
    ----------
    point: float
        点
    """
    if share < TINY_SHARE:
        return -NormalDist().inv_cdf(share)

    return NormalDist().inv_cdf(1 - share)


@lru_cache(maxsize=1024)
def quantile(share: float, freedom: int) -> float:
    """
    t 分布で, 上側の確率が決めた値になる点を返す関数

    Parameters
    ----------
    share: float
        上側の確率 (0 より大きく 0.5 より小さい)
    freedom: int
        自由度 (1 以上)

    Returns
    ----------
    point: float
        点
    """
    if freedom >= LARGE_FREEDOM:
        normal = normal_point(share)
        return normal + (normal**3 + normal) / (4 * freedom)
    place = crossing(
        lambda x: beta_share(x, freedom / 2, 0.5) > 2 * share, 0.0, 1.0
    )
    point = math.sqrt(freedom * (1 - place) / place)

    return point


@lru_cache(maxsize=1024)
def stretch_of(parts: int, groups: int) -> float:
    """
    幅の片側を何倍に伸ばすかを返す関数

    平均や差の幅は t 分布の点の比で, 件の少ない割合の幅は確率の対数の比で伸びる. 大きい
    ほうにすれば, どちらの幅でも足りる

    Parameters
    ----------
    parts: int
        外れる確率をいくつに割るか (1 以上)
    groups: int
        数えたまとまりの数

    Returns
    ----------
    stretch: float
        倍率. 割らなければ (parts が 1 なら) 1
    """
    if parts < 2:
        return 1.0
    share, freedom = SIGNIFICANCE / parts, max(groups - 1, 1)
    tail = math.log(share) / math.log(SIGNIFICANCE)
    ratio = quantile(share, freedom) / float(t_point(freedom))
    stretch = max(tail, ratio)

    return stretch


def widened_entry(entry: Mapping[str, Any], parts: int) -> dict[str, Any]:
    """
    測った値の幅を, 外れる確率を割った分だけ広げる関数

    Parameters
    ----------
    entry: Mapping[str, Any]
        測った結果の項目 (form, value, low, high, groups)
    parts: int
        stretch_of と同じ

    Returns
    ----------
    widened: dict[str, Any]
        low と high を広げ, 元の両端を plain に残した項目. 幅が無いか, 確率を割
        らなければ元のまま
    """
    value, low, high = entry["value"], entry["low"], entry["high"]
    if parts < 2 or None in (value, low, high):
        return dict(entry)
    widened = stretched_entry(entry, stretch_of(parts, entry["groups"]))
    widened[PLAIN_KEY] = [low, high]

    return widened


def stretched_entry(
    entry: Mapping[str, Any], stretch: float
) -> dict[str, Any]:
    """
    測った値の幅の片側ずつを, 決めた倍率で伸び縮みさせる関数

    Parameters
    ----------
    entry: Mapping[str, Any]
        測った結果の項目 (value と low と high があるもの)
    stretch: float
        倍率 (0 より大きい)

    Returns
    ----------
    changed: dict[str, Any]
        low と high を替えた項目. 割合は 0 から 1 に収める
    """
    value, low, high = entry["value"], entry["low"], entry["high"]
    # 平方根の指標の幅は比で取ってあるので, 比のまま伸ばす
    if entry["form"] == ROOT_FORM and min(value, low, high) > 0:
        ends = [value * (end / value) ** stretch for end in (low, high)]
    else:
        ends = [value + (end - value) * stretch for end in (low, high)]
    if entry["form"] == RATE_FORM:
        ends = [min(max(end, 0.0), 1.0) for end in ends]
    changed = {**entry, "low": ends[0], "high": ends[1]}

    return changed


def stretched_gap(gap: Mapping[str, Any], stretch: float) -> dict[str, Any]:
    """
    差の幅の片側ずつを, 決めた倍率で伸び縮みさせる関数

    Parameters
    ----------
    gap: Mapping[str, Any]
        差 (gap_view の値)
    stretch: float
        倍率 (0 より大きい)

    Returns
    ----------
    changed: dict[str, Any]
        low と high を替えた差. 幅が無ければ元のまま
    """
    value, low, high = gap["value"], gap["low"], gap["high"]
    if None in (value, low, high):
        return dict(gap)
    ends = [value + (end - value) * stretch for end in (low, high)]
    changed = {**gap, "low": ends[0], "high": ends[1]}

    return changed


def score_width(more: int, less: int, count: int, share: float) -> list[float]:
    """
    当たり外れを件ごとに比べた差の幅を, 決めた確率で求める関数

    ML-Quest の score_ends と同じ求め方で, 片側の確率だけを変える

    Parameters
    ----------
    more: int
        1 つ目だけが当たった件の数
    less: int
        2 つ目だけが当たった件の数
    count: int
        件の数
    share: float
        片側の確率

    Returns
    ----------
    ends: list[float]
        幅の両端
    """
    gap, point = (more - less) / count, normal_point(share)
    ends = [
        crossing(
            lambda x: score_distance(x, more, less, count) < point, -1.0, gap
        ),
        crossing(
            lambda x: score_distance(x, more, less, count) < -point, gap, 1.0
        ),
    ]

    return ends


def widened_gap(
    first: dict[str, Any],
    second: dict[str, Any],
    metric: str,
    form: str,
    parts: int,
) -> ml_quest.Interval:
    """
    同じ評価で測った 2 つの結果の差と, 外れる確率を割った分だけ広げた幅を求める関数

    Parameters
    ----------
    first: dict[str, Any]
        測った結果 (1 件ごとの数の items が入ったもの)
    second: dict[str, Any]
        比べる測った結果
    metric: str
        指標の名前
    form: str
        指標の種類
    parts: int
        stretch_of と同じ

    Returns
    ----------
    interval: ml_quest.Interval
        差 (1 つ目 - 2 つ目) と幅

    Raises
    ----------
    ValueError
        2 つの結果の評価かデータが違う場合
    """
    gap = ml_quest.difference(first, second, metric, form)
    if parts < 2 or gap.value is None or gap.low is None or gap.high is None:
        return gap
    stretch = stretch_of(parts, gap.groups)
    ends = [
        gap.value + (end - gap.value) * stretch for end in (gap.low, gap.high)
    ]
    left, right, _ = common_pairs(first, second, metric)
    uneven = any(left[key][1] != right[key][1] for key in left)
    binary = all(
        is_hit_or_miss(counted_pairs(pairs)) for pairs in (left, right)
    )
    if form != ROOT_FORM and binary and not uneven:
        ends = hit_ends(left, right, ends, SIGNIFICANCE / parts)
    if form == RATE_FORM or binary:
        ends = [min(max(end, -1.0), 1.0) for end in ends]
    interval = ml_quest.Interval(
        gap.value, ends[0], ends[1], gap.count, gap.groups, gap.reason
    )

    return interval


def hit_ends(
    left: dict[str, tuple[Any, ...]],
    right: dict[str, tuple[Any, ...]],
    ends: list[float],
    share: float,
) -> list[float]:
    """
    当たり外れを件ごとに比べた差の幅を, 食い違った件の数から決める関数

    Parameters
    ----------
    left: dict[str, tuple[Any, ...]]
        1 つ目の結果の, 件ごとの分子と分母とまとまり
    right: dict[str, tuple[Any, ...]]
        2 つ目の結果の同じもの (同じ識別子)
    ends: list[float]
        伸ばした幅の両端
    share: float
        片側の確率

    Returns
    ----------
    found: list[float]
        幅の両端. 符号検定で向きを言い切れなければ 0 を含む
    """
    gaps = {key: left[key][0] - right[key][0] for key in left}
    sums = group_sums(gaps, places_of(left, right))
    more, less = (sum(gap > 0 for gap in sums), sum(gap < 0 for gap in sums))
    if len(sums) == len(gaps):
        ends = score_width(more, less, len(sums), share)
    upper, lower = binomial_tails(more, more + less, 0.5)
    low = min(ends[0], 0.0) if upper >= share else ends[0]
    high = max(ends[1], 0.0) if lower >= share else ends[1]

    return [low, high]


def gap_view(interval: Optional[ml_quest.Interval]) -> dict[str, Any]:
    """
    差を, 測る API の返事の gap と同じ項目にする関数

    Parameters
    ----------
    interval: Optional[ml_quest.Interval]
        差と幅. 比べられなければ None

    Returns
    ----------
    view: dict[str, Any]
        value, low, high, count, groups, reason
    """
    if interval is None:
        interval = ml_quest.Interval(None, None, None, 0, 0)
    view = {
        "value": interval.value,
        "low": interval.low,
        "high": interval.high,
        "count": interval.count,
        "groups": interval.groups,
        "reason": interval.reason,
    }

    return view
