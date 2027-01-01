"""
同じ問題で作ったモデルを, 同じ評価用のデータで並べて比べるモジュール

並べるのは, 推論まで済んだモデルの全て. 選んだモデルが, 今までどおり「新しいモデル」と
して前のモデルや線と比べられる. ほかのモデルにも, 選んだモデルと同じ確かめ (学習に使っ
た行が混ざっていないか, 簡単なやり方より良いかなど) を全て通す

たくさんの中から一番良いものを選ぶと, たまたま良く見えただけのものを選びやすい. 間違
えないために, ここで 3 つのことを守る

- 値と差の幅を, モデルの数に合わせて広げる (theme_widths). 並べなかったモデルも数える
- 選んだモデルが, 並べたほかのモデルよりはっきり良いと言えなければ, 「どれにするか」に
  は答えない
- 同じ件で測れたモデルだけを並べる. 違う件で測った値は, 並べると良し悪しを読み違える
"""

import asyncio
import hashlib
import json
import logging
import time
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from typing import Any, NamedTuple, Optional

import ml_quest
from ml_quest import USABLE_NAMES
from ml_quest.conclusion import (
    BETTER,
    SET_MARGIN,
    WIDE_DIFFERENCE,
    difference_side,
    guard_state,
    measured_limits,
    side_of,
)
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import (
    StageClient,
    StageError,
    dicts,
    run_api_path,
    text,
)
from ml_studio.theme_drafts import mapping
from ml_studio.theme_gains import GAIN_KEY
from ml_studio.theme_looks import LOOKS_KEY, PICKED_KEY, Spread, width_text
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_rejudge import CURRENT_GAP, rejudged
from ml_studio.theme_reports import (
    ALSO,
    HOWEVER,
    LINEUP_KEY,
    PREVIOUS_NAME,
    SHOWN_SETTINGS,
    SPLIT_ANSWER,
    careful_reply,
    decimals_of,
    is_checked,
    learned_count,
    metric_title,
    unlined_answer,
    value_text,
)
from ml_studio.theme_results import Asked, Measured, Source, gap_reasons
from ml_studio.theme_rivals import EDGE_KEY
from ml_studio.theme_settings import apart_models, apart_settings, model_mark
from ml_studio.theme_units import reply_unit, worded
from ml_studio.theme_widths import (
    gap_view,
    stretch_of,
    widened_entry,
    widened_gap,
)

LOGGER = logging.getLogger(__name__)

# 並べるモデルの数の上限 (新しいものから. 選んだモデルは必ず入れる)
MAX_MODELS = 10

# 選んだモデルのほかを測るのに待つ, 合わせた秒数の上限. 超えても推論の段階は測り続け
# るので, もう一度測ると続きから受け取れる
OTHERS_SECONDS = 300.0

# 文に入れるモデルの名前の長さと, 根拠に残す値の文の長さの上限. 全て並べても, 根拠と限界に
# 書ける長さを超えないようにするため
NAME_CHARS = 40
VALUES_CHARS = 1000

# 差を覚えておく数の上限
MAX_KEPT = 2048

# 推論の段階が決めたままの答えと, 今のやり方との差の向きを, 返事に残すときの名前
PLAIN_ANSWER = "plain_answer"
CURRENT_SIDE = "current_side"

# 並べなかった理由
OTHER_ITEMS = (
    "ほかのモデルと同じ行で測れないので、並べていません。このモデルを測れたのは "
    "{} 行で、ほかのモデルは {} 行です。"
)
OTHER_ROWS = (
    "ほかのモデルと同じ行で測れないので、並べていません。どちらも {} 行で測れまし"
    "たが、違う行が入っています。"
)
OTHER_DATA = (
    "足した列の値を入れた別の表で測ったので、ほかのモデルとは並べていません。"
)
UNREAD = (
    "測った結果を読めませんでした。しばらくしてから、もう一度測ってください。"
)
LATE = "時間内に測り終わりませんでした。「もう一度測る」を押すと、続きから測ります。"

# 測った値に付ける注意
UNCHECKED = "学習に使った行が混ざっていないかを、確かめられていません。"
SHARED = "同じまとまりのデータが、学習にも入っています。"

# 並べて分かったこと. 名前は「」で囲んで「、」でつなぐ
CLEAR = "{}は、並べたほかのモデルよりはっきり良い値です。"
EVEN = "{}との差は、気にしない範囲に収まります。"
UNSURE = "どれが一番良いかは、まだ分かりません。{}と{}の差がはっきりしません。"
AHEAD = "{}のほうが、{}よりはっきり良い値です。"
WAITING = "まだ測れていないモデルがあります（{}）。"
APART = "選んでいるモデルを、ほかのモデルと同じ行で測れていません。"
KEEPERS = "しきい値を守れるモデルが、ほかにあります（{}）。"

# 「どれにするか」に答えられないときの, 次にすること
PICK_AHEAD = "表で選び直してください。"
MEASURE_REST = "「もう一度測る」を押して、全て測ってから決めてください。"
PICK_LINED = "表の中のモデルを選び直してください。"
MORE_ROWS = "評価用の行を増やすと、はっきりすることがあります。"

# 「どれにするか」の答えの, 初めの文
PICK_HEAD = "{}を選びます。"
NONE_HEAD = "どれも選べません。"

# 線などに届いたと, 広げた幅では言い切れないとき
TRIED = (
    f"{HOWEVER}{{}} 個のモデルの中から選んだ分だけ幅を広げて見ると、使ってよいとは言"
    f"い切れません。{MORE_ROWS}"
)

# 答えの限界に残す文
PICKED = (
    "{} 個のモデルを並べて、値を見て選んでいます。選んだモデルの値は、実際より良く"
    "見えているおそれがあります。"
)
UNLINED = "{}は、同じ行で測った値を並べられていません。"
MORE_MODELS = (
    "新しい {} 個だけを並べています。ほかに {} 個のモデルがあります。"
)

# 根拠に残す, 並べたモデルの値の文
LINED = "並べて比べたモデルは、{}です。"

# 幅の決め方の文
WIDTH = (
    "幅は、{} 個のモデルから選ぶことに合わせて、90% 信頼区間より広げています。"
)


