"""
損得で行動を決める問題で, 項目が良くなっても得が減ったら, 新しいモデルが良いと言い切ら
ないことのテスト
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
from ml_quest.conclusion import BETTER, OTHER_GUARD_MISSED
from test_measures import NEW_BUNDLE, SELECT, TRIAGE, Hits, Measuring
from test_reports import reply_of

from ml_studio.theme_gains import row_amounts
from ml_studio.theme_reports import SPLIT_CHOICE, careful_reply

# 測る項目
PRECISION = {"name": "precision", "better": "higher"}
RECALL = {"name": "recall", "better": "higher"}

# 評価に使う行と, そのうちの当たりの行の数. 当たりの行を先に並べる
TOTAL, POSITIVE = 600, 96

# 前のモデルが行動した行と, そのうちの当たりの数
BEFORE = (377, 82)

# 損得の単位
YEN = {**SELECT, "unit": "円"}


def acted_hits(acted: int, right: int) -> Hits:
    """
    行動した行の数から, 行ごとの当たりを作る関数

    Parameters
    ----------
    acted: int
        行動した行の数
    right: int
        行動した行のうち, 当たりの数

    Returns
    ----------
    hits: Hits
        TOTAL 行の当たり. 外れの行は, 行動しなければ当たり
    """
    wrong = acted - right
    positives = [int(index < right) for index in range(POSITIVE)]
    negatives = [int(index >= wrong) for index in range(TOTAL - POSITIVE)]

    return [*positives, *negatives]


class Gaining(Measuring):
    """当たりと答える行を損得で決めたモデルを, 前のモデルと比べる人"""

    def compare(
        self,
        acted: tuple[int, int],
        metric: dict[str, str] = PRECISION,
        before: tuple[int, int] = BEFORE,
        **asked: Any,
    ) -> tuple[str, dict[str, Any]]:
        """
        2 つのモデルを同じ行で測って, 答えの下書きを読む関数

        Parameters
        ----------
        acted: tuple[int, int]
            新しいモデルが行動した行と, そのうちの当たりの数
        metric: dict[str, str] = PRECISION
            測る項目
        before: tuple[int, int] = BEFORE
            前のモデルの acted
        **asked: Any
            測るときに送る項目

        Returns
        ----------
        found: tuple[str, dict[str, Any]]
            2 つ目の問題の識別子と, 応答の JSON
        """
        self.meter.actual = [int(index < POSITIVE) for index in range(TOTAL)]
        self.meter.hits = {
            "b-1": acted_hits(*before),
            NEW_BUNDLE: acted_hits(*acted),
            "simple": acted_hits(0, 0),
        }
        problem = self.start(metric)

        return problem, self.measured(problem, **asked)


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Gaining]:
    """
    一時ディレクトリを保存場所にした, 得を比べる人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Gaining
        利用者
    """
    answers = Gaining(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


@pytest.mark.parametrize("metric", [PRECISION, RECALL])
def test_more_gain(answers: Gaining, metric: dict[str, str]) -> None:
    """
    得が増えたことを見出しと下書きと根拠に書き, 項目の差が無くても分かることを確かめ
    る関数

    Parameters
    ----------
    answers: Gaining
        利用者
    metric: dict[str, str]
        測る項目

    Returns
    ----------
    None
    """
    answers.meter.decision = YEN
    _, found = answers.compare((243, 82), metric)
    # 外れの 134 行に行動しなくなったので, 134 × 1,000 ÷ 600
    words = "得は、測った 1 行あたり 223 円増えました（差の幅は "
    draft = found["draft"]
    assert words in found["report"]["headline"]
    assert words in draft["answer"]
    assert words in draft["evidence"][0]["text"]
    assert found["improved"] is (metric is PRECISION)
    assert found["loses_gain"] is False


def test_less_gain(answers: Gaining) -> None:
    """
    確率を 0.3 倍にして行動を減らしただけのモデルを, precision が上がっても良いと言い
    切らず, どちらを選ぶかを人が決められることを確かめる関数

    Parameters
    ----------
    answers: Gaining
        利用者

    Returns
    ----------
    None
    """
    answers.meter.decision = YEN
    problem, found = answers.compare((46, 32), kind="choose")
    text = found["draft"]["answer"]
    assert text.startswith(SPLIT_CHOICE)
    assert "precision が 0.478 高くなりました（" in text
    assert "一方で、得は、測った 1 行あたり 48 円減りました。" in text
    assert "減ったとはまだ言えません" in text
    assert "新しいモデルを選びます" not in text
    assert (found["improved"], found["loses_gain"]) == (False, True)
    assert found["undecided"] is None
    names = ["新しいモデル", "前のモデル"]
    answers.decide(problem, None, found, kind="choose", compare=names)

    usable = answers.measured(problem, line=0.2)
    assert "良くなりました" not in usable["draft"]["answer"]
    assert (usable["improved"], usable["loses_gain"]) == (False, True)


def test_clear_loss(answers: Gaining) -> None:
    """
    得がはっきり減ったときは, 差の幅を小さい端から書くことを確かめる関数

    Parameters
    ----------
    answers: Gaining
        利用者

    Returns
    ----------
    None
    """
    answers.meter.decision = YEN
    _, found = answers.compare((24, 20), kind="choose")
    text = found["draft"]["answer"]
    assert text.startswith(SPLIT_CHOICE)
    assert (
        "一方で、得は、測った 1 行あたり 156 円減りました（差の幅は " in text
    )
    assert "まだ言えません" not in text


@pytest.mark.parametrize(
    ("reason", "chosen"),
    [
        (BETTER, "split"),
        # 前のモデルが守る線を割っていれば, 得が減っても戻せない
        (OTHER_GUARD_MISSED.format(name="recall"), "first"),
    ],
)
def test_guard(reason: str, chosen: str) -> None:
    """
    得が減ったときに人へ任せるのは, 測る項目で新しいモデルを選んだときだけにすることを
    確かめる関数

    Parameters
    ----------
    reason: str
        推論の段階が新しいモデルを選んだ理由
    chosen: str
        「どれにするか」の答え

    Returns
    ----------
    None
    """
    answer = {
        "kind": "choose",
        "answer": "first",
        "reasons": [reason],
        "missing": [],
        "limits": [],
    }
    careful = careful_reply(reply_of(answer=answer, gain={"value": -48.0}))
    assert careful["answer"]["answer"] == chosen


@pytest.mark.parametrize(
    ("decision", "acted", "before"),
    [
        # 損得で決めていない
        (None, (46, 32), BEFORE),
        # 損得が列の名前で, 行ごとに違う
        ({**YEN, "value": "契約額"}, (46, 32), BEFORE),
        # どちらも行動しない
        (YEN, (0, 0), (0, 0)),
    ],
)
def test_no_gain(
    answers: Gaining,
    decision: Optional[dict[str, Any]],
    acted: tuple[int, int],
    before: tuple[int, int],
) -> None:
    """
    得を求められなければ, 何も足さないことを確かめる関数

    Parameters
    ----------
    answers: Gaining
        利用者
    decision: Optional[dict[str, Any]]
        答えを決めた損得
    acted: tuple[int, int]
        新しいモデルが行動した行と, そのうちの当たりの数
    before: tuple[int, int]
        前のモデルの acted

    Returns
    ----------
    None
    """
    answers.meter.decision = decision
    _, found = answers.compare(acted, before=before, kind="choose")
    assert "得は" not in found["draft"]["answer"]
    assert found["loses_gain"] is False
    assert found["improved"] is (acted != before)


@pytest.mark.parametrize(
    ("decision", "amounts"),
    [
        (SELECT, (6200.0, -1000.0)),
        (TRIAGE, (40.0, -10.0)),
        ({**SELECT, "cost": "費用"}, None),
        ({**TRIAGE, "miss_cost": "損害額"}, None),
        ({}, None),
    ],
)
def test_row_amounts(
    decision: dict[str, Any], amounts: Optional[tuple[float, float]]
) -> None:
    """
    当たりと外れの行に行動したときの得を確かめる関数

    Parameters
    ----------
    decision: dict[str, Any]
        測った結果に残っている損得
    amounts: Optional[tuple[float, float]]
        当たりと外れの得

    Returns
    ----------
    None
    """
    assert row_amounts(decision) == amounts
