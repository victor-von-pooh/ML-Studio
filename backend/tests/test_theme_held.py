"""ほかの評価に使う行も, 後の問題の学習に入らないことのテスト"""

import copy
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
from fastapi import HTTPException
from test_answers import NEXT, PROBLEM, brief
from test_measures import ACCURACY
from test_theme_choices import Choosing, Sorting, held_table, offered
from test_theme_columns import NO_COLUMN, Widening
from test_theme_folders import write_images
from test_theme_open import Opening
from test_theme_rows import read_table, write_rows
from test_themes import premise

from ml_studio import theme_held, theme_separate
from ml_studio.theme_columns import WRITING_PREFIX
from ml_studio.theme_folders import folder_contents
from ml_studio.theme_held import (
    FEW_LEFT,
    KEPT_HELD,
    LEFT_IN,
    LOST_HELD,
    UNKNOWN_HELD,
    UNREAD_HELD,
    UNSURE_HELD,
    Undropped,
    clear_held,
    drop_rows,
    left_text,
    unsaid,
)
from ml_studio.theme_measures import HELD_ITEMS
from ml_studio.theme_records import EvaluationData
from ml_studio.theme_reports import unsure_text
from ml_studio.theme_rows import LOST_REST, data_digest
from ml_studio.theme_separate import (
    NOT_SEPARATED,
    NOTHING_HELD,
    TABLED_FOLDER,
)
from ml_studio.theme_separate import UNREAD_HELD as UNREAD_DATA
from ml_studio.theme_store import CHANGED_THEME
from ml_studio.theme_units import ITEMS, ROWS, data_unit, worded

# 学習し直したモデルの推論パッケージ
AGAIN = "b-9"


class Refilling(Choosing):
    """測るものを選びながら, 問題のデータを入れ直す人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        # 列を足した表は, 列を足す人の代わりの段階に分けてもらう
        self.widening = Widening(directory.parent / "columns" / "themes")
        self.widen = self.widening.add_columns

    def held(self, problem: str) -> dict[str, Any]:
        """
        問題のデータに入っている, 評価に使う行を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        view: dict[str, Any]
            応答の JSON
        """
        path = f"/problems/{problem}/evaluation-rows"

        return dict(self.call("GET", path))

    def take(self, problem: str, status: int = 200) -> dict[str, Any]:
        """
        問題のデータから, 評価に使う行を除く関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        view: dict[str, Any]
            応答の JSON
        """
        path = f"/problems/{problem}/evaluation-rows"

        return dict(self.call("POST", path, None, status))

    def refill(
        self,
        problem: str,
        change: Callable[[int, list[str]], list[str]] = lambda _, row: row,
        header: Optional[list[str]] = None,
    ) -> None:
        """
        問題のデータを, 1 つ目の問題の全ての行に入れ直す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        change: Callable[[int, list[str]], list[str]] = lambda _, row: row
            行の番号と行から, 入れる行を作る処理
        header: Optional[list[str]] = None
            列の名前. None なら 1 つ目の問題のもの

        Returns
        ----------
        None
        """
        names, *rows = read_table(self.problems[PROBLEM]["data"]["source"])
        path = Path(self.problems[problem]["data"]["source"])
        changed = [change(index, row) for index, row in enumerate(rows)]
        write_rows(path, [header or names, *changed])

    def left_in(self, problem: str) -> list[int]:
        """
        問題のデータに残っている, 評価に使う行を数える関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        counts: list[int]
            行を取り分けた評価の順の, 行の数. 足した列は見ない
        """
        (theme,) = self.themes()
        kept = [
            self.taken(index)
            for index, item in enumerate(theme["evaluations"])
            if item["set_aside"]
        ]
        width = len(read_table(self.problems[PROBLEM]["data"]["source"])[0])
        rows = {row[:width] for row in self.learned(problem)}

        return [len(rows & held) for held in kept]

    def learn_anew(self, problem: str) -> None:
        """
        問題のモデルを別の分け方で学習し直し, 測って答えを確定し直す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        None
        """
        self.turns[AGAIN] = 3
        self.meter.hits[AGAIN] = self.meter.hits["b-1"]
        self.solved = problem
        made = {"id": "again", "created_at": "2999-01-01T00:00:00Z"}
        self.results = [brief("good", **made)]
        self.bundles["again"] = AGAIN
        self.go(problem, None, answer="学習し直した答え", next_question=None)

    def cross_branches(self) -> str:
        """
        1 つの問いから 2 つの別のものを測る問いに分かれた後, 2 つ目の枝から, 1 つ目の枝の
        評価を選んで進む関数

        Parameters
        ----------
        None

        Returns
        ----------
        problem: str
            比べる相手の無い, 4 つ目の問題の識別子
        """
        second = self.walk("new")
        branch = self.branch()
        self.show(2)
        self.go(second, None, next_question=None)
        self.show(3)

        return self.ready(self.go(branch, 1, "もう片方の評価"))

    def renumber(self, numbered: bool) -> list[list[str]]:
        """
        1 つ目の問題のデータを, 小数の列のある表に替える関数

        Parameters
        ----------
        numbered: bool
            会員番号の列を残すか. 残さなければ, 値の変わった行を見分けられない

        Returns
        ----------
        table: list[list[str]]
            列の名前を除いた行
        """
        source = self.problems[PROBLEM]["data"]["source"]
        _, *rows = read_table(source)
        names = ["member_id" if numbered else "score", "calls", "churned"]
        table = [
            [
                row[0] if numbered else f"{index * 0.37 + 1:.3f}",
                f"{index * 0.137 + 1:.3f}",
                row[1],
            ]
            for index, row in enumerate(rows)
        ]
        write_rows(Path(source), [names, *table])

        return table

    def edit_question(self, number: int, **extra: Any) -> None:
        """
        テーマの画面で, 問いを直す関数

        Parameters
        ----------
        number: int
            問いの番号 (0 から)
        extra: Any
            替える項目

        Returns
        ----------
        None
        """
        (theme,) = self.themes()
        question = theme["questions"][number]
        keys = ("text", "kind", "evaluation", "line", "margin", "premises")
        body = {key: question[key] for key in keys}
        linked = question["problem"] and question["problem"]["id"]
        self.call(
            "PUT",
            f"/themes/{theme['id']}/questions/{question['id']}",
            {
                **body,
                "problem": linked,
                "revision": theme["revision"],
                **extra,
            },
        )

    def branch(self) -> str:
        """
        1 つ目の問いの答えから, 別のものを測る問いをもう 1 つ足す関数

        Parameters
        ----------
        None

        Returns
        ----------
        problem: str
            足した問いの問題の識別子
        """
        self.show(1)
        self.turns["b-3"] = 1
        asked = {"text": "枝分かれ", "kind": "usable", **self.chosen("new")}
        problem = self.ready(self.answer(conclusion=None, next_question=asked))
        self.show(3)

        return problem

    def remake(self, number: int) -> str:
        """
        問いの問題を消して, 作り直す関数

        Parameters
        ----------
        number: int
            問いの番号 (0 から)

        Returns
        ----------
        problem: str
            作り直した問題の識別子
        """
        self.delete(self.asked_problems[number])
        (theme,) = self.themes()
        made = self.make(theme, theme["questions"][number]["id"], 201)
        problem = str(made["questions"][number]["problem"]["id"])
        self.asked_problems[number] = problem

        return problem

    def separate_question(self, table: Optional[list[list[str]]]) -> str:
        """
        前提の無い問いを足して, 使う人が用意したデータの問題を付ける関数

        Parameters
        ----------
        table: Optional[list[list[str]]]
            列の名前と行. None なら, 読めないデータにする

        Returns
        ----------
        problem: str
            付けた問題の識別子
        """
        (theme,) = self.themes()
        asked = {"text": "別の話", "kind": "describe", "premises": []}
        self.call("POST", f"/themes/{theme['id']}/questions", asked, 201)
        source = self.directory.parent / "other.csv"
        if table is not None:
            write_rows(source, table)
        problem, made = "f" * 12, copy.deepcopy(self.problems[PROBLEM])
        made.update(name="別の問題", theme=None)
        made["data"]["source"] = str(source)
        self.problems[problem] = made
        self.edit_question(-1, problem=problem)

        return problem


@pytest.fixture
def refilling(tmp_path: Path) -> Iterator[Refilling]:
    """
    一時ディレクトリを保存場所にした, 問題のデータを入れ直す人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    refilling: Refilling
        利用者
    """
    refilling = Refilling(tmp_path / "studio" / "themes")
    with refilling.client:
        yield refilling


def test_refilled_with_column(refilling: Refilling) -> None:
    """
    前の評価に戻った問いで, 列を足して全ての行を入れ直すと, テーマの全ての評価に使う行
    の数を知らせ, 「除く」と全て除いて, 除いた数の記録も直すことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    before = refilling.question(third)["passed"]
    counts = ("evaluation_rows", "rest_rows", "dropped_rows", "left")
    assert [before[key] for key in counts] == [100, 225, 75, None]
    found = refilling.held(third)
    assert (found["rows"], found["replaced"]) == (0, False)

    names = read_table(refilling.problems[PROBLEM]["data"]["source"])[0]
    refilling.refill(
        third, lambda index, row: [*row, str(index % 7)], [*names, "calls"]
    )
    assert refilling.left_in(third) == [100, 75]
    found = refilling.held(third)
    assert (found["rows"], found["total"], found["others"]) == (175, 175, 0)
    assert (found["rest_rows"], found["columns"]) == (225, ["calls"])
    assert (found["replaced"], found["unsure"]) == (True, None)

    taken = refilling.take(third)
    assert (taken["rows"], taken["rest_rows"]) == (175, 225)
    assert refilling.left_in(third) == [0, 0]
    assert len(refilling.learned(third)) == 225
    after = refilling.question(third)
    assert [after["passed"][key] for key in counts] == [100, 225, 75, None]
    assert after["separated"]["rest_rows"] == 225
    found = refilling.held(third)
    assert (found["rows"], found["replaced"]) == (0, False)

    # 後の問いは, 除いた後のデータから始められる
    assert refilling.rival(third) == "b-1"
    fourth = refilling.ready(refilling.go(third, 1, "2 つ目の評価に戻る"))
    assert refilling.left_in(fourth) == [0, 0]
    assert refilling.rival(fourth) == "b-2"


