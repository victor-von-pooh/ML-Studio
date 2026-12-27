"""次の問いに引き継ぐモデルを選び, 次の問いがそのモデルから始まることのテスト"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from test_answers import CONCLUSION, PROBLEM, RUN, brief
from test_measures import Hits, Measuring, hits_of, sent_evidence

from ml_studio.theme_models import CHANGED_PREVIOUS, NO_NEW, NO_PREVIOUS
from ml_studio.theme_records import FORMAT_VERSION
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


def test_replaced_previous(answers: Carrying) -> None:
    """
    2 つ目の問いの答えを替えて, 3 つ目の問いの前のモデルが替わったとき, 前に確定
    した答えのままなら前に選んだモデルから, 確定し直せば今の前のモデルから, 次の
    問いが始まることを確かめる関数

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
        for conclusion in question["conclusions"]:
            del conclusion["carried"]
    text = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
    path.write_text(text, encoding="utf-8")

    (found,) = answers.themes()
    assert found["broken"] is False
    assert [item["marks"] for item in found["questions"]] == [[], [], []]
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


@pytest.mark.parametrize("lost", ["unchecked", "previous", "all"])
def test_not_improved(answers: Carrying, lost: str) -> None:
    """
    学習に使った行を見分けられないか, 前のモデルと比べられなければ, はっきり良い
    とはみなさないことを確かめる関数

    Parameters
    ----------
    answers: Carrying
        利用者
    lost: str
        見分けられない, 前のモデルを測れない, どちらも測れないのどれか

    Returns
    ----------
    None
    """
    problem = answers.begin()
    if lost == "unchecked":
        answers.meter.unchecked = {"b-2"}
    elif lost == "previous":
        answers.meter.broken = {"b-1": "列が合いません。"}
    else:
        answers.meter.broken = {"b-2": "列が合いません。"}
    assert answers.measured(problem, kind="describe")["improved"] is False
