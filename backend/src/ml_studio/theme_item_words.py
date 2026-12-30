"""
評価に後から行を足せない理由と, 足した結果を, 画面に出す形にするモジュール

足せるのは, 測った答えが「まだ言い切れない」のときだけにする. 言い切れた後にも足せると,
望む答えに替わるまで足し続けられる. 初めから持っているデータは, 問題のデータに入れてお
けば, 評価に使う行もその分だけ多く取り分けられる. ただし, 学習し直して外れた行は, 今の
結果を見る前に選んであったものなので, 言い切れていても, 同じデータから足し直せる

推論の段階が返す理由には, ML-Studio の画面ではできない直し方が書いてあることがある. 使
う人が次に進めるように, ここで, できる直し方に替える
"""

import re
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple, Optional

from ml_quest import MEASURE_METHOD_NAMES
from ml_quest.conclusion import NO_LINE

from ml_studio.theme_added import left_words
from ml_studio.theme_candidates import MEASURE_REST, PICK_AHEAD, PICK_LINED
from ml_studio.theme_drafts import mapping
from ml_studio.theme_first import Looked
from ml_studio.theme_period import PERIOD_METHOD
from ml_studio.theme_records import Added, Dropped, EvaluationData
from ml_studio.theme_reports import is_checked
from ml_studio.theme_results import (
    NO_RESULT,
    NO_RESULT_NEXT,
    Measured,
    Source,
    undecided_of,
)
from ml_studio.theme_rows import MAKE_BUNDLE, TAKE_AGAIN
from ml_studio.theme_store import Attached
from ml_studio.theme_units import data_unit, worded

# 足せない問いの理由と, 代わりにできること
TRIALS_ONLY = (
    "この問いは、方策を環境で動かして答えるので、評価に行を足せません。動かしても"
    "決まらなかったときは、回数を 1 度だけ増やせます。"
)
SIDES_ONLY = (
    "この問いは、2 つのモデルが作ったものを人が見比べて答えるので、評価に行を足せ"
    "ません。見比べても決まらなかったときは、見比べた結果の画面で、組を 1 度だけ"
    "足せます。"
)
PERIOD_ONLY = (
    "この問いは、学習に使っていない新しい期間で測るので、評価に行を足せません。"
    "モデルを学習し直さずに、新しい日付の行をこの問題のデータに足すと、増えた期間で"
    "測り直せます。"
)
PARTED_ONLY = "段に分けた問題では、評価用の行を取り分けて測らないので、評価に行を足せません。"
OTHER_METHOD = "「{}」で測る評価では、評価用の行を取り分けて測らないので、行を足せません。"
NOT_HELD = "評価用の行を取り分けて測っていないので、評価に行を足せません。{}"
NOT_MEASURED = "まだ測れていないので、評価に行を足せません。{}"
DESCRIBED = (
    "「どうなっているか」の問いは、今の結果のまま答えを確定できるので、評価に行は"
    "足せません。"
)
DECIDED = (
    "今の行で言い切れているので、評価に行は足せません。言い切れた後に足すと、望む"
    "答えになるまで足し続けられてしまうためです。"
)
OTHER_CAUSE = "評価に行を足しても、言い切れるようにはなりません。{}"

# 足せない理由に続ける, 前に足した行が外れているときにできること. {} は行の数と, 足した
# データの名前. 2 つ目は, 学習し直すと評価の行を取り直す問いでだけ続ける
LEFT_AGAIN = "外れている {} 行（{}）は、前と同じデータを選ぶと足し直せます。"
LEFT_LEARN = (
    "そのデータが残っていなければ、その行を学習のデータに入れて学習し直すと、外れている"
    "という知らせが消えます。"
)

# 外れた行を足し直そうとして, もう全てあったときに, 理由に続ける文
CLEARED = (
    "前に足して外れた行は、もう全て、今の評価か学習のデータに入っています。外れていると"
    "いう知らせを消しました。"
)

