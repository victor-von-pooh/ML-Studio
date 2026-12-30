"""
テーマの API (/api/studio/themes) のモジュール

ホームと問題のページの API (create_studio_api) に足して載せる. 読む API も
変える API もテーマの全体を返し, 見直しの印と, 付いている問題が今もあるかは
返すたびに決める
"""

import asyncio
import contextlib
import functools
from collections.abc import Collection, Mapping, Sequence
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ml_studio.owned import shown_path
from ml_studio.stages import StageError
from ml_studio.theme_begin import (
    Filled,
    begun_view,
    layer_starts,
    read_filled,
)
from ml_studio.theme_borrows import borrowed_record, borrows_from
from ml_studio.theme_kept import unkeepable_text
from ml_studio.theme_layers import Layers
from ml_studio.theme_measures import (
    KEPT_UNMEASURED,
    Measures,
    check_answer,
    check_kept,
)
from ml_studio.theme_models import (
    NO_NEW,
    carried_record,
    renewed_inherited,
)
from ml_studio.theme_problems import (
    Start,
    ThemeProblems,
    problem_start,
    source_problem,
)
from ml_studio.theme_records import (
    NEW_EVALUATION,
    Basis,
    ConclusionInput,
    Evaluation,
    EvaluationEdit,
    EvaluationInput,
    Evidence,
    Premise,
    Question,
    QuestionAnswer,
    QuestionEdit,
    QuestionInput,
    Seen,
    Theme,
    ThemeEdit,
    ThemeStart,
    ancestors,
    asked_evaluation,
    copied_choice,
    had_problem,
    is_added_pair,
    is_eye_pair,
    is_replaced,
    is_same_evaluation,
    kept_choice,
    learns_policies,
    nearest_question,
    previous_question,
    review_marks,
)
from ml_studio.theme_results import is_answered
from ml_studio.theme_rows import current_passed
from ml_studio.theme_sides import with_fixed
from ml_studio.theme_store import (
    StoredTheme,
    ThemeError,
    ThemeStore,
    check_seen,
    get_question,
    open_theme,
    used_evidence,
)
from ml_studio.theme_units import evaluation_unit, passed_unit

# 付ける問題と根拠の問題が, 問題の一覧に無いときの文
MISSING_ATTACHED = "選んだ問題は一覧にありません。"
MISSING_EVIDENCE = "根拠に選んだ問題は一覧にありません。"

# 何で測るかの決まっていない問題の答えを, テーマの画面から確定しようとしたときの文
UNSETTLED = (
    "この問いは、何で測るかがまだ決まっていません。問題のページで、何で測るかを"
    "決めてから答えを確定してください。"
)

# 送られた内容を JSON として読めないときの文
UNREADABLE_BODY = "送られた内容を読めません。"

# 書いていない項目のエラーの種類 (pattern は空白だけのデータの場所, too_short は 1 行も
# 無い数の表)
EMPTY_ERRORS = (
    "missing",
    "string_too_short",
    "string_pattern_mismatch",
    "too_short",
)

# 送られた項目 (並びの番号を除いて . でつないだ場所) の, エラーの文での呼び方.
# 無い場所は 1 つ上の呼び方を使う
FIELD_LABELS = {
    "goal": "目指すこと",
    "scope": "使う範囲",
    "name": "評価の名前",
    "metric": "主な項目",
    "metric.name": "主な項目の名前",
    "metric.better": "主な項目の良い向き",
    "guards": "守る線",
    "guards.name": "守る線の項目の名前",
    "guards.better": "守る線の良い向き",
    "guards.line": "守る線の値",
    "method": "測り方",
    "conditions": "測る条件",
    "data": "データ",
    "data.source": "データの場所",
    "data.loader": "データの読み込み",
    "data.options": "データの読み方の設定",
    "text": "問いの文",
    "kind": "問い方",
    "evaluation": "使う評価",
    "evaluation_choice": "何で測るか",
    "line": "線",
    "margin": "気にしない差の範囲",
    "compare": "比べるもの",
    "premises": "前提にする結論",
    "premises.question": "前提にする問い",
    "premises.conclusion": "前提にする結論の番号",
    "problem": "付ける問題",
    "answer": "答え",
    "verdict": "使ってよいかの答え",
    "evidence": "根拠",
    "evidence.kind": "根拠の種類",
    "evidence.id": "根拠の識別子",
    "evidence.problem": "根拠の問題",
    "evidence.text": "根拠の説明",
    "evidence.numbers": "数の表",
    "evidence.numbers.what": "数の表の「何の数か」",
    "evidence.numbers.how": "数の表の「どうやって測ったか」",
    "evidence.numbers.origin": "数の表の数の出どころ",
    "evidence.numbers.unit": "数の表の単位",
    "evidence.numbers.counted": "数の表の件数の数え方",
    "evidence.numbers.measured_on": "数の表の測った日",
    "evidence.numbers.rows": "数の表の行",
    "evidence.numbers.rows.name": "数の表の行の名前",
    "evidence.numbers.rows.value": "数の表の値",
    "evidence.numbers.rows.low": "数の表の幅の下",
    "evidence.numbers.rows.high": "数の表の幅の上",
    "evidence.numbers.rows.count": "数の表の件数",
    "evidence.numbers.source": "数の表の測った元",
    "limits": "限界",
    "next": "次にすること",
    "carries": "次の問いに引き継ぐモデル",
    "previous": "見ていた前のモデル",
    "revision": "見ていたテーマのバージョン",
    "model": "測るモデル",
    "model.name": "公開のモデルの名前",
    "model.revision": "公開のモデルの版",
    "model.bundle": "推論パッケージの識別子",
    "target": "読み取る答えの列",
    "positive": "当てたいクラス",
    "id_column": "件を見分ける列",
    "group_column": "まとまりの列",
    "untrained": "重みが乱数のモデルも測るか",
    "limit": "測る件数の上限",
}

