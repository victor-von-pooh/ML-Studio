"""次の問いで前と違う評価を使い, 前に使った評価に戻ることのテスト"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Optional, Union

import pytest
import yaml
from fastapi import HTTPException
from test_answers import CONCLUSION, PROBLEM
from test_measures import ACCURACY, SECOND, sent_evidence
from test_theme_folders import Folding
from test_theme_open import ASKED, FOUND, Crossing, asked
from test_theme_rows import read_rows, read_table, write_rows
from test_themes import marks, premise

from ml_studio.theme_columns import ProblemRows
from ml_studio.theme_folders import folder_contents
from ml_studio.theme_held import LEFT_IN, Undropped, drop_rows
from ml_studio.theme_records import (
    Evaluation,
    EvaluationData,
    SetAside,
    Theme,
    is_same_evaluation,
    previous_question,
)
from ml_studio.theme_results import is_first
from ml_studio.theme_rows import LOST_REST, UNPASSED, data_digest
from ml_studio.theme_store import (
    ATTACHED_CHOICE,
    CHANGED_THEME,
    DECIDED_EVALUATION,
    FIRST_CHOICE,
    THEME_FILE,
    UNKNOWN_EVALUATION,
)
from ml_studio.theme_ways import eye_evaluation

# 次の問いで測るもの. 前の問いと同じなら None, 別のものなら new, 前に使った評価なら,
# テーマの評価の番号
Choice = Optional[Union[str, int]]


class Choosing(Crossing):
    """次の問いで何を測るかを, 答えを確定するたびに選ぶ人"""

    # 1 つ目と 2 つ目の評価に取り分ける行の数 (データは 400 行)
    counts = (100, 75)

    def chosen(self, choice: Choice) -> dict[str, Any]:
        """
        次の問いを送る項目のうち, 選んだものを作る関数

        Parameters
        ----------
        choice: Choice
            次の問いで測るもの

        Returns
        ----------
        sent: dict[str, Any]
            evaluation_choice. 前の問いと同じなら空
        """
        if choice is None:
            return {}
        if isinstance(choice, int):
            choice = self.themes()[0]["evaluations"][choice]["id"]

        return {"evaluation_choice": choice}

    def go(
        self,
        problem: str,
        choice: Choice,
        text: str = "次はどうか",
        status: int = 201,
        answer: str = "差がまだはっきりしない。",
        **extra: Any,
    ) -> dict[str, Any]:
        """
        測った結果を見て答えを確定し, 選んだものを測る次の問いへ進む関数

        何で測るかの決まっていない問いでは, 下書きの評価で決める

        Parameters
        ----------
        problem: str
            推論まで済ませた問題の識別子
        choice: Choice
            次の問いで測るもの
        text: str = "次はどうか"
            次の問いの文
        status: int = 201
            返るはずの状態の数
        answer: str = "差がまだはっきりしない。"
            答えの文
        **extra: Any
            上書きする項目

        Returns
        ----------
        done: dict[str, Any]
            応答の JSON
        """
        seen = self.draft(problem)
        theme, drafted = seen["theme"], seen["draft"]["evaluation"]
        body = {}
        if theme is None or self.question(problem)["evaluation"] is None:
            body["evaluation"] = {**drafted, "metric": ACCURACY}
        measured = self.measured(problem, **body)
        previous = seen["previous"]

        return self.answer(
            problem,
            status,
            **{
                **body,
                "question": {
                    "text": (
                        self.question(problem)["text"] if theme else "最初"
                    ),
                    "kind": "usable",
                },
                "conclusion": {
                    **CONCLUSION,
                    "answer": answer,
                    "evidence": sent_evidence(measured),
                },
                "next_question": {
                    "text": text,
                    "kind": "usable",
                    **self.chosen(choice),
                },
                "measurement": measured["measurement"],
                "previous": previous and previous["result"],
                **extra,
            },
        )

    def walk(self, *choices: Choice) -> str:
        """
        1 つ目の問いから, 選んだものを測る問題を順に作り, 推論まで済ませる関数

        Parameters
        ----------
        *choices: Choice
            2 つ目の問いから順の, 測るもの

        Returns
        ----------
        problem: str
            最後の問題の識別子
        """
        problem = PROBLEM
        for number, choice in enumerate(choices, start=2):
            done = self.go(problem, choice, f"問い {number}")
            problem = self.ready(done)

        return problem

    def ready(self, done: dict[str, Any]) -> str:
        """
        次の問いの問題で, 推論まで済ませる関数

        Parameters
        ----------
        done: dict[str, Any]
            答えを確定した応答

        Returns
        ----------
        problem: str
            次の問いの問題の識別子
        """
        return self.solve(done)

    def rows_in(self, source: str) -> set[Any]:
        """
        データに入っている行を, 中身で見分けられる形で集める関数

        Parameters
        ----------
        source: str
            データの場所

        Returns
        ----------
        rows: set[Any]
            行
        """
        return {tuple(row) for row in read_rows(source)}

    def learned(self, problem: str) -> set[Any]:
        """
        問題の学習に使うデータの行を集める関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        rows: set[Any]
            行
        """
        return self.rows_in(self.problems[problem]["data"]["source"])

    def taken(self, index: int) -> set[Any]:
        """
        評価に使う行を集める関数

        Parameters
        ----------
        index: int
            テーマの評価の番号

        Returns
        ----------
        rows: set[Any]
            行
        """
        evaluation = self.themes()[0]["evaluations"][index]
        assert evaluation["set_aside"] is not None

        return self.rows_in(evaluation["data"]["source"])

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

    def measured_on(self) -> str:
        """
        最後にモデルを測ったデータの場所を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        source: str
            推論の段階に頼んだ, 評価に使う行のファイル
        """
        return str(self.meter.asked[-1][1]["evaluation"]["data"]["source"])


class Sorting(Choosing, Folding):
    """画像のフォルダの課題で, 次の問いで測るものを選ぶ人"""

    counts = (100, 100)
    # (答えを確定するたびに, 選んだものを測るほうの始め方を使う)
    begin = Folding.begin

    def __init__(self, directory: Path):
        super().__init__(directory)
        self.meter.right["b-4"] = 84
        # 推論パッケージごとの, 評価用に取り分ける画像の番号を 8 で割った余り
        self.cuts = {"b-1": (0, 1), "b-2": (2, 3), "b-3": (4, 5)}
        self.cutting = "b-1"

    async def set_aside(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        推論の段階の代わりに, モデルごとに違う画像を取り分ける関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        body: dict[str, Any]
            source, options, directory

        Returns
        ----------
        found: Any
            Folding.set_aside の値
        """
        self.cutting = bundle

        return await super().set_aside(bundle, body)

    def is_held(self, name: str) -> bool:
        """
        評価用に取り分ける画像かを返す関数

        Parameters
        ----------
        name: str
            画像の場所

        Returns
        ----------
        held: bool
            番号を 8 で割った余りが, モデルごとに決めた 2 つのどちらかなら True
        """
        return int(Path(name).stem) % 8 in self.cuts.get(self.cutting, ())

    def ready(self, done: dict[str, Any]) -> str:
        """
        次の問いの問題のフォルダで学習し, 推論まで済ませる関数

        Parameters
        ----------
        done: dict[str, Any]
            答えを確定した応答

        Returns
        ----------
        problem: str
            次の問いの問題の識別子
        """
        problem = self.solve(done)
        number = len(self.asked_problems)
        bundle = f"b-{number}"
        self.learn(problem, bundle, f"result-of-{number}")
        # 後で評価用に取り分ける画像は, モデルが学習に使っていないもの
        self.cutting = bundle
        self.meter.learned[bundle] = {
            digest
            for name, digest in folder_contents(self.folder(problem)).items()
            if not self.is_held(name)
        }

        return problem

    def rows_in(self, source: str) -> set[Any]:
        """
        フォルダに入っている画像を, 中身の値で集める関数

        Parameters
        ----------
        source: str
            フォルダの場所

        Returns
        ----------
        rows: set[Any]
            画像の中身の値
        """
        return set(folder_contents(Path(source)).values())