# モデルの呼び方. name は実験の名前 (分からなければ推論パッケージの名前), made は学習を
# 始めた時刻, config は学習の設定 (読めなければ空), model は使ったモデルの定義を見分け
# る値 (model_mark の値. 読めなければ空)
class About(NamedTuple):
    name: str
    made: Optional[str]
    config: dict[str, Any]
    model: Mapping[str, Any] = {}


# 同じ件で測ったかを見分ける値. size は測った件の数, version は評価とデータのバージョ
# ン, digest は件の識別子の並びの sha256
class Mark(NamedTuple):
    size: int
    version: str
    digest: str


def listed(names: Sequence[str]) -> str:
    """
    モデルの名前を, 文の中に並べる形にする関数

    Parameters
    ----------
    names: Sequence[str]
        名前

    Returns
    ----------
    words: str
        「A」、「B」の形
    """
    words = "、".join(f"「{name}」" for name in names)

    return words


def shown_models(source: Source) -> list[dict[str, Any]]:
    """
    並べるモデルを選ぶ関数

    Parameters
    ----------
    source: Source
        答えの元にするもの

    Returns
    ----------
    models: list[dict[str, Any]]
        新しいものから MAX_MODELS 個. 選んだモデルが古ければ, 最後の 1 つと入れ替える
    """
    models = list(source.models[:MAX_MODELS])
    if source.result is not None and source.result not in models:
        models[-1] = source.result

    return models


def left_runs(jobs: Any, problem: str, source: Source) -> int:
    """
    済んでいるのに推論していないので, 並べて選べない学習を数える関数

    Parameters
    ----------
    jobs: Any
        学習・評価の段階の GET /jobs の応答
    problem: str
        問題の識別子
    source: Source
        答えの元にするもの

    Returns
    ----------
    count: int
        学習の数. どの学習から作ったか分からないモデルがあれば, その学習を数えてい
        るおそれがあるので, その数を引く
    """
    made = [item.get("job") for item in source.models]
    done = {
        text(job.get("id"))
        for job in dicts(jobs)
        if job.get("problem_id") == problem and job.get("state") == "completed"
    }
    count = max(0, len(done - set(made)) - made.count(None))

    return count


def lines_up(source: Source, moving: bool) -> bool:
    """
    モデルを並べて比べる問いかを返す関数

    Parameters
    ----------
    source: Source
        答えの元にするもの
    moving: bool
        学習に使っていない新しい期間で測る評価か

    Returns
    ----------
    lines: bool
        行で測る評価で, この問題で作ったモデルが 2 つ以上あれば True
    """
    return len(source.models) > 1 and not moving


def made_text(made: Optional[str], form: str) -> str:
    """
    学習を始めた時刻を, 名前に足す文字にする関数

    Parameters
    ----------
    made: Optional[str]
        ISO 8601 の時刻
    form: str
        strftime の形

    Returns
    ----------
    shown: str
        時刻. 読めなければ空
    """
    try:
        found = datetime.fromisoformat(made or "")
    except ValueError:
        return ""

    return found.strftime(form)


def distinct_names(abouts: Sequence[About]) -> list[str]:
    """
    同じ名前のモデルを, 学習を始めた時刻で見分けられるようにする関数

    Parameters
    ----------
    abouts: Sequence[About]
        モデルの呼び方

    Returns
    ----------
    names: list[str]
        abouts と同じ順の, 重ならない名前 (長い名前は, 初めの NAME_CHARS 文字まで)
    """
    abouts = [
        about._replace(name=f"{about.name[: NAME_CHARS - 1]}…")
        if len(about.name) > NAME_CHARS
        else about
        for about in abouts
    ]
    names = [about.name for about in abouts]
    for form in ("%m/%d %H:%M", "%m/%d %H:%M:%S"):
        counts = Counter(names)
        names = [
            f"{about.name} {made_text(about.made, form)}".rstrip()
            if counts[name] > 1
            else name
            for name, about in zip(names, abouts, strict=True)
        ]
    counts, seen = Counter(names), Counter[str]()
    for index, name in enumerate(names):
        seen[name] += 1
        if counts[name] > 1:
            names[index] = f"{name} ({seen[name]})"

    return names


def negated(gap: Mapping[str, Any]) -> dict[str, Any]:
    """
    差の向きを逆にする関数

    Parameters
    ----------
    gap: Mapping[str, Any]
        gap_view の値

    Returns
    ----------
    turned: dict[str, Any]
        引く順を入れ替えた差
    """

    def minus(value: Optional[float]) -> Optional[float]:
        return None if value is None else -value

    turned = {
        **gap,
        "value": minus(gap["value"]),
        "low": minus(gap["high"]),
        "high": minus(gap["low"]),
    }

    return turned


def side_with(
    gap: Optional[Mapping[str, Any]], better: str, margin: Optional[float]
) -> str:
    """
    差が良い側か悪い側か, 気にしない範囲に収まるかを返す関数

    Parameters
    ----------
    gap: Optional[Mapping[str, Any]]
        gap_view の値. 比べられなければ None
    better: str
        指標の向き
    margin: Optional[float]
        気にしない差の範囲. 決めていなければ None

    Returns
    ----------
    side: str
        even (幅が全て気にしない範囲の中), reached (はっきり良い), missed (はっきり悪
        い), unsure (はっきりしない) のどれか
    """
    if gap is None or gap["low"] is None or gap["high"] is None:
        return "unsure"
    if margin is not None and -margin <= gap["low"] and gap["high"] <= margin:
        return "even"
    names = ("value", "low", "high", "count", "groups", "reason")
    interval = ml_quest.Interval(*(gap[name] for name in names))
    side = str(difference_side(interval, better))

    return side


def guards_of(metrics: Sequence[Mapping[str, Any]]) -> str:
    """
    しきい値を守れているかを返す関数

    Parameters
    ----------
    metrics: Sequence[Mapping[str, Any]]
        幅を広げた, 測った結果の項目 (初めは主な項目)

    Returns
    ----------
    state: str
        broken (はっきり守れていない線がある), unsure (はっきりしない線がある), kept
        (全て守れているか, 線が無い) のどれか
    """
    sides = [
        side_of(item["low"], item["high"], item["line"], item["better"])
        for item in metrics[1:]
    ]
    state = "kept" if set(sides) <= {"reached"} else "unsure"
    state = "broken" if "missed" in sides else state

    return state


