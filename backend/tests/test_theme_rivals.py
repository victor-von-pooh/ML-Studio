"""
何も学ばなくても出せる答えよりはっきり良いときだけ, 「使ってよい」と答えることのテスト
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
from ml_quest.conclusion import (
    BEATS_SIMPLE,
    BEHIND_CURRENT,
    GUARD_MISSED,
    SIMPLE_REACHED,
)
from test_measure_reviews import Reviewing
from test_measures import HELD, NEW_BUNDLE, hits_of

from ml_studio.theme_reports import (
    ADD_GUARD,
    EVEN_SIMPLE,
    FULL_RECALL,
    RAISE_GUARD,
    SIMPLE_LATER,
    UNKNOWN_SIMPLE,
    UNLINED,
)
from ml_studio.theme_rivals import ALWAYS_NAME, NO_RIVAL, Edge, harder

# テストの代わりの推論の段階が測る, 簡単なやり方の名前
SIMPLE = "常に「no」を返すモデル"

# 正解が当たりの行. 評価の行の 5 行に 2 行
ACTUAL = [int(index % 5 < 2) for index in range(HELD)]


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Reviewing]:
    """
    一時ディレクトリを保存場所にした, 2 つ目の答えを決める人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Reviewing
        利用者
    """
    answers = Reviewing(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def look(
    answers: Reviewing, problem: str, line: Optional[float]
) -> tuple[Any, str]:
    """
    先に選んでおく答えと, 答えの下書きの文を読む関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    problem: str
        問題の識別子
    line: Optional[float]
        使ってよい線

    Returns
    ----------
    found: tuple[Any, str]
        答えの値と文
    """
    draft = answers.measured(problem, line=line)["draft"]

    return draft["verdict"], str(draft["answer"])


@pytest.mark.parametrize(
    ("right", "simple", "verdict", "words"),
    [
        (80, 50, "good", None),
        # 線には届いていても, 差は 3 行だけ
        (60, 57, "unclear", EVEN_SIMPLE.format(SIMPLE)),
        (62, 62, "unclear", SIMPLE_REACHED),
    ],
)
def test_simple(
    answers: Reviewing,
    right: int,
    simple: int,
    verdict: str,
    words: Optional[str],
) -> None:
    """
    線に届いていても, 簡単なやり方よりはっきり良くなければ「条件付き」にし, 1 つ
    目の問いでも次の問いでも同じにすることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    right: int
        モデルが当てた行の数
    simple: int
        簡単なやり方が当てた行の数
    verdict: str
        先に選んでおくはずの答え
    words: Optional[str]
        答えの理由に足すはずの文. 足さなければ None

    Returns
    ----------
    None
    """
    hits = answers.meter.hits
    hits.update({"simple": hits_of(simple), NEW_BUNDLE: hits_of(right)})
    hits["b-1"] = hits_of(right)
    problem = answers.start()
    second = look(answers, problem, 0.5)
    # 線を直したときは, 測り直さずに同じ決まりで答えを求め直す
    again = answers.measured(problem, line=0.51, reuse=True)["draft"]
    assert (again["verdict"], len(answers.meter.asked)) == (verdict, 1)
    for found, text in (second, (again["verdict"], again["answer"])):
        assert found == verdict
        assert "ただし" not in text if words is None else words in text


def test_not_compared(answers: Reviewing) -> None:
    """
    簡単なやり方と比べられなければ「条件付き」にし, 比べられるようになったら戻る
    ことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.unpaired = True
    verdict, words = look(answers, problem, 0.7)
    assert verdict == "unclear"
    assert UNKNOWN_SIMPLE.format(SIMPLE_LATER) in words
    answers.meter.unpaired = False
    assert look(answers, problem, 0.7)[0] == "good"


@pytest.mark.parametrize(
    ("right", "line", "verdict", "words"),
    [
        (90, 0.6, "good", None),
        # 正解の当たりは 4 割なので, いつも当たりを返しても 0.400 になる
        (90, 0.3, "unclear", SIMPLE_REACHED),
        (46, 0.2, "unclear", EVEN_SIMPLE.format(ALWAYS_NAME)),
    ],
)
def test_precision(
    answers: Reviewing,
    right: int,
    line: float,
    verdict: str,
    words: Optional[str],
) -> None:
    """
    precision では, いつも当たりを返すやり方と比べることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    right: int
        モデルが当てた行の数
    line: float
        使ってよい線
    verdict: str
        先に選んでおくはずの答え
    words: Optional[str]
        答えの理由に足すはずの文. 足さなければ None

    Returns
    ----------
    None
    """
    answers.meter.actual = ACTUAL
    # 一番多い種類は外れなので, 当たりとは一度も予測しない
    answers.meter.hits["simple"] = [1 - actual for actual in ACTUAL]
    answers.meter.hits[NEW_BUNDLE] = hits_of(right)
    problem = answers.start({"name": "precision", "better": "higher"})
    found = answers.measured(problem, line=line)
    assert found["draft"]["verdict"] == verdict
    text = found["draft"]["answer"]
    assert "ただし" not in text if words is None else words in text
    simple = found["report"]["rows"][-1]
    assert (simple["name"], simple["value"]) == (
        f"簡単なやり方（{ALWAYS_NAME}）",
        "0.400",
    )


