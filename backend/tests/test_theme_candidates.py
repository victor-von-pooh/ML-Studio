import random
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import ml_quest
import pytest
from fastapi import FastAPI
from ml_quest.measurement import T_POINTS, beta_share, rate_ends
from ml_quest.verdict import SIGNIFICANCE
from test_answers import CONCLUSION, PROBLEM, brief
from test_measures import (
    ACCURACY,
    HELD,
    SECOND,
    Hits,
    Measuring,
    hits_of,
    sent_evidence,
)
from test_theme_first import RIVAL_WORDS

from ml_studio import theme_candidates
from ml_studio.answer_api import CHANGED_RESULT
from ml_studio.theme_candidates import (
    AHEAD,
    APART,
    CLEAR,
    EVEN,
    KEEPERS,
    LATE,
    MAX_MODELS,
    MORE_ROWS,
    NAME_CHARS,
    OTHER_ITEMS,
    OTHER_ROWS,
    PICK_AHEAD,
    PICKED,
    TRIED,
    UNCHECKED,
    UNSURE,
    WAITING,
    About,
    distinct_names,
    negated,
)
from ml_studio.theme_measures import CHANGED_ROWS
from ml_studio.theme_reports import WIDTH_NOTE
from ml_studio.theme_settings import apart_models, apart_settings, model_mark
from ml_studio.theme_widths import (
    gap_view,
    quantile,
    stretch_of,
    widened_entry,
    widened_gap,
)

# 2 つ目の問題で作るモデルの, 実験の識別子と名前 (古い順)
RUNS = {
    "a00000000001": "浅い木",
    "a00000000002": "深い木",
    "a00000000003": "木の束",
}


class Lining(Measuring):
    """同じ問題でモデルをいくつも作り, 並べて比べてから答える人"""

    # 学習・評価の段階の, 実験の一覧
    learned: tuple[dict[str, Any], ...] = ()

    def train_stage(self) -> FastAPI:
        """
        学習・評価の段階の代わりに, 実験の一覧を足す関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = super().train_stage()

        @stage.get("/jobs")
        def jobs() -> list[dict[str, Any]]:
            self.guard("jobs")
            return list(self.learned)

        return stage

    def made_results(self, bundle: str) -> list[dict[str, Any]]:
        """
        推論パッケージごとに, 推論の結果の並びを返す関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子

        Returns
        ----------
        items: list[dict[str, Any]]
            推論パッケージで推論した結果 (古い順)
        """
        items = [
            item
            for item in super().made_results(bundle)
            if self.bundles.get(item["id"], "b-1") == bundle
        ]

        return items

    def build(self, problem: str, *models: Hits) -> list[str]:
        """
        問題でモデルを作り, 推論まで済ませたことにする関数

        Parameters
        ----------
        problem: str
            問題の識別子
        *models: Hits
            モデルごとの, 評価に使う行の当たり (古い順)

        Returns
        ----------
        results: list[str]
            推論の結果の識別子 (古い順)
        """
        self.solved = problem
        jobs = [f"a{index:011}" for index in range(1, len(models) + 1)]
        names = [f"{SECOND}-{index}" for index in range(1, len(models) + 1)]
        self.names = dict(RUNS)
        self.results = [
            brief(
                "good",
                id=name,
                job=job,
                created_at=f"2026-11-02T10:{index:02}:00+09:00",
            )
            for index, (name, job) in enumerate(zip(names, jobs, strict=True))
        ]
        self.jobs = dict(zip(names, jobs, strict=True))
        self.bundles = {name: f"n-{name}" for name in names}
        self.registered = list(self.bundles.values())
        for name, hits in zip(names, models, strict=True):
            self.meter.hits[self.bundles[name]] = hits

        return names

    def confirm(
        self,
        problem: str,
        seen: dict[str, Any],
        chosen: Optional[str],
        result: str,
        status: int = 201,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        並べたモデルを見てから, 答えを確定する関数

        Parameters
        ----------
        problem: str
            問題の識別子
        seen: dict[str, Any]
            見ていた下書き (measured の値)
        chosen: Optional[str]
            選んだモデルの推論の結果. 選び直していなければ None
        result: str
            見ていた推論の結果
        status: int = 201
            返るはずの状態の数
        **extra: Any
            question の項目のほかに, 送る内容で上書きするもの

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        question = {
            "text": "どれが良いか",
            "kind": "usable",
            **extra.pop("question", {}),
        }
        conclusion = {
            **CONCLUSION,
            "verdict": seen["draft"]["verdict"],
            "evidence": sent_evidence(seen),
            "limits": seen["draft"]["limits"],
        }
        if "carries" in extra:
            conclusion["carries"] = extra.pop("carries")
        found = self.answer(
            problem,
            status,
            question=question,
            conclusion=conclusion,
            measurement=seen["measurement"],
            result=result,
            **{
                "next_question": None,
                **({"chosen": chosen} if chosen else {}),
                **extra,
            },
        )

        return found


@pytest.fixture
def lining(tmp_path: Path) -> Iterator[Lining]:
    """
    一時ディレクトリを保存場所にした, モデルを並べて比べる人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    lining: Lining
        利用者
    """
    lining = Lining(tmp_path / "studio" / "themes")
    with lining.client:
        yield lining


def rows_of(found: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """
    並べた表の行を, 名前から引ける形にする関数

    Parameters
    ----------
    found: dict[str, Any]
        測った応答

    Returns
    ----------
    rows: dict[str, dict[str, Any]]
        名前から行
    """
    return {row["name"]: row for row in found["lineup"]["rows"]}


def test_single_model(lining: Lining) -> None:
    """
    モデルが 1 つだけの問題では, 並べた表を出さず, 幅も広げないことを確かめる関数.
    推論し直しただけの結果は, 別のモデルに数えない

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    (only,) = lining.build(problem, hits_of(80))
    lining.results.append(
        {**lining.results[0], "id": "again", "created_at": "2026-11-03"}
    )
    lining.bundles["again"] = lining.bundles[only]
    assert lining.draft(problem)["models"] == 1
    found = lining.measured(problem, line=0.7)
    assert found["lineup"] is None
    assert found["report"]["width"] == WIDTH_NOTE
    assert found["draft"]["verdict"] == "good"
    assert len(lining.meter.asked) == 1