def widened_measurement(rival: Any, parts: int) -> Any:
    """
    測った結果の全ての項目の幅を, 外れる確率を割った分だけ広げる関数

    Parameters
    ----------
    rival: Any
        測った結果 (metrics のあるもの). 無ければ None
    parts: int
        外れる確率をいくつに割るか (Spread.parts の値)

    Returns
    ----------
    widened: Any
        幅を広げた測った結果
    """
    if not rival:
        return rival
    metrics = [widened_entry(entry, parts) for entry in rival["metrics"]]

    return {**rival, "metrics": metrics}


def widened_reply(
    reply: Mapping[str, Any],
    parts: int,
    gap: Optional[Mapping[str, Any]],
    current: Optional[Mapping[str, Any]],
) -> dict[str, Any]:
    """
    選んだモデルを測った返事の, 値と差の幅を全て広げる関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    parts: int
        外れる確率をいくつに割るか (Spread.parts の値)
    gap: Optional[Mapping[str, Any]]
        幅を広げた, 前のモデルとの差 (gap_view の値). 比べていなければ None
    current: Optional[Mapping[str, Any]]
        幅を広げた, 今のやり方との差 (gap_view の値). 比べていなければ None

    Returns
    ----------
    widened: dict[str, Any]
        幅を広げた返事. answer は, 推論の段階が決めたものに戻す
    """
    measurement = widened_measurement(reply["measurement"], parts)
    better = measurement["metrics"][0]["better"]
    widened = {
        **reply,
        "answer": reply.get(PLAIN_ANSWER),
        "measurement": measurement,
        CURRENT_GAP: current,
        CURRENT_SIDE: side_with(current, better, None) if current else None,
    }
    for key in ("other", "current", "simple"):
        rival = mapping(reply.get(key))
        if rival.get("measurement"):
            found = widened_measurement(rival["measurement"], parts)
            widened[key] = {**rival, "measurement": found}
    if gap is not None:
        widened["gap"] = {**reply["gap"], **gap}
    gain = mapping(reply.get(GAIN_KEY))
    if gain and None not in (gain["low"], gain["high"]):
        groups = mapping(reply.get("gap")).get("groups") or 2
        ends = [
            gain["value"]
            + (gain[key] - gain["value"]) * stretch_of(parts, groups)
            for key in ("low", "high")
        ]
        side = "unsure"
        if ends[0] > 0 or ends[1] < 0:
            side = gain["side"]
        widened[GAIN_KEY] = {
            **gain,
            "low": ends[0],
            "high": ends[1],
            "side": side,
        }

    return widened


def tried_answer(
    reply: Mapping[str, Any], line: Optional[float]
) -> dict[str, Any]:
    """
    「使ってよいか」の答えを, 広げた幅で言い切れることだけの答えにする関数

    線にもしきい値にも, 広げた幅で届いていなければ「条件付き」にする. 線も今のやり方も
    無いときは, 簡単なやり方との差で決め直す

    Parameters
    ----------
    reply: Mapping[str, Any]
        幅を広げた返事に, careful_reply を通したもの
    line: Optional[float]
        使ってよい線. 決めていなければ None

    Returns
    ----------
    answer: dict[str, Any]
        答え
    """
    answer = dict(reply["answer"])
    if answer["level"] not in ("good", "unclear"):
        return answer
    metrics = reply["measurement"]["metrics"]
    main = metrics[0]
    if line is not None:
        side = side_of(main["low"], main["high"], line, main["better"])
    elif mapping(reply.get("current")).get("measurement"):
        side = reply.get(CURRENT_SIDE) or "unsure"
    elif mapping(reply.get(EDGE_KEY)).get("side") is None:
        return answer
    else:
        return unlined_answer(reply)
    if side == "reached" and guards_of(metrics) == "kept":
        return answer
    words = TRIED.format(reply[LINEUP_KEY]["models"])
    words = worded(words, reply_unit(reply))
    if any(reason.startswith(HOWEVER) for reason in answer["reasons"]):
        words = words.replace(HOWEVER, ALSO, 1)
    answer.update(
        level="unclear",
        label=USABLE_NAMES["unclear"],
        reasons=[*answer["reasons"], words],
    )

    return answer


def recheck_previous(
    answer: Mapping[str, Any], reply: Mapping[str, Any], asked: Asked
) -> dict[str, Any]:
    """
    前のモデルとの「どれにするか」の答えを, 広げた幅で見直す関数

    Parameters
    ----------
    answer: Mapping[str, Any]
        careful_reply を通した答え
    reply: Mapping[str, Any]
        幅を広げた返事
    asked: Asked
        書きかけの問い方と範囲

    Returns
    ----------
    checked: dict[str, Any]
        広げた幅でも言えればそのまま. 言えなければ unknown
    """
    checked, found = dict(answer), answer["answer"]
    if found not in ("first", "second", "same", SPLIT_ANSWER):
        return checked
    better = reply["measurement"]["metrics"][0]["better"]
    side = side_with(reply["gap"], better, asked.margin)
    wanted = {"first": "reached", "second": "missed", "same": "even"}
    by_value = found in ("same", SPLIT_ANSWER) or BETTER in answer["reasons"]
    if by_value and side != wanted.get(found, "reached"):
        missing = [WIDE_DIFFERENCE]
        if asked.margin is None:
            missing.append(SET_MARGIN)
        checked.update(answer="unknown", reasons=[], missing=missing)
        # 気にしない範囲をはみ出しても, 向きがはっきりしていれば言い切れる
        if found == "same" and side in ("reached", "missed"):
            turned = "first" if side == "reached" else "second"
            checked.update(answer=turned, reasons=[BETTER], missing=[])
    unsure = (
        guard_state(reply["measurement"])[1]
        if checked["answer"] in ("first", "same", SPLIT_ANSWER)
        else []
    )
    if unsure:
        checked.update(answer="unknown", reasons=[], missing=unsure)

    return checked


def standings(
    lineup: Mapping[str, Any], winner: str, margin: Optional[float]
) -> dict[str, list[str]]:
    """
    選ぶモデルと, 並べたほかのモデルとの差を, 向きごとに分ける関数

    Parameters
    ----------
    lineup: Mapping[str, Any]
        並べた様子
    winner: str
        chosen (選んだモデル) か previous (前のモデル)
    margin: Optional[float]
        気にしない差の範囲

    Returns
    ----------
    sides: dict[str, list[str]]
        side_with の値 (選ぶモデルから見た向き) から, モデルの名前の並び. しきい値をはっ
        きり守れていないモデルは, 選べないので入れない
    """
    sides: dict[str, list[str]] = defaultdict(list)
    for row in lineup["rows"]:
        if row["result"] == lineup["chosen"] or row["guards"] == "broken":
            continue
        gap = row["against"]
        if winner == "previous":
            gap = negated(row["previous"]) if row["previous"] else None
        sides[side_with(gap, lineup["better"], margin)].append(row["name"])

    return sides


