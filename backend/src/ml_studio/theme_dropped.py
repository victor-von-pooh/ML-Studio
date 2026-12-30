"""
評価から外れた, 後から足した行のうち, まだどこにも入っていないものを数えるモジュール

足した行が外れたことは, 知らせずに答えが変わらないように, 答えの限界にも残す. 使う人は
同じファイルを足し直すとは限らず, 新しい行を継ぎ足したファイルを足したり, 問題のデータに
入れて学習し直したりする. ファイルの中身の値で見分けると, もう入っている行まで「入ってい
ない」と伝え続けるので, 行を 1 つずつ見比べる

表を読むのには時間がかかる. 評価の行が替わるときにだけ数えて, 記録に残す
"""

import logging
from collections.abc import Collection, Sequence
from typing import Optional

import numpy as np

from ml_studio.theme_folders import is_folder
from ml_studio.theme_numbers import (
    Read,
    joint_table,
    later_rows,
    match_rows,
    read_data,
)
from ml_studio.theme_pairs import data_items
from ml_studio.theme_records import Added, Dropped, EvaluationData, SetAside
from ml_studio.theme_rows import data_digest

LOGGER = logging.getLogger(__name__)


def is_same_data(data: EvaluationData, digest: str) -> bool:
    """
    データが, 記録したときのまま残っているかを返す関数

    Parameters
    ----------
    data: EvaluationData
        データ
    digest: str
        記録したときの data_digest の値

    Returns
    ----------
    same: bool
        消えたか変わっていれば False
    """
    same = data_digest(data.source, data.options) == digest

    return same


def problem_side(made: SetAside) -> EvaluationData:
    """
    評価の行を取り分けた問題のデータを返す関数

    Parameters
    ----------
    made: SetAside
        評価の行を取り分けた記録

    Returns
    ----------
    data: EvaluationData
        取り分ける前のデータ. もう替わっていれば, 取り分けた残りの行
    """
    kept = is_same_data(made.original, made.original_digest)
    data = made.original if kept else made.rest

    return data


def left_items(added: Added, known: Sequence[set[str]]) -> set[str]:
    """
    後から足した件のうち, どのフォルダにも無いものを集める関数

    Parameters
    ----------
    added: Added
        フォルダに件を足した記録
    known: Sequence[set[str]]
        フォルダごとの, 件のファイルの中身の値

    Returns
    ----------
    left: set[str]
        件のファイルの中身の値

    Raises
    ----------
    OSError
        読めないファイルがある場合
    """
    before = data_items(added.evaluation_data)
    left = (data_items(added.data) - before).difference(*known)

    return left


def left_table(added: Added, known: Sequence[Read]) -> tuple[Read, int]:
    """
    後から足した行と, そのうちどの表にも無いものの数を返す関数

    同じ行がいくつあっても, 1 つ入っていれば足し直せないので, 入っているとみなす

    Parameters
    ----------
    added: Added
        表に行を足した記録
    known: Sequence[Read]
        見比べる表

    Returns
    ----------
    found: tuple[Read, int]
        足した行 (表の終わりに並んでいる) と, 数

    Raises
    ----------
    ValueError
        表として読めない場合
    """
    grown = read_data(added.data, ())
    rows = later_rows(grown, len(grown.rows.frame) - added.added_rows)
    left = np.ones(added.added_rows, dtype=bool)
    for table in known:
        joint = joint_table(rows, table)
        left &= ~match_rows(joint, added.added_rows)[1]

    return rows, int(left.sum())


def cleared_records(dropped: Sequence[Dropped], digest: str) -> list[Dropped]:
    """
    足し直そうとしたデータの外れた記録を, 入っていない行が無いものにする関数

    同じ行かどうかの決め方は, 行を足す推論の段階と count_missing で少し違う. 推論の段階が
    「もう全てある」と返した行を, 入っていないと伝え続けないようにするためのもの

    Parameters
    ----------
    dropped: Sequence[Dropped]
        外れた記録
    digest: str
        足し直そうとしたデータの中身の値

    Returns
    ----------
    cleared: list[Dropped]
        そのデータを足した記録だけ, missing を 0 にしたもの. 行の話をしない記録 (missing
        が None) はそのまま
    """
    cleared = [
        item.model_copy(update={"missing": 0})
        if item.missing and item.added.source_digest == digest
        else item
        for item in dropped
    ]

    return cleared


def count_missing(
    dropped: Sequence[Dropped],
    data: EvaluationData,
    made: SetAside,
    sources: Collection[str] = (),
) -> list[Dropped]:
    """
    外れた記録ごとに, 今の評価にも問題のデータにも無い行を数え直す関数

    問題のデータにある行は, 評価に足し直せず, 足し直す必要も無いので数えない. 同じ行を 2
    回足して 2 回とも外れていれば, 新しいほうの記録で 1 度だけ数える

    Parameters
    ----------
    dropped: Sequence[Dropped]
        外れた記録 (足した順)
    data: EvaluationData
        今の評価の行
    made: SetAside
        その行を取り分けた記録
    sources: Collection[str] = ()
        今の評価に足してあるデータの中身の値

    Returns
    ----------
    counted: list[Dropped]
        数を替えた記録. 足した後の表が残っていなくて数えられなければ, 同じデータを足し直
        してあれば 0, ほかは前の数のまま
    """
    if all(item.missing is None for item in dropped):
        return list(dropped)
    folder = is_folder(data.source)
    tables: list[Read] = []
    items: list[set[str]] = []
    try:
        for side in (data, problem_side(made)):
            if folder:
                items.append(data_items(side))
            else:
                tables.append(read_data(side, ()))
    except Exception as error:
        # (壊れた Excel など, 読む道具ごとに違う例外が出る)
        LOGGER.warning("外れた行を数えられません: %s", error)
        return list(dropped)

    def count(added: Added) -> Optional[int]:
        if not is_same_data(added.data, added.digest):
            return 0 if added.source_digest in sources else None
        try:
            if folder:
                left = left_items(added, items)
                items.append(left)
                return len(left)
            rows, number = left_table(added, tables)
        except Exception as error:
            # (表に足した後で, 今の評価がフォルダになったときなども, ここに来る)
            LOGGER.warning("外れた行を数えられません: %s", error)
            return None
        tables.append(rows)
        return number

    counted = []
    for item in reversed(dropped):
        number = None if item.missing is None else count(item.added)
        kept = item.missing if number is None else number
        counted.append(item.model_copy(update={"missing": kept}))

    return counted[::-1]
