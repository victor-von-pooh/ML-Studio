"""評価に行を足す前に, 画面に出す目安と, 頼む欄の初めの値のテスト"""

import asyncio
import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_answers import PROBLEM
from test_measures import HELD, hits_of
from test_theme_added import adding, choosing, starting
from test_theme_choices import Choosing, Sorting
from test_theme_first import Starting
from test_theme_items import (
    SURE,
    UNSURE,
    ask,
    gather,
    items_body,
    lengthen,
    walk,
    with_adder,
)
from test_theme_rows import write_rows

from ml_studio import theme_growth
from ml_studio.theme_growth import (
    column_names,
    growth_view,
    key_choices,
    measured_rows,
)
from ml_studio.theme_needed import Needed, needed_items
from ml_studio.theme_records import Evaluation, EvaluationData
from ml_studio.theme_results import Asked

__all__ = ["adding", "choosing", "starting"]


def grouped_by(user: Any, column: str) -> None:
    """
    学習と評価を, 同じ人や物が分かれないように, ある列で分けた問題にする関数

    Parameters
    ----------
    user: Any
        利用者
    column: str
        まとまりの列

    Returns
    ----------
    None
    """
    handoff = copy.deepcopy(user.settings["handoff"])
    handoff["data"]["group_column"] = column
    user.settings["handoff"] = handoff


def evaluation_of(source: Path, **options: Any) -> Evaluation:
    """
    データの場所だけを決めた評価を作る関数

    Parameters
    ----------
    source: Path
        評価のデータの場所
    **options: Any
        読み込みの設定

    Returns
    ----------
    evaluation: Evaluation
        評価
    """
    data = EvaluationData(source=str(source), options=options or None)
    evaluation = Evaluation.model_construct(data=data, added=[], dropped=[])

    return evaluation