def first_choice(reply: Mapping[str, Any]) -> dict[str, Any]:
    """
    前のモデルが無い問いの, 「どれにするか」の答えの元を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        幅を広げた返事

    Returns
    ----------
    answer: dict[str, Any]
        選んだモデルを選ぶ答え. しきい値を守れていないか, はっきりしないなら選ばない
    """
    broken, unsure = guard_state(reply["measurement"])
    answer = {
        "kind": "choose",
        "answer": "unknown" if unsure else "first",
        "reasons": [],
        "missing": unsure,
        "limits": measured_limits(reply["measurement"]),
    }
    if broken is not None:
        answer.update(answer="neither", missing=[])

    return answer


def picked_answer(
    answer: Mapping[str, Any], reply: Mapping[str, Any], asked: Asked
) -> dict[str, Any]:
    """
    「どれにするか」の答えを, 並べたほかのモデルとも比べて見直す関数

    Parameters
    ----------
    answer: Mapping[str, Any]
        前のモデルとだけ比べた答え
    reply: Mapping[str, Any]
        幅を広げた返事
    asked: Asked
        書きかけの問い方と範囲

    Returns
    ----------
    picked: dict[str, Any]
        選ぶモデルが, ほかの全てのモデルよりはっきり良いか, 差が気にしない範囲に収まる
        ときだけ, 選んだ答え. ほかは unknown で, 差がはっきりしないモデルの名前を添える
    """
    picked, lineup = dict(answer), reply[LINEUP_KEY]
    found, name = picked["answer"], lineup["name"]
    if found == "unknown":
        return picked
    if lineup["apart"] is not None:
        return refused(picked, [APART], [PICK_LINED], reply)
    if lineup["waiting"]:
        words = WAITING.format(listed(lineup["waiting"]))
        return refused(picked, [words], [MEASURE_REST], reply)
    if found == "neither":
        rest = [
            row["name"]
            for row in lineup["rows"]
            if row["result"] != lineup["chosen"] and row["guards"] != "broken"
        ]
        if rest:
            words = KEEPERS.format(listed(rest))
            return refused(picked, [words], [PICK_AHEAD], reply)
        picked["head"] = NONE_HEAD
        return picked
    previous = found == "second"
    shown = PREVIOUS_NAME if previous else f"「{name}」"
    sides = standings(
        lineup, "previous" if previous else "chosen", asked.margin
    )
    if sides["missed"]:
        words = AHEAD.format(listed(sides["missed"]), shown)
        return refused(picked, [words], [PICK_AHEAD], reply)
    if sides["unsure"]:
        words = UNSURE.format(shown, listed(sides["unsure"]))
        margin = [SET_MARGIN] if asked.margin is None else []
        return refused(picked, [words], [*margin, MORE_ROWS], reply)
    added = [CLEAR.format(shown)] if sides["reached"] else []
    added += [EVEN.format(listed(sides["even"]))] if sides["even"] else []
    picked["reasons"] = [*picked["reasons"], *added]
    if found == "first":
        picked["head"] = PICK_HEAD.format(shown)

    return picked


def refused(
    answer: Mapping[str, Any],
    reasons: Sequence[str],
    missing: Sequence[str],
    reply: Mapping[str, Any],
) -> dict[str, Any]:
    """
    「どれにするか」の答えを, まだ分からないにする関数

    Parameters
    ----------
    answer: Mapping[str, Any]
        元の答え
    reasons: Sequence[str]
        言い切れない理由
    missing: Sequence[str]
        次にすること
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    refused: dict[str, Any]
        answer が unknown の答え
    """
    unit = reply_unit(reply)

    return {
        **answer,
        "answer": "unknown",
        "reasons": [worded(item, unit) for item in reasons],
        "missing": [worded(item, unit) for item in missing],
    }


def lineup_texts(
    lineup: Mapping[str, Any], unit: str, margin: Optional[float]
) -> dict[str, Any]:
    """
    並べて分かったことの文を作る関数

    Parameters
    ----------
    lineup: Mapping[str, Any]
        並べた様子
    unit: str
        評価に使うデータの数え方
    margin: Optional[float]
        気にしない差の範囲. 決めていなければ None

    Returns
    ----------
    texts: dict[str, Any]
        headline (並べて分かったこと), limits (答えの限界に残す文. 初めの 1 つは, 値が良
        く見えているおそれ), values (根拠に残す値の文), width (幅の決め方)
    """
    name, count = f"「{lineup['name']}」", lineup["models"]
    # 選んだモデルが良いと言えることと, 言い切れない理由
    good, doubts = [], []
    if lineup["apart"] is not None:
        doubts.append(worded(APART, unit))
    else:
        sides = standings(lineup, "chosen", margin)
        if sides["missed"]:
            doubts.append(AHEAD.format(listed(sides["missed"]), name))
        elif sides["unsure"]:
            doubts.append(UNSURE.format(name, listed(sides["unsure"])))
        elif sides["reached"]:
            good.append(CLEAR.format(name))
        if sides["even"] and not (sides["missed"] or sides["unsure"]):
            good.append(EVEN.format(listed(sides["even"])))
    if lineup["waiting"]:
        doubts.append(WAITING.format(listed(lineup["waiting"])))
    limits = [PICKED.format(count), *doubts]
    left = [item["name"] for item in lineup["left"]]
    if left:
        limits.append(worded(UNLINED, unit).format(listed(left)))
    if lineup["more"]:
        shown = count - lineup["more"]
        limits.append(MORE_MODELS.format(shown, lineup["more"]))
    values = lined_values(lineup["rows"], True)
    if len(values) > VALUES_CHARS:
        values = lined_values(lineup["rows"], False)
    texts = {
        "headline": "".join([*good, *doubts]),
        "limits": limits,
        "values": LINED.format(values) if values else "",
        "width": (
            width_text(Spread(count, lineup["looks"]), unit)
            if lineup["looks"]
            else WIDTH.format(count)
        ),
    }

    return texts