@pytest.fixture
def choosing(tmp_path: Path) -> Iterator[Choosing]:
    """
    一時ディレクトリを保存場所にした, 測るものを選ぶ人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    choosing: Choosing
        利用者
    """
    choosing = Choosing(tmp_path / "studio" / "themes")
    with choosing.client:
        yield choosing


@pytest.fixture(params=["table", "folder"])
def switching(
    tmp_path: Path, request: pytest.FixtureRequest
) -> Iterator[Choosing]:
    """
    表の課題と画像のフォルダの課題で, 測るものを選ぶ人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    request: pytest.FixtureRequest
        課題のデータの種類

    Yields
    ----------
    switching: Choosing
        利用者
    """
    made = Choosing if request.param == "table" else Sorting
    switching = made(tmp_path / "studio" / "themes")
    with switching.client:
        yield switching


def numbered(theme: dict[str, Any], found: Optional[str]) -> Optional[int]:
    """
    問いの識別子を, 問いの順の番号にする関数

    Parameters
    ----------
    theme: dict[str, Any]
        テーマ
    found: Optional[str]
        問いの識別子

    Returns
    ----------
    number: Optional[int]
        1 からの番号. 識別子が無ければ None
    """
    ids = [item["id"] for item in theme["questions"]]
    number = None if found is None else ids.index(found) + 1

    return number


def links(theme: dict[str, Any]) -> list[tuple[Optional[int], Optional[int]]]:
    """
    問いごとの, 比べる相手と, 測るものが替わる前の問いの番号を並べる関数

    Parameters
    ----------
    theme: dict[str, Any]
        テーマ

    Returns
    ----------
    found: list[tuple[Optional[int], Optional[int]]]
        問いの順の, compares_with と switched_from の番号
    """
    found = [
        (
            numbered(theme, item["compares_with"]),
            numbered(theme, item["switched_from"]),
        )
        for item in theme["questions"]
    ]

    return found


def offered(
    theme: dict[str, Any], index: int = -1
) -> list[tuple[Union[str, int], Optional[int], Optional[int]]]:
    """
    次の問いで選べるものを, 番号で並べる関数

    Parameters
    ----------
    theme: dict[str, Any]
        テーマ
    index: int = -1
        問いの番号

    Returns
    ----------
    found: list[tuple[Union[str, int], Optional[int], Optional[int]]]
        new か評価の番号と, 比べる相手の問いと, 元の問題の付いた問いの番号
    """
    ids = [item["id"] for item in theme["evaluations"]]
    found = []
    for item in theme["questions"][index]["next_choices"]:
        choice = item["choice"]
        evaluation = None if choice == "new" else choice
        assert item["start"] == {"kind": "carried", "evaluation": evaluation}
        found.append(
            (
                "new" if choice == "new" else ids.index(choice),
                numbered(theme, item["compares_with"]),
                numbered(theme, item["source"]["question"]),
            )
        )

    return found


