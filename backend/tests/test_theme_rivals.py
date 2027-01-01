"""
何も学ばなくても出せる答えよりはっきり良いときだけ, 「使ってよい」と答えることのテスト
"""

import asyncio
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Optional

import ml_quest
import pytest
from ml_quest.conclusion import (
    BEATS_SIMPLE,
    BEHIND_CURRENT,
    GUARD_MISSED,
    REACHED,
    SIMPLE_BEATS_CURRENT,
    SIMPLE_NEAR,
    SIMPLE_NEAR_CURRENT,
    SIMPLE_REACHED,
    SIMPLE_UNSURE,
    WIDE_DIFFERENCE,
)
from test_measure_reviews import Reviewing
from test_measures import HELD, NEW_BUNDLE, hits_of

from ml_studio.stages import StageError
from ml_studio.theme_reports import (
    ADD_GUARD,
    EVEN_SIMPLE,
    FULL_RECALL,
    RAISE_GUARD,
    SIMPLE_LATER,
    SIMPLE_NEXT,
    UNKNOWN_SIMPLE,
    UNLINED,
)
from ml_studio.theme_rivals import (
    ALWAYS_NAME,
    CHANCE_NAME,
    NO_RIVAL,
    Edge,
    current_gap,
    harder,
    with_edge,
)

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
        (80, 48, "good", None),
        # 線には届いていても, 差は 3 行だけ
        (60, 57, "unclear", EVEN_SIMPLE.format(SIMPLE)),
        (62, 62, "unclear", SIMPLE_REACHED),
        # 簡単なやり方の値は線に届いているが, 幅は線をまたいでいる
        (80, 52, "unclear", SIMPLE_NEAR),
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
        (90, 0.38, "unclear", SIMPLE_NEAR),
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
    recall だけでは「使ってよい」と言わず, precision のしきい値を足すと言えることを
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
    assert seen["draft"]["answer"].startswith(f"{UNLINED}また、{advice}")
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
        ({"name": "recall", "line": 0.6}, None, "しきい値 (recall)"),
        ({"name": "recall", "line": 0.95}, "bad", GUARD_MISSED[:3]),
        # いつも当たりを返すと 4 割しか当たらないので, 比べる相手から外れる
        ({"name": "accuracy", "line": 0.55}, "good", None),
    ],
)
def test_precision_guard(
    answers: Reviewing,
    guard: dict[str, Any],
    verdict: Optional[str],
    words: Optional[str],
) -> None:
    """
    precision で線に届いていても, しきい値を守れているかがはっきりしなければ「使っ
    てよい」と言わないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    guard: dict[str, Any]
        しきい値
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


@pytest.mark.parametrize(
    ("right", "line", "guard", "verdict", "words", "rival"),
    [
        # いつも外れと答えても 0.880 になるが, 当たりは 1 つも見つからない
        ((7, 87), 0.8, 0.15, "good", None, (ALWAYS_NAME, "0.120")),
        # でたらめに 3 割を当たりと答えたのと変わらないモデル
        (
            (4, 62),
            0.5,
            0.1,
            "unclear",
            EVEN_SIMPLE.format(CHANCE_NAME),
            (CHANCE_NAME, "0.652"),
        ),
    ],
)
def test_broken_guard(
    answers: Reviewing,
    right: tuple[int, int],
    line: float,
    guard: float,
    verdict: str,
    words: Optional[str],
    rival: tuple[str, str],
) -> None:
    """
    当たりが少ない表で, しきい値を守れない「いつも外れ」を比べる相手から外し, でた
    らめに当たりを混ぜたモデルは「使ってよい」と言わないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    right: tuple[int, int]
        モデルが当てた行の数. 正解が当たりの 12 行と, 外れの 88 行の順
    line: float
        accuracy の使ってよい線
    guard: float
        recall のしきい値
    verdict: str
        先に選んでおくはずの答え
    words: Optional[str]
        答えの理由に足すはずの文. 足さなければ None
    rival: tuple[str, str]
        表に出るはずの簡単なやり方の名前と値

    Returns
    ----------
    None
    """
    actual = [int(index < 12) for index in range(HELD)]
    answers.meter.actual = actual
    answers.meter.hits["simple"] = [1 - one for one in actual]
    answers.meter.hits[NEW_BUNDLE] = [
        int(index < right[0] or 12 <= index < 12 + right[1])
        for index in range(HELD)
    ]
    problem = answers.start()
    theme = answers.draft(problem)["theme"]
    guards = [{"name": "recall", "better": "higher", "line": guard}]
    answers.edit_evaluation(theme, guards=guards)
    seen = answers.measured(problem, line=line)
    # 線を直して答えを求め直しても同じ
    again = answers.measured(problem, line=line - 0.01, reuse=True)
    for found in (seen, again):
        text = found["draft"]["answer"]
        assert found["draft"]["verdict"] == verdict
        assert "ただし" not in text if words is None else words in text
        row = found["report"]["rows"][-1]
        assert (row["name"], row["value"]) == (
            f"簡単なやり方（{rival[0]}）",
            rival[1],
        )


def test_no_rival(answers: Reviewing) -> None:
    """
    しきい値を守れるやり方が 1 つも無ければ, 比べる相手がいないことを表に出し, 線
    に届けば「使ってよい」と答えることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    theme = answers.draft(problem)["theme"]
    # (テストの代わりの段階は, 割合でない項目も当たりの数で測る)
    guards = [{"name": "pass_rate", "better": "higher", "line": 0.65}]
    answers.edit_evaluation(theme, guards=guards)
    seen = answers.measured(problem, line=0.6)
    assert seen["draft"]["verdict"] == "good"
    row = seen["report"]["rows"][-1]
    assert (row["value"], row["note"]) == (None, NO_RIVAL)
    lined = answers.measured(problem, reuse=True)["draft"]
    assert lined["verdict"] == "unclear"
    assert lined["answer"].startswith(UNLINED)