def test_refilled_undecided(refilling: Refilling) -> None:
    """
    何で測るかがまだ決まっていない問いでも, 入れ直したデータに前の評価に使う行があれば
    知らせて, 除けることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk("new")
    whole, held = refilling.learned(PROBLEM), refilling.taken(0)
    assert refilling.question(second)["evaluation"] is None
    found = refilling.held(second)
    assert (found["rows"], found["replaced"]) == (0, False)

    refilling.refill(second)
    found = refilling.held(second)
    assert (found["rows"], found["total"]) == (100, 100)
    assert (found["rest_rows"], found["replaced"]) == (300, True)
    refilling.take(second)
    assert refilling.learned(second) == whole - held
    passed = refilling.question(second)["passed"]
    assert (passed["dropped_rows"], passed["left"]) == (100, None)
    assert passed["evaluation_rows"] is None
    found = refilling.held(second)
    assert (found["rows"], found["replaced"]) == (0, False)

    # 除いた行が無くても, 入れ直してデータが替わったことは知らせる
    refilling.refill(second)
    path = Path(refilling.problems[second]["data"]["source"])
    names, *rows = read_table(str(path))
    kept = [row for row in rows if tuple(row) not in held]
    write_rows(path, [names, *kept[1:]])
    found = refilling.held(second)
    assert (found["rows"], found["replaced"]) == (0, True)

    # 渡したデータの値が無い記録では, 替わったとは言わず, 入っている行だけを知らせる
    def forget(record: dict[str, Any]) -> None:
        del record["questions"][1]["passed"]["rest_digest"]

    refilling.edit_record(forget)
    assert refilling.held(second)["replaced"] is False
    refilling.refill(second)
    found = refilling.held(second)
    assert (found["rows"], found["replaced"]) == (100, False)


def test_looked_once(
    refilling: Refilling, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    データが替わらなければ, 画面を開くたびに中身を見比べず, データが替わるか, 書いた表
    が消えたら見比べ直すことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    monkeypatch: pytest.MonkeyPatch
        見比べた回数を数えるため

    Returns
    ----------
    None
    """
    second = refilling.walk("new")
    refilling.refill(second)
    places = []

    async def count(*sent: Any) -> Any:
        found = await clear_held(*sent)
        assert found[0] is not None
        places.append(Path(found[0].rows.data.source))
        return found

    monkeypatch.setattr("ml_studio.theme_separate.clear_held", count)
    for _ in range(3):
        assert refilling.held(second)["rows"] == 100
    assert len(places) == 1

    names = read_table(refilling.problems[PROBLEM]["data"]["source"])[0]
    refilling.refill(second, lambda _, row: row[::-1], names[::-1])
    assert refilling.held(second)["rows"] == 100
    assert len(places) == 2
    shutil.rmtree(places[-1].parent)
    assert refilling.held(second)["rows"] == 100
    assert len(places) == 3
    refilling.take(second)
    assert refilling.left_in(second) == [0]


@pytest.mark.parametrize("added", [False, True])
@pytest.mark.parametrize("how", ["detached", "gone"])
def test_refilled_without_model(
    refilling: Refilling, how: str, added: bool
) -> None:
    """
    行を取り分けたモデルが残っていなくて, 推論の段階に分けてもらえないときも, 問いの評
    価に使う行を中身で見分けて知らせ, ほかの評価に使う行と一緒に除くことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    how: str
        1 つ目の問いから問題を外したか, 推論パッケージが消えたか
    added: bool
        列を足して入れ直すか

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    if how == "detached":
        refilling.edit_question(0, problem=None)
    else:
        refilling.widening.meter.gone.add("b-1")
    names = read_table(refilling.problems[PROBLEM]["data"]["source"])[0]
    if added:
        refilling.refill(third, lambda _, row: [*row, "3"], [*names, "calls"])
    else:
        refilling.refill(third)
    found = refilling.held(third)
    assert (found["rows"], found["total"], found["others"]) == (175, 175, 0)
    assert (found["rest_rows"], found["columns"]) == (225, [])
    assert (found["replaced"], found["unsure"]) == (True, None)

    taken = refilling.take(third)
    assert (taken["rows"], taken["rest_rows"]) == (175, 225)
    assert refilling.left_in(third) == [0, 0]
    assert len(refilling.learned(third)) == 225
    # 問いの評価に使う行は, ほかの評価に使う行の数に足さない
    passed = refilling.question(third)["passed"]
    counts = ("evaluation_rows", "rest_rows", "dropped_rows", "left")
    assert [passed[key] for key in counts] == [100, 225, 75, None]
    found = refilling.held(third)
    assert (found["rows"], found["replaced"]) == (0, False)


def test_refilled_own_rows(refilling: Refilling) -> None:
    """
    ほかの評価の無い問いで, 行を取り分けたモデルが残っていなければ, 問いの評価に使う行
    だけを中身で見分けて除き, 問題を付け直したら, 推論の段階に分けてもらうことを確かめ
    る関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk(None)
    names = read_table(refilling.problems[PROBLEM]["data"]["source"])[0]
    refilling.refill(second, lambda _, row: [*row, "3"], [*names, "calls"])
    refilling.edit_question(0, problem=None)
    found = refilling.held(second)
    assert (found["rows"], found["total"]) == (100, 100)
    assert (found["rest_rows"], found["columns"]) == (300, [])

    refilling.edit_question(0, problem=PROBLEM)
    found = refilling.held(second)
    assert (found["rows"], found["columns"]) == (100, ["calls"])

    refilling.edit_question(0, problem=None)
    refilling.take(second)
    assert refilling.left_in(second) == [0]
    after = refilling.question(second)
    passed = after["passed"]
    assert (passed["evaluation_rows"], passed["rest_rows"]) == (100, 300)
    assert (passed["dropped_rows"], passed["left"]) == (None, None)
    # 足した列の値を評価に使う行に入れられないので, 比べるための記録は残さない
    assert after["separated"] is None

    # 除いて渡した記録の無い問いでは, 除いた数だけを書く
    def forget(theme: dict[str, Any]) -> None:
        theme["questions"][1]["passed"] = None

    refilling.edit_record(forget)
    refilling.refill(second)
    refilling.take(second)
    passed = refilling.question(second)["passed"]
    keys = ("evaluation_rows", "rest_rows", "excluded_rows", "dropped_rows")
    assert [passed[key] for key in keys] == [None, None, None, 100]