def test_three_models(lining: Lining) -> None:
    """
    3 つのモデルを同じ行で測って並べ, 選び直すと新しいモデルが替わり, 確定した答え
    に全てのモデルの値が残ることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    old, best, newest = lining.build(
        problem, hits_of(62), hits_of(92), hits_of(70)
    )
    lining.configs = {
        job: {"trainer": {"epochs": epochs}, "experiment": {"name": job}}
        for job, epochs in zip(RUNS, (20, 60, 60), strict=True)
    }

    # 初めは, 今までと同じ最も新しいモデルが選ばれている
    seen = lining.draft(problem)
    assert (seen["models"], seen["result"]["id"]) == (3, newest)
    found = lining.measured(problem, line=0.8)
    lineup, rows = found["lineup"], rows_of(found)
    assert [row["result"] for row in lineup["rows"]] == [
        newest,
        best,
        old,
        None,
    ]
    assert [row["chosen"] for row in lineup["rows"]] == [
        True,
        False,
        False,
        False,
    ]
    assert lineup["compares"] and lineup["left"] == []
    assert lineup["headline"] == AHEAD.format("「深い木」", "「木の束」")
    assert rows["深い木"]["value"] == "0.920"
    assert rows["深い木"]["gap"] == "+0.320"
    assert [rows[name]["side"] for name in ("深い木", "浅い木")] == [
        "reached",
        "unsure",
    ]
    assert rows["前のモデル"]["value"] == "0.600"
    assert rows["深い木"]["settings"] == "エポック数 60"
    assert rows["浅い木"]["settings"] == "エポック数 20"
    assert found["draft"]["verdict"] == "bad"

    # どのモデルも, 同じ評価で, 前のモデルと並べて測っている
    asked = {bundle: body for bundle, body in lining.meter.asked}
    assert set(asked) == set(lining.registered)
    assert len({str(body["evaluation"]) for body in asked.values()}) == 1
    assert {body["other_bundle"] for body in asked.values()} == {"b-1"}

    # 選び直す
    picked = lining.call("GET", f"/problems/{problem}/answer?chosen={best}")
    assert picked["result"]["id"] == best
    found = lining.measured(problem, line=0.8, chosen=best)
    assert found["lineup"]["headline"] == CLEAR.format("「深い木」")
    assert found["report"]["headline"].startswith(
        "前のモデルより、100 件あたり 32 件多く当たります"
    )
    assert "90% 信頼区間より広げています" in found["report"]["width"]
    draft = found["draft"]
    assert draft["verdict"] == "good"
    # はっきり良いことは, 限界には入れない
    assert PICKED.format(3) in draft["limits"]
    assert "はっきり良い" not in "".join(draft["limits"])
    values = draft["evidence"][0]["text"]
    for words in (
        "「深い木」（エポック数 60）が 0.920（",
        "「木の束」（エポック数 60）が 0.700（",
        "「浅い木」（エポック数 20）が 0.620（",
        "前のモデルが 0.600（",
    ):
        assert words in values
    assert [item["id"] for item in draft["evidence"]][1] == best

    # 確定すると, 選んだモデルが次の問いの元になる
    done = lining.confirm(
        problem,
        found,
        best,
        best,
        question={"line": 0.8},
        next_question={"text": "次はどうか", "kind": "usable"},
    )
    question = done["theme"]["questions"][1]
    evidence = question["conclusions"][-1]["evidence"]
    assert [item["id"] for item in evidence if item["kind"] == "result"] == [
        best
    ]
    assert "「浅い木」（エポック数 20）が 0.620（" in evidence[0]["text"]
    assert lining.trained[-1]["run"].startswith("a00000000002/")
    # 確定した後に開くと, 選んだモデルのままになる
    again = lining.draft(problem)
    assert (again["result"]["id"], again["renewed"]) == (best, False)


def test_left_runs(lining: Lining) -> None:
    """
    済んでいるのに推論していない学習だけを数え, 数えられないときは 0 にすることを
    確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    lining.build(problem, hits_of(62), hits_of(92))
    done = {"problem_id": problem, "state": "completed"}
    lining.learned = (
        {"id": "a00000000001", **done},
        {"id": "a00000000002", **done},
        {"id": "a00000000003", **done, "state": "failed"},
        {"id": "a00000000004", **done, "problem_id": PROBLEM},
    )
    assert lining.draft(problem)["left_runs"] == 0
    lining.learned += (
        {"id": "a00000000005", **done},
        {"id": "a00000000006", **done},
    )
    assert lining.draft(problem)["left_runs"] == 2
    # どの学習から作ったか分からないモデルの分は, 多く言わない
    lining.results[0]["job"] = None
    assert lining.draft(problem)["left_runs"] == 2
    lining.fail = {"jobs"}
    assert lining.draft(problem)["left_runs"] == 0