# 評価を元のまま使えない理由と, 直し方
LOST_EVALUATION = "評価用に取り分けた行のファイルが、消えたか、変わっているので、行を足せません。"
LOST_REST = (
    "評価用の行を除いた残りの行のファイルが、消えたか、変わっているので、モデルが"
    "学習に使った行を見分けられません。"
)
COLUMNS_FIRST = (
    "この問題のデータに足した列（{}）の値が、評価用の行に入っていないので、行を足せま"
    "せん。評価用の行を除いたデータに替えて学習し直し、推論すると、足せます。"
)

# 足すデータを読めないときと, 足している間に何かが替わったか止まったときの文
NO_SOURCE = (
    "足すデータのファイルかフォルダが見つからないか、読めません。場所を確かめてくださ"
    "い。"
)
CHANGED_DATA = (
    "足している間に、足すデータか、モデルの学習に渡したデータが書き換わりました。評価"
    "は元のままです。もう一度足してください。"
)
LATE = (
    "時間内に足し終わりませんでした。評価は元のままです。足すデータを小さく分けて、"
    "もう一度足してください。"
)
OLD_PROVIDER = (
    "推論の段階（ML-Provide）が古く、評価に行を足せません。評価は元のままです。"
    "ML-Provide を新しくしてから、もう一度足してください。"
)
UNFINISHED = (
    "行を足せませんでした。評価は元のままです。しばらくしてから、もう一度足してくださ"
    "い。"
)
UNWRITTEN = (
    "足した評価を記録できませんでした。評価は元のままです。ディスクの空きを確かめてか"
    "ら、もう一度足してください。"
)

# モデルを作った問題が, 問いにとって何か. 値は文での呼び方
PLACES = {
    "this": "この問題",
    "previous": "前の問題",
    "divider": "評価用の行を取り分けた問題",
}

# 学習に使った行を見分けられないモデルの理由. {} は, モデルを作った問題の呼び方
LOST_BUNDLE = (
    "{}のモデルの推論パッケージが残っていないので、そのモデルが学習に使った行を見分け"
    "られません。"
)
LOST_MODEL = "{}のモデルが残っていないので、足す行を学習に使っていないかを確かめられません。"
LOST_DATA = (
    "{0}のデータが、見つからないか、読めないので、そのモデルが学習に使った行を見分けら"
    "れません。{0}のデータの場所を確かめてください。"
)

# 見分けられるようにする直し方. この問題のモデルは, 作り直しても前のモデルの推論の結果
# が残っていれば確かめるので, 消すことまで伝える
REMAKE_THIS = (
    f"{MAKE_BUNDLE}作り直したもので推論し、前の推論の結果を消すと、足せます。"
)
REMAKE_THAT = (
    f"{{}}の{MAKE_BUNDLE}作り直したもので推論し、その問いの答えを確定し直すと、足せ"
    "ます。"
)
LEARN_THIS = (
    "この問題の今のデータで学習し直して推論し、このモデルの推論の結果を消すと、足せ"
    "ます。"
)
LEARN_THAT = "{}の今のデータで学習し直して推論し、その問いの答えを確定し直すと、足せます。"
SEPARATE_THIS = (
    "評価用の行を除いたデータに替えて学習し直して推論し、このモデルの推論の結果を消す"
    "と、足せます。"
)
SEPARATE_THAT = (
    "{}のデータを、評価用の行を除いたものに替えて学習し直して推論し、その問いの答えを"
    "確定し直すと、足せます。"
)
DROP_OTHER = (
    "このモデルを使わないなら、推論の段階でその推論の結果を消すと、ほかのモデルで足せ"
    "ます。"
)

# 推論の段階が返す理由のうち, ML-Studio の画面ではできない直し方と, 直し方の無い理由.
# 使う人は, 学習に渡したデータも, 評価に使う行の取り分けも, ここでは選べない
CHOOSE_TRAINED = "学習のときのままのデータを選んでください。"
SPLIT_AGAIN = re.compile("評価に使う[行件]を取り分け直してください。")
UNRECORDED = re.compile("学習に使った[行件]の記録がありません。")

