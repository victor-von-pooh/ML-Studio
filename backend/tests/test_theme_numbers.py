from collections.abc import Sequence
from pathlib import Path
from random import Random

import pytest
from test_theme_rows import read_rows, write_rows
from test_theme_traces import (
    HELD,
    MEMBERS,
    NAMES,
    NEW,
    REST,
    Rows,
    compared,
)

from ml_studio.theme_numbers import write_rest
from ml_studio.theme_records import EvaluationData
from ml_studio.theme_traces import is_sure

# 並びがばらばらの, 全て違う金額
AMOUNTS = Random(1).sample(range(1000, 9000), 130)


def renewed(rows: Rows, start: int = -1) -> Rows:
    """
    契約月数が 1 つ進んだ行を作る関数

    Parameters
    ----------
    rows: Rows
        NAMES の列の行
    start: int = -1
        0 以上なら, 会員番号をこの数からの続き番号に振り直す

    Returns
    ----------
    changed: Rows
        値の変わった行
    """
    changed = [
        [
            row[0] if start < 0 else str(start + place),
            str(int(row[1]) + 1),
            *row[2:],
        ]
        for place, row in enumerate(rows)
    ]

    return changed


def numbered(rows: Rows) -> Rows:
    """
    会員番号を, 並んだ順の番号に振り直す関数

    Parameters
    ----------
    rows: Rows
        NAMES の列の行

    Returns
    ----------
    changed: Rows
        振り直した行
    """
    changed = [[str(place), *row[1:]] for place, row in enumerate(rows)]

    return changed


def placed(rows: Rows, name: str, values: Sequence[str]) -> Rows:
    """
    1 つの列の値を, 行ごとに替える関数

    Parameters
    ----------
    rows: Rows
        NAMES の列の行
    name: str
        列の名前
    values: Sequence[str]
        行ごとの, 替えた後の値

    Returns
    ----------
    changed: Rows
        替えた後の行
    """
    place = NAMES.index(name)
    changed = [
        [*row[:place], value, *row[place + 1 :]]
        for row, value in zip(rows, values, strict=True)
    ]

    return changed


@pytest.mark.parametrize(
    "rows",
    [
        # 残りの行に新しい行を足して振り直した表と, 並べ替えて振り直した表
        numbered([*REST, *NEW]),
        numbered(Random(0).sample([*MEMBERS, *NEW], 130)),
        # 途中の 20 人が抜けて振り直した, 値も変わった表
        numbered(renewed([*MEMBERS[:30], *MEMBERS[50:], *NEW])),
        # 更新のたびに新しい番号が付く表
        [*MEMBERS, *renewed(MEMBERS, 900)],
        [*REST, *renewed(HELD, 900)],
    ],
)
def test_numbers_of_other_rows(tmp_path: Path, rows: Rows) -> None:
    """
    番号が振り直されていたり, 更新した行に別の番号が付いていたりすれば, 番号を使わず
    に, 言い切らないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    rows: Rows
        問題のデータの行

    Returns
    ----------
    None
    """
    found = compared(tmp_path, rows)
    assert found.strange and not found.numbers and not is_sure(found)


@pytest.mark.parametrize(
    ("name", "values"),
    [
        ("spent", [str(item) for item in AMOUNTS]),
        ("spent", [f"{place}.5" for place in range(130)]),
        (
            "plan",
            [
                f"{2000 + place // 12}-{place % 12 + 1}-15"
                for place in range(130)
            ],
        ),
    ],
)
def test_columns_that_are_not_numbers(
    tmp_path: Path, name: str, values: list[str]
) -> None:
    """
    たまたま全て違う値になる金額や小数や日付の列を, 番号とみなさないことを確かめる関
    数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    name: str
        値を替える列
    values: list[str]
        行ごとの値

    Returns
    ----------
    None
    """
    names = NAMES[1:]
    rows = placed([*HELD, *REST, *NEW], name, values)
    sides = (rows[: len(HELD)], rows[len(HELD) : len(MEMBERS)])
    found = compared(tmp_path, rows[len(HELD) :], names, names, sides=sides)
    assert found.strange == len(NEW) and not found.numbers
    assert not is_sure(found)


