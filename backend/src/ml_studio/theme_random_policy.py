"""でたらめに動く方策と比べて, 「使ってよい」と言い切れるかを決めるモジュール

使ってよい線は人が自由に書けるので, 線が低ければ, 何も学習していない方策でも届く. 線
と比べる問いでは, 学習・評価の段階が, 行動をでたらめに選ぶだけの方策も同じ環境で動かす.
学習した方策がそれよりはっきり良いときだけ, 「使ってよい」と答える
"""

from collections.abc import Mapping
from typing import Any, Optional

from ml_quest import USABLE_NAMES
from ml_quest.conclusion import (
    REACHED,
    SIMPLE_NEAR,
    SIMPLE_REACHED,
    SIMPLE_UNCHECKED,
    SIMPLE_UNSURE,
)

from ml_studio.stages import text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_reports import ALSO, HOWEVER

# でたらめに動く方策の呼び方
RANDOM_POLICY = "でたらめに動く方策"

# 線に届いても「使ってよい」と言い切れない理由と, 次にすることの文. 順に, 線が低すぎる
# とき, 線が低すぎるかもしれないとき, でたらめに動く方策のほうが良いとき, 差がはっきり
# しないとき, 動かせなかったとき
LOOSE_LINE = (
    f"{HOWEVER}でたらめに動くだけでも線に届きます。線が低すぎるので、もっと高い線に"
    "書き直してください。"
)
NEAR_LINE = (
    f"{HOWEVER}でたらめに動くだけでも線に届くかもしれません。もっと高い線に書き直し"
    "てください。"
)
BEHIND_RANDOM = (
    f"{HOWEVER}{RANDOM_POLICY}のほうが良い値です。方策を学習し直してください。"
)
EVEN_RANDOM = (
    f"{HOWEVER}{RANDOM_POLICY}よりはっきり良いとは言えません。もっと良い方策を学習し"
    "てから、もう一度動かしてください。"
)
UNTRIED_RANDOM = (
    f"{HOWEVER}{RANDOM_POLICY}を動かせなかったので、線が低すぎないかは確かめられてい"
    "ません。{}"
)

# でたらめに動く方策の幅が線をまたいだときに, 答えの限界に残す文
UNSURE_RANDOM = f"{RANDOM_POLICY}でも線に届くかは、はっきりしていません。"


def random_measured(reply: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """
    でたらめに動く方策を測った結果を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    measured: Optional[dict[str, Any]]
        測った結果. 動かしていないか, 動かせなければ None
    """
    measured = mapping(mapping(reply.get("simple")).get("measurement"))

    return measured or None


def random_doubts(reply: Mapping[str, Any]) -> list[str]:
    """
    線に届いた方策が, でたらめに動く方策よりはっきり良いと言えない理由を並べる関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        線と比べて, 届いていた結果

    Returns
    ----------
    doubts: list[str]
        理由と次にすることの文. はっきり良ければ空
    """
    simple = mapping(reply.get("simple"))
    if random_measured(reply) is None:
        return [UNTRIED_RANDOM.format(text(simple.get("reason")) or "")]
    doubts, gap = [], mapping(simple.get("gap"))
    reasons = mapping(reply.get("answer")).get("reasons", [])
    if SIMPLE_REACHED in reasons:
        doubts.append(LOOSE_LINE)
    elif SIMPLE_NEAR in reasons:
        doubts.append(NEAR_LINE)
    # 測る項目は, どれも大きいほうが良い
    low, high = gap.get("low"), gap.get("high")
    if high is not None and high < 0:
        doubts.append(BEHIND_RANDOM)
    elif low is None or low <= 0:
        doubts.append(EVEN_RANDOM)

    return doubts


def careful_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """
    線に届いた方策の答えを, でたらめに動く方策との差で決め直す関数

    学習・評価の段階は, でたらめに動く方策が線に届くかだけを見る. ここで, 方策がそれ
    よりはっきり良いかも見て, 理由を何と比べたかが分かる文に替える

    Parameters
    ----------
    record: Mapping[str, Any]
        学習・評価の段階の記録

    Returns
    ----------
    found: dict[str, Any]
        答えの値と理由と限界を替えた記録. 線に届いていなければ, そのまま
    """
    reply = mapping(record.get("result"))
    answer = mapping(reply.get("answer"))
    reasons = answer.get("reasons") or []
    if REACHED not in reasons:
        return dict(record)
    # 「ただし」が 2 つ続かないように, 2 つ目は「また」で始める
    doubts = [
        doubt.replace(HOWEVER, ALSO, 1) if index else doubt
        for index, doubt in enumerate(random_doubts(reply))
    ]
    kept = [
        reason
        for reason in reasons
        if reason not in (SIMPLE_REACHED, SIMPLE_NEAR, SIMPLE_UNCHECKED)
    ]
    level = "unclear" if doubts else answer["level"]
    limits = [
        UNSURE_RANDOM if limit == SIMPLE_UNSURE else limit
        for limit in answer.get("limits") or []
    ]
    careful = {
        **answer,
        "level": level,
        "label": USABLE_NAMES[level],
        "reasons": [*kept, *doubts],
        "limits": limits,
    }
    found = {**record, "result": {**reply, "answer": careful}}

    return found
