"""
問題が消えた問いの答えを, そのまま残せるかを決めるモジュール

問題が消えた問いは, 測り直すことも答え直すこともできない. 線か評価が答えを確定
したときから変わっていれば, 前の答えが今の線や評価でも正しいかを確かめられない
ので, 「このままでよい」とはできない. 代わりに, いつの線や評価で決めた答えかと,
次にすることを文にする. 前提の答えが変わっただけなら, この問いの測り方は変わって
いないので止めない
"""

from collections.abc import Mapping, Sequence
from pathlib import PurePath
from typing import NamedTuple, Optional

from ml_quest import MEASURE_METHOD_NAMES

from ml_studio.theme_records import (
    BETTER_NAMES,
    Basis,
    BasisQuestion,
    Evaluation,
    EvaluationData,
    Guard,
    Question,
    Theme,
    added_digests,
    current_basis,
    evaluation_content,
    is_added_pair,
    same_content,
    same_data,
    source_marks,
)
from ml_studio.theme_reports import class_name, shown_metric
from ml_studio.theme_units import data_unit, worded

# 書いていなかった項目の書き方 (しきい値は, 欄ごと足したり消したりする)
EMPTY = "空欄"
NOTHING = "「無し」"

# 前の値を一言で言い表せない項目 (読み方の設定だけの違いなど) の書き方
OTHERWISE = "今とは別"

# 答えが, 評価に行を足す前と後のどちらのものかの書き方. {} は足した行の数
BEFORE_ADDED = "評価に、後から集めた {} 行を足す前"
AFTER_ADDED = "評価に、後から集めた {} 行を足した後"

# 変わった項目の, 今のものの呼び方
LINE = "線"
ASKED = "問い"
MEASURED = "評価"

# 画面に出す文. {} は順に, いつの線や評価か, 答えの残し方, 確かめられないこと
DECIDED = "この答えは、{}に{}ものです。問題が消されているので、{}は確かめられません。"
CONFIRMED = "確定した"
KEPT = "「このままでよい」とした"
RESTORED = "{}戻せば、この答えをそのまま使えます。"
# 前提の答えも変わっていて, 戻しても見直しの印が残るとき
RESTORED_LATER = "{}戻せば、「このままでよい」を選べます。"
FOLLOWED = "今の{}で確かめるには、次の問いを足してください。"
# テーマに問題が 1 つも残っていなければ, 次の問いの問題も作れない
RESTARTED = (
    "このテーマには問題が 1 つも残っていないので、今の{}で確かめるには、"
    "ホームで新しい問題を作ってください。"
)


# 答えを確定した後に変わった項目. part は今のものの呼び方, was は前の値 (「線が
# 0.75 」の形), back は画面で前に戻す直し方 (「線を 0.75 に」の形. 画面からは
# 戻せなければ None), timed は was が「行を足す前」のような, いつかを表す形か
class Change(NamedTuple):
    part: str
    was: str
    back: Optional[str] = None
    timed: bool = False


def quoted(items: Sequence[str]) -> str:
    """
    名前をかぎ括弧で囲んで並べる関数

    Parameters
    ----------
    items: Sequence[str]
        名前

    Returns
    ----------
    text: str
        「A」「B」の形
    """
    text = "".join(f"「{item}」" for item in items)

    return text


def valued(
    part: str, label: str, value: Optional[str], empty: str = EMPTY
) -> Change:
    """
    画面で直せる項目の, 前の値と戻し方を書く関数

    Parameters
    ----------
    part: str
        今のものの呼び方
    label: str
        項目の呼び方
    value: Optional[str]
        前の値. 書いていなければ None
    empty: str = EMPTY
        書いていなかった項目の書き方

    Returns
    ----------
    change: Change
        変わった項目
    """
    shown = value or empty
    change = Change(part, f"{label}が{shown}", f"{label}を{shown}に")

    return change


def number_text(value: float) -> str:
    """
    線などの数を, 直す欄にそのまま書ける形にする関数

    Parameters
    ----------
    value: float
        数

    Returns
    ----------
    text: str
        整数なら小数点を付けない形
    """
    text = str(int(value)) if float(value).is_integer() else str(value)

    return text


