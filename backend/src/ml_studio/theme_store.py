"""
テーマの記録を ML-Studio の保存場所に読み書きするモジュール

1 つのテーマを themes/<id>/theme.yaml の 1 つのファイルに置く. 問いどうし,
評価, 前提のつながりの決まりは, 書く前にここで確かめる
"""

import os
import re
import shutil
import tempfile
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

import yaml

from ml_studio.settings import get_data_dir
from ml_studio.theme_records import (
    KIND_NAMES,
    VERDICT_NAMES,
    Basis,
    BasisQuestion,
    Conclusion,
    ConclusionInput,
    Evaluation,
    EvaluationInput,
    KeepInput,
    Kept,
    Premise,
    Question,
    QuestionInput,
    Theme,
    ThemeInput,
    current_versions,
    has_loop,
    now_stamp,
    premise_links,
    review_marks,
    same_versions,
)

# 保存場所の中の, テーマを置くディレクトリとファイルの名前
THEMES_DIR_NAME = "themes"
THEME_FILE = "theme.yaml"

# テーマ, 評価, 問いの識別子の形 (保存場所の外を指せないように)
ID_PATTERN = re.compile(r"[0-9a-f]{12}")

# 読めないテーマのファイルのエラー (形の違うファイルの pydantic のエラーと
# 文字コードのエラーは ValueError に入る)
READ_ERRORS = (OSError, ValueError, yaml.YAMLError)

# エラーの文に入れる, 問いの文と目指すことの字数の上限
SHOWN_CHARS = 40

# 断るときの文
MISSING_THEME = "このテーマは一覧にありません。"
MISSING_EVALUATION = "この評価はテーマにありません。"
MISSING_QUESTION = "この問いはテーマにありません。"
BROKEN_THEME = (
    "このテーマのファイルを読めないので、変えられません。ファイルを直すか、"
    "テーマを消してください。"
)
CHANGED_VERSIONS = (
    "見ている間に、問いの線、評価、前提の結論のどれかが変わりました。"
    "読み直してから、もう一度選んでください。"
)
UNSAVED = (
    "テーマを保存できませんでした。ML-Studio の保存場所に書き込めるかを"
    "確かめてください。"
)


# テーマの操作を断ったことを表すエラー (画面に返す状態の数と文)
class ThemeError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def new_id() -> str:
    """
    新しい識別子を作る関数

    Parameters
    ----------
    None

    Returns
    ----------
    identifier: str
        12 桁の 16 進
    """
    identifier = uuid.uuid4().hex[:12]

    return identifier


def shown(text: str) -> str:
    """
    エラーの文に入れる, 問いか目指すことの短い形を返す関数

    Parameters
    ----------
    text: str
        文

    Returns
    ----------
    short: str
        SHOWN_CHARS 字まで. 超えたら切って「…」を付けた文
    """
    short = text if len(text) <= SHOWN_CHARS else text[: SHOWN_CHARS - 1] + "…"

    return short


def id_first(value: Any) -> Any:
    """
    辞書の並びで, 形のバージョンと識別子を先頭にそろえる関数

    ファイルを人が読むときに, どの評価と問いかが最初に分かるようにするため

    Parameters
    ----------
    value: Any
        記録の値

    Returns
    ----------
    ordered: Any
        中の辞書まで並べ直した値
    """
    if isinstance(value, dict):
        heads = [key for key in ("format_version", "id") if key in value]
        keys = [*heads, *(key for key in value if key not in heads)]
        return {key: id_first(value[key]) for key in keys}
    if isinstance(value, list):
        return [id_first(item) for item in value]

    return value


def write_atomic(path: Path, text: str) -> None:
    """
    ファイルを一時ファイルに書き終えてから置き換える関数

    書いている途中で止まっても, 前の中身がそのまま残る

    Parameters
    ----------
    path: Path
        書くファイル (親のディレクトリはあること)
    text: str
        中身

    Returns
    ----------
    None

    Raises
    ----------
    OSError
        書き込めない場合 (前の中身は変わらない)
    """
    # 同じディレクトリの一時ファイルに書き, ディスクに届いてから置き換え.
    # 一時ファイルは本人だけが読める権限で作られる. 記録には使う人の課題の
    # 中身が入るので, その権限のまま置く
    handle, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def get_evaluation(theme: Theme, evaluation_id: str) -> Evaluation:
    """
    テーマの評価を返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    evaluation_id: str
        評価の識別子

    Returns
    ----------
    found: Evaluation
        評価

    Raises
    ----------
    ThemeError
        無い評価は 404
    """
    found = theme.evaluation(evaluation_id)
    if found is None:
        raise ThemeError(404, MISSING_EVALUATION)

    return found


