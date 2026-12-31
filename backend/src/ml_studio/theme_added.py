"""
後から集めた行を足した評価を, 元の評価から作るモジュール

答えが「まだ言い切れない」で止まったときに, 新しく集めた行を評価に足して測り直せるよ
うにするためのもの. 足せる行を選んで表に書くのはデータの段階で, ここでは, 書いた表と足
した記録 (Added) から, テーマに残す評価を作る

元の評価は書き換えない. 前に確定した答えは元の評価のまま残り, 足した後の評価には, 切り
替えた問いと, その後に続く問いだけが移る

取り分けた残りの行には評価に使う行が無い, という決まりを, 後の問いにデータを渡す所も,
学習に使った行を確かめる所も当てにしている. 足した行でもこれが成り立つように, 残りの行
と照らしていない記録は断る

学習し直して評価に使う行を取り直すと, 足した行は外れる. 外れたことは, 知らせずに答えが変
わらないように, 測るたびに伝え, 確定する答えの限界にも残す
"""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple, Optional

from ml_studio.theme_records import (
    Added,
    CheckedModel,
    Dropped,
    Evaluation,
    EvaluationData,
    FirstRows,
    Question,
    Separated,
    SetAside,
    Theme,
    ancestors,
    asked_evaluation,
    made_from_model,
)
from ml_studio.theme_units import ITEMS, ROWS, worded

# 記録の中身が食い違うので, 足さないときの文. 同じ評価に足し直せば, 記録も作り直せる
WRONG_BASE = (
    "行を足している間に、評価に使う行が替わりました。行は足していません。画面を開き直して"
    "から、もう一度足してください。"
)
WRONG_COUNT = (
    "足した行の数が、評価に使う行の数と合わないので、行は足していません。もう一度足して"
    "ください。"
)
UNCHECKED = (
    "足した行が、{}の学習データに入っていないかを確かめられなかったので、行は足していま"
    "せん。もう一度足してください。"
)
UNCHECKED_REST = UNCHECKED.format("評価用の行を取り分けた後のモデル")
UNCHECKED_MODEL = UNCHECKED.format("この問題のモデル")
LOST_COLUMNS = (
    "足した行に、この問題のデータに足した列の値が入っていないので、行は足していません。も"
    "う一度足してください。"
)

# 前に足した行が, 今測る行に入っていないことの文と, 答えの限界に必ず残す文. {} は行の数
# と, 足したデータのファイルかフォルダの名前
LEFT_ADDED = (
    "後から評価に足した {} 行（{}）は入っていません。その行も使うには、もう一度足してくだ"
    "さい。"
)
LEFT_LIMIT = (
    "後から評価に足した {} 行（{}）は、この答えを決めるのに使っていません。"
)

# 文に並べる, 足したデータの名前の数の上限
SHOWN_SOURCES = 3


# 記録の中身が食い違うので, 足せないことを表すエラー. words は画面の文
class Ungrown(Exception):
    def __init__(self, words: str):
        super().__init__(words)
        self.words = words


# 行を足す元の表かフォルダ. digest は中身の値, rows は行の数, lost と lost_added_rows
# は, 今の評価の行のうちこの表に無い行の数で, Added の同じ名前の項目に入れるもの
class Base(NamedTuple):
    data: EvaluationData
    digest: str
    rows: int
    lost: dict[str, int]
    lost_added_rows: int


def left_words(words: str, dropped: Sequence[Dropped], unit: str) -> str:
    """
    前に足した行が入っていないことの文を作る関数

    Parameters
    ----------
    words: str
        LEFT_ADDED か LEFT_LIMIT
    dropped: Sequence[Dropped]
        外れた記録 (ThemeStore.left_records の値など)
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    text: str
        画面の文. 入っていない行が無ければ空
    """
    left = [item for item in dropped if item.missing]
    if not left:
        return ""
    count = sum(item.missing or 0 for item in left)
    names = [
        *dict.fromkeys(Path(item.added.source.source).name for item in left)
    ]
    shown = "、".join(names[:SHOWN_SOURCES])
    if len(names) > SHOWN_SOURCES:
        shown += " など"
    text = worded(words, unit).format(f"{count:,}", shown)

    return text


