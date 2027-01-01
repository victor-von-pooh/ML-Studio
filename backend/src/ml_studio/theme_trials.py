"""方策を環境で動かした結果から, 問いに答えるモジュール

2 つ目からの問いでは, 前の方策と新しい方策を同じ環境で動かして比べる. 1 つ目の問いには
前の方策が無いので, 学習した方策だけを動かして, 使ってよい線と比べる

動かすのも数えるのも学習・評価の段階がする. ここは, 動かす方策と環境を決めて頼み, 返っ
てきた結果を画面に出す文と答えの下書きにする
"""

import asyncio
import json
import logging
from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path
from typing import Any, NamedTuple, Optional

from ml_quest import METRIC_NAMES, USABLE_NAMES
from ml_quest.conclusion import MISSED, REACHED, SAME_STARTS, WIDE_LINE
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, dicts, is_identifier, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_environments import (
    OWN,
    OWN_NAME,
    PLACE_LIMITS,
    PREVIOUS,
    Places,
    own_evaluation,
    read_places,
)
from ml_studio.theme_models import compared_model, inherited_record
from ml_studio.theme_policies import (
    copy_environment,
    has_copy,
    read_run,
    read_simulation,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_random_policy import (
    RANDOM_POLICY,
    careful_record,
    random_measured,
)
from ml_studio.theme_records import (
    MAX_TEXT_CHARS,
    RATE_LINE,
    VERDICT_NAMES,
    WRITE_RATE,
    Evaluation,
    EvaluationData,
    Question,
    TrialInput,
    evidence_model,
    previous_question,
    shared_evaluation,
)
from ml_studio.theme_reports import WIDTH_NOTE
from ml_studio.theme_results import (
    ROWS_GROUND,
    Asked,
    Choices,
    Measured,
    Source,
    choices_of,
    used_evaluation,
)
from ml_studio.theme_store import Attached, StoredTheme, ThemeError, ThemeStore

LOGGER = logging.getLogger(__name__)

# 学習・評価の段階の, 方策を動かす API のパスの頭
TRIALS_PATH = "/policy-measurements"

# 動かし始めるのと, 今の環境をコピーするのを待つ秒数の上限. どちらも環境のファイルを
# 全て読み, コピーは環境を 1 度作る
START_SECONDS = 60.0
COPY_SECONDS = 330.0

# 前に動かした回だけで足りるときは, 答えだけがすぐに決まる. そのときに途中の様子を
# 見せないように待つ秒数と, 読み直す間隔
SETTLE_SECONDS = 3.0
SETTLE_STEP = 0.1

# 動かした様子のうち, 学習・評価の段階に記録が無いもの (ほかは段階の値). 順に, 比べ
# られない, 様子を読めない, どの環境で比べるかを選んでもらう前, 環境を確かめてもらう前
UNMATCHED = "none"
UNREAD = "unread"
UNCHOSEN = "choose"
UNCONFIRMED = "confirm"
MOVING = ("waiting", "running")
HALTED = ("failed", "stopped", "interrupted")
DONE = "done"

# 動かした結果の呼び方 (「...から下書きを入れました」のように続ける). 順に, 2 つを比べた
# とき (中身は比べた環境の呼び方) と, 1 つだけを動かしたとき
TRIALS_NAME = "{}で、2 つの方策を動かした結果"
SINGLE_NAME = "方策を環境で動かした結果"

# 2 つの方策の呼び方と, 1 つだけを動かすときの呼び方
NEW_POLICY = "新しい方策"
OLD_POLICY = "前の方策"
ONE_POLICY = "この方策"

# 比べられない理由の文
LOST_NEW = (
    "新しい方策を学習した実験が残っていないので、比べられません。学習し直すと比べ"
    "られます。"
)
LOST_OTHER = (
    "前の方策を学習した実験が残っていないので、比べられません。前の問題で学習し直して"
    "、前の問いの答えを確定し直すと比べられます。"
)
LOST_ONE = "この方策を学習した実験が残っていないので、動かせません。学習し直すと動かせます。"
NO_REPLY = (
    "学習・評価の段階から返事がありませんでした。しばらくしてから、もう一度読んで"
    "ください。"
)
NOT_TRIAL = "この問いでは、方策を動かして答えられません。"
CONFIRM_FIRST = (
    "動かす前に、環境がシミュレータだけで動き、実機や本番のシステムにつながらない"
    "ことを確かめてください。"
)
NO_MORE = (
    "回数を増やせるのは、動かしても答えが決まらなかったときの 1 度だけです。"
)
NOT_MOVING = "方策は今は動いていません。画面を開き直してください。"
NO_CHOICE = (
    "選んだ環境では比べられません。画面を開き直して、どちらの環境で比べるかを選び直して"
    "ください。"
)
NOT_COPIED = (
    "今の環境をコピーできませんでした。方策を学習した実験が残っているかを確かめてくだ"
    "さい。"
)
NOT_KEPT = (
    "環境をテーマに残せませんでした。ディスクの空きと、テーマの保存場所に書き込めるか"
    "を確かめてください。"
)

# 「どれにするか」にまだ答えられない理由と, 次にすることの文
UNTRIED = "2 つの方策を、まだ同じ環境で動かし終えていません。"
TRY_FIRST = "動かし終えると、結果と答えの下書きが入ります。"
UNTRIED_ONE = "この方策を、まだ動かし終えていません。"
TRY_ONE = (
    "動かし終えると、結果と答えの下書きが入ります。待たずに答えるときは、動かすのを"
    "止めてください。"
)
NO_LINE = "「使ってよい」と言える線が、まだ決まっていません。"
WRITE_LINE = "線を書くと、動かした結果と比べて答えを決められます。"
UNREACHED = "{}動かしても、使ってよい線に届いているかは、まだ言い切れません。"
RETRAIN = (
    "値が線に近すぎて、回数を増やしても決まりません。もっと良い方策を学習してから、もう"
    "一度動かしてください。"
)
UNCLEAR = "{} 回ずつ動かしても、どちらの方策が良いかはまだ分かりません。"
MORE = "{} 回に増やすと、決まるかもしれません。増やせるのは 1 度だけです。"
BOUND = (
    "違いがあっても、{}で {}{}までです。その差なら気にしないときは、「気にしない差の"
    "範囲」に {} と書くと答えを決められます。後から決めたことは、答えの限界に残り"
    "ます。"
)

# 比べずに確定した答えの限界に, 必ず残す文
NOT_TRIED = "前の方策と同じ環境では比べていません。"

# 線に届いているかを確かめずに「使ってよいか」に答えたときの限界の文
UNCHECKED_LINE = "使ってよい線に届いているかは、確かめていません。"

# 動かし始めた後に気にしない差の範囲を足したか広げたときに, 答えの限界に必ず残す文.
# 結果に合わせて範囲を決めると, 差があっても「変わらない」と答えられるため
LATE_MARGIN = (
    "気にしない差の範囲は、方策を動かし始めた後に決めました。結果に合わせて決めた範囲"
    "かもしれません。"
)
WIDER_MARGIN = (
    "気にしない差の範囲を、方策を動かし始めた後に広げました。結果に合わせて決めた範囲"
    "かもしれません。"
)

# 前の答えに残っていても, 今の様子に合わなければ外す文
TRIAL_LIMITS = (NOT_TRIED, LATE_MARGIN, WIDER_MARGIN, *PLACE_LIMITS)

# 確定するときに, 人が見ていた結果と違うときの文と, 前の答えをそのまま使えない理由
CHANGED_TRIALS = (
    "画面を開いた後に、方策を動かした結果が変わりました。画面を開き直して、今の結果を"
    "見てから答えを確定してください。"
)
OTHER_TRIALS = "前に答えを確定したときから、方策を動かした結果が変わりました。"
LOST_TRIALS = "前に方策を動かした結果を、今は確かめられません。"
LATER_TRIALS = "前に答えを確定した後に、方策を動かした結果が出ました。"

# 答えごとの, 「どれにするか」の答えの下書きの初めの文と, ほかの問い方での文
POLICY_HEADS = {
    "first": "新しい方策を選びます。",
    "second": "前の方策のままにします。",
    "same": "どちらを選んでも変わりません。",
    "neither": "どちらも選べません。",
}
POLICY_TEXTS = {
    "first": "新しい方策のほうが良いと言えます。",
    "second": "前の方策のほうが良いと言えます。",
    "same": "どちらを選んでも変わりません。",
    "neither": "どちらの方策も、しきい値を割っています。",
}
UNCLEAR_TEXT = "どちらが良いかは、まだ分かりません。"

# 差の文. 中身は順に, 測る項目の名前, 差, 高低の言い方
GAP_TEXT = "前の方策より、{}が {}{}なり"
EVEN_TEXT = "2 つの方策の{}は同じで"
GAP_ENDINGS = {
    "first": "、良くなりました",
    "second": "、悪くなりました",
    "same": "ましたが、気にしない範囲の差です",
    "neither": "ましたが、どちらもしきい値を割っています",
}
UNCLEAR_ENDING = "ましたが、どちらが良いかはまだ分かりません"
WIDTH_TEXT = "（差の幅は {}〜{}）。"
# 値の文 (中身は順に, 方策の呼び方, 測る項目の名前, 値, 幅) と, 続けて線と比べた文
VALUE_TEXT = "{}の{}は {}（幅は {}〜{}）"
LINE_TEXT = "で、使ってよい線の {} に"
LINE_ENDINGS = {
    "reached": "届いています。",
    "missed": "届いていません。",
    "unsure": "届いているかは、まだ分かりません。",
}

# 比べた環境の文
PLACE_TEXT = "{}で動かしました。"
# でたらめに動く方策の数を, 前の文に続けて伝える文. 順に, 成功した回数と, 報酬
RANDOM_COUNT = f"{RANDOM_POLICY}では {{}}でした。"
RANDOM_REWARD = f"{RANDOM_POLICY}では、{{}}は {{}} でした。"
WINS_TEXT = "新しい方策だけが成功したのは {} 回、前の方策だけが成功したのは {} 回です。"


# 測る項目ごとの言い方. name は項目の名前, counted は数の欄の見出し, unit は差の単位,
# words は差が正のときと負のときの言い方
class Wording(NamedTuple):
    name: str
    counted: str
    unit: str
    words: tuple[str, str]


SUCCESS = Wording(
    METRIC_NAMES["success"],
    "成功した回数",
    " ポイント",
    ("高く", "低く"),
)
REWARD = Wording(
    "報酬の合計の平均", "平均に入れた回数", " ", ("大きく", "小さく")
)


# 動かす方策 (学習・評価の段階の中の場所). policy は新しい方策, other は比べる前の方策.
# 無くて比べられなければ None で, lost に理由. compared は, 同じ始まりの状態で比べてきた
# 方策の数, simulation は新しい方策を学習した環境のコピー (学習・評価の段階の返事),
# single は比べる前の方策が初めから無く, 1 つだけを動かすか
class Match(NamedTuple):
    policy: Optional[dict[str, Any]]
    other: Optional[dict[str, Any]]
    compared: int = 2
    lost: Optional[str] = None
    simulation: Optional[dict[str, Any]] = None
    single: bool = False

    def ready(self) -> bool:
        """
        動かす方策がそろっているかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        ready: bool
            比べる問いでは 2 つとも, 1 つだけを動かす問いではその方策があれば True
        """
        ready = self.policy is not None and (
            self.single or self.other is not None
        )

        return ready


def is_trial(attached: Optional[Attached], source: Source) -> bool:
    """
    方策を環境で動かして答える問いかを返す関数

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. 付いていなければ None
    source: Source
        答えの元にするもの

    Returns
    ----------
    trial: bool
        方策を学習し終えた実験があれば True
    """
    trial = (
        attached is not None
        and attached[0].theme is not None
        and source.policy
        and source.result is not None
    )

    return trial


def compares(attached: Optional[Attached]) -> bool:
    """
    前の方策と比べる問いかを返す関数

    Parameters
    ----------
    attached: Optional[Attached]
        方策の問題の付いたテーマと問い. 付いていなければ None

    Returns
    ----------
    compares: bool
        方策を引き継ぐ前の問いがあれば True
    """
    if attached is None or attached[0].theme is None:
        return False
    compares = previous_question(attached[0].theme, attached[1]) is not None

    return compares


def is_single(measured: Optional[Measured]) -> bool:
    """
    比べる前の方策が無く, 1 つだけを動かす問いかを返す関数

    Parameters
    ----------
    measured: Optional[Measured]
        方策を動かした結果か, その様子. 動かさない問いでは None

    Returns
    ----------
    single: bool
        1 つだけを動かすなら True
    """
    trials = measured.trials if measured else None
    single = bool(mapping(trials).get("single"))

    return single


def name_of(measured: Measured) -> str:
    """
    動かした結果の呼び方を返す関数

    Parameters
    ----------
    measured: Measured
        方策を動かした結果

    Returns
    ----------
    name: str
        1 つだけを動かしたときの呼び方か, 比べた環境の入った呼び方
    """
    place = mapping(measured.trials).get("environment")
    name = SINGLE_NAME if is_single(measured) else TRIALS_NAME.format(place)

    return name


def times_text(reply: Mapping[str, Any]) -> str:
    """
    方策を動かした回数の言い方を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    times: str
        「100 回」か, 2 つを動かしたときの「100 回ずつ」
    """
    episodes = mapping(reply.get("trials")).get("episodes")
    times = f"{episodes} 回" + ("ずつ" if reply.get("other") else "")

    return times


def wording_of(reply: Mapping[str, Any]) -> Wording:
    """
    動かした結果の, 測る項目の言い方を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    wording: Wording
        成功率か, 報酬の合計の平均の言い方
    """
    metrics = dicts(mapping(reply.get("measurement")).get("metrics"))
    success = bool(metrics) and metrics[0].get("name") == "success"
    wording = SUCCESS if success else REWARD

    return wording


def amount(value: float, wording: Wording) -> str:
    """
    値か差を, 画面に出す数にする関数

    Parameters
    ----------
    value: float
        値か差 (成功率は 0 から 1)
    wording: Wording
        測る項目の言い方

    Returns
    ----------
    shown: str
        成功率は 100 倍して小数点以下 1 桁まで, 報酬は有効数字 3 桁. 0 に丸まれば
        符号を付けない
    """
    shown = f"{value * 100:.1f}" if wording is SUCCESS else f"{value:.3g}"
    if "e" in shown:
        shown = f"{value:,.0f}"
    if "." in shown:
        shown = shown.rstrip("0").rstrip(".")
    shown = "0" if shown == "-0" else shown

    return shown


def answer_of(reply: Mapping[str, Any]) -> str:
    """
    動かした結果から, どちらの方策が良いかの値を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    answer: str
        first (新しい方策), second (前の方策), same, neither, unknown のどれか. 線と
        比べたときは, 差の幅が 0 をまたがないほう
    """
    found, gap = mapping(reply.get("answer")), mapping(reply.get("gap"))
    answer = text(found.get("answer")) or "unknown"
    low, high = gap.get("low"), gap.get("high")
    if found.get("kind") == "usable" and not gap.get("reason"):
        if low is not None and low > 0:
            answer = "first"
        elif high is not None and high < 0:
            answer = "second"

    return answer


def gap_sentence(reply: Mapping[str, Any]) -> str:
    """
    前の方策との差と, どちらが良いかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    sentence: str
        差と, 差の幅. 差を出せなければ, どちらが良いかだけ. 1 つだけを動かしたとき
        は空
    """
    if not reply.get("other"):
        return ""
    found, wording = answer_of(reply), wording_of(reply)
    gap = mapping(reply.get("gap"))
    value, low, high = (gap.get(key) for key in ("value", "low", "high"))
    if value is None or low is None or high is None:
        return POLICY_TEXTS.get(found, UNCLEAR_TEXT)
    size = amount(abs(value), wording)
    ending = GAP_ENDINGS.get(found, UNCLEAR_ENDING)
    if size == "0":
        even = POLICY_TEXTS.get(found, UNCLEAR_TEXT).rstrip("。")
        head = f"{EVEN_TEXT.format(wording.name)}、{even}"
    else:
        words = wording.words[0 if value > 0 else 1]
        head = GAP_TEXT.format(wording.name, size + wording.unit, words)
        head += ending
    width = WIDTH_TEXT.format(amount(low, wording), amount(high, wording))
    sentence = head + width

    return sentence


def measured_policies(
    reply: Mapping[str, Any],
) -> list[tuple[str, dict[str, Any]]]:
    """
    動かした方策の呼び方と, 測った結果を並べる関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    policies: list[tuple[str, dict[str, Any]]]
        呼び方と測った結果. でたらめに動く方策 (動かしたときだけ), 前の方策
        (比べたときだけ), 新しい方策の順
    """
    rival = random_measured(reply)
    new, other = mapping(reply.get("measurement")), mapping(reply.get("other"))
    policies = (
        [(OLD_POLICY, mapping(other.get("measurement"))), (NEW_POLICY, new)]
        if other
        else [(ONE_POLICY, new)]
    )
    if rival is not None:
        policies.insert(0, (RANDOM_POLICY, rival))

    return policies


def trial_rows(reply: Mapping[str, Any]) -> list[dict[str, str]]:
    """
    方策ごとの, 数と値の表の行を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    rows: list[dict[str, str]]
        name (方策の呼び方), count (成功した回数か, 報酬の平均に入れた回数), value
        (成功率か報酬). 並びは measured_policies と同じ
    """
    wording = wording_of(reply)
    rows = []
    for name, measured in measured_policies(reply):
        metric = next(iter(dicts(mapping(measured).get("metrics"))), {})
        value, count = metric.get("value"), metric.get("count") or 0
        if wording is SUCCESS and value is not None:
            count = round(value * count)
        shown = "出せません" if value is None else amount(value, wording)
        if wording is SUCCESS and value is not None:
            shown = f"{shown}%"
        rows.append({"name": name, "count": f"{count} 回", "value": shown})

    return rows


def count_sentence(reply: Mapping[str, Any]) -> str:
    """
    答えの下書きと根拠に入れる, 動かして数えた文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    sentence: str
        動かした回数と, 方策ごとの成功した回数か報酬
    """
    rows = {row["name"]: row for row in trial_rows(reply)}
    times, rated = times_text(reply), wording_of(reply) is SUCCESS
    rival, after = rows.get(RANDOM_POLICY), ""
    if rival is not None:
        after = (
            RANDOM_COUNT.format(rival["count"])
            if rated
            else RANDOM_REWARD.format(REWARD.name, rival["value"])
        )
    if ONE_POLICY in rows:
        # 報酬の合計の平均は, 前の文で伝えている
        won = f"、成功したのは {rows[ONE_POLICY]['count']}でした。"
        return f"{times}動かし" + (f"て{won}" if rated else "ました。") + after
    old, new = rows[OLD_POLICY], rows[NEW_POLICY]
    if rated:
        counts = [row["count"] for row in (new, old)]
        what = "成功したのは"
    else:
        # 数だけで終わるので, 続く言葉との間を空ける
        counts = [new["value"], f"{old['value']} "]
        what = f"{REWARD.name}は"
    sentence = (
        f"同じ環境で {times}動かして、{what}{NEW_POLICY}が {counts[0]}、"
        f"{OLD_POLICY}が {counts[1]}でした。{after}"
    )

    return sentence


def line_sentence(reply: Mapping[str, Any], line: Optional[float]) -> str:
    """
    新しい方策 (1 つだけを動かしたときは, その方策) の値を, 使ってよい線と比べた文を
    作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果
    line: Optional[float]
        使ってよい線. 書いていなければ None

    Returns
    ----------
    sentence: str
        値と幅と, 線に届いているか. 続けて, 段階が付けたほかの理由. 線と比べてい
        なければ, 値と幅だけ
    """
    wording = wording_of(reply)
    metrics = dicts(mapping(reply.get("measurement")).get("metrics"))
    metric = next(iter(metrics), {})
    value, low, high = (metric.get(key) for key in ("value", "low", "high"))
    reasons = [
        str(item)
        for item in mapping(reply.get("answer")).get("reasons") or []
        if item not in (REACHED, MISSED)
    ]
    if value is None or low is None or high is None:
        return "".join(reasons)
    unit = "%" if wording is SUCCESS else ""
    head = VALUE_TEXT.format(
        measured_policies(reply)[-1][0],
        wording.name,
        amount(value, wording) + unit,
        amount(low, wording),
        amount(high, wording) + unit,
    )
    if line is None or not is_lined(reply):
        return f"{head}です。"
    side = "reached" if low > line else "missed" if high < line else "unsure"
    if REACHED in (mapping(reply.get("answer")).get("reasons") or []):
        side = "reached"
    head += LINE_TEXT.format(amount(line, wording) + unit)
    sentence = head + LINE_ENDINGS[side] + "".join(reasons)

    return sentence


def is_lined(reply: Mapping[str, Any]) -> bool:
    """
    線と比べた結果かを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    lined: bool
        「使ってよいか」の答えが入っていれば True
    """
    lined = mapping(reply.get("answer")).get("kind") == "usable"

    return lined


def is_unchecked(
    source: Source, measured: Optional[Measured], asked: Asked
) -> Optional[bool]:
    """
    方策の問題で, 使ってよい線に届いているかを確かめていないかを返す関数

    Parameters
    ----------
    source: Source
        答えの元にするもの
    measured: Optional[Measured]
        方策を動かした結果. 動かさない問いでは None
    asked: Asked
        書きかけの問い方と線

    Returns
    ----------
    unchecked: Optional[bool]
        「使ってよいか」に線を書いてあり, 線と比べた結果が無ければ True. 方策の問題
        でなければ None
    """
    if not source.policy:
        return None
    reply = measured.reply if measured else None
    unchecked = (
        asked.kind == "usable"
        and asked.line is not None
        and not (reply is not None and is_lined(reply))
    )

    return unchecked


def trial_draft(measured: Measured, asked: Asked) -> str:
    """
    動かした結果から, 答えの下書きを作る関数

    Parameters
    ----------
    measured: Measured
        動かし終えた結果
    asked: Asked
        書きかけの問い方と線

    Returns
    ----------
    draft: str
        「どれにするか」では選ぶ方策, 「使ってよいか」では線と比べた結果, 「どうなっ
        ているか」ではどちらが良いと言えるかと, 数えた結果. 1 つだけを動かしたときは,
        どの問い方でもその方策の値
    """
    reply = mapping(measured.reply)
    texts = POLICY_HEADS if asked.kind == "choose" else POLICY_TEXTS
    head = texts.get(answer_of(reply), UNCLEAR_TEXT)
    if is_single(measured) or (asked.line is not None and is_lined(reply)):
        head = line_sentence(reply, asked.line)
    draft = head + count_sentence(reply)

    return draft


def unclear_text(reply: Mapping[str, Any]) -> tuple[str, str]:
    """
    動かしてもどちらが良いか分からないときの, 理由と次にすることの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        動かした結果

    Returns
    ----------
    texts: tuple[str, str]
        理由と, 次にすること. 途中で止めた回があるなど, 増やしても決まらない理由は
        学習・評価の段階の文をそのまま使う
    """
    trials, gap = mapping(reply.get("trials")), mapping(reply.get("gap"))
    reason = UNCLEAR.format(trials.get("episodes"))
    if trials.get("more_episodes"):
        return reason, MORE.format(trials["more_episodes"])
    low, high = gap.get("low"), gap.get("high")
    if low is None or high is None or low == high or gap.get("reason"):
        missing = mapping(reply.get("answer")).get("missing") or []
        return reason, "".join(str(item) for item in missing)
    wording, widest = wording_of(reply), max(abs(low), abs(high))
    # 範囲の欄には, 成功率も 0 から 1 の数で書く. 書いた範囲に差の幅が収まるように
    # 切り上げる
    digits = 3 if wording is SUCCESS else 2
    margin = f"{widest + 0.5 * 10**-digits:.{digits}f}"
    bound = BOUND.format(
        wording.name, amount(widest, wording), wording.unit, margin
    )
    texts = reason, bound

    return texts


def unlined_text(line: Optional[float]) -> tuple[str, str]:
    """
    線と比べられないときの, 理由と次にすることの文を作る関数

    Parameters
    ----------
    line: Optional[float]
        使ってよい線. 書いていなければ None

    Returns
    ----------
    texts: tuple[str, str]
        線が無いか, 成功率の線が 0 から 1 の数でないことと, 書き方
    """
    texts = (
        (NO_LINE, WRITE_LINE)
        if line is None
        else (RATE_LINE.format(METRIC_NAMES["success"]), WRITE_RATE)
    )

    return texts


def lined_choices(measured: Measured) -> Choices:
    """
    線と比べた結果から, 「使ってよいか」で選べる答えを決める関数

    数に表れない都合で控えめに答えることはあるが, 測った答えより良くは言えない

    Parameters
    ----------
    measured: Measured
        線と比べた結果

    Returns
    ----------
    choices: Choices
        選べる答えと, 言い切れない理由
    """
    reply = mapping(measured.reply)
    answer, trials = mapping(reply.get("answer")), mapping(reply.get("trials"))
    level = text(answer.get("level")) or "unknown"
    ground = ROWS_GROUND.format(name_of(measured), USABLE_NAMES[level])
    if level != "unknown":
        order = tuple(VERDICT_NAMES)
        verdicts = order[order.index(level) :]
        return Choices(verdicts, None, ground, False, level)
    missing = [str(item) for item in answer.get("missing") or []]
    following = "".join(missing)
    if trials.get("more_episodes"):
        following = MORE.format(trials["more_episodes"])
    elif missing == [WIDE_LINE]:
        following = RETRAIN
    undecided = {
        "reason": UNREACHED.format(times_text(reply)),
        "next": following,
        "path": None,
    }
    choices = Choices((), undecided, ground, False, None)

    return choices


def trial_choices(
    source: Source, method: Optional[str], measured: Measured, asked: Asked
) -> Choices:
    """
    方策を動かして比べる問いの, 選べる答えと言い切れない理由を決める関数

    「どれにするか」はどちらの方策が良いか, 「使ってよいか」は線に届いているかで決める.
    「どうなっているか」では, 結果を見た人が書く. 比べられない問いの「使ってよいか」は,
    線を確かめていないことを限界に残して, 人が選ぶ. 1 つだけを動かす問いでは, 動かさず
    に答えることも選べる

    Parameters
    ----------
    source: Source
        答えの元にするもの
    method: Optional[str]
        評価の測り方
    measured: Measured
        動かした結果か, その様子
    asked: Asked
        書きかけの問い方と線

    Returns
    ----------
    choices: Choices
        選べる答えと, 言い切れない理由
    """
    lost = measured.reason is not None and not measured.passing
    lining = asked.kind == "usable"
    single = is_single(measured)
    moving = mapping(measured.trials).get("state") in MOVING
    skipped = measured.reply is None and not moving and not measured.passing
    if asked.kind == "describe" or (lining and lost):
        return choices_of(source, method)
    if single and (skipped or not lining):
        return choices_of(source, method)
    undecided: dict[str, Optional[str]] = {"path": None}
    if measured.reply is None:
        words = (UNTRIED_ONE, TRY_ONE) if single else (UNTRIED, TRY_FIRST)
        undecided["reason"] = measured.reason or words[0]
        undecided["next"] = "" if measured.reason else words[1]
        return Choices((), undecided, "", False, None)
    if lining and is_lined(measured.reply):
        return lined_choices(measured)
    if not lining and answer_of(measured.reply) in POLICY_HEADS:
        return Choices((), None, "", False, None)
    undecided["reason"], undecided["next"] = (
        unlined_text(asked.line) if lining else unclear_text(measured.reply)
    )
    choices = Choices((), undecided, "", False, None)

    return choices


def trial_evidence(measured: Measured, problem: str) -> dict[str, Any]:
    """
    動かした結果を, 根拠の下書きにする関数

    Parameters
    ----------
    measured: Measured
        動かし終えた結果
    problem: str
        新しい方策を学習した問題

    Returns
    ----------
    evidence: dict[str, Any]
        根拠の下書き (形は measured_evidence と同じ)
    """
    reply = mapping(measured.reply)
    measurement = mapping(reply.get("measurement"))
    place = PLACE_TEXT.format(mapping(measured.trials).get("environment"))
    value = line_sentence(reply, None) if is_single(measured) else ""
    words = place + value + count_sentence(reply) + gap_sentence(reply)
    evidence = {
        "kind": "measurement",
        "id": measurement["id"],
        "problem": problem,
        "text": words[:MAX_TEXT_CHARS],
        "name": name_of(measured),
        "created_at": measurement.get("measured_at"),
        "path": None,
    }

    return evidence


def late_margin(question: Question, margin: Optional[float]) -> Optional[str]:
    """
    方策を動かし始めた後に, 気にしない差の範囲を足したか広げたかを調べる関数

    画面を開いただけで動かし始めた問いでは, 答えを確定するまで, 問いに残っている
    範囲が動かし始めたときのもの

    Parameters
    ----------
    question: Question
        テーマにある問い
    margin: Optional[float]
        今の範囲. 書いていなければ None

    Returns
    ----------
    limit: Optional[str]
        答えの限界に残す文. 足しても広げてもいなければ None
    """
    planned = question.started.margin if question.started else question.margin
    if margin is None or (planned is not None and margin <= planned):
        return None
    limit = LATE_MARGIN if planned is None else WIDER_MARGIN

    return limit


def trial_limits(measured: Measured) -> list[str]:
    """
    方策を動かして比べる問いで, 確定する答えの限界に必ず残す文を返す関数

    Parameters
    ----------
    measured: Measured
        動かした結果か, その様子

    Returns
    ----------
    limits: list[str]
        比べた環境と範囲の注意と, 学習・評価の段階が付けた限界. 比べ終えていなけれ
        ば, 比べていないこと (比べる前の方策が無ければ空)
    """
    if measured.reply is None:
        return [] if is_single(measured) else [NOT_TRIED]
    found = mapping(measured.reply.get("answer")).get("limits") or []
    noted = mapping(measured.trials).get("limits") or []
    limits = [str(limit) for limit in [*noted, *found]]

    return limits


def trials_view(
    state: str,
    asked: Asked,
    episodes: Optional[int] = None,
    copied: bool = True,
    record: Optional[Mapping[str, Any]] = None,
    single: bool = False,
) -> dict[str, Any]:
    """
    方策を動かした様子を, 画面に出す形にする関数

    Parameters
    ----------
    state: str
        none (比べられない), choose (どの環境で比べるかを選んでもらう前), confirm (環境
        を確かめてもらう前) か, 学習・評価の段階の値 (waiting, running, done, failed,
        stopped, interrupted)
    asked: Asked
        書きかけの問い方と線
    episodes: Optional[int] = None
        1 つの方策を動かす回数
    copied: bool = True
        環境のコピーが残っているか (無ければ, 今の環境をコピーしてから動かす)
    record: Optional[Mapping[str, Any]] = None
        学習・評価の段階の記録. 動かしていなければ None
    single: bool = False
        比べる前の方策が無く, 1 つだけを動かすか

    Returns
    ----------
    view: dict[str, Any]
        state, episodes, copied, single のほか, progress (方策ごとの, 動かし終えた回数),
        error (止まった理由), more (増やして測り直せる回数. 増やせなければ None).
        動かし終えたら, headline (差か値の文), count と value (表の見出し), rows
        (trial_rows の値), notes (数え方の注意). 動かし終えるまでは空. environment
        (比べる環境の呼び方), differs (新しい方策を学習した環境と中身が違うか),
        chosen (選んだ環境), confirmed (前の環境を確かめてあるか), simple (でたらめに
        動く方策も動かすか), limits (答えの限界に残す注意) は, Trials.read が埋める
    """
    record = record or {}
    reply = mapping(record.get("result"))
    roles = {
        item.get("role"): item.get("done")
        for item in dicts(record.get("progress"))
    }
    view: dict[str, Any] = {
        "state": state,
        "episodes": episodes,
        "copied": copied,
        "single": single,
        "progress": [
            {"name": name, "done": roles[role]}
            for name, role in (
                (OLD_POLICY, "other"),
                (ONE_POLICY if single else NEW_POLICY, "measurement"),
                (RANDOM_POLICY, "simple"),
            )
            if role in roles
        ],
        "error": text(record.get("error")),
        "more": None,
        "headline": "",
        "count": "",
        "value": "",
        "rows": [],
        "notes": [],
        "environment": "",
        "differs": False,
        "chosen": None,
        "confirmed": False,
        "simple": False,
        "limits": [],
    }
    if state != DONE:
        return view
    wording, trials = wording_of(reply), mapping(reply.get("trials"))
    notes = [
        str(note) if single else f"{name}: {note}"
        for name, found in measured_policies(reply)
        for note in found.get("notes") or []
    ]
    wins = trials.get("only_measurement"), trials.get("only_other")
    if None not in wins:
        notes.insert(0, WINS_TEXT.format(*wins))
    headline = gap_sentence(reply)
    if single or (asked.line is not None and is_lined(reply)):
        headline = line_sentence(reply, asked.line) + headline
    metric = next(
        iter(dicts(mapping(reply.get("measurement")).get("metrics"))), {}
    )
    widths = metric if single else mapping(reply.get("gap"))
    if widths.get("low") is not None:
        notes.append(WIDTH_NOTE)
    view.update(
        more=trials.get("more_episodes"),
        headline=headline,
        count=wording.counted,
        value=wording.name,
        rows=trial_rows(reply),
        notes=notes,
    )

    return view


def places_of(attached: Attached, match: Match) -> Places:
    """
    比べる環境と, 新しい方策を学習した環境が違うかを調べる関数

    Parameters
    ----------
    attached: Attached
        問題の付いたテーマと問い
    match: Match
        比べる 2 つ

    Returns
    ----------
    places: Places
        比べる環境

    Raises
    ----------
    ThemeError
        問いの評価が消えていれば 409
    """
    stored, question = attached
    used = used_evaluation(stored, question)
    if stored.theme is None or used is None:
        raise ThemeError(409, NOT_TRIAL)
    places = read_places(stored.theme, question, used, match.simulation or {})

    return places


def pick_evaluation(
    attached: Attached, match: Match, environment: Optional[str]
) -> Optional[Evaluation]:
    """
    選んだ環境で比べるための評価を返す関数

    Parameters
    ----------
    attached: Attached
        問題の付いたテーマと問い
    match: Match
        比べる 2 つ
    environment: Optional[str]
        previous か own. 選んでいなければ None

    Returns
    ----------
    evaluation: Optional[Evaluation]
        使う評価. 選んでいなければ None

    Raises
    ----------
    ThemeError
        選んだ環境のコピーが残っていないか, 選んだ後に学習し直して環境が同じに
        なっていれば 409
    """
    if environment is None:
        return None
    places = places_of(attached, match)
    stored, question = attached
    used = used_evaluation(stored, question)
    evaluation = places.base if places.differs else None
    if environment == OWN and places.differs and stored.theme and used:
        evaluation = own_evaluation(
            stored.theme, question, used, match.simulation or {}
        )
    if evaluation is None:
        raise ThemeError(409, NO_CHOICE)

    return evaluation


def is_settling(record: Mapping[str, Any]) -> bool:
    """
    全ての回を動かし終えていて, 答えだけを待っているところかを返す関数

    Parameters
    ----------
    record: Mapping[str, Any]
        学習・評価の段階の記録

    Returns
    ----------
    settling: bool
        動いていて, どの方策も回数がそろっていれば True
    """
    progress = dicts(record.get("progress"))
    settling = (
        record.get("status") in MOVING
        and bool(progress)
        and all(item.get("done") == item.get("total") for item in progress)
    )

    return settling


def without_line(record: Mapping[str, Any]) -> dict[str, Any]:
    """
    線を渡さずに動かした記録から, 「使ってよいか」の答えを外す関数

    線が無くても, 答えの限界に残す注意は学習・評価の段階から受け取るため, 問いを付け
    て頼んでいる

    Parameters
    ----------
    record: Mapping[str, Any]
        学習・評価の段階の記録

    Returns
    ----------
    found: dict[str, Any]
        答えに限界だけを残した記録. 動かし終えていなければ, そのまま
    """
    result = mapping(record.get("result"))
    if not result:
        return dict(record)
    limits = mapping(result.get("answer")).get("limits")
    found = {**record, "result": {**result, "answer": {"limits": limits}}}

    return found


class Trials:
    """動かす方策を決め, 学習・評価の段階に動かしてもらうもの"""

    def __init__(self, problems: ThemeProblems, store: ThemeStore):
        self.problems = problems
        self.store = store
        # 動かす中身の印から, 頼んだ記録の番号. 失敗したか人が止めたものを, 画面を
        # 開いただけで動かし直さないために覚える
        self.asked: dict[str, str] = {}

    async def match(
        self, attached: Optional[Attached], source: Source
    ) -> Optional[Match]:
        """
        方策を動かして答える問いなら, 動かす方策を返す関数

        Parameters
        ----------
        attached: Optional[Attached]
            問題の付いたテーマと問い. 付いていなければ None
        source: Source
            答えの元にするもの

        Returns
        ----------
        match: Optional[Match]
            動かす方策. 方策を動かして答える問いでなければ None

        Raises
        ----------
        StageError
            段階が答えない場合
        """
        if (
            attached is None
            or source.result is None
            or not is_trial(attached, source)
        ):
            return None
        stored, question = attached
        theme = stored.theme
        if theme is None:
            return None
        previous = previous_question(theme, question)
        simulation = await read_simulation(self.problems, source.result)
        seen, run = {source.result["id"]}, None
        if previous is not None:
            names = await self.problems.names()
            model = compared_model(theme, question, names)
            if model is not None:
                run = await read_run(self.problems, model.result)
                seen.add(model.result)
            if run is None:
                return Match(source.result, None, lost=LOST_OTHER)
        # 答えに使わなかった方策も, 同じ種で先に動かしていれば数える. 後の問いで動か
        # したものは, この方策を選ぶ前には見ていない
        used, latest = used_evaluation(stored, question), source.result["id"]
        options = (used and used.data and used.data.options) or {}
        tried = await run_in_threadpool(self.store.read_tried, stored.id)
        runs = [*tried.get(str(options.get("seed")), []), latest]
        seen.update(runs[: runs.index(latest)])
        # 評価を引き継いだ問いは, どれも同じ種で比べている
        for item in theme.questions if previous is not None else []:
            for past in item.conclusions:
                made = evidence_model(past.evidence, None, True)
                if item.evaluation == question.evaluation and made:
                    seen.add(made.result)
        match = Match(
            source.result,
            run,
            len(seen),
            simulation=simulation,
            single=previous is None,
        )

        return match

    def body(
        self, attached: Attached, match: Match, asked: Asked
    ) -> dict[str, Any]:
        """
        学習・評価の段階に, 方策を動かしてもらう内容を作る関数

        Parameters
        ----------
        attached: Attached
            問題の付いたテーマと問い
        match: Match
            比べる 2 つ (どちらもあるもの)
        asked: Asked
            書きかけの問い方と線

        Returns
        ----------
        body: dict[str, Any]
            evaluation, question, policy, other, simulator, compared, extended
        """
        stored, question = attached
        used = used_evaluation(stored, question)
        if used is None or used.data is None:
            raise ThemeError(409, NOT_TRIAL)
        shared = shared_evaluation(used)
        options = dict(used.data.options or {})
        if question.episodes is not None:
            options["episodes"] = question.episodes
        lined = (
            asked.kind == "usable"
            and asked.line is not None
            and used.fits_line(asked.line)
        )
        # 線と比べられるときのほかは, どちらが良いかを聞く. 1 つだけを動かすときは,
        # 線が無くても, 答えの限界に残す注意を受け取るために聞く
        content: dict[str, Any] = {
            "text": "新しい方策に替えるか",
            "kind": "choose",
        }
        if match.single or lined:
            name = ONE_POLICY if match.single else NEW_POLICY
            content = {"text": f"{name}を使ってよいか", "kind": "usable"}
        if lined:
            content["line"] = asked.line
        elif asked.kind == "choose" and not match.single:
            content["margin"] = asked.margin
        runs = [
            {key: run.get(key) for key in ("project_id", "run_id")}
            for run in (match.policy, match.other)
            if run is not None
        ]
        body = {
            "evaluation": {
                **shared,
                "data": {"source": used.data.source, "options": options},
            },
            "question": content,
            "policy": runs[0],
            "other": runs[1] if len(runs) > 1 else None,
            "simulator": used.simulated_at is not None,
            "compared": match.compared,
            "extended": question.episodes is not None,
        }

        return body

    def keys(self, body: Mapping[str, Any]) -> tuple[str, str]:
        """
        動かす中身の印と, でたらめに動く方策を動かすかだけが違う印を作る関数

        Parameters
        ----------
        body: Mapping[str, Any]
            body の値

        Returns
        ----------
        keys: tuple[str, str]
            線の値, 問い方, 気にしない差の範囲が違っても同じになる印. 初めが, 渡した
            中身のもの
        """
        content = {name: body[name] for name in body if name != "question"}
        lined = "line" in body["question"]
        own, rival = (
            sha256(
                json.dumps(
                    {**content, "simple": simple},
                    ensure_ascii=False,
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            for simple in (lined, not lined)
        )

        return own, rival

    async def begun(self, body: Mapping[str, Any]) -> Optional[dict[str, Any]]:
        """
        前に頼んだ記録のうち, 動いているか止まっているものを読む関数

        線を書いたか消したときは, でたらめに動く方策を動かすかだけが変わる. 学習した方策
        を動かしている間と, 止めたままの間は, 変わる前の記録を見せる

        Parameters
        ----------
        body: Mapping[str, Any]
            body の値

        Returns
        ----------
        record: Optional[dict[str, Any]]
            学習・評価の段階の記録. 無ければ None

        Raises
        ----------
        StageError
            段階が答えない場合
        """
        own, rival = self.keys(body)
        key = own if own in self.asked else rival
        if key not in self.asked:
            return None
        try:
            record = mapping(
                await self.problems.owner.get(
                    "train", f"{TRIALS_PATH}/{self.asked[key]}"
                )
            )
        except StageError as error:
            if error.status != 404:
                raise
            return None
        halted = record.get("status") in HALTED and (
            key == own
            or any(
                item.get("done") != item.get("total")
                for item in dicts(record.get("progress"))
                if item.get("role") != "simple"
            )
        )

        return record if halted or record.get("status") in MOVING else None

    async def read(
        self,
        attached: Attached,
        match: Match,
        asked: Asked,
        again: bool = False,
    ) -> Measured:
        """
        方策を動かした様子を読み, 終わっていれば答えを受け取る関数

        環境を確かめてもらうまでと, 違う環境のどちらで比べるかを選んでもらうまでは動か
        さない. その後は, 画面を開くと動かし始める. 失敗したか人が止めたものは, again が真のときだけ続きから動かす

        Parameters
        ----------
        attached: Attached
            問題の付いたテーマと問い
        match: Match
            比べる 2 つ
        asked: Asked
            書きかけの問い方と線
        again: bool = False
            止まっているものを動かすか

        Returns
        ----------
        measured: Measured
            動かした結果. 終わっていないか, 動かせなければ reply は None

        Raises
        ----------
        StageError
            段階が答えない場合
        """
        used = used_evaluation(*attached)
        copied, single = has_copy(used.data if used else None), match.single
        if not match.ready():
            view = trials_view(UNMATCHED, asked, None, copied)
            return Measured(None, match.lost, trials=view)
        body = self.body(attached, match, asked)
        options = body["evaluation"]["data"]["options"]
        episodes = options.get("episodes")
        places = places_of(attached, match)
        late = None if single else late_margin(attached[1], asked.margin)
        # 1 つだけを動かすときは, いつもその方策を学習した環境で動かすので, 選ばせない
        renewed = single and places.waits()
        # 学習・評価の段階は, 2 つを比べる前提で 3 つ目から伝える. 1 つだけを動かすときは,
        # 2 つ目から良いほうを選んだことになる
        second = single and match.compared == 2
        picked = SAME_STARTS.format(count=episodes, compared=match.compared)
        noted: dict[str, Any] = {
            "environment": OWN_NAME if renewed else places.name,
            "differs": places.differs and not single,
            "chosen": places.chosen,
            "confirmed": places.base.simulated_at is not None,
            "simple": "line" in body["question"],
            "limits": [
                *places.limits(single),
                *([late] if late else []),
                *([picked] if second else []),
            ],
        }

        def view_of(
            state: str, record: Optional[Mapping[str, Any]] = None
        ) -> dict[str, Any]:
            return (
                trials_view(state, asked, episodes, copied, record, single)
                | noted
            )

        if places.waits() or not body["simulator"]:
            chooses = places.waits() and not single
            view = view_of(UNCHOSEN if chooses else UNCONFIRMED)
            return Measured(None, trials=view)
        try:
            record = await self.ask(body, again)
        except StageError as error:
            if error.status is None:
                view = view_of(UNREAD)
                return Measured(None, NO_REPLY, passing=True, trials=view)
            view = view_of(UNMATCHED)
            reason = await self.refused_text(match, error)
            return Measured(None, reason, refused=True, trials=view)
        if "line" in body["question"]:
            record = careful_record(record)
        elif single:
            record = without_line(record)
        state = str(record.get("status"))
        view = view_of(state, record)
        reply = dict(mapping(record.get("result"))) if state == DONE else None
        if reply is not None and match.policy is not None:
            await run_in_threadpool(
                self.store.add_tried,
                attached[0].id,
                options.get("seed"),
                [match.policy["id"]],
            )
        measured = Measured(reply, trials=view)

        return measured

    async def ask(self, body: dict[str, Any], again: bool) -> dict[str, Any]:
        """
        学習・評価の段階に頼んで, 方策を動かした記録を受け取る関数

        Parameters
        ----------
        body: dict[str, Any]
            body の値
        again: bool
            止まっているものを動かすか

        Returns
        ----------
        record: dict[str, Any]
            学習・評価の段階の記録

        Raises
        ----------
        StageError
            段階が答えないか, 動かせないと断った場合
        """
        stages = self.problems.owner
        begun = None if again else await self.begun(body)
        if begun is not None:
            return begun
        # 同じ中身なら, 動かし直さずに前の結果が返る. 範囲だけを替えたときは, 前に
        # 動かした回から答えだけが決まる
        record = mapping(
            await stages.post("train", TRIALS_PATH, body, START_SECONDS)
        )
        waited = 0.0
        while is_settling(record) and waited < SETTLE_SECONDS:
            await asyncio.sleep(SETTLE_STEP)
            waited += SETTLE_STEP
            record = mapping(
                await stages.get("train", f"{TRIALS_PATH}/{record['id']}")
            )
        if is_identifier(record.get("id")):
            self.asked[self.keys(body)[0]] = record["id"]

        return record

    async def refused_text(self, match: Match, error: StageError) -> str:
        """
        方策を動かせない理由の文を作る関数

        Parameters
        ----------
        match: Match
            比べる 2 つ
        error: StageError
            学習・評価の段階の返事

        Returns
        ----------
        reason: str
            学習・評価の段階の文. 実験が消えていれば, どちらの方策のものか
        """
        if error.status != 404:
            return text(error.detail) or NO_REPLY
        if match.single:
            return LOST_ONE
        stages = self.problems.owner.for_request(self.problems.seconds)
        try:
            await stages.get(
                "train", f"{mapping(match.other)['path']}/simulation"
            )
        except StageError:
            return LOST_OTHER

        return LOST_NEW

    async def start(
        self,
        attached: Optional[Attached],
        match: Optional[Match],
        sent: TrialInput,
    ) -> None:
        """
        人が確かめたことを残し, 方策を動かし始める関数

        続きから動かすときも, 回数を増やして動かし直すときも同じ

        Parameters
        ----------
        attached: Optional[Attached]
            問題の付いたテーマと問い
        match: Optional[Match]
            比べる 2 つ
        sent: TrialInput
            環境を確かめたか, 回数を増やすか, どの環境で比べるかと, 書きかけの問い方

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            環境を確かめていなければ 400, 比べられない問いか, 動かせないか, 増やせ
            ないか, 選んだ環境で比べられなければ 409
        StageError
            段階が答えない場合
        """
        if attached is None or match is None or not match.ready():
            raise ThemeError(
                409, match.lost if match and match.lost else NOT_TRIAL
            )
        stored, question = attached
        asked = Asked(sent.kind, sent.line, sent.margin)
        places = places_of(attached, match)
        environment: Optional[str] = sent.environment
        if match.single:
            environment = OWN if places.waits() else None
        # 前に環境を確かめてあれば, 画面を開いたときに動き始めている
        opened = used_evaluation(stored, question)
        begun = (
            opened is not None
            and opened.simulated_at is not None
            and not places.waits()
        )
        used = pick_evaluation(attached, match, environment) or opened
        if used is None or (used.simulated_at is None and not sent.simulator):
            raise ThemeError(400, CONFIRM_FIRST)
        episodes = None
        if sent.more:
            measured = await self.read(attached, match, asked)
            episodes = mapping(measured.trials).get("more")
            if episodes is None:
                raise ThemeError(409, NO_MORE)
        if environment is not None:
            reused = places.fresh if environment == PREVIOUS else None
            names = await self.problems.names()
            inherited = (
                inherited_record(stored.theme, question, names)
                if stored.theme
                else None
            )
            stored = await run_in_threadpool(
                self.store.choose_environment,
                stored.id,
                question,
                used,
                reused,
                inherited,
            )
        if not has_copy(used.data):
            run = match.policy if match.single else match.other
            used = await self.copy_late(stored, used, mapping(run))
        stored = await self.keep(stored, used)
        stored = await run_in_threadpool(
            self.store.allow_trials,
            stored.id,
            question.id,
            episodes,
            question.margin if begun else sent.margin,
        )
        theme = stored.theme
        found = theme.question(question.id) if theme else None
        if found is None:
            raise ThemeError(409, NOT_TRIAL)
        await self.resume((stored, found), match, asked)

    async def resume(
        self, attached: Attached, match: Match, asked: Asked
    ) -> None:
        """
        環境を確かめたことを残した後に, 方策を動かし始める関数

        Parameters
        ----------
        attached: Attached
            問題の付いたテーマと問い
        match: Match
            動かす方策
        asked: Asked
            書きかけの問い方と線

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            動かせなければ 409
        StageError
            学習・評価の段階が答えない場合
        """
        measured = await self.read(attached, match, asked, again=True)
        if measured.passing:
            raise StageError("train")
        if measured.reason is not None:
            raise ThemeError(409, measured.reason)

    async def stop(
        self, attached: Optional[Attached], match: Optional[Match]
    ) -> None:
        """
        動いている方策を止める関数 (続きから動かせる)

        Parameters
        ----------
        attached: Optional[Attached]
            問題の付いたテーマと問い
        match: Optional[Match]
            比べる 2 つ

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            動いていなければ 409
        StageError
            学習・評価の段階が答えない場合
        """
        numbers = []
        if attached is not None and match is not None and match.ready():
            body = self.body(attached, match, Asked("choose", None, None))
            keys = self.keys(body)
            numbers = [self.asked[key] for key in keys if key in self.asked]
        if not numbers:
            raise ThemeError(409, NOT_MOVING)
        # 動き終えた記録は, 止めても変わらない
        for number in numbers:
            await self.problems.owner.post(
                "train", f"{TRIALS_PATH}/{number}/stop", {}
            )

    async def copy_late(
        self, stored: StoredTheme, used: Evaluation, run: Mapping[str, Any]
    ) -> Evaluation:
        """
        環境のコピーが残っていない実験に今の環境をコピーして, 評価に使う関数

        Parameters
        ----------
        stored: StoredTheme
            テーマ
        used: Evaluation
            問いが使う評価
        run: Mapping[str, Any]
            方策を学習した実験の場所

        Returns
        ----------
        evaluation: Evaluation
            実験の中のコピーを指すように替えた評価

        Raises
        ----------
        ThemeError
            コピーできなければ 409
        StageError
            学習・評価の段階が答えない場合
        """
        if used.data is None:
            raise ThemeError(409, NOT_TRIAL)
        place = await self.copy_run(run)
        data = used.data.model_copy(update={"source": place})
        changed = await run_in_threadpool(
            self.store.use_environment, stored.id, used, data
        )
        evaluation = changed.theme and changed.theme.evaluation(used.id)
        if not evaluation:
            raise ThemeError(409, NOT_TRIAL)

        return evaluation

    async def copy_run(self, run: Mapping[str, Any]) -> str:
        """
        環境のコピーが残っていない実験に, 今の環境をコピーする関数

        Parameters
        ----------
        run: Mapping[str, Any]
            方策を学習した実験の場所

        Returns
        ----------
        place: str
            実験の中のコピーの場所

        Raises
        ----------
        ThemeError
            コピーできなければ 409
        StageError
            学習・評価の段階が答えない場合
        """
        try:
            body = mapping(
                await self.problems.owner.call(
                    "POST",
                    "train",
                    f"{run['path']}/simulation",
                    params={"simulator": "true"},
                    timeout=COPY_SECONDS,
                )
            )
        except StageError as error:
            if error.status is None:
                raise
            raise ThemeError(409, text(error.detail) or NOT_COPIED) from error
        place = text(mapping(body.get("environment")).get("path"))
        if place is None:
            raise ThemeError(409, NOT_COPIED)

        return place

    async def keep(
        self, stored: StoredTheme, used: Optional[Evaluation]
    ) -> StoredTheme:
        """
        実験に残した環境のコピーを, テーマのフォルダに写す関数

        写しておけば, 前の実験を消しても同じ環境で比べられる

        Parameters
        ----------
        stored: StoredTheme
            テーマ
        used: Optional[Evaluation]
            問いが使う評価

        Returns
        ----------
        stored: StoredTheme
            テーマの中のコピーを指すように替えたテーマ. もう写してあるか, 写すもの
            が無ければそのまま

        Raises
        ----------
        ThemeError
            写せなければ 500, 写している間に評価が直されていれば 409
        """
        if used is None or not used.runs_policies() or not has_copy(used.data):
            return stored
        assert used.data is not None
        source = Path(used.data.source)
        if source.is_relative_to(stored.path.parent):
            return stored
        # 同じテーマの別の問いで方策を動かし始めると, 記録する前の写しが使われていない
        # ものとして消されるので, 記録し終えるまで待ってもらう
        async with self.problems.making[stored.id]:
            place = await self.place_copy(source, stored.id)
            data: EvaluationData = used.data.model_copy(
                update={"source": str(place)}
            )
            try:
                kept = await run_in_threadpool(
                    self.store.use_environment, stored.id, used, data
                )
            except ThemeError:
                await run_in_threadpool(self.store.drop_rows, stored.id, place)
                raise

        return kept

    async def place_copy(self, source: Path, theme_id: str) -> Path:
        """
        環境のコピーを, テーマのフォルダに写す関数

        Parameters
        ----------
        source: Path
            実験の中のコピーの場所
        theme_id: str
            テーマの識別子 (まだ無いテーマでは, 先に決めたもの)

        Returns
        ----------
        place: Path
            写した場所

        Raises
        ----------
        ThemeError
            写せなければ 500
        """
        place = self.store.rows_place(theme_id)
        try:
            await run_in_threadpool(copy_environment, source, place)
        except (OSError, ValueError) as error:
            raise ThemeError(500, NOT_KEPT) from error

        return place

    async def keep_answered(
        self, stored: StoredTheme, question_id: str
    ) -> StoredTheme:
        """
        答えを確定した後に, 方策を学習した環境をテーマのフォルダに写す関数

        写せなくても, 確定した答えはそのまま残す. 次の問いで動かし始めるときに,
        もう一度写す

        Parameters
        ----------
        stored: StoredTheme
            答えを確定したテーマ
        question_id: str
            答えを確定した問い

        Returns
        ----------
        stored: StoredTheme
            keep の値. 写せなければ, 渡されたテーマのまま
        """
        question = stored.theme and stored.theme.question(question_id)
        used = used_evaluation(stored, question) if question else None
        try:
            kept = await self.keep(stored, used)
        except ThemeError as error:
            LOGGER.warning(
                "テーマ %s に環境を写せません (状態 %s)",
                stored.id,
                error.status,
            )
            kept = stored

        return kept
