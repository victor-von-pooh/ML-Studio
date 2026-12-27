"""
損得で行動を決める問題で, 前のモデルから得がどれだけ変わったかを求めるモジュール

precision だけで比べると, 行動する行を減らして precision を上げただけのモデルも良く見
える. 得は減っていることがあるので, 項目の差と一緒に見せる

推論の段階は, 損得で答えを決めて測った結果に, 使った損得と 1 件ごとの数を残す. 行ごとの
得はそこから決まるので, 測り直さずに求める. precision を測っていなければ, 行動した行が分
からないので, 測ってから求める
"""

import logging
from collections.abc import Mapping
from typing import Any, Optional

import ml_quest
from ml_quest.conclusion import difference_side

from ml_studio.stages import StageClient, StageError, number, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_period import period_of
from ml_studio.theme_rivals import counted_rows

LOGGER = logging.getLogger(__name__)

# 得を測る項目として渡す評価と, その名前. 1 行ごとの得の平均を求める
GAIN = "gain"
GAIN_BETTER, GAIN_FORM = "higher", "ratio"
GAIN_EVALUATION = {
    "metric": {"name": GAIN, "better": GAIN_BETTER, "form": GAIN_FORM},
    "guards": [],
}

# 1 件ごとの数から, 行動した行と, そのうちの当たりが分かる項目
ACTED_METRIC = "precision"

# 測った結果に足す項目の名前
GAIN_KEY = "gain"


def row_amounts(decision: Mapping[str, Any]) -> Optional[tuple[float, float]]:
    """
    当たりの行に行動したときと, 外れの行に行動したときの得を返す関数

    Parameters
    ----------
    decision: Mapping[str, Any]
        測った結果に残っている損得 (ML-Provide の decision_rule の値)

    Returns
    ----------
    amounts: Optional[tuple[float, float]]
        当たりと外れの得. 行動しない行の得は 0. 損得が列の名前で行ごとに違うか,
        損得で決める型でなければ None
    """
    amounts = None
    if decision.get("type") == "select":
        value, cost, effect = [
            number(decision.get(key)) for key in ("value", "cost", "effect")
        ]
        if value is not None and cost is not None and effect is not None:
            amounts = (value * effect - cost, -cost)
    elif decision.get("type") == "triage":
        miss, alarm = [
            number(decision.get(key))
            for key in ("miss_cost", "false_alarm_cost")
        ]
        if miss is not None and alarm is not None:
            amounts = (miss, -alarm)

    return amounts


def decision_of(content: Mapping[str, Any]) -> dict[str, Any]:
    """
    測った結果に残っている, 答えを決めた損得を返す関数

    Parameters
    ----------
    content: Mapping[str, Any]
        測った結果

    Returns
    ----------
    decision: dict[str, Any]
        損得. 損得で決めていなければ空
    """
    reading = mapping(mapping(content.get("subject")).get("reading"))
    decision = mapping(reading.get("decision"))

    return decision


def gain_result(
    content: Mapping[str, Any], amounts: tuple[float, float]
) -> dict[str, Any]:
    """
    1 件ごとの数から, 1 行ごとの得を測った結果を作る関数

    Parameters
    ----------
    content: Mapping[str, Any]
        precision を測った結果 (1 件ごとの数を含む)
    amounts: tuple[float, float]
        row_amounts の値

    Returns
    ----------
    result: dict[str, Any]
        ml_quest.measured の値. 測れなかった行の得は None
    """
    hit_gain, miss_gain = amounts
    evaluation = {
        key: value
        for key, value in content["evaluation"].items()
        if key != "version"
    }
    items = []
    for item in content["items"]:
        pair, gain = item["values"][ACTED_METRIC], None
        if pair is not None:
            hits, acted = pair
            gain = [hits * hit_gain + (acted - hits) * miss_gain, 1.0]
        items.append({**item, "values": {GAIN: gain}})
    result: dict[str, Any] = ml_quest.measured(
        {**evaluation, **GAIN_EVALUATION},
        content["subject"],
        items,
        content["unit"],
        content["measured_at"],
        content["data_version"],
    )

    return result