def lined_values(rows: Sequence[Mapping[str, Any]], detailed: bool) -> str:
    """
    並べたモデルの値を, 根拠の文の中に並べる形にする関数

    Parameters
    ----------
    rows: Sequence[Mapping[str, Any]]
        並べたモデル
    detailed: bool
        違う設定も入れるか (名前の似たモデルを, 後で読んだ人が見分けられるように)

    Returns
    ----------
    words: str
        「「深い木」（木の深さ 8）が 0.842（0.807〜0.873）」を「、」でつないだもの
    """
    words = []
    for row in rows:
        if row["metric"]["value"] is None:
            continue
        settings = (
            f"（{row['settings']}）" if detailed and row["settings"] else ""
        )
        value = shown_value(row["metric"])
        words.append(f"「{row['name']}」{settings}が {value}")

    return "、".join(words)


def shown_value(entry: Mapping[str, Any]) -> str:
    """
    値と幅を, 根拠の文の中に書く形にする関数

    Parameters
    ----------
    entry: Mapping[str, Any]
        測った結果の項目 (value は None でない)

    Returns
    ----------
    words: str
        「0.842（0.807〜0.873）」の形
    """
    value, width = value_text(entry)

    return f"{value}（{width}）" if width else value


def settled_reply(reply: Mapping[str, Any], asked: Asked) -> dict[str, Any]:
    """
    推論の段階が決めた答えを, 言い切れることだけの答えにする関数

    モデルを並べず, 評価に行を足してもいなければ careful_reply と同じ. 行を足して測り直
    したときと, 前の問いで選んだモデルをそのまま測ったときは, 推論の段階と同じ決まりを,
    広げた幅に当てはめて答えを決め直す. 並べたときは, 広げた幅と, ほかのモデルとの差でも
    見直す. 線を直して答えを求め直したときも, 確定した答えが今も合うかを見るときも, 必ずこ
    こを通す

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事. answer は推論の段階が決めたもの. LOOKS_KEY か PICKED_KEY があ
        れば, 幅はもう広げてあること
    asked: Asked
        書きかけの問い方と線

    Returns
    ----------
    settled: dict[str, Any]
        答えを替えた返事. plain_answer に, 推論の段階が決めたままの答えを残す
    """
    plain = {**reply, PLAIN_ANSWER: reply.get("answer")}
    widened = reply.get(LOOKS_KEY) or reply.get(PICKED_KEY)
    if widened and reply.get("answer"):
        plain["answer"] = rejudged(plain, asked)
    settled = careful_reply(plain, asked.line)
    lineup = mapping(settled.get(LINEUP_KEY))
    if not lineup:
        return settled
    margin = asked.margin if asked.kind == "choose" else None
    texts = lineup_texts(lineup, reply_unit(settled), margin)
    settled[LINEUP_KEY] = {**lineup, **texts}
    answer = mapping(settled.get("answer"))
    if asked.kind == "usable" and answer:
        answer = tried_answer(settled, asked.line)
    elif asked.kind == "choose":
        if answer:
            answer = recheck_previous(answer, settled, asked)
        elif settled.get("first"):
            answer = first_choice(settled)
        answer = picked_answer(answer, settled, asked) if answer else answer
    settled["answer"] = answer or None

    return settled


def signed(value: float, decimals: int) -> str:
    """
    差を, 向きの符号の付いた文字にする関数

    Parameters
    ----------
    value: float
        差
    decimals: int
        小数の桁の数

    Returns
    ----------
    shown: str
        +0.012 の形. 0 には符号を付けない
    """
    shown = f"{value:+,.{decimals}f}"

    return shown[1:] if float(shown.replace(",", "")) == 0 else shown


def gap_cell(
    gap: Optional[Mapping[str, Any]], metric: Mapping[str, Any]
) -> dict[str, Any]:
    """
    表に出す, 差の値と幅と向きを作る関数

    Parameters
    ----------
    gap: Optional[Mapping[str, Any]]
        gap_view の値. 比べていなければ None
    metric: Mapping[str, Any]
        測った結果の主な項目

    Returns
    ----------
    cell: dict[str, Any]
        gap (差), gap_width (幅), side (reached は良い, missed は悪い, unsure ははっきり
        しない). 差が無ければ全て None
    """
    if gap is None or gap["value"] is None:
        return {"gap": None, "gap_width": None, "side": None}
    decimals = decimals_of([metric["value"] or 0.0], metric["form"])
    ends = [gap["low"], gap["high"]]
    width = (
        None
        if None in ends
        else "〜".join(signed(end, decimals) for end in ends)
    )
    cell = {
        "gap": signed(gap["value"], decimals),
        "gap_width": width,
        "side": side_with(gap, metric["better"], None),
    }

    return cell


def lineup_view(
    lineup: Mapping[str, Any], previous: Optional[Mapping[str, Any]]
) -> dict[str, Any]:
    """
    並べた様子を, 画面に出す形にする関数

    Parameters
    ----------
    lineup: Mapping[str, Any]
        並べた様子に, lineup_texts の値を足したもの
    previous: Optional[Mapping[str, Any]]
        幅を広げた, 前のモデルの主な項目. 比べていなければ None

    Returns
    ----------
    view: dict[str, Any]
        headline, metric (測った項目の名前), better, compares (差の相手が前のモデルか.
        偽なら, 選んでいるモデル), rows (モデルごとの result, name, settings, value,
        width, note, chosen と gap_cell の値. 最後の 1 行は前のモデルで, result が
        None), left (並べなかったモデルの result と name と reason), waiting (まだ測れていないモデ
        ルがあるか), more (並べる上限を超えた数), width
    """
    compares, rows = not lineup["first"], []
    for row in lineup["rows"]:
        metric, chosen = row["metric"], row["result"] == lineup["chosen"]
        gap = row["previous"]
        if not compares:
            gap = negated(row["against"]) if row["against"] else None
        value, width = (
            value_text(metric) if metric["value"] is not None else (None, None)
        )
        rows.append(
            {
                "result": row["result"],
                "name": row["name"],
                "settings": row["settings"],
                "value": value,
                "width": width,
                "note": row["note"],
                "chosen": chosen,
                **gap_cell(gap, metric),
            }
        )
    if previous is not None and previous["value"] is not None:
        value, width = value_text(previous)
        rows.append(
            {
                "result": None,
                "name": PREVIOUS_NAME,
                "settings": None,
                "value": value,
                "width": width,
                "note": None,
                "chosen": False,
                **gap_cell(None, previous),
            }
        )
    view = {
        "headline": lineup["headline"],
        "metric": lineup["title"],
        "better": lineup["better"],
        "compares": compares,
        "rows": rows,
        "left": lineup["left"],
        "waiting": bool(lineup["waiting"]),
        "more": lineup["more"],
        "width": lineup["width"],
    }

    return view