def unfit_left(written: Sequence[str], needed: Sequence[str]) -> list[str]:
    """
    前の答えの限界から, 今は当てはまらない, 足した行が外れたことの文を選ぶ関数

    Parameters
    ----------
    written: Sequence[str]
        前の答えか, 送られた答えの限界
    needed: Sequence[str]
        今の答えの限界に必ず残す文

    Returns
    ----------
    unfit: list[str]
        LEFT_LIMIT の文のうち, needed に無いもの (もう一度足したか, 行の数が違うもの)
    """
    pieces = [
        map(re.escape, worded(LEFT_LIMIT, unit).split("{}"))
        for unit in (ROWS, ITEMS)
    ]
    patterns = [
        rf"{head}[\d,]+{middle}.+{tail}" for head, middle, tail in pieces
    ]
    unfit = [
        limit
        for limit in written
        if limit not in needed
        and any(re.fullmatch(item, limit, re.DOTALL) for item in patterns)
    ]

    return unfit


def added_notes(added: Sequence[Added]) -> list[str]:
    """
    行を足したときに推論の段階が添えた, 知らせの文を集める関数

    足した行の書き方の違いなどは, その行も入れて測った答えを読む人が知っておくことなの
    で, 答えの限界に残す

    Parameters
    ----------
    added: Sequence[Added]
        行を足した記録

    Returns
    ----------
    notes: list[str]
        文. 足した順で, 同じ文は 1 つにする
    """
    notes = [*dict.fromkeys(note for item in added for note in item.notes)]

    return notes


def checked_digests(added: Added) -> frozenset[str]:
    """
    足した行を照らした, 学習データの中身の値を集める関数

    Parameters
    ----------
    added: Added
        行を足した記録

    Returns
    ----------
    digests: frozenset[str]
        models の data_digest の値
    """
    digests = frozenset(item.data_digest for item in added.models)

    return digests


def is_checked_model(
    added: list[Added], problem: str, result: Optional[str]
) -> bool:
    """
    足したどの行も, モデルが学習に使っていないと確かめてあるかを返す関数

    Parameters
    ----------
    added: list[Added]
        行を足した記録 (Evaluation の added)
    problem: str
        モデルを作った問題の識別子
    result: Optional[str]
        モデルの推論の結果の識別子. 分からなければ None

    Returns
    ----------
    checked: bool
        行を足していないか, どの回にもそのモデルが入っていれば True
    """

    def has_model(models: list[CheckedModel]) -> bool:
        return any(
            item.problem == problem and item.result == result
            for item in models
        )

    checked = all(has_model(item.models) for item in added)

    return checked


def growth_base(
    question: Question, data: EvaluationData, made: SetAside
) -> Base:
    """
    問いの評価に行を足すときの, 元にする表かフォルダを決める関数

    問題のデータに列を足した問いでは, その列の値を入れた評価の行に足す. 列の無い行に足す
    と, 新しいモデルを測れなくなる

    Parameters
    ----------
    question: Question
        答えを言い切れなかった問い
    data: EvaluationData
        今測っている, 評価に使う行
    made: SetAside
        その行を取り分けた記録

    Returns
    ----------
    base: Base
        元にするものと, 今の評価の行のうち入っていない行の数
    """
    record = question.separated
    filled = (
        record is not None
        and record.set_aside_digest == made.evaluation_digest
        and bool(record.columns)
    )
    if record is None or not filled:
        plain = (data, made.evaluation_digest, made.evaluation_rows)
        return Base(*plain, {}, 0)
    lost = dict(record.left_out)
    base = Base(
        record.evaluation,
        record.evaluation_digest,
        made.evaluation_rows - sum(lost.values()),
        lost,
        made.added_rows - record.added_rows,
    )

    return base


def since_lost(
    added: Sequence[Added],
    problem: Optional[str],
    maker: Optional[str] = None,
) -> list[Added]:
    """
    この問いの問題のために行を足した記録を, 引き継がなかった行のある初めの回から選ぶ関数

    問題のデータに足した列の値を入れられずに外した行は, 足した後の評価には無い. 足す前
    と同じように, 外したことと, 残った行の偏りを伝えるのに使う. 後の問いでは, 前のモデ
    ルが外す前の行を測れるとは限らないので, 伝えない

    Parameters
    ----------
    added: Sequence[Added]
        問いの評価に行を足した記録
    problem: Optional[str]
        問いの問題の識別子
    maker: Optional[str] = None
        前の問いで選んだモデルをそのまま測るときの, そのモデルを作った問題. 測るモデルは同
        じなので, その問題のために足したときに外した行も伝える

    Returns
    ----------
    since: list[Added]
        初めの回の evaluation_data に, それぞれの回で足した行を足すと, 外さなかったとき
        の行になる. 外した行が無ければ空
    """
    places = [
        place
        for place, item in enumerate(added)
        if item.lost
        and (
            item.problem == problem
            or (maker is not None and item.problem == maker)
        )
    ]
    since = [*added[places[0] :]] if places else []

    return since