def test_back_and_forth(switching: Choosing) -> None:
    """
    別のものを測ってから前の評価に戻り, もう一度替えても, 同じ評価のモデルと同じ行で比
    べ, どちらの評価に使う行も, その後の問題のデータに入らないことを確かめる関数

    Parameters
    ----------
    switching: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = switching.walk("new")
    whole, counts = switching.learned(PROBLEM), switching.counts
    first_rows = switching.taken(0)
    # 別のものを測る問いは, 1 つ目の問いと同じ形で, 前の評価に使う行だけを除いてある
    assert (len(whole), len(first_rows)) == (400, counts[0])
    assert switching.learned(second) == whole - first_rows
    assert switching.problems[second]["source"] == PROBLEM
    made = switching.question(second)
    assert (made["evaluation"], made["evaluation_choice"]) == (None, "new")
    assert (made["inherited"], made["start"]) == (None, None)
    assert made["passed"]["dropped_rows"] == 100
    assert {made["passed"][key] for key in ("reason", "left")} == {None}
    seen = switching.draft(second)
    assert (seen["previous"], seen["cautions"]) == (None, [])
    assert [seen[key]["id"] for key in ("origin", "new_origin")] == [
        PROBLEM,
        PROBLEM,
    ]

    # 前の評価に戻ると, 1 つ目のモデルと, 1 つ目の評価の行で比べる
    third = switching.ready(switching.go(second, 0, "問い 3"))
    second_rows = switching.taken(1)
    assert len(second_rows) == counts[1]
    assert not second_rows & first_rows
    theme = switching.themes()[0]
    held = [item["data"]["source"] for item in theme["evaluations"]]
    assert switching.rival(third) == "b-1"
    assert switching.measured_on() == held[0]
    assert switching.problems[third]["source"] == PROBLEM
    made = switching.question(third)
    assert made["evaluation"] == theme["evaluations"][0]["id"]
    assert made["evaluation_choice"] is None
    assert made["inherited"]["problem"] == PROBLEM
    names = ("evaluation_rows", "dropped_rows", "rest_rows", "left")
    left = [*counts, 400 - sum(counts), None]
    assert [made["passed"][key] for key in names] == left
    seen = switching.draft(third)
    assert seen["previous"]["id"] == PROBLEM
    assert [seen[key]["id"] for key in ("origin", "new_origin")] == [
        PROBLEM,
        second,
    ]

    # もう一度替えると, 2 つ目のモデルと, 2 つ目の評価の行で比べる
    fourth = switching.ready(switching.go(third, 1, "問い 4"))
    assert switching.rival(fourth) == "b-2"
    assert switching.measured_on() == held[1]
    assert switching.problems[fourth]["source"] == second
    for problem in (third, fourth):
        assert switching.learned(problem) == whole - first_rows - second_rows

    switching.go(fourth, None, next_question=None)
    (theme,) = switching.themes()
    assert links(theme) == [(None, None), (None, 1), (1, 2), (2, 3)]
    assert marks(theme) == [[]] * 4
    basis = [item["conclusions"][0]["basis"] for item in theme["questions"]]
    compared = [item["compared"] for item in basis]
    assert compared[:2] == [None, None]
    assert compared[2] == premise(theme["questions"][0])
    assert compared[3] == premise(theme["questions"][1])


def test_other_through_open(switching: Choosing) -> None:
    """
    別のものを測ると選んだ後に, 問題を作らずに答えた問いを挟んでも, 次の問いで測るもの
    は決まらず, 前の評価に使う行を渡さないことを確かめる関数

    Parameters
    ----------
    switching: Choosing
        利用者

    Returns
    ----------
    None
    """
    done = switching.go(PROBLEM, "new", with_problem=False)
    theme = done["theme"]
    asked = theme["questions"][-1]
    assert (asked["evaluation"], asked["evaluation_choice"]) == (None, "new")
    carried = {"kind": "carried", "evaluation": None}
    assert asked["start"] == carried
    assert offered(theme) == [(0, 1, 1)]
    theme = switching.reply(theme, {"text": "その次", "kind": "usable"})
    last = theme["questions"][-1]
    assert (last["evaluation_choice"], last["start"]) == ("new", carried)
    assert links(theme) == [(None, None), (None, 1), (None, 1)]
    assert offered(theme) == offered(theme, 1) == [(0, 1, 1)]

    theme = switching.make(theme, last["id"], 201)
    third = switching.ready(
        {"next": {"problem": theme["questions"][-1]["problem"]["id"]}}
    )
    whole, held = switching.learned(PROBLEM), switching.taken(0)
    assert switching.problems[third]["source"] == PROBLEM
    assert held and switching.learned(third) == whole - held
    # 評価の無い問いの答えを確定すると, 1 つ目の問いと同じく新しい評価ができる
    done = switching.go(third, None, "同じものを測る")
    fourth = switching.ready(done)
    evaluations = switching.themes()[0]["evaluations"]
    assert len(evaluations) == 2
    assert switching.question(fourth)["evaluation"] == evaluations[1]["id"]
    assert switching.rival(fourth) == "b-2"
    assert switching.learned(fourth) == whole - held - switching.taken(1)


def test_other_after_same(switching: Choosing) -> None:
    """
    同じものを測る問いは今までどおり前のモデルと比べ, その後で別のものを測る問いは, 一
    番近いモデルの問題から始めて, どのモデルとも比べないことを確かめる関数

    Parameters
    ----------
    switching: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = switching.walk(None)
    assert switching.rival(second) == "b-1"
    third = switching.ready(switching.go(second, "new", "問い 3"))
    assert switching.problems[third]["source"] == second
    assert switching.draft(third)["previous"] is None
    measured = switching.measured(
        third,
        evaluation={
            **switching.draft(third)["draft"]["evaluation"],
            "metric": ACCURACY,
        },
    )
    assert measured["measurement"] and measured["reason"] is None
    assert "other_bundle" not in switching.meter.asked[-1][1]
    (theme,) = switching.themes()
    assert links(theme) == [(None, None), (1, None), (None, 2)]
    whole, held = switching.learned(PROBLEM), switching.taken(0)
    for problem in (second, third):
        assert held and switching.learned(problem) == whole - held