# 推論の段階が足さなかった理由の名前と, 画面の文. ここに無い名前が来ても, 数は出す
LEFT_WORDS = {
    "learned": "どれかのモデルが学習に使った行",
    "rest": "モデルの学習に渡したデータに入っている行",
    "grouped": "学習に渡したデータに、同じ人や物の行がある行",
    "repeated": "もう評価にあるか、足すデータの中で重なっている行",
    "undecided": "学習に使っていないとは言い切れない行",
    "unlabeled": "正解の無い行",
    "failed": "どれかのモデルが予測できない行",
}
OTHER_LEFT = "ほかの理由で足さなかった行（{}）"

# 足しても言い切れるようにならない答えに付いている, 次にすることの文
UNHELPED = frozenset((NO_LINE, PICK_AHEAD, MEASURE_REST, PICK_LINED))


# 足す前に測って分かったこと. placed は問題の付いたテーマと問い (付いていなければ
# None), method は評価の測り方, unmatched は前のモデルと同じ行では比べられない理由,
# policy は方策の問題か, unit は評価に使うデータの数え方, left は前に足したのに, 今測る
# 行に入っていない記録, retakes は学習し直すと評価の行を取り直す問いか
class Before(NamedTuple):
    placed: Optional[Attached]
    source: Source
    method: str
    unmatched: Optional[str]
    policy: bool
    unit: str
    looked: Looked
    left: Sequence[Dropped] = ()
    retakes: bool = True

    def readds(self, digest: Optional[str]) -> bool:
        """
        外れた行を, 足したときと同じデータから足し直すかを返す関数

        Parameters
        ----------
        digest: Optional[str]
            足すデータの中身の値. 読めなければ None

        Returns
        ----------
        readds: bool
            入っていない行のある記録に, 同じ中身のデータがあれば True
        """
        readds = digest in {
            item.added.source_digest for item in self.left if item.missing
        }

        return readds


# 比べるモデル. data は学習に渡したデータ, digest はその中身の値, place は PLACES の鍵,
# other は, 答えに選んでいない候補か
class Compared(NamedTuple):
    problem: str
    result: str
    bundle: str
    data: EvaluationData
    digest: str
    place: str
    other: bool = False


# 足した結果. 足せなかったときは reason に理由があり, added は 0 になる. given (足すデー
# タの数) と before (足す前の評価の数) は, 推論の段階が数える前に断ったら None. left_out
# は足さなかった理由の名前から数への表, unused_columns は今の評価に無いので使わなかった
# 列の名前, notes は推論の段階が添えた知らせの文
class Outcome(NamedTuple):
    added: int
    given: Optional[int]
    before: Optional[int]
    left_out: Mapping[str, int]
    unused_columns: Sequence[str]
    notes: Sequence[str]
    unit: str
    reason: Optional[str] = None


# 評価に行を足せないことを表すエラー. body は推論の段階の返事 (頼む前か, 返事が無ければ
# 空)
class Unaddable(Exception):
    def __init__(self, reason: str, body: Optional[Mapping[str, Any]] = None):
        super().__init__(reason)
        self.reason = reason
        self.body = body or {}


def left_counts(body: Mapping[str, Any]) -> dict[str, int]:
    """
    推論の段階の返事から, 足さなかった理由ごとの数を取り出す関数

    Parameters
    ----------
    body: Mapping[str, Any]
        返事

    Returns
    ----------
    counts: dict[str, int]
        1 つ以上ある理由の名前から数への表. 知らない名前も残す
    """
    counts = {
        str(name): count
        for name, count in mapping(body.get("left_out")).items()
        if isinstance(count, int) and count > 0
    }

    return counts


def left_views(counts: Mapping[str, int], unit: str) -> list[dict[str, Any]]:
    """
    足さなかった理由ごとの数を, 画面に出す形にする関数

    Parameters
    ----------
    counts: Mapping[str, int]
        理由の名前から数への表
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    views: list[dict[str, Any]]
        name (推論の段階の名前), text (画面の文), count (数). LEFT_WORDS の順で, 知らな
        い名前は終わりに置く
    """
    known = [name for name in LEFT_WORDS if name in counts]
    others = [name for name in counts if name not in LEFT_WORDS]
    views = [
        {
            "name": name,
            "text": worded(LEFT_WORDS.get(name, OTHER_LEFT), unit).format(
                name
            ),
            "count": counts[name],
        }
        for name in [*known, *others]
    ]

    return views


