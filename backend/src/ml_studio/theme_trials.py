"""2 つの方策を同じ環境で動かした結果から, 問いに答えるモジュール

動かすのも数えるのも学習・評価の段階がする. ここは, 動かす 2 つと環境を決めて頼み,
返ってきた結果を画面に出す文と答えの下書きにする
"""

import asyncio
import json
import logging
from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path
from typing import Any, NamedTuple, Optional

from ml_quest import METRIC_NAMES, USABLE_NAMES
from ml_quest.conclusion import MISSED, REACHED, WIDE_LINE
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, dicts, is_identifier, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_environments import (
    OWN,
    PLACE_LIMITS,
    PREVIOUS,
    Places,
    own_evaluation,
    read_places,
)
from ml_studio.theme_models import (
    carried_model,
    evidence_model,
    previous_question,
)
from ml_studio.theme_policies import (
    copy_environment,
    has_copy,
    read_run,
    read_simulation,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    MAX_TEXT_CHARS,
    RATE_LINE,
    VERDICT_NAMES,
    WRITE_RATE,
    Evaluation,
    EvaluationData,
    Question,
    TrialInput,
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

# 動かした結果の呼び方 (「...から下書きを入れました」のように続ける)
TRIALS_NAME = "前の方策と同じ環境で動かした結果"

# 2 つの方策の呼び方
NEW_POLICY = "新しい方策"
OLD_POLICY = "前の方策"

# 比べられない理由の文
LOST_NEW = (
    "新しい方策を学習した実験が残っていないので、比べられません。学習し直すと比べ"
    "られます。"
)
LOST_OTHER = (
    "前の方策を学習した実験が残っていないので、比べられません。前の問題で学習し直して"
    "、前の問いの答えを確定し直すと比べられます。"
)
NO_REPLY = (
    "学習・評価の段階から返事がありませんでした。しばらくしてから、もう一度読んで"
    "ください。"
)
NOT_TRIAL = "この問いでは、方策を動かして比べられません。"
CONFIRM_FIRST = (
    "動かす前に、環境がシミュレータだけで動き、実機や本番のシステムにつながらない"
    "ことを確かめてください。"
)
NO_MORE = (
    "回数を増やせるのは、どちらが良いか分からなかったときの 1 度だけです。"
)
NOT_MOVING = "方策は今は動いていません。画面を開き直してください。"
NO_CHOICE = (
    "選んだ環境では比べられません。画面を開き直して、どちらの環境で比べるかを選び直して"
    "ください。"
)
NOT_KEPT = (
    "環境をテーマに残せませんでした。ディスクの空きと、テーマの保存場所に書き込めるか"
    "を確かめてください。"
)

# 「どれにするか」にまだ答えられない理由と, 次にすることの文
UNTRIED = "2 つの方策を、まだ同じ環境で動かし終えていません。"
TRY_FIRST = "動かし終えると、結果と答えの下書きが入ります。"
NO_LINE = "「使ってよい」と言える線が、まだ決まっていません。"
WRITE_LINE = "線を書くと、動かした結果と比べて答えを決められます。"
UNREACHED = (
    "{} 回ずつ動かしても、使ってよい線に届いているかは、まだ言い切れません。"
)
RETRAIN = (
    "値が線に近すぎて、回数を増やしても決まりません。もっと良い方策を学習してから、もう"
    "一度比べてください。"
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

# 方策の問題で, 線に届いているかを確かめずに「使ってよいか」に答えたときの限界の文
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
OTHER_TRIALS = (
    "前に答えを確定したときから、2 つの方策を動かした結果が変わりました。"
)
LOST_TRIALS = "前に 2 つの方策を動かした結果を、今は確かめられません。"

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
    "neither": "どちらの方策も、守る線を割っています。",
}
UNCLEAR_TEXT = "どちらが良いかは、まだ分かりません。"

# 差の文. 中身は順に, 測る項目の名前, 差, 高低の言い方
GAP_TEXT = "前の方策より、{}が {}{}なり"
EVEN_TEXT = "2 つの方策の{}は同じで"
GAP_ENDINGS = {
    "first": "、良くなりました",
    "second": "、悪くなりました",
    "same": "ましたが、気にしない範囲の差です",
    "neither": "ましたが、どちらも守る線を割っています",
}
UNCLEAR_ENDING = "ましたが、どちらが良いかはまだ分かりません"
WIDTH_TEXT = "（差の幅は {}〜{}）。"
# 線と比べた文. 中身は順に, 測る項目の名前, 値, 幅, 線
LINE_TEXT = "新しい方策の{}は {}（幅は {}〜{}）で、使ってよい線の {} に"
LINE_ENDINGS = {
    "reached": "届いています。",
    "missed": "届いていません。",
    "unsure": "届いているかは、まだ分かりません。",
}

# 比べた環境の文
PLACE_TEXT = "{}で動かしました。"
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


# 比べる 2 つの方策 (学習・評価の段階の中の場所). 無くて比べられなければ None で, lost
# に理由. compared は, 同じ始まりの状態で比べてきた方策の数, simulation は新しい方策を
# 学習した環境のコピー (学習・評価の段階の返事)
class Match(NamedTuple):
    policy: Optional[dict[str, Any]]
    other: Optional[dict[str, Any]]
    compared: int = 2
    lost: Optional[str] = None
    simulation: Optional[dict[str, Any]] = None


def is_trial(attached: Optional[Attached], source: Source) -> bool:
    """
    2 つの方策を同じ環境で動かして比べる問いかを返す関数

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. 付いていなければ None
    source: Source
        答えの元にするもの

    Returns
    ----------
    trial: bool
        方策を学習し終えた実験があり, 方策を引き継ぐ前の問いがあれば True
    """
    if attached is None or not source.policy or source.result is None:
        return False
    stored, question = attached
    trial = (
        stored.theme is not None
        and previous_question(stored.theme, question) is not None
    )

    return trial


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
        差と, 差の幅. 差を出せなければ, どちらが良いかだけ
    """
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
        (成功率か報酬). 前の方策が先
    """
    wording = wording_of(reply)
    rows = []
    for name, measured in (
        (OLD_POLICY, mapping(reply.get("other")).get("measurement")),
        (NEW_POLICY, reply.get("measurement")),
    ):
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
    old, new = trial_rows(reply)
    episodes = mapping(reply.get("trials")).get("episodes")
    if wording_of(reply) is SUCCESS:
        counts = [row["count"] for row in (new, old)]
        what = "成功したのは"
    else:
        # 数だけで終わるので, 続く言葉との間を空ける
        counts = [new["value"], f"{old['value']} "]
        what = f"{REWARD.name}は"
    sentence = (
        f"同じ環境で {episodes} 回ずつ動かして、{what}{NEW_POLICY}が {counts[0]}、"
        f"{OLD_POLICY}が {counts[1]}でした。"
    )

    return sentence


def line_sentence(reply: Mapping[str, Any], line: float) -> str:
    """
    新しい方策の値を, 使ってよい線と比べた文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        線と比べた結果
    line: float
        使ってよい線

    Returns
    ----------
    sentence: str
        値と幅と, 線に届いているか. 続けて, 段階が付けたほかの理由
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
    side = "reached" if low > line else "missed" if high < line else "unsure"
    if REACHED in (mapping(reply.get("answer")).get("reasons") or []):
        side = "reached"
    unit = "%" if wording is SUCCESS else ""
    numbers = [amount(item, wording) + unit for item in (value, high, line)]
    head = LINE_TEXT.format(
        wording.name, numbers[0], amount(low, wording), *numbers[1:]
    )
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
        ているか」ではどちらが良いと言えるかと, 数えた結果
    """
    reply = mapping(measured.reply)
    texts = POLICY_HEADS if asked.kind == "choose" else POLICY_TEXTS
    head = texts.get(answer_of(reply), UNCLEAR_TEXT)
    if asked.line is not None and is_lined(reply):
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


def lined_choices(reply: Mapping[str, Any]) -> Choices:
    """
    線と比べた結果から, 「使ってよいか」で選べる答えを決める関数

    数に表れない都合で控えめに答えることはあるが, 測った答えより良くは言えない

    Parameters
    ----------
    reply: Mapping[str, Any]
        線と比べた結果

    Returns
    ----------
    choices: Choices
        選べる答えと, 言い切れない理由
    """
    answer, trials = mapping(reply.get("answer")), mapping(reply.get("trials"))
    level = text(answer.get("level")) or "unknown"
    ground = ROWS_GROUND.format(TRIALS_NAME, USABLE_NAMES[level])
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
        "reason": UNREACHED.format(trials.get("episodes")),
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
    線を確かめていないことを限界に残して, 人が選ぶ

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
    if asked.kind == "describe" or (lining and lost):
        return choices_of(source, method)
    undecided: dict[str, Optional[str]] = {"path": None}
    if measured.reply is None:
        undecided["reason"] = measured.reason or UNTRIED
        undecided["next"] = "" if measured.reason else TRY_FIRST
        return Choices((), undecided, "", False, None)
    if lining and is_lined(measured.reply):
        return lined_choices(measured.reply)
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
    words = place + count_sentence(reply) + gap_sentence(reply)
    evidence = {
        "kind": "measurement",
        "id": measurement["id"],
        "problem": problem,
        "text": words[:MAX_TEXT_CHARS],
        "name": TRIALS_NAME,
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
        ば, 比べていないこと
    """
    if measured.reply is None:
        return [NOT_TRIED]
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

    Returns
    ----------
    view: dict[str, Any]
        state, episodes, copied のほか, progress (方策ごとの, 動かし終えた回数),
        error (止まった理由), more (増やして測り直せる回数. 増やせなければ None).
        動かし終えたら, headline (差の文), count と value (表の見出し), rows
        (trial_rows の値), notes (数え方の注意). 動かし終えるまでは空. environment
        (比べる環境の呼び方), differs (新しい方策を学習した環境と中身が違うか),
        chosen (選んだ環境), confirmed (前の環境を確かめてあるか), limits (答えの限
        界に残す注意) は, Trials.read が埋める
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
        "progress": [
            {"name": name, "done": roles[role]}
            for name, role in (
                (OLD_POLICY, "other"),
                (NEW_POLICY, "measurement"),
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
        "limits": [],
    }
    if state != DONE:
        return view
    wording, trials = wording_of(reply), mapping(reply.get("trials"))
    notes = [
        f"{name}: {note}"
        for name, found in (
            (OLD_POLICY, mapping(reply.get("other")).get("measurement")),
            (NEW_POLICY, reply.get("measurement")),
        )
        for note in mapping(found).get("notes") or []
    ]
    wins = trials.get("only_measurement"), trials.get("only_other")
    if None not in wins:
        notes.insert(0, WINS_TEXT.format(*wins))
    if mapping(reply.get("gap")).get("low") is not None:
        notes.append(WIDTH_NOTE)
    headline = gap_sentence(reply)
    if asked.line is not None and is_lined(reply):
        headline = line_sentence(reply, asked.line) + headline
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


class Trials:
    """比べる 2 つの方策を決め, 学習・評価の段階に動かしてもらうもの"""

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
        方策を動かして比べる問いなら, 比べる 2 つを返す関数

        Parameters
        ----------
        attached: Optional[Attached]
            問題の付いたテーマと問い. 付いていなければ None
        source: Source
            答えの元にするもの

        Returns
        ----------
        match: Optional[Match]
            比べる 2 つ. 方策を動かして比べる問いでなければ None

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
        previous = previous_question(theme, question) if theme else None
        if theme is None or previous is None:
            return None
        model = carried_model(previous, await self.problems.names(), True)
        simulation = await read_simulation(self.problems, source.result)
        run = await read_run(self.problems, model.result) if model else None
        if model is None or run is None:
            return Match(source.result, None, lost=LOST_OTHER)
        # 評価を引き継いだ問いは, どれも同じ種で比べている
        seen = {source.result["id"], model.result}
        for item in theme.questions:
            for past in item.conclusions:
                made = evidence_model(past.evidence, None, True)
                if item.evaluation == question.evaluation and made:
                    seen.add(made.result)
        match = Match(source.result, run, len(seen), simulation=simulation)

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
        # 線と比べられるときのほかは, どちらが良いかを聞く
        content: dict[str, Any] = {
            "text": "新しい方策に替えるか",
            "kind": "choose",
        }
        if (
            asked.kind == "usable"
            and asked.line is not None
            and used.fits_line(asked.line)
        ):
            content = {
                "text": "新しい方策を使ってよいか",
                "kind": "usable",
                "line": asked.line,
            }
        elif asked.kind == "choose":
            content["margin"] = asked.margin
        runs = [
            {key: (run or {}).get(key) for key in ("project_id", "run_id")}
            for run in (match.policy, match.other)
        ]
        body = {
            "evaluation": {
                **shared,
                "data": {"source": used.data.source, "options": options},
            },
            "question": content,
            "policy": runs[0],
            "other": runs[1],
            "simulator": used.simulated_at is not None,
            "compared": match.compared,
            "extended": question.episodes is not None,
        }

        return body

    def key(self, body: Mapping[str, Any]) -> str:
        """
        動かす中身の印を作る関数

        Parameters
        ----------
        body: Mapping[str, Any]
            body の値

        Returns
        ----------
        key: str
            問い方, 線, 気にしない差の範囲が違っても同じになる印
        """
        content = {name: body[name] for name in body if name != "question"}
        written = json.dumps(content, ensure_ascii=False, sort_keys=True)
        key = sha256(written.encode()).hexdigest()

        return key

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
        copied = has_copy(used.data if used else None)
        if match.policy is None or match.other is None:
            view = trials_view(UNMATCHED, asked, None, copied)
            return Measured(None, match.lost, trials=view)
        body = self.body(attached, match, asked)
        episodes = body["evaluation"]["data"]["options"].get("episodes")
        places = places_of(attached, match)
        late = late_margin(attached[1], asked.margin)
        noted: dict[str, Any] = {
            "environment": places.name,
            "differs": places.differs,
            "chosen": places.chosen,
            "confirmed": places.base.simulated_at is not None,
            "limits": [*places.limits(), *([late] if late else [])],
        }
        if places.waits() or not body["simulator"]:
            state = UNCHOSEN if places.waits() else UNCONFIRMED
            view = trials_view(state, asked, episodes, copied) | noted
            return Measured(None, trials=view)
        try:
            record = await self.ask(body, again)
        except StageError as error:
            if error.status is None:
                view = trials_view(UNREAD, asked, episodes, copied) | noted
                return Measured(None, NO_REPLY, passing=True, trials=view)
            view = trials_view(UNMATCHED, asked, episodes, copied) | noted
            reason = await self.refused_text(match, error)
            return Measured(None, reason, refused=True, trials=view)
        state = str(record.get("status"))
        view = trials_view(state, asked, episodes, copied, record) | noted
        reply = dict(mapping(record.get("result"))) if state == DONE else None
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
        stages, key = self.problems.owner, self.key(body)
        number = None if again else self.asked.get(key)
        if number is not None:
            try:
                record = mapping(
                    await stages.get("train", f"{TRIALS_PATH}/{number}")
                )
            except StageError as error:
                if error.status != 404:
                    raise
            else:
                if record.get("status") in (*MOVING, *HALTED):
                    return record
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
            self.asked[key] = record["id"]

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
        if attached is None or match is None or match.other is None:
            raise ThemeError(
                409, match.lost if match and match.lost else NOT_TRIAL
            )
        stored, question = attached
        asked = Asked(sent.kind, sent.line, sent.margin)
        places = places_of(attached, match)
        # 前に環境を確かめてあれば, 画面を開いたときに動き始めている
        opened = used_evaluation(stored, question)
        begun = (
            opened is not None
            and opened.simulated_at is not None
            and not places.waits()
        )
        used = pick_evaluation(attached, match, sent.environment) or opened
        if used is None or (used.simulated_at is None and not sent.simulator):
            raise ThemeError(400, CONFIRM_FIRST)
        episodes = None
        if sent.more:
            measured = await self.read(attached, match, asked)
            episodes = mapping(measured.trials).get("more")
            if episodes is None:
                raise ThemeError(409, NO_MORE)
        if sent.environment is not None:
            reused = places.fresh if sent.environment == PREVIOUS else None
            stored = await run_in_threadpool(
                self.store.choose_environment,
                stored.id,
                question,
                used,
                reused,
            )
        if not has_copy(used.data):
            used = await self.copy_late(stored, used, match.other)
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
        measured = await self.read((stored, found), match, asked, again=True)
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
        number = None
        if attached is not None and match is not None and match.other:
            body = self.body(attached, match, Asked("choose", None, None))
            number = self.asked.get(self.key(body))
        if number is None:
            raise ThemeError(409, NOT_MOVING)
        await self.problems.owner.post(
            "train", f"{TRIALS_PATH}/{number}/stop", {}
        )

    async def copy_late(
        self, stored: StoredTheme, used: Evaluation, run: Mapping[str, Any]
    ) -> Evaluation:
        """
        環境のコピーが残っていない前の方策の実験に, 今の環境をコピーする関数

        Parameters
        ----------
        stored: StoredTheme
            テーマ
        used: Evaluation
            問いが使う評価
        run: Mapping[str, Any]
            前の方策を学習した実験の場所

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
            raise ThemeError(409, text(error.detail) or LOST_OTHER) from error
        place = text(mapping(body.get("environment")).get("path"))
        if place is None or used.data is None:
            raise ThemeError(409, LOST_OTHER)
        data = used.data.model_copy(update={"source": place})
        changed = await run_in_threadpool(
            self.store.use_environment, stored.id, used, data
        )
        evaluation = changed.theme and changed.theme.evaluation(used.id)
        if not evaluation:
            raise ThemeError(409, NOT_TRIAL)

        return evaluation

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
        place = self.store.rows_place(stored.id)
        try:
            await run_in_threadpool(copy_environment, source, place)
        except (OSError, ValueError) as error:
            raise ThemeError(500, NOT_KEPT) from error
        data: EvaluationData = used.data.model_copy(
            update={"source": str(place)}
        )
        kept = await run_in_threadpool(
            self.store.use_environment, stored.id, used, data
        )

        return kept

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
