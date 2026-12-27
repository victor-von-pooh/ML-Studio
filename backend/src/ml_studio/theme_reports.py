"""
前のモデルと同じ行で測った結果を, 読んで分かる文と表にするモジュール

数と幅の計算, 「使ってよいか」の答えは推論の段階が返したものをそのまま使い, ここ
では言い方だけを決める. 答えを確定する画面, 答えの下書き, 根拠に残す文は, どれも
ここの文を使う

並べて見せる数は, 同じ件にそろえた値だけにする. 前のモデルは, 差 (gap) に入って
いる値を使う. 前のモデルを測れた全ての件の値 (other) は, 件が違うと差の向きと
逆に読めることがある
"""

import math
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple, Optional

from ml_quest import METRIC_NAMES, Interval
from ml_quest.conclusion import (
    BETTER,
    difference_side,
    measured_limits,
    side_of,
)
from ml_quest.verdict import KIND_SHORT_NAMES

from ml_studio.theme_drafts import UNTESTED_ENDING, mapping
from ml_studio.theme_records import MAX_TEXT_CHARS
from ml_studio.theme_results import gap_reasons

# 当たった件の割合の指標. 差を「100 件あたり何件」と言い換える
HIT_METRICS = ("accuracy", "acc")

# 割合の指標の形 (0 から 1 の値で, 高い・低いと言う)
RATE_FORM = "rate"

# 割合の小数の桁の数と, ほかの指標の有効数字の桁の数. 差は, 0 に見えないように
# EXTRA_DECIMALS 桁まで足す
RATE_DECIMALS = 3
SIGNIFICANT_DIGITS = 3
EXTRA_DECIMALS = 6

# 比べるものの呼び方
NEW_NAME = "新しいモデル"
PREVIOUS_NAME = "前のモデル"
CURRENT_NAME = KIND_SHORT_NAMES["current"]
SIMPLE_NAME = "簡単なやり方"

# 測った行の数の文
UNUSED_ROWS = (
    "どのモデルも学習に使っていない、評価用の同じ {} 行で測りました。"
)
SAME_ROWS = "評価用に取り分けた、同じ {} 行で測りました。"
NEW_ROWS = "新しいモデルは、評価用に取り分けた {} 行で測りました。"
LEARNED_ROWS = (
    "評価用に取り分けた {} 行のうち、新しいモデルが学習に使った {} 行を除いた "
    "{} 行で測りました。"
)
COUNTLESS_ROWS = "評価用に取り分けた、同じ行で測りました。"

# 前のモデルと比べられないときの, 答えに残す文と限界に残す文 (どちらも理由が
# 続く). 比べた件が違うときの文
NO_GAP = "前のモデルとは比べられませんでした。{}"
UNCOMPARED = "前のモデルと同じ行では比べていません。{}"
PREVIOUS_LEARNED = (
    "前のモデルが学習に使った {} 行は、前のモデルとの比較に入れていません。"
)
PAIRED_ROWS = (
    "両方のモデルで測れた行での値です。同じ行での新しいモデルの値は {} です。"
)

# 差の文. 「100 件あたり」で言う指標と, 項目の名前で言う指標
HIT_GOOD = "前のモデルより、100 件あたり {} 件多く当たります"
HIT_BAD = "前のモデルより、当たる件が 100 件あたり {} 件少なくなりました"
HIT_MOVED = "前のモデルより、当たった件が 100 件あたり {} 件{}なりました"
HIT_SAME = "前のモデルと、当たった件の数が同じでした"
METRIC_GOOD = "前のモデルより、{} が {} {}なり、良くなりました"
METRIC_BAD = "前のモデルより、{} が {} {}なり、悪くなりました"
METRIC_MOVED = "前のモデルより、{} が {} {}なりました"
METRIC_SAME = "前のモデルと、{} が同じでした"
CLEAR_WIDTH = "（差の幅は {}）。"
UNSURE_WIDTH = (
    "。ただし差の幅は「{}」から「{}」までなので、{}とはまだ言えません。"
)
SAME_WIDTH = "。差の幅は「{}」から「{}」までです。"