# 中に項目のまとまりを持つ項目と, 中の項目の呼び方の前に付ける言葉
GROUPS = {
    "question": "この",
    "next_question": "次の",
    "conclusion": "",
    "evaluation": "",
}


def invalid_text(errors: Sequence[Any]) -> str:
    """
    形の違う内容のエラーを, 画面に出す 1 つの文にする関数

    Parameters
    ----------
    errors: Sequence[Any]
        pydantic のエラーの並び

    Returns
    ----------
    detail: str
        最初のエラーの文
    """
    error = errors[0]
    kind = error["type"]
    keys = [key for key in error["loc"][1:] if isinstance(key, str)]
    head = ""
    if len(keys) > 1 and keys[0] in GROUPS:
        head = GROUPS[keys[0]]
        keys = keys[1:]
    if kind == "json_invalid":
        return UNREADABLE_BODY
    if kind == "extra_forbidden":
        return f"{keys[-1]} という項目は使えません。"

    # 項目の呼び方 (表に無い場所は 1 つずつ上へたどる)
    label = None
    while keys and label is None:
        label = FIELD_LABELS.get(".".join(keys))
        keys = keys[:-1]
    context = error.get("ctx") or {}
    own = str(context["error"]) if kind == "value_error" else ""
    label = head + label if label else None
    if label is None:
        # 問いの全体を見た決まりのエラーは, 決まりの文だけで分かる
        detail = own or UNREADABLE_BODY
    elif kind in EMPTY_ERRORS or error["input"] is None:
        detail = f"{label}を入れてください。"
    elif kind == "string_too_long":
        detail = f"{label}は {context['max_length']} 字までにしてください。"
    elif kind == "greater_than_equal":
        detail = f"{label}は {context['ge']:g} 以上の数にしてください。"
    else:
        value = label if label.endswith("の値") else f"{label}の値"
        detail = f"{value}が正しくありません。{own}"

    return detail


def used_problems(theme: Theme) -> set[str]:
    """
    テーマの問い, 根拠, 残した中身が指す問題の識別子を集める関数

    Parameters
    ----------
    theme: Theme
        テーマ

    Returns
    ----------
    found: set[str]
        問題の識別子
    """
    problems: set[Optional[str]] = set()
    for question in theme.questions:
        problems.add(question.problem)
        if question.kept:
            problems.add(question.kept.basis.question.problem)
        for past in question.conclusions:
            problems.add(past.basis.question.problem)
            problems.update(item.problem for item in past.evidence)
            problems.add(past.carried.problem if past.carried else None)
            problems.add(past.borrowed.problem if past.borrowed else None)
    found = {item for item in problems if item is not None}

    return found


def problem_view(
    problem: Optional[str], names: Optional[Mapping[str, str]]
) -> Optional[dict[str, Any]]:
    """
    付いている問題を, 今もあるかと一緒に返す関数

    Parameters
    ----------
    problem: Optional[str]
        問題の識別子. 付いていなければ None
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 問題の設定の段階を読めなければ None

    Returns
    ----------
    view: Optional[dict[str, Any]]
        id, name (消えたか分からなければ None), missing (消えていれば
        True. 段階を読めず分からなければ None). 付いていなければ None
    """
    if problem is None:
        return None
    view = {
        "id": problem,
        "name": names.get(problem) if names is not None else None,
        "missing": problem not in names if names is not None else None,
    }

    return view


def next_asked(
    theme: Theme, question: Question, choice: Optional[str] = None
) -> Question:
    """
    問いの答えを前提にした, まだ足していない次の問いを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い. 答えが無ければ, 最初に確定する答えを前提にする
    choice: Optional[str] = None
        次の問いの evaluation_choice. 前の問いと同じなら None

    Returns
    ----------
    asked: Question
        次の問い. 前の問いと同じなら, 問いを足すときと同じ値を写す (copied_choice,
        kept_choice)
    """
    latest = question.latest()
    version = latest.version if latest else 1
    premises = [Premise(question=question.id, conclusion=version)]
    asked = Question(
        id="",
        text=question.text,
        kind=question.kind,
        premises=premises,
        evaluation_choice=choice or copied_choice(theme, premises),
    )
    if choice is None:
        asked.evaluation_choice = kept_choice(theme, question, asked)

    return asked


def placed_question(
    theme: Theme, question: Question, names: Collection[str]
) -> Question:
    """
    問いのうち, これから問題を付けるか, もう付けてあるものを返す関数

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
    placed: Question
        問題のある問いは, そのまま. 問題を付けずに答えた問いなら, その答えから足す次の
        問い (next_asked). 問題の消えた問いは, 作り直すときと同じく, 引き継いだモデル
        の記録を renewed_inherited の値にしたもの
    """
    if question.problem in names:
        return question
    if question.problem is None and question.latest() is not None:
        return next_asked(theme, question)
    inherited = renewed_inherited(theme, question, names)
    placed = question.model_copy(update={"inherited": inherited})

    return placed