def test_reasked(lining: Lining) -> None:
    """
    並べた表で選び直したモデルで言い切れなくても, 問い方を「どうなっているか」に替え
    て確定し直せて, 次の問いが選んだモデルから始まることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    (only,) = lining.build(problem, hits_of(40))
    line = {"line": 0.8}
    lining.confirm(
        problem, lining.measured(problem, **line), None, only, question=line
    )
    _, best, newest = lining.build(
        problem, hits_of(40), hits_of(80), hits_of(50)
    )
    lining.results[-1]["created_at"] = "2999-01-01T00:00:00Z"
    seen = lining.draft(problem)
    assert (seen["renewed"], seen["result"]["id"]) == (True, newest)
    unsure = lining.measured(problem, chosen=best, **line)
    assert unsure["undecided"] is not None and unsure["verdicts"] == []

    told = lining.measured(problem, kind="describe", chosen=best)
    assert told["undecided"] is None and told["keeps"] is False
    # 画面は, ほかの問い方では「使ってよいか」の答えを送らない
    told["draft"]["verdict"] = None
    asked = {"text": "さらに良くなるか", "kind": "usable", **line}
    done = lining.confirm(
        problem,
        told,
        best,
        best,
        question={"kind": "describe", **line},
        next_question=asked,
        previous=seen["previous"]["result"],
        carries="new",
    )
    question = done["theme"]["questions"][1]
    first, second = question["conclusions"]
    assert (question["kind"], question["line"]) == ("describe", 0.8)
    assert (first["verdict"], second["verdict"]) == ("bad", None)
    assert second["carried"]["result"] == best
    added = done["next"]["problem"]
    lining.solved = added
    lining.results = [brief("good", id="third")]
    lining.bundles["third"] = "b-third"
    lining.registered.append("b-third")
    lining.meter.hits["b-third"] = hits_of(85)
    lining.measured(added, **line)
    assert lining.meter.asked[-1][1]["other_bundle"] == lining.bundles[best]


def test_width_and_verdict(lining: Lining) -> None:
    """
    1 つだけなら使ってよい線に届くモデルでも, 並べた数だけ広げた幅で届かなければ「条件
    付き」になることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    (only,) = lining.build(problem, hits_of(80))
    alone = lining.measured(problem, line=0.72)
    assert alone["draft"]["verdict"] == "good"

    names = lining.build(problem, hits_of(50), hits_of(50, 30), hits_of(80))
    found = lining.measured(problem, line=0.72)
    assert found["lineup"]["headline"] == CLEAR.format("「木の束」")
    assert found["draft"]["verdict"] == "unclear"
    assert TRIED.format(3) in found["draft"]["answer"]
    assert "good" not in found["verdicts"]
    # 線を下げると, 広げた幅でも届く (測り直さずに答えだけが替わる)
    asked = len(lining.meter.asked)
    found = lining.measured(problem, line=0.6, reuse=True)
    assert found["draft"]["verdict"] == "good"
    assert len(lining.meter.asked) == asked
    # 確定するときも同じ決まりで見る
    lining.confirm(problem, found, None, names[-1], question={"line": 0.6})


