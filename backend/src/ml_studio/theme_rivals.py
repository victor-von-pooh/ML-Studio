"""
測ったモデルを, 何も学ばなくても出せる答えと, 同じ行で比べる

線は使う人が自由に書けるので, 緩い線なら何も学べていないモデルでも届く. いつも同じ
答えを返す簡単なやり方よりはっきり良いときだけ, 「使ってよい」と答えられるように
する. 比べる相手は, 測る項目でいちばん良くなる答え方にする. 推論の段階は, 学習用の
データで一番多い種類か平均を答えるやり方だけを測る. precision と recall は, いつも
当たりを返すほうが良くなるので, ここで測って加える

しきい値をはっきり守れないやり方は, 代わりに使えないので比べる相手から外す. 外した
だけだと, でたらめに当たりを混ぜてしきい値を守るモデルが「使ってよい」になりうる. 外
したときは, モデルと同じ割合ででたらめに当たりを返すやり方も加える

新しい期間で測ったときは, 推論の段階がやり方を 3 つ (店などの系列ごとの平均値と中央値
と, 前の周期の同じ所の値) 測って返すので, その全てと比べる. いちばん手強いものとの差だ
けを見ると, 値は少し悪いのに差がはっきりしないやり方を見落とすことがある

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
from ml_studio.theme_looks import ALONE, Spread
from ml_studio.theme_period import PERIOD_METHOD
from ml_studio.theme_widths import (
    gap_view,
    stretch_of,
    stretched_gap,
    widened_entry,
    widened_gap,
)

LOGGER = logging.getLogger(__name__)

# いつも当たりを返すほうが良くなる項目と, 全ての行の正解が当たりかを読める項目と,
# 当たりと予測したかも一緒に読むための評価
POSITIVE_METRICS = ("precision", "recall")
TRUTH_METRIC = "recall"
TRUTH_METRICS = {
    "metric": {"name": TRUTH_METRIC, "better": "higher"},
    "guards": [{"name": "precision", "better": "higher", "line": 0.0}],
}

# 簡単なやり方の答えには確率が無いので, 比べられない項目
CHANCE_METRIC = "loss"

# いつも当たりを返すやり方と, モデルと同じ割合ででたらめに当たりを返すやり方の名前
ALWAYS_NAME = "常に「当たり」を返すモデル"
CHANCE_NAME = "同じ割合で、でたらめに「当たり」を返すモデル"

# どのやり方もしきい値を守れず, 比べる相手がいないことの文
NO_RIVAL = "しきい値を守れないので、比べる相手から外しました。"

# 比べた結果の, 測った結果に足す項目の名前と, その中の, 替えた相手と今のやり方の
# 差の名前
EDGE_KEY = "edge"
CURRENT_KEY = "current"

# やり方が 3 つあるときに, どの差を採るかの順 (言い切れないものほど先)
SIDE_ORDER = (None, "missed", "unsure", "reached")


# 簡単なやり方と比べた結果. side は差が良い側か悪い側か (reached, missed,
# unsure. 比べられなければ None. しきい値を守れるやり方が無ければ, どのやり方より
# も良いので reached), rival は比べた相手の測った結果 (無ければ None), reason は
# 比べられない理由, gap は side を決めた差と幅 (gap_view の値. 比べられなければ None)
class Edge(NamedTuple):
    side: Optional[str]
    rival: Optional[dict[str, Any]] = None
    reason: Optional[str] = None
    gap: Optional[dict[str, Any]] = None


def item_values(
    names: Sequence[str], actual: float, share: float
) -> dict[str, Any]:
    """
    決まった割合で当たりを返すやり方の, 1 件の分子と分母を作る関数

    Parameters
    ----------
    names: Sequence[str]
        測る項目としきい値の名前
    actual: float
        正解が当たりなら 1, 違えば 0
    share: float
        当たりを返す割合. いつも返すなら 1

    Returns
    ----------
    values: dict[str, Any]
        項目の名前から分子と分母. 確率の要る項目は測れないので None
    """
    found = {
        "precision": [share * actual, share],
        TRUTH_METRIC: [share * actual, actual],
        "accuracy": [share if actual else 1.0 - share, 1.0],
    }
    values = {name: found.get(name) for name in names}

    return values


def positive_rival(
    content: Mapping[str, Any],
    truth: Mapping[str, Any],
    name: str,
    share: float,
) -> dict[str, Any]:
    """
    決まった割合で当たりを返すやり方を, モデルと同じ行で測った結果を作る関数

    Parameters
    ----------
    content: Mapping[str, Any]
        モデルを測った結果 (1 件ごとの数を含む)
    truth: Mapping[str, Any]
        同じモデルを recall で測った結果. 分母が, 正解が当たりかになる
    name: str
        やり方の名前
    share: float
        当たりを返す割合

    Returns
    ----------
    rival: dict[str, Any]
        ml_quest.measured の値
    """
    names = [entry["name"] for entry in content["metrics"]]
    evaluation = {
        key: value
        for key, value in content["evaluation"].items()
        if key != "version"
    }
    rival: dict[str, Any] = ml_quest.measured(
        evaluation,
        {"kind": "simple", "name": name},
        [
            {
                **item,
                "values": item_values(
                    names, item["values"][TRUTH_METRIC][1], share
                ),
            }
            for item in truth["items"]
        ],
        content["unit"],
        content["measured_at"],
        content["data_version"],
    )

    return rival


def keeps_guards(rival: Mapping[str, Any], looks: int = 0) -> bool:
    """
    簡単なやり方が, しきい値を守れているかを返す関数

    Parameters
    ----------
    rival: Mapping[str, Any]
        やり方を測った結果
    looks: int = 0
        評価に行を足した回数. 足すたびに, たまたま守れていないように見えて比べる相手から
        外れることが増えるので, 幅を広げる. やり方は選んでいないので, モデルの数では広
        げない

    Returns
    ----------
    kept: bool
        はっきり守れていない線が 1 つでもあれば False. recall はやり方だけで
        決まり, 行が違っても変わらないので, 幅ではなく値で見る
    """
    metrics = [
        {**entry, "low": entry["value"], "high": entry["value"]}
        if entry["name"] == TRUTH_METRIC
        else widened_entry(entry, Spread(looks=looks).parts())
        for entry in rival["metrics"]
    ]
    kept = guard_state({**rival, "metrics": metrics})[0] is None

    return kept


async def counted_rows(
    stages: StageClient,
    bundle: str,
    evaluation: Mapping[str, Any],
    content: dict[str, Any],
    seconds: float,
    needed: set[str],
) -> dict[str, Any]:
    """
    要る項目の 1 件ごとの数が入った, モデルの結果を返す関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    bundle: str
        測ったモデルの推論パッケージの識別子
    evaluation: Mapping[str, Any]
        測るときに送った評価
    content: dict[str, Any]
        もう測ってある, 同じモデルの結果
    seconds: float
        測り終えるのを待つ秒数
    needed: set[str]
        要る項目の名前. precision と recall のどちらか

    Returns
    ----------
    found: dict[str, Any]
        要る項目が揃っていれば content. 足りなければ, precision と recall を測
        った結果

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    if needed <= {entry["name"] for entry in content["metrics"]}:
        return content
    reply = await stages.post(
        "infer",
        f"/bundles/{bundle}/measure",
        {"evaluation": {**evaluation, **TRUTH_METRICS}, "set_aside": True},
        timeout=seconds,
    )
    number = mapping(mapping(reply).get("measurement")).get("id")
    found = mapping(await stages.get("infer", f"/measurements/{number}"))

    return found