def test_numbers_only_in_the_new_data(tmp_path: Path) -> None:
    """
    前の問題のデータに番号が無くても, その行が全て残っている表に番号の列を足せば見分
    けられ, 評価の行が抜けた表では言い切らないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    known = NAMES[1:]
    found = compared(tmp_path, [*MEMBERS, *NEW], known=known)
    assert list(found.numbers) == ["member_id"] and is_sure(found)
    rows = [*MEMBERS, *renewed(MEMBERS), *NEW]
    found = compared(tmp_path, rows, known=known)
    assert found.held == len(HELD) and not is_sure(found)
    for rows in ([*REST, *NEW], [*renewed(MEMBERS), *NEW]):
        found = compared(tmp_path, rows, known=known)
        assert not found.numbers and not is_sure(found)


def test_rows_of_the_same_group(tmp_path: Path) -> None:
    """
    会員ごとに分けて取り分けたデータでは, 注文番号でなく会員の列で見分け, 評価に使う
    会員の新しい注文を学習に使えると言わないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    held, rest, new = [
        placed(
            rows,
            "plan",
            [f"{key}{place // 3}" for place in range(len(rows))],
        )
        for key, rows in (("a", HELD), ("b", REST), ("c", NEW))
    ]
    sides = (held, rest)
    found = compared(tmp_path, [*rest, *new], sides=sides)
    assert list(found.numbers) == ["plan", "member_id"] and is_sure(found)
    # 評価に使う会員の新しい注文. 前の注文に似ているものと, 似ていないもの
    others = placed(NEW, "plan", [f"a{place // 4}" for place in range(40)])
    for orders in (renewed(held, 900), others):
        found = compared(tmp_path, [*rest, *orders], sides=sides)
        assert not is_sure(found)
    # 会員の列が無くなれば, 注文番号があっても見分けられない
    names = [name for name in NAMES if name != "plan"]
    found = compared(tmp_path, [*rest, *new], names, sides=sides)
    assert not found.numbers and not is_sure(found)


@pytest.mark.parametrize("left", [0, 5])
@pytest.mark.parametrize("gone", [False, True])
def test_rows_added_later(tmp_path: Path, left: int, gone: bool) -> None:
    """
    後から評価に足した人の行を, 値が変わっていても番号で見分け, 足した行に評価に使う人
    の新しい行が入っていても, 番号の列を使えることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    left: int
        残りの行のうち, どちらの表にも入れない行の数
    gone: bool
        元の表が, 取り分けた後に書き換わっているか

    Returns
    ----------
    None
    """
    # 新しい人の行と, 評価に使う人の新しい行を足す
    later = [*NEW[:20], *renewed(HELD[:10])]
    others = NEW[20:]
    for rows, held in (
        ([*REST, *others], 0),
        ([*REST, *others, *renewed(NEW[:20])], 20),
        ([*REST, *others, *renewed(renewed(HELD[:3]))], 3),
    ):
        found = compared(tmp_path, rows, left=left, gone=gone, later=later)
        if left and gone:
            # どちらの表にも入れなかった行が分からなければ, 番号も使えない
            assert not found.numbers and not is_sure(found)
            continue
        assert list(found.numbers) == ["member_id"]
        assert (found.held, is_sure(found)) == (held, held == 0)
        ids = {str(int(row[0])) for row in [*HELD, *NEW[:20]]}
        assert ids <= found.numbers["member_id"]
    # 足した行がそのまま入っていれば, 評価の行として見つかる. どちらの表にも入れなかった
    # 行も, 分かれば評価の側に数える. 分からなければ見覚えの無い行で, 番号も使えない
    found = compared(
        tmp_path, [*REST, *NEW], left=left, gone=gone, later=later
    )
    counts = (0, 20 + left) if gone and left else (20 + left, 20)
    assert (found.inside, found.strange) == counts


def test_order_of_rows_added_later(tmp_path: Path) -> None:
    """
    小さい順に並ぶことだけで番号と分かる列を, 後から足した行の並びが違っていても, 番号
    として使えることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    names, count = NAMES[1:], len(HELD)
    values = [str(place) for place in range(130)]
    rows = placed([*HELD, *REST, *NEW], "spent", values)
    sides, new = (rows[:count], rows[count:90]), rows[90:]
    later = new[19::-1]
    for changed, held in (([], 0), (renewed(later), 20)):
        found = compared(
            tmp_path,
            [*sides[1], *new[20:], *changed],
            names,
            names,
            sides=sides,
            later=later,
        )
        assert list(found.numbers) == ["spent"]
        assert (found.held, is_sure(found)) == (held, held == 0)


def test_rest_is_written_as_it_was(tmp_path: Path) -> None:
    """
    評価の行と同じ番号の行だけを除き, ほかの行は書いてある文字のまま残すことを確かめ
    る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    path, target = tmp_path / "now.csv", tmp_path / "rest.csv"
    rows = [
        ["001", "1.50", "a, b"],
        ["002", "", "改行\nあり"],
        ["3", "0.10", ""],
        ["002", "2", "更新"],
    ]
    write_rows(path, [["id", "値", "文"], *rows])
    data = EvaluationData(source=str(path))
    written = write_rest(data, {"id": frozenset({"2"})}, target)
    assert written is not None and written.rows == 2
    assert read_rows(str(target)) == [rows[0], rows[2]]
    # 同じファイルに書くときと, 残る行が無いとき
    data = EvaluationData(source=str(target), options=written.options)
    again = write_rest(data, {"id": frozenset({"1"})}, target)
    assert again is not None and read_rows(str(target)) == [rows[2]]
    assert write_rest(data, {"id": frozenset({"3"})}, target) is None
    assert sorted(item.name for item in tmp_path.iterdir()) == [
        "now.csv",
        "rest.csv",
    ]
