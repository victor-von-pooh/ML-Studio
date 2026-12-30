"""
学習に使っていない新しい期間で測った結果を, 読んで分かる文にするモジュール

「時間とともに進むデータ」の評価では, 行を取り分けておく代わりに, どちらのモデルも
学習に使っていない期間を推論の段階が選んで測る. どの期間で, どれだけの予測を測った
かと, その期間で測ったために気を付けることと, 期間が短いときにいつ頃まで待てばよい
かを, ここで文にする. 何を測るかは theme_current に書いてある
"""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Optional

from ml_quest.verdict import MIN_METRIC_ROWS

from ml_studio.theme_drafts import mapping
from ml_studio.theme_records import Evaluation

# 新しい期間で測る評価の測り方
PERIOD_METHOD = "moving"

# 1 週間と 1 年の日数
WEEK_DAYS = 7
YEAR_DAYS = 365

# 足した列の名前を, 初めのいくつまで出すか
SHOWN_COLUMNS = 3

# 測った結果の呼び方. 前のモデルを測れなかったときは, 同じ期間で比べたように書か
# ない
COMPARED_PERIOD = "前のモデルと同じ期間で測った結果"
ALONE_PERIOD = "学習に使っていない期間で測った結果"

# 何で測ったかの文. 初めの {} から順に, 期間の最初と最後, 期間の長さ, 系列の数.
# 2 つのモデルを測れたとき, 新しいモデルだけを測れたとき, 1 つ目の問いの順
BOTH_LEAD = (
    "{} から {} までの {}に出した予測{}で測りました。どちらのモデルも学習に"
    "使っていない期間です。"
)
NEW_LEAD = (
    "新しいモデルは、{} から {} までの {}に出した予測{}で測りました。学習に"
    "使っていない期間です。"
)
FIRST_LEAD = (
    "{} から {} までの {}に出した予測{}で測りました。モデルが学習に使っていない"
    "期間です。"
)
SERIES = "（{:,} 系列）"

# 測った期間から分かる, 答えの限界の文. 初めの 2 つは期間の長さで選ぶ
ONE_SEASON = (
    "測ったのは {} から {} までの {}だけなので、ほかの季節や行事の時期でも同じ"
    "とは限りません。"
)
WHOLE_YEAR = (
    "測ったのは {} から {} までの {}です。この先も同じとは限りません。"
)
LEARNED_UNTIL = (
    "学習に使ったのは、前のモデルが {} まで、新しいモデルが {} までのデータ"
    "です。差には、その違いも入っています。"
)
SEEN_PERIOD = (
    "この期間は、{}の学習の結果で見たテスト用の期間と重なります。その数を見ながら"
    "何度も作り直したときは、実際より良く見えることがあります。"
)
ADDED_COLUMNS = (
    "足した列（{}）に、予測を出す日にはまだ分からない値が入っていないかを"
    "確かめてください。入っていると、実際に使うときより良く測れます。"
)

# 期間が短くて言い切れないときの, いつ頃まで待てばよいかの文
WAIT = (
    "モデルを学習し直さずに、{} ごろまでの新しい行をこの問題のデータに足すと、"
    "{}分で測り直せます。学習し直すと、測れる期間は短くなります。"
)

# 測った期間が短くて言い切れないことの文 (推論の段階が答えの限界に書く文と同じ)
SHORT_PERIOD = (
    "測った期間が {}分と短いので、90% 信頼区間は目安です。言い切るには {}分以上必要"
    "です。"
)

# 今のやり方と簡単なやり方の値が, 2 つのモデルと違う期間のものであることの文
OTHER_PERIOD = "この値は、{} から {} までの {}で測ったものです。"

# 前のモデルと比べられないときの文. 初めは「どれにするか」を言い切れない理由, 次は
# 答えの限界に残す文 (どちらも理由が続く)
UNDECIDED_PERIOD = "前のモデルと同じ期間で比べられていません。"
UNCOMPARED_PERIOD = "前のモデルと同じ期間では比べていません。{}"

# 測れないまま線を書いたときに, 限界の下書きに入れる文
UNVERIFIED_PERIOD = (
    "使ってよい線に届いているかは、新しい期間では確かめていません。"
)

# 簡単なやり方よりはっきり良いと言えないときと, 比べられないときの文
EVEN_PERIOD = (
    "ただし、簡単なやり方（{}）よりはっきり良いとは言えません。モデルを良くする"
    "か、新しい日付のデータが増えてから測り直すと、はっきりすることがあります。"
)
UNKNOWN_PERIOD = "ただし、簡単なやり方と同じ期間で比べられていません。{}"

