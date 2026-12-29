"""
段階のアプリの外で測って, 人が書いた数 (数の表) の決まりのモジュール

ML-Studio が測っていない数なので, 元のデータも計算も確かめられない. 答えを読む人が
測った結果と取り違えないように, 確かめていないことを答えの限界に必ず残す

断る決まりは, 記録を読むときには確かめない. 後から決まりを足しても, 前に保存した
テーマを読めるようにするため
"""

from collections.abc import Sequence
from typing import Optional

from ml_quest import QUESTION_KIND_NAMES

from ml_studio.theme_records import (
    EVIDENCE_NAMES,
    NUMBER_LIMITS,
    Evidence,
    NumberRow,
    Numbers,
)

# 1 つの数の表に書ける行の数. 層や条件の数には足り, 事例ごとの数を全て貼った表は断る
MAX_NUMBER_ROWS = 200


def number_tables(evidence: Sequence[Evidence]) -> list[Numbers]:
    """
    根拠の中の数の表を集める関数

    Parameters
    ----------
    evidence: Sequence[Evidence]
        答えの根拠

    Returns
    ----------
    tables: list[Numbers]
        数の表
    """
    tables = [item.numbers for item in evidence if item.numbers is not None]

    return tables


def refused_range(row: NumberRow) -> Optional[str]:
    """
    数の表の 1 行の幅を, 断る理由を返す関数

    Parameters
    ----------
    row: NumberRow
        数の表の行

    Returns
    ----------
    reason: Optional[str]
        直し方の文. 幅を書いていないか, おかしくなければ None
    """
    if (row.low is None) != (row.high is None):
        return "幅の下と上は、両方とも入れるか、両方とも空にしてください。"
    if row.low is None or row.high is None:
        return None
    if not row.low <= row.value <= row.high:
        return "値が、幅の下と上の間に入っていません。"

    return None


def refused_table(table: Numbers) -> Optional[str]:
    """
    送られた数の表を, 断る理由を返す関数

    Parameters
    ----------
    table: Numbers
        数の表

    Returns
    ----------
    reason: Optional[str]
        初めのおかしい所の文. 行が多すぎず, 行の名前が重ならず, どの行の幅もおかしく
        なければ None
    """
    count = len(table.rows)
    if count > MAX_NUMBER_ROWS:
        return (
            f"数の表は {MAX_NUMBER_ROWS} 行までにしてください"
            f" (今は {count} 行)。"
        )
    seen: dict[str, int] = {}
    for number, row in enumerate(table.rows, start=1):
        if row.name in seen:
            return (
                f"数の表の {seen[row.name]} 行目と {number} 行目の名前が同じ"
                "です。別の名前にしてください。"
            )
        seen[row.name] = number
        reason = refused_range(row)
        if reason is not None:
            return f"数の表の {number} 行目を直してください。{reason}"

    return None


def refused_numbers(kind: str, evidence: Sequence[Evidence]) -> Optional[str]:
    """
    送られた答えの数の表を, 断る理由を返す関数

    Parameters
    ----------
    kind: str
        問い方
    evidence: Sequence[Evidence]
        送られた根拠

    Returns
    ----------
    reason: Optional[str]
        「どうなっているか」のほかの問いに数の表があることか, refused_table の値.
        断らなければ None
    """
    tables = number_tables(evidence)
    # 使ってよいか, どれにするかは, 同じ行で測って決める. 確かめていない数で言い切
    # れるようにすると, 測らずに答えられてしまう
    if tables and kind != "describe":
        return (
            f"「{EVIDENCE_NAMES['numbers']}」は、"
            f"「{QUESTION_KIND_NAMES['describe']}」の問いにだけ入れられます。"
        )
    reason = next(filter(None, map(refused_table, tables)), None)

    return reason


def number_limits(evidence: Sequence[Evidence]) -> list[str]:
    """
    数の表のある答えの限界に, 必ず残す文を返す関数

    Parameters
    ----------
    evidence: Sequence[Evidence]
        答えの根拠

    Returns
    ----------
    limits: list[str]
        ML-Studio が確かめていないことと, 幅か件数を書いていない行があればそのこと.
        数の表が無ければ空
    """
    rows = [row for table in number_tables(evidence) for row in table.rows]
    found = {
        "origin": bool(rows),
        "range": any(row.low is None or row.high is None for row in rows),
        "count": any(row.count is None for row in rows),
    }
    limits = [NUMBER_LIMITS[key] for key, needed in found.items() if needed]

    return limits


def settled_limits(
    evidence: Sequence[Evidence], written: Sequence[str]
) -> list[str]:
    """
    確定する答えの限界に, 数の表について必ず残す文を入れる関数

    前の答えを直して送ると, 外した数の表の文や, 件数を足す前の文が残っているので,
    当てはまらない文は外す

    Parameters
    ----------
    evidence: Sequence[Evidence]
        答えの根拠
    written: Sequence[str]
        送られた限界

    Returns
    ----------
    limits: list[str]
        足りない文を頭に足し, 当てはまらない文を外した限界
    """
    needed = number_limits(evidence)
    unfit = set(NUMBER_LIMITS.values()) - set(needed)
    limits = [limit for limit in written if limit not in unfit]
    limits = [*(limit for limit in needed if limit not in limits), *limits]

    return limits
