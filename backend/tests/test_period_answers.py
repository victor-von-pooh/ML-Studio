"""
「時間とともに進むデータ」の問いに, 新しい期間で測った数で答えることのテスト
"""

import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Optional

import pytest
import test_answers
from fastapi import HTTPException
from ml_quest import MEASURE_METHOD_NAMES
from ml_quest.conclusion import BEATS_SIMPLE, WIDE_DIFFERENCE
from test_answers import PROBLEM
from test_measures import NEW_BUNDLE, SECOND, Meter, sent_evidence
from test_theme_first import RIVAL_WORDS, Starting
from test_theme_rows import read_rows, write_rows

from ml_studio import theme_results, theme_rows
from ml_studio.theme_current import (
    NOT_FORECAST,
    NOT_TABLE,
    UNREAD_DATA,
)
from ml_studio.theme_period import (
    ADDED_COLUMNS,
    ALONE_PERIOD,
    COMPARED_PERIOD,
    EVEN_PERIOD,
    LEARNED_UNTIL,
    RED_PERIOD,
    UNCOMPARED_PERIOD,
    UNDECIDED_PERIOD,
    UNKNOWN_PERIOD,
    UNVERIFIED_PERIOD,
    WAIT,
)
from ml_studio.theme_reports import RARE_ERRORS, UNLINED
from ml_studio.theme_rivals import NO_RIVAL
from ml_studio.theme_rows import OTHER_METHOD
from ml_studio.theme_store import ThemeStore

# 測る項目
MAE = {"name": "mae", "better": "lower"}

# 学習の画面で見えた, 測る期間より前に学習に使った最後の日 (推論パッケージごと)
UNTIL = {"b-1": "2026-07-07T00:00:00", NEW_BUNDLE: "2026-08-02T00:00:00"}

# 簡単なやり方の候補の, 返事での名前
RIVALS = {
    "mean": "常に「shop」ごとの平均値を返すモデル",
    "median": "常に「shop」ごとの中央値を返すモデル",
    "simple": "7 期前と同じ値を返すモデル",
}

# 期間で測ったときの返事には出ないはずの言葉
HELD_WORD = "評価用"

# 期間で測るときに渡すと, 推論の段階が断る項目
REFUSED = {"set_aside", "whole_data", "group_column"}


def errors_of(value: float, count: int = 40, swing: float = 0.5) -> list[Any]:
    """
    週ごとの外れの大きさを作る関数

    Parameters
    ----------
    value: float
        平均
    count: int = 40
        週の数
    swing: float = 0.5
        週ごとの揺れの大きさ

    Returns
    ----------
    errors: list[Any]
        外れの大きさ
    """
    errors = [value + swing * (-1) ** index for index in range(count)]

    return errors


