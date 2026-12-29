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
"""

from typing import Optional

from ml_studio.theme_records import (
    Added,
    CheckedModel,
    Evaluation,
    FirstRows,
    Question,
    Separated,
    SetAside,
)

# 記録の中身が食い違うときの文. 使う人が直せることではないので, 画面には出さない
WRONG_BASE = "行を足した記録が, 元の評価のものではありません."
WRONG_COUNT = "行を足した記録の, 行の数が合いません."
UNCHECKED_REST = "足した行を, 取り分けた残りの行と照らした記録がありません."
UNCHECKED_MODEL = "足した行を, 今の問題のモデルと照らした記録がありません."
LOST_COLUMNS = "足した列の値を入れた評価の行に, 行を足していません."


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


def check_added(evaluation: str, made: SetAside, added: Added) -> None:
    """
    行を足した記録が, 元の評価のもので, 中身も食い違わないかを確かめる関数

    Parameters
    ----------
    evaluation: str
        元の評価の識別子
    made: SetAside
        元の評価の行を取り分けた記録
    added: Added
        行を足した記録

    Returns
    ----------
    None

    Raises
    ----------
    ValueError
        別の評価の記録か, 行の数が合わないか, 取り分けた残りの行か今の問題のモデルと照
        らしていない場合
    """
    source = (added.evaluation, added.evaluation_digest)
    if source != (evaluation, made.evaluation_digest):
        raise ValueError(WRONG_BASE)
    if (
        added.before_rows + added.lost_rows != made.evaluation_rows
        or added.added_rows + sum(added.left_out.values()) != added.given_rows
    ):
        raise ValueError(WRONG_COUNT)
    if made.rest_digest not in checked_digests(added):
        raise ValueError(UNCHECKED_REST)
    if added.problem not in {item.problem for item in added.models}:
        raise ValueError(UNCHECKED_MODEL)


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
        評価の行の中身の値と数を, 足した後のものにした記録. 引き継がなかった行は, 取り
        分ける前のデータにあった行から先に, どちらにも入れなかった行として数える
    """
    lost = min(added.lost_rows, made.split_rows())
    kept = made.added_rows - (added.lost_rows - lost)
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
    evaluation: Evaluation, identifier: str, added: Added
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

    Returns
    ----------
    grown: Evaluation
        測る項目も測り方も元と同じで, 行だけが増えた評価

    Raises
    ----------
    ValueError
        まだ取り分けていない評価か, check_added で断る場合
    """
    made = evaluation.set_aside
    if made is None:
        raise ValueError(WRONG_BASE)
    check_added(evaluation.id, made, added)
    grown = evaluation.model_copy(
        deep=True,
        update={
            "id": identifier,
            "data": added.data.model_copy(deep=True),
            "set_aside": grown_set_aside(made, added),
            "added": [*evaluation.added, added],
        },
    )

    return grown


def grow_first(rows: FirstRows, added: Added) -> FirstRows:
    """
    まだテーマに無い評価の行に, 後から集めた行を足す関数

    Parameters
    ----------
    rows: FirstRows
        先に取り分けた行 (書き換えない)
    added: Added
        行を足した記録. 元の評価の識別子は, rows の evaluation

    Returns
    ----------
    grown: FirstRows
        足した後の行. まだどの答えも使っていないので, 評価の識別子は替えない

    Raises
    ----------
    ValueError
        check_added で断る場合
    """
    check_added(rows.evaluation, rows.made, added)
    grown = rows.model_copy(
        deep=True,
        update={
            "data": added.data.model_copy(deep=True),
            "made": grown_set_aside(rows.made, added),
            "added": [*rows.added, added],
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
    ValueError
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
        raise ValueError(LOST_COLUMNS)
    separated = record.model_copy(
        deep=True,
        update={
            "set_aside_digest": added.digest,
            "evaluation": added.data.model_copy(deep=True),
            "evaluation_digest": added.digest,
            "left_out": {},
            "numbers": [
                name for name in record.numbers if name in added.key_columns
            ],
        },
    )

    return separated


def switch_question(
    question: Question, before: Evaluation, grown: Evaluation, added: Added
) -> None:
    """
    問いの評価を, 行を足した後のものに切り替える関数

    Parameters
    ----------
    question: Question
        答えを言い切れなかった問い (中を直す). 確定した答えと, 問題を作ったときに渡した
        データの記録 (passed と held_digests) は, そのときの事実なので替えない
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
    ValueError
        grown_separated で断る場合
    """
    made = before.set_aside
    if made is None:
        raise ValueError(WRONG_BASE)
    question.separated = grown_separated(question, made, added)
    question.evaluation = grown.id