def known_problems(
    theme: Theme, names: Optional[Mapping[str, str]]
) -> Mapping[str, str]:
    """
    問題の始まり方を決めるのに使う, 今ある問題の名前を返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 読めなければ None

    Returns
    ----------
    known: Mapping[str, str]
        今ある問題の名前. 読めなければ, 問いに付いている問題は残っているとみなしたもの
    """
    known = (
        {item.problem: "" for item in theme.questions if item.problem}
        if names is None
        else names
    )

    return known


def owned_source(
    theme: Theme, source: Optional[str], names: Optional[Mapping[str, str]]
) -> Optional[dict[str, Any]]:
    """
    引き継ぐ元の問題を, 画面に返す形にする関数

    Parameters
    ----------
    theme: Theme
        テーマ
    source: Optional[str]
        元の問題の識別子. 無ければ None
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 読めなければ None

    Returns
    ----------
    view: Optional[dict[str, Any]]
        question (その問題が付いている問いの識別子. 外れていれば None) と, problem
        (problem_view の値). 元の問題が無いか, 問題の名前を読めなければ None
    """
    if source is None or names is None:
        return None
    owner = next(
        (item.id for item in theme.questions if item.problem == source), None
    )
    view = {"question": owner, "problem": problem_view(source, names)}

    return view


def start_view(start: Optional[Start]) -> Optional[dict[str, Any]]:
    """
    これから付ける問題の始まり方を, 画面に返す形にする関数

    Parameters
    ----------
    start: Optional[Start]
        problem_start の値

    Returns
    ----------
    view: Optional[dict[str, Any]]
        kind (元の問題から引き継ぐ carried か, 新しい問題を作る blank) と,
        evaluation (問いを測る評価の識別子. まだ決まらなければ None). 作れなければ
        None
    """
    if start is None:
        return None
    view = {
        "kind": "blank" if start.source is None else "carried",
        "evaluation": start.evaluation,
    }

    return view


def compared_view(theme: Theme, question: Question) -> Optional[str]:
    """
    比べる相手にする前のモデルを作った問いの, 識別子を返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)

    Returns
    ----------
    compared: Optional[str]
        previous_question の識別子. 直接の前提でも返す. 比べる相手が無ければ None
    """
    previous = previous_question(theme, question)
    compared = previous.id if previous else None

    return compared


def switched_view(theme: Theme, question: Question) -> Optional[str]:
    """
    測るものが替わる前の問いの, 識別子を返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い (まだテーマに置いていない問いでもよい)

    Returns
    ----------
    switched: Optional[str]
        一番近い, モデルを作って答えた問い (nearest_question) の評価が, この問いと違う
        ときに, その識別子. 比べる相手がその問いかでは決めない (同じ評価でも, 前提を直
        した後は, 比べる相手が一番近い問いと違うことがある). 替わっていなければ None
    """
    nearest = nearest_question(theme, question)
    if nearest is None or is_same_evaluation(
        theme, question, nearest.evaluation
    ):
        return None

    return nearest.id


def source_view(
    theme: Theme, question: Question, names: Optional[Mapping[str, str]]
) -> dict[str, Any]:
    """
    問いの問題が答えとデータを引き継ぐ元と, これから付ける問題の始まり方と, 比べる相手
    を返す関数

    画面で同じ決まりを書くと食い違うので, 問題を作るときと同じ problem_start と,
    previous_question で決める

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
    view: dict[str, Any]
        source (元の問題. owned_source の値. 引き継がずに作った問題なら None) と,
        start (これから付ける問題の始まり方. start_view の値. もう問題があれば None)
        と, compares_with (compared_view の値) と, switched_from (switched_view
        の値). 問題がまだ無い問いでは, どれも placed_question の問いのもの
    """
    known = known_problems(theme, names)
    placed = placed_question(theme, question, known)
    start = source = None
    if question.problem not in known:
        start = problem_start(theme, placed, known)
        source = start.source if start else None
    elif question.premises and (
        question.passed is not None
        or any(had_problem(item) for item in ancestors(theme, question))
    ):
        # 引き継がずに作った問題には, 元にした問題が無い
        source = source_problem(theme, question, known)
    view = {
        "source": owned_source(theme, source, names),
        "start": start_view(start),
        "compares_with": compared_view(theme, placed),
        "switched_from": switched_view(theme, placed),
    }

    return view


def is_other_choice(evaluation: Evaluation, used: Evaluation) -> bool:
    """
    次の問いで, 前の問いと同じものの代わりに選べる評価かを返す関数

    Parameters
    ----------
    evaluation: Evaluation
        テーマの中の評価
    used: Evaluation
        前の問いを測った評価

    Returns
    ----------
    other: bool
        別のものを測る評価か, 前の問いの評価に後から行を足した評価なら True. 比べる方
        法だけが違う評価なら False
    """
    if evaluation.id == used.id or is_eye_pair(evaluation, used):
        return False
    other = not is_added_pair(evaluation, used) or (
        evaluation.method == used.method
        and len(evaluation.added) > len(used.added)
    )

    return other


def can_remake(
    theme: Theme, question: Question, names: Optional[Mapping[str, str]]
) -> bool:
    """
    問いの今の問題を消したら, 同じ問いから問題を作り直せるかを返す関数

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
    again: bool
        まだ答えておらず, 引き継ぐ元が残っているか, 引き継がずに作り直せれば True
    """
    known = known_problems(theme, names)
    again = (
        question.latest() is None
        and problem_start(theme, question, known) is not None
    )

    return again