class Clock(Meter):
    """推論の段階の代わりに, 学習に使っていない新しい期間でモデルを測るもの"""

    def __init__(self) -> None:
        super().__init__()
        # 断る理由 (推論パッケージごと) と, 差を求められない簡単なやり方と理由
        self.reasons: dict[Optional[str], str] = {}
        self.lost: dict[str, str] = {}
        self.hits = {
            "b-1": errors_of(16),
            NEW_BUNDLE: errors_of(14, swing=0.8),
            "simple": errors_of(20, swing=0.7),
            "mean": errors_of(26, swing=0.6),
            "median": errors_of(25, swing=0.9),
        }

    def shorten(self, count: int) -> None:
        """
        測れる期間を短くする関数

        Parameters
        ----------
        count: int
            週の数

        Returns
        ----------
        None
        """
        self.hits = {name: hits[:count] for name, hits in self.hits.items()}

    def result(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        """
        1 つのモデルかやり方を測った結果に, 測った期間を足す関数

        Parameters
        ----------
        name: str
            hits の鍵
        body: dict[str, Any]
            送られた内容

        Returns
        ----------
        result: dict[str, Any]
            ml_quest.measured の値
        """
        found = super().result(name, body)
        period = {
            "start": "2026-08-04T00:00:00",
            "end": "2026-11-23T00:00:00",
            "blocks": len(self.hits[name]),
            "days": 7,
            "narrow": False,
            "series": {"columns": ["shop"], "count": 30},
            "learned_until": UNTIL.get(name),
        }
        kind: dict[str, Any] = (
            {"kind": "simple", "name": RIVALS[name]} if name in RIVALS else {}
        )
        subject = {**found["subject"], **kind, "period": period}
        self.kept[found["id"]]["subject"] = subject

        return {**found, "subject": subject}

    async def measure(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        学習に使っていない期間でモデルを測り, 本物と同じ形で返す関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        body: dict[str, Any]
            evaluation, question, other_bundle

        Returns
        ----------
        reply: Any
            測った結果

        Raises
        ----------
        HTTPException
            新しいモデルを測れない場合
        """
        assert not REFUSED & set(body) and not body.get("left_out")
        assert body["evaluation"]["method"] == "moving"
        if bundle in self.reasons:
            self.asked.append((bundle, body))
            raise HTTPException(400, self.reasons[bundle])
        self.broken = dict(self.reasons)
        reply = await super().measure(bundle, body)
        names = [self.result(name, body)["id"] for name in RIVALS]
        reply["simple"]["candidates"] = names
        if reply["gap"]:
            other = str(body["other_bundle"])
            period = reply["measurement"]["subject"]["period"]
            until = {"measurement": UNTIL[bundle], "other": UNTIL[other]}
            reply["gap"]["period"] = {**period, "learned_until": until}

        return reply

    async def answer(self, body: dict[str, Any]) -> Any:
        """
        測った結果の番号から, 答えか, 比べる相手との差だけを求め直す関数

        Parameters
        ----------
        body: dict[str, Any]
            question, measurement, current, simple, other

        Returns
        ----------
        reply: Any
            答えか差
        """
        assert not REFUSED & set(body) and not body.get("left_out")
        if "question" in body:
            assert len(body["simple"]) == len(RIVALS)
            return await super().answer(
                {**body, "simple": body["simple"][-1:]}
            )
        reply = await super().answer(body)
        other = {**self.found(body["other"]), "id": body["other"], "notes": []}
        other.pop("items")
        reply["other"] = {"measurement": other, "reason": None}
        for name, reason in self.lost.items():
            if body["other"].startswith(f"m-{name}-"):
                return {**reply, "gap": None, "gap_reason": reason}

        return reply


class Forecasting(Starting):
    """日ごとの売上を予測する問題の答えを決める人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        self.detail = {"output_form": "value"}
        self.meter = Clock()

    def first(
        self,
        line: Optional[float] = None,
        guards: Sequence[dict[str, Any]] = (),
        **extra: Any,
    ) -> Any:
        """
        1 つ目の問いを, 新しい期間で測った下書きを読む関数

        Parameters
        ----------
        line: Optional[float] = None
            使ってよい線
        guards: Sequence[dict[str, Any]] = ()
            しきい値
        **extra: Any
            上書きする項目

        Returns
        ----------
        found: Any
            応答の JSON
        """
        evaluation = {**self.evaluation(MAE), "guards": [*guards]}
        found = super().first(line, evaluation=evaluation, **extra)
        assert HELD_WORD not in json.dumps(found, ensure_ascii=False)

        return found

    def measured(self, problem: str, **extra: Any) -> dict[str, Any]:
        """
        新しい期間で測った下書きを読み, 評価用の行の話が混ざっていないのを確かめる関
        数

        Parameters
        ----------
        problem: str
            問題の識別子
        **extra: Any
            kind のほかに送る項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        found = super().measured(problem, **extra)
        assert HELD_WORD not in json.dumps(found, ensure_ascii=False)

        return found

    def go_second(self, **extra: Any) -> str:
        """
        1 つ目の問いに答えて次の問題を作り, 推論まで済ませる関数

        Parameters
        ----------
        **extra: Any
            上書きする次の問いの項目

        Returns
        ----------
        problem: str
            2 つ目の問題の識別子
        """
        asked = {"text": "天気を足すと良くなるか", "kind": "usable", **extra}
        seen = self.first(18)
        done = self.answer(
            PROBLEM,
            evaluation=self.evaluation(MAE),
            question={"text": "使ってよいか", "kind": "usable", "line": 18},
            conclusion={
                **test_answers.CONCLUSION,
                "verdict": seen["draft"]["verdict"],
                "evidence": sent_evidence(seen),
            },
            next_question=asked,
            measurement=seen["measurement"],
        )
        problem = str(done["next"]["problem"])
        self.infer(problem, "good")

        return problem

    def add_rows(self, problem: str, *columns: str) -> None:
        """
        問題のデータの後ろに, 同じ場所のまま行と列を足す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        *columns: str
            足す列の名前

        Returns
        ----------
        None
        """
        place = Path(self.problems[problem]["data"]["source"])
        head = place.read_text(encoding="utf-8").splitlines()[0].split(",")
        rows = [*read_rows(str(place)), ["9999", "1"]]
        more = ["0"] * len(columns)
        write_rows(
            place, [[*head, *columns], *([*row, *more] for row in rows)]
        )


@pytest.fixture
def answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Forecasting]:
    """
    時系列の予測の問題の答えを決める人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        問題の設定を替えるもの

    Yields
    ----------
    answers: Forecasting
        利用者
    """
    handoff = {
        "data": {
            **test_answers.HANDOFF["data"],
            "split": "time",
            "task": "forecasting",
        },
        "training": {"metric": "mae", "mode": "min"},
    }
    monkeypatch.setattr(test_answers, "HANDOFF", handoff)
    answers = Forecasting(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_first(answers: Forecasting) -> None:
    """
    1 つ目の問いに, 行を取り分けずに, 新しい期間で測った数で答え, 次の問題に前の問
    題のデータを丸ごと渡すことを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    seen = answers.draft()
    assert (seen["measures"], seen["period"]) == (True, True)
    assert (seen["compares"], seen["sets_aside"]) == (False, False)
    # 新しい期間で測る評価では, 選んだモデルを作り直さずに使うことを選べない
    assert seen["lends"] is False
    assert seen["draft"]["evaluation"]["method"] == "moving"
    assert seen["draft"]["evaluation"]["metric"] == MAE

    found = answers.first(18)
    assert found["name"] == ALONE_PERIOD
    assert found["report"]["lead"].startswith(
        "2026-08-04 から 2026-11-23 まで"
    )
    assert (found["verdicts"][0], found["draft"]["verdict"]) == (
        "good",
        "good",
    )
    shown = json.dumps(found, ensure_ascii=False)
    assert not [word for word in RIVAL_WORDS if word in shown]
    ((bundle, body),) = answers.meter.asked
    assert bundle == "b-1" and "other_bundle" not in body
    assert body["evaluation"]["data"]["source"] == answers.source
    assert answers.asked == [] and answers.waiting() == []

    # 線を直しても測り直さない
    strict = answers.first(10, reuse=True)
    assert strict["draft"]["verdict"] == "bad"
    assert strict["measurement"] == found["measurement"]
    assert len(answers.meter.asked) == 1

    problem = answers.go_second()
    assert answers.data_of(problem) == read_rows(answers.source)
    assert answers.asked == [] and answers.places() == []
    (theme,) = answers.themes()
    latest = theme["questions"][0]["conclusions"][-1]
    assert latest["evidence"][0]["kind"] == "measurement"
    assert found["report"]["lead"] in latest["evidence"][0]["text"]
    assert theme["questions"][1]["passed"] is None
    # 比べられない理由は, 記録にも残さない
    stored = ThemeStore(answers.directory).read(theme["id"]).theme
    assert stored is not None and stored.questions[1].passed is None

    # 確定した後に開き直しても, 同じ数のまま
    answers.solved, answers.bundles = PROBLEM, {}
    answers.results = [test_answers.brief("good")]
    again = answers.draft()
    assert (again["measures"], again["compares"]) == (True, False)
    kept = answers.measured(PROBLEM, line=18)
    assert kept["measurement"] == found["measurement"] and kept["keeps"]


def test_second(answers: Forecasting) -> None:
    """
    2 つ目の問いに, 前のモデルと同じ期間で比べた数で答え, 学習の時期の違いと足した
    列を限界に残すことを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    problem = answers.go_second()
    answers.add_rows(problem, "temp")
    seen = answers.draft(problem)
    assert (seen["measures"], seen["compares"]) == (True, True)
    assert (seen["period"], seen["unmatched"]) == (True, None)

    found = answers.measured(problem, line=18)
    bundle, body = answers.meter.asked[-1]
    assert (bundle, body["other_bundle"]) == (NEW_BUNDLE, "b-1")
    source = answers.problems[problem]["data"]["source"]
    assert body["evaluation"]["data"]["source"] == source
    assert found["name"] == COMPARED_PERIOD and found["improved"]
    assert "MAE が 2.0 小さくなり、良くなりました" in found["draft"]["answer"]
    limits = found["draft"]["limits"]
    assert LEARNED_UNTIL.format("2026-07-07", "2026-08-02") in limits
    assert ADDED_COLUMNS.format("temp") in limits
    done = answers.decide(problem, "good", found, line=18)
    evaluation = done["theme"]["evaluations"][0]
    # テーマの評価は書き換えないので, 前の答えに見直しの印が付かない
    assert evaluation["data"]["source"] == answers.source
    assert [item["marks"] for item in done["theme"]["questions"]] == [[], []]


def test_reselected(answers: Forecasting) -> None:
    """
    同じ答えで引き継ぐモデルを選び直して別の問いを足しても, 先に作った問いは始まりに
    したモデルと, 同じ新しい期間で比べ続けることを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    second = answers.go_second()
    made = []
    for text, pick in (("1 つ目", "previous"), ("2 つ目", "new")):
        found = answers.measured(second, line=18)
        done = answers.answer(
            second,
            question={
                "text": "天気を足すと良くなるか",
                "kind": "usable",
                "line": 18,
            },
            conclusion={
                **test_answers.CONCLUSION,
                "verdict": found["draft"]["verdict"],
                "evidence": sent_evidence(found),
                "carries": pick,
            },
            next_question={"text": text, "kind": "usable"},
            measurement=found["measurement"],
            previous=answers.draft(second)["previous"]["result"],
        )
        made.append(done["next"]["problem"])
    for problem, bundle in zip(made, ("b-1", NEW_BUNDLE), strict=True):
        answers.solved = problem
        answers.measured(problem, line=18)
        assert answers.meter.asked[-1][1]["other_bundle"] == bundle


def test_settings(answers: Forecasting) -> None:
    """
    新しい期間で測る問いでも, 学習の設定の違いを画面と根拠に出すことを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    problem = answers.go_second()
    answers.jobs = {test_answers.RESULT: "job-1", SECOND: "job-2"}
    answers.configs = {
        "job-1": {"trainer": {"epochs": 50}},
        "job-2": {"trainer": {"epochs": 200}},
    }
    found = answers.measured(problem, line=18)
    words = found["report"]["settings"]
    assert "エポック数は 50 から 200" in words
    assert found["draft"]["evidence"][0]["text"].endswith(words)


def test_grown(answers: Forecasting) -> None:
    """
    学習し直さずに新しい日付の行を足すと, 同じ場所のままでも測り直すことを確かめる
    関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    answers.meter.shorten(16)
    problem = answers.go_second()
    short = answers.measured(problem, line=18)
    wait = WAIT.format("2027-03-08", "30 週間")
    assert short["verdicts"] == ["unclear", "bad"]
    assert wait in short["draft"]["limits"]
    count = len(answers.meter.asked)
    answers.measured(problem, line=17, reuse=True)
    assert len(answers.meter.asked) == count

    answers.meter.hits = Clock().hits
    answers.add_rows(problem)
    long = answers.measured(problem, line=18, reuse=True)
    assert len(answers.meter.asked) == count + 1
    assert long["verdicts"][0] == "good"
    assert wait not in long["draft"]["limits"]


def test_unclear_choice(answers: Forecasting) -> None:
    """
    「どれにするか」の差がはっきりしなければ確定を止め, いつ頃まで待てばよいかを伝
    えることを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    hits = answers.meter.hits
    hits[NEW_BUNDLE] = [15.9 + (index % 3 - 1) for index in range(40)]
    answers.meter.shorten(16)
    compare = ["前のモデル", "新しいモデル"]
    problem = answers.go_second(kind="choose", compare=compare)
    found = answers.measured(problem, kind="choose")
    assert found["undecided"]["reason"] == (
        f"{COMPARED_PERIOD}からは、まだ言い切れません。"
    )
    assert found["undecided"]["next"].endswith(
        WAIT.format("2027-03-08", "30 週間")
    )


@pytest.mark.parametrize(
    ("rival", "words"),
    [
        # 一番手強いやり方にははっきり勝っても, 揺れの大きいやり方には言い切れない
        ("mean", EVEN_PERIOD.format(RIVALS["mean"])),
        (None, None),
    ],
)
def test_every_rival(
    answers: Forecasting, rival: Optional[str], words: Optional[str]
) -> None:
    """
    簡単なやり方の候補の全てよりはっきり良いときだけ, 「使ってよい」と答えることを
    確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者
    rival: Optional[str]
        はっきり勝てないやり方. 無ければ None
    words: Optional[str]
        答えの理由に出るはずの文

    Returns
    ----------
    None
    """
    if rival is not None:
        answers.meter.hits[rival] = errors_of(21, swing=40)
    found = answers.first(18)
    if words is None:
        assert found["verdicts"][0] == "good"
        return
    assert found["verdicts"] == ["unclear", "bad"]
    assert words in found["draft"]["answer"]
    row = found["report"]["rows"][-1]
    assert row["name"] == f"簡単なやり方（{RIVALS[str(rival)]}）"
    # 線を直したときも, 同じ決まりで答える
    again = answers.first(17, reuse=True)
    assert again["verdicts"] == ["unclear", "bad"]
    # 線が無くても, 簡単なやり方より良いとは書かず, 「まだ分からない」にする
    unlined = answers.first(None, reuse=True)
    assert BEATS_SIMPLE not in unlined["draft"]["answer"]
    assert unlined["undecided"]["next"].startswith(WIDE_DIFFERENCE)


@pytest.mark.parametrize("rival", ["mean", "simple"])
def test_unread_rival(answers: Forecasting, rival: str) -> None:
    """
    簡単なやり方の 1 つとでも比べられなければ, 簡単なやり方より良いとは書かないこと
    を確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者
    rival: str
        差を求められないやり方

    Returns
    ----------
    None
    """
    answers.meter.lost[rival] = "測った件が 1 件も重なりません。"
    words = UNKNOWN_PERIOD.format(answers.meter.lost[rival])
    found = answers.first(18)
    assert found["verdicts"] == ["unclear", "bad"]
    assert words in found["draft"]["answer"]
    unlined = answers.first(None, reuse=True)
    assert unlined["draft"]["verdict"] == "unclear"
    assert unlined["draft"]["answer"].startswith(
        UNLINED + words.replace("ただし、", "また、")
    )


@pytest.mark.parametrize(
    ("ahead", "shown"),
    [
        # モデルより良いのにしきい値を守れないやり方は, 代わりに使えないので比べない
        (["median"], "simple"),
        (["simple"], "median"),
        (["simple", "mean", "median"], None),
    ],
)
def test_guarded_rival(
    answers: Forecasting, ahead: list[str], shown: Optional[str]
) -> None:
    """
    しきい値をはっきり守れない簡単なやり方は, 期間で測るときも比べる相手から外すこと
    を確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者
    ahead: list[str]
        測る項目ではモデルより良いが, しきい値を守れないやり方
    shown: Optional[str]
        表に出るはずのやり方. 全て外れれば None

    Returns
    ----------
    None
    """
    for name in ahead:
        answers.meter.hits[name] = errors_of(12)
    assert answers.first(18)["verdicts"][0] != "good"

    # 外れの大きさと同じ数を使うので, 12 のやり方だけが守れない
    guard = {"name": "mape", "better": "higher", "line": 13}
    found = answers.first(18, guards=[guard])
    assert (found["verdicts"][0], found["draft"]["verdict"]) == (
        "good",
        "good",
    )
    row = found["report"]["rows"][-1]
    if shown is None:
        assert (row["value"], row["note"]) == (None, NO_RIVAL)
    else:
        assert row["name"] == f"簡単なやり方（{RIVALS[shown]}）"


def test_red_result(answers: Forecasting) -> None:
    """
    推論の結果の判定が「失敗」なのに「使ってよい」と答えるときは, 新しい期間で測った
    数で決めたことを限界に残すことを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    problem = answers.go_second()
    answers.infer(problem, "bad")
    found = answers.measured(problem, line=18)
    assert found["draft"]["verdict"] == "good"
    assert RED_PERIOD.split("{}")[2] in found["draft"]["limits"][0]


def test_learned_again(answers: Forecasting) -> None:
    """
    1 つ目の答えを確定した後に学習し直しても, 行を取り分けずに, 新しいモデルを新し
    い期間で測ることを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    seen = answers.first(18)
    asked: dict[str, Any] = {"kind": "usable", "line": 18}
    done = answers.answer(
        PROBLEM,
        evaluation=answers.evaluation(MAE),
        question={"text": "使ってよいか", **asked},
        conclusion={
            **test_answers.CONCLUSION,
            "verdict": "good",
            "evidence": sent_evidence(seen),
        },
        next_question=None,
        measurement=seen["measurement"],
    )
    answers.meter.hits["r-2"] = errors_of(13)
    answers.retrain()
    again = answers.draft()
    assert (again["renewed"], again["measures"]) == (True, True)
    assert (again["period"], again["rows"]) == (True, None)
    found = answers.measured(PROBLEM, line=18)
    assert answers.meter.asked[-1][0] == "r-2"
    assert found["name"] == ALONE_PERIOD
    assert found["measurement"] != seen["measurement"]
    kept = answers.decide(PROBLEM, "good", found, **asked)
    assert answers.asked == [] and answers.places() == []
    assert kept["theme"]["evaluations"] == done["theme"]["evaluations"]


def test_behind_current(answers: Forecasting) -> None:
    """
    今のやり方よりはっきり悪いときは, 答えを変えずに限界に書くことを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    answers.meter.hits["current"] = errors_of(12, swing=0.3)
    found = answers.first(18)
    assert found["draft"]["verdict"] == "good"
    assert [item for item in found["draft"]["limits"] if "今のやり方" in item]


def test_rare_errors(answers: Forecasting) -> None:
    """
    誤差で「使ってよい」と答えるときだけ, 大きな外れを見落としているおそれが答えの限
    界の下書きに入ることを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    far = answers.first(5)
    assert far["draft"]["verdict"] == "bad"
    assert RARE_ERRORS not in far["draft"]["limits"]
    seen = answers.first(18)
    assert seen["draft"]["verdict"] == "good"
    assert RARE_ERRORS in seen["draft"]["limits"]


@pytest.mark.parametrize("bundle", ["b-1", NEW_BUNDLE])
def test_fixable(answers: Forecasting, bundle: str) -> None:
    """
    直せる理由で比べられなければ, 比べずに「どれにするか」を確定できないことを確か
    める関数

    Parameters
    ----------
    answers: Forecasting
        利用者
    bundle: str
        測れない推論パッケージ

    Returns
    ----------
    None
    """
    compare = ["前のモデル", "新しいモデル"]
    problem = answers.go_second(kind="choose", compare=compare)
    first = "学習に使った行のうち 2 行が、{}に見つかりません。"
    fix = "行を戻してください。"
    answers.meter.reasons[bundle] = first.format("渡されたデータ") + fix
    found = answers.measured(problem, kind="choose")
    assert found["undecided"] == {
        "reason": UNDECIDED_PERIOD + first.format("この問題のデータ"),
        "next": fix,
        "path": None,
    }
    lost = UNCOMPARED_PERIOD.format(first.format("この問題のデータ"))
    assert found["draft"]["limits"][0] == lost
    question: dict[str, Any] = {"kind": "choose", "compare": compare}
    refused = answers.decide(problem, None, found, 400, **question)
    assert UNDECIDED_PERIOD in refused["detail"]

    # 「使ってよいか」には, 今までどおり答えられる
    usable = answers.measured(problem, line=18)
    assert usable["undecided"] is None
    if bundle == NEW_BUNDLE:
        assert UNVERIFIED_PERIOD in usable["draft"]["limits"]


def test_not_forecast(answers: Forecasting) -> None:
    """
    時刻の順に分けた分類では, 1 つ目の問いは今までどおりで, 2 つ目の問いは, 比べて
    いないことを限界に残して確定できることを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者

    Returns
    ----------
    None
    """
    test_answers.HANDOFF["data"]["task"] = "classification"
    seen = answers.draft()
    # 測れなくても, 画面が「新しい期間では確かめていない」と書けるように印は付く
    assert (seen["measures"], seen["period"]) == (False, True)
    assert seen["metrics"] == [] and seen["verdicts"]
    compare = ["前のモデル", "新しいモデル"]
    asked = {"text": "替えるか", "kind": "choose", "compare": compare}
    done = answers.answer(next_question=asked)
    problem = str(done["next"]["problem"])
    answers.infer(problem, "good")
    answers.meter.reasons[NEW_BUNDLE] = "先の期の数を予測するものだけです。"
    found = answers.measured(problem, kind="choose")
    assert (found["reason"], found["undecided"]) == (NOT_FORECAST, None)
    lost = UNCOMPARED_PERIOD.format(NOT_FORECAST)
    assert found["draft"]["limits"][0] == lost
    question: dict[str, Any] = {"kind": "choose", "compare": compare}
    answers.decide(problem, None, found, **question)

    # 測らずに確定した 1 つ目の答えは, 今までどおり推論の結果で見直す
    answers.solved, answers.bundles = PROBLEM, {}
    answers.results = [test_answers.brief("good")]
    again = answers.draft()
    assert (again["measures"], again["period"]) == (False, True)
    assert again["verdicts"]


@pytest.mark.parametrize(
    ("change", "reason", "free"),
    [
        ({"unfinished": True}, UNREAD_DATA, False),
        ({"folder": True}, NOT_TABLE, True),
    ],
)
def test_unread(
    answers: Forecasting, change: dict[str, bool], reason: str, free: bool
) -> None:
    """
    問題の今のデータを読めなければ, 測らずに理由を伝え, 使う人が何をしても測れない
    ときだけ推論の結果で答えられることを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者
    change: dict[str, bool]
        問題に起きたこと
    reason: str
        出るはずの理由
    free: bool
        推論の結果の判定で「どれにするか」に答えられるか

    Returns
    ----------
    None
    """
    compare = ["前のモデル", "新しいモデル"]
    problem = answers.go_second(kind="choose", compare=compare)
    item = answers.problems[problem]
    if "folder" in change:
        folder = Path(item["data"]["source"]).parent
        item["data"] = {**item["data"], "source": str(folder)}
    else:
        item.update(change)
    count = len(answers.meter.asked)
    found = answers.measured(problem, kind="choose")
    assert found["reason"] == reason and len(answers.meter.asked) == count
    assert (found["undecided"] is None) is free


def test_old_theme(
    answers: Forecasting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    比べられない理由が残っている前に作ったテーマでも, 作り直さずに新しい期間で比べ
    られることを確かめる関数

    Parameters
    ----------
    answers: Forecasting
        利用者
    monkeypatch: pytest.MonkeyPatch
        前の作りに戻すもの

    Returns
    ----------
    None
    """
    with monkeypatch.context() as patch:
        patch.setattr(theme_rows, "is_moving", lambda _: False)
        problem = answers.go_second()
        name = MEASURE_METHOD_NAMES["moving"]
        reason = OTHER_METHOD.format(name)
        assert answers.draft(problem)["unmatched"] == reason
    seen = answers.draft(problem)
    assert (seen["measures"], seen["unmatched"]) == (True, None)
    assert seen["theme"]["questions"][1]["passed"] is None
    assert answers.listed(problem)["theme"]["passed"] is None
    found = answers.measured(problem, line=18)
    assert found["name"] == COMPARED_PERIOD

    # 比べずに確定した答えも, 開き直すと比べて見直せる
    with monkeypatch.context() as patch:
        patch.setattr(theme_results, "is_moving", lambda _: False)
        unseen = {**answers.draft(problem), "measurement": None}
        answers.decide(problem, "unclear", unseen)
    assert answers.draft(problem)["measures"] is True
