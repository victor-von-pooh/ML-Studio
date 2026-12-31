from collections.abc import Sequence
from pathlib import Path
from random import Random

import pytest
from test_theme_rows import write_rows

from ml_studio.theme_records import EvaluationData, SetAside
from ml_studio.theme_reports import keep_text, own_untraced, untraced_text
from ml_studio.theme_rows import file_digest
from ml_studio.theme_traces import Compared, compare_tables, is_sure
from ml_studio.theme_units import ITEMS, ROWS

Rows = list[list[str]]

# 会員ごとの行 (3 人に 1 人を評価に使う). plan は使わない列, churned は正解
NAMES = ["member_id", "months", "spent", "plan", "churned"]


def members(numbers: range) -> Rows:
    """
    会員の行を作る関数

    Parameters
    ----------
    numbers: range
        会員番号

    Returns
    ----------
    rows: Rows
        NAMES の列の行 (会員番号のほかは乱数)
    """
    drawn = Random(numbers.start)
    rows = [
        [
            f"{index:03d}",
            str(drawn.randrange(24)),
            str(drawn.randrange(1000)),
            drawn.choice("ab"),
            drawn.choice("01"),
        ]
        for index in numbers
    ]

    return rows


MEMBERS = members(range(90))
HELD = [row for row in MEMBERS if int(row[0]) * 7 % 30 < 10]
REST = [row for row in MEMBERS if row not in HELD]
NEW = members(range(900, 940))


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


def write_table(place: Path, rows: Rows, names: Sequence[str]) -> Path:
    """
    行の並びから, 選んだ列だけの CSV を書く関数

    Parameters
    ----------
    place: Path
        書くファイル
    rows: Rows
        NAMES の列の行
    names: Sequence[str]
        書く列 (この順に並べる)

    Returns
    ----------
    place: Path
        書いたファイル
    """
    picked = [[row[NAMES.index(name)] for name in names] for row in rows]
    write_rows(place, [list(names), *picked])

    return place