def test_silent_stage(refilling: Refilling) -> None:
    """
    推論の段階が答えない間は, ほかの評価に使う行だけを知らせて, 一部だけを除かずに断
    り, 答えるようになれば全て除くことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    refilling.refill(third)
    refilling.widening.refusal = HTTPException(500, "答えない段階")
    assert refilling.held(third)["rows"] == 75
    refused = refilling.take(third, 502)
    assert refused == {"detail": NOT_SEPARATED}
    assert refilling.left_in(third) == [100, 75]
    assert refilling.question(third)["passed"]["dropped_rows"] == 75

    refilling.widening.refusal = None
    assert refilling.held(third)["rows"] == 175
    refilling.take(third)
    assert refilling.left_in(third) == [0, 0]


@pytest.mark.parametrize("how", ["refused", "gone"])
def test_undivided_rows(tmp_path: Path, how: str) -> None:
    """
    推論の段階が分けず, 足した列も無いときは, 問いの評価に使う行も中身で見分けて除き,
    値が変わって見分けられない行のことを, 1 つの文だけで知らせ, 記録には, 全て除いたとは
    書かずに残すことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    how: str
        推論の段階が理由を付けて断ったか, 行を取り分けたモデルが残っていないか

    Returns
    ----------
    None
    """
    refilling = Refilling(tmp_path / "studio" / "themes")
    refilling.renumber(False)
    with refilling.client:
        second = refilling.walk(None)
        held = {row[0] for row in refilling.taken(0)}
        if how == "gone":
            refilling.edit_question(0, problem=None)
        else:
            refilling.widening.refusal = HTTPException(400, "壊れたモデル")
        edited = sorted(held)[:3]
        refilling.refill(
            second,
            lambda _, row: (
                [row[0], f"{row[1]}5", row[2]] if row[0] in edited else row
            ),
        )
        words = UNSURE_HELD.format("「解約の引き止め」の評価", 3) + LEFT_IN
        # 断られたときは, 前の問題の行と比べた結果があるので, 直し方まで書いた文を出す
        unsure = words if how == "gone" else unsure_text(3)
        found = refilling.held(second)
        assert (found["rows"], found["rest_rows"]) == (97, 303)
        assert (found["reason"], found["unsure"]) == (None, unsure)

        refilling.take(second)
        kept = {row[0] for row in refilling.learned(second)} & held
        assert sorted(kept) == edited
        passed = refilling.question(second)["passed"]
        assert (passed["evaluation_rows"], passed["rest_rows"]) == (None, None)
        assert (passed["dropped_rows"], passed["left"]) == (97, words)
        # 問いの記録に残した理由は, 問題のデータの所では繰り返さない
        found = refilling.held(second)
        assert (found["rows"], found["unsure"]) == (
            0,
            None if how == "gone" else unsure,
        )
        assert found["replaced"] is False


def test_branched_rows(refilling: Refilling) -> None:
    """
    枝分かれした先で後から取り分けた行は, 渡したままのデータに入っていても知らせて, 除
    くと前に除いた数に足し, 取り分けた元の問題では知らせないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk("new")
    branch = refilling.branch()
    refilling.go(branch, None, next_question=None)
    whole = refilling.learned(PROBLEM)
    first, later = refilling.taken(0), refilling.taken(1)
    assert (len(first), len(later)) == (100, 75)
    for source in (PROBLEM, branch):
        found = refilling.held(source)
        assert (found["rows"], found["replaced"]) == (0, False)

    found = refilling.held(second)
    assert (found["rows"], found["total"]) == (75, 75)
    assert (found["rest_rows"], found["replaced"]) == (225, False)
    refilling.take(second)
    assert refilling.learned(second) == whole - first - later
    passed = refilling.question(second)["passed"]
    assert (passed["dropped_rows"], passed["left"]) == (175, None)
    found = refilling.held(second)
    assert (found["rows"], found["replaced"]) == (0, False)


def test_lost_own_rest(refilling: Refilling) -> None:
    """
    前に使った評価に戻る問いで, その評価の残りの行の表が消えていても, 評価に使う行を中
    身で見分けて除き, 比べられない理由を残して, 比べないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    (theme,) = refilling.themes()
    used = theme["evaluations"][1]
    Path(used["set_aside"]["rest"]["source"]).unlink()
    fourth = refilling.ready(refilling.go(third, 1, "2 つ目の評価に戻る"))
    assert refilling.left_in(fourth) == [0, 0]
    passed = refilling.question(fourth)["passed"]
    assert (passed["reason"], passed["left"]) == (LOST_REST.reason, None)
    assert (passed["evaluation_rows"], passed["dropped_rows"]) == (None, 75)
    seen = refilling.draft(fourth)
    assert seen["unmatched"] == LOST_REST.reason
    assert seen["measures"] is False


@pytest.mark.parametrize("remade", ["no", "once", "answered"])
def test_retaken_rows(refilling: Refilling, remade: str) -> None:
    """
    後に問いの無い問いで学習し直すと評価に使う行を取り直し, 前の問いの問題を作り直した
    後は, 答え直していても取り直さないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    remade: str
        2 つ目の問いの問題を作り直していないか, 作り直したか, 答え直しもしたか

    Returns
    ----------
    None
    """
    third = refilling.walk("new", "new")
    refilling.go(third, None, next_question=None)
    old = refilling.taken(2)
    if remade != "no":
        again = refilling.remake(1)
        # 作り直した問題のデータからは, 3 つの評価に使う行が全て除いてある
        assert refilling.left_in(again) == [0, 0, 0]
        if remade == "answered":
            refilling.show(2)
            refilling.go(again, None, answer="答え直し", next_question=None)
            (theme,) = refilling.themes()
            last = theme["questions"][1]["conclusions"][-1]
            assert last["answer"] == "答え直し"
    refilling.learn_anew(third)
    assert (refilling.taken(2) != old) is (remade == "no")
    if remade != "no":
        assert refilling.left_in(refilling.asked_problems[1]) == [0, 0, 0]


def test_rows_of_earlier_question(refilling: Refilling) -> None:
    """
    後の問いに別のものを測る問題があれば, 前の問いで学習し直しても評価に使う行を取り直
    さず, 後の問題の学習に入らないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk("new")
    old = refilling.taken(0)
    refilling.learn_anew(PROBLEM)
    assert refilling.taken(0) == old
    assert refilling.left_in(second) == [0]


def test_moved_premise(refilling: Refilling) -> None:
    """
    枝分かれした問いを, 後から前提の側に付け替えても, 今の行を除いて渡した問題があれば,
    評価に使う行を取り直さないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk("new")
    refilling.go(second, None, next_question=None)
    third = refilling.branch()
    refilling.go(third, None, next_question=None)
    old = refilling.taken(1)
    moved = premise(refilling.question(third))
    refilling.edit_question(1, premises=[moved])
    refilling.learn_anew(second)
    assert refilling.taken(1) == old
    assert refilling.left_in(third)[:2] == [0, 0]


@pytest.mark.parametrize("refused", [False, True])
def test_refilled_remade(
    refilling: Refilling, monkeypatch: pytest.MonkeyPatch, refused: bool
) -> None:
    """
    後の問いで行を取り分けた後に問題を作り直した問いでは, データを入れ直すと, 後の問い
    の評価に使う行も知らせて除けることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    monkeypatch: pytest.MonkeyPatch
        行を除いたデータを断らせるため
    refused: bool
        問題の設定の段階が行を除いたデータを断って, 丸ごと渡したか

    Returns
    ----------
    None
    """
    third = refilling.walk("new", "new")
    refilling.go(third, None, next_question=None)
    copied = refilling.copied

    def refuse(problem: str, made: str, passed: Any) -> Any:
        if passed is not None:
            raise HTTPException(400, "読めないデータ")
        return copied(problem, made, passed)

    if refused:
        monkeypatch.setattr(refilling, "copied", refuse)
    again = refilling.remake(1)
    monkeypatch.setattr(refilling, "copied", copied)
    # 問いの文を直しても, 渡したデータの記録は残る
    refilling.edit_question(1, text="直した問い")
    if not refused:
        assert refilling.held(again)["rows"] == 0
        refilling.refill(again)
    inside = refilling.left_in(again)
    assert len(inside) == 3 and min(inside) > 0
    assert refilling.held(again)["rows"] == sum(inside)
    refilling.take(again)
    assert refilling.left_in(again) == [0, 0, 0]


# 前提の無い問いに, 使う人が入れるデータ (1 つ目の問いの表は age と churned の 2 列)
OTHER_ROWS = [[str(age), str(age % 2)] for age in range(1000, 1500)]
OTHERS = {
    "other_values": [["age", "churned"], *OTHER_ROWS],
    "other_columns": [["price", "sold"], *OTHER_ROWS],
    "more_columns": [
        ["age", "churned", "city"],
        *([*row, "東"] for row in OTHER_ROWS),
    ],
    "unread": None,
}


@pytest.mark.parametrize("name", OTHERS)
def test_unrelated_data(refilling: Refilling, name: str) -> None:
    """
    テーマのデータを渡していない問題では, 評価に使う行が入っているかを見分けられなくて
    も, 消せない知らせを出さないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    name: str
        使う人が入れたデータ (OTHERS の名前)

    Returns
    ----------
    None
    """
    refilling.go(PROBLEM, None, next_question=None)
    problem = refilling.separate_question(OTHERS[name])
    found = refilling.held(problem)
    shown = [found[key] for key in ("rows", "reason", "unsure", "replaced")]
    assert shown == [0, None, None, False]
    assert refilling.take(problem, 409) == {"detail": NOTHING_HELD}


@pytest.mark.parametrize(
    ("dropped", "told"),
    [
        ((), True),
        (("passed",), True),
        (("held_digests",), True),
        (("passed", "held_digests"), False),
    ],
)
def test_unsure_by_record(
    tmp_path: Path, dropped: tuple[str, ...], told: bool
) -> None:
    """
    値が変わって見分けられない行のことと, データを読めないことは, テーマのデータを渡し
    た記録が 1 つでもあれば知らせ, どちらも無ければ知らせないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    dropped: tuple[str, ...]
        問いから消す記録
    told: bool
        知らせるか

    Returns
    ----------
    None
    """
    refilling = Refilling(tmp_path / "studio" / "themes")
    refilling.renumber(False)
    with refilling.client:
        second = refilling.walk("new")
        refilling.refill(second, lambda _, row: [row[0], f"{row[1]}5", row[2]])
        words = UNSURE_HELD.format("「解約の引き止め」の評価", 100) + LEFT_IN
        assert refilling.held(second)["unsure"] == words

        def forget(record: dict[str, Any]) -> None:
            for key in dropped:
                del record["questions"][1][key]

        refilling.edit_record(forget)
        assert refilling.held(second)["unsure"] == (words if told else None)
        Path(refilling.problems[second]["data"]["source"]).unlink()
        unread = refilling.held(second)["unsure"]
        assert unread == (UNREAD_DATA if told else None)


def test_clear_by_record(refilling: Refilling) -> None:
    """
    残りの行からさらに取り分けたと記録で分かるデータでは, 前の評価に使う行のファイルが
    消えていても, 除けない理由を残さないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk("new")
    (theme,) = refilling.themes()
    Path(theme["evaluations"][0]["data"]["source"]).unlink()
    third = refilling.ready(refilling.go(second, "new"))
    passed = refilling.question(third)["passed"]
    assert (passed["dropped_rows"], passed["left"]) == (75, None)
    assert refilling.held(third)["unsure"] is None