def next_view(
    theme: Theme, question: Question, names: Optional[Mapping[str, str]]
) -> list[dict[str, Any]]:
    """
    この問いの答えから足す次の問いで, 前の問いと同じもののほかに測れるものを返す関数

    確定した答えだけで決める. 書きかけの答えは見ない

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
    view: list[dict[str, Any]]
        choice (次の問いの evaluation_choice に送る値. 新しい評価, テーマにあるほかの
        評価の順) と, それを選んだ次の問いの compares_with, source, start (source_view
        と同じ形). 後から行を足した評価があれば, 足す前の評価は入れない. テーマに評価が
        無ければ空
    """
    if not theme.evaluations:
        return []
    known = known_problems(theme, names)
    used = theme.evaluation(asked_evaluation(theme, question))
    choices = [
        item.id
        for item in theme.evaluations
        if not is_replaced(theme, item)
        and (used is None or is_other_choice(item, used))
    ]
    if question.problem is not None or used is not None:
        # 問題の無い問いで何で測るかが決まっていなければ, 答えを確定しても評価はできず,
        # 前の問いと同じものを選ぶのと変わらない
        choices.insert(0, NEW_EVALUATION)
    view = []
    for choice in choices:
        asked = next_asked(theme, question, choice)
        start = problem_start(theme, asked, known)
        source = start.source if start else None
        view.append(
            {
                "choice": choice,
                "compares_with": compared_view(theme, asked),
                "source": owned_source(theme, source, names),
                "start": start_view(start),
            }
        )

    return view


def passed_view(theme: Theme, question: Question) -> Optional[dict[str, Any]]:
    """
    問題を作ったときに渡したデータの記録を, 画面に返す形にする関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    view: Optional[dict[str, Any]]
        current_passed の値から, データが替わったかを見分けるためだけの rest_digest を
        除いたもの. 記録が無ければ None
    """
    passed = current_passed(theme, question)
    view = passed.model_dump(exclude={"rest_digest"}) if passed else None

    return view


def basis_view(
    basis: Basis, names: Optional[Mapping[str, str]]
) -> dict[str, Any]:
    """
    結論か「このままでよい」に残した中身を, 画面に返す形にする関数

    Parameters
    ----------
    basis: Basis
        残した中身
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 読めなければ None

    Returns
    ----------
    view: dict[str, Any]
        記録の項目. 問いの problem は problem_view の値
    """
    view = basis.model_dump(mode="json")
    view["question"]["problem"] = problem_view(basis.question.problem, names)

    return view


def question_view(
    theme: Theme,
    question: Question,
    names: Optional[Mapping[str, str]],
    filled: Mapping[str, Filled],
) -> dict[str, Any]:
    """
    問いを画面に返す形にする関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 読めなければ None
    filled: Mapping[str, Filled]
        read_filled の値

    Returns
    ----------
    view: dict[str, Any]
        記録の項目 (画面で使わない held_digests は除く) に marks (見直しの印),
        unkeepable (問題が消えていて「このままでよい」とできない理由. できるなら
        None), unit (評価に使うデータの数え方), source, start, compares_with,
        switched_from (source_view の値), next_choices (next_view の値), layers
        (layer_starts の値) を足したもの. problem は, 問いも根拠も引き継ぐモデルも借
        りたモデルも残した中身も problem_view の値, begun は begun_view の値, borrows は
        borrows_from の値 (今ある問題が分からなければ False)
    """
    view = question.model_dump(mode="json", exclude={"held_digests"})
    view["passed"] = passed_view(theme, question)
    view["unit"] = passed_unit(theme, question)
    view["problem"] = problem_view(question.problem, names)
    view.update(source_view(theme, question, names))
    view["next_choices"] = next_view(theme, question, names)
    view["layers"] = layer_starts(theme, question, names)
    again = can_remake(theme, question, names)
    view["begun"] = begun_view(question, filled, again)
    view["borrows"] = borrows_from(theme, question, names or {})
    if question.kept:
        view["kept"]["basis"] = basis_view(question.kept.basis, names)
    for past, record in zip(
        view["conclusions"], question.conclusions, strict=True
    ):
        past["basis"] = basis_view(record.basis, names)
        for evidence in past["evidence"]:
            evidence["problem"] = problem_view(evidence["problem"], names)
        if record.carried:
            past["carried"]["problem"] = problem_view(
                record.carried.problem, names
            )
        if record.borrowed:
            past["borrowed"]["problem"] = problem_view(
                record.borrowed.problem, names
            )
    view["marks"] = review_marks(theme, question)
    view["unkeepable"] = unkeepable_text(theme, question, names)

    return view


def theme_view(
    stored: StoredTheme,
    names: Optional[Mapping[str, str]],
    filled: Mapping[str, Filled],
) -> dict[str, Any]:
    """
    テーマを画面に返す形にする関数

    Parameters
    ----------
    stored: StoredTheme
        テーマ
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 読めなければ None
    filled: Mapping[str, Filled]
        read_filled の値

    Returns
    ----------
    view: dict[str, Any]
        id, revision (テーマの今のバージョン. 直す, 消す, 確定するときに
        そのまま送り返す), broken (ファイルを読めないか), reason (読めない
        理由の文), file (読めないファイルの場所), goal, scope, created_at,
        updated_at, evaluations (記録の項目), questions (question_view の
        値), units (評価の識別子から, 評価に使うデータの数え方への表). 読めるテー
        マは reason と file が None, 読めないテーマは goal から後が空
    """
    theme = stored.theme
    if theme is None:
        return {
            "id": stored.id,
            "revision": stored.revision,
            "broken": True,
            "reason": stored.reason,
            "file": shown_path(str(stored.path)),
            "goal": "",
            "scope": None,
            "created_at": None,
            "updated_at": None,
            "evaluations": [],
            "questions": [],
            "units": {},
        }
    view = {
        "id": theme.id,
        "revision": stored.revision,
        "broken": False,
        "reason": None,
        "file": None,
        "goal": theme.goal,
        "scope": theme.scope,
        "created_at": theme.created_at.isoformat(),
        "updated_at": theme.updated_at.isoformat(),
        "evaluations": [
            item.model_dump(mode="json") for item in theme.evaluations
        ],
        "questions": [
            question_view(theme, item, names, filled)
            for item in theme.questions
        ],
        "units": {
            item.id: evaluation_unit(item) for item in theme.evaluations
        },
    }

    return view


