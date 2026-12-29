"""ほかの評価に使う行も, 後の問題の学習に入らないことのテスト"""

import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import HTTPException
from test_answers import NEXT, PROBLEM, brief
from test_measures import ACCURACY
from test_theme_choices import Choosing, Sorting, held_table, offered
from test_theme_columns import NO_COLUMN, Widening
from test_theme_folders import write_images
from test_theme_open import Opening
from test_theme_rows import read_table, write_rows
from test_themes import premise

from ml_studio.theme_columns import WRITING_PREFIX
from ml_studio.theme_held import (
    LEFT_IN,
    UNKNOWN_HELD,
    UNREAD_HELD,
    UNSURE_HELD,
    Undropped,
    clear_held,
    drop_rows,
)
from ml_studio.theme_records import EvaluationData
from ml_studio.theme_reports import unsure_text
from ml_studio.theme_rows import LOST_REST, data_digest
from ml_studio.theme_separate import NOT_SEPARATED
from ml_studio.theme_store import CHANGED_THEME, THEME_FILE
from ml_studio.theme_units import data_unit, worded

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
        self.show(1)
        self.turns["b-3"] = 1
        asked = {"text": "枝分かれ", "kind": "usable", **self.chosen("new")}
        branch = self.ready(self.answer(conclusion=None, next_question=asked))
        self.show(2)
        self.go(second, None, next_question=None)
        self.show(3)

        return self.ready(self.go(branch, 1, "もう片方の評価"))

    def edit_record(self, edit: Callable[[dict[str, Any]], None]) -> None:
        """
        テーマの記録のファイルを, 直に書き換える関数

        Parameters
        ----------
        edit: Callable[[dict[str, Any]], None]
            記録を直す処理

        Returns
        ----------
        None
        """
        (path,) = self.directory.glob(f"*/{THEME_FILE}")
        record = yaml.safe_load(path.read_text("utf-8"))
        edit(record)
        path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")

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

    def link_first(self, problem: Optional[str]) -> None:
        """
        1 つ目の問いに問題を付けるか, 外す関数

        Parameters
        ----------
        problem: Optional[str]
            付ける問題の識別子. None なら外す

        Returns
        ----------
        None
        """
        (theme,) = self.themes()
        first = theme["questions"][0]
        keys = ("text", "kind", "evaluation", "line", "margin", "premises")
        body = {key: first[key] for key in keys}
        self.call(
            "PUT",
            f"/themes/{theme['id']}/questions/{first['id']}",
            {**body, "problem": problem, "revision": theme["revision"]},
        )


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
        refilling.link_first(None)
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
    refilling.link_first(None)
    found = refilling.held(second)
    assert (found["rows"], found["total"]) == (100, 100)
    assert (found["rest_rows"], found["columns"]) == (300, [])

    refilling.link_first(PROBLEM)
    found = refilling.held(second)
    assert (found["rows"], found["columns"]) == (100, ["calls"])

    refilling.link_first(None)
    refilling.take(second)
    assert refilling.left_in(second) == [0]
    after = refilling.question(second)
    passed = after["passed"]
    assert (passed["evaluation_rows"], passed["rest_rows"]) == (100, 300)
    assert (passed["dropped_rows"], passed["left"]) == (None, None)
    # 足した列の値を評価に使う行に入れられないので, 比べるための記録は残さない
    assert after["separated"] is None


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
    値が変わって見分けられない行のことを, 1 つの文だけで知らせることを確かめる関数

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
            refilling.link_first(None)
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
        left = words if how == "gone" else None
        unsure = left or unsure_text(3)
        found = refilling.held(second)
        assert (found["rows"], found["rest_rows"]) == (97, 303)
        assert (found["reason"], found["unsure"]) == (None, unsure)

        refilling.take(second)
        kept = {row[0] for row in refilling.learned(second)} & held
        assert sorted(kept) == edited
        passed = refilling.question(second)["passed"]
        assert (passed["dropped_rows"], passed["left"]) == (None, left)
        # 問いの記録に残した理由は, 問題のデータの所では繰り返さない
        found = refilling.held(second)
        assert (found["rows"], found["unsure"]) == (
            0,
            None if left else unsure,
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
    refilling.show(1)
    refilling.turns["b-3"] = 1
    asked = {"text": "枝分かれ", "kind": "usable", "evaluation_choice": "new"}
    branch = refilling.ready(
        refilling.answer(conclusion=None, next_question=asked)
    )
    refilling.show(3)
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
        second = refilling.asked_problems[1]
        refilling.delete(second)
        (theme,) = refilling.themes()
        made = refilling.make(theme, theme["questions"][1]["id"], 201)
        again = made["questions"][1]["problem"]["id"]
        refilling.asked_problems[1] = again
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