def test_next_choices(choosing: Choosing) -> None:
    """
    次の問いで選べるものと, それを選んだときに比べる相手と問題の元が, 確定した答えだけで
    決まることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    # 評価が 1 つも無ければ, 選ぶものは無い
    theme = choosing.call(
        "POST", "/themes", {"goal": "別のテーマ", "question": ASKED}, 201
    )
    assert theme["questions"][0]["next_choices"] == []
    path = f"/themes/{theme['id']}?revision={theme['revision']}"
    choosing.call("DELETE", path)

    second = choosing.walk(None)
    (theme,) = choosing.themes()
    assert offered(theme, 0) == [("new", None, 1)]
    assert offered(theme, 1) == [("new", None, 1)]
    third = choosing.ready(choosing.go(second, "new", "問い 3"))
    (theme,) = choosing.themes()
    assert offered(theme, 1) == [("new", None, 2)]
    # 何で測るかの決まっていない問題では, さらに別のものも選べる
    assert offered(theme, 2) == [("new", None, 2), (0, 2, 2)]
    done = choosing.go(third, 0, "問い 4")
    theme = done["theme"]
    assert offered(theme, 2) == [("new", None, 3), (0, 2, 2)]
    # 前の評価に戻った問い
    assert offered(theme, 3) == [("new", None, 3), (1, 3, 3)]
    # 枝分かれした先の評価は, 比べる相手が無くても選べる
    assert offered(theme, 0) == [("new", None, 1), (1, None, 1)]


def test_branched_evaluation(choosing: Choosing) -> None:
    """
    1 つの問いから 2 つの別のものを測る問いに分かれ, 片方からもう片方の評価を選んでも,
    3 つの評価に使う行がどれも次の問題に入らず, 比べる相手は無いことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk("new")
    choosing.show(1)
    choosing.turns["b-3"] = 1
    branch = choosing.ready(
        choosing.answer(
            conclusion=None,
            next_question={
                "text": "枝分かれ",
                "kind": "usable",
                "evaluation_choice": "new",
            },
        )
    )
    assert choosing.learned(branch) == choosing.learned(second)
    choosing.show(2)
    choosing.go(second, None, next_question=None)
    choosing.show(3)
    last = choosing.ready(choosing.go(branch, 1, "もう片方の評価"))
    known = [choosing.taken(index) for index in range(3)]
    assert [len(rows) for rows in known] == [100, 75, 75]
    assert len(set().union(*known)) == 250
    whole = choosing.learned(PROBLEM)
    assert choosing.learned(last) == whole.difference(*known)
    made = choosing.question(last)
    assert (made["compares_with"], made["inherited"]) == (None, None)
    counts = ("evaluation_rows", "dropped_rows", "rest_rows", "left")
    assert [made["passed"][key] for key in counts] == [75, 75, 150, None]
    # 評価に使う行は, この問題のデータから取り直さない
    held = len(choosing.asked)
    measured = choosing.measured(last)
    assert measured["measurement"] and len(choosing.asked) == held
    (theme,) = choosing.themes()
    evaluation = theme["evaluations"][1]
    assert choosing.measured_on() == evaluation["data"]["source"]
    assert links(theme)[-1] == (None, 3)
    assert choosing.draft(last)["previous"] is None


def test_moved_premise(choosing: Choosing) -> None:
    """
    前提を直すと, 比べる相手が, 直した後の前提をさかのぼって一番近い, 同じ評価のモデル
    に替わることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    fourth = choosing.walk(None, "new", 0)
    (theme,) = choosing.themes()
    assert links(theme) == [(None, None), (1, None), (None, 2), (2, 3)]
    assert choosing.rival(fourth) == "b-2"
    first, second, third, _ = theme["questions"]

    choosing.edit(fourth, premises=[premise(first)])
    (theme,) = choosing.themes()
    assert links(theme)[-1] == (1, None)
    assert choosing.rival(fourth) == "b-1"
    # 前提を戻しても, 評価の違う問いとは比べない
    choosing.edit(fourth, premises=[premise(third)])
    (theme,) = choosing.themes()
    assert links(theme)[-1] == (2, 3)
    assert choosing.rival(fourth) == "b-2"


def test_same_but_farther(choosing: Choosing) -> None:
    """
    評価が同じで, 比べる相手が一番近いモデルの問いと違うだけなら, 測るものが替わったこ
    とにしないことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    choosing.go(second, None, next_question=None)
    choosing.show(1)
    third = choosing.ready(
        choosing.answer(
            conclusion=None,
            next_question={"text": "1 つ目からもう 1 つ", "kind": "usable"},
        )
    )
    (theme,) = choosing.themes()
    first, between, _ = theme["questions"]
    choosing.edit(third, premises=[premise(between), premise(first)])
    (theme,) = choosing.themes()
    # 問題を作ったときに引き継いだモデルと比べ続ける
    assert theme["questions"][-1]["inherited"]["question"] == first["id"]
    assert links(theme)[-1] == (1, None)
    assert choosing.rival(third) == "b-1"