def theme_links(
    items: list[StoredTheme],
    names: Mapping[str, str],
    filled: Mapping[str, Filled],
) -> dict[str, dict[str, Any]]:
    """
    テーマに付いている問題ごとに, ホームと問題のページに出す値をまとめる関数

    Parameters
    ----------
    items: list[StoredTheme]
        テーマ (読めないテーマは飛ばす)
    names: Mapping[str, str]
        今ある問題の名前
    filled: Mapping[str, Filled]
        全てのテーマの read_filled の値を合わせたもの

    Returns
    ----------
    links: dict[str, dict[str, Any]]
        問題の識別子から, id と goal (テーマ), question (問いの識別子), order
        (何番目の問いか), answered (答えを確定したか), review (見直しが必要
        か), next (この答えを前提にした問いの question, text, problem. 問題が
        今ある問いを先にし, その中ではまだ答えていない問いを先にする. 問題が
        無いか消えていれば problem は None. 問いが無ければ None), passed
        (問題を作ったときに渡したデータの記録. 無ければ None), unit (そのデータ
        の数え方), uncarried (前の問題で選んだモデルの定義を引き継げなかったか),
        uncarried_settings (段階が答えずに, そのモデルの学習の設定を渡せなかった
        か), begun (begun_view の値), policy (推論の結果でなく, 学習した方策から答え
        る問いか), borrows (この問題に推論の結果が無い間, 前の問いで選んだモデルで答え
        られるか) への表
    """
    links: dict[str, dict[str, Any]] = {}
    for theme in [item.theme for item in items if item.theme]:
        for order, question in enumerate(theme.questions, start=1):
            if question.problem is None or question.problem in links:
                continue
            after = [
                item
                for item in theme.questions
                if any(
                    premise.question == question.id
                    for premise in item.premises
                )
            ]
            after.sort(
                key=lambda item: (
                    item.problem not in names,
                    item.latest() is not None,
                )
            )
            links[question.problem] = {
                "id": theme.id,
                "goal": theme.goal,
                "question": question.id,
                "order": order,
                "answered": question.latest() is not None,
                "review": bool(review_marks(theme, question)),
                "policy": learns_policies(theme, question),
                "borrows": borrows_from(theme, question, names),
                "passed": passed_view(theme, question),
                "unit": passed_unit(theme, question),
                "uncarried": question.uncarried,
                "uncarried_settings": question.uncarried_settings,
                "begun": begun_view(
                    question, filled, can_remake(theme, question, names)
                ),
                "next": {
                    "question": after[0].id,
                    "text": after[0].text,
                    "problem": (
                        after[0].problem if after[0].problem in names else None
                    ),
                }
                if after
                else None,
            }

    return links


async def read_all_filled(
    problems: ThemeProblems,
    items: list[StoredTheme],
    names: Optional[Collection[str]],
) -> dict[str, Filled]:
    """
    選んだ層から始めたときに入れられなかったものが, その後で入ったかを, 全てのテーマで
    読む関数

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    items: list[StoredTheme]
        テーマ (読めないテーマは飛ばす)
    names: Optional[Collection[str]]
        今ある問題の識別子. 読めなければ None

    Returns
    ----------
    filled: dict[str, Filled]
        read_filled の値を合わせたもの (1 つの問題は, 1 つの問いだけに付く)
    """
    stages = problems.owner.for_request(problems.seconds)
    found = await asyncio.gather(
        *(
            read_filled(stages, item.theme, names)
            for item in items
            if item.theme
        )
    )
    filled = {key: value for one in found for key, value in one.items()}

    return filled


async def read_views(
    problems: ThemeProblems, items: list[StoredTheme]
) -> list[dict[str, Any]]:
    """
    テーマの並びを, 今ある問題の名前を読んで画面に返す形にする関数

    問題の設定の段階が答えなくても, テーマと結論は返す

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    items: list[StoredTheme]
        テーマ

    Returns
    ----------
    views: list[dict[str, Any]]
        theme_view の値の並び
    """
    names: Optional[dict[str, str]] = {}
    if any(used_problems(item.theme) for item in items if item.theme):
        names = await known_names(problems)
    filled = await read_all_filled(problems, items, names)
    views = [theme_view(item, names, filled) for item in items]

    return views


async def known_names(problems: ThemeProblems) -> Optional[dict[str, str]]:
    """
    今ある問題の名前を, 分からないこともあるものとして読む関数

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの

    Returns
    ----------
    names: Optional[dict[str, str]]
        ThemeProblems.names の値. 問題の設定の段階が答えなければ None
    """
    names: Optional[dict[str, str]] = None
    with contextlib.suppress(StageError):
        names = await problems.names()

    return names