def test_unsure_choice(lining: Lining) -> None:
    """
    「どれにするか」は, ほかのモデルとの差がはっきりしなければ「まだ分からない」にし
    て名前を出し, 気にしない差の範囲に収まれば選べることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start(kind="choose", compare=["前のモデル", "新しい案"])
    _, near, newest = lining.build(
        problem, hits_of(62), hits_of(88), hits_of(90)
    )
    choose = {"kind": "choose"}
    found = lining.measured(problem, **choose)
    names = "「木の束」", "「深い木」"
    assert UNSURE.format(*names) == found["lineup"]["headline"]
    assert UNSURE.format(*names) in found["undecided"]["reason"]
    assert MORE_ROWS in found["undecided"]["next"]
    # 確定しようとしても断る
    question = {"kind": "choose", "compare": ["前のモデル", "新しい案"]}
    refused = lining.confirm(
        problem, found, None, newest, 400, question=question
    )
    assert "まだ言い切れない" in str(refused)

    # はっきり良いモデルがほかにあれば, 選び直すように言う
    old = lining.build(problem, hits_of(62), hits_of(88), hits_of(90))[0]
    found = lining.measured(problem, chosen=old, **choose)
    assert found["undecided"] is not None

    # 気にしない範囲を決めると, 近いモデルとの差は無いものとみなせる
    found = lining.measured(problem, margin=0.1, **choose)
    assert found["undecided"] is None
    assert found["draft"]["answer"].startswith("「木の束」を選びます。")
    assert EVEN.format("「深い木」") in found["draft"]["answer"]
    lining.confirm(
        problem, found, None, newest, question={**question, "margin": 0.1}
    )
    assert near != newest


def test_clearly_better(lining: Lining) -> None:
    """
    前のモデルよりはっきり良くても, もっと良いモデルが並んでいれば選ばないことと, 前の
    モデルのままにする答えも, ほかのモデルと比べて決めることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start(kind="choose", compare=["前のモデル", "新しい案"])
    worse, best, newest = lining.build(
        problem, hits_of(30), hits_of(95), hits_of(75)
    )
    choose = {"kind": "choose"}
    found = lining.measured(problem, **choose)
    ahead = AHEAD.format("「深い木」", "「木の束」")
    assert ahead in found["undecided"]["reason"]
    assert PICK_AHEAD in found["undecided"]["next"]
    # 悪いモデルを選ぶと, 前のモデルより良いモデルがほかにあることを出す
    found = lining.measured(problem, chosen=worse, **choose)
    assert "前のモデルよりはっきり良い" in found["undecided"]["reason"]
    # 一番良いモデルなら言い切れる
    found = lining.measured(problem, chosen=best, **choose)
    assert found["undecided"] is None
    assert CLEAR.format("「深い木」") in found["draft"]["answer"]
    assert newest