def test_recall(answers: Reviewing) -> None:
    """
    recall だけでは「使ってよい」と言わず, precision の守る線を足すと言えることを
    確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    answers.meter.actual = ACTUAL
    answers.meter.hits["simple"] = [1 - actual for actual in ACTUAL]
    answers.meter.hits[NEW_BUNDLE] = hits_of(90)
    problem = answers.start({"name": "recall", "better": "higher"})
    verdict, words = look(answers, problem, 0.5)
    assert verdict == "unclear"
    advice = FULL_RECALL.format("recall", ADD_GUARD.format("precision"))
    assert advice in words
    assert len(answers.meter.asked) == 1
    # 線が無くても, 表に出る相手より良いとは言わない
    seen = answers.measured(problem)
    assert seen["draft"]["verdict"] == "unclear"
    assert seen["draft"]["answer"].startswith(UNLINED + advice)
    assert BEATS_SIMPLE not in seen["draft"]["answer"]
    assert seen["report"]["rows"][-1]["value"] == "1.000"

    for line, found in ((0.35, "unclear"), (0.6, "good")):
        theme = answers.draft(problem)["theme"]
        guard = {"name": "precision", "better": "higher", "line": line}
        answers.edit_evaluation(theme, guards=[guard])
        verdict, words = look(answers, problem, 0.5)
        assert verdict == found
        step = RAISE_GUARD.format("precision")
        raised = FULL_RECALL.format("recall", step)
        assert (raised in words) is (found == "unclear")


@pytest.mark.parametrize(
    ("guard", "verdict", "words"),
    [
        ({"name": "recall", "line": 0.3}, "good", None),
        # 当たりの 40 行のうち 28 行を当てたので, 0.6 を守れているかは言えない
        ({"name": "recall", "line": 0.6}, None, "守る線 (recall)"),
        ({"name": "recall", "line": 0.95}, "bad", GUARD_MISSED[:3]),
        # いつも当たりを返すと, 4 割しか当たらない
        ({"name": "accuracy", "line": 0.55}, "unclear", NO_RIVAL),
    ],
)
def test_precision_guard(
    answers: Reviewing,
    guard: dict[str, Any],
    verdict: Optional[str],
    words: Optional[str],
) -> None:
    """
    precision で線に届いていても, 守る線を守れているかがはっきりしなければ「使っ
    てよい」と言わないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    guard: dict[str, Any]
        守る線
    verdict: Optional[str]
        先に選んでおくはずの答え. 言い切れなければ None
    words: Optional[str]
        答えか, 言い切れない理由に入るはずの文. 無ければ None

    Returns
    ----------
    None
    """
    answers.meter.actual = ACTUAL
    answers.meter.hits["simple"] = [1 - actual for actual in ACTUAL]
    answers.meter.hits[NEW_BUNDLE] = hits_of(70)
    problem = answers.start({"name": "precision", "better": "higher"})
    theme = answers.draft(problem)["theme"]
    answers.edit_evaluation(theme, guards=[{**guard, "better": "higher"}])
    found = answers.measured(problem, line=0.45)
    assert found["draft"]["verdict"] == verdict
    undecided = found["undecided"] or {"next": ""}
    text = found["draft"]["answer"] + undecided["next"]
    assert "ただし" not in text if words is None else words in text


def test_behind_current(answers: Reviewing) -> None:
    """
    今のやり方のほうがはっきり良くても答えは変えずに限界に残し, 線が無ければ今の
    やり方より良いだけでは「使ってよい」と言わないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    hits = answers.meter.hits
    hits["current"] = hits_of(95)
    problem = answers.start()
    found = answers.measured(problem, line=0.7)
    assert found["draft"]["verdict"] == "good"
    assert BEHIND_CURRENT in found["draft"]["limits"]
    assert BEHIND_CURRENT in found["cautions"]

    hits["current"] = hits_of(60)
    found = answers.measured(problem, line=0.7)
    assert BEHIND_CURRENT not in found["draft"]["limits"]
    assert look(answers, problem, None)[0] == "good"
    # 今のやり方より良くても, 簡単なやり方と変わらない
    hits["simple"] = hits_of(78)
    verdict, words = look(answers, problem, None)
    assert verdict == "unclear" and "ただし" in words


def test_harder() -> None:
    """
    比べる相手のうち, 値の良いほうを選ぶことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """

    def edge(value: Optional[float], better: str = "higher") -> Edge:
        return Edge(
            "reached", {"metrics": [{"value": value, "better": better}]}
        )

    alone, empty = Edge(None), edge(None)
    high, low = edge(0.6), edge(0.4)
    assert harder(alone, low) is low and harder(low, alone) is low
    assert harder(empty, low) is low
    assert harder(high, low) is high and harder(low, high) is high
    few, many = edge(0.4, "lower"), edge(0.6, "lower")
    assert harder(many, few) is few and harder(few, many) is few