# 「どれにするか」の答えの, 初めの文 (first は新しいモデル, second は前のモデル)
CHOICE_HEADS = {
    "first": "新しいモデルを選びます。",
    "second": "前のモデルのままにします。",
    "same": "どちらを選んでも変わりません。",
    "neither": "どちらも選べません。",
}

# 守る線の文 (side_of の値ごと)
GUARD_TEXTS = {
    "reached": "守る線（{}）を守れています。新しいモデルの値は {}です。",
    "missed": "守る線（{}）を守れていません。新しいモデルの値は {}です。",
    "unsure": (
        "守る線（{}）を守れているかは、まだはっきりしません。新しいモデルの"
        "値は {}です。"
    ),
}
UNKNOWN_GUARD = "守る線（{}）を確かめられません。{}"

# 幅の決め方の文
WIDTH_NOTE = "幅は 90% 信頼区間です。"


# 差を言うときの語. more は値が大きいとき, less は小さいとき (「高く」と「高い」の
# ように, 文の途中と終わりで形が違う)
class Words(NamedTuple):
    more: str
    more_end: str
    less: str
    less_end: str


HIT_WORDS = Words("多く", "多い", "少なく", "少ない")
RATE_WORDS = Words("高く", "高い", "低く", "低い")
SIZE_WORDS = Words("大きく", "大きい", "小さく", "小さい")


def shown_metric(name: str) -> str:
    """
    指標の画面の名前を返す関数

    Parameters
    ----------
    name: str
        指標の名前

    Returns
    ----------
    shown: str
        ML-Quest の名前の表の語. 表に無ければそのまま
    """
    shown: str = METRIC_NAMES.get(name, name)

    return shown


def decimals_of(values: Sequence[float], form: str) -> int:
    """
    並べて見せる値の, 小数の桁の数を決める関数

    Parameters
    ----------
    values: Sequence[float]
        並べて見せる値
    form: str
        指標の形 (rate, ratio, root)

    Returns
    ----------
    decimals: int
        割合は RATE_DECIMALS. ほかは, 最も大きい値の有効数字が
        SIGNIFICANT_DIGITS 桁になる数 (整数の桁は丸めない)
    """
    largest = max((abs(value) for value in values), default=0.0)
    if form == RATE_FORM or largest == 0:
        return RATE_DECIMALS
    decimals = max(SIGNIFICANT_DIGITS - 1 - math.floor(math.log10(largest)), 0)

    return decimals


def amount_texts(values: Sequence[float], decimals: int) -> list[str]:
    """
    差の大きさを, 0 や同じ数に見えない桁で文字にする関数

    Parameters
    ----------
    values: Sequence[float]
        差と, 差の幅の両端 (符号は見ない)
    decimals: int
        初めに試す小数の桁の数

    Returns
    ----------
    shown: list[str]
        values と同じ順の文字. 0 でない値が 0 に見えるか, 違う値が全て同じに
        見える間は桁を足す
    """
    sizes = [abs(value) for value in values]
    shown: list[str] = []
    for digits in range(decimals, decimals + EXTRA_DECIMALS + 1):
        shown = [f"{size:,.{digits}f}" for size in sizes]
        blank = f"{0:.{digits}f}"
        hidden = any(
            size > 0 and words == blank
            for size, words in zip(sizes, shown, strict=True)
        )
        if not hidden and (len(set(shown)) > 1 or len(set(sizes)) == 1):
            break
    shown = [
        "0" if size == 0 else words
        for size, words in zip(sizes, shown, strict=True)
    ]

    return shown


def value_text(entry: Mapping[str, Any]) -> tuple[str, Optional[str]]:
    """
    測った値と幅を文字にする関数

    Parameters
    ----------
    entry: Mapping[str, Any]
        測った結果の項目 (name, form, value, low, high). value は None でない

    Returns
    ----------
    shown: tuple[str, Optional[str]]
        値と, 「下の端〜上の端」. 幅が無ければ None
    """
    value, low, high = entry["value"], entry.get("low"), entry.get("high")
    ends = [] if low is None or high is None else [low, high]
    decimals = decimals_of([value, *ends], entry["form"])
    first, *widths = [f"{number:,.{decimals}f}" for number in (value, *ends)]
    shown = first, "〜".join(widths) or None

    return shown