def test_review_marks(choosing: Choosing) -> None:
    """
    別のものを測った問いを挟んで比べた相手の答えが変わると, 比べた問いに見直しの印が付
    き, 評価の違う問いには比べた相手の印が付かないことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    third = choosing.walk("new", 0)
    choosing.go(third, None, next_question=None)
    assert marks(choosing.themes()[0]) == [[], [], []]
    choosing.show(1)
    choosing.go(PROBLEM, None, answer="見直した答え", next_question=None)
    assert marks(choosing.themes()[0]) == [[], ["premise"], ["compared"]]


def test_refused_choices(choosing: Choosing) -> None:
    """
    選べないものを断ることと, 問題を付けるまでは選び直せることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    asked = {"text": "最初", "kind": "usable", "evaluation_choice": "new"}
    body = {"goal": "目指すこと", "question": asked}
    found = choosing.call("POST", "/themes", body, 400)
    assert found["detail"] == FIRST_CHOICE

    unknown = {"text": "次", "kind": "usable", "evaluation_choice": "0" * 12}
    refused = choosing.go(PROBLEM, None, status=400, next_question=unknown)
    assert refused["detail"] == UNKNOWN_EVALUATION
    assert choosing.themes() == []
    second = choosing.ready(choosing.go(PROBLEM, "new"))
    (theme,) = choosing.themes()
    first, last = theme["questions"]
    used = theme["evaluations"][0]["id"]

    def put(question: dict[str, Any], status: int, **extra: Any) -> Any:
        keys = ("text", "kind", "evaluation", "line", "margin", "premises")
        problem = question["problem"] and question["problem"]["id"]
        return choosing.call(
            "PUT",
            f"/themes/{theme['id']}/questions/{question['id']}",
            {
                **{key: question[key] for key in keys},
                "problem": problem,
                "revision": choosing.themes()[0]["revision"],
                **extra,
            },
            status,
        )

    path = f"/themes/{theme['id']}/questions"
    both = {**ASKED, "evaluation": used, "evaluation_choice": "new"}
    found = choosing.call("POST", path, both, 400)
    assert found["detail"] == DECIDED_EVALUATION
    found = put(first, 400, evaluation_choice="new")
    assert found["detail"] == DECIDED_EVALUATION
    # 問題を付けた後は, 答えを確定するときに決める. 同じものを送り直すのは受け付ける
    for choice in (used, None):
        found = put(last, 409, evaluation_choice=choice)
        assert found["detail"] == ATTACHED_CHOICE
    put(last, 200, evaluation_choice="new")
    assert choosing.question(second)["evaluation_choice"] == "new"

    # 問題を付ける前なら選び直せ, 送らなければ今の値のままで, null で戻る
    added = {**ASKED, "premises": [premise(first)], "evaluation_choice": used}
    theme = choosing.call("POST", path, added, 201)
    for extra, kept in (
        ({}, used),
        ({"evaluation_choice": "new"}, "new"),
        ({"text": "文だけを直す"}, "new"),
        ({"evaluation_choice": None}, None),
        ({"evaluation_choice": used}, used),
    ):
        theme = put(theme["questions"][-1], 200, **extra)
        assert theme["questions"][-1]["evaluation_choice"] == kept
    unread = put(theme["questions"][-1], 400, evaluation_choice="0" * 12)
    assert unread["detail"] == UNKNOWN_EVALUATION

    # 選んである評価は消せない
    theme = choosing.call(
        "POST",
        f"/themes/{theme['id']}/evaluations",
        {"name": "足した評価", "metric": ACCURACY, "method": "human"},
        201,
    )
    extra_id = theme["evaluations"][-1]["id"]
    theme = put(theme["questions"][-1], 200, evaluation_choice=extra_id)
    path = f"/themes/{theme['id']}/evaluations/{extra_id}"
    choosing.call("DELETE", f"{path}?revision={theme['revision']}", None, 409)


