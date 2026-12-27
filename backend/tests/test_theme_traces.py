from collections.abc import Sequence
from pathlib import Path
from typing import Optional

import pytest
from test_theme_rows import write_rows

from ml_studio.theme_records import EvaluationData
from ml_studio.theme_traces import Compared, compare_tables, is_sure

Rows = list[list[str]]

# 会員ごとの行 (3 人に 1 人を評価に使う). plan は使わない列, churned は正解
NAMES = ["member_id", "months", "plan", "churned"]
MEMBERS = [
    [f"{index:03d}", str(index % 24), "ab"[index % 2], str(index % 5 // 4)]
    for index in range(90)
]
HELD = MEMBERS[::3]
REST = [row for row in MEMBERS if int(row[0]) % 3]
NEW = [[str(index), "0", "a", "0"] for index in range(900, 940)]


def put(rows: Rows, name: str, value: str, count: int) -> Rows:
    """
    初めの何行かの, 1 つの列の値を替える関数

    Parameters
    ----------
    rows: Rows
        NAMES の列の行
    name: str
        列の名前
    value: str
        替えた後の値
    count: int
        替える行の数

    Returns
    ----------
    changed: Rows
        替えた後の行
    """
    place = NAMES.index(name)
    changed = [
        [*row[:place], value, *row[place + 1 :]] if index < count else row
        for index, row in enumerate(rows)
    ]

    return changed


def compared(
    place: Path,
    rows: Rows,
    names: Sequence[str] = NAMES,
    original: bool = True,
    lost: Optional[int] = None,
) -> Compared:
    """
    問題のデータの行を, MEMBERS から HELD を取り分けたときの行と比べる関数

    Parameters
    ----------
    place: Path
        表を書くフォルダ
    rows: Rows
        NAMES の列の行
    names: Sequence[str] = NAMES
        問題のデータに書く列 (この順に並べる)
    original: bool = True
        元の表が残っているか
    lost: Optional[int] = None
        compare_tables に渡す値

    Returns
    ----------
    found: Compared
        比べた結果
    """
    picked = [[row[NAMES.index(name)] for name in names] for row in rows]
    tables = {}
    for name, table in (
        ("now", [list(names), *picked]),
        ("original", [NAMES, *MEMBERS]),
        ("held", [NAMES, *HELD]),
    ):
        write_rows(place / f"{name}.csv", table)
        tables[name] = EvaluationData(source=str(place / f"{name}.csv"))
    found = compare_tables(
        tables["now"],
        tables["original"] if original else None,
        tables["held"],
        ("churned",),
        lost,
    )

    return found


@pytest.mark.parametrize(
    ("rows", "names"),
    [
        # 元の表のままと, 並べ替えた表と, 行を除いた表と, 渡した残りの行
        (MEMBERS, NAMES),
        (MEMBERS[::-1], NAMES),
        (MEMBERS[7:], NAMES),
        (REST, NAMES),
        # 列の順を替えた表と, 使わない列を消した表と, 正解だけを直した表
        (MEMBERS, NAMES[::-1]),
        (MEMBERS, ["member_id", "months", "churned"]),
        (put(MEMBERS, "churned", "2", 60), NAMES),
    ],
)
def test_rows_of_the_original_table(
    tmp_path: Path, rows: Rows, names: list[str]
) -> None:
    """
    元の表に無い行が 1 つも無ければ, 評価の行が減っていても, 学習に使った行を見分
    けられると言い切ることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    rows: Rows
        問題のデータの行
    names: list[str]
        問題のデータの列

    Returns
    ----------
    None
    """
    found = compared(tmp_path, rows, names)
    assert found.strange == 0 and is_sure(found)


@pytest.mark.parametrize("original", [True, False])
def test_added_rows(tmp_path: Path, original: bool) -> None:
    """
    新しい行を足した表では, 評価の行が全て残っているときだけ言い切ることを確かめ
    る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    original: bool
        元の表が残っているか

    Returns
    ----------
    None
    """
    strange = len(NEW) if original else None
    found = compared(tmp_path, [*MEMBERS, *NEW], original=original)
    assert found == Compared(strange, 0, None) and is_sure(found)
    # 評価の行を除いてから足した表
    found = compared(tmp_path, [*REST, *NEW], original=original)
    assert found == Compared(strange, len(HELD), None) and not is_sure(found)
    # 評価の行が 1 つだけ無い表
    found = compared(tmp_path, [*MEMBERS[1:], *NEW], original=original)
    assert found == Compared(strange, 1, None) and not is_sure(found)


@pytest.mark.parametrize("original", [True, False])
@pytest.mark.parametrize("dropped", ["plan", "months", None])
@pytest.mark.parametrize("name", ["plan", "months"])
def test_changed_rows(
    tmp_path: Path, name: str, dropped: Optional[str], original: bool
) -> None:
    """
    何割かの人の値が変わった表では, 使わない列でも, ほかの列を消していても言い切
    らず, 値の変わった列の名前を返すことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    name: str
        値の変わった列
    dropped: Optional[str]
        消した列
    original: bool
        元の表が残っているか

    Returns
    ----------
    None
    """
    names = [item for item in NAMES if item != dropped]
    rows = put(MEMBERS, name, "99", 36)
    found = compared(tmp_path, rows, names, original)
    if dropped == name:
        # 値の変わった列が無ければ, 学習に使った行もほかの列で見分けられる
        assert is_sure(found)
        return
    assert not is_sure(found)
    expected = (36, 12, name) if original else (None, 12, None)
    assert found == Compared(*expected)


def test_changed_rows_after_taking_out(tmp_path: Path) -> None:
    """
    評価の行を除いたデータでは, 除くときに見つからなかった行の数で決めることを確
    かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    # 値の変わった 12 人の評価の行は, 除かれずに残っている
    held = {row[0] for row in HELD[12:]}
    rows = [
        row for row in put(MEMBERS, "months", "99", 36) if row[0] not in held
    ]
    found = compared(tmp_path, rows, lost=12)
    assert found == Compared(36, 12, "months") and not is_sure(found)
    found = compared(tmp_path, [*REST, *NEW], lost=0)
    assert found == Compared(len(NEW), 0, None) and is_sure(found)


def test_rows_without_numbers(tmp_path: Path) -> None:
    """
    番号の無い表で, 全員の値が 1 つ進んでほかの人の行と同じになっても, 同じ中身の
    行の数まで比べて言い切らないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    names = ["months", "plan", "churned"]
    rows = [[row[0], str(int(row[1]) + 1), *row[2:]] for row in MEMBERS]
    found = compared(tmp_path, rows, names)
    assert found.strange and found.lost and not is_sure(found)
    # 正解のほかに同じ列が無ければ, 比べられない
    found = compared(tmp_path, MEMBERS, ["churned"])
    assert found == Compared(len(MEMBERS), len(HELD), None)