def test_other_items(lining: Lining) -> None:
    """
    同じ行で測れないモデルは, 並べずに理由を出すことを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    # 2 つ目は 10 行を学習に使っていて, 3 つ目は 3 行の正解が違う数だけ測れない
    learned: Hits = [*[None] * 10, *hits_of(90)[10:]]
    models = [hits_of(70), learned, hits_of(75), hits_of(85)]
    results = lining.build(problem, *models)
    lining.names["a00000000004"] = "森"
    found = lining.measured(problem, line=0.5)
    assert set(rows_of(found)) == {"浅い木", "木の束", "森", "前のモデル"}
    (left,) = found["lineup"]["left"]
    assert left == {
        "result": results[1],
        "name": "深い木",
        "reason": OTHER_ITEMS.format(HELD - 10, HELD),
    }
    assert "「深い木」" in "".join(found["draft"]["limits"])
    assert "深い木" not in found["draft"]["evidence"][0]["text"]
    # 数が同じでも, 違う行が入っていれば並べない
    lining.meter.hits[lining.bundles[results[0]]] = [
        *hits_of(70)[:-10],
        *[None] * 10,
    ]
    lining.meter.hits[lining.bundles[results[2]]] = learned
    lining.meter.hits[lining.bundles[results[3]]] = learned
    found = lining.measured(problem, line=0.5)
    (left,) = found["lineup"]["left"]
    assert left["reason"] == OTHER_ROWS.format(HELD - 10)

    # 選んでいるモデルが並ばなければ, 「どれにするか」には答えない
    found = lining.measured(problem, kind="choose", chosen=results[0])
    assert APART in found["lineup"]["headline"]
    assert APART in found["undecided"]["reason"]


def test_checks_kept(lining: Lining) -> None:
    """
    モデルが増えても, 学習に使った行の確かめと簡単なやり方との比べを飛ばさないことを確
    かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    old, second, newest = lining.build(
        problem, hits_of(75), hits_of(85), hits_of(90)
    )
    lining.meter.unchecked = {lining.bundles[old]}
    found = lining.measured(problem, line=0.6)
    assert found["draft"]["verdict"] == "good"
    assert rows_of(found)["浅い木"]["note"] == UNCHECKED
    # 確かめられないモデルを選ぶと, 線に届いていても「使ってよい」にならない
    found = lining.measured(problem, line=0.6, chosen=old)
    assert found["draft"]["verdict"] == "unclear"
    assert "good" not in found["verdicts"]
    # 簡単なやり方よりはっきり良いとは言えないモデルも同じ
    lining.meter.hits["simple"] = hits_of(84)
    found = lining.measured(problem, line=0.6, chosen=second)
    assert found["draft"]["verdict"] == "unclear"
    assert "簡単なやり方" in found["draft"]["answer"]
    # 選んだモデルを測れなくても, 理由と一緒にほかのモデルを並べる
    lining.meter.broken[lining.bundles[newest]] = "壊れた"
    found = lining.measured(problem, line=0.3)
    assert found["report"] is None and found["reason"]
    assert set(rows_of(found)) == {"浅い木", "深い木", "前のモデル"}


def test_guards(lining: Lining) -> None:
    """
    しきい値を守れないモデルは選べず, 守れるモデルがほかにあることを出すことを確かめる
    関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    evaluation = {
        **lining.draft()["draft"]["evaluation"],
        "metric": ACCURACY,
        "guards": [{"name": "recall", "better": "higher", "line": 0.5}],
    }
    asked = {
        "text": "どれが良いか",
        "kind": "choose",
        "compare": ["前のモデル", "新しい案"],
    }
    lining.meter.actual = [int(index < 50) for index in range(HELD)]
    lining.meter.hits["b-1"] = hits_of(10)
    done = lining.answer(evaluation=evaluation, next_question=asked)
    problem = str(done["next"]["problem"])
    # 1 つ目は当たりの行をほとんど当て, 2 つ目は外れの行だけを当てる
    keeps, breaks = hits_of(45), hits_of(50, 50)
    results = lining.build(problem, keeps, breaks)
    found = lining.measured(problem, kind="choose")
    assert KEEPERS.format("「浅い木」") in found["undecided"]["reason"]
    # 守れないモデルとの差は, 選ぶときに見ない
    found = lining.measured(problem, kind="choose", chosen=results[0])
    assert found["undecided"] is None
    assert found["draft"]["answer"].startswith("「浅い木」を選びます。")


def test_late_models(lining: Lining, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    時間内に測り終わらないモデルは, まだ測れていないと出して「どれにするか」に答えず,
    もう一度測ると続きから並ぶことを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の差し替え

    Returns
    ----------
    None
    """
    problem = lining.start(kind="choose", compare=["前のモデル", "新しい案"])
    results = lining.build(problem, hits_of(30), hits_of(95))
    monkeypatch.setattr(theme_candidates, "OTHERS_SECONDS", 0.0)
    choose = {"kind": "choose"}
    found = lining.measured(problem, **choose)
    assert found["lineup"]["waiting"]
    assert found["lineup"]["left"] == [
        {"result": results[0], "name": "浅い木", "reason": LATE}
    ]
    words = WAITING.format("「浅い木」")
    assert words in found["undecided"]["reason"]
    assert words in found["draft"]["limits"]

    # 線を直しただけのときと, 確定するときは, もう一度は待たない
    monkeypatch.setattr(theme_candidates, "OTHERS_SECONDS", 60.0)
    asked = len(lining.meter.asked)
    usable = lining.measured(problem, line=0.5, reuse=True)
    assert usable["lineup"]["waiting"]
    assert len(lining.meter.asked) == asked
    lining.confirm(problem, usable, None, results[1], question={"line": 0.5})

    found = lining.measured(problem, **choose)
    assert not found["lineup"]["waiting"] and found["undecided"] is None