@pytest.mark.parametrize("kind", ["usable", "choose"])
def test_growth(
    adding: Choosing, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    言い切れない答えに, 足す件数の目安と, 足した回数と, 選べる列が付き, 足して測り直す
    と, 足した回数と, 前に選んだ列に替わることを確かめる関数

    Parameters
    ----------
    adding: Choosing
        利用者
    kind: str
        問い方
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    asked_rows: list[int] = []

    async def needed(*args: Any) -> Needed:
        asked_rows.append(args[-1])
        return await needed_items(*args)

    monkeypatch.setattr(theme_growth, "needed_items", needed)
    with_adder(adding)
    folder = isinstance(adding, Sorting)
    second = walk(adding, None)
    adding.problems[second]["target"] = "churned"
    adding.meter.hits["b-2"] = hits_of(62)
    if isinstance(adding, Sorting):
        adding.meter.right["b-2"] = 62
    asked = {"kind": kind, "line": UNSURE if kind == "usable" else None}
    seen = adding.measured(second, **asked)
    growth = seen["growth"]
    assert asked_rows == [HELD]
    # 60 対 62 では, 差がとても小さい. それでも言い切れるかは, 足す件数で決まる
    needed_rows = growth["needed"]["rows"]
    assert growth["needed"]["small"] is (needed_rows is None)
    if kind == "usable":
        assert needed_rows > HELD
    assert (growth["looks"], growth["pair"]) == (0, False)
    assert growth["key_columns"] == []
    keys = [] if folder else ["member_id"]
    assert growth["columns"] == keys
    data = gather(adding)
    body = items_body(adding, second, seen, data, key_columns=keys, **asked)
    assert ask(adding, second, body)["added"] == 40
    lengthen(adding, HELD + 40)
    again = adding.measured(second, **asked)
    assert again["items"]["reason"] is None
    assert asked_rows == [HELD, HELD + 40]
    assert again["growth"]["looks"] == 1
    assert again["growth"]["key_columns"] == keys


def test_growth_columns(starting: Starting) -> None:
    """
    初めから選んでおく列は, 学習と評価を分けたまとまりの列で, 前に足したときに列を選んで
    いれば, その列になることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    with_adder(starting)
    # 問題の設定に書いた名前は, 端の空白を落としていないことがある
    grouped_by(starting, " member_id ")
    draft = {"evaluation": starting.evaluation()}
    seen = starting.first(UNSURE)
    assert seen["growth"]["key_columns"] == ["member_id"]
    assert seen["growth"]["columns"] == ["member_id", "churned"]
    # 列を選ばずに足しても, まとまりの列は選んだままになる
    for number, (keys, chosen) in enumerate(
        [([], ["member_id"]), (["churned"], ["churned"])]
    ):
        numbers = range(9000 + number * 100, 9040 + number * 100)
        body = items_body(
            starting,
            PROBLEM,
            seen,
            gather(starting, numbers),
            key_columns=keys,
            **draft,
        )
        assert ask(starting, PROBLEM, body)["added"] == 40
        count = HELD + 40 * (number + 1)
        right = [1] * (count * 7 // 10)
        for name in starting.meter.hits:
            starting.meter.hits[name] = [*right, *[0] * (count - len(right))]
        seen = starting.first(UNSURE)
        assert seen["growth"]["looks"] == number + 1
        assert seen["growth"]["key_columns"] == chosen


def test_growth_after_retrain(starting: Starting) -> None:
    """
    学習し直して, 足した行が評価から外れても, 前に選んだ列を初めから選んでおき, 結果を見
    て足した回数は残ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    with_adder(starting)
    draft = {"evaluation": starting.evaluation()}
    seen = starting.first(UNSURE)
    data = gather(starting)
    body = items_body(
        starting, PROBLEM, seen, data, key_columns=["member_id"], **draft
    )
    ask(starting, PROBLEM, body)
    lengthen(starting, HELD + 40)
    starting.first(UNSURE)
    starting.retrain(1)
    lengthen(starting, HELD)
    seen = starting.first(UNSURE)
    (left,) = seen["items"]["left"]
    assert (left["data"]["source"], left["count"]) == (data["source"], 40)
    assert left["key_columns"] == ["member_id"]
    growth = seen["growth"]
    assert (growth["looks"], growth["key_columns"]) == (1, ["member_id"])


def test_no_growth(choosing: Choosing) -> None:
    """
    言い切れた答えと, データの特徴を知る問いのように, 足せない問いには, 目安が付かないこ
    とを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    with_adder(choosing)
    second = walk(choosing, None)
    choosing.meter.hits["b-2"] = hits_of(62)
    assert choosing.measured(second, line=UNSURE)["growth"] is not None
    for asked in ({"line": SURE}, {"kind": "describe", "line": None}):
        seen = choosing.measured(second, **asked)
        assert seen["items"]["reason"] is not None
        assert seen["growth"] is None


@pytest.mark.parametrize(
    "error", [ZeroDivisionError, KeyError, TypeError, ValueError]
)
def test_growth_without_estimate(
    choosing: Choosing,
    error: type[Exception],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    件数を見積もれなくても, 測った結果と, 足す欄の値は返ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    error: type[Exception]
        見積もるときに起きる例外
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    with_adder(choosing)
    second = walk(choosing, None)
    choosing.meter.hits["b-2"] = hits_of(62)

    async def broken(*args: Any) -> Needed:
        raise error("form")

    monkeypatch.setattr(theme_growth, "needed_items", broken)
    seen = choosing.measured(second, line=UNSURE)
    assert seen["report"]["lead"]
    assert seen["growth"]["needed"] == {"rows": None, "small": False}
    assert "member_id" in seen["growth"]["columns"]


def test_growth_view(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    画像と領域の組かが分かることと, 今の評価か, 測った返事が無ければ, 何も返さないことを
    確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """

    async def needed(*args: Any) -> Needed:
        return Needed(120)

    monkeypatch.setattr(theme_growth, "needed_items", needed)
    monkeypatch.setattr(theme_growth, "used_evaluation", lambda one: one)
    monkeypatch.setattr(theme_growth, "measured_rows", lambda *args: 20)
    for name in ("images", "masks"):
        (tmp_path / name).mkdir()
    evaluation = evaluation_of(
        tmp_path / "images", masks=str(tmp_path / "masks")
    )
    measured = SimpleNamespace(reply={})

    def view(attached: Any, measured: Any) -> Any:
        looked: Any = SimpleNamespace(
            attached=attached, standing=SimpleNamespace(measured=measured)
        )
        candidates: Any = None
        asked = Asked("usable", 0.8, None)

        return asyncio.run(growth_view(candidates, looked, asked, {}))

    assert view((evaluation,), measured) == {
        "needed": {"rows": 120, "small": False},
        "looks": 0,
        "columns": [],
        "key_columns": [],
        "pair": True,
    }
    assert view(None, measured) is None
    assert view((None,), measured) is None
    assert view((evaluation,), None) is None
    assert view((evaluation,), SimpleNamespace(reply=None)) is None


def test_measured_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    測れなかった行は, 目安の元にする行の数に入れず, 1 行も測れないか, 行の数が分からなく
    ても, 1 より小さくしないことを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    looked: Any = SimpleNamespace(attached=None)
    reply = {
        "measurement": {"left_out": {"unlabeled": 3}},
        "widened": {"left_out": {"unlabeled": 1, "unmatched": 2}},
    }
    for total, rows in ((20, 14), (6, 1), (None, 1)):
        monkeypatch.setattr(
            theme_growth,
            "evaluation_rows",
            lambda attached, total=total: total,
        )
        assert measured_rows(reply, looked) == rows


def test_column_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    表なら表の列を, フォルダなら直下の表の列だけを, いつも同じ順に読み, 読めない表があれ
    ば空になることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数を差し替える道具

    Returns
    ----------
    None
    """
    table = tmp_path / "rows.csv"
    write_rows(table, [["id", "年齢", "y"], ["1", "20", "0"]])
    monkeypatch.setenv("HOME", str(tmp_path))
    for source in (str(table), "~/rows.csv"):
        names = column_names(EvaluationData(source=source))
        assert names == ["id", "年齢", "y"]
    folder = tmp_path / "images"
    (folder / "cats").mkdir(parents=True)
    # 表でないファイルと, 表のような名前のフォルダは読まない
    (folder / "cover.png").write_bytes(b"image")
    (folder / "old.csv").mkdir()
    data = EvaluationData(source=str(folder))
    assert column_names(data) == []
    write_rows(folder / "metadata.csv", [["file_name", "camera"], ["a", "1"]])
    # 直下でない表は, 正解や説明の表ではない
    write_rows(folder / "cats" / "notes.csv", [["memo"], ["a"]])
    for source in (str(folder), "~/images"):
        names = column_names(EvaluationData(source=source))
        assert names == ["file_name", "camera"]
    for name in "dbfaec":
        write_rows(folder / f"{name}.csv", [["file_name", name], ["a", "1"]])
    assert column_names(data) == ["file_name", *"abcdef", "camera"]
    (folder / "z.xlsx").write_bytes(b"not a workbook")
    assert column_names(data) == []
    for name in ("gone.csv", "broken.xlsx"):
        place = tmp_path / name
        if name.startswith("broken"):
            place.write_bytes(b"not a workbook")
        assert column_names(EvaluationData(source=str(place))) == []


def test_key_choices(tmp_path: Path) -> None:
    """
    正解の列は選べず, 評価に無いまとまりの列は初めから選ばず, 画像と領域の組では列を選べ
    ないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    table = tmp_path / "rows.csv"
    write_rows(table, [["id", " site ", "y", "z"], ["1", "a", "0", "1"]])
    evaluation = evaluation_of(table)
    for data, columns, keys in (
        ({"target": "y"}, ["id", " site ", "z"], []),
        ({"targets": ["y", "z"]}, ["id", " site "], []),
        ({"target": "y", "group_column": "id"}, ["id", " site ", "z"], ["id"]),
        ({"group_column": "site"}, ["id", " site ", "y", "z"], [" site "]),
        ({"group_column": "gone"}, ["id", " site ", "y", "z"], []),
    ):
        found = key_choices(evaluation, {"data": data})
        assert found == {"columns": columns, "key_columns": keys}
    nothing = Evaluation.model_construct(data=None, added=[], dropped=[])
    assert key_choices(nothing, {}) == {"columns": [], "key_columns": []}
    folder = tmp_path / "cells"
    for name in ("images", "masks"):
        (folder / name).mkdir(parents=True)
        (folder / name / "1.png").write_text(name, encoding="utf-8")
    write_rows(folder / "images" / "metadata.csv", [["file_name"], ["1.png"]])
    pair = evaluation_of(folder / "images", masks=str(folder / "masks"))
    assert key_choices(pair, {"data": {"group_column": "file_name"}}) == {
        "columns": [],
        "key_columns": [],
    }