def test_asked_again(choosing: Choosing) -> None:
    """
    同じ文の次の問いをもう一度送ると, 選んだものが同じなら今ある問いを返し, 違えば別の
    問いを足すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.ready(choosing.go(PROBLEM, "new"))
    choosing.show(1)

    def again(choice: Choice) -> str:
        done = choosing.answer(
            conclusion=None,
            next_question={
                "text": "次はどうか",
                "kind": "usable",
                **choosing.chosen(choice),
            },
        )
        return str(done["next"]["problem"])

    assert again("new") == second
    other = again(None)
    assert other != second
    assert again(None) == other
    # 答えを確定して新しい評価ができた後も, 同じ問いのまま
    choosing.show(2)
    choosing.go(second, None, next_question=None)
    choosing.show(1)
    assert again("new") == second
    assert again(1) == second
    assert again(0) == other
    assert len(choosing.themes()[0]["questions"]) == 3


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("change", ["gone", "rewritten"])
def test_lost_rest(choosing: Choosing, which: int, change: str) -> None:
    """
    取り分けた残りの行のファイルが消えたか変わっていても, 次の問いへ進め, 除けるものは
    除き, 除けなければ理由を残すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    which: int
        残りの行のファイルを変える評価の番号
    change: str
        ファイルの変え方

    Returns
    ----------
    None
    """
    third = choosing.walk("new", 0)
    first, second = choosing.taken(0), choosing.taken(1)
    whole = choosing.learned(PROBLEM)
    evaluation = choosing.themes()[0]["evaluations"][which]
    rest = Path(evaluation["set_aside"]["rest"]["source"])
    if change == "gone":
        rest.unlink()
    else:
        rest.write_text("member_id,churned\n1,1\n", encoding="utf-8")
    fourth = choosing.ready(choosing.go(third, 1, "問い 4"))
    rows = choosing.learned(fourth)
    assert rows and not rows & first
    passed = choosing.question(fourth)["passed"]
    if which == 0:
        # 元にする 2 つ目の問題のデータには, もう 1 つ目の評価に使う行が無い
        assert rows == whole - first - second
        assert choosing.rival(fourth) == "b-2"
    else:
        # 測る評価の残りの行が無ければ, 今までどおり比べられない理由を残す
        assert passed["reason"] == LOST_REST.reason

    # 1 つ目の問題から作り直すときは, 行の中身で見分けて, 両方とも除く
    choosing.show(1)
    done = choosing.answer(
        conclusion=None,
        next_question={
            "text": "1 つ目からもう 1 つ",
            "kind": "usable",
            "evaluation_choice": "new",
        },
    )
    made = done["theme"]["questions"][-1]
    assert choosing.learned(done["next"]["problem"]) == whole - first - second
    assert (made["passed"]["left"], made["passed"]["dropped_rows"]) == (
        None,
        len(first | second),
    )


def test_lost_held(choosing: Choosing) -> None:
    """
    ほかの評価に使う行のファイルが消えて除けないときも次の問いへ進め, 除けなかったことを
    問いに残すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    third = choosing.walk("new", 0)
    first, second = choosing.taken(0), choosing.taken(1)
    whole = choosing.learned(PROBLEM)
    (theme,) = choosing.themes()
    name = theme["evaluations"][0]["name"]
    held = theme["evaluations"][0]
    for data in (held["data"], held["set_aside"]["rest"]):
        Path(data["source"]).unlink()
    choosing.show(1)
    done = choosing.answer(
        conclusion=None,
        next_question={
            "text": "消えた後",
            "kind": "usable",
            "evaluation_choice": "new",
        },
    )
    made = done["theme"]["questions"][-1]
    # 除けるほうの評価に使う行だけを除く
    assert (
        first and choosing.learned(done["next"]["problem"]) == whole - second
    )
    # 決まった名前の付け方では, 名前にもうかぎがある
    assert name.startswith("「")
    assert made["passed"]["left"] == (
        f"{name}に使う行のファイルが、消えたか変わっているので、この問題のデータから除"
        f"けません。{LEFT_IN}"
    )
    assert made["passed"]["dropped_rows"] == len(second)
    assert choosing.question(third)["evaluation"]


@pytest.mark.parametrize("version", [10, 11, 12, 13])
def test_older_choices(choosing: Choosing, version: int) -> None:
    """
    選び方を持たない版の記録が, 前の問いと同じものを測る問いとして読め, 問題も作れて,
    前のモデルと比べられることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    version: int
        記録の版

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    theme = choosing.go(second, None, with_problem=version > 12)["theme"]
    path = choosing.directory / theme["id"] / THEME_FILE
    record = yaml.safe_load(path.read_text("utf-8"))
    record["format_version"] = version
    for question in record["questions"]:
        del question["evaluation_choice"]
        for past in question["conclusions"] if version < 12 else []:
            del past["basis"]["compared"]
        for past in question["conclusions"] if version < 11 else []:
            for item in past["evidence"]:
                del item["numbers"]
        passed = question["passed"] or {}
        for key in ("dropped_rows", "left", "rest_digest"):
            passed.pop(key, None)
    path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")

    (found,) = choosing.themes()
    assert found["broken"] is False
    assert found["questions"] == theme["questions"]
    assert links(found) == [(None, None), (1, None), (2, None)]
    if version < 13:
        third = choosing.grow(found)
        assert choosing.rival(third) == "b-2"


def test_open_answer(choosing: Choosing) -> None:
    """
    問題の無い問いに答えて次へ進むときも, 測るものを選べることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk("new")
    done = choosing.go(second, None, with_problem=False)
    theme, last = done["theme"], done["theme"]["questions"][-1]
    used = [item["id"] for item in theme["evaluations"]]
    assert last["start"] == {"kind": "carried", "evaluation": used[1]}
    path = f"/themes/{theme['id']}/questions/{last['id']}/answer"
    body = {
        "revision": theme["revision"],
        "question": ASKED,
        "conclusion": FOUND,
        "next_question": {**ASKED, "text": "戻る", **choosing.chosen(0)},
    }
    theme = choosing.call("POST", path, body, 201)["theme"]
    last = theme["questions"][-1]
    assert last["evaluation_choice"] == used[0]
    assert last["start"] == {"kind": "carried", "evaluation": used[0]}
    assert links(theme)[-1] == (1, 2)
    fourth = choosing.grow(theme)
    choosing.show(len(choosing.asked_problems))
    assert choosing.question(fourth)["evaluation"] == used[0]
    assert choosing.rival(fourth) == "b-1"