def check_added(evaluation: str, made: SetAside, added: Added) -> None:
    """
    行を足した記録が, 元の評価のもので, 中身も食い違わないかを確かめる関数

    推論の段階に行を足してもらうときは, 今の問題のモデルのほかに, 行を取り分けたモデル
    (made.problem の, made.rest で学習したもの) を必ず渡し, models にも入れること. 残り
    の行と照らしたことが, これで分かる

    Parameters
    ----------
    evaluation: str
        元の評価の識別子
    made: SetAside
        元の評価の行を取り分けた記録
    added: Added
        行を足した記録. left_out は, 推論の段階の返事から, 数が 0 の理由を落としたもの

    Returns
    ----------
    None

    Raises
    ----------
    Ungrown
        別の評価の記録か, 行の数が合わないか, 取り分けた残りの行か今の問題のモデルと照
        らしていない場合
    """
    source = (added.evaluation, added.evaluation_digest)
    if source != (evaluation, made.evaluation_digest):
        raise Ungrown(WRONG_BASE)
    lost = added.lost_rows()
    split = lost - added.lost_added_rows
    if (
        added.before_rows + lost != made.evaluation_rows
        or not 0 <= split <= made.split_rows()
        or added.lost_added_rows > made.added_rows
        or added.added_rows + sum(added.left_out.values()) != added.given_rows
    ):
        raise Ungrown(WRONG_COUNT)
    if made.rest_digest not in checked_digests(added):
        raise Ungrown(UNCHECKED_REST)
    # 前の問いで選んだモデルを測っていれば, 確かめるのは, そのモデルを作った問題のもの
    maker = added.maker or added.problem
    if maker not in {item.problem for item in added.models}:
        raise Ungrown(UNCHECKED_MODEL)


def grown_set_aside(made: SetAside, added: Added) -> SetAside:
    """
    行を足した後の, 評価の行を取り分けた記録を作る関数

    取り分ける前のデータと残りの行は, 元の評価と同じ. 後の問いに渡すデータは変わらない

    Parameters
    ----------
    made: SetAside
        元の評価の記録
    added: Added
        行を足した記録

    Returns
    ----------
    grown: SetAside
        評価の行の中身の値と数を, 足した後のものにした記録. 引き継がなかった行のうち, 取
        り分ける前のデータにあった行は, どちらにも入れなかった行として数える
    """
    lost = added.lost_rows() - added.lost_added_rows
    kept = made.added_rows - added.lost_added_rows
    grown = made.model_copy(
        deep=True,
        update={
            "evaluation_digest": added.digest,
            "evaluation_rows": added.before_rows + added.added_rows,
            "excluded_rows": made.excluded_rows + lost,
            "added_rows": kept + added.added_rows,
        },
    )

    return grown


def grow_evaluation(
    evaluation: Evaluation,
    identifier: str,
    added: Added,
    dropped: Sequence[Dropped],
) -> Evaluation:
    """
    後から集めた行を足した, 新しい評価を作る関数

    Parameters
    ----------
    evaluation: Evaluation
        元の評価 (書き換えない)
    identifier: str
        新しい評価の識別子
    added: Added
        行を足した記録
    dropped: Sequence[Dropped]
        足した後の行に入っていない, 前に足した記録

    Returns
    ----------
    grown: Evaluation
        測る項目も測り方も元と同じで, 行だけが増えた評価

    Raises
    ----------
    Ungrown
        まだ取り分けていない評価か, check_added で断る場合
    """
    made = evaluation.set_aside
    if made is None:
        raise Ungrown(WRONG_BASE)
    check_added(evaluation.id, made, added)
    grown = evaluation.model_copy(
        deep=True,
        update={
            "id": identifier,
            "data": added.data.model_copy(deep=True),
            "set_aside": grown_set_aside(made, added),
            "added": [*evaluation.added, added],
            "dropped": list(dropped),
        },
    )

    return grown


def grow_first(
    rows: FirstRows, added: Added, dropped: Sequence[Dropped]
) -> FirstRows:
    """
    まだテーマに無い評価の行に, 後から集めた行を足す関数

    Parameters
    ----------
    rows: FirstRows
        先に取り分けた行 (書き換えない)
    added: Added
        行を足した記録. 元の評価の識別子は, rows の evaluation
    dropped: Sequence[Dropped]
        grow_evaluation と同じ

    Returns
    ----------
    grown: FirstRows
        足した後の行. まだどの答えも使っていないので, 評価の識別子は替えない

    Raises
    ----------
    Ungrown
        check_added で断る場合
    """
    check_added(rows.evaluation, rows.made, added)
    grown = rows.model_copy(
        deep=True,
        update={
            "data": added.data.model_copy(deep=True),
            "made": grown_set_aside(rows.made, added),
            "added": [*rows.added, added],
            "dropped": list(dropped),
            "back": None,
        },
    )

    return grown