def test_added_model(lining: Lining) -> None:
    """
    画面を開いた後にモデルが増えるか替われば, 見ていた表のまま確定させないことを確かめ
    る関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    models = [hits_of(60), hits_of(90)]
    results = lining.build(problem, *models)
    found = lining.measured(problem, line=0.6)
    picked = lining.measured(problem, line=0.6, chosen=results[0])
    lining.build(problem, *models, hits_of(50))
    line: dict[str, Any] = {"question": {"line": 0.6}}
    refused = lining.confirm(problem, found, None, results[1], 409, **line)
    assert refused["detail"] == CHANGED_RESULT
    # 選んだモデルは残っていても, 比べた相手が増えている
    refused = lining.confirm(
        problem, picked, results[0], results[0], 409, **line
    )
    assert refused["detail"] == CHANGED_ROWS
    # 選んだモデルが消えていれば, 確定は断り, 画面は今のモデルで開き直す
    refused = lining.confirm(problem, picked, "gone", "gone", 409, **line)
    assert refused["detail"] == CHANGED_RESULT
    again = lining.call("GET", f"/problems/{problem}/answer?chosen=gone")
    assert again["result"]["id"] == f"{SECOND}-3"


def test_first_question(lining: Lining) -> None:
    """
    前のモデルが無い問いでは, 選んだモデルとの差を並べ, どのモデルを選んでも同じ行で測
    ることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    results = lining.build(PROBLEM, hits_of(60), hits_of(70), hits_of(92))
    lining.detail = {"output_form": "class"}
    seen = lining.draft()
    evaluation = {**seen["draft"]["evaluation"], "metric": ACCURACY}
    sent: dict[str, Any] = {"evaluation": evaluation}
    assert seen["models"] == 3
    found = lining.measured(PROBLEM, line=0.7, **sent)
    lineup, rows = found["lineup"], rows_of(found)
    assert not lineup["compares"]
    assert set(rows) == set(RUNS.values())
    shown = str([lineup, found["report"], found["draft"]])
    assert not any(words in shown for words in RIVAL_WORDS)
    assert rows["木の束"]["gap"] is None
    assert (rows["浅い木"]["gap"], rows["浅い木"]["side"]) == (
        "-0.320",
        "missed",
    )
    # 選び直しても, 評価に使う行は取り分け直さない
    cut = len(lining.asked)
    other = lining.measured(PROBLEM, line=0.5, chosen=results[1], **sent)
    assert len(lining.asked) == cut
    assert rows_of(other)["木の束"]["gap"] == "+0.220"
    choose = {"kind": "choose", **sent}
    unsure = lining.measured(PROBLEM, chosen=results[1], **choose)
    assert (
        AHEAD.format("「木の束」", "「深い木」")
        in (unsure["undecided"]["reason"])
    )
    clear = lining.measured(PROBLEM, **choose)
    assert clear["undecided"] is None
    assert clear["draft"]["answer"].startswith("「木の束」を選びます。")
    lining.confirm(
        PROBLEM,
        other,
        results[1],
        results[1],
        question={"line": 0.5},
        goal="解約を減らす",
        **sent,
    )
    assert lining.draft()["result"]["id"] == results[1]


