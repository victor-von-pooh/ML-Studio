"""
次の問いから見た前のモデルを決めるモジュール

答えを確定するときに, 次の問いに引き継ぐモデルを, 新しいモデルと前のモデルから
選ぶ. 次の問いで比べる相手と, 次の問題の答えとデータを引き継ぐ元は, どちらもここ
で決めたモデルから決める. 別々に決めると, 選ばなかった問題の設定から始めて, 選んだ
モデルと比べることになる. 次の問題を作った後は, 前の問いで別のモデルを選び直しても,
作ったときに引き継いだモデルと比べ続ける

評価の違うモデルとは比べない. 評価を替えて比べる相手が無い問いでも, 答えとデータは, 評
価を問わず一番近いモデルから引き継ぐ (source_model)
"""

from collections.abc import Collection
from typing import Optional

from ml_studio.theme_records import (
    Carried,
    ConclusionDraft,
    Inherited,
    Model,
    Question,
    Theme,
    evidence_model,
    is_same_evaluation,
    learns_policies,
    nearest_question,
    previous_question,
)
from ml_studio.theme_store import ThemeError

# 引き継ぐモデルを選べないときの文
NO_PREVIOUS = (
    "前のモデルが残っていないので、次の問いに引き継ぐモデルは選べません。画面を"
    "開き直してください。"
)
CHANGED_PREVIOUS = (
    "画面を開いた後に、次の問いに引き継ぐ前のモデルが替わりました。画面を開き直して"
    "ください。"
)
NO_NEW = (
    "答えの根拠に、この問題の推論の結果がないので、次の問いに引き継ぐモデルは"
    "選べません。"
)


def made_model(question: Question, policy: bool = False) -> Optional[Model]:
    """
    最後に確定した答えの根拠から, その問いで作ったモデルを返す関数

    Parameters
    ----------
    question: Question
        問い
    policy: bool = False
        方策を動かして比べる問いか

    Returns
    ----------
    model: Optional[Model]
        evidence_model の値. 前の問いで選んだモデルをそのまま使って答えていれば, その
        モデル (次の問いで比べる相手になる. 作った問題はこの問いのものではない). 答えを確
        定していなければ None
    """
    latest = question.latest()
    if latest is not None and latest.borrowed is not None:
        return Model(latest.borrowed.problem, latest.borrowed.result)
    model = (
        evidence_model(latest.evidence, question.problem, policy)
        if latest
        else None
    )

    return model


def chosen_previous(question: Question) -> Optional[Model]:
    """
    最後に確定した答えで, 次の問いに引き継ぐと選んだ前のモデルを返す関数

    Parameters
    ----------
    question: Question
        問い

    Returns
    ----------
    model: Optional[Model]
        選んだ前のモデル. 新しいモデルを引き継ぐなら None
    """
    latest = question.latest()
    carried = latest.carried if latest else None
    model = (
        Model(carried.problem, carried.result)
        if carried and carried.pick == "previous"
        else None
    )

    return model


def left_previous(
    question: Question, names: Collection[str]
) -> Optional[Model]:
    """
    次の問いに引き継ぐと選んだ前のモデルのうち, 今も使えるものを返す関数

    問題を消すと, そのモデルも推論の結果も消える

    Parameters
    ----------
    question: Question
        答えを確定した問い
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    model: Optional[Model]
        選んだ前のモデル. 選んでいないか, その問題が消えていれば None
    """
    chosen = chosen_previous(question)
    model = chosen if chosen and chosen.problem in names else None

    return model


def carried_model(
    question: Question, names: Collection[str], policy: bool = False
) -> Optional[Model]:
    """
    問いから次の問いに引き継ぐモデルを返す関数

    選んだ前のモデルの問題が消えていれば, 比べる相手が無くならないように, 新しい
    モデルを引き継ぐ

    Parameters
    ----------
    question: Question
        答えを確定した問い
    names: Collection[str]
        今ある問題の識別子
    policy: bool = False
        方策を動かして比べる問いか

    Returns
    ----------
    model: Optional[Model]
        選んだ前のモデル. 選んでいないか, その問題が消えていれば made_model の値
    """
    model = left_previous(question, names) or made_model(question, policy)

    return model