async def positive_edges(
    stages: StageClient,
    bundle: str,
    evaluation: Mapping[str, Any],
    number: str,
    seconds: float,
    dropped: bool,
    spread: Spread = ALONE,
) -> list[Edge]:
    """
    当たりのある問題のモデルを, いつも当たりを返すやり方などと比べる関数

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
    dropped: bool
        しきい値を守れないので, もう外したやり方があるか
    spread: Spread = ALONE
        差の幅を広げる元になる, モデルの数と行を足した回数

    Returns
    ----------
    edges: list[Edge]
        しきい値を守れるやり方ごとの, 比べた結果. 推論の段階に残らない結果なので, 1
        件ごとの数も入れたまま返す

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    content = mapping(await stages.get("infer", f"/measurements/{number}"))
    place = (stages, bundle, evaluation, content, seconds)
    truth = await counted_rows(*place, {TRUTH_METRIC})
    always = positive_rival(content, truth, ALWAYS_NAME, 1.0)
    rivals = [always]
    if dropped or not keeps_guards(always, spread.looks):
        # 当たりと予測した行は, precision の分母から分かる
        truth = await counted_rows(*place, {*POSITIVE_METRICS})
        called = [item["values"]["precision"][1] for item in truth["items"]]
        share = sum(called) / len(called)
        rivals.append(positive_rival(content, truth, CHANCE_NAME, share))
    main, edges = content["metrics"][0], []
    for index, rival in enumerate(rivals):
        if not keeps_guards(rival, spread.looks):
            continue
        gap = widened_gap(
            content, rival, main["name"], main["form"], spread.parts()
        )
        rival.update(id=f"{number}-simple-{index}", notes=[])
        side = str(difference_side(gap, main["better"]))
        edges.append(Edge(side, rival, gap=gap_view(gap)))

    return edges


def found_side(
    found: Mapping[str, Any], better: str
) -> tuple[Optional[str], Optional[str]]:
    """
    差を求める API の返事から, 差が良い側か悪い側かを読む関数

    Parameters
    ----------
    found: Mapping[str, Any]
        POST /measurements/answer の応答
    better: str
        測る項目の向き

    Returns
    ----------
    side: tuple[Optional[str], Optional[str]]
        reached (はっきり良い), missed (はっきり悪い), unsure のどれか (差を求
        められなければ None) と, 求められない理由
    """
    gap = mapping(found.get("gap"))
    if gap.get("value") is None:
        return None, text(found.get("gap_reason"))
    names = ("value", "low", "high", "count", "groups", "reason")
    interval = ml_quest.Interval(*(gap.get(name) for name in names))
    side = str(difference_side(interval, better))

    return side, None


async def rival_edge(
    stages: StageClient,
    number: str,
    rival: dict[str, Any],
    better: str,
    spread: Spread = ALONE,
) -> Edge:
    """
    測ったモデルと, 同じ行で測ったやり方との差が, 良い側か悪い側かを求める関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    number: str
        モデルを測った結果の番号
    rival: dict[str, Any]
        やり方を測った結果
    better: str
        測る項目の向き
    spread: Spread = ALONE
        差の幅を広げる元になる, モデルの数と行を足した回数

    Returns
    ----------
    edge: Edge
        比べた結果. gap の幅は, spread に合わせて広げてある

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    found = mapping(
        await stages.post(
            "infer",
            "/measurements/answer",
            {"measurement": number, "other": rival["id"], "set_aside": True},
        )
    )
    side, reason = found_side(found, better)
    if side is None:
        return Edge(None, rival, reason)
    gap, parts = found["gap"], spread.parts()
    if parts > 1 and side == "unsure":
        # 広げてもはっきりしないことに変わりは無いので, 1 件ごとの数は読まない
        gap = stretched_gap(gap, stretch_of(parts, gap["groups"]))
    elif parts > 1:
        first, second = [
            mapping(await stages.get("infer", f"/measurements/{name}"))
            for name in (number, rival["id"])
        ]
        main = first["metrics"][0]
        wide = widened_gap(first, second, main["name"], main["form"], parts)
        side, gap = str(difference_side(wide, better)), gap_view(wide)
    edge = Edge(side, rival, gap=gap)

    return edge