def value_with_width(entry: Mapping[str, Any]) -> str:
    """
    測った値と幅を, 文の中に書く形にする関数

    Parameters
    ----------
    entry: Mapping[str, Any]
        測った結果の項目 (value は None でない)

    Returns
    ----------
    words: str
        「0.842（0.807〜0.873）」の形. 幅が無ければ値だけで, 後ろの語との
        間を 1 字空ける
    """
    value, width = value_text(entry)
    words = f"{value}（{width}）" if width else f"{value} "

    return words


def difference_words(metric: Mapping[str, Any]) -> Words:
    """
    指標の差を言うときの語を返す関数

    Parameters
    ----------
    metric: Mapping[str, Any]
        測った結果の主な項目 (name と form)

    Returns
    ----------
    words: Words
        当たった件は多い・少ない, 割合は高い・低い, ほかは大きい・小さい
    """
    words = SIZE_WORDS
    if metric["name"] in HIT_METRICS:
        words = HIT_WORDS
    elif metric["form"] == RATE_FORM:
        words = RATE_WORDS

    return words


def edge_texts(
    ends: Sequence[float], amounts: Sequence[str], words: Words, unit: str
) -> list[str]:
    """
    差の幅の両端を, 向きの分かる言い方にする関数

    Parameters
    ----------
    ends: Sequence[float]
        差の幅の両端
    amounts: Sequence[str]
        ends と同じ順の, 大きさの文字
    words: Words
        差を言うときの語
    unit: str
        大きさの後に付ける語 (「 件」か空白)

    Returns
    ----------
    shown: list[str]
        「3 件少ない」の形. 0 の端は「差が無い」
    """
    shown = [
        "差が無い"
        if end == 0
        else f"{amount}{unit}{words.more_end if end > 0 else words.less_end}"
        for end, amount in zip(ends, amounts, strict=True)
    ]

    return shown


def gap_text(gap: Mapping[str, Any], metric: Mapping[str, Any]) -> str:
    """
    前のモデルとの差を, 1 つか 2 つの文にする関数

    はっきり良い・悪いと言うのは, 差の幅が全て片側にあるときだけにする (境は
    ML-Quest の difference_side が決める)

    Parameters
    ----------
    gap: Mapping[str, Any]
        測る API の gap (値は 新しいモデル - 前のモデル)
    metric: Mapping[str, Any]
        測った結果の主な項目

    Returns
    ----------
    sentence: str
        差の文. 値が無ければ, 比べられなかったことと理由
    """
    if gap["value"] is None:
        return NO_GAP.format(gap["reason"] or "")
    hits, words = metric["name"] in HIT_METRICS, difference_words(metric)
    scale, unit = (100, " 件") if hits else (1, " ")
    widths = [gap["low"], gap["high"]]
    ends = [] if None in widths else [end * scale for end in widths]
    value = gap["value"] * scale
    decimals = (
        0
        if hits
        else decimals_of([gap["measurement"], gap["other"]], metric["form"])
    )
    amount, *amounts = amount_texts([value, *ends], decimals)
    name, way = (
        shown_metric(metric["name"]),
        (words.more if value > 0 else words.less),
    )
    interval = Interval(
        gap["value"], *widths, gap["count"], gap["groups"], gap["reason"]
    )
    side = difference_side(interval, metric["better"])

    # はっきり良いか悪いとき. 幅は大きさの小さい端から書く
    if side != "unsure":
        good, bad = (HIT_GOOD, HIT_BAD) if hits else (METRIC_GOOD, METRIC_BAD)
        head = good if side == "reached" else bad
        parts = (amount,) if hits else (name, amount, way)
        near, far = amounts if abs(ends[0]) <= abs(ends[1]) else amounts[::-1]
        width = f"{near}〜{far}"
        return head.format(*parts) + CLEAR_WIDTH.format(
            width + (" 件" if hits else "")
        )

    if value == 0:
        head = HIT_SAME if hits else METRIC_SAME.format(name)
    elif hits:
        head = HIT_MOVED.format(amount, way)
    else:
        head = METRIC_MOVED.format(name, amount, way)
    if not ends:
        return f"{head}。{gap['reason'] or ''}"
    if ends == [0, 0]:
        return f"{head}。"
    # 幅は, 悪い方の端から良い方の端へ書く
    edges = edge_texts(ends, amounts, words, unit)
    raised = metric["better"] == "higher"
    first, last = edges if raised else edges[::-1]
    if value == 0:
        return head + SAME_WIDTH.format(first, last)
    improved = (value > 0) is raised
    claim = "良くなった" if improved else "悪くなった"
    sentence = head + UNSURE_WIDTH.format(first, last, claim)

    return sentence