def test_unmeasured_first(choosing: Choosing) -> None:
    """
    評価に使う行を取り分けずに答えた問いから別のものへ進むときも, 先に前の評価に使う行
    を取り分け, 後で前の評価に戻っても比べられることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    evaluation = {
        **choosing.draft()["draft"]["evaluation"],
        "metric": ACCURACY,
    }
    # 測れない形のモデルの間は, 測らずに答えを確定できる
    choosing.detail = {}
    done = choosing.answer(
        evaluation=evaluation,
        next_question={
            "text": "別のもの",
            "kind": "usable",
            "evaluation_choice": "new",
        },
    )
    choosing.detail = {"output_form": "class"}
    ((bundle, _),) = choosing.asked
    assert (bundle, choosing.meter.asked) == ("b-1", [])
    second = choosing.ready(done)
    whole, held = choosing.learned(PROBLEM), choosing.taken(0)
    assert held and choosing.learned(second) == whole - held
    third = choosing.ready(choosing.go(second, 0, "戻る"))
    assert choosing.rival(third) == "b-1"
    assert choosing.learned(third) == whole - held - choosing.taken(1)


def test_untaken_first(choosing: Choosing) -> None:
    """
    前の評価に使う行を取り分けられなければ, 理由を問いに残して別のものへ進めることを確
    かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """

    async def refuse(_: str, body: dict[str, Any]) -> Any:
        return {"reason": "行が足りません。", "excluded": 0}

    choosing.split = refuse
    evaluation = {
        **choosing.draft()["draft"]["evaluation"],
        "metric": ACCURACY,
    }
    done = choosing.answer(
        evaluation=evaluation,
        next_question={
            "text": "別のもの",
            "kind": "usable",
            "evaluation_choice": "new",
        },
    )
    made = done["theme"]["questions"][-1]
    name = evaluation["name"]
    assert made["passed"]["left"] == (
        f"{name}に使う行を取り分けられなかったので、この問題のデータから除けませんでし"
        f"た。行が足りません。{LEFT_IN}"
    )
    assert made["passed"]["reason"] is None
    second = done["next"]["problem"]
    assert choosing.learned(second) == choosing.learned(PROBLEM)
    # 除けなかったことは, 比べる相手の無い答えの限界にはならない
    choosing.ready(done)
    assert choosing.draft(second)["cautions"] == []


@pytest.mark.parametrize("back", [False, True])
def test_unread_rows(
    choosing: Choosing, monkeypatch: pytest.MonkeyPatch, back: bool
) -> None:
    """
    前の評価に使う行を除いたデータを問題の設定の段階が読めなければ, 丸ごと渡して問題を
    作り, 評価に使う行はこの問題のデータから取り分けられることを確かめる関数

    前の評価に戻る問いでは, 比べられない理由と, ほかの評価に使う行も除けなかった理由を
    両方残す

    Parameters
    ----------
    choosing: Choosing
        利用者
    monkeypatch: pytest.MonkeyPatch
        除いたデータだけを断らせるため
    back: bool
        前の評価に戻る問いか

    Returns
    ----------
    None
    """
    before = choosing.walk("new") if back else PROBLEM
    copied = choosing.copied

    def refuse(
        problem: str, made: str, passed: Optional[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        if passed is not None:
            raise HTTPException(400, "読めないデータ")
        return copied(problem, made, passed)

    monkeypatch.setattr(choosing, "copied", refuse)
    made = choosing.ready(choosing.go(before, 0 if back else "new"))
    assert choosing.learned(made) == choosing.learned(PROBLEM)
    passed = choosing.question(made)["passed"]
    assert passed["left"] == f"{UNPASSED.reason}{LEFT_IN}"
    assert passed["reason"] == (UNPASSED.reason if back else None)
    assert passed["dropped_rows"] is None
    if back:
        return
    choosing.go(made, None, next_question=None)
    assert len(choosing.taken(1)) == 100


def test_changed_meanwhile(choosing: Choosing) -> None:
    """
    問題を作っている間に, 測るものがほかの画面で選び直されたら, 作った問題を付けずに消
    すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    done = choosing.go(PROBLEM, "new", with_problem=False)
    theme, last = done["theme"], done["theme"]["questions"][-1]
    path = choosing.directory / theme["id"] / THEME_FILE

    def reselect() -> None:
        record = yaml.safe_load(path.read_text("utf-8"))
        record["questions"][-1]["evaluation_choice"] = None
        path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")

    choosing.during = reselect
    found = choosing.make(theme, last["id"], 409)
    assert found["detail"] == CHANGED_THEME
    assert list(choosing.problems) == [PROBLEM]
    assert choosing.themes()[0]["questions"][-1]["problem"] is None


