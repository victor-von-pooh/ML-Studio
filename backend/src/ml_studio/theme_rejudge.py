"""
評価に行を足して測り直したときに, 広げた幅で答えを決め直すモジュール

推論の段階 (ML-Quest の judge_usable と judge_choice) は, 答えを 90% 信頼区間で決め
る. 行を足した後は言い切る線が厳しくなる (theme_looks) ので, 同じ決まりを, 広げた幅に
もう一度当てはめる. 広げるほど言えることは減るので, 決め直した答えは, 元の答えか「まだ
分からない」のどちらかになる. ただし, 気にしない範囲をはみ出しても向きがはっきりしていれ
ば, 「差が無い」は良いほうを選ぶ答えに替わる

「使える」だけでなく「使えない」も決め直す. 幅が線をまたぐのに「使えない」と答えると, 測
り直すたびに, 良いモデルをたまたま捨てることも増えるため
"""

from collections.abc import Mapping, Sequence
from typing import Any, Optional

from ml_quest import USABLE_NAMES
from ml_quest.conclusion import (
    BEATS_CURRENT,
    BEHIND_CURRENT,
    BETTER,
    GUARD_MISSED,
    IDENTICAL,
    LOSES_CURRENT,
    MISSED,
    OTHER_GUARD_MISSED,
    REACHED,
    SAME,
    SET_MARGIN,
    SIMPLE_UNSURE,
    WIDE_DIFFERENCE,
    guard_state,
    side_of,
)

from ml_studio.theme_drafts import mapping
from ml_studio.theme_looks import PLAIN_CURRENT, PLAIN_LINE
from ml_studio.theme_reports import gap_side, left_doubt, unlined_answer
from ml_studio.theme_results import Asked
from ml_studio.theme_rivals import EDGE_KEY
from ml_studio.theme_widths import gap_view

# 幅を広げた, 今のやり方との差を, 返事に残すときの名前
CURRENT_GAP = "current_gap"

# 広げた幅が線をまたぐときの, 次にすること
WIDE_LINE = (
    "広げた幅が線をまたいでいます。測る件数を増やすと、はっきりすることがありま"
    "す。"
)


def rejudged(reply: Mapping[str, Any], asked: Asked) -> dict[str, Any]:
    """
    広げた幅で, 推論の段階と同じ決まりから答えを決め直す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        幅を広げた返事. answer は推論の段階が決めたもの (無ければ渡さない)
    asked: Asked
        書きかけの問い方と線と範囲

    Returns
    ----------
    answer: dict[str, Any]
        推論の段階と同じ項目の答え
    """
    if reply["answer"]["kind"] == "usable":
        return rejudged_usable(reply, asked.line)

    return rejudged_choice(reply, asked.margin)


def plain_words(reply: Optional[Mapping[str, Any]], asked: Asked) -> str:
    """
    答えのうち, 広げない幅で決めた所を伝える文を選ぶ関数

    Parameters
    ----------
    reply: Optional[Mapping[str, Any]]
        測る API の返事. 測っていなければ None
    asked: Asked
        問い方と線

    Returns
    ----------
    words: str
        PLAIN_WORDS の 1 つ. 「使ってよいか」でないか, 簡単なやり方を測っていないか, 線も
        今のやり方も無ければ空
    """
    simple, current = [
        mapping(mapping(reply).get(key)).get("measurement")
        for key in ("simple", "current")
    ]
    if asked.kind != "usable" or not simple:
        return ""
    if asked.line is not None:
        return PLAIN_LINE

    return PLAIN_CURRENT if current else ""


def with_level(
    answer: Mapping[str, Any],
    level: str,
    reasons: Sequence[str],
    missing: Sequence[str] = (),
) -> dict[str, Any]:
    """
    「使ってよいか」の答えの, 語と理由と足りないものを替える関数

    Parameters
    ----------
    answer: Mapping[str, Any]
        元の答え
    level: str
        USABLE_NAMES のキー
    reasons: Sequence[str]
        答えの理由
    missing: Sequence[str] = ()
        言い切るのに足りないもの

    Returns
    ----------
    changed: dict[str, Any]
        限界はそのままの答え
    """
    changed = {
        **answer,
        "level": level,
        "label": USABLE_NAMES[level],
        "reasons": list(reasons),
        "missing": list(missing),
    }

    return changed


def rejudged_usable(
    reply: Mapping[str, Any], line: Optional[float]
) -> dict[str, Any]:
    """
    「使ってよいか」の答えを, 広げた幅で決め直す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        幅を広げた返事
    line: Optional[float]
        使ってよい線. 決めていなければ None

    Returns
    ----------
    answer: dict[str, Any]
        しきい値, 使ってよい線, 今のやり方, 簡単なやり方の順に見た答え
    """
    answer = dict(reply["answer"])
    metrics = reply["measurement"]["metrics"]
    main, current = metrics[0], mapping(reply.get(CURRENT_GAP))
    side = gap_side(current, main) if current else None
    if side != "missed":
        # 今のやり方のほうが良いことも, 広げた幅で言えるときだけ限界に残す
        answer["limits"] = [
            limit for limit in answer["limits"] if limit != BEHIND_CURRENT
        ]
    broken, unsure = guard_state(reply["measurement"])
    if broken is not None:
        return with_level(answer, "bad", [GUARD_MISSED.format(name=broken)])
    texts, wide = (BEATS_CURRENT, LOSES_CURRENT), current.get("reason")
    if line is not None:
        side = str(side_of(main["low"], main["high"], line, main["better"]))
        texts, wide = (REACHED, MISSED), main["reason"] or WIDE_LINE
    elif not current:
        return rejudged_simple(reply)
    good, bad = texts
    if side == "missed":
        return with_level(answer, "bad", [bad])
    kept = answer["reasons"] if good in answer["reasons"] else [good]
    if side == "unsure":
        # 線に届いたときだけの限界は, 言い切れなくなった答えと食い違うので外す
        answer["limits"] = [
            limit
            for limit in answer["limits"]
            if limit not in (BEHIND_CURRENT, SIMPLE_UNSURE)
        ]
        missing = [wide or WIDE_DIFFERENCE, *unsure]
        return with_level(answer, "unknown", [], missing)
    if unsure:
        return with_level(answer, "unknown", kept, unsure)
    doubt = eased_doubt(reply, line) if answer["level"] == "good" else None
    if doubt is not None:
        return with_level(answer, "unclear", [*kept, doubt])

    return answer