def question_changes(
    kind: str, before: BasisQuestion, now: BasisQuestion
) -> list[Change]:
    """
    問いの, 答えの元になる項目の変わった所を集める関数

    「使ってよいか」のほかの問いでは, 線は答えに関わらないので見ない

    Parameters
    ----------
    kind: str
        問い方
    before: BasisQuestion
        残した中身の問い
    now: BasisQuestion
        今の問い

    Returns
    ----------
    changes: list[Change]
        変わった項目
    """
    changes = []
    if kind == "usable" and before.line != now.line:
        line = None if before.line is None else f" {number_text(before.line)} "
        # 線を消したなら, 今の線は無い
        part = ASKED if now.line is None else LINE
        changes.append(valued(part, "線", line))
    if sorted(before.compare) != sorted(now.compare):
        names = quoted(before.compare) or None
        changes.append(valued(ASKED, "比べるもの", names))
    if before.margin != now.margin:
        # 気にしない差の範囲を直す欄は, 問題の答えの画面にしか無い
        margin = before.margin
        was = EMPTY if margin is None else f" {number_text(margin)} "
        changes.append(Change(ASKED, f"気にしない差の範囲が{was}"))

    return changes


def guard_text(
    guards: Sequence[Guard], written: bool = False
) -> Optional[str]:
    """
    しきい値を 1 つの文にする関数

    Parameters
    ----------
    guards: Sequence[Guard]
        しきい値
    written: bool = False
        項目を, 直す欄に書く名前のまま出すか. 偽なら画面の名前

    Returns
    ----------
    text: Optional[str]
        「F1 が 0.6 以上」の形を並べた文. 無ければ None
    """
    ends = {"higher": "以上", "lower": "以下"}
    items = [
        f"{guard.name if written else shown_metric(guard.name)} が "
        f"{number_text(guard.line)} {ends[guard.better]}"
        for guard in guards
    ]
    text = quoted(items) or None

    return text


def data_change(before: Evaluation, now: Evaluation) -> Change:
    """
    評価のデータの変わった所を書く関数

    画面で場所を戻しても, 読み方の設定までは戻らないので, 戻し方は書かない

    Parameters
    ----------
    before: Evaluation
        残した中身の評価
    now: Evaluation
        今の評価

    Returns
    ----------
    change: Change
        変わった項目
    """

    def original(evaluation: Evaluation) -> Optional[EvaluationData]:
        """
        評価に使う行を取り分ける前のデータを返す関数

        Parameters
        ----------
        evaluation: Evaluation
            評価

        Returns
        ----------
        data: Optional[EvaluationData]
            取り分ける前のデータ. 取り分けていなければ評価のデータ
        """
        taken = evaluation.set_aside
        data = evaluation.data if taken is None else taken.original

        return data

    first, second = original(before), original(now)
    if first is not None and second is not None:
        names = [PurePath(item.source).name for item in (first, second)]
        if first.source == second.source:
            head = worded("評価に使う行が", data_unit(second))
            return Change(MEASURED, f"{head}{OTHERWISE}")
        if names[0] != names[1]:
            return Change(MEASURED, f"評価のデータが{quoted(names[:1])}")
    was = EMPTY if first is None else OTHERWISE
    change = Change(MEASURED, f"評価のデータが{was}")

    return change


def added_change(before: Evaluation, now: Evaluation) -> Change:
    """
    後から行を足した評価と元の評価の, 行の違いを書く関数

    画面では足す前の評価に戻せないので, 戻し方は書かない

    Parameters
    ----------
    before: Evaluation
        残した中身の評価
    now: Evaluation
        今の評価 (is_added_pair が True になるもの)

    Returns
    ----------
    change: Change
        変わった項目. 別々に足したものどうしなら, 数は書かない
    """
    was, count = f"評価に使う行が{OTHERWISE}", len(before.added)
    grown = len(now.added) > count
    if not grown:
        count = len(now.added)
    timed = added_digests(before)[:count] == added_digests(now)[:count]
    if timed:
        longer = now.added if grown else before.added
        rows = sum(item.added_rows for item in longer[count:])
        was = (BEFORE_ADDED if grown else AFTER_ADDED).format(f"{rows:,}")
    words = worded(was, data_unit(now.data))
    change = Change(MEASURED, words, timed=timed)

    return change