def test_many_models(lining: Lining) -> None:
    """
    モデルが多いときは, 新しいものから上限の数だけを並べ, 選んだモデルは古くても入れ,
    並べなかった数を出すことを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    models = [hits_of(50 + index) for index in range(MAX_MODELS + 2)]
    results = lining.build(problem, *models)
    found = lining.measured(problem, line=0.3)
    lineup = found["lineup"]
    shown = [row["result"] for row in lineup["rows"] if row["result"]]
    assert shown == results[:1:-1] and lineup["more"] == 2
    assert "ほかに 2 個" in "".join(found["draft"]["limits"])
    found = lining.measured(problem, line=0.3, chosen=results[0])
    shown = [row["result"] for row in found["lineup"]["rows"]]
    assert len(shown) == MAX_MODELS + 1 and results[0] in shown
    # 並べなかったモデルも数えて, 幅を広げる
    assert f"{MAX_MODELS + 2} 個のモデル" in found["lineup"]["width"]


def test_kept_answer(lining: Lining) -> None:
    """
    並べて決めた答えは, モデルが増えなければそのまま使え, 増えれば見直しになることを確
    かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    models = [hits_of(60), hits_of(70), hits_of(92)]
    results = lining.build(problem, *models)
    found = lining.measured(problem, line=0.7, chosen=results[2])
    assert not found["keeps"]
    lining.confirm(
        problem, found, results[2], results[2], question={"line": 0.7}
    )
    assert lining.measured(problem, line=0.7)["keeps"]
    # 線を替えると言えることが変わるので, 前の答えのままにはできない
    assert not lining.measured(problem, line=0.9)["keeps"]
    lining.build(problem, *models, hits_of(95))
    lining.results[-1]["created_at"] = "2099-01-01T00:00:00+09:00"
    seen = lining.draft(problem)
    assert seen["renewed"] and seen["models"] == 4


def test_stretch() -> None:
    """
    幅を伸ばす倍率が, 決めた確率の分布の点から求めた幅より狭くならないことを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert stretch_of(1, 10) == 1.0
    # 自由度 1 と 10 の, 上側 1% の点 (数表の値)
    assert quantile(0.01, 1) == pytest.approx(31.821, abs=1e-3)
    assert quantile(0.01, 10) == pytest.approx(2.764, abs=1e-3)
    assert quantile(0.05, 5) == pytest.approx(T_POINTS[4], abs=1e-3)
    for models in (2, 3, 10):
        share = SIGNIFICANCE / models
        for count in (5, 40, 300):
            for hits in range(0, count + 1, max(count // 7, 1)):
                rate = hits / count
                low, high = rate_ends(rate, count)
                entry = {
                    "form": "rate",
                    "value": rate,
                    "low": low,
                    "high": high,
                    "groups": count,
                }
                wide = widened_entry(entry, models)
                assert wide["plain"] == [low, high]
                if wide["low"] > 0:
                    under = beta_share(wide["low"], hits, count - hits + 1)
                    assert under <= share + 1e-9
                if wide["high"] < 1:
                    over = beta_share(wide["high"], hits + 1, count - hits)
                    assert 1 - over <= share + 1e-9


def test_root_width() -> None:
    """
    平方根の指標の幅は比のまま伸ばすので, 0 より小さくならないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    entry = {
        "form": "root",
        "value": 10.0,
        "low": 5.0,
        "high": 20.0,
        "groups": 100,
    }
    wide = widened_entry(entry, 10)
    assert 0 < wide["low"] < 5.0 and wide["high"] > 20.0
    assert wide["low"] * wide["high"] == pytest.approx(100.0)
    assert widened_entry(entry, 1) == entry


@pytest.mark.parametrize(
    ("rates", "claim"),
    [
        # 一番良いものが 2 つあると, 「ほかの全てよりはっきり良い」を一番間違えやすい
        ((0.7, 0.7, 0.2, 0.2, 0.2), "better"),
        # 全てが線の上にあると, 「線に届いている」を一番間違えやすい
        ((0.7, 0.7, 0.7, 0.7, 0.7), "reached"),
    ],
)
def test_false_claims(rates: tuple[float, ...], claim: str) -> None:
    """
    並べた中から一番良く見えるモデルを選んでも, 本当は言えないことを言う割合が 5% を超え
    ないことを確かめる関数

    行ごとの「はっきり良い」が 1 つでも出る割合は, ここでは確かめない. 同じ良さの 5 つを
    並べると 10% ほどになる

    Parameters
    ----------
    rates : tuple[float, ...]
        モデルごとの, 本当の正解率. 一番良いものは, 使ってよい線とちょうど同じ
    claim : str
        言えば間違いになること. better (ほかの全てよりはっきり良い) か reached (線に
        届いている)

    Returns
    ----------
    None
    """
    draw, count, trials = random.Random(0), 60, 1000
    evaluation = ml_quest.with_theme(
        {},
        "0123456789ab",
        {"id": "q", "text": "どれか", "kind": "choose"},
        {"id": "e", "method": "fixed", "metric": ACCURACY, "guards": []},
    )["theme"]["evaluation"]
    wrong = Counter[int]()
    for _ in range(trials):
        results = [
            ml_quest.measured(
                evaluation,
                {"kind": "bundle", "name": str(index), "reading": {}},
                [
                    {
                        "id": str(item),
                        "values": {"accuracy": [int(draw.random() < rate), 1]},
                    }
                    for item in range(count)
                ],
                "行",
                "2026-11-03T10:00:00+09:00",
                "data-1",
                {},
                True,
            )
            for index, rate in enumerate(rates)
        ]
        best = max(results, key=lambda one: one["metrics"][0]["value"])
        for models in (len(rates), 1):
            gaps = [
                widened_gap(best, one, "accuracy", "rate", models)
                for one in results
                if one is not best
            ]
            entry = widened_entry(best["metrics"][0], models)
            wrong[models] += (
                all((gap.low or 0) > 0 for gap in gaps)
                if claim == "better"
                else entry["low"] > max(rates)
            )
    assert wrong[len(rates)] <= trials * SIGNIFICANCE
    # 幅を広げなければ, 言い過ぎる
    assert wrong[1] > trials * SIGNIFICANCE