async def period_edge(
    stages: StageClient, number: str, simple: Mapping[str, Any], better: str
) -> Edge:
    """
    新しい期間で測ったモデルを, しきい値を守れる簡単なやり方の全てと比べる関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    number: str
        モデルを測った結果の番号
    simple: Mapping[str, Any]
        測る API の返事の simple (measurement があるもの). candidates は, 全ての
        やり方の番号
    better: str
        測る項目の向き

    Returns
    ----------
    edge: Edge
        差がいちばん言い切れないやり方と比べた結果. 同じなら, その中でいちばん
        手強いもの. しきい値を守れるやり方が無ければ, どのやり方よりも良い

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    chosen = simple["measurement"]
    names = dict.fromkeys([chosen["id"], *(simple.get("candidates") or [])])
    edge = Edge("reached")
    for name in names:
        found = mapping(
            await stages.post(
                "infer",
                "/measurements/answer",
                {"measurement": number, "other": name},
            )
        )
        side, reason = found_side(found, better)
        other = mapping(found.get("other")).get("measurement")
        rival = chosen if name == chosen["id"] or not other else other
        if not keeps_guards(rival):
            continue
        new = Edge(side, rival, reason)
        ahead = SIDE_ORDER.index(edge.side) - SIDE_ORDER.index(side)
        if edge.rival is None or ahead > 0:
            edge = new
        elif ahead == 0:
            edge = harder(edge, new)

    return edge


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


async def other_edges(
    stages: StageClient,
    number: str,
    others: Sequence[str],
    better: str,
    spread: Spread = ALONE,
) -> list[Edge]:
    """
    推論の段階が選ばなかった簡単なやり方のうち, しきい値を守れるものと比べる関数

    平均と中央値のように候補が 2 つあるときに, 選んだほうを外した後で使う

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    number: str
        モデルを測った結果の番号
    others: Sequence[str]
        やり方を測った結果の番号
    better: str
        測る項目の向き
    spread: Spread = ALONE
        差の幅を広げる元になる, モデルの数と行を足した回数

    Returns
    ----------
    edges: list[Edge]
        やり方ごとの, 比べた結果

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    edges = []
    for other in others:
        found = mapping(await stages.get("infer", f"/measurements/{other}"))
        if keeps_guards(found, spread.looks):
            rival = {"notes": [], **found, "id": other}
            edges.append(
                await rival_edge(stages, number, rival, better, spread)
            )

    return edges