@pytest.mark.parametrize(
    ("right", "verdict", "words"),
    [(90, "unclear", BEATS_SIMPLE), (46, None, WIDE_DIFFERENCE)],
)
def test_unlined_precision(
    answers: Reviewing, right: int, verdict: Optional[str], words: str
) -> None:
    """
    precision で線を書かなくても, 表に出る簡単なやり方と比べて答えることを確かめ
    る関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    right: int
        モデルが当てた行の数
    verdict: Optional[str]
        先に選んでおくはずの答え. 言い切れなければ None
    words: str
        答えか, 言い切れない理由に入るはずの文

    Returns
    ----------
    None
    """
    answers.meter.actual = ACTUAL
    answers.meter.hits["simple"] = [1 - actual for actual in ACTUAL]
    answers.meter.hits[NEW_BUNDLE] = hits_of(right)
    problem = answers.start({"name": "precision", "better": "higher"})
    seen = answers.measured(problem)
    assert seen["draft"]["verdict"] == verdict
    undecided = seen["undecided"] or {"reason": "", "next": ""}
    assert words in "".join(
        [seen["draft"]["answer"], undecided["reason"], undecided["next"]]
    )


def test_recall_of_many(answers: Reviewing) -> None:
    """
    当たりのほうが多い表でも, いつも当たりを返すやり方に recall で負けたことを理
    由に「使えない」とは答えず, precision のしきい値を勧めることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    actual = [1 - one for one in ACTUAL]
    answers.meter.actual = answers.meter.hits["simple"] = actual
    problem = answers.start({"name": "recall", "better": "higher"})
    advice = FULL_RECALL.format("recall", ADD_GUARD.format("precision"))
    unlined = answers.measured(problem)["draft"]
    assert unlined["verdict"] == "unclear"
    assert unlined["answer"].startswith(f"{UNLINED}また、{advice}")
    verdict, words = look(answers, problem, 0.5)
    assert verdict == "unclear"
    assert words.startswith(f"{REACHED}ただし、{advice}")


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


@pytest.mark.parametrize(
    ("current", "verdict", "words", "limited"),
    [
        # 今のやり方の precision は 0.22, 0.38, 0.45, 0.67. いつも当たりを返す
        # やり方は 0.4
        (30, "unclear", SIMPLE_BEATS_CURRENT, False),
        (48, "unclear", SIMPLE_NEAR_CURRENT, False),
        (55, "good", None, True),
        (75, "good", None, False),
    ],
)
def test_rival_beats_current(
    answers: Reviewing,
    current: int,
    verdict: str,
    words: Optional[str],
    limited: bool,
) -> None:
    """
    線が無いとき, 替えた相手の値が今のやり方より良ければ条件付きにし, 線があれば答
    えが変わらないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    current: int
        今のやり方が当てた行の数
    verdict: str
        先に選んでおくはずの答え
    words: Optional[str]
        答えの理由に足すはずの文. 足さなければ None
    limited: bool
        はっきりしないことを限界に残すはずか

    Returns
    ----------
    None
    """
    answers.meter.actual = ACTUAL
    answers.meter.hits["simple"] = [1 - actual for actual in ACTUAL]
    answers.meter.hits["current"] = hits_of(current)
    answers.meter.hits[NEW_BUNDLE] = hits_of(HELD)
    problem = answers.start({"name": "precision", "better": "higher"})
    found = answers.measured(problem)["draft"]
    assert found["verdict"] == verdict
    assert (SIMPLE_UNSURE in found["limits"]) == limited
    if words is None:
        assert "ただし" not in found["answer"]
    else:
        assert words + SIMPLE_NEXT[words] in found["answer"]

    # 線を決めていれば, 今のやり方では決めない
    assert look(answers, problem, 0.7)[0] == "good"


def rows_of(
    name: str, hits: Sequence[int], better: str = "higher"
) -> dict[str, Any]:
    """
    当たった割合を測った結果を作る関数

    Parameters
    ----------
    name: str
        結果の番号
    hits: Sequence[int]
        行ごとの当たり
    better: str = "higher"
        測る項目の向き

    Returns
    ----------
    found: dict[str, Any]
        ml_quest.measured の値に, 番号を足したもの
    """
    evaluation = {
        "id": "e",
        "method": "fixed",
        "metric": {"name": "accuracy", "better": better},
        "guards": [],
    }
    rows = [
        {"id": str(index), "values": {"accuracy": [hit, 1]}}
        for index, hit in enumerate(hits)
    ]
    subject = {"kind": "simple", "name": name}
    found = ml_quest.measured(
        evaluation, subject, rows, "行", "2026-11-03T10:00:00+09:00", "1"
    )

    return {**found, "id": name}


def test_current_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    替えた相手と今のやり方を, モデルを測った行だけで比べ, 比べられなければ理由を残
    すことを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        pytest が用意する差し替え

    Returns
    ----------
    None
    """

    class Stage:
        """番号から測った結果を返す, 推論の段階の代わり"""

        def __init__(self, *found: dict[str, Any]) -> None:
            self.found = {f"/measurements/{one['id']}": one for one in found}

        async def get(self, stage: str, path: str) -> Any:
            if path not in self.found:
                raise StageError("ありません", 404)
            return self.found[path]

    # モデルが学習に使った後半の行では, 今のやり方のほうが良い
    model = rows_of("model", [1] * 50)
    rival = rows_of("rival", [1] * 40 + [0] * 60)
    current = rows_of("current", [0] * 45 + [1] * 55)
    reply = {
        "measurement": {"id": "model"},
        "current": {"measurement": {"id": "current"}},
    }

    def gap_of(*found: dict[str, Any], asked: Any = reply) -> Any:
        """比べた結果を読む関数"""
        stage: Any = Stage(*found)
        other = found[1] if len(found) > 1 else {"id": "rival"}
        # 期間で測った相手には, 1 件ごとの数が付いていない
        for one in (other, {"id": other["id"]}):
            value = asyncio.run(current_gap(stage, asked, one))
        return value

    good = {"side": "reached", "better": True, "reason": None}
    assert gap_of(model, rival, current) == good
    low = [
        rows_of(
            one["id"],
            [int(item["values"]["accuracy"][0]) for item in one["items"]],
            "lower",
        )
        for one in (model, rival, current)
    ]
    assert gap_of(*low) == {**good, "side": "missed", "better": False}
    same = rows_of("rival", [0] * 45 + [1] * 5)
    assert gap_of(model, same, current)["better"] is False

    # 比べた後の返事には, 1 件ごとの数を残さない
    async def hardest(*asked: Any) -> Edge:
        """替える相手を返す関数"""
        return Edge("reached", rival)

    monkeypatch.setattr("ml_studio.theme_rivals.hardest_edge", hardest)
    stage: Any = Stage(model, rival, current)
    added = asyncio.run(with_edge(stage, reply, "", {}, 1.0))
    assert added["edge"]["current"] == good and added["edge"]["replaced"]
    assert added["simple"]["measurement"]["id"] == "rival"
    assert "items" not in added["simple"]["measurement"]

    # 測っていなければ何も言わず, 読めないか, 同じ行が無ければ, 分からないと残す
    assert gap_of(model, rival, asked={**reply, "current": None}) is None
    unknown = {"side": None, "better": None, "reason": None}
    assert gap_of(model, rival) == unknown
    apart = {**current, "items": current["items"][50:]}
    found = gap_of(model, rival, apart)
    assert found["better"] is None and found["reason"]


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
