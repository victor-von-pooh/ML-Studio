"""
評価に使うデータを数えるときの呼び方を, 表とフォルダで分けるモジュール

表のデータは「行」で数え, 画像や音声のフォルダは「件」で数える. 画面の文は表の言い方で
書いておき, フォルダのデータの話をするときだけ, 文に値を入れる前に言い換える. 値を入
れた後に言い換えると, 利用者が付けた名前まで変わるため
"""

import re
from collections.abc import Mapping
from functools import lru_cache
from typing import Any, Optional

from ml_studio.theme_folders import is_folder
from ml_studio.theme_records import (
    Evaluation,
    EvaluationData,
    Question,
    Theme,
    nearest_question,
)

# 数えるときの呼び方
ROWS = "行"
ITEMS = "件"

# 表の 1 つのファイルを読む読み込みの名前. 読み方の書いていないデータも表とみなす
TABLE_LOADERS = frozenset(("csv", "json", "parquet", "excel", "npy"))

# 「行」だけを替えると不自然になる言い方と, フォルダでの言い方
PHRASES = (
    ("データの行", "データ"),
    ("行を除いたデータ", "データを除いたフォルダ"),
    ("行のファイル", "フォルダ"),
)

# 文の中の, 数に付く「行」と, ほかの「行」. 「実行」「行う」のような言葉は変えない
COUNTED = re.compile(r"(?<=[\d}])( ?)行(?![いうっわ動])")
NAMED = re.compile(r"(?<![実先進並試移刊飛])行(?![いうえおきくけこっわ動])")


def loader_unit(loader: Optional[str]) -> str:
    """
    読み込みの名前から, 数えるときの呼び方を返す関数

    Parameters
    ----------
    loader: Optional[str]
        読み込みの名前. 書いていなければ None

    Returns
    ----------
    unit: str
        表なら「行」, フォルダなら「件」
    """
    unit = ROWS if loader is None or loader in TABLE_LOADERS else ITEMS

    return unit


def data_unit(data: Optional[EvaluationData]) -> str:
    """
    データを数えるときの呼び方を返す関数

    Parameters
    ----------
    data: Optional[EvaluationData]
        データ. 無ければ None

    Returns
    ----------
    unit: str
        loader_unit の値
    """
    unit = loader_unit(data.loader if data else None)

    return unit


def written_unit(data: EvaluationData) -> str:
    """
    使う人が場所だけを書いたデータも含めて, 数えるときの呼び方を返す関数

    Parameters
    ----------
    data: EvaluationData
        データ

    Returns
    ----------
    unit: str
        data_unit の値. 読み方が書いていなければ, フォルダがあれば「件」
    """
    typed = data.loader is None and is_folder(data.source)
    unit = ITEMS if typed else data_unit(data)

    return unit


def evaluation_unit(evaluation: Optional[Evaluation]) -> str:
    """
    評価に使うデータを数えるときの呼び方を返す関数

    Parameters
    ----------
    evaluation: Optional[Evaluation]
        評価. 無ければ None

    Returns
    ----------
    unit: str
        data_unit の値. 画面で場所だけを替えた評価には読み方が書いていないので, フ
        ォルダがあれば「件」
    """
    if evaluation is None or evaluation.data is None:
        return ROWS
    fixed = evaluation.method == "fixed"
    unit = (written_unit if fixed else data_unit)(evaluation.data)

    return unit


def reply_unit(reply: Mapping[str, Any]) -> str:
    """
    測る API の返事から, 評価に使ったデータの呼び方を返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    unit: str
        loader_unit の値. 「回」のように measurement の unit が指すものとは別で,
        1 つの評価のデータの数え方を返す
    """
    found: Any = reply
    for key in ("measurement", "evaluation", "data", "loader"):
        found = found.get(key) if isinstance(found, Mapping) else None
    unit = loader_unit(found if isinstance(found, str) else None)

    return unit


@lru_cache(maxsize=1024)
def worded(words: str, unit: str) -> str:
    """
    表の言い方で書いた文を, データの呼び方に合わせる関数

    Parameters
    ----------
    words: str
        値を入れる前の文
    unit: str
        数えるときの呼び方

    Returns
    ----------
    found: str
        表なら渡した文のまま. フォルダなら, 数に付く「行」を「件」に, ほかの
        「行」を「データ」に替えた文
    """
    if unit == ROWS:
        return words
    found = words
    for before, after in PHRASES:
        found = found.replace(before, after)
    found = NAMED.sub("データ", COUNTED.sub(rf"\1{unit}", found))

    return found


def passed_unit(theme: Theme, question: Question) -> str:
    """
    問題を作ったときに渡したデータの, 数えるときの呼び方を返す関数

    渡した記録には数しか残していないので, 除いた評価に使うデータの読み方から決める. 評
    価のデータを後で替えていれば, 答えの根拠に残した評価から探す

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    unit: str
        除いたデータの data_unit の値. 記録が無ければ evaluation_unit の値. 評価がまだ
        決まっていない問いでは, モデルを作って答えた一番近い前の問いの評価のもの. 層を
        測ったデータを入れて始めた問題では, そのデータのもの
    """
    digest = question.passed.evaluation_digest if question.passed else None
    begun = question.begun
    if digest is None and begun is not None and begun.placed:
        # 除いたのは, 選んだ層を測ったデータから
        return written_unit(begun.data)
    used = theme.evaluation(question.evaluation)
    nearest = nearest_question(theme, question) if used is None else None
    if nearest is not None:
        # 別のものを測ると選んだ問いには, 答えを確定するまで評価が無い. ほかの評価の行
        # を除いて渡した数は, その評価のデータの呼び方で出す
        used = theme.evaluation(nearest.evaluation)
    evaluations = [
        *theme.evaluations,
        *(
            past.basis.evaluation
            for item in theme.questions
            for past in item.conclusions
            if past.basis.evaluation is not None
        ),
    ]
    found = [
        item.data
        for item in evaluations
        if item.set_aside is not None
        and item.set_aside.evaluation_digest == digest
    ]
    unit = data_unit(found[0]) if found else evaluation_unit(used)

    return unit