def row_view(
    name: str, entry: Mapping[str, Any], note: Optional[str] = None
) -> dict[str, Any]:
    """
    測った値を, 表の 1 行にする関数

    Parameters
    ----------
    name: str
        モデルかやり方の名前
    entry: Mapping[str, Any]
        測った結果の主な項目
    note: Optional[str] = None
        値の下に出す注意

    Returns
    ----------
    row: dict[str, Any]
        name, value, width, note. 値を求められなければ value は None で, note
        に理由
    """
    if entry["value"] is None:
        reason = entry["reason"]
        return {"name": name, "value": None, "width": None, "note": reason}
    value, width = value_text(entry)
    row = {"name": name, "value": value, "width": width, "note": note}

    return row


def is_paired(reply: Mapping[str, Any]) -> bool:
    """
    差を求めた件が, 2 つのモデルをそれぞれ測れた件と同じかを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事 (gap の値があるもの)

    Returns
    ----------
    paired: bool
        差の中の双方の値が, それぞれの全ての件の値と同じなら True
    """
    gap, other = reply["gap"], mapping(reply.get("other")).get("measurement")
    alone = other["metrics"][0]["value"] if other else None
    pairs = (
        (gap["measurement"], reply["measurement"]["metrics"][0]["value"]),
        (gap["other"], alone),
    )
    paired = all(
        both is not None
        and single is not None
        and math.isclose(both, single, rel_tol=1e-9, abs_tol=1e-12)
        for both, single in pairs
    )

    return paired