def compared(
    place: Path,
    rows: Rows,
    names: Sequence[str] = NAMES,
    known: Sequence[str] = NAMES,
    left: int = 0,
    sides: tuple[Rows, Rows] = (HELD, REST),
    gone: bool = False,
    later: Sequence[list[str]] = (),
) -> Compared:
    """
    問題のデータの行を, 評価の行を取り分けた前の問題の行と比べる関数

    Parameters
    ----------
    place: Path
        表を書くフォルダ
    rows: Rows
        問題のデータの行
    names: Sequence[str] = NAMES
        問題のデータに書く列
    known: Sequence[str] = NAMES
        前の問題のデータに書く列
    left: int = 0
        残りの行のうち, どちらの表にも入れない行の数
    sides: tuple[Rows, Rows] = (HELD, REST)
        取り分けた評価の行と, 残りの行
    gone: bool = False
        元の表が, 取り分けた後に書き換わっているか
    later: Sequence[list[str]] = ()
        後から集めて, 評価の行に足した行

    Returns
    ----------
    found: Compared
        比べた結果
    """
    paths = [
        write_table(place / f"{name}.csv", table, columns)
        for name, table, columns in (
            ("now", rows, names),
            ("original", [*sides[0], *sides[1]], known),
            ("held", [*sides[0], *later], known),
            ("rest", sides[1][left:], known),
        )
    ]
    now, original, held, rest = [
        EvaluationData(source=str(path)) for path in paths
    ]
    digests = [str(file_digest(str(path))) for path in paths]
    made = SetAside(
        problem="a" * 12,
        original=original,
        original_digest="0" * 64 if gone else digests[1],
        evaluation_digest=digests[2],
        rest=rest,
        rest_digest=digests[3],
        evaluation_rows=len(sides[0]) + len(later),
        rest_rows=len(sides[1]) - left,
        excluded_rows=left,
        added_rows=len(later),
    )
    found = compare_tables(now, made, held, ("churned",))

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
        # 番号の列の無い表
        (MEMBERS, NAMES[1:]),
    ],
)
def test_rows_of_the_original_table(
    tmp_path: Path, rows: Rows, names: list[str]
) -> None:
    """
    前の問題に無い行が 1 つも無ければ, 評価の行が減っていても, 学習に使った行を見分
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
    assert found == Compared(0) and is_sure(found)


@pytest.mark.parametrize("left", [0, 5])
@pytest.mark.parametrize("kept", [REST, MEMBERS, MEMBERS[1:]])
def test_added_rows(tmp_path: Path, kept: Rows, left: int) -> None:
    """
    新しい行を足した表では, 番号の列で新しい行だと見分けられるときだけ言い切ること
    を確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    kept: Rows
        問題のデータに残っている前の問題の行
    left: int
        どちらの表にも入れない行の数

    Returns
    ----------
    None
    """
    found = compared(tmp_path, [*kept, *NEW], left=left)
    assert found.strange == len(NEW) and found.held == 0 and is_sure(found)
    assert list(found.numbers) == ["member_id"]
    ids = {str(int(row[0])) for row in HELD}
    assert ids <= found.numbers["member_id"]
    # 元の表が書き換わっていて, どちらの表にも入れなかった行が分からないとき
    found = compared(tmp_path, [*kept, *NEW], left=left, gone=True)
    assert found.strange == len(NEW) + left and is_sure(found) is (left == 0)
    # 評価の行も新しい行も全て残っていても, 番号が無ければ言い切らない
    names = NAMES[1:]
    found = compared(tmp_path, [*kept, *NEW], names, names, left)
    assert found.strange and not found.numbers and not is_sure(found)


@pytest.mark.parametrize("name", ["plan", "months"])
def test_changed_rows(tmp_path: Path, name: str) -> None:
    """
    何割かの人の値が変わった表では, 使わない列でも言い切らず, 番号があれば評価の行と
    同じ人の行の数を, 無ければ値の変わった列の名前を返すことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    name: str
        値の変わった列

    Returns
    ----------
    None
    """
    rows = put(MEMBERS, name, "c" if name == "plan" else "24", 36)
    # 残りの行の人だけが変わったのなら, 言い切れる
    held_ids = {row[0] for row in HELD}
    rest = [row for row in rows if row[0] not in held_ids]
    count = sum(row[0] in held_ids for row in rows[:36])
    for table, held, inside in ((rows, count, len(HELD)), (rest, 0, 0)):
        found = compared(tmp_path, table)
        assert found.strange == (36 if held else 36 - count)
        assert (found.held, found.inside) == (held, inside)
        assert is_sure(found) is (held == 0)
    # 元の行も残っていて, 評価の行が全て見つかる表
    found = compared(tmp_path, [*MEMBERS, *rows[:36]])
    assert (found.strange, found.held) == (36, count) and not is_sure(found)

    found = compared(tmp_path, rows, NAMES[1:], NAMES[1:])
    assert found.column == name and not is_sure(found)
    # 値の変わった列が無ければ, 学習に使った行もほかの列で見分けられる
    names = [item for item in NAMES if item != name]
    assert is_sure(compared(tmp_path, rows, names))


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
    assert found.strange and not found.numbers and not is_sure(found)
    # 正解のほかに同じ列が無ければ, 比べられない
    found = compared(tmp_path, MEMBERS, ["churned"])
    assert found == Compared(len(MEMBERS))


@pytest.mark.parametrize(
    ("unit", "place"), [(ROWS, "表"), (ITEMS, "フォルダ")]
)
def test_words_without_previous(unit: str, place: str) -> None:
    """
    評価に使う行を取り分けた問題のモデルでは, 無い「前の問題」を指さず, 取り分ける前のデー
    タに戻すことを案内することを確かめる関数

    Parameters
    ----------
    unit: str
        評価に使うデータの数え方
    place: str
        戻すデータの呼び方

    Returns
    ----------
    None
    """
    reply = {
        "measurement": {"learned_checked": False},
        "untraced": untraced_text(3, "months", unit),
        "untraced_next": keep_text(unit),
    }
    told = own_untraced(reply)
    note, advice = told["untraced"], told["untraced_next"]
    assert "前の問題" not in note + advice
    assert "評価用に取り分ける前のデータに" in note
    assert advice == (
        f"評価用に取り分ける前と同じ{place}に戻して学習し直すと、確かめられます。"
    )
    assert note.endswith(advice)
