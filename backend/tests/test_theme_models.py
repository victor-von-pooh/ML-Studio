"""次の問いに引き継ぐモデルを選び, 次の問いがそのモデルから始まることのテスト"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from ml_quest import MEASURE_METHOD_NAMES
from test_answers import CONCLUSION, PROBLEM, RESULT, RUN, brief
from test_measures import Hits, Measuring, hits_of, sent_evidence
from test_theme_rows import read_rows, write_rows

from ml_studio.theme_models import CHANGED_PREVIOUS, NO_NEW, NO_PREVIOUS
from ml_studio.theme_records import (
    FORMAT_VERSION,
    Theme,
    ancestors,
    previous_question,
)
from ml_studio.theme_rows import NO_RESULT, OTHER_METHOD
from ml_studio.theme_store import THEME_FILE

# 問いの順の番号から, その問いの問題で作ったモデルの, 当たった行の数
RIGHT = {1: 60, 2: 80, 3: 82, 4: 84, 5: 86}


class Carrying(Measuring):
    """答えを確定するたびに, 次の問いに引き継ぐモデルを選ぶ人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        # 問いの順の, 問題の識別子
        self.asked_problems = [PROBLEM]
        for number, right in RIGHT.items():
            self.meter.hits[f"b-{number}"] = hits_of(right)

    def solve(self, done: dict[str, Any]) -> str:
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
        problem = str(done["next"]["problem"])
        self.asked_problems.append(problem)
        self.show(len(self.asked_problems))

        return problem

    def show(self, number: int) -> None:
        """
        推論の段階が返す結果を, 渡した順の問いの問題のものにする関数

        Parameters
        ----------
        number: int
            問いの順の番号 (1 から)

        Returns
        ----------
        None
        """
        self.solved = self.asked_problems[number - 1]
        result = f"result-of-{number}"
        self.results = [
            brief("good", **({} if number == 1 else {"id": result}))
        ]
        self.bundles[result] = f"b-{number}"

    def begin(self) -> str:
        """
        1 つ目の問いに答え, 2 つ目の問いの問題で推論まで済ませる関数

        Parameters
        ----------
        None

        Returns
        ----------
        problem: str
            2 つ目の問題の識別子
        """
        metric = {"name": "accuracy", "better": "higher"}
        evaluation = {**self.draft()["draft"]["evaluation"], "metric": metric}
        problem = self.solve(self.answer(evaluation=evaluation))

        return problem

    def settle(
        self,
        problem: str,
        carries: Optional[str],
        status: int = 201,
        following: Optional[str] = "さらに良くなるか",
        previous: Optional[str] = None,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        測った結果を見て, 引き継ぐモデルを選んで答えを確定する関数

        Parameters
        ----------
        problem: str
            問題の識別子
        carries: Optional[str]
            次の問いに引き継ぐモデル. 送らなければ None
        status: int = 201
            返るはずの状態の数
        following: Optional[str] = "さらに良くなるか"
            次の問いの文. 足さなければ None
        previous: Optional[str] = None
            見ていた前のモデルの推論の結果. None なら, 今の画面に出ているもの
        **extra: Any
            上書きする答えの項目

        Returns
        ----------
        done: dict[str, Any]
            応答の JSON
        """
        seen, model = self.measured(problem), self.draft(problem)["previous"]
        question = self.question(problem)
        asked = {"text": following, "kind": "usable"}
        done = self.answer(
            problem,
            status,
            question={"text": question["text"], "kind": question["kind"]},
            conclusion={
                **CONCLUSION,
                "evidence": sent_evidence(seen),
                **({} if carries is None else {"carries": carries}),
                **extra,
            },
            next_question=asked if following else None,
            measurement=seen["measurement"],
            previous=previous or (model and model["result"]),
        )

        return done

    def follow(
        self, problem: str, previous: Optional[str], status: int = 201
    ) -> dict[str, Any]:
        """
        前に確定した答えのまま, 次の問いだけを足す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        previous: Optional[str]
            次の問いに引き継ぐと見ていた前のモデルの推論の結果. 新しいモデルを
            引き継ぐと見ていれば None
        status: int = 201
            返るはずの状態の数

        Returns
        ----------
        done: dict[str, Any]
            応答の JSON
        """
        question = self.question(problem)
        done = self.answer(
            problem,
            status,
            question={"text": question["text"], "kind": question["kind"]},
            conclusion=None,
            next_question={"text": "別の条件ではどうか", "kind": "usable"},
            previous=previous,
        )

        return done

    def question(self, problem: str) -> dict[str, Any]:
        """
        問題の付いた問いを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        question: dict[str, Any]
            テーマの中の問い
        """
        (theme,) = self.themes()
        question = next(
            item
            for item in theme["questions"]
            if item["problem"] and item["problem"]["id"] == problem
        )

        return dict(question)

    def rival(self, problem: str) -> Optional[str]:
        """
        渡した問題で, 前のモデルとして測ったものを返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        bundle: Optional[str]
            推論の段階に頼んだ, 前のモデルの推論パッケージ
        """
        assert self.measured(problem)["reason"] is None
        bundle: Optional[str] = self.meter.asked[-1][1].get("other_bundle")

        return bundle

    def keep(self, problem: str, status: int = 200) -> None:
        """
        見直しの印の付いた問いを「このままでよい」とする関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        None
        """
        (theme,) = self.themes()
        path = (
            f"/themes/{theme['id']}/questions/{self.question(problem)['id']}"
        )
        body = {"revision": theme["revision"]}
        self.call("POST", f"{path}/kept", body, status)

    def edit(self, problem: str, **extra: Any) -> None:
        """
        問題の付いた問いの項目を直す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        **extra: Any
            上書きする項目

        Returns
        ----------
        None
        """
        (theme,) = self.themes()
        question = self.question(problem)
        keys = ("text", "kind", "evaluation", "line", "margin", "compare")
        body = {key: question[key] for key in (*keys, "premises")}
        self.call(
            "PUT",
            f"/themes/{theme['id']}/questions/{question['id']}",
            {
                **body,
                "problem": problem,
                "revision": theme["revision"],
                **extra,
            },
        )

    def learn_again(self, number: int, pick: str) -> None:
        """
        1 つ目か 2 つ目の問題でモデルを学習し直し, そのモデルで答えを確定し直す関数

        Parameters
        ----------
        number: int
            問いの順の番号
        pick: str
            2 つ目の問いの答えで, 次の問いに引き継ぐと選ぶモデル

        Returns
        ----------
        None
        """
        self.show(number)
        made = {"id": "result-again", "created_at": "2999-01-01T00:00:00Z"}
        self.results = [brief("good", **made)]
        self.bundles["result-again"] = "b-5"
        answer = "長く学習し直した答え"
        if number == 1:
            evidence = {"kind": "result", "id": made["id"], "problem": PROBLEM}
            self.answer(
                conclusion={
                    **CONCLUSION,
                    "answer": answer,
                    "evidence": [evidence],
                },
                next_question=None,
            )
            self.show(2)
        second = self.asked_problems[1]
        self.settle(second, pick, following=None, answer=answer)

    def forget(self) -> None:
        """
        テーマの記録を, 引き継いだモデルを問いに残していなかった形に戻す関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        (theme,) = self.themes()
        path = self.directory / theme["id"] / THEME_FILE
        record = yaml.safe_load(path.read_text(encoding="utf-8"))
        record["format_version"] = 7
        for question in record["questions"]:
            del question["inherited"], question["uncarried_settings"]
        text = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
        path.write_text(text, encoding="utf-8")

    def delete(self, problem: str) -> None:
        """
        問題を消す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        None
        """
        del self.problems[problem]


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Carrying]:
    """
    一時ディレクトリを保存場所にした, 引き継ぐモデルを選ぶ人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Carrying
        利用者
    """
    answers = Carrying(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


@pytest.mark.parametrize(
    "pick, number, run",
    [("previous", 1, RUN), ("new", 2, "def456abc123/2026-11-02/09-00-00")],
)
def test_carry_chosen_model(
    answers: Carrying, pick: str, number: int, run: str
) -> None:
    """
    次の問題に引き継ぐモデルの定義が, 選んだほうのモデルを学習した実験のものになること
    を確かめる関数

    Parameters
    ----------
    answers: Carrying
        引き継ぐモデルを選ぶ人
    pick: str
        引き継ぐと選んだモデル
    number: int
        そのモデルを作った問いの順の番号
    run: str
        そのモデルを学習した実験

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.jobs["result-of-2"] = "def456abc123"
    third = answers.solve(answers.settle(problem, pick))
    assert answers.modeled[-1] == {
        "path": answers.file_of(third),
        "previous": answers.file_of(answers.asked_problems[number - 1]),
        "run": run,
    }
    assert answers.trained[-1] == answers.modeled[-1]
    assert answers.link(third)["uncarried"] is False


def test_carry_previous(answers: Carrying) -> None:
    """
    前のモデルを引き継ぐと選ぶと, それが答えと一緒に残り, 次の問いは前のモデル
    を作った問題から始まり, 前のモデルと比べることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    # 1 つ目の問いには, 選べる前のモデルが無い
    first = answers.draft()
    assert (first["previous"], first["reverted"]) == (None, False)

    problem = answers.begin()
    seen = answers.draft(problem)
    assert seen["previous"] == {
        "id": PROBLEM,
        "name": "解約の引き止め",
        "result": "result-1",
    }
    assert seen["reverted"] is False
    before = answers.themes()[0]["evaluations"]

    done = answers.settle(problem, "previous")
    second = done["theme"]["questions"][1]
    assert second["conclusions"][0]["carried"] == {
        "pick": "previous",
        "problem": {"id": PROBLEM, "name": "解約の引き止め", "missing": False},
        "result": "result-1",
    }
    # 根拠は, 答えた問いの新しいモデルのまま
    assert second["conclusions"][0]["evidence"][1]["id"] == "result-of-2"
    path = answers.directory / done["theme"]["id"] / THEME_FILE
    written = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert written["format_version"] == FORMAT_VERSION
    kept = written["questions"][1]["conclusions"][0]["carried"]
    assert kept == {
        "pick": "previous",
        "problem": PROBLEM,
        "result": "result-1",
    }

    third = answers.solve(done)
    assert answers.problems[third]["source"] == PROBLEM
    # 分析の手順も, 引き継ぐモデルを作った問題のもの
    assert answers.carried[-1] == {
        "path": answers.file_of(third),
        "previous": answers.file_of(PROBLEM),
    }
    assert answers.rival(third) == "b-1"
    seen = answers.draft(third)
    assert seen["previous"] == {
        "id": PROBLEM,
        "name": "解約の引き止め",
        "result": "result-1",
    }

    # 評価に使う行と, 除いて渡した行は, どちらを選んでも変わらない
    assert done["theme"]["evaluations"] == before
    passed = [item["passed"] for item in done["theme"]["questions"][1:]]
    assert passed[0] == passed[1] and passed[0]["reason"] is None
    assert answers.data_of(third) == answers.data_of(problem)


@pytest.mark.parametrize(
    ("picks", "number"),
    [
        (["new"], 2),
        ([None], 2),
        (["previous", "previous"], 1),
        (["previous", "new"], 3),
        (["new", "previous"], 2),
        (["new", "new"], 3),
        (["previous", "previous", "previous"], 1),
        (["new", "previous", "previous"], 2),
    ],
)
def test_carry_chain(
    answers: Carrying, picks: list[Optional[str]], number: int
) -> None:
    """
    問いが続いても, 最後に選んだモデルまでたどって比べ, そのモデルを作った問題
    から次の問題を作ることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    picks: list[Optional[str]]
        2 つ目の問いから順に, 引き継ぐと選んだモデル. 送らなければ None
    number: int
        次の問いの前のモデルを作った問いの, 順の番号

    Returns
    ----------
    None
    """
    problem = answers.begin()
    for index, pick in enumerate(picks):
        done = answers.settle(problem, pick, following=f"{index} 回目")
        problem = answers.solve(done)
    chosen = answers.asked_problems[number - 1]
    assert answers.problems[problem]["source"] == chosen
    assert answers.rival(problem) == f"b-{number}"
    assert answers.draft(problem)["previous"]["id"] == chosen


def describe(
    answers: Carrying, problem: str, following: Optional[str]
) -> dict[str, Any]:
    """
    モデルを作らずに, 「どうなっているか」の問いの答えを確定する関数

    Parameters
    ----------
    answers: Carrying
        利用者
    problem: str
        推論の結果が無い問題の識別子
    following: Optional[str]
        次の問いの文. 足さなければ None

    Returns
    ----------
    done: dict[str, Any]
        応答の JSON
    """
    asked = {"text": following, "kind": "usable"}
    done = answers.answer(
        problem,
        question={"text": "どの行で外すか", "kind": "describe"},
        conclusion={"answer": "回数の少ない会員で外す"},
        next_question=asked if following else None,
    )

    return done


@pytest.mark.parametrize("count", [1, 3])
def test_through_describe(answers: Carrying, count: int) -> None:
    """
    モデルを作らずに答えた問いをいくつ挟んでも, 一番近い前のモデルと, 同じ評価用の行で
    比べ, そのモデルを作った問題のデータ, 分析の手順, 学習の設定から次の問題が始まる
    ことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    count: int
        挟む問いの数

    Returns
    ----------
    None
    """
    metric = {"name": "accuracy", "better": "higher"}
    evaluation = {**answers.draft()["draft"]["evaluation"], "metric": metric}
    done = answers.answer(evaluation=evaluation)
    before = done["theme"]["evaluations"]
    for number in range(count):
        middle = done["next"]["problem"]
        done = describe(answers, middle, f"{number} 回目")
    problem = answers.solve(done)

    seen = answers.draft(problem)
    assert seen["previous"] == {
        "id": PROBLEM,
        "name": "解約の引き止め",
        "result": RESULT,
    }
    assert seen["compares"] is True
    assert answers.rival(problem) == "b-1"
    asked = answers.meter.asked[-1][1]
    (held,) = before
    assert asked["evaluation"]["data"]["source"] == held["data"]["source"]

    assert answers.problems[problem]["source"] == PROBLEM
    files = {
        "path": answers.file_of(problem),
        "previous": answers.file_of(PROBLEM),
    }
    assert answers.carried[-1] == files
    assert answers.modeled[-1] == {**files, "run": RUN}
    assert answers.trained[-1] == {**files, "run": RUN}

    # 評価用の行は, 替わらず, 次の問題の学習にも入らない
    assert done["theme"]["evaluations"] == before
    question = answers.question(problem)
    assert question["passed"]["reason"] is None
    digest = held["set_aside"]["evaluation_digest"]
    assert question["passed"]["evaluation_digest"] == digest
    rows = answers.data_of(problem)
    kept = read_rows(held["data"]["source"])
    assert len(kept) > 0
    assert not [row for row in rows if row in kept]


def test_nearest_question() -> None:
    """
    前提が 2 つに分かれていても近い順にさかのぼり, 2 つの道から着く問いは近いほうに 1 度
    だけ入れ, 一番近いモデルの問いを選ぶことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stamp = "2026-12-01T09:00:00+09:00"
    evaluation = {
        "id": "eye",
        "name": "見た目",
        "metric": {"name": "accuracy", "better": "higher"},
        "method": "human",
    }

    def ask(name: str, premises: str, model: bool) -> dict[str, Any]:
        evidence = [{"kind": "result", "id": name, "problem": PROBLEM}]
        return {
            "id": name,
            "text": name,
            "kind": "describe",
            "evaluation": "eye",
            "premises": [
                {"question": item, "conclusion": 1} for item in premises
            ],
            "conclusions": [
                {
                    "answer": "分かった",
                    "evidence": evidence if model else [],
                    "basis": {
                        "question": {"text": name},
                        "evaluation": evaluation,
                    },
                    "version": 1,
                    "confirmed_at": stamp,
                }
            ],
        }

    # f の前提は d と c. d の先の b にもモデルがあるが, c のほうが近い
    theme = Theme.model_validate(
        {
            "id": "9e87269bcb77",
            "goal": "外れを減らす",
            "created_at": stamp,
            "updated_at": stamp,
            "evaluations": [evaluation],
            "questions": [
                ask("a", "", True),
                ask("b", "a", True),
                ask("c", "a", True),
                ask("d", "b", False),
                ask("f", "dc", False),
            ],
        }
    )
    last = theme.questions[-1]
    assert [item.id for item in ancestors(theme, last)] == ["d", "c", "b", "a"]
    previous = previous_question(theme, last)
    assert previous is not None
    assert previous.id == "c"


def test_shown_source(answers: Carrying) -> None:
    """
    次の問題が始まる元の問題を, 答えを確定する前の画面にもテーマの画面にも返し, 間の
    問題で変えたデータは引き継がないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.answer()["next"]["problem"]
    first = {"id": PROBLEM, "name": "解約の引き止め"}
    assert answers.draft()["origin"] is None
    assert answers.draft(second)["origin"] == first
    path = Path(answers.source).parent / "grown.csv"
    rows = [[*row, "1"] for row in answers.data_of(second)]
    write_rows(path, [["visits", "churn", "age"], *rows])
    answers.problems[second]["data"]["source"] = str(path)

    third = describe(answers, second, "外す行を減らせるか")["next"]["problem"]
    assert answers.problems[third]["source"] == PROBLEM
    assert {len(row) for row in answers.data_of(third)} == {2}
    owner = answers.question(PROBLEM)
    source = {
        "question": owner["id"],
        "problem": {**first, "missing": False},
    }
    assert owner["source"] is None
    assert answers.question(second)["source"] == source
    assert answers.question(third)["source"] == source

    # 元の問題が消えれば, 残っている間の問題から始まる
    answers.delete(PROBLEM)
    left = answers.question(third)["source"]
    assert left["question"] == answers.question(second)["id"]
    assert left["problem"]["id"] == second
    assert answers.question(second)["source"]["problem"]["id"] == third


@pytest.mark.parametrize(
    ("method", "reason"),
    [
        ("human", OTHER_METHOD.format(MEASURE_METHOD_NAMES["human"])),
        (
            "environment",
            OTHER_METHOD.format(MEASURE_METHOD_NAMES["environment"]),
        ),
        ("fixed", NO_RESULT.reason),
    ],
)
def test_other_evaluation(answers: Carrying, method: str, reason: str) -> None:
    """
    間に挟んだ問いで評価を替えても, 前の評価に使う行を次の問題に渡さず, 除いた数を問い
    に残し, 前の評価に戻した次の問いでは同じ行で比べられることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    method: str
        替えた後の評価の測り方
    reason: str
        評価に使う行を取り分けられない理由

    Returns
    ----------
    None
    """
    second = answers.begin()
    (theme,) = answers.themes()
    (held,) = theme["evaluations"]
    options = answers.problems[PROBLEM]["data"]["options"]
    data = {
        "source": answers.file_of(second),
        "loader": "csv",
        "options": options,
    }
    body = {
        "name": "別の評価",
        "metric": {"name": "accuracy", "better": "higher"},
        "method": method,
        "data": data,
    }
    theme = answers.call(
        "POST", f"/themes/{theme['id']}/evaluations", body, 201
    )
    answers.edit(second, evaluation=theme["evaluations"][-1]["id"])
    answers.results = []
    done = describe(answers, second, "別の評価でも良いか")
    third = answers.solve(done)
    kept = read_rows(held["data"]["source"])
    rows = answers.data_of(third)
    assert rows
    assert not [row for row in rows if row in kept]
    passed = answers.question(third)["passed"]
    assert (passed["dropped_rows"], passed["left"]) == (len(kept), None)
    assert passed["reason"] == reason

    answers.edit(third, evaluation=held["id"])
    answers.results = []
    fourth = answers.solve(describe(answers, third, "元の評価ではどうか"))
    passed = answers.question(fourth)["passed"]
    assert (passed["reason"], passed["dropped_rows"]) == (None, None)
    assert answers.data_of(fourth) == rows
    assert answers.rival(fourth) == "b-1"


@pytest.mark.parametrize("again", [False, True])
def test_compared_marks(answers: Carrying, again: bool) -> None:
    """
    間に問いを挟んで比べた相手の答えが変わると, 間の問いを「このままでよい」とした後も,
    比べた問いに見直しの印が残り, その問いを見直すと消えることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    again: bool
        「このままでよい」とする代わりに, 答えを確定し直すか

    Returns
    ----------
    None
    """
    second = answers.answer()["next"]["problem"]
    answers.asked_problems.append(second)
    third = answers.solve(describe(answers, second, "良くなるか"))
    answers.settle(third, None, following=None)

    def marks(problem: str) -> list[str]:
        return [mark["target"] for mark in answers.question(problem)["marks"]]

    first = answers.question(PROBLEM)
    (basis,) = [
        item["basis"] for item in answers.question(third)["conclusions"]
    ]
    assert basis["compared"] == {"question": first["id"], "conclusion": 1}
    assert (marks(second), marks(third)) == ([], [])

    answers.show(1)
    answers.answer(
        conclusion={**CONCLUSION, "answer": "長く学習し直した"},
        next_question=None,
    )
    assert (marks(second), marks(third)) == (["premise"], ["compared"])
    answers.keep(second)
    assert (marks(second), marks(third)) == ([], ["compared"])
    answers.show(3)
    if again:
        answers.settle(third, None, following=None)
    else:
        answers.keep(third)
    assert (marks(second), marks(third)) == ([], [])


def test_nothing_compared(answers: Carrying) -> None:
    """
    モデルを作らずに答えた問いには, さかのぼった先のモデルの答えが変わっても, 比べる相
    手の見直しの印を付けないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.answer()["next"]["problem"]
    answers.asked_problems.append(second)
    third = answers.solve(describe(answers, second, "どの行で外すか"))
    answers.results = []
    describe(answers, third, None)

    answers.show(1)
    answers.answer(
        conclusion={**CONCLUSION, "answer": "長く学習し直した"},
        next_question=None,
    )
    marks = [
        [mark["target"] for mark in answers.question(problem)["marks"]]
        for problem in (second, third)
    ]
    assert marks == [["premise"], []]


def test_older_compared(answers: Carrying) -> None:
    """
    比べる相手を残していない前の版の答えには, その相手の答えが変わっても見直しの印を付
    けず, 開いただけでも付かないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.answer()["next"]["problem"]
    answers.asked_problems.append(second)
    third = answers.solve(describe(answers, second, "良くなるか"))
    answers.settle(third, None, following=None)
    (theme,) = answers.themes()
    path = answers.directory / theme["id"] / THEME_FILE
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["format_version"] = 11
    for question in record["questions"]:
        for conclusion in question["conclusions"]:
            conclusion["basis"].pop("compared", None)
    text = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
    path.write_text(text, encoding="utf-8")
    assert answers.question(third)["marks"] == []

    answers.show(1)
    answers.answer(
        conclusion={**CONCLUSION, "answer": "長く学習し直した"},
        next_question=None,
    )
    assert answers.question(third)["marks"] == []


@pytest.mark.parametrize(("pick", "number"), [("previous", 1), ("new", 2)])
def test_nearest_before_describe(
    answers: Carrying, pick: str, number: int
) -> None:
    """
    モデルを作らない問いを挟むと, その前の問いで次に引き継ぐと選んだモデルと比べ, 次の
    問いでも選び直せることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    pick: str
        2 つ目の問いで引き継ぐと選んだモデル
    number: int
        そのモデルを作った問いの順の番号

    Returns
    ----------
    None
    """
    second = answers.begin()
    done = answers.settle(second, pick)
    done = describe(answers, done["next"]["problem"], "別の条件ではどうか")
    fourth = answers.solve(done)
    chosen = answers.asked_problems[number - 1]
    assert answers.problems[fourth]["source"] == chosen
    assert answers.rival(fourth) == f"b-{number}"

    fifth = answers.solve(answers.settle(fourth, "previous"))
    assert answers.problems[fifth]["source"] == chosen
    assert answers.rival(fifth) == f"b-{number}"


def test_through_unattached(answers: Carrying) -> None:
    """
    問題の付いていない問いを挟んでも, その前のモデルを作った問題から始まり, テーマの
    中の関係のない問題からは始まらないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    answers.begin()
    first = answers.question(PROBLEM)
    path = f"/themes/{answers.themes()[0]['id']}/questions"

    def ask(text: str, before: str) -> str:
        theme = answers.call(
            "POST",
            path,
            {
                "text": text,
                "kind": "describe",
                "evaluation": first["evaluation"],
                "premises": [{"question": before, "conclusion": 1}],
            },
            201,
        )
        return str(theme["questions"][-1]["id"])

    def send(place: str, **body: Any) -> dict[str, Any]:
        revision = answers.themes()[0]["revision"]
        sent = {**body, "revision": revision}
        return dict(answers.call("POST", f"{path}/{place}", sent, 201))

    middle = ask("どの行で外すか", first["id"])
    send(f"{middle}/conclusions", answer="若い会員で外す")
    last = ask("外す行を減らせるか", middle)
    theme = send(f"{last}/problem")
    made = theme["questions"][-1]
    assert answers.problems[made["problem"]["id"]]["source"] == PROBLEM
    assert made["inherited"] == {
        "question": first["id"],
        "problem": PROBLEM,
        "result": RESULT,
    }
    assert made["passed"]["reason"] is None


def test_lost_before_describe(answers: Carrying) -> None:
    """
    さかのぼった先のモデルの問題が消えていれば, 挟んだ問いの問題から次の問題が始まり,
    消えたモデルは引き継がないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.answer()["next"]["problem"]
    answers.delete(PROBLEM)
    done = describe(answers, second, "外す行を減らせるか")
    third = answers.solve(done)
    assert answers.problems[third]["source"] == second
    assert answers.question(third)["inherited"] is None
    assert answers.draft(third)["previous"] is None


@pytest.mark.parametrize("made", [False, True])
def test_lost_problem(answers: Carrying, made: bool) -> None:
    """
    選んだ前のモデルの問題が消えていれば, 選ばなかったときと同じ動きに戻り,
    戻ったことが画面に伝わることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    made: bool
        次の問いの問題を作った後に消すか

    Returns
    ----------
    None
    """
    problem = answers.begin()
    if made:
        third = answers.solve(answers.settle(problem, "previous"))
        answers.delete(PROBLEM)
    else:
        answers.fail = {"make"}
        done = answers.settle(problem, "previous")
        assert done["next"]["problem"] is None
        answers.fail = set()
        answers.delete(PROBLEM)
        (theme,) = answers.themes()
        question = theme["questions"][2]["id"]
        theme = answers.make(theme, question, 201)
        third = theme["questions"][2]["problem"]["id"]
        answers.solve({"next": {"problem": third}})
        assert answers.problems[third]["source"] == problem
    assert answers.rival(third) == "b-2"
    seen = answers.draft(third)
    assert (seen["previous"]["id"], seen["reverted"]) == (problem, True)
    carried = answers.question(problem)["conclusions"][0]["carried"]
    assert carried["problem"]["missing"] is True


def test_lost_new_model(answers: Carrying) -> None:
    """
    新しいモデルを引き継いだ後に, そのモデルの問題が消えても, 選んだ前のモデル
    が消えたとは伝えないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    third = answers.solve(answers.settle(problem, "new"))
    assert answers.draft(third)["previous"]["id"] == problem
    answers.delete(problem)
    seen = answers.draft(third)
    assert (seen["previous"], seen["reverted"]) == (None, False)


@pytest.mark.parametrize(("pick", "number"), [("previous", 1), ("new", 2)])
def test_reselected(answers: Carrying, pick: str, number: int) -> None:
    """
    同じ答えで引き継ぐモデルを選び直して別の問いを足しても, 先に作った問いは始まり
    にしたモデルと比べ続け, 後から足した問いは選び直したモデルと比べることを確かめる
    関数

    どのモデルも同じ列を使うので, 相手が替わっても測れてしまい, 気付けない

    Parameters
    ----------
    answers: Carrying
        利用者
    pick: str
        先に作った問いに引き継ぐと選んだモデル
    number: int
        そのモデルを作った問いの順の番号

    Returns
    ----------
    None
    """
    second = answers.begin()
    third = answers.solve(answers.settle(second, pick))
    started = answers.draft(third)["previous"]
    assert started["id"] == answers.asked_problems[number - 1]
    answers.settle(third, None, following=None)

    answers.show(2)
    other = "new" if pick == "previous" else "previous"
    done = answers.settle(second, other, following="別の条件ではどうか")
    fourth = answers.solve(done)
    chosen = answers.asked_problems[2 - number]
    assert answers.problems[fourth]["source"] == chosen
    assert answers.rival(fourth) == f"b-{3 - number}"

    answers.show(3)
    assert answers.problems[third]["source"] == started["id"]
    assert answers.rival(third) == f"b-{number}"
    assert answers.draft(third)["previous"] == started

    # 前の答えが変わった印は付くが, 測った数は変わらないので, 答えをそのまま残せる.
    # 残すと前提の番号は今の答えのものになるが, 比べる相手は替わらない
    assert answers.question(third)["marks"] != []
    answers.keep(third)
    question = answers.question(third)
    assert question["marks"] == []
    basis = question["kept"]["basis"]["premises"]
    assert [item["conclusion"] for item in basis] == [2]
    assert answers.rival(third) == f"b-{number}"
    assert answers.draft(third)["previous"] == started


@pytest.mark.parametrize(("pick", "number"), [("previous", 1), ("new", 2)])
def test_settings(answers: Carrying, pick: str, number: int) -> None:
    """
    引き継ぐモデルを後から選び直しても, 学習の設定は, 測った相手を学習したものと比べ
    ることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    pick: str
        先に作った問いに引き継ぐと選んだモデル
    number: int
        そのモデルを作った問いの順の番号

    Returns
    ----------
    None
    """
    results = [RESULT, "result-of-2", "result-of-3"]
    for place, result in enumerate(results, 1):
        answers.jobs[result] = f"job-{place}"
        answers.configs[f"job-{place}"] = {"trainer": {"epochs": 10 * place}}
    second = answers.begin()
    third = answers.solve(answers.settle(second, pick))
    answers.show(2)
    other = "new" if pick == "previous" else "previous"
    answers.settle(second, other, following="別の条件ではどうか")

    answers.show(3)
    assert answers.rival(third) == f"b-{number}"
    words = answers.measured(third)["report"]["settings"]
    assert f"（エポック数は {10 * number} から 30）" in words


@pytest.mark.parametrize(("pick", "number"), [("previous", 1), ("new", 2)])
def test_learned_again(answers: Carrying, pick: str, number: int) -> None:
    """
    引き継いだモデルの問題で学習し直して答えを確定し直すと, 次の問いは学習し直した
    モデルと比べ, 前の答えのままでは残せないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    pick: str
        次の問いに引き継ぐと選んだモデル
    number: int
        そのモデルを作った問いの順の番号

    Returns
    ----------
    None
    """
    second = answers.begin()
    third = answers.solve(answers.settle(second, pick))
    answers.settle(third, None, following=None)
    answers.learn_again(number, pick)
    answers.show(3)
    assert answers.rival(third) == "b-5"
    assert answers.draft(third)["previous"]["result"] == "result-again"
    assert answers.question(third)["marks"] != []
    answers.keep(third, 409)


def test_reasked(answers: Carrying) -> None:
    """
    「使えない」と確定した後に良くなったモデルが線をまたいでも, 問い方を「どうなって
    いるか」に替えて確定し直せて, 次の問いがそのモデルと線から始まり, 前の答えは
    そのまま残ることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    answers.meter.hits["b-2"] = hits_of(40)
    text = answers.question(second)["text"]
    lined = {"text": "線に届くか", "kind": "usable", "line": 0.8}

    def confirm(kind: str, status: int = 201, **extra: Any) -> dict[str, Any]:
        line = 0.8 if kind == "usable" else None
        seen = answers.measured(second, kind=kind, line=line)
        body = {
            "question": {"text": text, "kind": kind, "line": 0.8},
            "conclusion": {
                **CONCLUSION,
                "verdict": "bad" if kind == "usable" else None,
                "evidence": sent_evidence(seen),
                "carries": "new" if kind == "describe" else "previous",
            },
            "measurement": seen["measurement"],
            "previous": RESULT,
            "next_question": lined,
            **extra,
        }

        return answers.answer(second, status, **body)

    first = confirm("usable", next_question=None)["theme"]["questions"][1]

    # 同じ問題で学習し直すと, 前より良くなったが線をまたぐ
    answers.results = [
        brief("good", id="result-again", created_at="2999-01-01T00:00:00Z")
    ]
    answers.bundles["result-again"] = "b-5"
    answers.meter.hits["b-5"] = hits_of(78)
    assert answers.measured(second, line=0.8)["undecided"] is not None
    confirm("usable", 400)
    # 前の答えのまま進むと, 確定したときに選んだ前のモデルに戻る
    third = answers.solve(confirm("usable", conclusion=None))
    assert answers.rival(third) == "b-1"

    answers.solved = second
    answers.results = [
        brief("good", id="result-again", created_at="2999-01-01T00:00:00Z")
    ]
    # 答えを確定し直さずに, 問い方だけを替えることはできない
    refused = confirm("describe", 409, conclusion=None)
    assert "問い方は変えられません" in refused["detail"]
    done = confirm("describe")
    question = answers.question(second)
    assert (question["kind"], question["line"]) == ("describe", 0.8)
    before, latest = question["conclusions"]
    assert before == first["conclusions"][0] and before["verdict"] == "bad"
    assert latest["verdict"] is None
    assert latest["carried"]["result"] == "result-again"
    # 前の答えを前提にした問いには, 見直しの印が付く
    assert question["marks"] == []
    assert answers.question(third)["marks"] == [
        {"target": "premise", "id": question["id"]}
    ]
    added = answers.solve(done)
    asked = answers.question(added)
    assert (asked["kind"], asked["line"]) == ("usable", 0.8)
    assert answers.rival(added) == "b-5"

    # 替えられるのは, 分かったことだけを残す「どうなっているか」だけ
    answers.show(2)
    refused = confirm("usable", 409)
    assert "問い方は変えられません" in refused["detail"]


def test_learned_unselected(answers: Carrying) -> None:
    """
    2 つ目の問題で学習し直しても, その答えで前のモデルに選び直していれば, 先に作っ
    た問いの比べる相手は替わらないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    third = answers.solve(answers.settle(second, "new"))
    answers.learn_again(2, "previous")
    answers.show(3)
    assert answers.rival(third) == "b-2"


def test_unmade_question(answers: Carrying) -> None:
    """
    問題をまだ作っていない問いと, 問題が消えて作り直す問いは, 最後に選んだモデル
    から始まり, そのモデルと比べることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    answers.fail = {"make"}
    done = answers.settle(second, "previous")
    assert done["next"]["problem"] is None
    answers.fail = set()
    question = done["theme"]["questions"][2]["id"]
    for pick, number in (("new", 2), ("previous", 1)):
        answers.show(2)
        theme = answers.settle(second, pick, following=None)["theme"]
        theme = answers.make(theme, question, 201)
        third = theme["questions"][2]["problem"]["id"]
        answers.asked_problems[2:] = [third]
        answers.show(3)
        source = answers.asked_problems[number - 1]
        assert answers.problems[third]["source"] == source
        assert answers.rival(third) == f"b-{number}"
        answers.delete(third)


@pytest.mark.parametrize("pick", ["previous", "new"])
def test_lost_started(answers: Carrying, pick: str) -> None:
    """
    引き継ぐモデルを選び直した後に, 先に作った問いに引き継いだモデルの問題が消えた
    とき, 前の問いの新しいモデルに替わったことが画面に伝わり, それも消えていれば,
    選び直したモデルとは黙って比べないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    pick: str
        先に作った問いに引き継ぐと選んだモデル

    Returns
    ----------
    None
    """
    second = answers.begin()
    third = answers.solve(answers.settle(second, pick))
    answers.show(2)
    other = "new" if pick == "previous" else "previous"
    answers.settle(second, other, following=None)
    answers.show(3)
    answers.delete(PROBLEM if pick == "previous" else second)
    seen = answers.draft(third)
    previous = seen["previous"] and seen["previous"]["result"]
    if pick == "previous":
        assert (previous, seen["reverted"]) == ("result-of-2", True)
        assert answers.rival(third) == "b-2"
    else:
        assert (previous, seen["reverted"]) == (None, False)


def test_edited_premises(answers: Carrying) -> None:
    """
    前提を足しても, 引き継いだモデルと比べ続け, 引き継いだ問いを前提から外すと, 残
    した前提のモデルと比べることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    third = answers.solve(answers.settle(second, "new"))
    premises = [
        {"question": answers.question(problem)["id"], "conclusion": 1}
        for problem in (PROBLEM, second)
    ]
    for asked, bundle in ((premises, "b-2"), (premises[:1], "b-1")):
        answers.edit(third, premises=asked)
        assert answers.rival(third) == bundle


def test_moved_premise(answers: Carrying) -> None:
    """
    前提を, 引き継いだ問いから後の問いに替えると, さかのぼれば引き継いだ問いに着いても,
    新しい前提のモデルと比べることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    answers.settle(second, "new", following=None)
    asked = {"text": "別の道ではどうか", "kind": "usable"}
    answers.show(1)
    done = answers.answer(conclusion=None, next_question=asked)
    branch = answers.solve(done)
    assert answers.rival(branch) == "b-1"
    premise = {"question": answers.question(second)["id"], "conclusion": 1}
    answers.edit(branch, premises=[premise])
    assert answers.question(branch)["inherited"] is None
    assert answers.rival(branch) == "b-2"


def test_added_premise(answers: Carrying) -> None:
    """
    間に問いを挟んで引き継いだモデルとは, 間の問いを前提に残していれば, 前提を足しても
    比べ続け, 間の問いを外すと比べないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    done = answers.settle(second, "new")
    middle = done["next"]["problem"]
    last = answers.solve(describe(answers, middle, "外す行を減らせるか"))
    assert answers.rival(last) == "b-2"
    first, between = [
        {"question": answers.question(problem)["id"], "conclusion": 1}
        for problem in (PROBLEM, middle)
    ]
    for asked, bundle in (([first, between], "b-2"), ([first], "b-1")):
        answers.edit(last, premises=asked)
        assert answers.rival(last) == bundle


def test_replaced_previous(answers: Carrying) -> None:
    """
    引き継いだモデルを問いに残していなかった形 (バージョン 7) の記録では, 前の問い
    で最後に選んだモデルと比べることを確かめる関数

    2 つ目の問いの答えを替えて, 3 つ目の問いの前のモデルが替わったとき, 前に確定
    した答えのままなら前に選んだモデルから, 確定し直せば今の前のモデルから, 次の
    問いが始まる

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    third = answers.solve(answers.settle(second, "previous"))
    answers.settle(third, "previous", following=None)
    answers.forget()
    assert answers.rival(third) == "b-1"
    answers.show(2)
    answers.settle(second, "new", following=None)
    answers.show(3)
    seen = answers.draft(third)["previous"]
    assert (seen["id"], seen["result"]) == (second, "result-of-2")
    kept = answers.question(third)["conclusions"][-1]["carried"]
    assert (kept["problem"]["id"], kept["result"]) == (PROBLEM, "result-1")

    # 見ていたものと違うモデルから始まる送り方は, どれも断る
    for previous in ("result-of-2", None):
        refused = answers.follow(third, previous, 409)
        assert refused["detail"] == CHANGED_PREVIOUS
    refused = answers.settle(third, "previous", 409, previous="result-1")
    assert refused["detail"] == CHANGED_PREVIOUS
    assert len(answers.themes()[0]["questions"]) == 3

    fourth = answers.follow(third, "result-1")["next"]["problem"]
    assert answers.problems[fourth]["source"] == PROBLEM
    fifth = answers.settle(third, "previous")["next"]["problem"]
    assert answers.problems[fifth]["source"] == second


def test_deleted_previous(answers: Carrying) -> None:
    """
    3 つ目の問いの答えで選んだ前のモデルの問題が消えたとき, 前の答えのままなら
    3 つ目の問題から始まるので, 消える前の画面からの送り方は断り, 今の前のモデル
    で確定し直せば 2 つ目の問題から始まることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    third = answers.solve(answers.settle(second, "previous"))
    answers.settle(third, "previous", following=None)
    answers.delete(PROBLEM)
    seen = answers.draft(third)
    assert (seen["previous"]["id"], seen["reverted"]) == (second, True)

    refused = answers.follow(third, "result-1", 409)
    assert refused["detail"] == CHANGED_PREVIOUS
    refused = answers.settle(third, "previous", 409, previous="result-1")
    assert refused["detail"] == CHANGED_PREVIOUS

    fourth = answers.follow(third, None)["next"]["problem"]
    assert answers.problems[fourth]["source"] == third
    fifth = answers.settle(third, "previous")["next"]["problem"]
    assert answers.problems[fifth]["source"] == second


def test_refused(answers: Carrying) -> None:
    """
    前のモデルが無いか消えたときと, 新しいモデルが分からないときは, 引き継ぐモデル
    を選んだ答えを断ることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    chosen = {**CONCLUSION, "carries": "previous"}
    assert answers.answer(status=409, conclusion=chosen)["detail"] == (
        NO_PREVIOUS
    )
    assert answers.themes() == []

    problem = answers.begin()
    refused = answers.settle(problem, "other", 422)
    assert refused["detail"].startswith("次の問いに引き継ぐモデルの値が")
    refused = answers.settle(problem, "previous", 400, evidence=[])
    assert refused["detail"] == NO_NEW

    # 前のモデルの問題が消えると, 選べなくなる. 答えは確定できる
    answers.delete(PROBLEM)
    assert answers.draft(problem)["previous"] is None
    refused = answers.settle(problem, "previous", 409)
    assert refused["detail"] == NO_PREVIOUS
    done = answers.settle(problem, None)
    assert done["theme"]["questions"][1]["conclusions"][0]["carried"] is None


def test_confirm_theme(answers: Carrying) -> None:
    """
    テーマの問いの答えだけを確定する API でも, 選んだモデルが残ることを確かめる
    関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    (theme,) = answers.themes()
    body = {
        **CONCLUSION,
        "evidence": sent_evidence(answers.measured(problem)),
        "carries": "previous",
        "revision": theme["revision"],
    }
    path = f"/themes/{theme['id']}/questions/{theme['questions'][1]['id']}"
    refused = answers.call("POST", f"{path}/conclusions", body, 409)
    assert refused["detail"] == CHANGED_PREVIOUS
    body["previous"] = "result-1"
    theme = answers.call("POST", f"{path}/conclusions", body, 201)
    carried = theme["questions"][1]["conclusions"][0]["carried"]
    assert (carried["pick"], carried["result"]) == ("previous", "result-1")


def test_old_record(answers: Carrying) -> None:
    """
    引き継ぐモデルの欄が無い, 1 つ前の形 (バージョン 4) の記録では, 新しいモデル
    を引き継ぎ, 見直しの印が付かないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    third = answers.solve(answers.settle(problem, None))
    (theme,) = answers.themes()
    path = answers.directory / theme["id"] / THEME_FILE
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["format_version"] = 4
    for question in record["questions"]:
        del question["inherited"]
        for conclusion in question["conclusions"]:
            del conclusion["carried"]
    text = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
    path.write_text(text, encoding="utf-8")

    (found,) = answers.themes()
    assert found["broken"] is False
    assert [item["marks"] for item in found["questions"]] == [[], [], []]
    for question in theme["questions"]:
        question["inherited"] = None
    assert found["questions"] == theme["questions"]
    assert answers.rival(third) == "b-2"
    # 読むだけでは書き直さない
    assert path.read_text(encoding="utf-8") == text

    # 新しいモデルを引き継ぐと答え直しても, 引き継ぐモデルは同じなので, 3 つ目
    # の問いに印は付かない. 前のモデルに替えると, 比べる相手が変わるので付く
    answers.show(2)
    done = answers.settle(problem, "new", following=None)
    assert done["theme"]["questions"][2]["marks"] == []
    done = answers.settle(problem, "previous", following=None)
    second = done["theme"]["questions"][1]["id"]
    assert done["theme"]["questions"][2]["marks"] == [
        {"target": "premise", "id": second}
    ]


@pytest.mark.parametrize(
    ("kind", "hits", "improved", "worsened"),
    [
        ("describe", hits_of(80), True, False),
        ("describe", hits_of(62), False, False),
        ("describe", hits_of(40), False, True),
        ("choose", hits_of(80), True, False),
        ("choose", hits_of(40), False, True),
        ("choose", hits_of(60), False, False),
    ],
)
def test_improved(
    answers: Carrying, kind: str, hits: Hits, improved: bool, worsened: bool
) -> None:
    """
    前のモデルから新しいモデルへ替える結果かを, 差の幅と選んだ答えから, 悪くなっ
    たかを, 差の幅から決めることを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    kind: str
        問い方
    hits: Hits
        新しいモデルの当たり
    improved: bool
        替える結果か
    worsened: bool
        悪くなったか

    Returns
    ----------
    None
    """
    problem = answers.begin()
    # 測り終えるまでは決めない
    before = answers.draft(problem)
    assert (before["improved"], before["worsened"]) == (False, False)
    answers.meter.hits["b-2"] = hits
    found = answers.measured(problem, kind=kind)
    assert (found["improved"], found["worsened"]) == (improved, worsened)


@pytest.mark.parametrize(
    ("kind", "improved"),
    [("describe", True), ("choose", False), ("usable", False)],
)
def test_unchecked_model_is_carried(
    answers: Carrying, kind: str, improved: bool
) -> None:
    """
    学習に使った行を見分けられないだけなら, 「どうなっているか」では前のモデルより
    はっきり良いモデルを引き継ぐほうに選び, ほかの問い方では選ばないことを確かめる
    関数

    Parameters
    ----------
    answers: Carrying
        利用者
    kind: str
        問い方
    improved: bool
        求める値

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.meter.unchecked = {"b-2"}
    assert answers.measured(problem, kind=kind)["improved"] is improved


@pytest.mark.parametrize("lost", ["previous", "all"])
def test_not_improved(answers: Carrying, lost: str) -> None:
    """
    前のモデルと比べられなければ, はっきり良いとはみなさないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    lost: str
        前のモデルを測れない, どちらも測れないのどちらか

    Returns
    ----------
    None
    """
    problem = answers.begin()
    if lost == "previous":
        answers.meter.broken = {"b-1": "列が合いません。"}
    else:
        answers.meter.broken = {"b-2": "列が合いません。"}
    assert answers.measured(problem, kind="describe")["improved"] is False