def read_outcome(
    body: Mapping[str, Any], unit: str, reason: Optional[str] = None
) -> Outcome:
    """
    推論の段階の返事から, 足した結果を読む関数

    Parameters
    ----------
    body: Mapping[str, Any]
        返事. 頼む前に断ったか, 返事が無ければ空
    unit: str
        評価に使うデータの数え方
    reason: Optional[str] = None
        足せなかった理由の, 画面の文. 足せたら None

    Returns
    ----------
    outcome: Outcome
        足した結果
    """
    given, before, added = [
        value if isinstance(value, int) else None
        for value in (body.get(name) for name in ("given", "before", "added"))
    ]
    columns, notes = [
        [str(item) for item in body.get(name) or []]
        for name in ("unused_columns", "notes")
    ]
    outcome = Outcome(
        0 if reason else added or 0,
        given,
        before,
        left_counts(body),
        columns,
        notes,
        unit,
        reason,
    )

    return outcome


def kept_outcome(added: Added) -> Outcome:
    """
    前に足した記録から, 足した結果を作る関数

    Parameters
    ----------
    added: Added
        行を足した記録

    Returns
    ----------
    outcome: Outcome
        足した結果
    """
    outcome = Outcome(
        added.added_rows,
        added.given_rows,
        added.before_rows,
        added.left_out,
        added.unused_columns,
        added.notes,
        data_unit(added.data),
    )

    return outcome


def outcome_view(outcome: Outcome, revision: Optional[str]) -> dict[str, Any]:
    """
    足した結果を, 画面に返す形にする関数

    Parameters
    ----------
    outcome: Outcome
        足した結果
    revision: Optional[str]
        次に送るテーマのバージョン. テーマに付いていなければ None

    Returns
    ----------
    view: dict[str, Any]
        added (足した数. 足せなければ 0), given (足すデータの数), left_out (left_views
        の値), before と after (足す前と後の評価の数. 足せなければ同じ), unused_columns
        (使わなかった列), notes (知らせの文), unit (数え方), reason (足せなかった理由.
        足せたら None), revision. 数えていない数は None
    """
    before = outcome.before
    view = {
        "added": outcome.added,
        "given": outcome.given,
        "left_out": left_views(outcome.left_out, outcome.unit),
        "before": before,
        "after": None if before is None else before + outcome.added,
        "unused_columns": list(outcome.unused_columns),
        "notes": list(outcome.notes),
        "unit": outcome.unit,
        "reason": outcome.reason,
        "revision": revision,
    }

    return view


def items_view(before: Before, kind: str) -> dict[str, Any]:
    """
    評価に行を足せるかを, 測った結果と一緒に画面に返す形にする関数

    Parameters
    ----------
    before: Before
        測って分かったこと
    kind: str
        問い方

    Returns
    ----------
    view: dict[str, Any]
        reason (足せない理由と, 代わりにできること. 足せるなら None), left (前に足した
        のに, 今測る行に入っていないデータの data, key_columns, count (行の数). reason
        があっても, 測れていれば, 同じデータから足し直せる)
    """
    reason = kind_reason(before) or answer_reason(before, kind)
    left = [
        {
            "data": item.added.source.model_dump(),
            "key_columns": item.added.key_columns,
            "count": item.missing,
        }
        for item in before.left
        if item.missing
    ]
    view = {"reason": reason, "left": left}

    return view


def kind_reason(before: Before) -> Optional[str]:
    """
    評価に行を足して答える問いでないときに, 理由と代わりにできることを返す関数

    Parameters
    ----------
    before: Before
        足す前に測って分かったこと

    Returns
    ----------
    reason: Optional[str]
        画面の文. 評価用の行で測って答える問いで, 測れていれば None
    """
    measured, source = before.looked.standing.measured, before.source
    unit = before.unit
    if before.policy or (measured and measured.trials is not None):
        return TRIALS_ONLY
    if measured is not None and measured.sides is not None:
        return worded(SIDES_ONLY, unit)
    if source.parted:
        return worded(PARTED_ONLY, unit)
    if before.method == PERIOD_METHOD:
        return PERIOD_ONLY
    if before.method != "fixed":
        name = MEASURE_METHOD_NAMES[before.method]
        return worded(OTHER_METHOD, unit).format(name)
    if source.result is None:
        return worded(NOT_HELD, unit).format(NO_RESULT + NO_RESULT_NEXT)
    if measured is None:
        return worded(NOT_HELD, unit).format(before.unmatched or "")
    if measured.reply is None:
        return worded(NOT_MEASURED, unit).format(measured.reason or "")

    return None