def evaluation_changes(
    before: Optional[Evaluation], now: Optional[Evaluation]
) -> list[Change]:
    """
    評価の, 答えの元になる項目の変わった所を集める関数

    Parameters
    ----------
    before: Optional[Evaluation]
        残した中身の評価. 評価の無い問いでは None
    now: Optional[Evaluation]
        今の評価

    Returns
    ----------
    changes: list[Change]
        変わった項目. 測った数が変わらない直し (名前だけの直し) なら空
    """
    if same_content(evaluation_content(before), evaluation_content(now)):
        return []
    if before is None or now is None:
        return [
            Change(MEASURED, f"評価が{EMPTY if before is None else OTHERWISE}")
        ]
    paired = is_added_pair(before, now)
    if before.id != now.id and not paired:
        return [Change(MEASURED, f"評価が{quoted([before.name])}")]
    changes = []
    first, second = before.metric, now.metric
    if first.name != second.name:
        # 直す欄には, 画面の名前でなく項目の名前をそのまま書く
        was = f"測る項目が{quoted([shown_metric(first.name)])}"
        back = f"測る項目を{quoted([first.name])}に"
        changes.append(Change(MEASURED, was, back))
    if first.better != second.better:
        better = quoted([BETTER_NAMES[first.better]])
        changes.append(valued(MEASURED, "良い向き", better))
    # 測る項目を替えたときは, クラスも替わって当たり前なので書かない
    if first.name == second.name and first.positive != second.positive:
        positive = quoted(
            [class_name(first.positive)] if first.positive else []
        )
        changes.append(valued(MEASURED, "測るクラス", positive or None))
    if before.method != now.method:
        method = quoted([MEASURE_METHOD_NAMES[before.method]])
        changes.append(valued(MEASURED, "測り方", method))
    if not same_data(before.data, now.data):
        change = added_change if paired else data_change
        changes.append(change(before, now))
    if before.conditions != now.conditions:
        lines = [before.conditions] if before.conditions else []
        conditions = quoted(lines) or None
        changes.append(valued(MEASURED, "測る条件", conditions))
    # 戻し方には, 測る項目と同じく, 項目の名前をそのまま書く. 画面の名前では今と
    # 同じに見えるなら, 前の値もそのまま書く
    written = guard_text(before.guards, written=True)
    if written != guard_text(now.guards, written=True):
        shown = guard_text(before.guards)
        if shown == guard_text(now.guards):
            shown = written
        was = f"しきい値が{shown or NOTHING}"
        back = f"しきい値を{written or NOTHING}に"
        changes.append(Change(MEASURED, was, back))

    return changes or [Change(MEASURED, f"評価の中身が{OTHERWISE}")]


def unkeepable_text(
    theme: Theme, question: Question, names: Optional[Mapping[str, str]]
) -> Optional[str]:
    """
    問題が消えた問いの答えを, 「このままでよい」とできない理由を返す関数

    残した中身 (最後の答えと「このままでよい」) のどれかと, 線も評価も同じなら
    止めない. どれとも違えば, 見直しの知らせと同じ新しいほうと比べて書く

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 読めなければ None

    Returns
    ----------
    text: Optional[str]
        いつの線や評価で決めた答えかと, 次にすること. 問題が残っているか,
        問題があるか分からないか, 線も評価も変わっていなければ None
    """
    latest, kept = question.latest(), question.kept
    if latest is None or question.problem is None:
        return None
    if names is None or question.problem in names:
        return None
    now = current_basis(theme, question)
    found: list[tuple[Basis, list[Change], list[Change]]] = [
        (
            basis,
            question_changes(question.kind, basis.question, now.question),
            evaluation_changes(basis.evaluation, now.evaluation),
        )
        for basis in (latest.basis, *([kept.basis] if kept else []))
    ]
    if not all(asked or measured for _, asked, measured in found):
        return None
    basis, asked, measured = found[-1]
    changes = [*asked, *measured]
    parts = "と".join(dict.fromkeys(change.part for change in changes))
    unknown = f"今の{parts}でも同じ答えになるか"
    if parts == LINE and now.question.line is not None:
        unknown = f"{number_text(now.question.line)} に届くか"
    # いつかを表す形は, 後に続く文につながるように終わりに置く
    placed = sorted(changes, key=lambda change: change.timed)
    was = "で、".join(change.was for change in placed)
    if not placed[-1].timed:
        was += "のとき"
    # 確定したときと「このままでよい」としたときで同じなら, 確定したときと書く
    renewed = found[0][1:] != found[-1][1:]
    text = DECIDED.format(was, KEPT if renewed else CONFIRMED, unknown)
    backs = [change.back for change in changes if change.back is not None]
    if len(backs) == len(changes):
        waiting = source_marks(theme, question, now, basis)
        restored = RESTORED_LATER if waiting else RESTORED
        text += restored.format("、".join(backs))
    alive = any(item.problem in names for item in theme.questions)
    text += (FOLLOWED if alive else RESTARTED).format(parts)

    return text