def get_question(theme: Theme, question_id: str) -> Question:
    """
    テーマの問いを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question_id: str
        問いの識別子

    Returns
    ----------
    found: Question
        問い

    Raises
    ----------
    ThemeError
        無い問いは 404
    """
    found = theme.question(question_id)
    if found is None:
        raise ThemeError(404, MISSING_QUESTION)

    return found


def pick_premises(
    theme: Theme, wanted: list[str], before: list[Premise]
) -> list[Premise]:
    """
    前提に選んだ問いから, 前提にする結論を決める関数

    前から前提にしていた問いは, 選んだときの結論の番号を残す (問いの文を
    直しただけで, 見直しの印が消えないようにするため). 新しく選んだ問いは
    最後の結論にする

    Parameters
    ----------
    theme: Theme
        テーマ
    wanted: list[str]
        前提の問いの識別子 (同じものは 1 つにまとめる)
    before: list[Premise]
        直す前の前提

    Returns
    ----------
    premises: list[Premise]
        wanted の順の前提

    Raises
    ----------
    ThemeError
        テーマに無い問いは 400, まだ結論の無い問いは 409
    """
    kept = {item.question: item for item in before}
    premises = []
    for question_id in dict.fromkeys(wanted):
        found = theme.question(question_id)
        if found is None:
            raise ThemeError(400, "前提に選んだ問いがテーマにありません。")
        latest = found.latest()
        if latest is None:
            raise ThemeError(
                409,
                f"問い「{shown(found.text)}」はまだ結論を確定していないので、"
                "前提にできません。",
            )
        premises.append(
            kept.get(question_id)
            or Premise(question=question_id, conclusion=latest.version)
        )

    return premises


def build_question(
    theme: Theme, data: QuestionInput, before: Optional[Question]
) -> Question:
    """
    送られた項目から, テーマに置く問いを作る関数

    Parameters
    ----------
    theme: Theme
        テーマ (変えない)
    data: QuestionInput
        送られた項目
    before: Optional[Question]
        直す前の問い. 新しい問いは None

    Returns
    ----------
    question: Question
        置く問い. 確定した結論と「このままでよい」は直す前のまま

    Raises
    ----------
    ThemeError
        無い評価か無い問いを指す場合は 400. 前提が輪になる場合, 結論の無い
        問いを前提にした場合, 結論のある問いの問い方を変えた場合は 409
    """
    if theme.evaluation(data.evaluation) is None:
        raise ThemeError(400, "選んだ評価がテーマにありません。")

    # 問い方で答えの形が決まるので, 結論のある問いの問い方は変えない
    if before is not None and before.conclusions and before.kind != data.kind:
        raise ThemeError(
            409,
            "結論を確定した問いの問い方は変えられません。新しい問いを足して"
            "ください。",
        )

    premises = pick_premises(
        theme, data.premises, before.premises if before else []
    )
    question = Question(
        **data.model_dump(exclude={"premises"}),
        id=before.id if before else new_id(),
        premises=premises,
        kept=before.kept if before else None,
        conclusions=before.conclusions if before else [],
    )

    # 直した後の前提をたどって, 元の問いに戻らないかの確認
    links = premise_links(theme)
    links[question.id] = [item.question for item in premises]
    if has_loop(links):
        raise ThemeError(
            409,
            "この前提を選ぶと、問いどうしが互いの結論を前提にして輪になり"
            "ます。前提を選び直してください。",
        )

    return question


def check_verdict(question: Question, data: ConclusionInput) -> None:
    """
    「使ってよいか」の答えの値が, 問い方に合うかを確かめる関数

    Parameters
    ----------
    question: Question
        結論を確定する問い
    data: ConclusionInput
        送られた結論

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        「使ってよいか」の問いに値が無い場合と, ほかの問い方に値がある場合は
        400
    """
    names = "、".join(VERDICT_NAMES.values())
    if question.kind == "usable" and data.verdict is None:
        raise ThemeError(
            400,
            f"答えを {names} のどれかから選んでください。まだ言い切れないとき"
            "は、結論を確定せずに問いを開いたままにしてください。",
        )
    if question.kind != "usable" and data.verdict is not None:
        raise ThemeError(
            400,
            f"{names} の答えは、「{KIND_NAMES['usable']}」の問いだけで選べ"
            "ます。",
        )