def test_other_rest(refilling: Refilling) -> None:
    """
    問いの評価に使う行だけを除いた表に替えると, 渡したデータではほかの評価に使う行も除
    いてあったので, その行を知らせることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    assert refilling.held(third)["rows"] == 0
    (theme,) = refilling.themes()
    rest = theme["evaluations"][0]["set_aside"]["rest"]
    refilling.problems[third]["data"] = rest
    assert refilling.held(third)["rows"] == 75
    refilling.take(third)
    assert refilling.left_in(third) == [0, 0]


def test_shared_rows(refilling: Refilling) -> None:
    """
    テーマのデータを渡していない問題でも, 評価に使う行と同じ行が実際に入っていれば知ら
    せて, 除いた後は, その行を取り直さないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    refilling.go(PROBLEM, None, next_question=None)
    names, *rows = read_table(refilling.problems[PROBLEM]["data"]["source"])
    old = refilling.taken(0)
    held = [row for row in rows if tuple(row) in old]
    # 除くと学習に使える行が残らないことは, 行が見つかっているので知らせる
    problem = refilling.separate_question([names, *held, *OTHER_ROWS[:5]])
    few = FEW_LEFT.format("「解約の引き止め」の評価", 5) + LEFT_IN
    assert refilling.held(problem)["unsure"] == few
    assert refilling.take(problem, 409) == {"detail": few}

    # 値の変わった行があるかは言わず, 見つかった行だけを知らせる
    source = Path(refilling.problems[problem]["data"]["source"])
    write_rows(source, [names, *held[:60], *OTHER_ROWS])
    found = refilling.held(problem)
    assert (found["rows"], found["unsure"]) == (60, None)
    refilling.take(problem)
    assert refilling.left_in(problem) == [0]
    passed = refilling.question(problem)["passed"]
    assert (passed["dropped_rows"], passed["left"]) == (60, None)
    found = refilling.held(problem)
    assert (found["rows"], found["unsure"]) == (0, None)
    refilling.learn_anew(PROBLEM)
    assert refilling.taken(0) == old


@pytest.mark.parametrize("name", ["other_values", "same"])
def test_separate_question(refilling: Refilling, name: str) -> None:
    """
    前提の無い別の問いに, 使う人がデータを入れた問題があっても, 学習し直すと評価に使う
    行を取り直すことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    name: str
        使う人が入れたデータ (same なら 1 つ目の問いの問題と同じもの)

    Returns
    ----------
    None
    """
    refilling.go(PROBLEM, None, next_question=None)
    same = read_table(refilling.problems[PROBLEM]["data"]["source"])
    refilling.separate_question(same if name == "same" else OTHERS[name])
    old = refilling.taken(0)
    refilling.learn_anew(PROBLEM)
    assert refilling.taken(0) != old


@pytest.mark.parametrize(
    ("place", "retaken"),
    [
        ("later", False),
        ("earlier", True),
        ("separate", True),
        ("unmade", True),
    ],
)
def test_unrecorded_questions(
    refilling: Refilling, place: str, retaken: bool
) -> None:
    """
    渡したデータの記録の無い問いでは, 後の問いに問題があるときだけ, 評価に使う行を取り
    直さないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    place: str
        学習し直す問いから見た, 記録の無い問い (後の問いか, 前提の側の問いか, 前提の無
        い問いか, まだ問題の無い後の問い)
    retaken: bool
        行を取り直すか

    Returns
    ----------
    None
    """
    number, problem = 0, PROBLEM
    if place == "separate":
        refilling.go(PROBLEM, None, next_question=None)
        refilling.separate_question(OTHERS["other_values"])
    elif place == "unmade":
        refilling.go(PROBLEM, "new", with_problem=False)
    else:
        last = refilling.walk("new", "new")
        refilling.go(last, None, next_question=None)
        if place == "earlier":
            number, problem = 2, last

    def forget(record: dict[str, Any]) -> None:
        for question in record["questions"]:
            del question["held_digests"]

    refilling.edit_record(forget)
    old = refilling.taken(number)
    refilling.learn_anew(problem)
    assert (refilling.taken(number) != old) is retaken