def test_model_definitions(lining: Lining) -> None:
    """
    設定が同じでも, 使ったモデルの定義が違えば, 表と根拠でどれかを見分けられることを
    確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    lining.build(problem, hits_of(62), hits_of(92), hits_of(70))
    lining.configs = {job: {"trainer": {"epochs": 20}} for job in RUNS}
    lining.runs = {
        job: {"model": {"name": "mlp", "sha256": job}, "parameter_count": size}
        for job, size in zip(RUNS, (1200, 45000, 1200), strict=True)
    }
    found = lining.measured(problem, line=0.5)
    rows = rows_of(found)
    assert [rows[name]["settings"] for name in RUNS.values()] == [
        "パラメータ数 1,200",
        "パラメータ数 45,000",
        "パラメータ数 1,200",
    ]
    assert (
        "「深い木」（パラメータ数 45,000）が 0.920（"
        in (found["draft"]["evidence"][0]["text"])
    )


def test_apart_models() -> None:
    """
    モデルの定義の違いを, 名前か, 大きさか, 作った順で言い表すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """

    def told(*models: tuple[Optional[str], Optional[str], Any]) -> Any:
        return apart_models(
            [
                model_mark(
                    {
                        "model": {"name": name, "sha256": digest},
                        "parameter_count": size,
                    }
                )
                for name, digest, size in models
            ]
        )

    assert told(("mlp", "a", 9), ("mlp", "a", 9)) == [[], []]
    assert told(("mlp", "a", 9), ("cnn", "b", 9), (None, None, None)) == [
        ["モデルの定義 mlp"],
        ["モデルの定義 cnn"],
        [],
    ]
    # 名前も大きさも同じなら, 古いものから番号を振る
    assert told(("mlp", "b", 9), ("mlp", "a", 9), ("mlp", "b", 9)) == [
        ["モデルの定義 1 通り目"],
        ["モデルの定義 2 通り目"],
        ["モデルの定義 1 通り目"],
    ]
    # 実験の記録が残っていなければ, 何も書かない
    assert apart_models([{}, model_mark({"model": None})]) == [[], []]


def test_names() -> None:
    """
    同じ名前の実験を時刻で見分けることと, 違う設定だけを並べることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    abouts = [
        About("売上", "2026-11-02T10:00:00+09:00", {}),
        About("売上", "2026-11-02T11:30:00+09:00", {}),
        About("別の案", None, {}),
        About("古い案", None, {}),
        About("古い案", None, {}),
    ]
    assert distinct_names(abouts) == [
        "売上 11/02 10:00",
        "売上 11/02 11:30",
        "別の案",
        "古い案 (1)",
        "古い案 (2)",
    ]
    # 長い名前は縮め, 縮めて同じになったら見分けられるようにする
    long = [About("長" * 90, None, {})] * 2
    assert distinct_names(long) == [
        f"{'長' * (NAME_CHARS - 1)}… (1)",
        f"{'長' * (NAME_CHARS - 1)}… (2)",
    ]
    configs: list[dict[str, Any]] = [
        {"trainer": {"epochs": 10}, "dataset": {"path": "/a"}},
        {"trainer": {"epochs": 30}, "dataset": {"path": "/b"}},
        {},
    ]
    assert apart_settings(configs) == [
        ["エポック数 10"],
        ["エポック数 30"],
        [],
    ]
    gap = gap_view(ml_quest.Interval(0.1, -0.1, 0.3, 5, 5))
    turned = negated(gap)
    assert (turned["value"], turned["low"], turned["high"]) == (
        -0.1,
        -0.3,
        0.1,
    )
    assert gap_view(None)["value"] is None