async def read_view(
    problems: ThemeProblems, stored: StoredTheme
) -> dict[str, Any]:
    """
    開いたか直したテーマの問いと評価を問題にも書き, 画面に返す形にする関数

    開くたびに書くのは, 前に書けなかった問題をそろえるため

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    stored: StoredTheme
        テーマ

    Returns
    ----------
    view: dict[str, Any]
        theme_view の値
    """
    if stored.theme is not None:
        await problems.write(stored.theme)
    view = (await read_views(problems, [stored]))[0]

    return view


async def check_evidence(
    problems: ThemeProblems,
    question: Optional[Question],
    evidence: Sequence[Evidence],
) -> None:
    """
    根拠に選んだ問題が今もあるかを確かめる関数

    前の結論で使った根拠は, 元の問題が消えていても使えるように確かめない. 数の表に
    は元の問題が無いので飛ばす

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    question: Optional[Question]
        結論を確定する問い. まだテーマに無ければ None
    evidence: Sequence[Evidence]
        送られた根拠

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        新しい根拠の問題が一覧に無ければ 400
    StageError
        問題の設定の段階が答えない場合
    """
    used = used_evidence(question) if question else set()
    chosen = {item.source() for item in evidence} - {None, *used}
    await problems.check(
        {source[2] for source in chosen if source is not None},
        MISSING_EVIDENCE,
    )