def test_kept_digests(refilling: Refilling) -> None:
    """
    データを渡したときに取り分けてあった行の値は, 記録にだけ残して応答には出さず, 別の
    問題に替えたら消すことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", "new")
    kept: list[Any] = []

    def look(record: dict[str, Any]) -> None:
        kept.append([item["held_digests"] for item in record["questions"]])

    (theme,) = refilling.themes()
    digests = [
        item["set_aside"]["evaluation_digest"] for item in theme["evaluations"]
    ]
    assert len(digests) == 2
    assert "held_digests" not in refilling.question(third)
    refilling.edit_record(look)
    refilling.edit_question(2, problem=None)
    refilling.edit_question(2, problem=third)
    refilling.edit_record(look)
    first = [None, digests[:1], sorted(digests)]
    assert kept == [first, [*first[:2], None]]

    # 「除く」のときに見ない評価 (その後に取り直した行など) の値も, 残したままにする
    def add(record: dict[str, Any]) -> None:
        record["questions"][1]["held_digests"].append("0" * 64)

    second = refilling.asked_problems[1]
    refilling.edit_record(add)
    refilling.refill(second)
    refilling.take(second)
    refilling.edit_record(look)
    assert kept[-1][1] == sorted(["0" * 64, digests[0]])


@pytest.mark.parametrize("choice", ["new", None])
def test_taken_meanwhile(refilling: Refilling, choice: Optional[str]) -> None:
    """
    問題を作っている間に別の行が評価に取り分けられたら, その行の入った問題を付けずに消
    すことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    choice: Optional[str]
        次の問いで測るもの

    Returns
    ----------
    None
    """
    done = refilling.go(PROBLEM, choice, with_problem=False)
    theme, last = done["theme"], done["theme"]["questions"][-1]

    def add(record: dict[str, Any]) -> None:
        (first,) = record["evaluations"]
        other = {**first, "id": "0" * 12, "name": "別の評価"}
        digest = {"evaluation_digest": "9" * 64}
        other["set_aside"] = {**first["set_aside"], **digest}
        record["evaluations"].append(other)

    refilling.during = lambda: refilling.edit_record(add)
    found = refilling.make(theme, last["id"], 409)
    assert found["detail"] == CHANGED_THEME
    assert list(refilling.problems) == [PROBLEM]
    refilling.during = None
    (theme,) = refilling.themes()
    assert theme["questions"][-1]["problem"] is None


@pytest.mark.parametrize("numbered", [True, False])
def test_changed_values(tmp_path: Path, numbered: bool) -> None:
    """
    入れ直したデータで評価に使う行の値が変わっていれば, 番号の列で見分けて除き, 番号の
    列が無ければ, 残っているかもしれない行の数を, 知らせにも後の問いにも残すことを確か
    める関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    numbered: bool
        会員番号の列があるか

    Returns
    ----------
    None
    """
    refilling = Refilling(tmp_path / "studio" / "themes")
    table = refilling.renumber(numbered)
    # 2 つ目の問いの評価には, 1 つ目と違う行を取り分ける
    refilling.turns["b-2"] = 1
    with refilling.client:
        second = refilling.walk("new")
        held = {row[0] for row in refilling.taken(0)}
        assert len(held) == 100

        # 40 行目までだけ, 値を変えずに残す
        refilling.refill(
            second,
            lambda index, row: (
                row if index < 40 else [row[0], f"{row[1]}5", row[2]]
            ),
        )
        same = len({row[0] for row in table[:40]} & held)
        assert 0 < same < 100
        lost = 100 - same
        found = refilling.held(second)
        words = UNSURE_HELD.format("「解約の引き止め」の評価", lost) + LEFT_IN
        assert found["rows"] == (100 if numbered else same)
        assert found["unsure"] == (None if numbered else words)
        third = refilling.ready(refilling.go(second, None, "続き"))
        passed = refilling.question(third)["passed"]
        assert passed["left"] == (None if numbered else words)
        kept = {row[0] for row in refilling.learned(third)} & held
        assert len(kept) == (0 if numbered else lost)

        # 問題を作ったときに残した理由は, 問題のデータの所では繰り返さない
        assert refilling.held(third)["unsure"] is None


@pytest.mark.parametrize(
    ("rest", "changed", "added", "unsure"),
    [
        # 前の問題の行だけなら, 評価に使う行は入っていないと言い切れる
        ("kept", 0, 0, None),
        # 前の問題に無い行は, 評価に使う行の値が変わったものかもしれない
        ("kept", 0, 3, 3),
        ("kept", 5, 7, 5),
        # 残りの行の表が無ければ, 前の問題に無い行がどれかも分からない
        ("gone", 0, 0, 5),
    ],
)
def test_unsure_rows(
    tmp_path: Path, rest: str, changed: int, added: int, unsure: Optional[int]
) -> None:
    """
    同じ中身の見つからない評価の行と, 前の問題に無い行の, 少ないほうの数を, 値が変わっ
    て残っているかもしれない行の数にすることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    rest: str
        取り分けたときの残りの行の表があるか
    changed: int
        評価に使う行のうち, 値の変わったものの数
    added: int
        新しい行の数
    unsure: Optional[int]
        返すはずの数. 入っていないと言い切れるなら None

    Returns
    ----------
    None
    """
    held = [[f"{age}.5", str(age % 2)] for age in range(5)]
    others = [[f"{age}.5", str(age % 2)] for age in range(20, 60)]
    news = [[f"{age}.25", "0"] for age in range(changed + added)]
    now, evaluation = held_table(tmp_path, [*others, *news], held)
    made = evaluation.set_aside
    assert made is not None
    if rest == "kept":
        path = tmp_path / "rest.csv"
        write_rows(path, [["age", "churned"], *others])
        kept = made.rest.model_copy(update={"source": str(path)})
        digest = data_digest(kept.source, kept.options) or ""
        made = made.model_copy(update={"rest": kept, "rest_digest": digest})
    cleared = drop_rows(now, evaluation, made, tmp_path / "out")
    if unsure is None:
        assert cleared is None
        return
    assert cleared is not None
    assert (cleared.rows, cleared.dropped, cleared.unsure) == (now, 0, unsure)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("same", [True, False])
def test_other_reading(tmp_path: Path, same: bool) -> None:
    """
    取り分ける前と同じファイルでも, 読み方を替えていれば, 前の読み方で書いた残りの行の
    表を渡さず, 今のデータから除くことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    same: bool
        取り分けたときと読み方が同じか

    Returns
    ----------
    None
    """
    rows = [[str(age), str(age % 2)] for age in range(20, 50)]
    now, evaluation = held_table(tmp_path, rows, rows[:5])
    made = evaluation.set_aside
    assert made is not None
    path = tmp_path / "rest.csv"
    write_rows(path, [["age", "churned"], *rows[5:]])
    rest = made.rest.model_copy(update={"source": str(path)})
    options = {**(now.data.options or {}), "kind": "table"}
    original = now.data.model_copy(update={} if same else {"options": options})
    made = made.model_copy(
        update={
            "original": original,
            "original_digest": now.digest,
            "rest": rest,
            "rest_digest": data_digest(rest.source, rest.options),
            "rest_rows": 25,
        }
    )
    cleared = drop_rows(now, evaluation, made, tmp_path / "out")
    assert cleared is not None
    assert (cleared.dropped, cleared.rest) == (5, 25)
    assert cleared.made is not same
    assert (cleared.rows.data.source == str(path)) is same


@pytest.mark.parametrize("tabled", [False, True])
def test_folder_with_table(tmp_path: Path, tabled: bool) -> None:
    """
    直下に表のあるフォルダでは, 表の行を分けられないので, 除かずに理由を返すことを確か
    める関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    tabled: bool
        直下に表があるか

    Returns
    ----------
    None
    """
    whole, held = tmp_path / "whole", tmp_path / "held"
    write_images(whole, range(24))
    write_images(held, range(4))
    if tabled:
        write_rows(whole / "labels.csv", [["name", "churned"], ["0", "1"]])
    now, evaluation = held_table(tmp_path, [["1", "0"]] * 20, [["2", "0"]])
    made = evaluation.set_aside
    assert made is not None
    data, used = [
        EvaluationData(source=str(place), loader="folder", options=None)
        for place in (whole, held)
    ]
    digest = data_digest(used.source, used.options) or ""
    made = made.model_copy(update={"evaluation_digest": digest})
    evaluation = evaluation.model_copy(update={"data": used})
    now = now._replace(
        data=data, digest=data_digest(data.source, data.options) or ""
    )
    if not tabled:
        cleared = drop_rows(now, evaluation, made, tmp_path / "out")
        assert cleared is not None
        assert (cleared.dropped, cleared.rest) == (4, 20)
        return
    with pytest.raises(Undropped) as raised:
        drop_rows(now, evaluation, made, tmp_path / "out")
    words = worded(UNKNOWN_HELD, data_unit(used))
    assert raised.value.words == words.format("評価「来月の会員」")
    assert not (tmp_path / "out").exists()


def test_prepared_folder(tmp_path: Path) -> None:
    """
    人が用意した評価のフォルダと同じ中身の画像も除き, そのフォルダが消えていれば, 除か
    ずに理由を返すことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    whole, held = tmp_path / "whole", tmp_path / "held"
    write_images(whole, range(24))
    write_images(held, range(4))
    now, evaluation = held_table(tmp_path, [["1", "0"]] * 20, [["2", "0"]])
    changed = {"data": EvaluationData(source=str(held)), "set_aside": None}
    evaluation = evaluation.model_copy(update=changed)
    # 表に, フォルダの画像は入っていない
    assert drop_rows(now, evaluation, None, tmp_path / "out") is None
    now = now._replace(
        data=EvaluationData(source=str(whole), loader="folder"),
        digest=data_digest(str(whole)) or "",
    )
    cleared = drop_rows(now, evaluation, None, tmp_path / "out")
    assert cleared is not None
    assert (cleared.dropped, cleared.rest, cleared.unsure) == (4, 20, 0)
    shutil.rmtree(held)
    with pytest.raises(Undropped) as raised:
        drop_rows(now, evaluation, None, tmp_path / "none")
    assert raised.value.words == LOST_HELD.format("評価「来月の会員」")


def test_refilled_folder(tmp_path: Path) -> None:
    """
    画像のフォルダを入れ直しても, 全ての評価に使う画像を知らせて, 除けることを確かめる
    関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    with sorting.client:
        third = sorting.walk("new", 0)
        whole = sorting.learned(PROBLEM)
        held = sorting.taken(0) | sorting.taken(1)
        assert sorting.learned(third) == whole - held
        path = f"/problems/{third}/evaluation-rows"
        assert sorting.call("GET", path)["replaced"] is False

        sorting.choose(third, sorting.folder(PROBLEM))
        assert sorting.learned(third) == whole
        found = sorting.call("GET", path)
        assert (found["rows"], found["total"]) == (len(held), len(held))
        assert found["replaced"] is True
        sorting.call("POST", path, None)
        assert sorting.learned(third) == whole - held
        assert sorting.call("GET", path)["replaced"] is False
        passed = sorting.question(third)["passed"]
        assert (passed["rest_rows"], passed["dropped_rows"]) == (
            len(whole - held),
            len(sorting.taken(1)),
        )


def test_kept_rest(refilling: Refilling) -> None:
    """
    ほかの評価に使う行も除いて渡した問題から, 同じ評価で次へ進むと, 替わったデータとみ
    なさず, 前のモデルと同じ行で比べられることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    # 1 つ目の問いでは, 取り分けた時の表で学習したかを確かめている
    refilling.widening.widened.clear()
    # 残りの行のままなので, 測れなくても, 足した列の値を入れに行かない
    refilling.meter.refusal = HTTPException(400, NO_COLUMN)
    assert NO_COLUMN in refilling.measured(third)["reason"]
    assert refilling.widening.widened == []
    refilling.meter.refusal = None
    fourth = refilling.ready(refilling.go(third, None, "同じ評価で続ける"))
    passed = refilling.question(fourth)["passed"]
    assert (passed["reason"], passed["left"]) == (None, None)
    assert (passed["evaluation_rows"], passed["rest_rows"]) == (100, 225)
    assert refilling.learned(fourth) == refilling.learned(third)
    assert refilling.rival(fourth) == "b-3"


def test_settled_rest(refilling: Refilling) -> None:
    """
    ほかの評価に使う行を中身で見分けて除いた残りの行の表を, 記録がある間は消さないこと
    を確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    last = refilling.cross_branches()
    assert refilling.left_in(last) == [0, 0, 0]
    rest = Path(refilling.question(last)["separated"]["rest"]["source"])
    # 書きかけの表を置くフォルダは, 次に表を書くときに片付ける
    assert not rest.parent.name.startswith(WRITING_PREFIX)
    refilling.refill(last)
    assert refilling.held(last)["rows"] > 0
    assert rest.is_file()


def test_unread_source(refilling: Refilling) -> None:
    """
    元の問題のデータを読めなければ, 前の評価に使う行が入っているかを確かめられないこと
    を, 別のものを測る問いに残すことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk(None)
    done = refilling.go(second, "new", with_problem=False)
    refilling.problems[second]["unfinished"] = True
    last = done["theme"]["questions"][-1]["id"]
    made = refilling.make(done["theme"], last, 201)
    passed = made["questions"][-1]["passed"]
    assert passed["left"] == f"{UNREAD_HELD}{LEFT_IN}"
    assert (passed["reason"], passed["dropped_rows"]) == (None, None)