# 推論の結果の判定が「失敗」なのに, 測った答えが「使ってよい」になるときの文. 1 つ目
# には判定, 2 つ目には推論の結果の数, 3 つ目には測った項目が入る
RED_PERIOD = (
    "推論の結果の判定は「{}」です。{}この答えは、学習に使っていない新しい期間で"
    "測った {} で決めているので、判定と食い違っています。測った時期や項目が違うと、"
    "こうなることがあります。推論に使ったデータのほうが、これから使うデータに近けれ"
    "ば、推論の結果も見て決めてください。"
)

# 推論の段階の理由の中の, 渡したデータの呼び方と, 画面での言い方
SENT_DATA, THIS_DATA = "渡されたデータ", "この問題のデータ"


def is_moving(evaluation: Optional[Evaluation]) -> bool:
    """
    新しい期間で測る評価かを返す関数

    Parameters
    ----------
    evaluation: Optional[Evaluation]
        評価. 無ければ None

    Returns
    ----------
    moving: bool
        「時間とともに進むデータ」で測る評価なら True
    """
    return evaluation is not None and evaluation.method == PERIOD_METHOD


def shared_period(reply: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
    """
    前のモデルとの差を求めた期間を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    period: Optional[Mapping[str, Any]]
        gap の period. 前のモデルと比べられないか, 期間で測った結果でなければ
        None
    """
    period = mapping(mapping(reply.get("gap")).get("period")) or None

    return period


def alone_period(measurement: Any) -> Optional[Mapping[str, Any]]:
    """
    1 つのモデルかやり方を測った期間を返す関数

    Parameters
    ----------
    measurement: Any
        測った結果

    Returns
    ----------
    period: Optional[Mapping[str, Any]]
        subject の period. 期間で測った結果でなければ None
    """
    subject = mapping(mapping(measurement).get("subject"))
    period = mapping(subject.get("period")) or None

    return period


def period_of(reply: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
    """
    測った期間を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    period: Optional[Mapping[str, Any]]
        2 つのモデルの差を求めた期間. 前のモデルと比べられなければ, 測ったモデルの
        期間. 期間で測った結果でなければ None
    """
    period = shared_period(reply) or alone_period(reply.get("measurement"))

    return period


def time_texts(times: Sequence[str]) -> list[str]:
    """
    時刻を, 画面に出す形にする関数

    Parameters
    ----------
    times: Sequence[str]
        ISO の形の時刻

    Returns
    ----------
    shown: list[str]
        「2026-08-04」の形. 0 時でないものが 1 つでもあれば, 全てを
        「2026-08-04 10:00」の形にする
    """
    found = [datetime.fromisoformat(item) for item in times]
    daily = all((item.hour, item.minute) == (0, 0) for item in found)
    form = "%Y-%m-%d" if daily else "%Y-%m-%d %H:%M"
    shown = [item.strftime(form) for item in found]

    return shown


def days_text(days: int) -> str:
    """
    日数を, 期間の長さの文字にする関数

    Parameters
    ----------
    days: int
        日数

    Returns
    ----------
    span: str
        「16 週間」の形. 週で割り切れなければ「20 日間」の形
    """
    weeks, rest = divmod(days, WEEK_DAYS)
    span = f"{days:,} 日間" if rest else f"{weeks:,} 週間"

    return span


def short_text(blocks: int, days: int) -> str:
    """
    測った期間が短く, 言い切れないことの文を作る関数

    推論の段階が答えの限界に書く文と同じ

    Parameters
    ----------
    blocks: int
        測れたまとまりの数
    days: int
        1 つのまとまりの日数

    Returns
    ----------
    limit: str
        文
    """
    limit = SHORT_PERIOD.format(
        days_text(blocks * days), days_text(MIN_METRIC_ROWS * days)
    )

    return limit


def range_texts(period: Mapping[str, Any]) -> list[str]:
    """
    期間の最初と最後と長さを文字にする関数

    Parameters
    ----------
    period: Mapping[str, Any]
        測った期間

    Returns
    ----------
    shown: list[str]
        最初, 最後, 長さの順の文字
    """
    shown = [
        *time_texts([period["start"], period["end"]]),
        days_text(period["blocks"] * period["days"]),
    ]

    return shown


def lead_text(reply: Mapping[str, Any]) -> str:
    """
    どの期間の予測で測ったかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        期間で測った, 測る API の返事

    Returns
    ----------
    sentence: str
        期間の最初と最後と長さと, 系列の数 (1 つだけなら書かない)
    """
    period = period_of(reply) or {}
    count = mapping(period.get("series")).get("count", 1)
    words = NEW_LEAD if shared_period(reply) is None else BOTH_LEAD
    if reply.get("first"):
        words = FIRST_LEAD
    sentence = words.format(
        *range_texts(period), SERIES.format(count) if count > 1 else ""
    )

    return sentence


def wait_text(reply: Mapping[str, Any]) -> str:
    """
    期間が短いときに, いつ頃まで待てば足りるかの文を作る関数

    学習し直すと, 学習に使った分だけ測れる期間が短くなる. 待っている間は, 同じモデ
    ルのまま, 新しい日付の行だけを足してもらう

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    sentence: str
        足りるようになる日と, 次にすること. 期間で測った結果でないか, もう足りて
        いれば空
    """
    period = period_of(reply)
    short = 0 if period is None else MIN_METRIC_ROWS - period["blocks"]
    if period is None or short <= 0:
        return ""
    # 最後の予測の正解がそろうまでに, あと 1 まとまり分の日が要る
    last = datetime.fromisoformat(period["end"]).date()
    ready = last + timedelta(days=(short + 1) * period["days"])
    needed = days_text(MIN_METRIC_ROWS * period["days"])
    sentence = WAIT.format(ready.isoformat(), needed)

    return sentence


def is_open(answer: Mapping[str, Any]) -> bool:
    """
    期間が延びれば変わるかもしれない答えかを返す関数

    Parameters
    ----------
    answer: Mapping[str, Any]
        測る API の answer. 答えを求めていなければ空

    Returns
    ----------
    is_open: bool
        使えないと言い切れたときは False. まだ分からないときも, 待つ文は言い切れ
        ない理由の後に出すので False
    """
    level = answer.get("level") or answer.get("answer")

    return level not in ("bad", "unknown")


def period_notes(reply: Mapping[str, Any]) -> list[str]:
    """
    期間で測ったために気を付けることの文を集める関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事. added があれば, 前の問題のデータに無い列の名前

    Returns
    ----------
    notes: list[str]
        いつ頃まで待てばよいか, 測った期間, 2 つのモデルの学習の時期の違い, テスト
        用の期間との重なり, 足した列の順の文. 期間で測った結果でなければ空
    """
    period = period_of(reply)
    if period is None:
        return []
    waits = wait_text(reply) if is_open(mapping(reply.get("answer"))) else ""
    notes = [waits] if waits else []
    whole = period["blocks"] * period["days"] >= YEAR_DAYS
    words = WHOLE_YEAR if whole else ONE_SEASON
    notes.append(words.format(*range_texts(period)))
    if shared_period(reply) is not None:
        until = period["learned_until"]
        ends = time_texts([until["other"], until["measurement"]])
        if ends[0] != ends[1]:
            notes.append(LEARNED_UNTIL.format(*ends))
    name = "このモデル" if reply.get("first") else "新しいモデル"
    notes.append(SEEN_PERIOD.format(name))
    names = list(reply.get("added") or [])
    if names:
        shown = "、".join(names[:SHOWN_COLUMNS])
        more = " など" if len(names) > SHOWN_COLUMNS else ""
        notes.append(ADDED_COLUMNS.format(shown + more))

    return notes


def rival_note(reply: Mapping[str, Any], measurement: Any) -> str:
    """
    今のやり方か簡単なやり方を, 2 つのモデルと違う期間で測ったことの文を作る関数

    前のモデルのほうが後まで学習していると, 2 つのモデルを比べる期間は, 新しいモデ
    ルだけで測れる期間より短くなる

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    measurement: Any
        やり方を測った結果

    Returns
    ----------
    note: str
        測った期間の文. 同じ期間か, 期間で測った結果でなければ空
    """
    shared, alone = shared_period(reply), alone_period(measurement)
    if shared is None or alone is None:
        return ""
    ends = [(item["start"], item["end"]) for item in (shared, alone)]
    if ends[0] == ends[1]:
        return ""
    note = OTHER_PERIOD.format(*range_texts(alone))

    return note


def screen_reason(reason: Optional[str]) -> Optional[str]:
    """
    測れない理由の, 渡したデータの呼び方を, 画面での言い方に替える関数

    Parameters
    ----------
    reason: Optional[str]
        推論の段階の理由. 無ければ None

    Returns
    ----------
    shown: Optional[str]
        「渡されたデータ」を「この問題のデータ」にした文
    """
    shown = reason and reason.replace(SENT_DATA, THIS_DATA)

    return shown
