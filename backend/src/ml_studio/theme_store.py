"""
テーマの記録を ML-Studio の保存場所に読み書きするモジュール

1 つのテーマの記録を themes/<id>/theme.yaml の 1 つのファイルに置く. 問い
どうし, 評価, 前提のつながりの決まりは, 書く前にここで確かめる. 評価に取り
分けた行の表は, 同じテーマのフォルダの evaluations/ に置く (元の問題を消しても
残り, テーマを消すと一緒に消えるように)

まだテーマに付いていない問題を測るときは, 答えを確定したときに使うテーマの
フォルダを先に作り, 行の表と, どの問題のものかを書いた first.json だけを置く.
theme.yaml が無いフォルダは, テーマとして一覧に出ない. 答えを確定したら
theme.yaml を書いて, first.json を消す. 強化学習の問題では, 人が環境を確かめたと
きに, 行の表の代わりに環境のコピーと trial.json を置く. テーマの中の, 評価をまだ
決めていない問いの問題では, 新しいフォルダを作らず, そのテーマのフォルダに置く
(記録の名前には, ほかの問いのものと混ざらないように問題の識別子を付ける). 答えを確
定した後に取り直した行は, 同じ名前の付け方で again-<問題の識別子>.json に置く

取り分けた行の記録は, 取り分けたとき, 後から行を足したとき, 答えを確定したときに書き
換わる. どれも時間のかかる仕事の後に書くので, 書くロックの中で読み直し, 仕事を始めた
ときの記録のままでなければ断る. 後に書いたほうが, 先に書いたものを黙って消さないよう
にするため

モデルの層ごとの測定をどの問いで頼んだかは, 同じフォルダの layers.json に置く. 測って
いる間に何度も足し引きするので, theme.yaml に書いて, ほかの画面の直しを断らせないため

問題を問いに付けるか外すと, 記録を読む場所が変わる. 足した行と, 結果を見てから測り直
した回数が見えなくならないように, 行を足した記録は, 付け外した先に写してから元を消す
(join_rows, leave_rows). 途中で止まると両方に残るが, 次に写すときに 1 つにまとめる

ファイルは人が手で直すことも, 別のバージョンの ML-Studio が書くこともある.
読めないテーマが 1 つあっても, ほかのテーマは出せるようにする
"""

import contextlib
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Collection, Sequence
from pathlib import Path
from typing import Any, NamedTuple, Optional

import yaml
from ml_quest import METRIC_NAMES, QUESTION_KIND_NAMES
from pydantic import ValidationError

from ml_studio.owned import shown_path
from ml_studio.settings import get_data_dir
from ml_studio.theme_added import (
    Ungrown,
    grow_evaluation,
    grow_first,
    switch_questions,
)
from ml_studio.theme_looks import with_looked
from ml_studio.theme_moves import evaluation_rows, looks_record, moved_rows
from ml_studio.theme_outside import refused_numbers, settled_limits
from ml_studio.theme_records import (
    FORMAT_VERSION,
    NEW_EVALUATION,
    RATE_LINE,
    VERDICT_NAMES,
    WRITE_RATE,
    Added,
    AnswerInput,
    AskedLayers,
    Begun,
    Borrowed,
    Carried,
    Conclusion,
    ConclusionBase,
    ConclusionInput,
    Dropped,
    Evaluation,
    EvaluationData,
    EvaluationEdit,
    EvaluationInput,
    FirstRows,
    FirstTrial,
    Inherited,
    Kept,
    LayersFile,
    Passed,
    Premise,
    Question,
    QuestionAnswer,
    QuestionDraft,
    QuestionEdit,
    QuestionInput,
    Seen,
    Separated,
    SetAside,
    Started,
    Theme,
    ThemeEdit,
    ThemeStart,
    added_digests,
    adds_looks,
    ancestors,
    asked_evaluation,
    can_borrow,
    carried_records,
    copied_choice,
    current_basis,
    dropped_records,
    evaluation_content,
    fitting_records,
    has_loop,
    held_digests,
    is_added_pair,
    is_same_evaluation,
    joined_records,
    joined_rows,
    kept_choice,
    looks_of,
    loses_looks,
    nearest_evaluation,
    now_stamp,
    premise_links,
    renewed_begun,
    review_marks,
    same_content,
    same_data,
    same_premise,
    unused_records,
    use_environment,
    use_set_aside,
)
from ml_studio.theme_units import data_unit, worded

# 保存場所の中の, テーマを置くディレクトリとファイルの名前
THEMES_DIR_NAME = "themes"
THEME_FILE = "theme.yaml"
ROWS_DIR_NAME = "evaluations"
FIRST_FILE = "first.json"
# 1 つ目の答えを確定した後に取り直した行の記録. 答えを確定し直すまで, 評価には
# 書かない. ほかの 2 つと違い, いつも held_name の名前で置く
AGAIN_FILE = "again.json"

# まだテーマに付いていない問題の方策を動かすために, 先に残した環境の記録
TRIAL_FILE = "trial.json"

# テーマの方策を動かし終えた実験の記録. キーが乱数の種, 値が実験の識別子の並び. 答え
# に使わなかった方策も数えるために, 問いとは別に残す
TRIED_FILE = "tried.json"

# どの問いで, 層ごとの何の測定を頼んだかの記録. 測った結果は推論の段階にある
LAYERS_FILE = "layers.json"

# 取り分けた行の書きかけのフォルダを, アプリが止まって残ったものとみなすまでの
# 秒数. 待つのをやめた後も推論の段階は書き続けるので, 新しいものは消さない
LEFTOVER_SECONDS = 24 * 60 * 60

# 後から集めた行を足した表を置くフォルダの名前の頭. 足すのには時間がかかるので, 記録す
# るまでの間に, 使われていないものとして消されないようにする
ADDED_PREFIX = "added-"

# テーマ, 評価, 問いの識別子の形 (保存場所の外を指せないように)
ID_PATTERN = re.compile(r"[0-9a-f]{12}")

# 知らない項目があるときの pydantic のエラーの種類
EXTRA_FIELD = "extra_forbidden"

# エラーの文に入れる, 問いの文と目指すことの字数の上限
SHOWN_CHARS = 40

# 断るときの文
MISSING_THEME = "このテーマは一覧にありません。"
MISSING_EVALUATION = "この評価はテーマにありません。"
MISSING_QUESTION = "この問いはテーマにありません。"
CHANGED_THEME = (
    "見ている間に、このテーマがほかの画面で直されました。読み込み直してから、"
    "もう一度操作してください。"
)
UNKEEPABLE = (
    "保存できない文字か値が入っているので、保存しませんでした。壊れた文字が"
    "入っていないかを確かめてください。"
)
UNSAVED = (
    "テーマを保存できませんでした。ML-Studio の保存場所に書き込めるかを"
    "確かめてください。"
)
UNREADABLE_LAYERS = (
    "層ごとに測ったものの記録 {path} を読めません。ファイルを直すか消してから、"
    "もう一度試してください。"
)
UNSAVED_LAYERS = (
    "層ごとに測ったものの記録を保存できませんでした。ML-Studio の保存場所に書き"
    "込めるかを確かめてください。"
)
UNDELETED = (
    "テーマを消せませんでした。ML-Studio の保存場所に書き込めるかを確かめて"
    "ください。"
)
TAKEN_QUESTION = "この問いには、もう問題が付いています。"
OPEN_PROBLEM = "その問題のページで答えを確定してください。"
ANSWERED_OPEN = (
    "答えを確定した問いには、後から評価も問題も付けられません。次の問いを足して、"
    "そこで問題を作ってください。"
)
USED_EVALUATION = (
    "この問いは評価を使っているので、評価を空にはできません。別の評価を選んで"
    "ください。"
)
UNKNOWN_EVALUATION = "選んだ評価がテーマにありません。"
DECIDED_EVALUATION = (
    "何で測るかがもう決まっている問いです。別のものを測るには、次の問いを足して"
    "ください。"
)
ATTACHED_CHOICE = (
    "この問いにはもう問題が付いています。何で測るかは、この問いの答えを確定するとき"
    "に決めてください。"
)
FIRST_CHOICE = (
    "1 つ目の問いには、前の問いがありません。何で測るかは、答えを確定するときに"
    "決めてください。"
)
CHANGED_EVALUATION = "評価に使う行を取り分けている間に、答えの測り方がほかの画面で直されました。"
CHANGED_ROWS = (
    "評価に行を足している間に、この問いの評価がほかの画面で直されました。行は足して"
    "いません。画面を開き直してから、もう一度足してください。"
)
NEEDED_LOOKS = (
    "この評価には、結果を見てから行を足した記録があります。消すと、測り直した回数が分か"
    "らなくなるので、消せません。行を足した問題を問いに付け直すか、その問題を消すと、消せ"
    "るようになります。残しておいても、ほかの答えは変わりません。"
)
CHANGED_SPLIT = (
    "この問いの評価に使う行が、ほかの画面で替わりました。画面を開き直して、もう一度"
    "測ってください。"
)
NO_ANSWER = "この問いの答えを確定してから、次の問いへ進んでください。"
NOTHING_SENT = "答えか、次の問いを書いてください。"
NO_GOAL = "目指すことを入れてください。"
NO_EVALUATION = "何で測るかを入れてください。"
LOST_ROWS = (
    "評価用に取り分けた行のファイルが無くなりました。画面を開き直して、もう一度"
    "測ってから答えを確定してください。"
)
LOST_COPY = (
    "方策を動かした環境のコピーが無くなりました。画面を開き直して、もう一度"
    "動かしてから答えを確定してください。"
)
UNLISTED = (
    "テーマの一覧を読めませんでした。ML-Studio の保存場所を開けるかを"
    "確かめてください。"
)

# テーマのファイルを読めない理由の文. 新しい形のファイルは中身が壊れている
# わけではないので, 消すことを勧めない
NEWER_FILE = (
    "新しい ML-Studio で作られたテーマなので、この ML-Studio では読めません。"
    "ML-Studio を新しくしてください。"
)
LOCKED_FILE = (
    "テーマのファイルを開けません。ファイルとフォルダを読む権限があるかを"
    "確かめてください。"
)
UNKNOWN_FIELD = (
    "この ML-Studio の知らない項目 ({}) がテーマのファイルにあるので、読め"
    "ません。新しい ML-Studio で作ったテーマなら、ML-Studio を新しくして"
    "ください。手で足した項目なら、その項目をファイルから除いてください。"
)
FIX_FILE = "ファイルを直すか、テーマを消してください。"
WRONG_FOLDER = (
    f"テーマのファイルの id が、フォルダの名前と違います。{FIX_FILE}"
)


# テーマの操作を断ったことを表すエラー (画面に返す状態の数と文)
class ThemeError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


# YAML としては読めても, このテーマとして扱えないファイルのエラー (文は理由)
class FileRefused(Exception):
    pass


# 保存場所にあるテーマ. 読めなければ theme が None で, reason に理由の文が
# 入る. revision はファイルの中身のハッシュ値で, 開けないファイルは空の文字列
class StoredTheme(NamedTuple):
    id: str
    path: Path
    revision: str
    theme: Optional[Theme] = None
    reason: Optional[str] = None


# 問題の付いたテーマと, その中の問い
Attached = tuple[StoredTheme, Question]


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


# 答えを確定したテーマと, その問いと, 足した次の問い (足さなければ None) の
# 識別子
class Answered(NamedTuple):
    stored: StoredTheme
    question_id: str
    next_id: Optional[str]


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


def render(theme: Theme) -> str:
    """
    テーマを, ファイルに書く文字列にする関数

    Parameters
    ----------
    theme: Theme
        テーマ

    Returns
    ----------
    text: str
        YAML の文字列
    """
    text = str(
        yaml.safe_dump(
            id_first(theme.model_dump(mode="json")),
            allow_unicode=True,
            sort_keys=False,
        )
    )

    return text


def revision_of(content: bytes) -> str:
    """
    ファイルの中身から, テーマのバージョンを求める関数

    Parameters
    ----------
    content: bytes
        ファイルの中身

    Returns
    ----------
    revision: str
        sha256 の 16 進
    """
    revision = hashlib.sha256(content).hexdigest()

    return revision


def sent_content(theme: Theme) -> bytes:
    """
    テーマの中身を, 比べられるように項目の順をそろえた UTF-8 の JSON にする関数

    画面にも UTF-8 の JSON で返すので, ここで変換できない値は返せない.
    pydantic の JSON の形は, 壊れた文字の項目の名前を別の文字に置き換える
    ので使わない. 置き換わったことに気付けるようにするため

    Parameters
    ----------
    theme: Theme
        テーマ

    Returns
    ----------
    content: bytes
        JSON の中身

    Raises
    ----------
    ValueError
        サロゲートの片方だけの文字のように, 返せない値がある場合
    """
    content = json.dumps(
        theme.model_dump(),
        ensure_ascii=False,
        allow_nan=False,
        default=str,
        sort_keys=True,
    ).encode("utf-8")

    return content


def parse_theme(content: bytes, theme_id: str) -> Theme:
    """
    ファイルの中身をテーマにし, 画面に返せるところまで確かめる関数

    Parameters
    ----------
    content: bytes
        ファイルの中身
    theme_id: str
        フォルダの名前の識別子

    Returns
    ----------
    theme: Theme
        テーマ

    Raises
    ----------
    Exception
        読めないか, 返せない場合. 壊れ方によって種類が変わる
    """
    body = yaml.safe_load(content.decode("utf-8"))
    number = body.get("format_version") if isinstance(body, dict) else None
    if type(number) is int and number > FORMAT_VERSION:
        raise FileRefused(NEWER_FILE)
    theme = Theme.model_validate(body)

    # 手でコピーしたフォルダの記録を, 元のテーマと取り違えない
    if theme.id != theme_id:
        raise FileRefused(WRONG_FOLDER)

    # 返すときに止まる値と, 印を決められない記録をここで見つける
    sent_content(theme)
    for question in theme.questions:
        review_marks(theme, question)

    return theme


def broken_reason(error: Exception) -> str:
    """
    テーマのファイルを読めない理由と, どうすればよいかの文を返す関数

    Parameters
    ----------
    error: Exception
        読んだときのエラー

    Returns
    ----------
    reason: str
        画面に出す文
    """
    if isinstance(error, FileRefused):
        return str(error)
    if isinstance(error, OSError):
        return LOCKED_FILE

    cause = "テーマのファイルの中身を読めません。"
    if isinstance(error, UnicodeDecodeError):
        cause = "テーマのファイルの文字コードが UTF-8 ではありません。"
    elif isinstance(error, yaml.MarkedYAMLError) and error.problem_mark:
        line = error.problem_mark.line + 1
        cause = f"テーマのファイルの {line} 行目を YAML として読めません。"
    elif isinstance(error, ValidationError):
        # 知らない項目は, 新しい ML-Studio が書いたかもしれないので, テーマを
        # 消すことを勧めない
        extra = [
            item for item in error.errors() if item["type"] == EXTRA_FIELD
        ]
        if extra:
            name = ".".join(str(key) for key in extra[0]["loc"])
            return UNKNOWN_FIELD.format(shown(name))
        first = error.errors()[0]
        place = ".".join(str(key) for key in first["loc"])
        own = first.get("ctx", {}).get("error")
        cause = (
            f"テーマのファイルの {shown(place)} が正しくありません。"
            if place
            else "テーマのファイルの中身が、テーマの形になっていません。"
        ) + (str(own) if isinstance(own, ValueError) else "")
    reason = cause + FIX_FILE

    return reason