def confirmed_basis(theme: Theme, question: Question) -> Basis:
    """
    結論に残す, 今の問いと評価の中身を作る関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        結論を確定する問い

    Returns
    ----------
    basis: Basis
        問いの文, 線, 気にしない差の範囲, 比べるものと, 評価の写し
    """
    basis = Basis(
        question=BasisQuestion(
            text=question.text,
            line=question.line,
            margin=question.margin,
            compare=list(question.compare),
        ),
        evaluation=get_evaluation(theme, question.evaluation).model_copy(
            deep=True
        ),
    )

    return basis


# テーマの記録を読み書きするクラス
class ThemeStore:
    def __init__(self, themes_dir: Optional[Path] = None):
        # テーマの保存場所を保存 (書き込むときに作成)
        self.themes_dir = themes_dir or get_data_dir() / THEMES_DIR_NAME
        # 書き換えは 1 つずつ (1 つの問題を 1 つの問いにだけ付ける決まりは
        # 全てのテーマを見て確かめるので, テーマごとには分けない)
        self.lock = threading.Lock()

    def place(self, theme_id: str) -> Path:
        """
        テーマのファイルの場所を返す関数

        Parameters
        ----------
        theme_id: str
            識別子

        Returns
        ----------
        path: Path
            theme.yaml の場所

        Raises
        ----------
        ThemeError
            形の違う識別子か, 無いテーマは 404
        """
        if not ID_PATTERN.fullmatch(theme_id):
            raise ThemeError(404, MISSING_THEME)
        path = self.themes_dir / theme_id / THEME_FILE
        if not path.is_file():
            raise ThemeError(404, MISSING_THEME)

        return path

    def read(self, theme_id: str) -> Optional[Theme]:
        """
        テーマを読む関数

        Parameters
        ----------
        theme_id: str
            識別子

        Returns
        ----------
        theme: Optional[Theme]
            テーマ. ファイルはあるが読めなければ None

        Raises
        ----------
        ThemeError
            無いテーマは 404
        """
        path = self.place(theme_id)
        try:
            theme = Theme.model_validate(
                yaml.safe_load(path.read_text(encoding="utf-8"))
            )
            # 手でコピーしたフォルダの記録を, 元のテーマと取り違えない
            if theme.id != theme_id:
                raise ValueError("識別子がフォルダの名前と違います。")
        except READ_ERRORS:
            return None

        return theme

    def list_all(self) -> list[tuple[str, Optional[Theme]]]:
        """
        テーマを, 更新の新しい順に返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        items: list[tuple[str, Optional[Theme]]]
            識別子とテーマの組. 読めないテーマは None にして最後に並べる
        """
        # 保存場所が無ければ空 (読むだけでは作らない)
        if not self.themes_dir.is_dir():
            return []
        found = []
        for child in sorted(self.themes_dir.iterdir()):
            try:
                found.append((child.name, self.read(child.name)))
            except ThemeError:
                # テーマでないフォルダと, 読む間に消えたテーマ
                continue
        readable = [item for item in found if item[1] is not None]
        readable.sort(
            key=lambda item: item[1].updated_at.timestamp() if item[1] else 0,
            reverse=True,
        )
        items = [*readable, *(item for item in found if item[1] is None)]

        return items

    def write(self, theme: Theme) -> None:
        """
        テーマをファイルに書く関数 (ロックは呼び出し側が取る)

        Parameters
        ----------
        theme: Theme
            テーマ

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            書き込めない場合は 500
        """
        path = self.themes_dir / theme.id / THEME_FILE
        text = yaml.safe_dump(
            id_first(theme.model_dump(mode="json")),
            allow_unicode=True,
            sort_keys=False,
        )
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, text)
        except OSError as error:
            raise ThemeError(500, UNSAVED) from error

    def change(self, theme_id: str, edit: Callable[[Theme], None]) -> Theme:
        """
        テーマを読み, 直して書く関数

        読んでから書くまでを 1 つずつ行うので, 同時に直しても片方の直しが
        消えない

        Parameters
        ----------
        theme_id: str
            識別子
        edit: Callable[[Theme], None]
            テーマを直す関数 (断るときは ThemeError を出す)

        Returns
        ----------
        theme: Theme
            直したテーマ. 中身が変わらなければ書かず, 更新の時刻も変えない

        Raises
        ----------
        ThemeError
            無いテーマは 404, 読めないテーマは 409, 書き込めない場合は 500,
            ほかは edit が断った場合
        """
        with self.lock:
            theme = self.read(theme_id)
            if theme is None:
                raise ThemeError(409, BROKEN_THEME)
            before = theme.model_copy(deep=True)
            edit(theme)
            if theme != before:
                theme.updated_at = now_stamp()
                self.write(theme)

        return theme

    def check_free(self, problem: str, question_id: Optional[str]) -> None:
        """
        問題がほかの問いに付いていないかを確かめる関数 (ロックは呼び出し側が
        取る)

        読めないテーマは中身が分からないので見ない

        Parameters
        ----------
        problem: str
            付ける問題の識別子
        question_id: Optional[str]
            付ける先の問いの識別子. 新しい問いは None

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            ほかの問いに付いていれば 409
        """
        for _, theme in self.list_all():
            for item in theme.questions if theme else []:
                if item.problem == problem and item.id != question_id:
                    raise ThemeError(
                        409,
                        "この問題は、もう別の問いに付いています (テーマ"
                        f"「{shown(theme.goal if theme else '')}」の問い"
                        f"「{shown(item.text)}」)。1 つの問題は 1 つの問いに"
                        "だけ付けられます。",
                    )

    def create(self, data: ThemeInput) -> Theme:
        """
        新しいテーマを置く関数

        Parameters
        ----------
        data: ThemeInput
            目指すことと使う範囲

        Returns
        ----------
        theme: Theme
            置いたテーマ (評価と問いは空)

        Raises
        ----------
        ThemeError
            書き込めない場合は 500
        """
        stamp = now_stamp()
        theme = Theme(
            **data.model_dump(),
            id=new_id(),
            created_at=stamp,
            updated_at=stamp,
        )
        with self.lock:
            self.write(theme)

        return theme

    def update(self, theme_id: str, data: ThemeInput) -> Theme:
        """
        テーマの目指すことと使う範囲を直す関数

        Parameters
        ----------
        theme_id: str
            識別子
        data: ThemeInput
            目指すことと使う範囲

        Returns
        ----------
        theme: Theme
            直したテーマ

        Raises
        ----------
        ThemeError
            change と同じ場合
        """

        def edit(theme: Theme) -> None:
            theme.goal = data.goal
            theme.scope = data.scope

        theme = self.change(theme_id, edit)

        return theme

    def delete(self, theme_id: str) -> None:
        """
        テーマを, 確定した結論ごと消す関数

        読めないテーマも消せる. 消している途中で止まっても半分だけ残った
        テーマが一覧に出ないように, 識別子の形でない名前に変えてから消す

        Parameters
        ----------
        theme_id: str
            識別子

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            無いテーマは 404, 消せない場合は 500
        """
        with self.lock:
            place = self.place(theme_id).parent
            removing = self.themes_dir / f".removing-{uuid.uuid4().hex}"
            try:
                place.rename(removing)
            except OSError as error:
                raise ThemeError(500, UNSAVED) from error
        shutil.rmtree(removing, ignore_errors=True)

    def add_evaluation(self, theme_id: str, data: EvaluationInput) -> Theme:
        """
        テーマの評価の最後に, 新しい評価を足す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        data: EvaluationInput
            評価の項目

        Returns
        ----------
        theme: Theme
            足したテーマ

        Raises
        ----------
        ThemeError
            change と同じ場合
        """

        def edit(theme: Theme) -> None:
            theme.evaluations.append(
                Evaluation(**data.model_dump(), id=new_id())
            )

        theme = self.change(theme_id, edit)

        return theme

    def update_evaluation(
        self, theme_id: str, evaluation_id: str, data: EvaluationInput
    ) -> Theme:
        """
        評価を直す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        evaluation_id: str
            評価の識別子
        data: EvaluationInput
            評価の項目

        Returns
        ----------
        theme: Theme
            直したテーマ

        Raises
        ----------
        ThemeError
            無い評価は 404, ほかは change と同じ場合
        """

        def edit(theme: Theme) -> None:
            index = theme.evaluations.index(
                get_evaluation(theme, evaluation_id)
            )
            theme.evaluations[index] = Evaluation(
                **data.model_dump(), id=evaluation_id
            )

        theme = self.change(theme_id, edit)

        return theme

    def delete_evaluation(self, theme_id: str, evaluation_id: str) -> Theme:
        """
        評価を消す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        evaluation_id: str
            評価の識別子

        Returns
        ----------
        theme: Theme
            消したテーマ

        Raises
        ----------
        ThemeError
            無い評価は 404, 問いが使っていれば 409, ほかは change と同じ
            場合. 今の問いが使っていなければ, 前の結論が使っていても消せる
            (確定したときの評価の中身は, 結論に残っているため)
        """

        def edit(theme: Theme) -> None:
            found = get_evaluation(theme, evaluation_id)
            for item in theme.questions:
                if item.evaluation == evaluation_id:
                    raise ThemeError(
                        409,
                        f"問い「{shown(item.text)}」がこの評価を使っているので、"
                        "消せません。",
                    )
            theme.evaluations.remove(found)

        theme = self.change(theme_id, edit)

        return theme

    def add_question(self, theme_id: str, data: QuestionInput) -> Theme:
        """
        テーマの問いの最後に, 新しい問いを足す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        data: QuestionInput
            問いの項目

        Returns
        ----------
        theme: Theme
            足したテーマ

        Raises
        ----------
        ThemeError
            問題がほかの問いに付いていれば 409, ほかは build_question と
            change と同じ場合
        """

        def edit(theme: Theme) -> None:
            question = build_question(theme, data, None)
            if question.problem is not None:
                self.check_free(question.problem, None)
            theme.questions.append(question)

        theme = self.change(theme_id, edit)

        return theme

    def update_question(
        self, theme_id: str, question_id: str, data: QuestionInput
    ) -> Theme:
        """
        問いを直す関数 (確定した結論は変えない)

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        data: QuestionInput
            問いの項目

        Returns
        ----------
        theme: Theme
            直したテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404, 問題がほかの問いに付いていれば 409, ほかは
            build_question と change と同じ場合
        """

        def edit(theme: Theme) -> None:
            before = get_question(theme, question_id)
            question = build_question(theme, data, before)
            if question.problem is not None:
                self.check_free(question.problem, question_id)
            theme.questions[theme.questions.index(before)] = question

        theme = self.change(theme_id, edit)

        return theme

    def delete_question(self, theme_id: str, question_id: str) -> Theme:
        """
        問いを, 確定した結論ごと消す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子

        Returns
        ----------
        theme: Theme
            消したテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404. ほかの問いが前提にしているか, この問いの結論を
            前提に確定した結論が残っていれば 409 (何を前提にした結論かが
            分からなくなるため). ほかは change と同じ場合
        """

        def edit(theme: Theme) -> None:
            found = get_question(theme, question_id)
            for item in theme.questions:
                if item.id == question_id:
                    continue
                premises = [
                    *item.premises,
                    *(
                        premise
                        for past in item.conclusions
                        for premise in past.versions.premises
                    ),
                ]
                if any(
                    premise.question == question_id for premise in premises
                ):
                    raise ThemeError(
                        409,
                        f"問い「{shown(item.text)}」がこの問いの結論を前提に"
                        "しているので、消せません。",
                    )
            theme.questions.remove(found)

        theme = self.change(theme_id, edit)

        return theme

    def confirm(
        self, theme_id: str, question_id: str, data: ConclusionInput
    ) -> Theme:
        """
        問いの結論を確定し, 前の結論の後ろに足す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        data: ConclusionInput
            結論. versions は, 人が見ていた問いのバージョン

        Returns
        ----------
        theme: Theme
            足したテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404, 答えの値が問い方に合わなければ 400, versions が
            今のバージョンと違えば 409 (見ていない線, 評価, 前提に基づく結論に
            しないため), ほかは change と同じ場合
        """

        def edit(theme: Theme) -> None:
            question = get_question(theme, question_id)
            check_verdict(question, data)
            if not same_versions(
                data.versions, current_versions(theme, question)
            ):
                raise ThemeError(409, CHANGED_VERSIONS)
            latest = question.latest()
            question.conclusions.append(
                Conclusion(
                    **data.model_dump(),
                    basis=confirmed_basis(theme, question),
                    version=latest.version + 1 if latest else 1,
                    confirmed_at=now_stamp(),
                )
            )
            # 前の結論についての「このままでよい」は, 新しい結論には効かない
            question.kept = None

        theme = self.change(theme_id, edit)

        return theme

    def keep(self, theme_id: str, question_id: str, data: KeepInput) -> Theme:
        """
        見直しの印の付いた問いを「このままでよい」とし, そのときのバージョンを
        記録する関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        data: KeepInput
            人が見ていた問いのバージョン

        Returns
        ----------
        theme: Theme
            記録したテーマ. 印の無い問いは何も書かない

        Raises
        ----------
        ThemeError
            無い問いは 404, versions が今のバージョンと違えば 409 (見て
            いない変更まで「このままでよい」としないため), ほかは change と
            同じ場合
        """

        def edit(theme: Theme) -> None:
            question = get_question(theme, question_id)
            if not same_versions(
                data.versions, current_versions(theme, question)
            ):
                raise ThemeError(409, CHANGED_VERSIONS)
            if review_marks(theme, question):
                question.kept = Kept(
                    versions=data.versions, kept_at=now_stamp()
                )

        theme = self.change(theme_id, edit)

        return theme