def compared_model(
    theme: Theme, question: Question, names: Collection[str]
) -> Optional[Model]:
    """
    問いで比べる相手にする, 前のモデルを返す関数

    問題を作ったときに引き継いだモデルがあれば, 前の問いで後から別のモデルを選んで
    いても, 引き継いだほうを返す. 同じ問題で作り直したモデルで前の問いの答えを確定し
    直していれば, 前の問いの答えが新しくなったので, 作り直したほうにする. 引き継いだ
    モデルの問題が消えていれば, 比べる相手が無くならないように, 前の問いの新しいモデ
    ルにする

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    model: Optional[Model]
        前のモデル. 引き継いだ記録が無ければ, 前の問いの carried_model の値. 前の
        問いが無ければ None
    """
    previous = previous_question(theme, question)
    if previous is None:
        return None
    policy = learns_policies(theme, previous)
    model, kept = carried_model(previous, names, policy), question.inherited
    if kept is None or kept.question != previous.id:
        return model
    if kept.problem not in names:
        return made_model(previous, policy)
    if model is None or model.problem != kept.problem:
        model = Model(kept.problem, kept.result)

    return model


def renewed_inherited(
    theme: Theme, question: Question, names: Collection[str]
) -> Optional[Inherited]:
    """
    問題の消えた問いを作り直すときに残す, 引き継いだモデルの記録を返す関数

    消えた問題に引き継いだモデルでなく, 前の問いの今の答えから作り直すので, 記録は外す.
    ただし, 方策を比べる環境を替えた問いは, この記録でだけ前の問いと同じ評価とみなすの
    で, 外すと比べる相手が無くなる. 前の問いとのつながりを残し, モデルだけを今のものに
    する

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        問題の消えた問い
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    inherited: Optional[Inherited]
        前の問いと, その問いの carried_model の値. 記録が無くても同じ評価とみなせる
        か, 記録があっても違う評価か, モデルを作った問題が消えていれば None
    """
    kept = question.inherited
    before = theme.question(kept.question) if kept else None
    if before is None:
        return None
    unset = question.model_copy(update={"inherited": None})
    alone, linked = [
        is_same_evaluation(theme, item, before.evaluation)
        for item in (unset, question)
    ]
    if alone or not linked:
        return None
    model = carried_model(before, names, learns_policies(theme, before))
    if model is None or model.problem not in names:
        return None
    inherited = Inherited(
        question=before.id, problem=model.problem, result=model.result
    )

    return inherited


def previous_model(
    theme: Theme, question: Question, names: Collection[str]
) -> Optional[Model]:
    """
    次の問いに引き継ぐモデルとして選べる, 前のモデルを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    model: Optional[Model]
        前のモデル. 前の問いが無いか, モデルを作った問題が消えていて, 答えと
        データを引き継げなければ None
    """
    model = compared_model(theme, question, names)
    if model is not None and model.problem not in names:
        return None

    return model


def nearest_model(
    theme: Theme, question: Question, names: Collection[str]
) -> Optional[Model]:
    """
    評価を問わず, 前提をさかのぼって一番近いモデルを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    model: Optional[Model]
        一番近い, モデルを作って答えた問い (nearest_question) の carried_model の値.
        無いか, モデルを作った問題が消えていれば None
    """
    nearest = nearest_question(theme, question)
    if nearest is None:
        return None
    policy = learns_policies(theme, nearest)
    model = carried_model(nearest, names, policy)
    if model is not None and model.problem not in names:
        return None

    return model


def source_model(
    theme: Theme, question: Question, names: Collection[str]
) -> Optional[Model]:
    """
    次の問題の答えとデータと, モデルの定義を引き継ぐ元のモデルを返す関数

    比べる相手があれば, 比べた差が何の差か分かるように, 必ずそのモデルにする. 評価を替
    えて比べる相手が無いときも, それまでに決めたことから始められるように, 評価を問わず
    一番近いモデルにする

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    model: Optional[Model]
        previous_model の値. 無ければ nearest_model の値
    """
    model = previous_model(theme, question, names) or nearest_model(
        theme, question, names
    )

    return model