def previous_row(reply: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """
    前のモデルの値を, 表の 1 行にする関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    row: Optional[dict[str, Any]]
        row_view の値. 比べた件が新しいモデルを測れた件と違うときは, 幅を
        出さずに注意を付ける. 比べられなければ None
    """
    gap = reply.get("gap")
    if gap is None or gap["other"] is None:
        return None
    metric = reply["measurement"]["metrics"][0]
    if is_paired(reply):
        return row_view(
            PREVIOUS_NAME, reply["other"]["measurement"]["metrics"][0]
        )
    alone = {"form": metric["form"], "low": None, "high": None}
    note = PAIRED_ROWS.format(
        value_text({**alone, "value": gap["measurement"]})[0]
    )
    row = row_view(PREVIOUS_NAME, {**alone, "value": gap["other"]}, note)

    return row


def rival_row(name: str, rival: Any) -> Optional[dict[str, Any]]:
    """
    今のやり方か簡単なやり方の値を, 表の 1 行にする関数

    Parameters
    ----------
    name: str
        やり方の名前
    rival: Any
        測る API の返事の current か simple

    Returns
    ----------
    row: Optional[dict[str, Any]]
        row_view の値. 測れなければ, 値が無く note に理由のある行. 返事に
        無ければ None
    """
    found = mapping(rival)
    measurement = found.get("measurement")
    if measurement is None:
        reason = found.get("reason")
        entry = {"value": None, "reason": reason}
        return row_view(name, entry) if reason else None
    if measurement["subject"]["kind"] == "simple":
        name = f"{name}（{measurement['subject']['name']}）"
    note = "".join(measurement["notes"]) or None
    row = row_view(name, measurement["metrics"][0], note)

    return row


def table_rows(reply: Mapping[str, Any]) -> list[dict[str, Any]]:
    """
    同じ件にそろえた値の表を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    rows: list[dict[str, Any]]
        新しいモデル, 前のモデル, 今のやり方, 簡単なやり方の順の row_view の値
    """
    found = [
        row_view(NEW_NAME, reply["measurement"]["metrics"][0]),
        previous_row(reply),
        rival_row(CURRENT_NAME, reply.get("current")),
        rival_row(SIMPLE_NAME, reply.get("simple")),
    ]
    rows = [row for row in found if row is not None]

    return rows


def guard_texts(reply: Mapping[str, Any]) -> list[str]:
    """
    新しいモデルが守る線を守れているかを文にする関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    texts: list[str]
        守る線ごとの文
    """
    texts = []
    for entry in reply["measurement"]["metrics"][1:]:
        end = "以上" if entry["better"] == "higher" else "以下"
        line = f"{shown_metric(entry['name'])} {entry['line']:g} {end}"
        if entry["value"] is None:
            texts.append(UNKNOWN_GUARD.format(line, entry["reason"] or ""))
            continue
        side = side_of(
            entry["low"], entry["high"], entry["line"], entry["better"]
        )
        texts.append(GUARD_TEXTS[side].format(line, value_with_width(entry)))

    return texts


def learned_notes(reply: Mapping[str, Any]) -> list[str]:
    """
    評価に使う行のうち, 前のモデルが学習に使った行があることの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    notes: list[str]
        その行を比較に入れていないことの文. そういう行が無いか, 前のモデルを
        測れていないか, 行で数えていなければ空
    """
    past = mapping(mapping(reply.get("other")).get("measurement"))
    count = mapping(past.get("left_out")).get("learned", 0)
    notes = (
        [PREVIOUS_LEARNED.format(f"{count:,}")]
        if count and past.get("unit") == "行"
        else []
    )

    return notes


def rows_text(reply: Mapping[str, Any], total: Optional[int]) -> str:
    """
    何行で測ったかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    total: Optional[int]
        取り分けた評価に使う行の数

    Returns
    ----------
    sentence: str
        測った行の数の文. どのモデルも学習に使っていない行だと言い切るのは,
        全てのモデルで確かめられたときだけ
    """
    measurement = reply["measurement"]
    if total is None or measurement["unit"] != "行":
        return COUNTLESS_ROWS
    left, other = measurement["left_out"], mapping(reply.get("other"))
    count, learned = total - sum(left.values()), left["learned"]
    if learned:
        return LEARNED_ROWS.format(f"{total:,}", f"{learned:,}", f"{count:,}")
    checked = [measurement["learned_checked"]]
    if other.get("measurement"):
        checked.append(other["measurement"]["learned_checked"])
    whole = all(item is True for item in checked)
    words = UNUSED_ROWS if whole else SAME_ROWS
    # 前のモデルが学習に使った行があれば, 前のモデルは同じ行の一部で測っている
    if learned_notes(reply):
        words = NEW_ROWS
    sentence = words.format(f"{count:,}")

    return sentence


def headline(reply: Mapping[str, Any]) -> str:
    """
    前のモデルより良くなったかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    sentence: str
        差の文. 比べられなければ理由の初めの文 (答えと根拠にも残すので, 読み返
        すときに要らない, 次にすることの文は入れない)
    """
    reasons = gap_reasons(reply)
    sentence = (
        gap_text(reply["gap"], reply["measurement"]["metrics"][0])
        if reasons is None
        else NO_GAP.format("".join(reasons[:1]))
    )

    return sentence


def rest_of_reason(reply: Mapping[str, Any]) -> Optional[str]:
    """
    前のモデルと比べられない理由の, 2 文目からを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    rest: Optional[str]
        詳しい理由か, 次にすることの文. 無いか, 前のモデルと比べられたら None
    """
    rest = "".join((gap_reasons(reply) or [])[1:])

    return rest or None


def measured_notes(reply: Mapping[str, Any]) -> list[str]:
    """
    測った結果を読むときの注意を集める関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    notes: list[str]
        答えの限界 (答えを求めなかったときは, 新しいモデルを測った結果の限界)
        と, 新しいモデルと差に付いた知らせ (同じ文は 1 つにまとめる)
    """
    measurement = reply["measurement"]
    answer = mapping(reply.get("answer"))
    notes = [
        *answer.get("limits", measured_limits(measurement)),
        *measurement["notes"],
        *mapping(reply.get("gap")).get("notes", []),
        *learned_notes(reply),
    ]
    found = list(dict.fromkeys(notes))

    return found


def report_view(
    reply: Mapping[str, Any], total: Optional[int]
) -> dict[str, Any]:
    """
    測った結果を, 画面に出す形にする関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    total: Optional[int]
        取り分けた評価に使う行の数

    Returns
    ----------
    report: dict[str, Any]
        headline (差の文), detail (前のモデルと比べられない理由の続き),
        compared (前のモデルと比べられたか), lead (測った行の数の文), metric
        (測った項目の名前), better (その向き), rows (表の行), guards (守る線の
        文), notes (注意), width (幅の決め方の文)
    """
    metric = reply["measurement"]["metrics"][0]
    report = {
        "headline": headline(reply),
        "detail": rest_of_reason(reply),
        "compared": gap_reasons(reply) is None,
        "lead": rows_text(reply, total),
        "metric": shown_metric(metric["name"]),
        "better": metric["better"],
        "rows": table_rows(reply),
        "guards": guard_texts(reply),
        "notes": measured_notes(reply),
        "width": WIDTH_NOTE,
    }

    return report


def measured_draft(reply: Mapping[str, Any]) -> str:
    """
    測った結果から, 答えの下書きを作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    draft: str
        答えの理由と差の文. 「どれにするか」では, 選んだものを初めに書く
    """
    answer = mapping(reply.get("answer"))
    head = CHOICE_HEADS.get(str(answer.get("answer")), "")
    reasons = "".join(
        reason for reason in answer.get("reasons", []) if reason != BETTER
    )
    draft = f"{head}{reasons}{headline(reply)}"[:MAX_TEXT_CHARS]

    return draft


def measured_cautions(reply: Mapping[str, Any]) -> list[str]:
    """
    測った結果から, 答えの限界に残す注意を集める関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    cautions: list[str]
        前のモデルと比べていないことと, 測った結果を読むときの注意
    """
    reasons = gap_reasons(reply)
    lost = [] if reasons is None else [UNCOMPARED.format("".join(reasons[:1]))]
    cautions = [
        item[:MAX_TEXT_CHARS] for item in (*lost, *measured_notes(reply))
    ]

    return cautions


def untested_dropped(
    reply: Mapping[str, Any], drafts: Sequence[str]
) -> list[str]:
    """
    推論の結果から作った限界の下書きから, 測って確かめたことを除く関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    drafts: Sequence[str]
        推論の結果から作った限界の下書き

    Returns
    ----------
    limits: list[str]
        限界の文. 今のやり方を同じ行で測れたら, 比べていないという文は除く
    """
    compared = mapping(reply.get("current")).get("measurement") is not None
    limits = [
        item
        for item in drafts
        if not (compared and item.endswith(UNTESTED_ENDING))
    ]

    return limits


def measured_evidence(
    reply: Mapping[str, Any], total: Optional[int], problem: str
) -> dict[str, Any]:
    """
    測った結果を, 根拠の下書きにする関数

    測った結果のファイルが消えても読めるように, 数と幅と差を全て文に残す

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事
    total: Optional[int]
        取り分けた評価に使う行の数
    problem: str
        新しいモデルを作った問題の識別子

    Returns
    ----------
    evidence: dict[str, Any]
        evidence_draft と同じ項目. 開く画面が無いので path は None
    """
    measurement = reply["measurement"]
    values = "、".join(
        f"{row['name']}が {row['value']}"
        + (f"（{row['width']}）" if row["width"] else "")
        for row in table_rows(reply)
        if row["value"] is not None
    )
    space = "" if values.endswith("）") else " "
    metric = shown_metric(measurement["metrics"][0]["name"])
    found = f"{metric} は、{values}{space}です。" if values else ""
    words = "".join(
        [
            rows_text(reply, total),
            *learned_notes(reply),
            found,
            headline(reply),
            *guard_texts(reply),
            WIDTH_NOTE,
        ]
    )
    evidence = {
        "kind": "measurement",
        "id": measurement["id"],
        "problem": problem,
        "text": words[:MAX_TEXT_CHARS],
        "name": "同じ行で測った結果",
        "created_at": measurement["measured_at"],
        "path": None,
    }

    return evidence