@pytest.mark.parametrize("how", ["chosen", "new"])
def test_blank_with_evaluation(tmp_path: Path, how: str) -> None:
    """
    問題が 1 つも無いテーマの問いで, テーマの評価を選んで問題を作ると, その評価で測る問
    いになることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    how: str
        テーマの評価を選ぶか, 別のものを選ぶか

    Returns
    ----------
    None
    """
    opening = Opening(tmp_path / "studio" / "themes")
    data = opening.problems.pop(PROBLEM)["data"]
    evaluation = {
        "name": "先に決めた評価",
        "metric": ACCURACY,
        "method": "fixed",
        "data": {key: data[key] for key in ("source", "loader", "options")},
    }
    with opening.client:
        theme = opening.call("POST", "/themes", {"goal": "新しいテーマ"}, 201)
        path = f"/themes/{theme['id']}"
        theme = opening.call("POST", f"{path}/evaluations", evaluation, 201)
        used = theme["evaluations"][0]["id"]
        choice = used if how == "chosen" else "new"
        asked = {**NEXT, "evaluation_choice": choice}
        theme = opening.call("POST", f"{path}/questions", asked, 201)
        made = opening.make(theme, theme["questions"][0]["id"], 201)
    (question,) = made["questions"]
    assert question["problem"] is not None
    if how == "new":
        assert question["evaluation"] is None
        assert question["evaluation_choice"] == "new"
        return
    assert (question["evaluation"], question["evaluation_choice"]) == (
        used,
        None,
    )


@pytest.mark.parametrize(
    ("choice", "gone", "source"),
    [(0, (), 0), (1, (), 1), (0, (0,), 1), (0, (0, 1), 2)],
)
def test_source_without_premise(
    refilling: Refilling, choice: int, gone: tuple[int, ...], source: int
) -> None:
    """
    前提の側にモデルのある問いが無ければ, 選んだ評価で測ったモデルのある問い, モデルの
    ある問い, 残りの問いの順に, 問題の元を選ぶことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    choice: int
        選ぶ評価の番号
    gone: tuple[int, ...]
        問題の消えた問いの番号
    source: int
        元になるはずの問いの番号

    Returns
    ----------
    None
    """
    # 3 つ目の問いには, まだ答えていない
    refilling.walk("new", None)
    problems = list(refilling.asked_problems)
    for number in gone:
        refilling.delete(problems[number])
    (theme,) = refilling.themes()
    asked = {**NEXT, "premises": [], **refilling.chosen(choice)}
    theme = refilling.call(
        "POST", f"/themes/{theme['id']}/questions", asked, 201
    )
    last = theme["questions"][-1]
    assert last["source"]["problem"]["id"] == problems[source]


def test_carried_definition(refilling: Refilling) -> None:
    """
    別のものを測る問いでも, 元にした問題のモデルの定義を引き継ぐことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    asked = len(refilling.modeled)
    refilling.go(PROBLEM, "new")
    assert [item["run"] is not None for item in refilling.modeled[asked:]] == [
        True
    ]


def test_kept_on_page(refilling: Refilling) -> None:
    """
    評価を替えた問いに, 問題もモデルも使わずに答えた後, そこから進む次の問いの始まり方
    に, 一番近いモデルの評価でなく, その問いの評価を出すことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk("new")
    done = refilling.go(second, None, next_question=None)
    first, nearest = [item["id"] for item in done["theme"]["evaluations"]]
    before = premise(done["theme"]["questions"][1])
    theme = refilling.add(done["theme"], evaluation=first, premises=[before])
    theme = refilling.reply(theme, None)
    last = theme["questions"][-1]
    assert (last["evaluation"], last["problem"]) == (first, None)
    assert last["start"] == {"kind": "carried", "evaluation": first}
    assert offered(theme, 2)[1:] == [(1, 2, 2)]
    assert theme["evaluations"][1]["id"] == nearest


def test_wide_without_rival(refilling: Refilling) -> None:
    """
    比べる相手の無い問いでは, 足した列の値を入れる元のモデルが無いので, 列を足したデー
    タで学習して測れなければ, その理由をそのまま返すことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    last = refilling.cross_branches()
    assert refilling.question(last)["compares_with"] is None
    names = read_table(refilling.problems[PROBLEM]["data"]["source"])[0]
    refilling.refill(
        last, lambda index, row: [*row, str(index % 7)], [*names, "calls"]
    )
    assert refilling.measured(last)["measurement"] is not None
    refilling.meter.refusal = HTTPException(400, NO_COLUMN)
    measured = refilling.measured(last)
    assert measured["measurement"] is None
    assert NO_COLUMN in measured["reason"]


@pytest.mark.parametrize("change", ["same", "added", "removed"])
def test_excluded_images(tmp_path: Path, change: str) -> None:
    """
    重複として評価にも残りにも入れなかった画像の数を, 取り分ける前と同じフォルダから除い
    たときだけ書き, 画像を足したフォルダでは, その画像も残りに入るので 0 にすることを確
    かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    change: str
        入れ直すフォルダを, 元のままにするか, 画像を 1 枚足すか, 学習に使う画像を 1 枚減
        らすか (残りの数は, 重複の画像が入って元と同じになる)

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    sorting.excluded = {"circle/0002.png"}
    other = tmp_path / "other" / "shapes"
    shutil.copytree(sorting.source, other)
    if change == "added":
        write_images(other, range(1000, 1001))
    if change == "removed":
        next(other.glob("*/0004.png")).unlink()
    keys = ("evaluation_rows", "rest_rows", "excluded_rows")
    with sorting.client:
        second = sorting.walk(None)
        path = f"/problems/{second}/evaluation-rows"
        given = [100, 299, 1]
        passed = sorting.question(second)["passed"]
        assert [passed[key] for key in keys] == given

        # 足したフォルダから除いた後に元のフォルダへ戻しても, 元の数に戻る
        taken = {"added": [100, 301, 0], "removed": [100, 299, 0]}
        for folder, counts in (
            (other, taken.get(change, given)),
            (sorting.source, given),
        ):
            sorting.choose(second, Path(folder))
            sorting.call("POST", path, None)
            passed = sorting.question(second)["passed"]
            assert [passed[key] for key in keys] == counts
            assert len(sorting.learned(second)) == counts[1]

        # 渡したデータの記録の無い問いでも同じ
        def forget(theme: dict[str, Any]) -> None:
            theme["questions"][1]["passed"] = None

        sorting.edit_record(forget)
        sorting.choose(second, Path(sorting.source))
        sorting.call("POST", path, None)
        passed = sorting.question(second)["passed"]
        assert [passed[key] for key in keys] == given


@pytest.mark.parametrize(
    ("gone", "added", "counts"),
    [(False, 0, [300, 0]), (True, 0, [298, 2]), (True, 1, [299, 0])],
)
def test_excluded_rows(
    refilling: Refilling, gone: bool, added: int, counts: list[int]
) -> None:
    """
    表では, 取り分ける前と同じ表に戻して, 取り分けたときの残りの行をそのまま使えたときだ
    け, どちらにも入れなかった行の数を書くことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    gone: bool
        行を取り分けたモデルが消えていて, 取り分けたときの残りの行をそのまま使うか
    added: int
        入れ直す表に足す行の数
    counts: list[int]
        除いた後の rest_rows と excluded_rows

    Returns
    ----------
    None
    """

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        found = await refilling.set_aside(bundle, body)
        place = Path(found["rest"]["path"])
        *kept, _, _ = read_table(str(place))
        write_rows(place, kept)
        rest = {**found["rest"], "rows": len(kept) - 1}

        return {**found, "rest": rest, "excluded": 2}

    refilling.split = split
    second = refilling.walk(None)
    keys = ("rest_rows", "excluded_rows")
    passed = refilling.question(second)["passed"]
    assert [passed[key] for key in keys] == [298, 2]

    data = refilling.problems[second]["data"]
    first = refilling.problems[PROBLEM]["data"]
    shutil.copyfile(first["source"], data["source"])
    data.update(options=first["options"])
    if added:
        table = read_table(data["source"])
        write_rows(Path(data["source"]), [*table, ["9999", "1"]])
    if gone:
        refilling.widening.meter.gone.add("b-1")
    refilling.take(second)
    passed = refilling.question(second)["passed"]
    assert [passed[key] for key in keys] == counts
    assert passed["evaluation_rows"] == 100
    assert len(refilling.learned(second)) == counts[0]


@pytest.mark.parametrize("crossed", [False, True])
def test_own_rows_left(refilling: Refilling, crossed: bool) -> None:
    """
    足した列の値を入れられず, 問いの評価に使う行が残ったら, その行を除いたとは書かずに,
    残っていることと理由を書くことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    crossed: bool
        比べる相手の無い問い (もう片方の枝の評価を選んだもの) か

    Returns
    ----------
    None
    """
    last = refilling.cross_branches() if crossed else refilling.walk("new", 0)
    name = f"「{'問い 2' if crossed else '解約の引き止め'}」の評価"
    own, fellow = (75, 175) if crossed else (100, 75)
    names = read_table(refilling.problems[PROBLEM]["data"]["source"])[0]
    refilling.refill(
        last, lambda index, row: [*row, str(index % 7)], [*names, "calls"]
    )
    refilling.widening.reason = NO_COLUMN
    found = refilling.held(last)
    assert (found["rows"], found["reason"]) == (fellow, NO_COLUMN)

    refilling.take(last)
    assert sum(refilling.left_in(last)) == own
    passed = refilling.question(last)["passed"]
    keys = ("evaluation_rows", "rest_rows", "excluded_rows")
    assert [passed[key] for key in keys] == [None, None, None]
    assert (passed["evaluation_digest"], passed["reason"]) == (None, None)
    assert passed["dropped_rows"] == fellow
    # 知らせの理由と同じ文のまま入れる
    words = f"{KEPT_HELD.format(name, own)}{NO_COLUMN}{LEFT_IN}"
    assert passed["left"] == words
    assert refilling.held(last)["reason"] == NO_COLUMN
    # 評価に使う行をこの問題から取り直す問いには替わらない
    view = refilling.call("GET", f"/problems/{last}/answer")
    assert view["measures"] is True

    # 値を入れられるデータに直せば, 残った行も除いて, 数を書く
    refilling.widening.reason = None
    refilling.refill(
        last, lambda index, row: [*row, str(index % 5)], [*names, "calls"]
    )
    refilling.take(last)
    assert sum(refilling.left_in(last)) == 0
    passed = refilling.question(last)["passed"]
    rest = 400 - own - fellow
    assert [passed[key] for key in keys] == [own, rest, 0]
    assert passed["left"] is None