async def gain_change(
    stages: StageClient,
    reply: Mapping[str, Any],
    bundles: tuple[str, str],
    evaluation: Mapping[str, Any],
    seconds: float,
) -> Optional[dict[str, Any]]:
    """
    前のモデルから, 1 行あたりの得がどれだけ変わったかを求める関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    reply: Mapping[str, Any]
        測る API の返事
    bundles: tuple[str, str]
        新しいモデルと前のモデルの推論パッケージの識別子
    evaluation: Mapping[str, Any]
        測るときに送った評価
    seconds: float
        測り終えるのを待つ秒数

    Returns
    ----------
    change: Optional[dict[str, Any]]
        value, low, high, reason (新しいモデル - 前のモデル), side (ML-Quest の
        difference_side の値), values (2 つのモデルの 1 行あたりの得), money (損
        得の単位. 無ければ None). 2 つを同じ損得で決めていないか, 損得が列の名前
        か, どちらも行動しなければ None

    Raises
    ----------
    StageError
        推論の段階が答えない場合
    """
    pair = [reply["measurement"], mapping(reply.get("other"))["measurement"]]
    decisions = [decision_of(content) for content in pair]
    amounts = row_amounts(decisions[0])
    if amounts is None or decisions[0] != decisions[1]:
        return None
    results = []
    for content, bundle in zip(pair, bundles, strict=True):
        found = mapping(
            await stages.get("infer", f"/measurements/{content['id']}")
        )
        counted = await counted_rows(
            stages, bundle, evaluation, found, seconds, {ACTED_METRIC}
        )
        results.append(gain_result(counted, amounts))
    gains = [item["values"][GAIN] for one in results for item in one["items"]]
    # どの行にも行動しなければ, 比べる得が無い
    if not any(gain and gain[0] for gain in gains):
        return None
    gap = ml_quest.difference(*results, GAIN, GAIN_FORM)
    if gap.value is None:
        return None
    change = {
        "value": gap.value,
        "low": gap.low,
        "high": gap.high,
        "reason": gap.reason,
        "side": str(difference_side(gap, GAIN_BETTER)),
        "values": [one["metrics"][0]["value"] for one in results],
        "money": text(decisions[0].get("unit")),
    }

    return change


async def with_gain(
    stages: StageClient,
    reply: dict[str, Any],
    bundles: tuple[str, Optional[str]],
    evaluation: Mapping[str, Any],
    seconds: float,
) -> dict[str, Any]:
    """
    測る API の返事に, 前のモデルからの得の差を足す関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    reply: dict[str, Any]
        測る API の返事
    bundles: tuple[str, Optional[str]]
        新しいモデルと前のモデルの推論パッケージの識別子 (前のモデルが無ければ
        None)
    evaluation: Mapping[str, Any]
        測るときに送った評価
    seconds: float
        測り終えるのを待つ秒数

    Returns
    ----------
    added: dict[str, Any]
        gain に gain_change の値を足した返事. 前のモデルと比べていないか, 期間で測
        ったか, 得を求められなければそのまま
    """
    new, other = bundles
    gap = mapping(reply.get("gap")).get("value")
    if other is None or gap is None or period_of(reply) is not None:
        return reply
    change = None
    try:
        change = await gain_change(
            stages, reply, (new, other), evaluation, seconds
        )
    except (KeyError, StageError, TypeError, ValueError) as error:
        # (KeyError と TypeError と ValueError は, 返事の形が違うとき)
        LOGGER.warning("得の差を求められません: %r", error)
    added = reply if change is None else {**reply, GAIN_KEY: change}

    return added


def loses_gain(reply: Mapping[str, Any]) -> bool:
    """
    前のモデルより, 得が減ったかを返す関数

    減ったと言い切れなくても, 増えたとは見えないなら, 新しいモデルが良いとは言わない.
    当たりの行の得は大きくて少ないので, 差の幅は広くなりやすい

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    loses: bool
        差の値が減った側なら True. 得を求めていなければ False
    """
    loses = bool(mapping(reply.get(GAIN_KEY)).get("value", 0.0) < 0)

    return loses