def test_widened_between(choosing: Choosing) -> None:
    """
    間の問いで列を足してから評価に使う行を取り分けても, 前の評価に戻ったときに, その行
    と同じ行を全て除き, 除いた数を残すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk("new")
    path = Path(choosing.problems[second]["data"]["source"])
    header, *rows = read_table(str(path))
    write_rows(
        path,
        [[*header, "calls"], *([*row, str(int(row[0]) % 7)] for row in rows)],
    )
    third = choosing.ready(choosing.go(second, 0, "戻る"))
    whole, first = choosing.learned(PROBLEM), choosing.taken(0)
    other = {row[:2] for row in choosing.taken(1)}
    assert len(other) == 75
    assert choosing.learned(third) == whole - first - other
    passed = choosing.question(third)["passed"]
    assert (passed["dropped_rows"], passed["left"]) == (75, None)
    assert choosing.rival(third) == "b-1"


def held_table(
    place: Path, rows: list[list[str]], held: list[list[str]]
) -> tuple[ProblemRows, Evaluation]:
    """
    列を足した後の表と, 列を足す前に取り分けた評価を作る関数

    Parameters
    ----------
    place: Path
        書くフォルダ
    rows: list[list[str]]
        今の表の行
    held: list[list[str]]
        評価に使う行

    Returns
    ----------
    made: tuple[ProblemRows, Evaluation]
        今の表と, 評価. 取り分けた残りの行の表は, もう無い
    """
    options: dict[str, Any] = {"encoding": "utf-8", "sep": ","}
    data = []
    for name, table in (("now", rows), ("held", held)):
        path = place / f"{name}.csv"
        write_rows(path, [["age", "churned"], *table])
        data.append(
            EvaluationData(source=str(path), loader="csv", options=options)
        )
    digests = [data_digest(item.source, item.options) or "" for item in data]
    gone = EvaluationData(
        source=str(place / "gone.csv"), loader="csv", options=options
    )
    evaluation = Evaluation.model_validate(
        {
            "id": "e1",
            "name": "来月の会員",
            "metric": ACCURACY,
            "method": "fixed",
            "data": data[1],
            "set_aside": SetAside(
                problem=PROBLEM,
                original=gone,
                original_digest="0" * 64,
                evaluation_digest=digests[1],
                rest=gone,
                rest_digest="1" * 64,
                evaluation_rows=len(held),
                rest_rows=len(rows),
                excluded_rows=0,
            ),
        }
    )

    return ProblemRows(data[0], digests[0], ("churned",)), evaluation


def test_repeated_rows(tmp_path: Path) -> None:
    """
    評価に使う行と同じ中身の行が何行もあれば, どれが評価に使う行か分からないので全て除
    き, その数を返すことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    rows = [[str(age), str(age % 2)] for age in range(20, 50)]
    held = [rows[3], rows[8]]
    now, evaluation = held_table(tmp_path, [*rows, rows[3], rows[3]], held)
    made = evaluation.set_aside
    assert made is not None
    cleared = drop_rows(now, evaluation, made, tmp_path / "out")
    assert cleared is not None
    assert (cleared.dropped, cleared.rest, cleared.made) == (4, 28, True)
    left = read_rows(cleared.rows.data.source)
    assert left == [row for row in rows if row not in held]

    # 見つからない評価の行は, 値が変わって残っているかもしれない. 除く行が無ければ,
    # 何も書かずに, その数だけを返す
    now, evaluation = held_table(tmp_path, rows, [["99", "1"]])
    made = evaluation.set_aside
    assert made is not None
    cleared = drop_rows(now, evaluation, made, tmp_path / "none")
    assert cleared == (now, len(rows), 0, False, 0, 1)
    assert not (tmp_path / "none").exists()


@pytest.mark.parametrize(("left", "kept"), [(0, True), (9, True), (10, False)])
def test_few_rows_left(tmp_path: Path, left: int, kept: bool) -> None:
    """
    除くと学習できない少なさになるときは, 除かずに理由を返すことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    left: int
        除いた後に残る行の数
    kept: bool
        除かずに渡すはずか

    Returns
    ----------
    None
    """
    rows = [[str(age), str(age % 2)] for age in range(20, 40 + left)]
    now, evaluation = held_table(tmp_path, rows, rows[:20])
    made = evaluation.set_aside
    assert made is not None
    place = tmp_path / "out"
    if not kept:
        cleared = drop_rows(now, evaluation, made, place)
        assert cleared is not None and cleared.rest == left
        return
    with pytest.raises(Undropped) as raised:
        drop_rows(now, evaluation, made, place)
    assert raised.value.words == (
        f"評価「来月の会員」に使う行を除くと、残りが {left} 行になって学習できないの"
        "で、除いていません。"
    )
    assert not place.exists()


def test_same_evaluation() -> None:
    """
    比べる方法を替えた組は同じ評価とみなし, たまたま同じデータを指す別の評価は同じとみ
    なさないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    data = {"source": "/data/churn.csv", "loader": "csv", "options": None}
    base = Evaluation.model_validate(
        {
            "id": "e1",
            "name": "評価",
            "metric": ACCURACY,
            "method": "fixed",
            "data": data,
        }
    )
    taken = SetAside.model_validate(
        {
            "problem": PROBLEM,
            "original": data,
            "original_digest": "0" * 64,
            "evaluation_digest": "1" * 64,
            "rest": data,
            "rest_digest": "2" * 64,
            "evaluation_rows": 3,
            "rest_rows": 9,
            "excluded_rows": 0,
        }
    )
    held = base.model_copy(update={"set_aside": taken})
    # 数字で測る別の評価と, 人の目で見る別の評価
    number = base.model_copy(update={"id": "e2", "name": "別の評価"})
    human = number.model_copy(update={"method": "human"})
    cases = [
        (base, eye_evaluation(base), True),
        (held, eye_evaluation(held), True),
        (base, number, False),
        (held, number, False),
        (held, held.model_copy(update={"id": "e2"}), False),
        (base, human, False),
        (held, human, False),
        (held, eye_evaluation(base), False),
    ]
    for first, second, same in cases:
        theme = Theme.model_validate(
            {
                "id": "t1",
                "goal": "目指すこと",
                "created_at": "2026-12-01T09:00:00+09:00",
                "updated_at": "2026-12-01T09:00:00+09:00",
                "evaluations": [first.model_dump(), second.model_dump()],
                "questions": [
                    asked(1, None, first.id, PROBLEM, PROBLEM).model_dump(),
                    asked(2, 1, second.id, SECOND).model_dump(),
                ],
            }
        )
        last = theme.questions[1]
        found = previous_question(theme, last)
        assert is_same_evaluation(theme, last, first.id) is same
        assert is_first(theme, last) is not same
        assert (found is not None) is same