def test_own_rows_unknown(refilling: Refilling) -> None:
    """
    列を足したデータに, 問いの評価に使う行と同じ行が見つからなければ, 残っている数でな
    く, 見分けられないことを書くことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    held = refilling.taken(0)
    names = read_table(refilling.problems[PROBLEM]["data"]["source"])[0]

    def change(index: int, row: list[str]) -> list[str]:
        place = str(int(row[0]) + 5000) if tuple(row) in held else row[0]

        return [place, *row[1:], str(index % 7)]

    refilling.refill(third, change, [*names, "calls"])
    reason = refilling.held(third)["reason"]
    assert reason is not None
    refilling.take(third)
    passed = refilling.question(third)["passed"]
    assert (passed["evaluation_rows"], passed["dropped_rows"]) == (None, 75)
    words = UNKNOWN_HELD.format("「解約の引き止め」の評価")
    assert passed["left"] == f"{words}{reason}{LEFT_IN}"


def test_own_rows_few(refilling: Refilling) -> None:
    """
    除くと学習できないので問いの評価に使う行を残し, ほかの評価に使う行だけを除いたとき
    も, 問いの評価に使う行を除いたとは書かないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    held, fellow = refilling.taken(0), refilling.taken(1)
    path = refilling.problems[third]["data"]["source"]
    names, *rows = read_table(path)
    kept = [*sorted(held), *sorted(fellow)[:5], *rows[:4]]
    write_rows(Path(path), [names, *map(list, kept)])
    refilling.widening.meter.gone.add("b-1")
    assert refilling.held(third)["rows"] == 5

    refilling.take(third)
    assert refilling.left_in(third) == [100, 0]
    passed = refilling.question(third)["passed"]
    assert (passed["evaluation_rows"], passed["dropped_rows"]) == (None, 5)
    words = FEW_LEFT.format("「解約の引き止め」の評価", 9)
    unsure = UNSURE_HELD.format("「問い 2」の評価", 70)
    assert passed["left"] == f"{words}{unsure}{LEFT_IN}"


@pytest.mark.parametrize("tabled", [True, False])
def test_own_images_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tabled: bool
) -> None:
    """
    問いの評価に使う画像がフォルダに残ったら, 除いたとは書かずに, 知らせと同じ理由を書
    くことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        フォルダを書く関数を差し替えるもの
    tabled: bool
        直下に表があるので分けられないか, フォルダを書けないので分けられないか

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    whole = tmp_path / "tabled" / "shapes"
    shutil.copytree(sorting.source, whole)
    if tabled:
        write_rows(whole / "labels.csv", [["name", "churned"], ["0", "1"]])
    else:
        # 取り分ける前と同じフォルダなら, 書かなくても残りのフォルダに替えられる
        write_images(whole, range(1000, 1001))

    def refuse(*_: Any) -> None:
        raise OSError("ディスクの空きがありません。")

    with sorting.client:
        third = sorting.walk("new", 0)
        sorting.choose(third, whole)
        data = sorting.problems[third]["data"]
        digest = data_digest(data["source"], data["options"])

        def tie(theme: dict[str, Any]) -> None:
            theme["evaluations"][1]["set_aside"]["original_digest"] = digest

        # 2 つ目の評価は, そのフォルダから取り分けたことにする. 残りのフォルダが分かるの
        # で, 直下に表があっても除ける
        sorting.edit_record(tie)
        path = f"/problems/{third}/evaluation-rows"
        if not tabled:
            for module in (theme_separate, theme_held):
                monkeypatch.setattr(module, "place_data", refuse)
        found = sorting.call("GET", path)
        reason = TABLED_FOLDER.format(100) if tabled else None
        assert (found["rows"], found["reason"]) == (100, reason)
        unknown = worded(UNKNOWN_HELD, ITEMS)
        words = reason or unknown.format("「解約の引き止め」の評価")
        left = f"{words}{worded(LEFT_IN, ITEMS)}"
        # 学習の前にも, 除けないことが分かる
        assert found["unsure"] == (None if tabled else left)

        sorting.call("POST", path, None)
        passed = sorting.question(third)["passed"]
    assert (passed["evaluation_rows"], passed["dropped_rows"]) == (None, 100)
    assert passed["left"] == left


@pytest.mark.parametrize("back", [True, False])
@pytest.mark.parametrize("change", ["added", "removed"])
def test_other_images_only(tmp_path: Path, back: bool, change: str) -> None:
    """
    問いの評価に使う画像が 1 枚も無く, ほかの評価に使う画像だけが入ったフォルダからも除
    け, その数だけを書くことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    back: bool
        初めの評価に戻った 3 つ目の問いか, 渡したデータの記録の無い 3 つ目の問いか
    change: str
        2 つ目の問題のフォルダに, 画像を 1 枚足して入れ直すか, 1 枚減らして入れ直すか

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    other = tmp_path / "other" / "shapes"
    with sorting.client:
        second = sorting.walk("new")
        shutil.copytree(sorting.problems[second]["data"]["source"], other)
        third = sorting.ready(sorting.go(second, 0, "戻る"))
        if change == "added":
            write_images(other, range(1000, 1001))
        else:
            name = next(
                name
                for name, digest in folder_contents(other).items()
                if digest not in sorting.taken(1)
            )
            (other / name).unlink()

        def forget(theme: dict[str, Any]) -> None:
            theme["questions"][2]["passed"] = None

        if not back:
            sorting.edit_record(forget)
        sorting.choose(third, other)
        path = f"/problems/{third}/evaluation-rows"
        assert sorting.call("GET", path)["rows"] == 100
        sorting.call("POST", path, None)
        passed = sorting.question(third)["passed"]
        rest = sorting.learned(third)
        assert not rest & (sorting.taken(0) | sorting.taken(1))
        assert sorting.call("GET", path)["rows"] == 0
    # 問題を作ったときに除いて渡した数は, 記録があれば残す
    assert passed["evaluation_rows"] == (100 if back else None)
    counts = (passed["dropped_rows"], passed["rest_rows"], passed["left"])
    assert counts == (100, len(rest), None)
    assert len(rest) == (201 if change == "added" else 199)


def test_lost_rest_images(tmp_path: Path) -> None:
    """
    取り分けたときの残りのフォルダが消えていても, 入れ直した全ての画像から, 問いの評価に
    使う画像を中身で見分けて除き, 除いた後は知らせないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    whole = tmp_path / "whole" / "shapes"
    shutil.copytree(sorting.source, whole)
    write_images(whole, range(1000, 1001))
    with sorting.client:
        second = sorting.walk(None)
        (theme,) = sorting.themes()
        made = theme["evaluations"][0]["set_aside"]
        shutil.rmtree(made["rest"]["source"])
        sorting.choose(second, whole)
        path = f"/problems/{second}/evaluation-rows"
        found = sorting.call("GET", path)
        assert (found["rows"], found["unsure"]) == (100, None)

        sorting.call("POST", path, None)
        assert len(sorting.learned(second)) == 301
        assert not sorting.learned(second) & sorting.taken(0)
        found = sorting.call("GET", path)
        assert (found["rows"], found["reason"], found["unsure"]) == (
            0,
            None,
            None,
        )


@pytest.mark.parametrize("lost", [0, 1])
def test_lost_held_images(tmp_path: Path, lost: int) -> None:
    """
    評価に使う画像のフォルダが消えて見分けられなければ, 除いたとも, 入っていないとも書か
    ず, 理由を学習の前から知らせ, 記録にも後の問いにも残すことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    lost: int
        フォルダの消えた評価. 0 なら 3 つ目の問いの評価, 1 ならほかの評価

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    whole = tmp_path / "whole" / "shapes"
    shutil.copytree(sorting.source, whole)
    write_images(whole, range(1000, 1001))
    with sorting.client:
        third = sorting.walk("new", 0)
        held = [sorting.taken(0), sorting.taken(1)]
        (theme,) = sorting.themes()
        shutil.rmtree(theme["evaluations"][lost]["data"]["source"])
        sorting.choose(third, whole)
        path = f"/problems/{third}/evaluation-rows"
        found = sorting.call("GET", path)
        name = ("「解約の引き止め」の評価", "「問い 2」の評価")[lost]
        words = worded(LOST_HELD, ITEMS).format(name)
        left = f"{words}{worded(LEFT_IN, ITEMS)}"
        # 足した 1 枚のことは, 見比べられるときだけ, 先に知らせる
        news = unsure_text(1, ITEMS) if lost else ""
        assert (found["rows"], found["unsure"]) == (100, f"{news}{left}")

        sorting.call("POST", path, None)
        rest = sorting.learned(third)
        assert [len(rest & images) for images in held] == [
            100 if index == lost else 0 for index in range(2)
        ]
        passed = sorting.question(third)["passed"]
        own = None if lost == 0 else 100
        assert (passed["evaluation_rows"], passed["left"]) == (own, left)