def answer_reason(before: Before, kind: str) -> Optional[str]:
    """
    行を足さなくてよいか, 足しても答えが決まらないときに, 理由を返す関数

    足すたびに, 言い切るための線は厳しくなる. 足しても変わらない答えには足させない. 外
    れた行を同じデータから足し直すとき (Before.readds) は, 呼び出し側がこの理由を見ない

    Parameters
    ----------
    before: Before
        足す前に測って分かったこと (kind_reason が None のもの)
    kind: str
        問い方

    Returns
    ----------
    reason: Optional[str]
        画面の文. 行を足せば言い切れるかもしれなければ None
    """
    standing, unit = before.looked.standing, before.unit
    reply = mapping((standing.measured or Measured(None)).reply)
    # 外れた行がある知らせには「もう一度足してください」とあるので, できることを続ける
    again = left_words(LEFT_AGAIN, before.left, unit)
    if again and before.retakes:
        again += worded(LEFT_LEARN, unit)
    if kind == "describe":
        return worded(DESCRIBED, unit) + again
    undecided = undecided_of(standing.choices, kind)
    if undecided is None:
        return worded(DECIDED, unit) + again
    answer = mapping(reply.get("answer"))
    missing = set(answer.get("missing") or [])
    # 学習に使った行を見分けられないモデルは, 行を増やしても選べない
    unsure = kind == "choose" and (
        not is_checked(reply) or bool(reply.get("previous_untraced"))
    )
    if answer and not (unsure or missing & UNHELPED):
        return None
    causes = f"{undecided['reason']}{undecided['next'] or ''}"
    reason = worded(OTHER_CAUSE, unit).format(causes) + again

    return reason


def lost_reason(place: str, other: bool, unit: str) -> str:
    """
    推論パッケージの残っていないモデルの, 理由と直し方を返す関数

    Parameters
    ----------
    place: str
        PLACES の鍵
    other: bool
        答えに選んでいない候補か
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    reason: str
        画面の文
    """
    fix = REMAKE_THIS if place == "this" else REMAKE_THAT
    words = LOST_BUNDLE + (DROP_OTHER if other else fix)
    reason = worded(words, unit).format(*[worded(PLACES[place], unit)] * 2)

    return reason


def told_reason(reason: str, model: Compared, divider: str, unit: str) -> str:
    """
    推論の段階が返した理由の直し方を, ML-Studio の画面でできることに替える関数

    Parameters
    ----------
    reason: str
        推論の段階が返した文 (モデルの名前が入っている)
    model: Compared
        理由の元になったモデル
    divider: str
        評価に使う行を取り分けた問題の識別子
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    told: str
        画面の文. 知らない直し方は, そのまま残す
    """
    name = worded(PLACES[model.place], unit)
    if model.other:
        # 学習し直しても, 前の推論の結果が並びに残る
        learn = separate = ""
    elif model.place == "this":
        # 取り分けた問題で推論し直すと, 新しいモデルに合わせて行も取り直す
        learn = LEARN_THIS
        separate = learn if model.problem == divider else SEPARATE_THIS
    elif model.problem == divider:
        # 取り分けた後にその問題のモデルが替わっている
        learn = separate = TAKE_AGAIN
    else:
        learn, separate = LEARN_THAT, SEPARATE_THAT
    learn, separate = [
        worded(words, unit).format(name) for words in (learn, separate)
    ]
    told = SPLIT_AGAIN.sub(separate, reason.replace(CHOOSE_TRAINED, learn))
    if UNRECORDED.search(reason):
        told += learn
    if model.other:
        told += DROP_OTHER

    return told
