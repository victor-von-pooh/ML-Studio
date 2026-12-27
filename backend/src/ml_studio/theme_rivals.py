"""
測ったモデルを, 何も学ばなくても出せる答えと, 同じ行で比べる

線は使う人が自由に書けるので, 緩い線なら何も学べていないモデルでも届く. いつも同じ
答えを返す簡単なやり方よりはっきり良いときだけ, 「使ってよい」と答えられるように
する. 比べる相手は, 測る項目でいちばん良くなる答え方にする. 推論の段階は, 学習用の
データで一番多い種類か平均を答えるやり方だけを測る. precision と recall は, いつも
当たりを返すほうが良くなるので, ここで測って加える

差は, 推論の段階が残した 1 件ごとの数から求める. 線を直しても変わらないので, 測った
ときに 1 回だけ求めて, 測った結果と一緒に覚えておく
"""

import logging
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple, Optional

import ml_quest
from ml_quest.conclusion import difference_side, guard_state

from ml_studio.stages import StageClient, StageError, text
from ml_studio.theme_drafts import mapping

LOGGER = logging.getLogger(__name__)

# いつも当たりを返すほうが良くなる項目と, 全ての行の正解が当たりかを読める項目
POSITIVE_METRICS = ("precision", "recall")
TRUTH_METRIC = "recall"

# 簡単なやり方の答えには確率が無いので, 比べられない項目
CHANCE_METRIC = "loss"

# いつも当たりを返すやり方の名前
ALWAYS_NAME = "常に「当たり」を返すモデル"

# 比べた結果の, 測った結果に足す項目の名前
EDGE_KEY = "edge"


# 簡単なやり方と比べた結果. side は差が良い側か悪い側か (reached, missed,
# unsure. 比べられなければ None), rival は比べた相手の測った結果 (無ければ None),
# reason は比べられない理由
class Edge(NamedTuple):
    side: Optional[str]
    rival: Optional[dict[str, Any]] = None
    reason: Optional[str] = None


def item_values(names: Sequence[str], actual: float) -> dict[str, Any]:
    """
    いつも当たりを返すやり方の, 1 件の分子と分母を作る関数

    Parameters
    ----------
    names: Sequence[str]
        測る項目と守る線の名前
    actual: float
        正解が当たりなら 1, 違えば 0

    Returns
    ----------
    values: dict[str, Any]
        項目の名前から分子と分母. 確率の要る項目は測れないので None
    """
    values = {
        name: [actual, actual if name == TRUTH_METRIC else 1.0]
        if name != CHANCE_METRIC
        else None
        for name in names
    }

    return values


def always_positive(
    content: Mapping[str, Any], truth: Mapping[str, Any]
) -> dict[str, Any]:
    """
    いつも当たりを返すやり方を, モデルと同じ行で測った結果を作る関数

    Parameters
    ----------
    content: Mapping[str, Any]
        モデルを測った結果 (1 件ごとの数を含む)
    truth: Mapping[str, Any]
        同じモデルを recall で測った結果. 分母が, 正解が当たりかになる

    Returns
    ----------
    always: dict[str, Any]
        ml_quest.measured の値
    """
    names = [entry["name"] for entry in content["metrics"]]
    evaluation = {
        key: value
        for key, value in content["evaluation"].items()
        if key != "version"
    }
    always: dict[str, Any] = ml_quest.measured(
        evaluation,
        {"kind": "simple", "name": ALWAYS_NAME},
        [
            {
                **item,
                "values": item_values(names, item["values"][TRUTH_METRIC][1]),
            }
            for item in truth["items"]
        ],
        content["unit"],
        content["measured_at"],
        content["data_version"],
    )

    return always