async def hardest_edge(
    stages: StageClient,
    reply: Mapping[str, Any],
    bundle: str,
    evaluation: Mapping[str, Any],
    seconds: float,
    spread: Spread = ALONE,
) -> Edge:
    """
    しきい値を守れる簡単なやり方のうち, 一番手強いものと比べる関数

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
    spread: Spread = ALONE
        差の幅を広げる元になる, モデルの数と行を足した回数

    Returns
    ----------
    edge: Edge
        比べた結果

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    number = reply["measurement"]["id"]
    main, *guards = reply["measurement"]["metrics"]
    simple = mapping(reply.get("simple"))
    chosen = simple.get("measurement")
    if chosen is not None and evaluation["method"] == PERIOD_METHOD:
        return await period_edge(stages, number, simple, main["better"])
    edges, dropped = [], False
    if chosen is not None and keeps_guards(chosen, spread.looks):
        edges = [
            await rival_edge(stages, number, chosen, main["better"], spread)
        ]
    elif chosen is not None:
        dropped = True
        others = [
            other
            for other in simple.get("candidates", [])
            if other != chosen["id"]
        ]
        edges = await other_edges(
            stages, number, others, main["better"], spread
        )
    counted = [main, *guards] if dropped else [main]
    if any(entry["name"] in POSITIVE_METRICS for entry in counted):
        edges += await positive_edges(
            stages, bundle, evaluation, number, seconds, dropped, spread
        )
    elif chosen is None:
        return Edge(None, None, text(simple.get("reason")))
    edge = edges[0] if edges else Edge("reached")
    for other in edges[1:]:
        edge = harder(edge, other)

    return edge


async def current_gap(
    stages: StageClient, reply: Mapping[str, Any], rival: Mapping[str, Any]
) -> Optional[dict[str, Any]]:
    """
    替えた簡単なやり方と今のやり方の差を, モデルと同じ行で求める関数

    推論の段階は, 自分で選んだやり方だけを今のやり方と比べる. 使ってよい線が無い
    ときの答えは, 簡単なやり方でも今のやり方より良くなるかで変わる

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    reply: Mapping[str, Any]
        測る API の返事
    rival: Mapping[str, Any]
        替えた相手の測った結果 (1 件ごとの数が無ければ, 番号で読む)

    Returns
    ----------
    gap: Optional[dict[str, Any]]
        side (difference_side の値), better (値が今のやり方より良いか), reason
        (差を求められない理由). 差を求められなければ side と better は None. 今
        のやり方を測っていなければ, 全体が None
    """
    current = mapping(mapping(reply.get("current")).get("measurement"))
    if not current:
        return None
    unknown = {"side": None, "better": None, "reason": None}
    try:
        content, first, second = [
            one
            if "items" in one
            else mapping(
                await stages.get("infer", f"/measurements/{one['id']}")
            )
            for one in (reply["measurement"], rival, current)
        ]
        # 今のやり方は, 学習に使った行でも測ってある
        names = {item["id"] for item in content["items"]}
        first, second = [
            {
                **one,
                "items": [
                    item for item in one["items"] if item["id"] in names
                ],
            }
            for one in (first, second)
        ]
        main = content["metrics"][0]
        gap = ml_quest.difference(first, second, main["name"], main["form"])
    except (KeyError, StageError, ValueError) as error:
        LOGGER.warning("今のやり方と比べられません: %r", error)
        return unknown
    if gap.value is None:
        return {**unknown, "reason": gap.reason}
    sign = 1 if main["better"] == "higher" else -1
    found = {
        "side": str(difference_side(gap, main["better"])),
        "better": sign * gap.value > 0,
        "reason": None,
    }

    return found


async def with_edge(
    stages: StageClient,
    reply: Mapping[str, Any],
    bundle: str,
    evaluation: Mapping[str, Any],
    seconds: float,
    spread: Spread = ALONE,
) -> dict[str, Any]:
    """
    測る API の返事に, 簡単なやり方よりはっきり良いかを足す関数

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
    spread: Spread = ALONE
        差の幅を広げる元になる, モデルの数と行を足した回数

    Returns
    ----------
    added: dict[str, Any]
        edge に side と reason と gap (Edge の値) と, 比べた相手を替えたかの replaced
        を足した返事. 推論の段階が選んだやり方がしきい値を守れないか, ほかのやり
        方のほうが手強ければ, simple もその結果に替え, edge に今のやり方との差
        (current_gap の値) を足す
    """
    simple = mapping(reply.get("simple"))
    chosen = simple.get("measurement")
    try:
        edge = await hardest_edge(
            stages, reply, bundle, evaluation, seconds, spread
        )
    except (KeyError, StageError, ValueError) as error:
        # (KeyError と ValueError は, 返事の形が違うとき)
        LOGGER.warning("簡単なやり方と比べられません: %r", error)
        edge = Edge(None)
    alone = edge.side is not None and edge.rival is None
    replaced = alone or edge.rival not in (None, chosen)
    added = {
        **reply,
        EDGE_KEY: {
            "side": edge.side,
            "reason": edge.reason,
            "gap": edge.gap,
            "replaced": replaced,
        },
    }
    if replaced and edge.rival is None:
        added["simple"] = {**simple, "measurement": None, "reason": NO_RIVAL}
    elif replaced:
        rival = dict(mapping(edge.rival))
        added[EDGE_KEY][CURRENT_KEY] = await current_gap(stages, reply, rival)
        rival.pop("items", None)
        added["simple"] = {**simple, "measurement": rival, "reason": None}

    return added