def add_theme_routes(
    api: FastAPI,
    problems: ThemeProblems,
    store: ThemeStore,
    measures: Measures,
    layers: Layers,
) -> None:
    """
    テーマの API をホームと問題のページの API に足す関数

    トークンと Origin の確認は, 載せる先と同じく ML-Studio の check_token と
    check_origin が行う

    Parameters
    ----------
    api: FastAPI
        ホームと問題のページの API
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    store: ThemeStore
        テーマの記録
    measures: Measures
        前のモデルと同じ行で測った結果を受け取るもの
    layers: Layers
        問いのために, モデルの層ごとに測ってもらうもの

    Returns
    ----------
    None
    """

    @api.exception_handler(ThemeError)
    def theme_refused(request: Request, error: ThemeError) -> JSONResponse:
        """
        断った操作の状態の数と文を返す関数

        Parameters
        ----------
        request: Request
            リクエスト
        error: ThemeError
            断った理由

        Returns
        ----------
        response: JSONResponse
            detail に理由の文を入れた応答
        """
        response = JSONResponse(
            {"detail": error.detail}, status_code=error.status
        )

        return response

    @api.exception_handler(RequestValidationError)
    def invalid_body(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        """
        形の違う内容に, どの項目をどう直すかの文を返す関数

        Parameters
        ----------
        request: Request
            リクエスト
        error: RequestValidationError
            形の違う所

        Returns
        ----------
        response: JSONResponse
            detail に最初の 1 か所の文を入れた 422
        """
        response = JSONResponse(
            {"detail": invalid_text(error.errors())}, status_code=422
        )

        return response

    @api.exception_handler(400)
    def unreadable_body(request: Request, error: Exception) -> JSONResponse:
        """
        送られた内容を FastAPI が読めないときの 400 を, 日本語の文で返す関数

        この API が断る 400 は ThemeError で返すので, ここには来ない

        Parameters
        ----------
        request: Request
            リクエスト
        error: Exception
            文字コードの違う内容か, 深すぎる JSON のエラー

        Returns
        ----------
        response: JSONResponse
            400
        """
        response = JSONResponse({"detail": UNREADABLE_BODY}, status_code=400)

        return response

    @api.get("/themes")
    async def list_themes() -> dict[str, Any]:
        """
        テーマの一覧を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, Any]
            items (theme_view の値. 更新の新しい順で, 読めないテーマは最後)
        """
        items = await run_in_threadpool(store.list_all)
        body = {"items": await read_views(problems, items)}

        return body

    @api.post("/themes", status_code=201)
    async def create_theme(body: ThemeStart) -> dict[str, Any]:
        """
        テーマを作る関数

        Parameters
        ----------
        body: ThemeStart
            goal (目指すこと), scope (使う範囲. 任意), question (評価も問題も無い
            1 つ目の問い. 任意)

        Returns
        ----------
        view: dict[str, Any]
            作ったテーマ (theme_view の値)
        """
        stored = await run_in_threadpool(store.create, body)
        view = await read_view(problems, stored)

        return view

    @api.get("/themes/{theme_id}")
    async def get_theme(theme_id: str) -> dict[str, Any]:
        """
        テーマを 1 つ返す関数 (無いテーマは 404)

        Parameters
        ----------
        theme_id: str
            テーマの識別子

        Returns
        ----------
        view: dict[str, Any]
            theme_view の値. ファイルを読めないテーマは broken が真で,
            理由とファイルの場所が付く
        """
        stored = await run_in_threadpool(store.read, theme_id)
        view = await read_view(problems, stored)

        return view

    @api.put("/themes/{theme_id}")
    async def update_theme(theme_id: str, body: ThemeEdit) -> dict[str, Any]:
        """
        テーマの目指すことと使う範囲を直す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        body: ThemeEdit
            goal, scope と, 見ていたテーマの revision. 送らない任意の項目は
            空にする

        Returns
        ----------
        view: dict[str, Any]
            直したテーマ (theme_view の値)
        """
        stored = await run_in_threadpool(store.update, theme_id, body)
        view = await read_view(problems, stored)

        return view

    @api.delete("/themes/{theme_id}")
    async def delete_theme(theme_id: str, revision: str) -> dict[str, str]:
        """
        テーマを消す関数 (付いている問題は消さない)

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        revision: str
            見ていたテーマの revision (クエリで送る)

        Returns
        ----------
        body: dict[str, str]
            消したテーマの id
        """
        found = await run_in_threadpool(store.read, theme_id)
        check_seen(found, revision)
        remove = functools.partial(store.delete, theme_id, revision)
        measured = await layers.keys(theme_id)
        if found.theme is None:
            await run_in_threadpool(remove)
        else:
            gone = [item.problem for item in found.theme.questions]
            await problems.detach(found.theme, gone, remove)
        await layers.release(measured)

        return {"id": theme_id}

    @api.post("/themes/{theme_id}/evaluations", status_code=201)
    async def add_evaluation(
        theme_id: str, body: EvaluationInput
    ) -> dict[str, Any]:
        """
        評価を足す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        body: EvaluationInput
            name, metric, guards, method, conditions, data

        Returns
        ----------
        view: dict[str, Any]
            足したテーマ (theme_view の値. 足した評価は最後)
        """
        stored = await run_in_threadpool(store.add_evaluation, theme_id, body)
        view = await read_view(problems, stored)

        return view

    @api.put("/themes/{theme_id}/evaluations/{evaluation_id}")
    async def update_evaluation(
        theme_id: str, evaluation_id: str, body: EvaluationEdit
    ) -> dict[str, Any]:
        """
        評価を直す関数

        名前のほかを直すと, その評価で結論を確定した問いに見直しの印が付く.
        前の中身は, 確定した結論に残っている

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        evaluation_id: str
            評価の識別子
        body: EvaluationEdit
            評価の全ての項目と, 見ていたテーマの revision. 送らない任意の
            項目は空にする

        Returns
        ----------
        view: dict[str, Any]
            直したテーマ (theme_view の値)
        """
        stored = await run_in_threadpool(
            store.update_evaluation, theme_id, evaluation_id, body
        )
        view = await read_view(problems, stored)

        return view

    @api.delete("/themes/{theme_id}/evaluations/{evaluation_id}")
    async def delete_evaluation(
        theme_id: str, evaluation_id: str, revision: str
    ) -> dict[str, Any]:
        """
        評価を消す関数 (問いが使っている評価と, 消すと行を足した回数が分からなくなる
        評価は 409)

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        evaluation_id: str
            評価の識別子
        revision: str
            見ていたテーマの revision (クエリで送る)

        Returns
        ----------
        view: dict[str, Any]
            消したテーマ (theme_view の値)
        """
        names = await known_names(problems)
        stored = await run_in_threadpool(
            store.delete_evaluation, theme_id, evaluation_id, revision, names
        )
        view = await read_view(problems, stored)

        return view

    @api.post("/themes/{theme_id}/questions", status_code=201)
    async def add_question(
        theme_id: str, body: QuestionInput
    ) -> dict[str, Any]:
        """
        問いを足す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        body: QuestionInput
            text, kind, evaluation (問題の無い問いでは任意), line, margin,
            compare, premises (前提にする問いの question と, 見ていた結論の番号の
            conclusion), problem

        Returns
        ----------
        view: dict[str, Any]
            足したテーマ (theme_view の値. 足した問いは最後)
        """
        if body.problem is not None:
            await problems.check({body.problem}, MISSING_ATTACHED)
        stored = await run_in_threadpool(store.add_question, theme_id, body)
        view = await read_view(problems, stored)

        return view

    @api.put("/themes/{theme_id}/questions/{question_id}")
    async def update_question(
        theme_id: str, question_id: str, body: QuestionEdit
    ) -> dict[str, Any]:
        """
        問いを直す関数 (確定した結論は変えない)

        線, 気にしない差の範囲, 比べるものを直すと, 結論を確定した問いに
        見直しの印が付く. 文だけを直しても付かない. 前提を変えないときは,
        応答の premises をそのまま送り返す (番号を最新にして送ると, 「このまま
        でよい」を選んでいないのに, 前提の答えが変わった印が消えるため)

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: QuestionEdit
            問いの全ての項目と, 見ていたテーマの revision. 送らない任意の
            項目は空にする

        Returns
        ----------
        view: dict[str, Any]
            直したテーマ (theme_view の値)
        """
        # 前から付いている問題は, 消えていても問いを直せるように確かめない
        found = await run_in_threadpool(store.read, theme_id)
        seen = open_theme(found, body.revision)
        before = get_question(seen, question_id).problem
        if body.problem is not None and body.problem != before:
            await problems.check({body.problem}, MISSING_ATTACHED)
        moves = body.problem != before
        names = await known_names(problems) if moves and before else None
        stored = await problems.detach(
            seen,
            [before] if moves else [],
            functools.partial(
                store.update_question, theme_id, question_id, body, names
            ),
        )
        view = await read_view(problems, stored)

        return view

    @api.delete("/themes/{theme_id}/questions/{question_id}")
    async def delete_question(
        theme_id: str, question_id: str, revision: str
    ) -> dict[str, Any]:
        """
        問いを, 確定した結論ごと消す関数

        付いている問題は消さない. ほかの問いが前提にしている問いは 409

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        revision: str
            見ていたテーマの revision (クエリで送る)

        Returns
        ----------
        view: dict[str, Any]
            消したテーマ (theme_view の値)
        """
        found = await run_in_threadpool(store.read, theme_id)
        seen = open_theme(found, revision)
        problem = get_question(seen, question_id).problem
        names = await known_names(problems) if problem else None
        stored = await problems.detach(
            seen,
            [problem],
            functools.partial(
                store.delete_question, theme_id, question_id, revision, names
            ),
        )
        await layers.forget(theme_id, question_id)
        view = await read_view(problems, stored)

        return view

    @api.post(
        "/themes/{theme_id}/questions/{question_id}/conclusions",
        status_code=201,
    )
    async def confirm_conclusion(
        theme_id: str, question_id: str, body: ConclusionInput
    ) -> dict[str, Any]:
        """
        問いの結論を確定する関数 (前に確定した結論の後ろに足す)

        評価の決まっていない問題の答えは, 何で測るかも一緒に送る POST
        /problems/{識別子}/answer で確定する

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: ConclusionInput
            answer, verdict, evidence, limits, next, carries (次の問いに引き
            継ぐモデル) と, 見ていたテーマの revision, 前のモデルの推論の結果の
            previous

        Returns
        ----------
        view: dict[str, Any]
            足したテーマ (theme_view の値)
        """
        found = await run_in_threadpool(store.read, theme_id)
        seen = open_theme(found, body.revision)
        question = get_question(seen, question_id)
        if question.problem is not None and question.evaluation is None:
            raise ThemeError(409, UNSETTLED)
        await check_evidence(problems, question, body.evidence)
        await layers.check(theme_id, question, body.evidence)
        # 問題の無い問いには, 元にする推論の結果が無い
        needs_line, borrowed, candidates = True, None, None
        carried = carried_record(
            seen,
            question,
            body,
            await problems.names() if body.carries else (),
            body.previous,
        )
        if question.problem is not None:
            # 測れなかったのを見て書いた答えなら, もう一度は待たせない
            source, standing = await measures.look_saved(
                found, question, wait=is_answered(body.evidence)
            )
            check_answer(standing, question.kind, body)
            body = with_fixed(
                body,
                standing.measured,
                standing.unchecked,
                standing.looked,
                standing.gone,
            )
            needs_line = standing.choices.needs_line
            borrowed = borrowed_record(source.lent, source.result)
            candidates = await measures.count_compared(
                (found, question), source, standing, body.carries
            )
        stored = await run_in_threadpool(
            store.confirm,
            theme_id,
            question_id,
            body,
            needs_line,
            carried,
            borrowed,
            candidates,
        )
        view = await read_view(problems, stored)

        return view

    @api.post(
        "/themes/{theme_id}/questions/{question_id}/answer", status_code=201
    )
    async def answer_question(
        theme_id: str, question_id: str, body: QuestionAnswer
    ) -> dict[str, Any]:
        """
        問題の無い問いの答えを確定し, 次の問いを足す関数

        次の問いの問題も作るなら, 続けて POST
        /themes/{識別子}/questions/{次の問い}/problem を呼ぶ

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: QuestionAnswer
            question (今の問い), conclusion (答え. 送らなければ, 前に確定した答えの
            まま次の問いだけを足し, 問いも直さない), next_question (次の問い. 任意)
            と, 見ていたテーマの revision

        Returns
        ----------
        view: dict[str, Any]
            theme (theme_view の値), question (答えを確定した問いの識別子),
            next_question (次の問いの識別子. 送らなければ None)

        Raises
        ----------
        ThemeError
            問題のある問いは 409. ほかは ThemeStore.answer_open と同じ場合
        """
        found = await run_in_threadpool(store.read, theme_id)
        question = get_question(open_theme(found, body.revision), question_id)
        if body.conclusion is not None:
            await check_evidence(problems, question, body.conclusion.evidence)
            await layers.check(theme_id, question, body.conclusion.evidence)
            if body.conclusion.carries is not None:
                raise ThemeError(400, NO_NEW)
        answered = await run_in_threadpool(
            store.answer_open, theme_id, question_id, body
        )
        view = {
            "theme": await read_view(problems, answered.stored),
            "question": answered.question_id,
            "next_question": answered.next_id,
        }

        return view

    @api.post("/themes/{theme_id}/questions/{question_id}/kept")
    async def keep_question(
        theme_id: str, question_id: str, body: Seen
    ) -> dict[str, Any]:
        """
        見直しの印の付いた問いを「このままでよい」とする関数

        今の線と評価で確定できない答えは, 確定するときと同じ確認で断る. 問題が
        消えた問いは, 測り直すことも答え直すこともできない. 線か評価が変わって
        いれば断り, 前提の答えが変わっただけなら, 測り直していないことを残して
        認める

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: Seen
            見ていたテーマの revision

        Returns
        ----------
        view: dict[str, Any]
            印の消えたテーマ (theme_view の値)

        Raises
        ----------
        ThemeError
            前の答えのままにできなければ 409. ほかは ThemeStore.keep と同じ
            場合
        """
        found = await run_in_threadpool(store.read, theme_id)
        seen = open_theme(found, body.revision)
        question = get_question(seen, question_id)
        latest, unmeasured = question.latest(), None
        if (
            question.problem is not None
            and latest is not None
            and review_marks(seen, question)
        ):
            names = await problems.names()
            unkeepable = unkeepable_text(seen, question, names)
            if unkeepable is not None:
                raise ThemeError(409, unkeepable)
            if question.problem in names:
                source, standing = await measures.look_saved(
                    found, question, wait=True
                )
                check_kept(source, standing, question)
            elif is_answered(latest.evidence):
                unmeasured = KEPT_UNMEASURED
        stored = await run_in_threadpool(
            store.keep, theme_id, question_id, body, unmeasured
        )
        view = await read_view(problems, stored)

        return view