def test_table_for_images(tmp_path: Path) -> None:
    """
    画像の問いのデータを表に替えたら, 評価に使うフォルダが消えていても, 見分けられないと
    は知らせないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    table = tmp_path / "other.csv"
    write_rows(
        table, [["age", "churned"], *[[str(i), "0"] for i in range(50)]]
    )
    with sorting.client:
        second = sorting.walk(None)
        (theme,) = sorting.themes()
        shutil.rmtree(theme["evaluations"][0]["data"]["source"])
        sorting.problems[second]["data"] = {
            "source": str(table),
            "loader": "csv",
            "options": {},
        }
        found = sorting.call("GET", f"/problems/{second}/evaluation-rows")
    assert (found["rows"], found["reason"], found["unsure"]) == (0, None, None)


@pytest.mark.parametrize("edited", [100, 40, 0])
def test_doubtful_own_rows(tmp_path: Path, edited: int) -> None:
    """
    推論の段階が分けず, 問いの評価に使う行の値が変わっていれば, 残っているかもしれない数
    を記録に書き, 新しい行があるだけなら, 全て除いたと書くことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    edited: int
        値を変える, 問いの評価に使う行の数. 0 なら, 新しい行を足すだけ

    Returns
    ----------
    None
    """
    refilling = Refilling(tmp_path / "studio" / "themes")
    refilling.renumber(False)
    with refilling.client:
        third = refilling.walk("new", 0)
        held = {row[0] for row in sorted(refilling.taken(0))[:edited]}
        refilling.refill(
            third,
            lambda _, row: (
                [row[0], f"{row[1]}5", row[2]] if row[0] in held else row
            ),
        )
        if not edited:
            source = refilling.problems[third]["data"]["source"]
            names, *rows = read_table(source)
            write_rows(Path(source), [names, *rows, ["9999", "77", "1"]])
        refilling.widening.refusal = HTTPException(400, "壊れたモデル")
        refilling.take(third)
        passed = refilling.question(third)["passed"]
        assert refilling.left_in(third) == [0, 0]
        assert {row[0] for row in refilling.learned(third)} & held == held
    keys = ("evaluation_rows", "rest_rows", "dropped_rows", "left")
    counts = [passed[key] for key in keys]
    if edited:
        name = "「解約の引き止め」の評価"
        words = UNSURE_HELD.format(name, edited) + LEFT_IN
        assert counts == [None, None, 175 - edited, words]
    else:
        assert counts == [100, 226, 75, None]


def test_same_rest_again(refilling: Refilling) -> None:
    """
    問題のデータを, 取り分けたときの残りの行と同じ中身に替えてから除いたら, 除いた行の数
    を前の数に足さず, 前に残した理由と, 重複の数は変えないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", 0)
    keys = ("evaluation_rows", "rest_rows", "dropped_rows")
    before = refilling.question(third)["passed"]
    assert [before[key] for key in keys] == [100, 225, 75]
    words = f"前に残した理由。{LEFT_IN}"

    def leave(theme: dict[str, Any]) -> None:
        theme["questions"][-1]["passed"].update(left=words, excluded_rows=2)

    refilling.edit_record(leave)
    (theme,) = refilling.themes()
    rest = theme["evaluations"][0]["set_aside"]["rest"]["source"]
    shutil.copyfile(rest, refilling.problems[third]["data"]["source"])
    assert refilling.left_in(third) == [0, 75]
    assert refilling.held(third)["rows"] == 75

    refilling.take(third)
    assert refilling.left_in(third) == [0, 0]
    after = refilling.question(third)["passed"]
    assert [after[key] for key in keys] == [100, 225, 75]
    assert (after["left"], after["excluded_rows"]) == (words, 2)


def test_words_without_rival() -> None:
    """
    前のモデルの無い問いにも出る文に, 前のモデルのことを書かないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert HELD_ITEMS.format(3) == (
        "この問題のデータに、評価用に取り分けた 3 件が入っています。学習に使った"
        "データでは、正しく測れません。"
    )
    assert UNREAD_DATA == (
        "この問題のデータの場所が分からないか、読めないので、評価用の行が入っている"
        "かを確かめられません。入ったまま学習したモデルは、その評価では正しく比べら"
        "れません。問題の設定で、データを確かめてください。"
    )


@pytest.mark.parametrize("how", ["gone", "detached"])
def test_reason_told_once(refilling: Refilling, how: str) -> None:
    """
    問いの記録に書いた, 評価に使う行を除けない理由を, 同じデータの知らせと, 次の記録に繰
    り返さず, 数の違う理由は知らせることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    how: str
        行を取り分けたモデルが無い訳 (消したか, 問題を問いから外したか)

    Returns
    ----------
    None
    """
    second = refilling.walk(None)
    path = refilling.problems[second]["data"]["source"]
    names, *rows = read_table(path)
    # 5 行は, 後で枝分かれした問いが評価に使う行 (4 行ごとの 2 行目)
    fellow, others = rows[1:20:4], rows[0:16:4]
    kept = [*map(list, sorted(refilling.taken(0))), *fellow, *others]
    write_rows(Path(path), [names, *kept])
    if how == "gone":
        refilling.widening.meter.gone.add("b-1")
    else:
        refilling.edit_question(0, problem=None)
    third = refilling.ready(refilling.go(second, None))
    name = "「解約の引き止め」の評価"
    words = FEW_LEFT.format(name, 9)
    passed = refilling.question(third)["passed"]
    assert passed["left"] == f"{words}{LEFT_IN}"
    assert refilling.left_in(third) == [100]
    assert refilling.held(third)["unsure"] is None
    # 知らせには出さなくても, 除けないことは断るときに伝える
    refused = refilling.take(third, 409)["detail"]
    assert refused == f"{words}{LEFT_IN}"
    # 渡したものと違うデータでは, 同じ文でも知らせる
    data = Path(refilling.problems[third]["data"]["source"])
    names, *rows = read_table(str(data))
    write_rows(data, [names, *reversed(rows)])
    told = refilling.held(third)
    assert (told["replaced"], told["unsure"]) == (True, f"{words}{LEFT_IN}")
    write_rows(data, [names, *rows])
    assert refilling.held(third)["unsure"] is None
    if how == "detached":
        refilling.edit_question(0, problem=PROBLEM)
        refilling.widening.meter.gone.add("b-1")

    refilling.turns["b-4"] = 1
    refilling.show(1)
    asked = {"text": "枝分かれ", "kind": "usable", **refilling.chosen("new")}
    done = refilling.answer(conclusion=None, next_question=asked)
    branch = refilling.ready(done)
    refilling.go(branch, "new", "その次")
    # 後から取り分けた評価の理由は, まだ書いていないので知らせる
    unsure = UNSURE_HELD.format("「枝分かれ」の評価", 70)
    found = refilling.held(third)
    assert (found["rows"], found["unsure"]) == (5, f"{unsure}{LEFT_IN}")
    refilling.take(third)
    assert refilling.left_in(third) == [100, 0]
    passed = refilling.question(third)["passed"]
    assert passed["left"] == f"{words}{unsure}{LEFT_IN}"
    assert passed["dropped_rows"] == 5
    fewer = FEW_LEFT.format(name, 4)
    assert refilling.held(third)["unsure"] == f"{fewer}{LEFT_IN}"


def test_unsaid() -> None:
    """
    問いの記録に同じ文があると言い切れる理由だけを省くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    few = FEW_LEFT.format("評価「A」", 4)
    lost = LOST_REST.reason
    said = left_text([lost, few], ROWS)
    assert unsaid([few, lost], said) == []
    assert unsaid([few], None) == [few]
    # 残りの数か, 評価の名前が違う
    for other in (
        FEW_LEFT.format("評価「A」", 3),
        FEW_LEFT.format("評価「AB」", 4),
        FEW_LEFT.format("「A」", 4),
    ):
        assert unsaid([few, other], said) == [other]
    # 長くて, 理由の途中で切ってある
    cut = left_text(["長" * 1940, few], ROWS)
    assert few not in cut
    assert unsaid([few], cut) == [few]


def test_moved_to_dropped(refilling: Refilling) -> None:
    """
    別のものを測ると選んだ問いの評価を, 除いて渡した行の評価に直したら, その行で測って
    から答えることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk("new")
    refilling.go(second, None, next_question=None)
    branch = refilling.branch()
    assert refilling.left_in(branch) == [0, 0]
    (theme,) = refilling.themes()
    refilling.edit_question(-1, evaluation=theme["evaluations"][1]["id"])
    view = refilling.call("GET", f"/problems/{branch}/answer")
    assert (view["measures"], view["rows"]) == (True, 75)
    assert refilling.measured(branch)["measurement"] is not None