def grown_separated(
    question: Question, made: SetAside, added: Added
) -> Optional[Separated]:
    """
    問題のデータから評価に使う行を除き直した記録を, 行を足した後の評価のものにする関数

    除き直した記録は, 評価の行が替わると使われない. そのままにすると, 問題のデータに足
    した列の値が評価の行に入らず, 前のモデルと比べられなくなる

    Parameters
    ----------
    question: Question
        評価を切り替える問い
    made: SetAside
        元の評価の行を取り分けた記録
    added: Added
        行を足した記録

    Returns
    ----------
    separated: Optional[Separated]
        評価の行だけを, 足した後の表にした記録. 元の評価の行のものでないか, 除いた後の
        データを足した行と照らしていなければ, 問いの記録のまま. 番号の列は, 足した行で
        も同じ人の行を除いたと分かるもの (key_columns に入れた列) だけを残す

    Raises
    ----------
    Ungrown
        問題のデータに足した列の値を入れた表でなく, 元の評価の行に足した場合
    """
    record = question.separated
    if (
        record is None
        or record.set_aside_digest != made.evaluation_digest
        or record.rest_digest not in checked_digests(added)
    ):
        return record
    if record.columns and added.base_digest != record.evaluation_digest:
        raise Ungrown(LOST_COLUMNS)
    separated = record.model_copy(
        deep=True,
        update={
            "set_aside_digest": added.digest,
            "evaluation": added.data.model_copy(deep=True),
            "evaluation_digest": added.digest,
            "added_rows": grown_set_aside(made, added).added_rows,
            "left_out": {},
            "numbers": [
                name for name in record.numbers if name in added.key_columns
            ],
        },
    )

    return separated


def following_questions(theme: Theme, question: Question) -> list[Question]:
    """
    問いの評価に行を足したときに, 測る評価を見直す, 後の問いを集める関数

    Parameters
    ----------
    theme: Theme
        テーマ (行を足す前のもの)
    question: Question
        テーマの中の, 行を足す問い

    Returns
    ----------
    following: list[Question]
        まだ答えも問題も無い問いのうち, 前提をさかのぼって初めに着く, モデルのある問い
        が行を足す問いのもの. 別の評価で測ると決めてあるものも入る. 問題を作った問いは
        元の評価の行で学習データを決めていて, 答えた問いは元の評価で答えているので入れ
        ない. 間に, モデルを根拠に答えた問い (答えた後に問題を外したものも) があれば,
        比べる相手はそのモデルで, 足した行と照らしていないので入れない
    """

    def modeled(item: Question) -> Optional[str]:
        near = (
            before.id
            for before in ancestors(theme, item)
            if before.id == question.id or made_from_model(theme, before)
        )
        return next(near, None)

    following = [
        item
        for item in theme.questions
        if item.problem is None
        and item.latest() is None
        and modeled(item) == question.id
    ]

    return following


def switch_questions(
    theme: Theme,
    question: Question,
    before: Evaluation,
    grown: Evaluation,
    added: Added,
) -> None:
    """
    問いの評価と, 後の問いで測る評価を, 行を足した後のものに切り替える関数

    Parameters
    ----------
    theme: Theme
        テーマ (中の問いを直す). grown はもう入れてあること
    question: Question
        テーマの中の, 答えを言い切れなかった問い. 確定した答えと, 問題を作ったときに渡し
        たデータの記録 (passed と held_digests) は, そのときの事実なので替えない
    before: Evaluation
        元の評価
    grown: Evaluation
        行を足した後の評価 (grow_evaluation の値)
    added: Added
        行を足した記録

    Returns
    ----------
    None

    Raises
    ----------
    Ungrown
        grown_separated で断る場合
    """
    made = before.set_aside
    if made is None:
        raise Ungrown(WRONG_BASE)
    following = following_questions(theme, question)
    question.separated = grown_separated(question, made, added)
    question.evaluation = grown.id
    for item in following:
        if item.evaluation == before.id:
            item.evaluation = grown.id
        # 間に, 元の評価を選んだまま答えた問いがあると, さかのぼっても元の評価に着く
        elif asked_evaluation(theme, item) == before.id:
            item.evaluation_choice = grown.id