def rejudged_simple(reply: Mapping[str, Any]) -> dict[str, Any]:
    """
    線も今のやり方も無いときの「使ってよいか」の答えを, 広げた幅で決め直す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        幅を広げた返事. しきい値をはっきり守れていないものは渡さない

    Returns
    ----------
    answer: dict[str, Any]
        簡単なやり方との差から決めた答え. 差を求められていなければ, まだ分からない
    """
    answer = dict(reply["answer"])
    if mapping(reply.get(EDGE_KEY)).get("side") is not None:
        return unlined_answer(reply)
    known = answer["level"] != "unknown"
    missing = [WIDE_DIFFERENCE] if known else answer["missing"]
    # 1 度目の幅なら守れていた線を, 広げた幅では守れていると言い切れないこともある
    _, unsure = guard_state(reply["measurement"])
    missing = list(dict.fromkeys([*missing, *unsure]))

    return with_level(answer, "unknown", [], missing)


def eased_doubt(
    reply: Mapping[str, Any], line: Optional[float]
) -> Optional[str]:
    """
    残った行の偏りを控えめに見ると, 広げた幅では「使ってよい」と言い切れない理由を返す
    関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        幅を広げた返事. 推論の段階が「使ってよい」と答えたもの
    line: Optional[float]
        使ってよい線. 決めていなければ None

    Returns
    ----------
    doubt: Optional[str]
        left_doubt の値. 線が無ければ, 今のやり方との差を, 線が 0 の項目とみなして見る
    """
    effect = mapping(reply.get("left_out_effect"))
    if line is not None or not effect:
        return left_doubt(reply, line)
    measurement, gap = reply["measurement"], reply[CURRENT_GAP]
    (main, *guards), moved = measurement["metrics"], effect["metrics"]
    gapped = {**main, "low": gap["low"], "high": gap["high"]}
    eased = {**moved[0], "eased": effect["gap"]["eased"]}
    seen = {
        **reply,
        "measurement": {**measurement, "metrics": [gapped, *guards]},
        "left_out_effect": {**effect, "metrics": [eased, *moved[1:]]},
    }

    return left_doubt(seen, 0.0)


def rejudged_choice(
    reply: Mapping[str, Any], margin: Optional[float]
) -> dict[str, Any]:
    """
    「どれにするか」の答えを, 広げた幅で決め直す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        幅を広げた返事
    margin: Optional[float]
        気にしない差の範囲. 決めていなければ None

    Returns
    ----------
    answer: dict[str, Any]
        しきい値, 気にしない範囲, 差の向きの順に見た答え
    """
    first, gap = reply["measurement"], reply.get("gap") or gap_view(None)
    models = {"first": first, "second": reply["other"]["measurement"]}
    states = {name: guard_state(model) for name, model in models.items()}
    broken = [name for name, state in states.items() if state[0] is not None]
    missing: list[str] = []
    if len(broken) == 2:
        names = dict.fromkeys(state[0] for state in states.values())
        reasons = [GUARD_MISSED.format(name=name) for name in names]
        return {
            **reply["answer"],
            "answer": "neither",
            "reasons": reasons,
            "missing": [],
        }
    if broken:
        found = "second" if broken[0] == "first" else "first"
        reasons = [OTHER_GUARD_MISSED.format(name=states[broken[0]][0])]
        entry = models[found]["metrics"][0]
        missing = [entry["reason"]] if entry["value"] is None else []
    else:
        identical = gap["low"] == gap["high"] == 0.0
        side = gap_side(gap, first["metrics"][0])
        found, reasons = "unknown", [IDENTICAL] if identical else []
        if is_within(gap, margin):
            found, reasons = "same", reasons or [SAME]
        elif side != "unsure":
            found = "first" if side == "reached" else "second"
            reasons = [BETTER]
        else:
            missing = [] if identical else [gap["reason"] or WIDE_DIFFERENCE]
            missing += [SET_MARGIN] if margin is None else []
    # (選ぶものが無いか, 差が無ければ, 両方のしきい値を見る)
    chosen = [found] if found in states else [*states]
    unsure = [text for name in chosen for text in states[name][1]]
    missing = [*missing, *dict.fromkeys(unsure)]
    answer = {
        **reply["answer"],
        "answer": "unknown" if missing else found,
        "reasons": reasons,
        "missing": missing,
    }

    return answer


def is_within(gap: Mapping[str, Any], margin: Optional[float]) -> bool:
    """
    差の幅が, 全て気にしない範囲に収まるかを返す関数

    Parameters
    ----------
    gap: Mapping[str, Any]
        幅を広げた差
    margin: Optional[float]
        気にしない差の範囲. 決めていなければ None

    Returns
    ----------
    within: bool
        範囲が無いか, 幅が無ければ False
    """
    if margin is None or gap["low"] is None or gap["high"] is None:
        return False
    within = bool(-margin <= gap["low"] and gap["high"] <= margin)

    return within