def mark_of(content: Mapping[str, Any]) -> Mark:
    """
    測った結果から, どの件で測ったかを見分ける値を作る関数

    Parameters
    ----------
    content: Mapping[str, Any]
        測った結果 (1 件ごとの数の items が入ったもの)

    Returns
    ----------
    mark: Mark
        件の数と, 評価とデータのバージョンと, 件の識別子の sha256
    """
    names = sorted(str(item["id"]) for item in content["items"])
    digest = hashlib.sha256(json.dumps(names).encode()).hexdigest()
    version = f"{content['evaluation']['version']}-{content['data_version']}"

    return Mark(len(names), version, digest)


def apart_reason(mark: Mark, base: Mark, unit: str) -> str:
    """
    ほかのモデルと同じ件で測れなかった理由の文を作る関数

    Parameters
    ----------
    mark: Mark
        このモデルを測った件
    base: Mark
        並べたモデルを測った件
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    reason: str
        画面の文
    """
    if mark.version != base.version:
        return OTHER_DATA
    if mark.size == base.size:
        return worded(OTHER_ROWS, unit).format(f"{mark.size:,}")
    reason = worded(OTHER_ITEMS, unit).format(
        f"{mark.size:,}", f"{base.size:,}"
    )

    return reason


# この問題で作ったモデルを測って並べるもの
class Candidates:
    def __init__(self, problems: ThemeProblems):
        self.problems = problems
        # 推論の結果の識別子から, モデルの呼び方
        self.abouts: dict[str, About] = {}
        # 問題の識別子から, 時間内に測り終わらなかった推論の結果の識別子
        self.late: defaultdict[str, set[str]] = defaultdict(set)
        # 測った結果の番号から, 件を見分ける値か, 2 つの差. 線を直すたびに 1 件ごとの数
        # を読み直さないため
        self.kept: OrderedDict[tuple[Any, ...], Any] = OrderedDict()

    def keep(self, key: tuple[Any, ...], value: Any) -> Any:
        """
        求めた値を覚える関数

        Parameters
        ----------
        key: tuple[Any, ...]
            何から求めたか
        value: Any
            値

        Returns
        ----------
        value: Any
            渡した値
        """
        self.kept[key] = value
        while len(self.kept) > MAX_KEPT:
            self.kept.popitem(last=False)

        return value

    async def about(self, item: Mapping[str, Any]) -> About:
        """
        モデルの呼び方と学習の設定を読む関数

        Parameters
        ----------
        item: Mapping[str, Any]
            read_results の項目

        Returns
        ----------
        about: About
            実験の記録が残っていなければ, 推論パッケージの名前と推論した時刻
        """
        if item["id"] in self.abouts:
            return self.abouts[item["id"]]
        plain = About(
            text(item.get("bundle")) or item["id"], item["created_at"], {}
        )
        if not item.get("job"):
            return plain
        stages = self.problems.client.for_request(self.problems.seconds)
        runs = self.problems.owner.for_request(self.problems.seconds)
        about = plain
        try:
            job = mapping(await stages.get("train", f"/jobs/{item['job']}"))
            about = plain._replace(
                name=text(mapping(job.get("run")).get("name")) or plain.name,
                made=text(job.get("created_at")) or plain.made,
            )
            path = run_api_path(job.get("project_id"), job.get("run_id"))
            run = mapping(await runs.get("train", path)) if path else {}
        except StageError as error:
            # 名前だけでも分かれば, 設定が残っていなくても名前で並べる
            LOGGER.warning("実験を読めません (状態 %s)", error.status)
            return about
        about = about._replace(
            config=mapping(run.get("config")), model=model_mark(run)
        )
        self.abouts[item["id"]] = about

        return about

    async def measure_others(
        self,
        problem: str,
        others: Sequence[Mapping[str, Any]],
        patient: bool,
        read: Callable[[str], Awaitable[Measured]],
    ) -> dict[str, Measured]:
        """
        選んだモデルのほかを, 1 つずつ測る関数

        Parameters
        ----------
        problem: str
            問題の識別子
        others: Sequence[Mapping[str, Any]]
            ほかのモデルの, read_results の項目
        patient: bool
            前に時間内に測り終わらなかったものを, もう一度待つか
        read: Callable[[str], Awaitable[Measured]]
            推論の結果の識別子を渡すと, 選んだモデルと同じ確かめを通して測るもの

        Returns
        ----------
        found: dict[str, Measured]
            推論の結果の識別子から, 測った結果. 時間内に終わらなかったものは入れない
        """
        late, found = self.late[problem], {}
        if patient:
            late.clear()
        until = time.monotonic() + OTHERS_SECONDS
        for item in others:
            number = item["id"]
            if number in late:
                continue
            rest = until - time.monotonic()
            try:
                async with asyncio.timeout(max(rest, 0)):
                    measured = await read(number)
            except TimeoutError:
                late.add(number)
                continue
            if measured.late:
                late.add(number)
            else:
                found[number] = measured

        return found

    async def content(
        self, stages: StageClient, loaded: dict[str, Any], number: str
    ) -> dict[str, Any]:
        """
        測った結果を, 1 件ごとの数も入れて読む関数

        Parameters
        ----------
        stages: StageClient
            段階の API を呼ぶもの
        loaded: dict[str, Any]
            今の計算の間だけ残しておく, もう読んだもの
        number: str
            測った結果の番号

        Returns
        ----------
        content: dict[str, Any]
            測った結果

        Raises
        ----------
        StageError
            推論の段階が答えないか, 結果が残っていない場合
        """
        if number not in loaded:
            loaded[number] = mapping(
                await stages.get("infer", f"/measurements/{number}")
            )

        return dict(loaded[number])

    async def mark(
        self, stages: StageClient, loaded: dict[str, Any], number: str
    ) -> Optional[Mark]:
        """
        測った結果が, どの件で測ったものかを読む関数

        Parameters
        ----------
        stages: StageClient
            段階の API を呼ぶもの
        loaded: dict[str, Any]
            content の loaded
        number: str
            測った結果の番号

        Returns
        ----------
        mark: Optional[Mark]
            件を見分ける値. 読めなければ None
        """
        if (number,) in self.kept:
            return Mark(*self.kept[(number,)])
        try:
            content = await self.content(stages, loaded, number)
            mark = await run_in_threadpool(mark_of, content)
        except (KeyError, StageError, TypeError) as error:
            LOGGER.warning("測った件を読めません: %r", error)
            return None
        self.keep((number,), mark)

        return mark

    async def gap(
        self,
        stages: StageClient,
        loaded: dict[str, Any],
        pair: tuple[str, str],
        metric: Mapping[str, Any],
        parts: int,
    ) -> dict[str, Any]:
        """
        2 つの測った結果の差と, 外れる確率を割った分だけ広げた幅を求める関数

        Parameters
        ----------
        stages: StageClient
            段階の API を呼ぶもの
        loaded: dict[str, Any]
            content の loaded
        pair: tuple[str, str]
            測った結果の番号 (1 つ目 - 2 つ目)
        metric: Mapping[str, Any]
            測った結果の主な項目
        parts: int
            外れる確率をいくつに割るか (Spread.parts の値)

        Returns
        ----------
        gap: dict[str, Any]
            gap_view の値

        Raises
        ----------
        StageError
            推論の段階が答えないか, 結果が残っていない場合
        KeyError, TypeError, ValueError
            結果の形が違うか, 違う評価で測った結果の場合
        """
        key = (*pair, parts)
        if key in self.kept:
            return dict(self.kept[key])
        first, second = [
            await self.content(stages, loaded, number) for number in pair
        ]
        interval = await run_in_threadpool(
            widened_gap, first, second, metric["name"], metric["form"], parts
        )

        return dict(self.keep(key, gap_view(interval)))

    async def line_up(
        self,
        problem: str,
        source: Source,
        measured: Measured,
        asked: Asked,
        first: bool,
        read: Callable[[str], Awaitable[Measured]],
        looks: int = 0,
    ) -> Measured:
        """
        選んだモデルとほかのモデルを並べて比べ, 答えを見直す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        source: Source
            答えの元にするもの (lines_up が True を返すもの)
        measured: Measured
            選んだモデルを測った結果
        asked: Asked
            書きかけの問い方と線
        first: bool
            比べる前のモデルが無い, 1 つ目の問いか
        read: Callable[[str], Awaitable[Measured]]
            measure_others の read
        looks: int = 0
            評価に行を足して測り直した回数

        Returns
        ----------
        lined: Measured
            幅を広げて答えを見直した返事と, 並べた様子を足した結果. 選んだモデルを測れ
            なければ, 理由はそのままで, 並べた様子だけを足す
        """
        chosen, models = mapping(source.result)["id"], len(source.models)
        spread = Spread(models, looks)
        parts = spread.parts()
        shown = shown_models(source)
        others = [item for item in shown if item["id"] != chosen]
        found = await self.measure_others(
            problem, others, source.patient, read
        )
        found[chosen] = measured
        replies = {
            number: one.reply for number, one in found.items() if one.reply
        }
        if not replies:
            return measured
        stages = self.problems.owner.for_request(self.problems.seconds)
        loaded: dict[str, Any] = {}
        marks = {}
        for number, reply in replies.items():
            mark = await self.mark(stages, loaded, reply["measurement"]["id"])
            if mark is not None:
                marks[number] = mark
        if not marks or (measured.reply is not None and chosen not in marks):
            # 幅を広げられないまま, 並べていないような答えを出さない
            return Measured(None, UNREAD, passing=True)
        counts = Counter(marks.values())
        base = max(counts, key=lambda mark: (counts[mark], mark.size))
        lined = [item["id"] for item in shown if marks.get(item["id"]) == base]
        abouts = [await self.about(item) for item in shown]
        names = dict(
            zip(
                [item["id"] for item in shown],
                distinct_names(abouts),
                strict=True,
            )
        )
        settings = await run_in_threadpool(
            apart_settings, [about.config for about in abouts]
        )
        models_apart = apart_models([about.model for about in abouts])
        told = {
            number: shown_settings([*model, *rest])
            for number, model, rest in zip(
                names, models_apart, settings, strict=True
            )
        }
        place = (stages, loaded)
        try:
            rows = [
                {
                    "result": number,
                    "name": names[number],
                    "settings": told[number],
                    **await self.row(
                        place,
                        replies[number],
                        replies[chosen]
                        if chosen in lined and number != chosen
                        else None,
                        parts,
                    ),
                }
                for number in lined
            ]
            seen = measured.reply
            if seen is not None:
                seen = await self.widen(place, seen, spread)
        except (KeyError, StageError, TypeError, ValueError) as error:
            LOGGER.warning("モデルを並べて比べられません: %r", error)
            return Measured(None, UNREAD, passing=True)
        some = next(iter(replies.values()))
        unit, metric = reply_unit(some), some["measurement"]["metrics"][0]
        waiting = [number for number in names if number not in found]
        left = [
            {
                "result": number,
                "name": names[number],
                "reason": (
                    LATE
                    if number in waiting
                    else apart_reason(marks[number], base, unit)
                    if number in marks
                    else found[number].reason or UNREAD
                ),
            }
            for number in names
            if number not in lined
        ]
        lineup = {
            "models": models,
            "looks": looks,
            "first": first,
            "chosen": chosen,
            "name": names[chosen],
            "apart": None if chosen in lined else APART,
            "title": metric_title(metric),
            "better": metric["better"],
            "rows": rows,
            "left": [item for item in left if item["reason"] != LATE],
            "waiting": [names[number] for number in waiting],
            "more": models - len(shown),
        }
        margin = asked.margin if asked.kind == "choose" else None
        lineup |= lineup_texts(lineup, unit, margin)
        if seen is not None:
            seen = settled_reply({**seen, LINEUP_KEY: lineup}, asked)
        rival = next(
            (
                mapping(replies[number].get("other")).get("measurement")
                for number in lined
                if rows[lined.index(number)]["previous"] is not None
            ),
            None,
        )
        previous = widened_measurement(rival, parts)
        view = lineup_view(
            {**lineup, "left": left},
            previous["metrics"][0] if previous else None,
        )
        keys = [
            [
                number,
                replies[number]["measurement"]["id"]
                if number in replies
                else None,
                number in lined,
            ]
            for number in names
        ]
        # 今の評価の行を学習に使っているので, 選んだモデルと同じ行で比べられないモデル
        apart = [
            number
            for number, reply in replies.items()
            if learned_count(reply["measurement"])
            and marks.get(number) != marks.get(chosen)
        ]
        result = measured._replace(
            reply=seen,
            lineup={"marks": [*keys, models], "view": view, "apart": apart},
        )

        return result

    async def row(
        self,
        place: tuple[StageClient, dict[str, Any]],
        reply: Mapping[str, Any],
        chosen: Optional[Mapping[str, Any]],
        parts: int,
    ) -> dict[str, Any]:
        """
        並べるモデルの, 値と差を求める関数

        Parameters
        ----------
        place: tuple[StageClient, dict[str, Any]]
            段階の API を呼ぶものと, もう読んだもの
        reply: Mapping[str, Any]
            このモデルを測った返事
        chosen: Optional[Mapping[str, Any]]
            選んだモデルを測った返事. このモデルを選んでいるか, 選んだモデルを並べられ
            なければ None
        parts: int
            外れる確率をいくつに割るか (Spread.parts の値)

        Returns
        ----------
        row: dict[str, Any]
            metric (幅を広げた主な項目), guards (guards_of の値), previous (前のモデルと
            の差), against (選んだモデルからこのモデルを引いた差), note (値に付ける注意)

        Raises
        ----------
        StageError
            推論の段階が答えない場合
        KeyError, TypeError, ValueError
            結果の形が違う場合
        """
        measurement = widened_measurement(reply["measurement"], parts)
        metric, number = measurement["metrics"][0], measurement["id"]
        other = mapping(mapping(reply.get("other")).get("measurement"))
        previous = against = None
        if other and gap_reasons(reply) is None:
            pair = (number, other["id"])
            previous = await self.gap(*place, pair, metric, parts)
        if chosen is not None:
            pair = (chosen["measurement"]["id"], number)
            against = await self.gap(*place, pair, metric, parts)
        unit = reply_unit(reply)
        notes = [
            metric["reason"] if metric["value"] is None else None,
            None if is_checked(reply) else worded(UNCHECKED, unit),
            SHARED if reply.get("shared_groups") else None,
        ]
        row = {
            "metric": metric,
            "guards": guards_of(measurement["metrics"]),
            "previous": previous,
            "against": against,
            "note": "".join(filter(None, notes)) or None,
        }

        return row

    async def widen(
        self,
        place: tuple[StageClient, dict[str, Any]],
        reply: Mapping[str, Any],
        spread: Spread,
    ) -> dict[str, Any]:
        """
        選んだモデルを測った返事の幅を, モデルの数と行を足した回数に合わせて広げる関数

        Parameters
        ----------
        place: tuple[StageClient, dict[str, Any]]
            段階の API を呼ぶものと, もう読んだもの
        reply: Mapping[str, Any]
            選んだモデルを測った返事
        spread: Spread
            比べるモデルの数と, 行を足した回数

        Returns
        ----------
        widened: dict[str, Any]
            widened_reply の値. 行を足していれば, LOOKS_KEY に回数を入れる. 前の問い
            までに 2 つ以上のモデルを比べていれば, PICKED_KEY にその数を入れる

        Raises
        ----------
        StageError
            推論の段階が答えない場合
        KeyError, TypeError, ValueError
            結果の形が違う場合
        """
        measurement, parts = reply["measurement"], spread.parts()
        metric, number = measurement["metrics"][0], measurement["id"]
        found: dict[str, Any] = {}
        for key in ("other", "current"):
            rival = mapping(mapping(reply.get(key)).get("measurement"))
            if rival and (key == "current" or gap_reasons(reply) is None):
                pair = (number, rival["id"])
                found[key] = await self.gap(*place, pair, metric, parts)
        widened = widened_reply(
            reply, parts, found.get("other"), found.get("current")
        )
        if spread.looks:
            widened[LOOKS_KEY] = spread.looks
        if spread.earlier and spread.models > 1:
            widened[PICKED_KEY] = spread.models

        return widened

    async def look_over(
        self, measured: Measured, asked: Asked, spread: Spread
    ) -> Measured:
        """
        モデルを並べない問いで, 評価に行を足して測り直した結果か, 前の問いで選んだモデル
        をそのまま測った結果の答えを決め直す関数

        Parameters
        ----------
        measured: Measured
            測った結果
        asked: Asked
            書きかけの問い方と線
        spread: Spread
            比べるモデルの数 (1. 前の問いで選んだモデルなら, 前の問いまでに比べた数) と,
            行を足した回数

        Returns
        ----------
        seen: Measured
            幅を広げて答えを決め直した返事の結果. 測れていないか, 広げる訳が無ければそのま
            ま
        """
        if measured.reply is None or spread.parts() == 1:
            return measured
        stages = self.problems.owner.for_request(self.problems.seconds)
        try:
            widened = await self.widen((stages, {}), measured.reply, spread)
        except (KeyError, StageError, TypeError, ValueError) as error:
            # 幅を広げられないまま, 初めて測ったような答えを出さない
            LOGGER.warning("幅を広げられません: %r", error)
            return Measured(None, UNREAD, passing=True)
        seen = measured._replace(reply=settled_reply(widened, asked))

        return seen


def shown_settings(settings: Sequence[str]) -> Optional[str]:
    """
    ほかのモデルと違う設定を, 表に出す 1 つの文字にする関数

    Parameters
    ----------
    settings: Sequence[str]
        「エポック数 60」の形の文字の並び

    Returns
    ----------
    shown: Optional[str]
        初めの SHOWN_SETTINGS 項目と, 残りの数. 違う設定が無いか, 分からなければ None
    """
    if not settings:
        return None
    shown = "、".join(settings[:SHOWN_SETTINGS])
    if len(settings) > SHOWN_SETTINGS:
        shown += f"、ほか {len(settings) - SHOWN_SETTINGS} 項目"

    return shown