async def positive_edge(
    stages: StageClient,
    bundle: str,
    evaluation: Mapping[str, Any],
    number: str,
    seconds: float,
) -> Optional[Edge]:
    """
    precision か recall で測ったモデルを, いつも当たりを返すやり方と比べる関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    bundle: str
        測ったモデルの推論パッケージの識別子
    evaluation: Mapping[str, Any]
        測るときに送った評価
    number: str
        測った結果の番号
    seconds: float
        測り終えるのを待つ秒数

    Returns
    ----------
    edge: Optional[Edge]
        比べた結果. そのやり方が守る線を守れなければ, 比べる相手にならないので
        None

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    content = mapping(await stages.get("infer", f"/measurements/{number}"))
    names = [entry["name"] for entry in content["metrics"]]
    truth = content
    if TRUTH_METRIC not in names:
        # 正解が当たりかは, 当たりと予測した行の外では precision から分からない
        metric = {**evaluation["metric"], "name": TRUTH_METRIC}
        found = await stages.post(
            "infer",
            f"/bundles/{bundle}/measure",
            {
                "evaluation": {**evaluation, "metric": metric, "guards": []},
                "set_aside": True,
            },
            timeout=seconds,
        )
        other = mapping(mapping(found).get("measurement")).get("id")
        truth = mapping(await stages.get("infer", f"/measurements/{other}"))
    always = always_positive(content, truth)
    broken, _ = guard_state(always)
    if broken is not None:
        return None
    main = content["metrics"][0]
    gap = ml_quest.difference(content, always, main["name"], main["form"])
    always.pop("items")
    always.update(id=f"{number}-always", notes=[])
    edge = Edge(difference_side(gap, main["better"]), always)

    return edge


async def gap_side(
    stages: StageClient, number: str, other: str, better: str
) -> tuple[Optional[str], Optional[str]]:
    """
    測ったモデルと, 同じ行で測ったやり方との差が, 良い側か悪い側かを求める関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    number: str
        モデルを測った結果の番号
    other: str
        やり方を測った結果の番号
    better: str
        測る項目の向き

    Returns
    ----------
    side: tuple[Optional[str], Optional[str]]
        reached (はっきり良い), missed (はっきり悪い), unsure のどれか (差を求
        められなければ None) と, 求められない理由

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    found = mapping(
        await stages.post(
            "infer",
            "/measurements/answer",
            {"measurement": number, "other": other, "set_aside": True},
        )
    )
    gap = mapping(found.get("gap"))
    if gap.get("value") is None:
        return None, text(found.get("gap_reason"))
    names = ("value", "low", "high", "count", "groups", "reason")
    interval = ml_quest.Interval(*(gap.get(name) for name in names))
    side = str(difference_side(interval, better))

    return side, None


def harder(first: Edge, second: Edge) -> Edge:
    """
    比べた結果のうち, 相手の値が良いほうを返す関数

    Parameters
    ----------
    first: Edge
        比べた結果
    second: Edge
        別のやり方と比べた結果

    Returns
    ----------
    edge: Edge
        相手の値が良いほう. 片方の相手にしか値が無ければ, そちら
    """
    if second.rival is None:
        return first
    one = first.rival["metrics"][0] if first.rival else {"value": None}
    other = second.rival["metrics"][0]
    if one["value"] is None:
        return second
    sign = 1 if other["better"] == "higher" else -1
    ahead = sign * one["value"] >= sign * other["value"]

    return first if ahead else second


async def with_edge(
    stages: StageClient,
    reply: Mapping[str, Any],
    bundle: str,
    evaluation: Mapping[str, Any],
    seconds: float,
) -> dict[str, Any]:
    """
    測る API の返事に, 簡単なやり方と今のやり方より良いかを足す関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    reply: Mapping[str, Any]
        測る API の返事
    bundle: str
        測ったモデルの推論パッケージの識別子
    evaluation: Mapping[str, Any]
        測るときに送った評価
    seconds: float
        測り終えるのを待つ秒数

    Returns
    ----------
    added: dict[str, Any]
        edge に side と reason (Edge の値) と, behind (今のやり方のほうがはっ
        きり良いか) を足した返事. いつも当たりを返すやり方のほうが手強ければ,
        simple もその結果に替える
    """
    number = reply["measurement"]["id"]
    main = reply["measurement"]["metrics"][0]
    simple = mapping(reply.get("simple"))
    rival = simple.get("measurement")
    edge, behind = Edge(None, None, text(simple.get("reason"))), False
    try:
        if rival is not None:
            side, reason = await gap_side(
                stages, number, rival["id"], main["better"]
            )
            edge = Edge(side, rival, reason)
        if main["name"] in POSITIVE_METRICS:
            found = await positive_edge(
                stages, bundle, evaluation, number, seconds
            )
            edge = edge if found is None else harder(edge, found)
        current = mapping(reply.get("current")).get("measurement")
        if current is not None:
            side, _ = await gap_side(
                stages, number, current["id"], main["better"]
            )
            behind = side == "missed"
    except (KeyError, StageError, ValueError) as error:
        # (KeyError と ValueError は, 返事の形が違うとき)
        LOGGER.warning("簡単なやり方と比べられません: %r", error)
        edge = Edge(None)
    added = {
        **reply,
        EDGE_KEY: {
            "side": edge.side,
            "reason": edge.reason,
            "behind": behind,
        },
    }
    if edge.rival is not None and edge.rival is not rival:
        added["simple"] = {**simple, "measurement": edge.rival, "reason": None}

    return added