def starts_from_policy(theme: Theme, question: Question) -> bool:
    """
    次の問題の元にするモデルが, 環境で動かして比べる方策かを返す関数

    別のものを測る問いには, 評価がまだ無い. 方策には推論の結果が無いので, 元のモデルを
    作った問いの評価で決める

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)

    Returns
    ----------
    policy: bool
        source_model のモデルを作った問いが, 方策を動かして比べる問い
        (learns_policies) なら True
    """
    source = previous_question(theme, question) or nearest_question(
        theme, question
    )
    policy = source is not None and learns_policies(theme, source)

    return policy


def is_reverted(
    theme: Theme, question: Question, names: Collection[str]
) -> bool:
    """
    前の問いで選んだ前のモデルの問題が消えていて, 新しいモデルを引き継いだかを
    返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    reverted: bool
        前の問いが無いか, 選んだモデルを引き継いでいれば False
    """
    previous = previous_question(theme, question)
    if previous is None:
        return False
    made = made_model(previous, learns_policies(theme, previous))
    if made is None or compared_model(theme, question, names) != made:
        return False
    # 問題を作った後に消えたか, 作る前に消えていて, 引き継げなかったか
    reverted = any(
        chosen is not None and chosen.problem not in {*names, made.problem}
        for chosen in (question.inherited, chosen_previous(previous))
    )

    return reverted


def inherited_record(
    theme: Theme, question: Question, names: Collection[str]
) -> Optional[Inherited]:
    """
    次の問題に引き継ぐモデルを, 問いに残す記録にする関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        これから問題を作る問い
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    inherited: Optional[Inherited]
        前の問いと, previous_model の値. 前のモデルが無ければ None
    """
    previous = previous_question(theme, question)
    model = previous_model(theme, question, names)
    inherited = (
        Inherited(
            question=previous.id, problem=model.problem, result=model.result
        )
        if previous and model
        else None
    )

    return inherited


def carried_record(
    theme: Optional[Theme],
    question: Optional[Question],
    conclusion: ConclusionDraft,
    names: Collection[str],
    seen: Optional[str],
) -> Optional[Carried]:
    """
    選んだモデルを, 答えと一緒に残す記録にする関数

    Parameters
    ----------
    theme: Optional[Theme]
        テーマ. まだ無ければ None
    question: Optional[Question]
        答えを確定する問い. まだテーマに無ければ None
    conclusion: ConclusionDraft
        確定する答え
    names: Collection[str]
        今ある問題の識別子
    seen: Optional[str]
        選んだときに見ていた, 前のモデルの推論の結果

    Returns
    ----------
    carried: Optional[Carried]
        選んだモデルと, それを作った問題と推論の結果. 選んでいなければ None

    Raises
    ----------
    ThemeError
        前のモデルが無いか, 見ていたものと違えば 409, 根拠に推論の結果が無ければ
        400
    """
    pick = conclusion.carries
    if pick is None:
        return None
    previous = (
        previous_model(theme, question, names) if theme and question else None
    )
    if theme is None or question is None or previous is None:
        raise ThemeError(409, NO_PREVIOUS)
    if previous.result != seen:
        raise ThemeError(409, CHANGED_PREVIOUS)
    policy = learns_policies(theme, question)
    made = evidence_model(conclusion.evidence, question.problem, policy)
    if made is None:
        raise ThemeError(400, NO_NEW)
    model = previous if pick == "previous" else made
    carried = Carried(pick=pick, problem=model.problem, result=model.result)

    return carried


def check_left(
    question: Question, names: Collection[str], seen: Optional[str]
) -> None:
    """
    答えを確定し直さずに次の問いへ進むときに, 引き継ぐ前のモデルが, 見ていたもの
    と同じかを確かめる関数

    Parameters
    ----------
    question: Question
        前に答えを確定した問い
    names: Collection[str]
        今ある問題の識別子
    seen: Optional[str]
        見ていた前のモデルの推論の結果. 新しいモデルを引き継ぐと見ていれば None

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        違えば 409
    """
    left = left_previous(question, names)
    if (left.result if left else None) != seen:
        raise ThemeError(409, CHANGED_PREVIOUS)