def check_seen(stored: StoredTheme, revision: str) -> None:
    """
    人が見ていたテーマが, 今のテーマと同じかを確かめる関数

    Parameters
    ----------
    stored: StoredTheme
        今のテーマ
    revision: str
        人が見ていたテーマのバージョン

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        違えば 409
    """
    if stored.revision != revision:
        raise ThemeError(409, CHANGED_THEME)


def open_theme(stored: StoredTheme, revision: Optional[str]) -> Theme:
    """
    これから直すテーマを, 直してよいかを確かめて取り出す関数

    Parameters
    ----------
    stored: StoredTheme
        今のテーマ
    revision: Optional[str]
        人が見ていたテーマのバージョン. 新しく足すだけで, 今あるものを変えない
        ときは None

    Returns
    ----------
    theme: Theme
        テーマ

    Raises
    ----------
    ThemeError
        読めないテーマと, 見ていた後に直されたテーマは 409
    """
    if stored.theme is None:
        raise ThemeError(409, stored.reason or FIX_FILE)
    if revision is not None:
        check_seen(stored, revision)

    return stored.theme


def write_atomic(path: Path, content: bytes) -> None:
    """
    ファイルを一時ファイルに書き終えてから置き換える関数

    書いている途中で止まっても, 前の中身がそのまま残る

    Parameters
    ----------
    path: Path
        書くファイル (親のディレクトリはあること)
    content: bytes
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
        with os.fdopen(handle, "wb") as file:
            file.write(content)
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


def pick_premises(theme: Theme, wanted: list[Premise]) -> list[Premise]:
    """
    前提に選んだ結論が, テーマにあるかを確かめる関数

    番号は, 最後の結論でなくても人が見ていたものをそのまま使う. 見た後に
    答えが変わっていれば, 見直しの印が付く

    Parameters
    ----------
    theme: Theme
        テーマ
    wanted: list[Premise]
        前提の問いと, 人が見ていた結論の番号 (同じものは 1 つにまとめる)

    Returns
    ----------
    chosen: list[Premise]
        wanted の順の前提

    Raises
    ----------
    ThemeError
        テーマに無い問いか結論と, 1 つの問いの 2 つの結論を選んだ場合は 400,
        まだ結論の無い問いは 409
    """
    premises: dict[str, Premise] = {}
    for item in wanted:
        found = theme.question(item.question)
        if found is None:
            raise ThemeError(400, "前提に選んだ問いがテーマにありません。")
        if found.latest() is None:
            raise ThemeError(
                409,
                f"問い「{shown(found.text)}」はまだ結論を確定していないので、"
                "前提にできません。",
            )
        if found.conclusion(item.conclusion) is None:
            raise ThemeError(
                400,
                f"問い「{shown(found.text)}」に {item.conclusion} 番目の結論は"
                "ありません。",
            )
        if premises.get(item.question, item) != item:
            raise ThemeError(
                400,
                f"問い「{shown(found.text)}」の結論は、1 つだけ選んでください。",
            )
        premises[item.question] = item
    chosen = list(premises.values())

    return chosen


def check_line(
    evaluation: Optional[Evaluation], line: Optional[float]
) -> None:
    """
    問いの線が, 使う評価の値と比べられる数かを確かめる関数

    Parameters
    ----------
    evaluation: Optional[Evaluation]
        使う評価. 評価の無い問いでは None
    line: Optional[float]
        問いの線

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        成功率の線が 0 から 1 の数でなければ 400
    """
    if evaluation is not None and not evaluation.fits_line(line):
        reason = RATE_LINE.format(METRIC_NAMES["success"])
        raise ThemeError(400, reason + WRITE_RATE)


def chosen_evaluation(
    theme: Theme,
    data: QuestionInput,
    before: Optional[Question],
    premises: list[Premise],
) -> Optional[str]:
    """
    問いの問題を作るときに使う評価の, 選び方を決める関数

    Parameters
    ----------
    theme: Theme
        テーマ (変えない)
    data: QuestionInput
        送られた項目
    before: Optional[Question]
        直す前の問い. 新しい問いは None
    premises: list[Premise]
        直した後の前提

    Returns
    ----------
    choice: Optional[str]
        送られた値. 送られていなければ, 新しい問いでは None, 今ある問いでは直す前の
        値. 問題がまだ無い問いで, 前の問いと同じ (None) なら, 前提の問いの選び方を写す

    Raises
    ----------
    ThemeError
        テーマに無い評価を選んだか, 評価の決まっている問いで選んだ場合は 400. 問題のあ
        る問いで, 今と違うものを選んだ場合は 409
    """
    now = before.evaluation_choice if before else None
    sent = before is None or "evaluation_choice" in data.model_fields_set
    choice = data.evaluation_choice if sent else now
    if choice not in (None, NEW_EVALUATION) and (
        theme.evaluation(choice) is None
    ):
        raise ThemeError(400, UNKNOWN_EVALUATION)
    decided = before.evaluation if before else data.evaluation
    if choice is not None and choice != now and decided is not None:
        raise ThemeError(400, DECIDED_EVALUATION)
    if before is not None and before.problem and choice != now:
        raise ThemeError(409, ATTACHED_CHOICE)
    if choice is None and data.evaluation is None and data.problem is None:
        choice = copied_choice(theme, premises)

    return choice


def check_open(question: Question) -> None:
    """
    評価を持たない問いに, 評価か問題を付けてよいかを確かめる関数

    確定した答えは, 段階のアプリの外で分かったことから出したもの. 後から評価や問題を付
    けると, 測っていない答えが, その評価で測ったように見える

    Parameters
    ----------
    question: Question
        評価か問題を付ける前の問い

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        評価を持たないまま答えを確定していれば 409
    """
    if question.evaluation is None and question.conclusions:
        raise ThemeError(409, ANSWERED_OPEN)


def left_inherited(
    theme: Theme, before: Question, premises: list[Premise]
) -> Optional[Inherited]:
    """
    前提を直した後も, 問題を作ったときに引き継いだモデルと比べ続けるかを決める関数

    Parameters
    ----------
    theme: Theme
        テーマ (変えない)
    before: Question
        直す前の問い
    premises: list[Premise]
        直した後の前提

    Returns
    ----------
    inherited: Optional[Inherited]
        直す前の記録. モデルを引き継いだ問いを前提から外したか, その問いへさかのぼれ
        る前提を全て外したなら, 残した前提のモデルと比べるように None
    """
    kept = before.inherited
    if kept is None:
        return None
    was = {item.question for item in before.premises}
    now = {item.question for item in premises}
    if kept.question in was:
        return kept if kept.question in now else None
    same = [item for item in theme.questions if item.id in was & now]
    reached = {item.id for one in same for item in ancestors(theme, one)}
    inherited = kept if was == now or kept.question in reached else None

    return inherited


def build_question(
    theme: Theme,
    data: QuestionInput,
    before: Optional[Question],
    renewed: bool = False,
) -> Question:
    """
    送られた項目から, テーマに置く問いを作る関数

    問題を付けるのに評価を送らなければ, 選んだ評価か, 前提をさかのぼって引き継ぐ評価に
    する. 別のものを測ると選んだか, 引き継ぐ評価も無ければ空のままにし, 答えを確定する
    ときに決める

    Parameters
    ----------
    theme: Theme
        テーマ (変えない)
    data: QuestionInput
        送られた項目
    before: Optional[Question]
        直す前の問い. 新しい問いは None
    renewed: bool = False
        続けて結論を確定し直すか

    Returns
    ----------
    question: Question
        置く問い. 確定した結論と「このままでよい」は直す前のまま

    Raises
    ----------
    ThemeError
        無い評価, 問い, 結論を指す場合と, 成功率の線が 0 から 1 の数でない場合は
        400. 問いの使っている評価を外す場合も 400. 前提が輪になる場合, 結論の無い
        問いを前提にした場合, 結論のある問いの問い方を変えた場合, 評価を持たない
        まま答えを確定した問いに評価か問題を付ける場合は 409. ほかは
        chosen_evaluation と同じ場合
    """
    if data.evaluation is None:
        if before is not None and before.evaluation is not None:
            raise ThemeError(400, USED_EVALUATION)
    elif theme.evaluation(data.evaluation) is None:
        raise ThemeError(400, UNKNOWN_EVALUATION)
    if before is not None and (data.evaluation or data.problem):
        check_open(before)

    # 問い方で答えの形が決まるので, 結論のある問いの問い方は変えない. ただし,
    # 新しい結果で言い切れなくなっても先へ進めるように, 結論を確定し直すときは,
    # 分かったことだけを残す問い方に替えられる (前の結論は残る)
    described = renewed and data.kind == "describe"
    if (
        before is not None
        and before.conclusions
        and before.kind != data.kind
        and not described
    ):
        raise ThemeError(
            409,
            "結論を確定した問いの問い方は変えられません。新しい問いを足して"
            "ください。",
        )

    premises = pick_premises(theme, data.premises)
    same = before if before and before.problem == data.problem else None
    question = Question(
        **data.model_dump(
            exclude={"premises", "revision", "evaluation_choice"}
        ),
        id=before.id if before else new_id(),
        evaluation_choice=chosen_evaluation(theme, data, before, premises),
        # 別の問題に替えたら, 渡したデータと除き直した行の記録は当てはまらない
        passed=same.passed if same else None,
        held_digests=same.held_digests if same else None,
        separated=same.separated if same else None,
        uncarried=same.uncarried if same else False,
        uncarried_settings=same.uncarried_settings if same else False,
        inherited=left_inherited(theme, same, premises) if same else None,
        begun=same.begun if same else None,
        episodes=same.episodes if same else None,
        started=same.started if same else None,
        reused=same.reused if same else None,
        borrows=same.borrows if same else False,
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
    if question.problem is not None and question.evaluation is None:
        question.evaluation = asked_evaluation(theme, question)
    if question.evaluation is not None:
        question.evaluation_choice = None
    # 選んだ評価の値と比べられない線は, 問題を作るときでなく, 書いた所で直してもらう
    used = question.evaluation or question.evaluation_choice
    check_line(theme.evaluation(used), question.line)

    return question


def check_verdict(
    question: Question, data: ConclusionBase, needs_line: bool
) -> None:
    """
    「使ってよいか」の答えの値が, 問い方に合うかを確かめる関数

    Parameters
    ----------
    question: Question
        結論を確定する問い
    data: ConclusionBase
        送られた結論
    needs_line: bool
        「使ってよい」と確定するのに, 問いの線が要るか

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        「使ってよいか」の問いに値が無い場合, 線が要るのに線の無い問いで
        「使ってよい」を選んだ場合, ほかの問い方に値がある場合は 400
    """
    names = "、".join(VERDICT_NAMES.values())
    if question.kind == "usable" and data.verdict is None:
        raise ThemeError(
            400,
            f"答えを {names} のどれかから選んでください。まだ言い切れないとき"
            "は、結論を確定せずに問いを開いたままにしてください。",
        )
    # 何を越えれば使ってよいかを決めていないと, 使ってよいとは言い切れない
    # (今のやり方より良いことを測って確かめたときは, それが線の代わりになる)
    if needs_line and data.verdict == "good" and question.line is None:
        raise ThemeError(
            400,
            f"問いに線が無いので、「{VERDICT_NAMES['good']}」とは確定できま"
            f"せん。問いに線を入れるか、「{VERDICT_NAMES['unclear']}」を選んで"
            "ください。",
        )
    if question.kind != "usable" and data.verdict is not None:
        raise ThemeError(
            400,
            f"{names} の答えは、「{QUESTION_KIND_NAMES['usable']}」の問いだけで選べ"
            "ます。",
        )


def conclude(
    theme: Theme,
    question: Question,
    data: ConclusionBase,
    needs_line: bool = True,
    carried: Optional[Carried] = None,
    looked: Optional[Evaluation] = None,
    borrowed: Optional[Borrowed] = None,
    candidates: Optional[list[str]] = None,
) -> None:
    """
    問いの結論を確定し, 前の結論の後ろに足す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    data: ConclusionBase
        結論
    needs_line: bool = True
        「使ってよい」と確定するのに, 問いの線が要るか
    carried: Optional[Carried] = None
        次の問いに引き継ぐモデル. 選んでいなければ None
    looked: Optional[Evaluation] = None
        測り直した回数を数える評価 (ThemeStore.looked_with の値). 問題が付いていなければ
        None で, 問いの評価から数える
    borrowed: Optional[Borrowed] = None
        答えの元にした, 前の問いで選んだモデル. この問いの問題で作ったモデルで答えたなら
        None
    candidates: Optional[list[str]] = None
        評価用の行で測った値を見て比べたモデル (compared_bundles の値)

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        数の表が決まりに合わなければ 400 (refused_numbers). ほかは check_verdict
        と同じ場合
    """
    check_verdict(question, data, needs_line)
    refused = refused_numbers(question.kind, data.evidence)
    if refused is not None:
        raise ThemeError(400, refused)
    latest = question.latest()
    basis = current_basis(theme, question)
    # どの道から確定しても, 確かめていない数だということと, 測った側の知らせが限界に残
    # るように, ここで足す
    before = [item for past in question.conclusions for item in past.evidence]
    limits = settled_limits(data.evidence, data.limits, before)
    # 行を足して測り直した回数は記録にしか残っていないので, これも記録から決める
    measured = any(item.kind == "measurement" for item in data.evidence)
    limits = with_looked(limits, looked or basis.evaluation, measured)
    question.conclusions.append(
        Conclusion(
            **data.model_dump(
                exclude={"revision", "carries", "previous", "limits"}
            ),
            limits=limits,
            carried=carried,
            borrowed=borrowed,
            candidates=candidates,
            basis=basis,
            version=latest.version + 1 if latest else 1,
            confirmed_at=now_stamp(),
        )
    )
    # 前の結論についての「このままでよい」は, 新しい結論には効かない
    question.kept = None
    question.premises = list(basis.premises)
    question.begun = renewed_begun(theme, question)


def asked_question(
    draft: QuestionDraft,
    evaluation: Optional[str],
    premises: list[Premise],
    problem: Optional[str],
) -> QuestionInput:
    """
    送られた問いに, 使う評価, 前提, 付ける問題を足す関数

    Parameters
    ----------
    draft: QuestionDraft
        送られた問い
    evaluation: Optional[str]
        使う評価の識別子. 評価の無い問いにするなら None
    premises: list[Premise]
        前提にする結論
    problem: Optional[str]
        付ける問題の識別子. まだ無ければ None

    Returns
    ----------
    asked: QuestionInput
        問いの項目
    """
    # 選び方を送っていないことが, 問いを作る所でも分かるように, 送られた項目だけを渡す
    asked = QuestionInput(
        **draft.model_dump(exclude_unset=True),
        evaluation=evaluation,
        premises=premises,
        problem=problem,
    )

    return asked


def attached_questions(items: list[StoredTheme]) -> dict[str, Attached]:
    """
    問題ごとの, 付いているテーマと問いをまとめる関数

    Parameters
    ----------
    items: list[StoredTheme]
        テーマ (読めないテーマは飛ばす)

    Returns
    ----------
    attached: dict[str, Attached]
        問題の識別子から, テーマと問いへの表. 2 つの問いに付いていれば,
        items で先に出る方
    """
    attached: dict[str, Attached] = {}
    for stored in items:
        for question in stored.theme.questions if stored.theme else []:
            if question.problem is not None:
                attached.setdefault(question.problem, (stored, question))

    return attached


def settled(attached: Optional[Attached]) -> Optional[Attached]:
    """
    問題の付いた問いのうち, 評価の決まっているものだけを返す関数

    問題の無い問いから始めたテーマで初めて問題を作ると, 何で測るかは, 答えを確定する
    ときに決まる. それまでは, まだテーマに付いていない問題と同じように扱う

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. 付いていなければ None

    Returns
    ----------
    found: Optional[Attached]
        そのままの値. 問いの評価がまだ決まっていなければ None
    """
    found = attached if attached and attached[1].evaluation else None

    return found


def has_added_rows(
    theme: Theme, question: Question, evaluation_id: Optional[str]
) -> bool:
    """
    渡した評価に後から足した行が, 問いを測る評価にも全て入っているかを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    evaluation_id: Optional[str]
        問いを測る評価と同じもの (is_same_evaluation) とみなせる評価の識別子

    Returns
    ----------
    has: bool
        渡した評価に行を足していないか, 足した行が全て入っていれば True
    """
    used = theme.evaluation(asked_evaluation(theme, question))
    other = theme.evaluation(evaluation_id)
    if used is None or other is None:
        return False
    digests = added_digests(other)
    has = added_digests(used)[: len(digests)] == digests

    return has


def is_added_use(theme: Theme, first: Question, second: Question) -> bool:
    """
    2 つの問いの評価が, 後から行を足した評価と元の評価の組かを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    first: Question
        テーマの中の問い
    second: Question
        テーマの中の, もう 1 つの問い

    Returns
    ----------
    paired: bool
        is_added_pair の値. どちらかの評価がまだ決まっていなければ False
    """
    used, other = [
        theme.evaluation(item.evaluation) for item in (first, second)
    ]
    paired = (
        used is not None and other is not None and is_added_pair(used, other)
    )

    return paired


def is_asked_same(
    theme: Theme,
    question: Question,
    choice: Optional[str],
    before: Question,
) -> bool:
    """
    今ある問いの測るものが, 送られた選び方のものと同じかを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い. 問題を作った後は, 選び方でなく評価を持つ
    choice: Optional[str]
        送られた evaluation_choice. 前の問いと同じなら, 前の問いから写した値
    before: Question
        答えを確定した, 前の問い

    Returns
    ----------
    same: bool
        同じなら True. 別のものを測ると送られたときは, 前の問いと違う評価を初めて使っ
        た問いも同じとみなす (答えを確定して, 新しい評価ができた後にもう一度送られたと
        き). 今ある問いの評価が, 送られたものに後から行を足したものなら同じ, 行を足す前
        のものなら違うとする
    """
    picked = question.evaluation_choice
    if choice not in (None, NEW_EVALUATION):
        return is_same_evaluation(theme, question, choice) and has_added_rows(
            theme, question, choice
        )
    if question.evaluation is None and picked in (None, NEW_EVALUATION):
        return picked == choice
    plain = before.evaluation or nearest_evaluation(theme, question)
    as_before = is_same_evaluation(theme, question, plain)
    if choice is None:
        return plain is None or (
            as_before and has_added_rows(theme, question, plain)
        )
    used = [
        item
        for item in theme.questions
        if item.evaluation == question.evaluation
        or is_added_use(theme, item, question)
    ]
    same = picked is None and not as_before and used[0].id == question.id

    return same


def same_following(
    theme: Theme, question: Question, draft: QuestionDraft
) -> Optional[Question]:
    """
    問いの今の答えを前提にした, 同じ文で同じものを測る問いを探す関数

    返事が届かずに送り直したときや, 書きかけが残った画面からもう一度送った
    ときに, 同じ問いを 2 つ作らないため

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        答えを確定した問い
    draft: QuestionDraft
        次の問い

    Returns
    ----------
    found: Optional[Question]
        同じ問い. 無いか, 前と答えが変わっていれば None
    """
    choice = draft.evaluation_choice
    if choice is None and question.evaluation is None:
        choice = question.evaluation_choice
    found = next(
        (
            item
            for item in theme.questions
            if item.text == draft.text
            and is_asked_same(theme, item, choice, question)
            and any(
                premise.question == question.id
                and same_premise(question, premise.conclusion)
                for premise in item.premises
            )
        ),
        None,
    )

    return found


def add_following(
    theme: Theme,
    question: Question,
    draft: QuestionDraft,
    evaluation: Optional[str],
) -> Question:
    """
    確定した答えを前提にした, 次の問いを足す関数

    Parameters
    ----------
    theme: Theme
        テーマ (中を直す)
    question: Question
        テーマの中の, 答えを確定した問い
    draft: QuestionDraft
        次の問い
    evaluation: Optional[str]
        「前の問いと同じ」を選んだ次の問いが使う評価の識別子. 評価の無い問いにするなら
        None. ほかのものを選んでいれば使わない (評価は, 問題を作るときに付く)

    Returns
    ----------
    following: Question
        足した問い. 同じ答えから同じ文で, 同じものを測る問いに進んでいれば, 足さずに
        今ある問い

    Raises
    ----------
    ThemeError
        確定した答えが無ければ 400. ほかは build_question と同じ場合
    """
    latest = question.latest()
    if latest is None:
        raise ThemeError(400, NO_ANSWER)
    following = same_following(theme, question, draft)
    if following is None:
        evaluation = evaluation if draft.evaluation_choice is None else None
        premise = Premise(question=question.id, conclusion=latest.version)
        asked = asked_question(draft, evaluation, [premise], None)
        following = build_question(theme, asked, None)
        if draft.evaluation_choice is None:
            following.evaluation_choice = kept_choice(
                theme, question, following
            )
        theme.questions.append(following)

    return following


def first_evaluation(
    data: AnswerInput,
    rows: Optional[FirstRows] = None,
    trial: Optional[FirstTrial] = None,
) -> Evaluation:
    """
    1 つ目の答えを確定するときに, 送られた評価からテーマに置く評価を作る関数

    Parameters
    ----------
    data: AnswerInput
        評価
    rows: Optional[FirstRows] = None
        この問題を測るために先に取り分けた行. あれば, 評価のデータをその行に
        する. 取り分けていなければ None
    trial: Optional[FirstTrial] = None
        この問題の方策を動かすために先に残した環境. あれば, 評価の環境をそれに
        する. 残していなければ None

    Returns
    ----------
    evaluation: Evaluation
        評価 (まだテーマに置いていない)

    Raises
    ----------
    ThemeError
        評価が無い場合は 400
    """
    if data.evaluation is None:
        raise ThemeError(400, NO_EVALUATION)
    made = rows or trial
    evaluation = Evaluation(
        **data.evaluation.model_dump(),
        id=made.evaluation if made else new_id(),
    )
    if rows is not None:
        write_rows(evaluation, rows)
    if trial is not None:
        evaluation.data = trial.data.model_copy(deep=True)
        evaluation.simulated_at = trial.simulated_at

    return evaluation


def first_theme(
    problem: str,
    data: AnswerInput,
    rows: Optional[FirstRows] = None,
    trial: Optional[FirstTrial] = None,
) -> Theme:
    """
    まだテーマに付いていない問題の, 評価と問いが 1 つずつのテーマを作る関数

    Parameters
    ----------
    problem: str
        問題の識別子
    data: AnswerInput
        目指すこと, 評価, 問い
    rows: Optional[FirstRows] = None
        first_evaluation と同じ
    trial: Optional[FirstTrial] = None
        first_evaluation と同じ

    Returns
    ----------
    theme: Theme
        テーマ (まだ書いていない)

    Raises
    ----------
    ThemeError
        目指すことか評価が無い場合は 400
    """
    if data.goal is None:
        raise ThemeError(400, NO_GOAL)
    evaluation = first_evaluation(data, rows, trial)
    stamp, made = now_stamp(), rows or trial
    theme = Theme(
        goal=data.goal,
        id=made.theme if made else new_id(),
        created_at=stamp,
        updated_at=stamp,
        evaluations=[evaluation],
    )
    asked = asked_question(data.question, evaluation.id, [], problem)
    question = build_question(theme, asked, None)
    question.episodes = trial.episodes if trial else None
    theme.questions.append(question)

    return theme


def write_rows(evaluation: Evaluation, rows: FirstRows) -> None:
    """
    評価のデータを, 先に取り分けた行にする関数

    行を足した記録も rows のものにする. 外れた記録は, 評価にあったものも残す

    Parameters
    ----------
    evaluation: Evaluation
        評価 (中を直す)
    rows: FirstRows
        先に取り分けた行

    Returns
    ----------
    None
    """
    evaluation.data = rows.data.model_copy(deep=True)
    evaluation.set_aside = rows.made.model_copy(deep=True)
    evaluation.added = [item.model_copy(deep=True) for item in rows.added]
    # 行を取り分けた後で, 問いの評価を選び直したときの記録は, 評価にだけある
    before = evaluation.model_copy(update={"added": []})
    evaluation.dropped = [
        item.model_copy(deep=True) for item in dropped_records(rows, before)
    ]


def replace_rows(theme: Theme, rows: FirstRows) -> None:
    """
    テーマの評価のデータを, 取り直した行に替える関数

    前の答えに残した評価は, 前の行で測ったものなので替えない. 前の行に後から足した行は,
    取り直した行に入っていないので, その記録も rows のものにする. 外れたことは残す

    Parameters
    ----------
    theme: Theme
        テーマ (中を直す)
    rows: FirstRows
        取り直した行

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        評価が無ければ 404
    """
    write_rows(get_evaluation(theme, rows.evaluation), rows)


def held_name(name: str, problem: str) -> str:
    """
    先に取り分けた行か残した環境の記録を, テーマのフォルダに置くときの名前を返す
    関数

    評価の決まっていない問いも, 行を取り直した問いも, 1 つのテーマに 2 つ以上あること
    があるので, 問題ごとに分ける

    Parameters
    ----------
    name: str
        FIRST_FILE か TRIAL_FILE か AGAIN_FILE
    problem: str
        問題の識別子

    Returns
    ----------
    held: str
        first-<問題の識別子>.json のような名前
    """
    path = Path(name)
    held = f"{path.stem}-{problem}{path.suffix}"

    return held


def read_rows(path: Path, problem: str) -> Optional[FirstRows]:
    """
    先に取り分けた行の記録を, 行の表が残っているかを見ずに読む関数

    Parameters
    ----------
    path: Path
        記録のファイル
    problem: str
        問題の識別子

    Returns
    ----------
    rows: Optional[FirstRows]
        取り分けた行. 記録が無いか読めないか, 別の問題のものなら None
    """
    try:
        rows = FirstRows.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        return None
    usable = rows.made.problem == problem and rows.theme == path.parent.name

    return rows if usable else None


def has_tables(rows: FirstRows) -> bool:
    """
    先に取り分けた行の表が残っているかを返す関数

    Parameters
    ----------
    rows: FirstRows
        取り分けた行

    Returns
    ----------
    has: bool
        評価に使う行と残りの行の, どちらの表もあれば True
    """
    tables = (rows.data.source, rows.made.rest.source)
    has = all(Path(table).exists() for table in tables)

    return has


def best_rows(paths: Sequence[Path], problem: str) -> Optional[FirstRows]:
    """
    同じ問題の, 先に取り分けた行の記録から, 使うものを 1 つ選ぶ関数

    前の版の ML-Studio は, 後から行を足した記録を読めずに, 別のフォルダにもう 1 つ書
    く. そのまま新しい順や名前の順で選ぶと, 足した行が黙って消える

    Parameters
    ----------
    paths: Sequence[Path]
        記録のファイル
    problem: str
        問題の識別子

    Returns
    ----------
    best: Optional[FirstRows]
        表の残っているもの, 後から行を足したもの, 測り直した回数の多いものの順に選んだ
        記録. 読める記録が無ければ None
    """
    found = [read_rows(path, problem) for path in paths]
    best = pick_rows([rows for rows in found if rows is not None])

    return best


def pick_rows(found: Sequence[FirstRows]) -> Optional[FirstRows]:
    """
    同じ問題の記録から, 使うものを 1 つ選ぶ関数

    Parameters
    ----------
    found: Sequence[FirstRows]
        記録

    Returns
    ----------
    best: Optional[FirstRows]
        best_rows と同じ順に選んだ記録. 同じなら, 先に渡したもの. 無ければ None
    """
    best = max(
        found,
        key=lambda rows: (has_tables(rows), bool(rows.added), looks_of(rows)),
        default=None,
    )

    return best


def has_looks(path: Path, problem: str) -> bool:
    """
    取り分けた行の記録に, 結果を見てから行を足したことが残っているかを返す関数

    Parameters
    ----------
    path: Path
        記録のファイル
    problem: str
        問題の識別子

    Returns
    ----------
    has: bool
        今の行に入っているものも, 外れたものも無ければ False. 記録が無いか読めないとき
        も False
    """
    rows = read_rows(path, problem)
    has = rows is not None and looks_of(rows) > 0

    return has


def check_keep(question: Question) -> None:
    """
    前の結論を「このままでよい」とできるかを確かめる関数

    Parameters
    ----------
    question: Question
        問い

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        「使ってよい」で確定した後に線を消していれば 409 (線に届いたから使って
        よいとした答えは, 線が無ければ言い切れないため)
    """
    latest = question.latest()
    if (
        latest
        and latest.verdict == "good"
        and latest.basis.question.line is not None
        and question.line is None
    ):
        raise ThemeError(
            409,
            f"問いの線を消したので、「{VERDICT_NAMES['good']}」の結論をこの"
            "ままにはできません。線を入れ直すか、結論を確定し直してください。",
        )


def check_table(added: Added) -> None:
    """
    行を足した後の表かフォルダが, 書いた場所にあるかを確かめる関数

    Parameters
    ----------
    added: Added
        行を足した記録

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        記録する前に消えていれば 409
    """
    if not Path(added.data.source).exists():
        raise ThemeError(409, worded(CHANGED_ROWS, data_unit(added.data)))


def used_evidence(question: Question) -> set[tuple[str, str, str]]:
    """
    問いのこれまでの結論が使った根拠を集める関数

    Parameters
    ----------
    question: Question
        問い

    Returns
    ----------
    used: set[tuple[str, str, str]]
        根拠の kind, id, problem の組 (元が段階のアプリに無い数の表は除く)
    """
    used = {
        source
        for past in question.conclusions
        for item in past.evidence
        if (source := item.source()) is not None
    }

    return used


# テーマの記録を読み書きするクラス
class ThemeStore:
    def __init__(self, themes_dir: Optional[Path] = None):
        # テーマの保存場所を保存 (書き込むときに作成)
        self.themes_dir = themes_dir or get_data_dir() / THEMES_DIR_NAME
        # 書き換えは 1 つずつ (1 つの問題を 1 つの問いにだけ付ける決まりは
        # 全てのテーマを見て確かめるので, テーマごとには分けない)
        self.lock = threading.Lock()

    def read(self, theme_id: str) -> StoredTheme:
        """
        テーマを読む関数

        Parameters
        ----------
        theme_id: str
            識別子

        Returns
        ----------
        stored: StoredTheme
            テーマ. ファイルはあるが読めなければ, theme が None で理由が付く

        Raises
        ----------
        ThemeError
            形の違う識別子か, 無いテーマは 404
        """
        if not ID_PATTERN.fullmatch(theme_id):
            raise ThemeError(404, MISSING_THEME)
        path = self.themes_dir / theme_id / THEME_FILE
        try:
            content = path.read_bytes()
        except (FileNotFoundError, NotADirectoryError) as error:
            raise ThemeError(404, MISSING_THEME) from error
        except OSError as error:
            return StoredTheme(theme_id, path, "", reason=broken_reason(error))

        # 壊れ方は数え切れない (深い入れ子の RecursionError など) ので, 種類を
        # 問わずこのテーマだけを読めないものとし, ほかのテーマは出す
        revision = revision_of(content)
        try:
            theme = parse_theme(content, theme_id)
        except Exception as error:
            return StoredTheme(
                theme_id, path, revision, reason=broken_reason(error)
            )
        stored = StoredTheme(theme_id, path, revision, theme=theme)

        return stored

    def list_all(self) -> list[StoredTheme]:
        """
        テーマを, 更新の新しい順に返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        items: list[StoredTheme]
            テーマ. 読めないものは最後に並べる

        Raises
        ----------
        ThemeError
            保存場所のフォルダを開けない場合は 500
        """
        # 保存場所が無ければ空 (読むだけでは作らない)
        try:
            names = sorted(os.listdir(self.themes_dir))
        except FileNotFoundError:
            return []
        except OSError as error:
            raise ThemeError(500, UNLISTED) from error
        found = []
        for name in names:
            try:
                found.append(self.read(name))
            except ThemeError:
                # テーマでないフォルダと, 読む間に消えたテーマ
                continue
        items = sorted(
            found,
            key=lambda item: (
                item.theme.updated_at.timestamp() if item.theme else 0
            ),
            reverse=True,
        )
        items.sort(key=lambda item: item.theme is None)

        return items

    def write(self, theme: Theme) -> StoredTheme:
        """
        テーマをファイルに書く関数 (ロックは呼び出し側が取る)

        書いた後で読めないファイルになると, そのテーマを開けなくなるので,
        書く前に読み直して同じ中身になるかを確かめる

        Parameters
        ----------
        theme: Theme
            テーマ

        Returns
        ----------
        stored: StoredTheme
            書いたテーマ

        Raises
        ----------
        ThemeError
            読み直すと同じ中身にならない値があれば 400, 書き込めない場合は
            500
        """
        path = self.themes_dir / theme.id / THEME_FILE
        try:
            content = render(theme).encode("utf-8")
            again = parse_theme(content, theme.id)
            same = sent_content(again) == sent_content(theme)
        except Exception as error:
            raise ThemeError(400, UNKEEPABLE) from error
        if not same:
            raise ThemeError(400, UNKEEPABLE)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, content)
        except OSError as error:
            raise ThemeError(500, UNSAVED) from error
        stored = StoredTheme(theme.id, path, revision_of(content), theme=theme)

        return stored

    def change(
        self,
        theme_id: str,
        revision: Optional[str],
        edit: Callable[[Theme], None],
    ) -> StoredTheme:
        """
        テーマを読み, 直して書く関数

        読んでから書くまでを 1 つずつ行うので, 同時に直しても片方の直しが
        消えない

        Parameters
        ----------
        theme_id: str
            識別子
        revision: Optional[str]
            人が見ていたテーマのバージョン. 新しく足すだけで, 今あるものを
            変えないときは None
        edit: Callable[[Theme], None]
            テーマを直す関数 (断るときは ThemeError を出す)

        Returns
        ----------
        stored: StoredTheme
            直したテーマ. 中身が変わらなければ書かず, 更新の時刻も変えない

        Raises
        ----------
        ThemeError
            無いテーマは 404, 読めないテーマと, 見ていた後に直されたテーマは
            409, 保存できない値があれば 400, 書き込めない場合は 500, ほかは
            edit が断った場合
        """
        with self.lock:
            stored = self.rewrite(self.read(theme_id), revision, edit)

        return stored

    def rewrite(
        self,
        stored: StoredTheme,
        revision: Optional[str],
        edit: Callable[[Theme], None],
    ) -> StoredTheme:
        """
        読んだテーマを直して書く関数 (ロックは呼び出し側が取る)

        Parameters
        ----------
        stored: StoredTheme
            今のテーマ
        revision: Optional[str]
            change と同じ
        edit: Callable[[Theme], None]
            change と同じ

        Returns
        ----------
        stored: StoredTheme
            change と同じ

        Raises
        ----------
        ThemeError
            change と同じ場合
        """
        theme = open_theme(stored, revision)
        # Python では 0 と False が等しいので, 書く文字列で比べる
        before = render(theme)
        edit(theme)
        if render(theme) != before:
            theme.updated_at = now_stamp()
            stored = self.write(theme)

        return stored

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
        themes = [item.theme for item in self.list_all() if item.theme]
        for theme in themes:
            for item in theme.questions:
                if item.problem == problem and item.id != question_id:
                    raise ThemeError(
                        409,
                        "この問題は、もう別の問いに付いています (テーマ"
                        f"「{shown(theme.goal)}」の問い「{shown(item.text)}」)。"
                        "1 つの問題は 1 つの問いにだけ付けられます。",
                    )

    def attached(self, problem: str) -> Optional[Attached]:
        """
        問題が付いているテーマと問いを探す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: Optional[Attached]
            テーマと問い. どの問いにも付いていなければ None

        Raises
        ----------
        ThemeError
            保存場所のフォルダを開けない場合は 500
        """
        found = attached_questions(self.list_all()).get(problem)

        return found

    def create(self, data: ThemeStart) -> StoredTheme:
        """
        新しいテーマを置く関数

        Parameters
        ----------
        data: ThemeStart
            目指すことと使う範囲と, あれば 1 つ目の問い

        Returns
        ----------
        stored: StoredTheme
            置いたテーマ. 問いを送っていれば, 評価も問題も無い問いが 1 つある

        Raises
        ----------
        ThemeError
            1 つ目の問いで evaluation_choice を送ったか, 保存できない値があれば
            400, 書き込めない場合は 500
        """
        if data.question and data.question.evaluation_choice is not None:
            raise ThemeError(400, FIRST_CHOICE)
        stamp = now_stamp()
        theme = Theme(
            **data.model_dump(exclude={"question"}),
            id=new_id(),
            created_at=stamp,
            updated_at=stamp,
        )
        if data.question is not None:
            asked = asked_question(data.question, None, [], None)
            theme.questions.append(build_question(theme, asked, None))
        with self.lock:
            stored = self.write(theme)

        return stored

    def update(self, theme_id: str, data: ThemeEdit) -> StoredTheme:
        """
        テーマの目指すことと使う範囲を直す関数

        Parameters
        ----------
        theme_id: str
            識別子
        data: ThemeEdit
            目指すことと使う範囲と, 見ていたテーマのバージョン

        Returns
        ----------
        stored: StoredTheme
            直したテーマ

        Raises
        ----------
        ThemeError
            change と同じ場合
        """

        def edit(theme: Theme) -> None:
            theme.goal = data.goal
            theme.scope = data.scope

        stored = self.change(theme_id, data.revision, edit)

        return stored

    def delete(self, theme_id: str, revision: str) -> None:
        """
        テーマを, 確定した結論ごと消す関数

        読めないテーマも消せる. 消している途中で止まっても半分だけ残った
        テーマが一覧に出ないように, 識別子の形でない名前に変えてから消す

        Parameters
        ----------
        theme_id: str
            識別子
        revision: str
            人が見ていたテーマのバージョン

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            無いテーマは 404, 見ていた後に直されたテーマは 409, 消せない
            場合は 500
        """
        with self.lock:
            stored = self.read(theme_id)
            check_seen(stored, revision)
            removing = self.themes_dir / f".removing-{uuid.uuid4().hex}"
            try:
                stored.path.parent.rename(removing)
            except OSError as error:
                raise ThemeError(500, UNDELETED) from error
        shutil.rmtree(removing, ignore_errors=True)

    def added_place(self, theme_id: str) -> Path:
        """
        後から集めた行を足した表を書く, まだ無いフォルダの場所を決める関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子 (まだテーマに付いていない問題では, 取り分けた行の theme)

        Returns
        ----------
        place: Path
            フォルダの絶対パス (作らない). 記録するまでの間も, clear_rows に消されない
        """
        place = self.rows_place(theme_id, ADDED_PREFIX)

        return place

    def rows_place(self, theme_id: str, prefix: str = "") -> Path:
        """
        取り分けた行の表を書く, まだ無いフォルダの場所を決める関数

        毎回新しい名前にする. 待つのをやめた取り分けは推論の段階で続いている
        ことがあり, 同じ名前を使うと 2 つの書き込みが混ざるため

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        prefix: str = ""
            名前の頭に付ける語. 記録に残さない表では付けて, 書き終わった後も
            LEFTOVER_SECONDS の間は clear_rows に消されないようにする

        Returns
        ----------
        place: Path
            フォルダの絶対パス (作らない)
        """
        places = (
            self.themes_dir.expanduser().resolve() / theme_id / ROWS_DIR_NAME
        )
        place = places / f"{prefix}{new_id()}"
        while place.exists():
            place = places / f"{prefix}{new_id()}"

        return place

    def clear_rows(
        self, theme_id: str, prefixes: tuple[str, ...] = ("",)
    ) -> None:
        """
        取り分けた行のフォルダのうち, 記録のどこからも使われていないものを
        消す関数

        記録を残す前に止まったものと, 待つのをやめた後に書き終わったものが
        残るため. 前の答えに残した評価が使うものは消さない. 呼び出し側がテーマを読
        んだ後に, 別の問いの答えで確定した行を消さないよう, 今の記録を読み直して決め
        る. テーマのどの問いにも付いていない問題の, 先に取り分けた行の記録も消す

        Parameters
        ----------
        theme_id: str
            テーマの識別子 (まだテーマに付いていない問題では, 取り分けた行の theme). 読
            めないテーマと, 記録がまだ無いフォルダでは, 何も消さない
        prefixes: tuple[str, ...] = ("",)
            消すフォルダの名前の頭. 記録に残すフォルダは, 書いてから記録する
            までの間は使われていないように見える. 同じテーマの問題を作っている
            かもしれないときは, 記録に残さないフォルダの頭だけを渡す

        Returns
        ----------
        None
        """
        dropped: list[Path] = []
        with self.lock:
            written = self.used_text(theme_id)
            if not written:
                return
            limit = time.time() - LEFTOVER_SECONDS
            folder = self.themes_dir / theme_id / ROWS_DIR_NAME
            for child in folder.glob("*"):
                try:
                    old = child.lstat().st_mtime < limit
                except OSError:
                    continue
                done = ID_PATTERN.fullmatch(child.name) is not None
                unused = child.name not in written and (done or old)
                unused = unused and child.name.startswith(prefixes)
                if not unused or not child.is_dir() or child.is_symlink():
                    continue
                removing = child.with_name(f".removing-{uuid.uuid4().hex}")
                with contextlib.suppress(OSError):
                    child.rename(removing)
                    dropped.append(removing)
        # 画像のフォルダは消すのに時間がかかるので, 名前だけを変えておき, ほかの
        # テーマの書き込みを待たせずに消す
        for child in dropped:
            shutil.rmtree(child, ignore_errors=True)

    def used_text(self, theme_id: str) -> str:
        """
        テーマのフォルダの中で使っている表を見分けるために, 全ての記録を 1 つの文にする
        関数 (ロックは呼び出し側が取る)

        Parameters
        ----------
        theme_id: str
            テーマの識別子

        Returns
        ----------
        text: str
            記録の中身をつないだ文. まだテーマに付いていない問題のフォルダでは, 先に取り
            分けた行と残した環境の記録. 読めなければ空
        """
        place = self.themes_dir / theme_id
        if (place / THEME_FILE).exists():
            theme = self.read(theme_id).theme
            if theme is None:
                return ""
            self.drop_held(theme)
            return render(theme) + self.held_text(theme)
        texts = []
        for name in (FIRST_FILE, TRIAL_FILE):
            with contextlib.suppress(OSError, ValueError):
                texts.append((place / name).read_text(encoding="utf-8"))
        text = "\n".join(texts)

        return text

    def drop_held(self, theme: Theme) -> None:
        """
        テーマのどの問いにも付いていない問題の, 先に取り分けた行と残した環境の記録を消
        す関数 (ロックは呼び出し側が取る)

        問いを消したときと, 消えた問題の代わりに新しい問題を付けたときに残る. 行を足した
        記録は, 問題を付け直すと使うので消さない. 問題を消すと消える (drop_problem)

        Parameters
        ----------
        theme: Theme
            テーマ

        Returns
        ----------
        None
        """
        used = {question.problem for question in theme.questions}
        for name in (FIRST_FILE, TRIAL_FILE, AGAIN_FILE):
            head, tail = held_name(name, "*").split("*")
            for path in (self.themes_dir / theme.id).glob(f"{head}*{tail}"):
                problem = path.name.removeprefix(head).removesuffix(tail)
                if problem in used or has_looks(path, problem):
                    continue
                with contextlib.suppress(OSError):
                    path.unlink(missing_ok=True)

    def held_text(self, theme: Theme) -> str:
        """
        問いのために先に取り分けた行と残した環境の記録を, 1 つの文にする関数

        答えを確定するまで theme.yaml には書かれないので, 使っているフォルダを
        clear_rows が見分けるのに使う. 行を足した記録は, 今は使っていなくても入れる

        Parameters
        ----------
        theme: Theme
            テーマ

        Returns
        ----------
        text: str
            記録の中身をつないだ文. 無ければ空
        """
        place = self.themes_dir / theme.id
        paths = set()
        for question in theme.questions:
            if question.problem is None:
                continue
            settled = question.evaluation is not None
            for name in (AGAIN_FILE,) if settled else (FIRST_FILE, TRIAL_FILE):
                paths.add(place / held_name(name, question.problem))
        for name in (FIRST_FILE, AGAIN_FILE):
            head, tail = held_name(name, "*").split("*")
            for path in place.glob(f"{head}*{tail}"):
                problem = path.name.removeprefix(head).removesuffix(tail)
                if has_looks(path, problem):
                    paths.add(path)
        texts = []
        for path in sorted(paths):
            with contextlib.suppress(OSError, ValueError):
                texts.append(path.read_text(encoding="utf-8"))
        text = "\n".join(texts)

        return text

    def read_first(
        self, problem: str, theme_id: Optional[str] = None
    ) -> Optional[FirstRows]:
        """
        評価がまだ決まっていない問題のために, 先に取り分けた行を探す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        theme_id: Optional[str] = None
            問題の付いた問いのあるテーマの識別子. まだテーマに付いていなければ
            None

        Returns
        ----------
        rows: Optional[FirstRows]
            取り分けた行. 無いか, 記録を読めないか, 行の表が消えていれば None
        """
        rows = self.first_held(problem, theme_id)

        return rows if rows is not None and has_tables(rows) else None

    def first_held(
        self, problem: str, theme_id: Optional[str] = None
    ) -> Optional[FirstRows]:
        """
        評価がまだ決まっていない問題の記録を, 行の表が残っているかを見ずに読む関数

        表が消えていても, 後から足した行が外れたことは伝える

        Parameters
        ----------
        problem: str
            問題の識別子
        theme_id: Optional[str] = None
            read_first と同じ

        Returns
        ----------
        rows: Optional[FirstRows]
            best_rows の値
        """
        rows = best_rows(self.first_paths(problem, theme_id), problem)

        return rows

    def first_paths(
        self, problem: str, theme_id: Optional[str] = None
    ) -> list[Path]:
        """
        評価がまだ決まっていない問題の, 先に取り分けた行の記録がある場所を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        theme_id: Optional[str] = None
            read_first と同じ

        Returns
        ----------
        paths: list[Path]
            記録のファイル. まだテーマに付いていなければ, ほかの問題のものも入る
        """
        if theme_id is not None:
            place = self.themes_dir / theme_id
            return [place / held_name(FIRST_FILE, problem)]
        paths = [
            path
            for path in sorted(self.themes_dir.glob(f"*/{FIRST_FILE}"))
            if not (path.parent / THEME_FILE).exists()
        ]

        return paths

    def held_rows(
        self, problem: str, attached: Optional[Attached]
    ) -> Optional[FirstRows]:
        """
        問いの評価の外にある, 先に取り分けた行か取り直した行の記録を読む関数

        どこに置いた記録を使うかは, 問いの評価が決まっているかで変わる. 記録を読むとき
        も書き換えるときも, 同じ場所を見るように, ここで決める

        Parameters
        ----------
        problem: str
            問題の識別子
        attached: Optional[Attached]
            問題の付いたテーマと問い. まだ付いていなければ None

        Returns
        ----------
        rows: Optional[FirstRows]
            記録. 足した行が外れたことを伝えられるように, 行の表が消えていても返す. 記
            録が無いか読めなければ None
        """
        theme_id = attached[0].id if attached else None
        if attached is not None and attached[1].evaluation is not None:
            return self.again_held(attached[0].id, problem)
        rows = self.first_held(problem, theme_id)

        return rows

    def again_held(self, theme_id: str, problem: str) -> Optional[FirstRows]:
        """
        取り直した行の記録を, 行の表が残っているかを見ずに読む関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        problem: str
            問題の識別子

        Returns
        ----------
        rows: Optional[FirstRows]
            記録. 無いか読めなければ None
        """
        rows = read_rows(self.again_path(theme_id, problem), problem)

        return rows

    def again_path(self, theme_id: str, problem: str) -> Path:
        """
        1 つ目の答えを確定した後に取り直した行の記録の場所を返す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        problem: str
            問題の識別子

        Returns
        ----------
        path: Path
            記録のファイル
        """
        path = self.themes_dir / theme_id / held_name(AGAIN_FILE, problem)

        return path

    def read_again(self, theme_id: str, problem: str) -> Optional[FirstRows]:
        """
        1 つ目の答えを確定した後に取り直した行を読む関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        problem: str
            問題の識別子

        Returns
        ----------
        rows: Optional[FirstRows]
            取り直した行. 無いか, 記録を読めないか, 行の表が消えていれば None
        """
        rows = self.again_held(theme_id, problem)

        return rows if rows is not None and has_tables(rows) else None

    def left_records(self, attached: Attached) -> list[Dropped]:
        """
        問いの評価に後から足したのに, 今測る行に入っていない記録を集める関数

        Parameters
        ----------
        attached: Attached
            問題の付いたテーマと問い. 測る間だけ使う, 行を替えたものでもよい

        Returns
        ----------
        left: list[Dropped]
            行を取り直したときに外れた記録. 同じ評価を使う, ほかの問いのために足した記録
            は入れない. 取り分けられないまま答えた問いでは, 先に取り分けた行に足した記録
        """
        theme, question = attached[0].theme, attached[1]
        used = theme.evaluation(question.evaluation) if theme else None
        if theme is None or used is None or question.problem is None:
            return []
        left = [
            item
            for item in self.seen_records(theme, question, used)
            if item.added.problem == question.problem
        ]

        return left

    def seen_records(
        self, theme: Theme, question: Question, used: Evaluation
    ) -> list[Dropped]:
        """
        問いの結果を見てから足したのに, 今の評価の行には入っていない記録を集める関数

        Parameters
        ----------
        theme: Theme
            テーマ
        question: Question
            テーマの中の問い
        used: Evaluation
            問いが使う評価

        Returns
        ----------
        seen: list[Dropped]
            unused_records の値のうち, 評価に書いてよいもの (fitting_records).
            left_records と違い, 同じ評価を使うほかの問いのために足した記録も入る. 問題
            が付いていなければ, 評価の記録のまま
        """
        problem = question.problem
        if problem is None:
            return used.dropped
        unused = unused_records(used, self.again_held(theme.id, problem))
        seen = fitting_records(theme, used, problem, unused)

        return seen

    def looked_with(
        self, theme: Theme, question: Question, used: Evaluation
    ) -> Evaluation:
        """
        付いている問題のために測り直した回数も合わせて数える評価を作る関数

        元の違う評価を選ぶと, 問題の回数は評価には書かれず, 問題の記録にだけある. 問題が
        付いている間だけ, 両方を数える

        Parameters
        ----------
        theme: Theme
            テーマ
        question: Question
            テーマの中の問い
        used: Evaluation
            問いが使う評価 (変えない)

        Returns
        ----------
        looked: Evaluation
            dropped を, seen_records の値に, 問題の記録にだけあるものを加えたものにした評
            価. 数えるためのもので, テーマには書かない
        """
        seen = self.seen_records(theme, question, used)
        looked = used.model_copy(update={"dropped": seen})
        if question.problem is None:
            return looked
        found = self.problem_rows(question.problem)
        looked.dropped = joined_records(looked, *found.values())

        return looked

    def carry_looks(
        self, theme: Theme, question: Question, before: Optional[Question]
    ) -> None:
        """
        問いの評価か問題を替えた後に, それまでに足した回数を, 選んだ評価に書く関数

        元の違う評価に選び直すと, 前の評価にある問題の回数は書けない. 問題を外すときと同
        じように, 問題の記録に写しておく (looked_with が数える)

        Parameters
        ----------
        theme: Theme
            テーマ (中の評価を直す)
        question: Question
            替えた後の問い
        before: Optional[Question]
            替える前の問い. 新しい問いは None

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            copy_rows と同じ場合
        """
        used = theme.evaluation(question.evaluation)
        measured = before if before and before.problem else None
        problem = question.problem or (measured.problem if measured else None)
        if used is None or problem is None:
            return
        left = theme.evaluation(measured.evaluation) if measured else None
        # 取り直した行のほかに, 評価が決まる前か, テーマに付く前に足した記録もある
        found = self.problem_rows(problem)
        best = pick_rows([*found.values()])
        held = joined_rows(best, *found.values()) if best else None
        used.dropped = carried_records(theme, used, left, problem, held)
        if measured is None:
            return
        if adds_looks(used, self.left_rows(theme, measured)):
            self.leave_rows(theme, measured, None)

    def left_rows(
        self, theme: Theme, question: Question
    ) -> Optional[FirstRows]:
        """
        問いの評価にある, 付いている問題のために足した記録を取り出す関数

        Parameters
        ----------
        theme: Theme
            テーマ
        question: Question
            問題を外すか, 評価を選び直す前の問い

        Returns
        ----------
        rows: Optional[FirstRows]
            問題のデータから取り分けた評価なら, その行の記録 (evaluation_rows). ほかは
            回数だけの記録 (looks_record). 評価が無いか, 一度も足していなければ None
        """
        used, problem = theme.evaluation(question.evaluation), question.problem
        if used is None or problem is None:
            return None
        rows = evaluation_rows(theme.id, used, problem) or looks_record(
            theme.id, used, problem, self.rows_place(theme.id)
        )

        return rows

    def problem_rows(self, problem: str) -> dict[Path, FirstRows]:
        """
        問題の, 先に取り分けた行と取り直した行の記録を, 全てのフォルダから集める関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: dict[Path, FirstRows]
            記録のファイルから, 読めた記録への表. 問題の付いていないテーマに残ったものも
            入る
        """
        paths = self.first_paths(problem)
        for name in (FIRST_FILE, AGAIN_FILE):
            held = held_name(name, problem)
            paths += sorted(self.themes_dir.glob(f"*/{held}"))
        read = {path: read_rows(path, problem) for path in paths}
        found = {path: rows for path, rows in read.items() if rows is not None}

        return found

    def join_rows(self, theme: Theme, question: Question) -> list[Path]:
        """
        問いに付ける問題に行を足した記録を, テーマのフォルダに写す関数 (ロックは呼び出し
        側が取る)

        評価の決まった問いに付けるときは, 評価の行で測るので写さない. 回数は
        carry_looks が評価に書くか, looked_with が元の記録から数える. 元の記録は, 問題を
        また外したときにも使うので残す

        Parameters
        ----------
        theme: Theme
            問題を付けた後のテーマ (まだ書いていないもの)
        question: Question
            問題を付けた問い

        Returns
        ----------
        moved: list[Path]
            テーマを書いた後で消す, 元の記録. 写さなければ空

        Raises
        ----------
        ThemeError
            copy_rows と同じ場合
        """
        problem = question.problem
        if problem is None or question.evaluation is not None:
            return []
        found = self.problem_rows(problem)
        best = pick_rows([*found.values()])
        rows = joined_rows(best, *found.values()) if best else None
        if rows is None or looks_of(rows) == 0:
            return []
        path = self.themes_dir / theme.id / held_name(FIRST_FILE, problem)
        self.copy_rows(rows, path, theme)
        kept = held_name(AGAIN_FILE, problem)
        moved = [item for item in found if item != path and item.name != kept]

        return moved

    def leave_rows(
        self,
        theme: Theme,
        question: Question,
        names: Optional[Collection[str]],
    ) -> list[Path]:
        """
        問いから外す問題に行を足した記録を, まだテーマに付いていない問題の記録に写す関数
        (ロックは呼び出し側が取る)

        ほかの問題から取り分けた評価で測っていて, 写せる行が無くても, 測り直した回数は残
        す. テーマの評価にだけ残すと, 評価かテーマを消したときに 0 に戻る

        Parameters
        ----------
        theme: Theme
            問題を外した後のテーマ (まだ書いていないもの)
        question: Question
            外す前の問い
        names: Optional[Collection[str]]
            今ある問題の識別子. 分からなければ None

        Returns
        ----------
        moved: list[Path]
            テーマを書いた後で消す, 元の記録. 取り直した行の記録は, 同じ評価に付け直した
            ときに使うので残す. 外す問題がもう無ければ, その問題の全ての記録

        Raises
        ----------
        ThemeError
            copy_rows と同じ場合
        """
        problem = question.problem
        if problem is None:
            return []
        found = self.problem_rows(problem)
        if names is not None and problem not in names:
            return [*found]
        left = self.left_rows(theme, question)
        records = [*found.values(), *([left] if left is not None else [])]
        # どれを選んでも, 今のモデルの分け方と違えば, 次に測るときに取り分け直す
        best = pick_rows(records)
        rows = joined_rows(best, *records) if best else None
        if rows is None or looks_of(rows) == 0:
            return []
        alone = [path for path in found if path.name == FIRST_FILE]
        folder = alone[0].parent if alone else self.themes_dir / new_id()
        path, kept = folder / FIRST_FILE, held_name(AGAIN_FILE, problem)
        self.copy_rows(rows, path, theme)
        moved = [item for item in found if item != path and item.name != kept]

        return moved

    def copy_rows(self, rows: FirstRows, path: Path, theme: Theme) -> None:
        """
        先に取り分けた行の表と記録を, 別のフォルダに写す関数 (ロックは呼び出し側が取る)

        表を写し終えてから記録を書く. 途中で止まっても, 元の記録と表は残る

        Parameters
        ----------
        rows: FirstRows
            記録
        path: Path
            記録を書くファイル
        theme: Theme
            問題を付けたか外したテーマ

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            写せない場合は 500 (テーマも元の記録も変えていない)
        """
        # テーマに残る評価と識別子が重ならないようにする
        if theme.evaluation(rows.evaluation) is not None:
            rows = rows.model_copy(update={"evaluation": new_id()})
        folder = self.themes_dir.expanduser().resolve() / path.parent.name
        try:
            moved = moved_rows(rows, folder / ROWS_DIR_NAME)
            moved = moved.model_copy(update={"back": None})
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, moved.model_dump_json(indent=2).encode("utf-8"))
        except OSError as error:
            raise ThemeError(500, UNSAVED) from error

    def change_held(
        self,
        theme_id: str,
        revision: Optional[str],
        edit: Callable[[Theme], list[Path]],
    ) -> StoredTheme:
        """
        問いの問題を付け外す操作を行い, 使わなくなった行の記録を消す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        revision: Optional[str]
            change と同じ
        edit: Callable[[Theme], list[Path]]
            テーマを直し, 書いた後で消す記録を返す関数

        Returns
        ----------
        stored: StoredTheme
            change と同じ

        Raises
        ----------
        ThemeError
            change と同じ場合. 記録は消さない
        """
        moved: list[Path] = []
        with self.lock:
            stored = self.rewrite(
                self.read(theme_id),
                revision,
                lambda theme: moved.extend(edit(theme)),
            )
            folders = self.drop_records(moved)
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)

        return stored

    def drop_records(self, paths: Sequence[Path]) -> list[Path]:
        """
        使わなくなった, 取り分けた行の記録を消す関数 (ロックは呼び出し側が取る)

        テーマのフォルダの表は, 次の片付け (clear_rows) で消える

        Parameters
        ----------
        paths: Sequence[Path]
            記録のファイル

        Returns
        ----------
        folders: list[Path]
            ロックを放した後に消す, ほかに何も使っていないフォルダ (名前は変えてある)
        """
        folders = []
        for path in paths:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
                kept = [
                    path.parent / name for name in (THEME_FILE, TRIAL_FILE)
                ]
                if path.name != FIRST_FILE or any(map(Path.exists, kept)):
                    continue
                removing = self.themes_dir / f".removing-{uuid.uuid4().hex}"
                path.parent.rename(removing)
                folders.append(removing)

        return folders

    def drop_problem(self, problem: str) -> None:
        """
        消した問題の, 先に取り分けた行の記録を消す関数

        Parameters
        ----------
        problem: str
            消した問題の識別子

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            保存場所のフォルダを開けない場合は 500
        """
        with self.lock:
            placed = self.attached(problem) is not None
            # 問いに残っている間のものは, 問いから外すときに消す (leave_rows)
            gone = [
                path
                for path in self.problem_rows(problem)
                if not placed or path.name == FIRST_FILE
            ]
            folders = self.drop_records(gone)
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)

    def held_path(self, rows: FirstRows, attached: Optional[Attached]) -> Path:
        """
        取り分けた行の記録を, 今の問いの状態で置く場所を返す関数

        Parameters
        ----------
        rows: FirstRows
            取り分けた行
        attached: Optional[Attached]
            問題の付いた, 今のテーマと問い. まだ付いていなければ None

        Returns
        ----------
        path: Path
            記録のファイル. held_rows が次に読む場所

        Raises
        ----------
        ThemeError
            取り分けた後に, 問題か評価が付け替わっていれば 409
        """
        folder = self.themes_dir / rows.theme
        if attached is None:
            return folder / FIRST_FILE
        stored, question = attached
        used = question.evaluation
        fits = rows.theme == stored.id and used in (None, rows.evaluation)
        if not fits:
            raise ThemeError(409, worded(CHANGED_SPLIT, data_unit(rows.data)))
        name = FIRST_FILE if used is None else AGAIN_FILE
        path = folder / held_name(name, rows.made.problem)

        return path

    def write_first(
        self,
        rows: FirstRows,
        before: Optional[FirstRows] = None,
        theme_id: Optional[str] = None,
    ) -> None:
        """
        取り分けた行の記録を書く関数

        取り分けるのには時間がかかり, その間に, ほかの画面で行が足されたり答えが確定し
        たりする. 取り分け始めたときの記録のままのときだけ書く

        Parameters
        ----------
        rows: FirstRows
            取り分けた行 (表はもう書いてあること)
        before: Optional[FirstRows] = None
            取り分ける前に held_rows で読んだ記録. 無ければ None
        theme_id: Optional[str] = None
            問題の付いた問いのあるテーマの識別子. まだテーマに付いていなければ None

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            取り分けている間にテーマが消されていれば 404, 記録か, 問題の付いた問いが替
            わっていれば 409
        OSError
            書き込めない場合
        """
        problem = rows.made.problem
        content = rows.model_dump_json(indent=2).encode("utf-8")
        with self.lock:
            if theme_id is not None:
                self.check_left(theme_id)
            found = self.attached(problem)
            if (found[0].id if found else None) != theme_id or (
                self.held_rows(problem, found) != before
            ):
                unit = data_unit(rows.data)
                raise ThemeError(409, worded(CHANGED_SPLIT, unit))
            write_atomic(self.held_path(rows, found), content)

    def drop_again(self, rows: FirstRows) -> None:
        """
        使わなくなった, 取り直した行の記録を消す関数

        Parameters
        ----------
        rows: FirstRows
            again_held で読んだ記録. その後に替わっていれば消さない

        Returns
        ----------
        None
        """
        problem = rows.made.problem
        with self.lock, contextlib.suppress(OSError):
            if self.again_held(rows.theme, problem) == rows:
                self.again_path(rows.theme, problem).unlink(missing_ok=True)

    def check_left(self, theme_id: str) -> None:
        """
        テーマが消されていないかを確かめる関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            消されていれば 404
        """
        if not (self.themes_dir / theme_id / THEME_FILE).exists():
            raise ThemeError(404, MISSING_THEME)

    def read_trial(
        self, problem: str, theme_id: Optional[str] = None
    ) -> Optional[FirstTrial]:
        """
        評価がまだ決まっていない問題のために, 先に残した環境を探す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        theme_id: Optional[str] = None
            read_first と同じ

        Returns
        ----------
        trial: Optional[FirstTrial]
            残した環境. 無いか, 記録を読めないか, 環境が消えていれば None
        """
        found = sorted(self.themes_dir.glob(f"*/{TRIAL_FILE}"))
        paths = [
            path for path in found if not (path.parent / THEME_FILE).exists()
        ]
        if theme_id is not None:
            place = self.themes_dir / theme_id
            paths = [place / held_name(TRIAL_FILE, problem)]
        for path in paths:
            try:
                trial = FirstTrial.model_validate_json(path.read_bytes())
            except (OSError, ValueError):
                continue
            kept = Path(trial.data.source).is_dir()
            named = trial.theme == path.parent.name
            if trial.problem == problem and named and kept:
                return trial

        return None

    def write_trial(self, trial: FirstTrial, name: str = TRIAL_FILE) -> None:
        """
        先に残した環境の記録を書く関数

        Parameters
        ----------
        trial: FirstTrial
            残した環境 (コピーはもう置いてあること)
        name: str = TRIAL_FILE
            記録のファイルの名前. TRIAL_FILE のほかは, もうあるテーマのフォルダに書く

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            残している間にテーマが消されていれば 404
        OSError
            書き込めない場合
        """
        path = self.themes_dir / trial.theme / name
        content = trial.model_dump_json(indent=2).encode("utf-8")
        with self.lock:
            if name != TRIAL_FILE:
                self.check_left(trial.theme)
            write_atomic(path, content)

    def read_tried(self, theme_id: str) -> dict[str, list[str]]:
        """
        テーマの方策を動かし終えた実験を読む関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子 (まだ無いテーマでは, 先に決めたもの)

        Returns
        ----------
        tried: dict[str, list[str]]
            キーが乱数の種, 値が実験の識別子の並び. 記録が無いか読めなければ空
        """
        path = self.themes_dir / theme_id / TRIED_FILE
        try:
            written = json.loads(path.read_text(encoding="utf-8"))
            tried = {str(key): [*map(str, written[key])] for key in written}
        except (OSError, ValueError, TypeError):
            return {}

        return tried

    def add_tried(self, theme_id: str, seed: Any, runs: list[str]) -> None:
        """
        方策を動かし終えた実験を, 記録に足す関数

        書けなくても, 動かした結果は出せるので止めない

        Parameters
        ----------
        theme_id: str
            テーマの識別子 (まだ無いテーマでは, 先に決めたもの)
        seed: Any
            乱数の種
        runs: list[str]
            動かした方策を学習した実験

        Returns
        ----------
        None
        """
        with self.lock, contextlib.suppress(OSError):
            tried = self.read_tried(theme_id)
            before = tried.get(str(seed), [])
            tried[str(seed)] = [*dict.fromkeys([*before, *runs])]
            if tried[str(seed)] != before:
                write_atomic(
                    self.themes_dir / theme_id / TRIED_FILE,
                    json.dumps(tried, indent=2).encode("utf-8"),
                )

    def read_layers(self, theme_id: str) -> list[AskedLayers]:
        """
        テーマで頼んだ, 層ごとの測定を読む関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子

        Returns
        ----------
        items: list[AskedLayers]
            頼んだ順の, 頼んだもの. 記録が無ければ空

        Raises
        ----------
        ThemeError
            記録を読めない場合は 409 (空とみなすと, 次に書くときに前の記録が消える)
        """
        path = self.themes_dir / theme_id / LAYERS_FILE
        try:
            items = LayersFile.model_validate_json(path.read_bytes()).items
        except (FileNotFoundError, NotADirectoryError):
            return []
        except (OSError, ValueError) as error:
            detail = UNREADABLE_LAYERS.format(path=shown_path(str(path)))
            raise ThemeError(409, detail) from error

        return items

    def change_layers(
        self,
        theme_id: str,
        edit: Callable[[list[AskedLayers]], list[AskedLayers]],
        question_id: Optional[str] = None,
    ) -> list[AskedLayers]:
        """
        テーマで頼んだ, 層ごとの測定の記録を直して書く関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        edit: Callable[[list[AskedLayers]], list[AskedLayers]]
            今の記録から, 新しい記録を作る関数
        question_id: Optional[str] = None
            今もあることを確かめる問い (足すとき)

        Returns
        ----------
        items: list[AskedLayers]
            書いた記録

        Raises
        ----------
        ThemeError
            無いテーマか問いは 404, 記録を読めない場合は 409, 書き込めない場合は 500
        """
        with self.lock:
            stored = self.read(theme_id)
            if question_id is not None:
                get_question(open_theme(stored, None), question_id)
            before = self.read_layers(theme_id)
            items = edit(before)
            if items == before:
                return items
            content = LayersFile(items=items).model_dump_json(indent=2)
            try:
                write_atomic(
                    stored.path.parent / LAYERS_FILE, content.encode("utf-8")
                )
            except OSError as error:
                raise ThemeError(500, UNSAVED_LAYERS) from error

        return items

    def asks_layers(
        self, key: str, besides: Optional[tuple[str, str]] = None
    ) -> bool:
        """
        層ごとの測定を頼んだ問いが, どれかのテーマに残っているかを返す関数

        Parameters
        ----------
        key: str
            推論の段階の結果の番号
        besides: Optional[tuple[str, str]] = None
            見ない問い (テーマの識別子と問いの識別子)

        Returns
        ----------
        asked: bool
            残っていれば True. 記録を読めないテーマが頼んでいるかは分からないので, その
            ときも True
        """
        for path in self.themes_dir.glob(f"*/{LAYERS_FILE}"):
            # 消している途中で止まったテーマのフォルダは数えない
            theme_id = path.parent.name
            if not ID_PATTERN.fullmatch(theme_id):
                continue
            try:
                items = self.read_layers(theme_id)
            except ThemeError:
                return True
            if any(
                item.id == key and (theme_id, item.question) != besides
                for item in items
            ):
                return True

        return False

    def drop_first(self, theme_id: str) -> None:
        """
        使わなくなった, 先に取り分けた行か環境をフォルダごと消す関数

        Parameters
        ----------
        theme_id: str
            先に決めたテーマの識別子

        Returns
        ----------
        None
        """
        with self.lock:
            place = self.themes_dir / theme_id
            # 答えを確定した後は, テーマが使っている
            if not (place / THEME_FILE).exists():
                shutil.rmtree(place, ignore_errors=True)

    def drop_rows(self, theme_id: str, place: Path) -> None:
        """
        記録に残らなかった, 行の表か環境の写しを消す関数

        Parameters
        ----------
        theme_id: str
            置いたテーマの識別子
        place: Path
            行の表か環境の写しのフォルダ

        Returns
        ----------
        None
        """
        shutil.rmtree(place, ignore_errors=True)
        # まだ確定していないか, 書いている間に消されたテーマなら, フォルダも要らない. 前に
        # 取り分けた記録があれば, その表と, 足した行の表が入っている
        folder = self.themes_dir / theme_id
        if not any(
            (folder / name).exists() for name in (FIRST_FILE, TRIAL_FILE)
        ):
            self.drop_first(theme_id)

    def set_aside(
        self,
        theme_id: str,
        before: Evaluation,
        data: EvaluationData,
        made: SetAside,
    ) -> StoredTheme:
        """
        評価のデータを取り分けた評価の行に替え, 取り分けた記録を残す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        before: Evaluation
            取り分ける前に読んだ評価
        data: EvaluationData
            評価に使う行の表
        made: SetAside
            取り分けた記録

        Returns
        ----------
        stored: StoredTheme
            記録したテーマ. 確定した答えに, 新しい見直しの印は付かない

        Raises
        ----------
        ThemeError
            取り分けている間に評価が直されていれば 409, 消されていれば 404,
            ほかは change と同じ場合
        """

        def edit(theme: Theme) -> None:
            evaluation = get_evaluation(theme, before.id)
            if not same_content(
                evaluation_content(evaluation), evaluation_content(before)
            ):
                raise ThemeError(409, CHANGED_EVALUATION)
            use_set_aside(theme, evaluation, data, made)

        stored = self.change(theme_id, None, edit)

        return stored

    def add_rows(
        self,
        theme_id: str,
        question: Question,
        before: Evaluation,
        added: Added,
        dropped: Sequence[Dropped],
    ) -> StoredTheme:
        """
        後から集めた行を足した評価をテーマに足し, 1 つの問いだけを切り替える関数

        元の評価と, 確定した答えに残した評価は替えない. 元の評価で測ったほかの問いも,
        元の評価のまま残る. この問いの答えから足した, まだ答えも問題も無い問いは, 足し
        た後の評価で測るようにする

        取り直した行で測っている問いでは, ここで足しても測る行は変わらない. どこに足すか
        は Firsts.add が決めるので, ほかからは呼ばない

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question: Question
            行を足す前に読んだ, 答えを言い切れなかった問い
        before: Evaluation
            行を足す前に読んだ, 問いの評価
        added: Added
            行を足した記録. 表はもう書いてあること
        dropped: Sequence[Dropped]
            足した後の行に入っていない, 前に足した記録 (count_missing の値)

        Returns
        ----------
        stored: StoredTheme
            足したテーマ. 途中で断ったときは, テーマは元のまま

        Raises
        ----------
        ThemeError
            無い問いか評価は 404. 足している間に, 問いの評価か問題か, 問題のデータから
            評価に使う行を除き直した記録か, 評価の中身が替わっているか, 足した後の表が
            消えているか, 記録の中身が食い違えば 409. ほかは change と同じ場合
        """
        unit = data_unit(added.data)

        def edit(theme: Theme) -> None:
            now = get_question(theme, question.id)
            evaluation = get_evaluation(theme, before.id)
            asked = (before.id, added.problem, question.separated)
            if (now.evaluation, now.problem, now.separated) != asked:
                raise ThemeError(409, worded(CHANGED_ROWS, unit))
            # 行を足すと, 取り分けた記録の中身の値も変わる
            kept = evaluation.set_aside, evaluation.dropped
            if kept != (before.set_aside, before.dropped) or not same_content(
                evaluation_content(evaluation), evaluation_content(before)
            ):
                raise ThemeError(409, worded(CHANGED_ROWS, unit))
            check_table(added)
            # 元の違う評価に足した記録は, 取り直した行の記録に残したままにする
            fitting = fitting_records(
                theme, evaluation, added.problem, dropped
            )
            try:
                grown = grow_evaluation(evaluation, new_id(), added, fitting)
                theme.evaluations.append(grown)
                switch_questions(theme, now, evaluation, grown, added)
            except Ungrown as error:
                raise ThemeError(409, worded(error.words, unit)) from error

        stored = self.change(theme_id, None, edit)

        return stored

    def clear_missing(
        self,
        theme_id: str,
        question: Question,
        before: Evaluation,
        dropped: Sequence[Dropped],
    ) -> StoredTheme:
        """
        評価の外れた記録を, 入っていない行の数を直したものに替える関数

        行も回数も変わらないので, 評価は替えずに中だけを直す. 書き先は
        Firsts.clear_missing が決めるので, ほかからは呼ばない

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question: Question
            直す前に読んだ問い
        before: Evaluation
            直す前に読んだ, 問いの評価
        dropped: Sequence[Dropped]
            直した記録

        Returns
        ----------
        stored: StoredTheme
            直したテーマ

        Raises
        ----------
        ThemeError
            無い問いか評価は 404. 問いの評価か, 評価の記録が替わっていれば 409. ほかは
            change と同じ場合
        """

        def edit(theme: Theme) -> None:
            now = get_question(theme, question.id)
            evaluation = get_evaluation(theme, before.id)
            if now.evaluation != before.id or (
                evaluation.set_aside,
                evaluation.dropped,
            ) != (before.set_aside, before.dropped):
                raise ThemeError(
                    409, worded(CHANGED_ROWS, data_unit(before.data))
                )
            evaluation.dropped = list(dropped)

        stored = self.change(theme_id, None, edit)

        return stored

    def add_first_rows(
        self, before: FirstRows, added: Added, dropped: Sequence[Dropped]
    ) -> FirstRows:
        """
        先に取り分けた行か取り直した行の記録に, 後から集めた行を足す関数

        どの記録に書くかは, 今の問いの状態から決める. 答えを確定した後の問いに, 誰も読ま
        ない記録を残さないようにするため. add_rows と同じく, Firsts.add のほかからは呼
        ばない

        Parameters
        ----------
        before: FirstRows
            行を足す前に読んだ記録
        added: Added
            行を足した記録. 表はもう書いてあること
        dropped: Sequence[Dropped]
            add_rows と同じ

        Returns
        ----------
        rows: FirstRows
            書いた記録. 途中で断ったときは, 記録は元のまま

        Raises
        ----------
        ThemeError
            足している間に, 記録が消えたか, 別の行に替わったか, 答えが確定したか, 足し
            た後の表が消えているか, 記録の中身が食い違えば 409. ほかは write と同じ場
            合
        OSError
            書き込めない場合
        """
        problem, unit = before.made.problem, data_unit(added.data)
        try:
            rows = grow_first(before, added, dropped)
        except Ungrown as error:
            raise ThemeError(409, worded(error.words, unit)) from error
        content = rows.model_dump_json(indent=2).encode("utf-8")
        with self.lock:
            attached = self.attached(problem)
            if self.held_rows(problem, attached) != before:
                raise ThemeError(409, worded(CHANGED_ROWS, unit))
            check_table(added)
            path = self.held_path(before, attached)
            if attached is not None:
                self.renew_file(attached[0])
            write_atomic(path, content)

        return rows

    def renew_file(self, stored: StoredTheme) -> None:
        """
        テーマのファイルを, 前の版の ML-Studio では開けない形に書き直す関数 (ロックは呼
        び出し側が取る)

        前の版は, 行を足した記録を読めないので, 無いものとして取り分け直し, 記録を上書
        きして表も消す. テーマごと開けなければ, 記録は残る

        Parameters
        ----------
        stored: StoredTheme
            行を足した記録を置くテーマ

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            write と同じ場合
        """
        try:
            body = yaml.safe_load(stored.path.read_bytes())
        except (OSError, yaml.YAMLError) as error:
            raise ThemeError(500, UNSAVED) from error
        theme = stored.theme
        if theme is not None and body.get("format_version") != FORMAT_VERSION:
            self.write(theme)

    def use_environment(
        self, theme_id: str, before: Evaluation, data: EvaluationData
    ) -> StoredTheme:
        """
        評価の環境を, テーマに残したコピーに替える関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        before: Evaluation
            写す前に読んだ評価
        data: EvaluationData
            テーマに残した環境の場所と, 動かし方

        Returns
        ----------
        stored: StoredTheme
            替えたテーマ

        Raises
        ----------
        ThemeError
            無い評価は 404, 写している間に評価の中身が直されていれば 409, ほか
            は change と同じ場合
        """

        def edit(theme: Theme) -> None:
            evaluation = get_evaluation(theme, before.id)
            if not same_data(evaluation.data, before.data):
                raise ThemeError(409, CHANGED_THEME)
            use_environment(theme, evaluation, data)

        stored = self.change(theme_id, None, edit)

        return stored

    def choose_environment(
        self,
        theme_id: str,
        question: Question,
        evaluation: Evaluation,
        reused: Optional[str],
        inherited: Optional[Inherited] = None,
    ) -> StoredTheme:
        """
        どの環境で方策を比べるかを, 問いに残す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question: Question
            選ぶ前に読んだ問い
        evaluation: Evaluation
            使う評価. テーマに無ければ足す
        reused: Optional[str]
            前と同じ環境で比べると選んだときの, 新しい方策を学習した環境の印. 新しい
            環境で比べるなら None
        inherited: Optional[Inherited] = None
            選ぶ前に比べていた前のモデル. 引き継いだ記録の無い問いにだけ残す. 新しい環
            境では別の評価になるので, 残さないと, 比べる相手が分からなくなる

        Returns
        ----------
        stored: StoredTheme
            直したテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404, 選んでいる間に問いの評価が替わっていれば 409, ほかは
            change と同じ場合
        """

        def edit(theme: Theme) -> None:
            found = get_question(theme, question.id)
            if found.evaluation != question.evaluation:
                raise ThemeError(409, CHANGED_THEME)
            if theme.evaluation(evaluation.id) is None:
                theme.evaluations.append(evaluation)
            if found.evaluation != evaluation.id:
                # 増やした回数は, 前の環境で動かしたときのもの
                found.evaluation, found.episodes = evaluation.id, None
            found.inherited = found.inherited or inherited
            found.reused = reused

        stored = self.change(theme_id, None, edit)

        return stored

    def allow_trials(
        self,
        theme_id: str,
        question_id: str,
        episodes: Optional[int] = None,
        margin: Optional[float] = None,
    ) -> StoredTheme:
        """
        方策を動かしてよいと人が確かめたこと, 増やした回数と, 動かし始めたとき
        の気にしない差の範囲を残す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            方策を動かして比べる問い
        episodes: Optional[int] = None
            増やした回数. 増やさなければ None
        margin: Optional[float] = None
            動かし始めたときの, 気にしない差の範囲. 決めていなければ None

        Returns
        ----------
        stored: StoredTheme
            直したテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404, ほかは change と同じ場合
        """

        def edit(theme: Theme) -> None:
            question = get_question(theme, question_id)
            evaluation = get_evaluation(theme, question.evaluation or "")
            if question.started is None:
                question.started = Started(margin=margin)
            evaluation.simulated_at = evaluation.simulated_at or now_stamp()
            question.episodes = episodes or question.episodes

        stored = self.change(theme_id, None, edit)

        return stored

    def add_evaluation(
        self, theme_id: str, data: EvaluationInput
    ) -> StoredTheme:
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
        stored: StoredTheme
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

        stored = self.change(theme_id, None, edit)

        return stored

    def update_evaluation(
        self, theme_id: str, evaluation_id: str, data: EvaluationEdit
    ) -> StoredTheme:
        """
        評価を直す関数

        データを替えると, 評価に使う行を取り分けた記録も, 後から行を足した記録も当て
        はまらなくなるので外す. 次の問いへ進むときに, 替えたデータから取り分け直す. 足
        して測り直した回数は残す

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        evaluation_id: str
            評価の識別子
        data: EvaluationEdit
            評価の項目と, 見ていたテーマのバージョン

        Returns
        ----------
        stored: StoredTheme
            直したテーマ

        Raises
        ----------
        ThemeError
            無い評価は 404, ほかは change と同じ場合
        """

        gone: list[FirstRows] = []

        def edit(theme: Theme) -> None:
            before = get_evaluation(theme, evaluation_id)
            same = same_data(before.data, data.data)
            if not same:
                gone.extend(self.retaken_rows(theme, before))
            theme.evaluations[theme.evaluations.index(before)] = Evaluation(
                **data.model_dump(exclude={"revision"}),
                id=evaluation_id,
                set_aside=before.set_aside if same else None,
                simulated_at=before.simulated_at if same else None,
                added=before.added if same else [],
                dropped=(
                    before.dropped
                    if same
                    else [
                        item.model_copy(update={"missing": None})
                        for item in dropped_records(None, before, *gone)
                    ]
                ),
            )

        with self.lock:
            stored = self.rewrite(self.read(theme_id), data.revision, edit)
            # 評価に移した後で消す. 書けなかったときは, 取り直した行も残る
            for rows in gone:
                with contextlib.suppress(OSError):
                    path = self.again_path(theme_id, rows.made.problem)
                    path.unlink(missing_ok=True)

        return stored

    def retaken_rows(self, theme: Theme, used: Evaluation) -> list[FirstRows]:
        """
        評価を使う問いのために, 答えを確定した後に取り直した行の記録を集める関数

        Parameters
        ----------
        theme: Theme
            テーマ
        used: Evaluation
            テーマの中の評価

        Returns
        ----------
        retaken: list[FirstRows]
            足した記録を全て評価に書いてよい (fitting_records) もの. 問いの順. 元の違う
            評価を取り直したものは, 問題の記録に残すので入れない
        """
        retaken = []
        for question in theme.questions:
            problem = question.problem
            if problem is None or question.evaluation != used.id:
                continue
            rows = self.again_held(theme.id, problem)
            drops = dropped_records(None, rows)
            fitting = fitting_records(theme, used, problem, drops)
            if rows is not None and len(fitting) == len(drops):
                retaken.append(rows)

        return retaken

    def delete_evaluation(
        self,
        theme_id: str,
        evaluation_id: str,
        revision: str,
        names: Optional[Collection[str]] = None,
    ) -> StoredTheme:
        """
        評価を消す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        evaluation_id: str
            評価の識別子
        revision: str
            人が見ていたテーマのバージョン
        names: Optional[Collection[str]] = None
            今ある問題の識別子. 分からなければ None

        Returns
        ----------
        stored: StoredTheme
            消したテーマ

        Raises
        ----------
        ThemeError
            無い評価は 404, 問いが使っているか, 測るものに選んでいるか, 消すと行を足し
            た回数が分からなくなれば (loses_looks) 409, ほかは change と同じ場合. 今の
            問いが使っていなければ, 前の結論が使っていても消せる (確定したときの評価の
            中身は, 結論に残っているため)
        """

        def edit(theme: Theme) -> None:
            found = get_evaluation(theme, evaluation_id)
            for item in theme.questions:
                if evaluation_id in (item.evaluation, item.evaluation_choice):
                    raise ThemeError(
                        409,
                        f"問い「{shown(item.text)}」がこの評価を使っているので、"
                        "消せません。",
                    )
            if loses_looks(theme, found, names):
                raise ThemeError(
                    409, worded(NEEDED_LOOKS, data_unit(found.data))
                )
            theme.evaluations.remove(found)

        stored = self.change(theme_id, revision, edit)

        return stored

    def add_question(self, theme_id: str, data: QuestionInput) -> StoredTheme:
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
        stored: StoredTheme
            足したテーマ

        Raises
        ----------
        ThemeError
            問題がほかの問いに付いていれば 409, ほかは build_question と
            change と同じ場合
        """

        def edit(theme: Theme) -> list[Path]:
            question = build_question(theme, data, None)
            if question.problem is not None:
                self.check_free(question.problem, None)
            theme.questions.append(question)
            self.carry_looks(theme, question, None)
            return self.join_rows(theme, question)

        stored = self.change_held(theme_id, None, edit)

        return stored

    def update_question(
        self,
        theme_id: str,
        question_id: str,
        data: QuestionEdit,
        names: Optional[Collection[str]] = None,
    ) -> StoredTheme:
        """
        問いを直す関数 (確定した結論は変えない)

        評価か問題を替えたら, それまでに足した回数を, 選んだ評価に書く. 問題を付け外した
        ら, 行を足した記録も, 付け外した先に移す

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        data: QuestionEdit
            問いの項目と, 見ていたテーマのバージョン
        names: Optional[Collection[str]] = None
            今ある問題の識別子. 分からなければ None

        Returns
        ----------
        stored: StoredTheme
            直したテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404, 問題がほかの問いに付いていれば 409, ほかは
            build_question と change と同じ場合
        """

        def edit(theme: Theme) -> list[Path]:
            before = get_question(theme, question_id)
            question = build_question(theme, data, before)
            # 前から付いている問題は確かめない. ファイルを直して 2 つの問いに
            # 付いてしまった後でも, 文や線を直せるようにするため
            if question.problem not in (None, before.problem):
                self.check_free(question.problem, question_id)
            theme.questions[theme.questions.index(before)] = question
            now = (question.evaluation, question.problem)
            if now != (before.evaluation, before.problem):
                self.carry_looks(theme, question, before)
            if question.problem == before.problem:
                return []
            left = self.leave_rows(theme, before, names)
            return [*left, *self.join_rows(theme, question)]

        stored = self.change_held(theme_id, data.revision, edit)

        return stored

    def delete_question(
        self,
        theme_id: str,
        question_id: str,
        revision: str,
        names: Optional[Collection[str]] = None,
    ) -> StoredTheme:
        """
        問いを, 確定した結論ごと消す関数

        付いている問題に行を足した記録は, 問題を外したときと同じように残す

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        revision: str
            人が見ていたテーマのバージョン
        names: Optional[Collection[str]] = None
            今ある問題の識別子. 分からなければ None

        Returns
        ----------
        stored: StoredTheme
            消したテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404. ほかの問いが前提にしているか, この問いの結論を
            前提に確定した結論が残っていれば 409 (何を前提にした結論かが
            分からなくなるため). ほかは change と同じ場合
        """

        def edit(theme: Theme) -> list[Path]:
            found = get_question(theme, question_id)
            for item in theme.questions:
                if item.id == question_id:
                    continue
                premises = [
                    *item.premises,
                    *(
                        premise
                        for past in item.conclusions
                        for premise in past.basis.premises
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
            if names is None or found.problem in names:
                left = found.model_copy(update={"problem": None})
                self.carry_looks(theme, left, found)
            return self.leave_rows(theme, found, names)

        stored = self.change_held(theme_id, revision, edit)

        return stored

    def confirm(
        self,
        theme_id: str,
        question_id: str,
        data: ConclusionInput,
        needs_line: bool = True,
        carried: Optional[Carried] = None,
        borrowed: Optional[Borrowed] = None,
        candidates: Optional[list[str]] = None,
    ) -> StoredTheme:
        """
        問いの結論を確定し, 前の結論の後ろに足す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        data: ConclusionInput
            結論と, 見ていたテーマのバージョン
        needs_line: bool = True
            「使ってよい」と確定するのに, 問いの線が要るか
        carried: Optional[Carried] = None
            次の問いに引き継ぐモデル. 選んでいなければ None
        borrowed: Optional[Borrowed] = None
            conclude と同じ
        candidates: Optional[list[str]] = None
            conclude と同じ

        Returns
        ----------
        stored: StoredTheme
            足したテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404, 答えの値が問い方に合わないか, 線の無い問いで
            「使ってよい」を選んだ場合は 400, ほかは change と同じ場合
        """

        def edit(theme: Theme) -> None:
            question = get_question(theme, question_id)
            used, looked = theme.evaluation(question.evaluation), None
            if used is not None:
                used.dropped = self.seen_records(theme, question, used)
                looked = self.looked_with(theme, question, used)
            conclude(
                theme,
                question,
                data,
                needs_line,
                carried,
                looked,
                borrowed,
                candidates,
            )

        stored = self.change(theme_id, data.revision, edit)

        return stored

    def keep(
        self,
        theme_id: str,
        question_id: str,
        data: Seen,
        unmeasured: Optional[str] = None,
    ) -> StoredTheme:
        """
        見直しの印の付いた問いを「このままでよい」とし, そのときの中身を
        記録する関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        data: Seen
            見ていたテーマのバージョン
        unmeasured: Optional[str] = None
            測って答えた問いを, 測り直さずに認めるときの訳

        Returns
        ----------
        stored: StoredTheme
            記録したテーマ. 印の無い問いは何も書かない

        Raises
        ----------
        ThemeError
            無い問いは 404, 「使ってよい」で確定した問いに線が無ければ 409,
            ほかは change と同じ場合
        """

        def edit(theme: Theme) -> None:
            question = get_question(theme, question_id)
            check_keep(question)
            if review_marks(theme, question):
                basis = current_basis(theme, question)
                question.kept = Kept(
                    basis=basis, kept_at=now_stamp(), unmeasured=unmeasured
                )
                # 前提と, 問題を始めた層の番号も, 見て認めた今の結論に進める
                question.premises = list(basis.premises)
                question.begun = renewed_begun(theme, question)

        stored = self.change(theme_id, data.revision, edit)

        return stored

    def answer(
        self,
        problem: str,
        data: AnswerInput,
        needs_line: bool = True,
        rows: Optional[FirstRows] = None,
        carried: Optional[Carried] = None,
        tried: bool = False,
        trial: Optional[FirstTrial] = None,
        borrowed: Optional[Borrowed] = None,
        candidates: Optional[list[str]] = None,
    ) -> Answered:
        """
        問題の付いた問いの答えを確定し, 次の問いを足す関数

        問題がまだテーマに付いていなければ, テーマと評価と問いもここで作る. 付い
        た問いに評価がまだ無ければ, 評価だけをここで作る.
        全てを 1 回で書くので, 途中で止まっても半分だけは残らない. 次の問いに
        問題は付けない (問題を作れたら attach で付ける)

        Parameters
        ----------
        problem: str
            問題の識別子
        data: AnswerInput
            問い, 答え, 次の問いと, 人が見ていたテーマのバージョン
        needs_line: bool = True
            「使ってよい」と確定するのに, 問いの線が要るか
        rows: Optional[FirstRows] = None
            評価がまだ決まっていない問題を測るために先に取り分けた行か, 答えを
            確定した後に取り直した行. テーマの評価に使う. どちらも無ければ
            None
        carried: Optional[Carried] = None
            次の問いに引き継ぐモデル. 選んでいなければ None
        tried: bool = False
            方策を動かした結果を見て確定するか
        trial: Optional[FirstTrial] = None
            評価がまだ決まっていない問題の方策を動かすために, 先に残した環境.
            残していなければ None
        borrowed: Optional[Borrowed] = None
            conclude と同じ
        candidates: Optional[list[str]] = None
            conclude と同じ

        Returns
        ----------
        answered: Answered
            書いたテーマと, 問いと次の問いの識別子. 同じ答えから同じ文の
            次の問いに進んでいれば, 新しく足さずに今ある問いを返す

        Raises
        ----------
        ThemeError
            人が見ていた後にテーマが作られたか直されているか, 先に取り分けた行の記録が
            替わったか, その表か先に残した環境が消えていれば 409. 答えも次の問いも無い
            場合, 確定した答えが無い場合, テーマを作るのに目指すことが無い場合, 評価を
            作るのに評価が無い場合は 400.
            ほかは build_question, conclude, write と同じ場合
        """
        if data.conclusion is None and data.next_question is None:
            raise ThemeError(400, NOTHING_SENT)
        added: list[str] = []
        settled: list[Evaluation] = []

        def edit(theme: Theme) -> None:
            before = next(
                item for item in theme.questions if item.problem == problem
            )
            used = before.evaluation
            if used is None:
                made = first_evaluation(data, rows, trial)
                theme.evaluations.append(made)
                used = made.id
            elif rows is not None:
                replace_rows(theme, rows)
            kept = get_evaluation(theme, used)
            settled.append(kept)
            if data.conclusion and undecided:
                # 先に取り分けた行を使わずに答えても, その行に足したことは残す
                kept.dropped = unused_records(kept, held)
            elif data.conclusion:
                kept.dropped = self.seen_records(theme, before, kept)
            question = build_question(
                theme,
                asked_question(data.question, used, before.premises, problem),
                before,
                renewed=data.conclusion is not None,
            )
            if before.evaluation is None and trial is not None:
                question.episodes = trial.episodes
            if tried and question.started is None:
                question.started = Started(margin=before.margin)
            theme.questions[theme.questions.index(before)] = question
            if data.conclusion is not None:
                looked = self.looked_with(theme, question, kept)
                conclude(
                    theme,
                    question,
                    data.conclusion,
                    needs_line,
                    carried,
                    looked,
                    borrowed,
                    candidates,
                )
            if data.next_question is None:
                return
            # 問題を作らない問いは評価を使わない. 後で問題を作るときに引き継ぐ (ほか
            # の評価か, 別のものを測ると選んでいれば, 選んだことを残す)
            passed = question.evaluation if data.with_problem else None
            following = add_following(
                theme, question, data.next_question, passed
            )
            # もう答えた問いは, 選んだモデルを替えると答えの元が替わるので, 選び直さない
            if following.latest() is None:
                following.borrows = (
                    data.borrows
                    and data.with_problem
                    and can_borrow(theme, following)
                )
            added.append(following.id)

        with self.lock:
            if rows is not None and not Path(rows.data.source).exists():
                raise ThemeError(409, worded(LOST_ROWS, data_unit(rows.data)))
            if trial is not None and not Path(trial.data.source).exists():
                raise ThemeError(409, LOST_COPY)
            found = self.attached(problem)
            held = self.held_rows(problem, found)
            undecided = found is None or found[1].evaluation is None
            if rows is not None and held != rows:
                raise ThemeError(
                    409, worded(CHANGED_SPLIT, data_unit(rows.data))
                )
            if found is not None:
                # 見ていたときにテーマが無ければ, 空の文字列で違うものにする
                stored = self.rewrite(found[0], data.revision or "", edit)
                question_id = found[1].id
            elif data.revision is not None:
                raise ThemeError(409, CHANGED_THEME)
            else:
                theme = first_theme(problem, data, rows, trial)
                question_id = theme.questions[0].id
                edit(theme)
                stored = self.write(theme)
            # 残っても, first.json と trial.json は theme.yaml があれば使われず, 取り直
            # した行の記録は評価に書いた行と同じになる. 問題の識別子の付いたものは, 評価
            # の決まった問いでは使われない. ロックを放してから消すと, その間に行を足した
            # 記録まで消える. 取り直した行に足した記録を, 元の違う評価に書かなければ残す
            names = [FIRST_FILE] if rows is not None else []
            names += [TRIAL_FILE] if trial is not None else []
            done = [TRIAL_FILE]
            again = self.again_held(stored.id, problem)
            if data.conclusion is not None and not adds_looks(
                settled[0], again
            ):
                done.append(AGAIN_FILE)
            # 行を足したのに評価に使わなかった記録は, 問題を外したときに使う
            first = stored.path.parent / held_name(FIRST_FILE, problem)
            if (rows is not None and undecided) or not has_looks(
                first, problem
            ):
                done.append(FIRST_FILE)
            names += [held_name(name, problem) for name in done]
            for name in names:
                with contextlib.suppress(OSError):
                    (stored.path.parent / name).unlink(missing_ok=True)
        answered = Answered(stored, question_id, added[0] if added else None)

        return answered

    def answer_open(
        self, theme_id: str, question_id: str, data: QuestionAnswer
    ) -> Answered:
        """
        問題の無い問いの答えを確定し, 次の問いを足す関数

        answer と同じく, 全てを 1 回で書く. 次の問いは評価を持たない. 問題を作るとき
        に, 選んだものか, 前提をさかのぼって引き継ぐものにする

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        data: QuestionAnswer
            問い, 答え, 次の問いと, 人が見ていたテーマのバージョン. 答えを送らなけ
            れば, 問いは直さない

        Returns
        ----------
        answered: Answered
            answer と同じ

        Raises
        ----------
        ThemeError
            答えも次の問いも無い場合と, 確定した答えが無い場合は 400, 無い問いは
            404, 問題のある問いは 409. ほかは build_question, conclude,
            change と同じ場合
        """
        if data.conclusion is None and data.next_question is None:
            raise ThemeError(400, NOTHING_SENT)
        added: list[str] = []

        def edit(theme: Theme) -> None:
            question = get_question(theme, question_id)
            if question.problem is not None:
                raise ThemeError(409, TAKEN_QUESTION + OPEN_PROBLEM)
            if data.conclusion is not None:
                asked = asked_question(
                    data.question, question.evaluation, question.premises, None
                )
                before = question
                question = build_question(theme, asked, before, renewed=True)
                theme.questions[theme.questions.index(before)] = question
                conclude(theme, question, data.conclusion)
            if data.next_question is not None:
                following = add_following(
                    theme, question, data.next_question, None
                )
                added.append(following.id)

        stored = self.change(theme_id, data.revision, edit)
        answered = Answered(stored, question_id, added[0] if added else None)

        return answered

    def attach(
        self,
        theme_id: str,
        question_id: str,
        problem: str,
        before: Optional[str] = None,
        passed: Optional[Passed] = None,
        separated: Optional[Separated] = None,
        uncarried: bool = False,
        uncarried_settings: bool = False,
        inherited: Optional[Inherited] = None,
        evaluation: Optional[str] = None,
        choice: Optional[str] = None,
        known: Optional[frozenset[str]] = None,
        begun: Optional[Begun] = None,
    ) -> StoredTheme:
        """
        まだ問題の無いか, 問題の消えた問いに, 作った問題を付ける関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        problem: str
            作った問題の識別子
        before: Optional[str] = None
            問いに付いていた, 消えた問題の識別子. 付いていなければ None
        passed: Optional[Passed] = None
            作った問題に渡したデータの記録
        separated: Optional[Separated] = None
            渡すデータから, 評価に使う行を除き直した記録
        uncarried: bool = False
            前の問題で選んだモデルの定義を引き継げなかったか
        uncarried_settings: bool = False
            段階が答えずに, そのモデルの学習の設定を渡せなかったか
        inherited: Optional[Inherited] = None
            作った問題に引き継いだ, 前のモデル. 無ければ None
        evaluation: Optional[str] = None
            問題を作るときに引き継いだ評価の識別子. もう評価を持つ問いでは使わない
        choice: Optional[str] = None
            問題を作り始めたときの, 問いの evaluation_choice
        known: Optional[frozenset[str]] = None
            渡すデータを決めたときの, 評価に取り分けた行の中身の値 (held_digests の
            値). 問いに残す. データを渡していなければ None
        begun: Optional[Begun] = None
            選んだ層から始めた記録. 始めていなければ None

        Returns
        ----------
        stored: StoredTheme
            付けたテーマ

        Raises
        ----------
        ThemeError
            無い問いは 404. 別の問題が付いているか, 評価を持たないまま答えを確定し
            ているか, 作っている間に測るものを選び直したか, どれかの評価に使う行が取り
            分けられたか取り直されたか, 引き継いだ評価が消されていれば 409. ほかは
            change と同じ場合
        """

        def edit(theme: Theme) -> list[Path]:
            question = get_question(theme, question_id)
            if question.problem != before:
                raise ThemeError(409, TAKEN_QUESTION)
            check_open(question)
            if evaluation is not None and theme.evaluation(evaluation) is None:
                raise ThemeError(409, CHANGED_THEME)
            # 渡すデータと比べる相手は, 選んだものに合わせて決めてある
            if question.evaluation_choice != choice:
                raise ThemeError(409, CHANGED_THEME)
            used = theme.evaluation(question.evaluation or evaluation)
            made = used.set_aside if used else None
            taken = passed.evaluation_digest if passed else None
            # 前の行を除いたデータには, 取り直した行が入っている
            if taken and (made is None or made.evaluation_digest != taken):
                raise ThemeError(409, CHANGED_THEME)
            # ほかの評価に使う行も, 渡すデータを決めた後のものは除いていない
            if known is not None and not held_digests(theme) <= known:
                raise ThemeError(409, CHANGED_THEME)
            question.problem = problem
            question.evaluation = question.evaluation or evaluation
            if question.evaluation is not None:
                question.evaluation_choice = None
            question.passed = passed
            question.held_digests = None if known is None else sorted(known)
            question.separated = separated
            question.uncarried = uncarried
            question.uncarried_settings = uncarried_settings
            question.inherited = inherited
            question.begun = begun
            question.episodes = None
            question.started = None
            question.reused = None
            # 消えた問題に行を足した記録は, もう使うことが無い
            return [*self.problem_rows(before)] if before is not None else []

        stored = self.change_held(theme_id, None, edit)

        return stored

    def separate(
        self,
        theme_id: str,
        question_id: str,
        problem: str,
        separated: Optional[Separated],
        passed: Passed,
        seen: frozenset[str],
    ) -> StoredTheme:
        """
        問題のデータから評価に使う行を除き直したことを, 問いに記録する関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        problem: str
            除き直した問題の識別子
        separated: Optional[Separated]
            除き直した記録. この問いの評価に使う行を分けていなければ None
        passed: Passed
            除いた後のデータの記録. 問題を作ったときの記録の代わりに残す
        seen: frozenset[str]
            入っていないかを見た, 評価に使う行の中身の値. 問いの held_digests に足す

        Returns
        ----------
        stored: StoredTheme
            記録したテーマ. 確定した答えに, 新しい見直しの印は付かない

        Raises
        ----------
        ThemeError
            無い問いは 404, 別の問題か別の評価の行に替わっていれば 409, ほかは
            change と同じ場合
        """

        def edit(theme: Theme) -> None:
            question = get_question(theme, question_id)
            if question.problem != problem:
                raise ThemeError(409, CHANGED_THEME)
            used = theme.evaluation(question.evaluation)
            made = used.set_aside if used else None
            # 分けた後で評価に行を足すと, 分けた記録は使われないものになる
            if separated is not None and (
                made is None
                or made.evaluation_digest != separated.set_aside_digest
            ):
                raise ThemeError(409, CHANGED_THEME)
            question.separated = separated or question.separated
            question.passed = passed
            known = question.held_digests or ()
            question.held_digests = sorted(seen.union(known))

        stored = self.change(theme_id, None, edit)

        return stored
