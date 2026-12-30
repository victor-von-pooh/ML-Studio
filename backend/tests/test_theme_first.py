"""
まだテーマに付いていない問題 (1 つ目の問い) を, 評価用の行で測ることのテスト
"""

import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pytest
from fastapi import HTTPException
from test_answers import (
    BRIEF,
    CONCLUSION,
    HANDOFF,
    NEXT,
    PROBLEM,
    brief,
)
from test_measures import (
    ACCURACY,
    HELD,
    LOST_FILE,
    SELECT,
    Measuring,
    hits_of,
    sent_evidence,
)
from test_theme_rows import read_rows, write_rows

from ml_studio.answer_api import UNVERIFIED_LINE
from ml_studio.theme_first import (
    FIRST_REASONS,
    KEPT_ROWS,
    RENEWED_ROWS,
    UNKNOWN_METRIC,
)
from ml_studio.theme_measures import (
    CHANGED_ROWS,
    LOST_BUNDLE,
    UNMEASURED,
    UNSEEN_ROWS,
)
from ml_studio.theme_records import AnswerInput
from ml_studio.theme_reports import RED_RESULT
from ml_studio.theme_results import ALONE_ROWS
from ml_studio.theme_rows import BROKEN_BUNDLE, OTHER_DATA, UNFINISHED
from ml_studio.theme_store import (
    AGAIN_FILE,
    FIRST_FILE,
    LOST_ROWS,
    NO_EVALUATION,
    THEME_FILE,
    ThemeError,
    ThemeStore,
    held_name,
)

# 1 つ目の問いの文に出てはいけない語
RIVAL_WORDS = ("前のモデル", "新しいモデル", "前の問い", "前の問題")


class Starting(Measuring):
    """推論まで済ませて, まだテーマに付いていない問題の答えを決める人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        self.detail = {"output_form": "class"}

    def evaluation(self, metric: dict[str, str] = ACCURACY) -> dict[str, Any]:
        """
        書きかけの評価を作る関数

        Parameters
        ----------
        metric: dict[str, str] = ACCURACY
            測る項目

        Returns
        ----------
        evaluation: dict[str, Any]
            下書きの評価に, 測る項目を重ねたもの
        """
        drafted = self.draft()["draft"]["evaluation"]

        return {**drafted, "metric": metric}

    def first(self, line: Optional[float] = None, **extra: Any) -> Any:
        """
        1 つ目の問いを測った下書きを読む関数

        Parameters
        ----------
        line: Optional[float] = None
            使ってよい線
        **extra: Any
            上書きする項目

        Returns
        ----------
        found: Any
            応答の JSON
        """
        body = {"line": line, "evaluation": self.evaluation(), **extra}

        return self.measured(PROBLEM, **body)

    def settle(
        self,
        verdict: Optional[str],
        seen: dict[str, Any],
        status: int = 201,
        goes: bool = True,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        測った結果を見てから, 1 つ目の答えを確定する関数

        Parameters
        ----------
        verdict: Optional[str]
            「使ってよいか」の答え
        seen: dict[str, Any]
            見ていた下書き (first の値)
        status: int = 201
            返るはずの状態の数
        goes: bool = True
            次の問いへ進むか
        **extra: Any
            上書きする問いの項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        found = self.answer(
            PROBLEM,
            status,
            question={"text": "使ってよいか", "kind": "usable", **extra},
            conclusion={
                **CONCLUSION,
                "verdict": verdict,
                "evidence": sent_evidence(seen),
            },
            next_question=NEXT if goes else None,
            measurement=seen["measurement"],
        )

        return found

    def retrain(self, turn: int = 1) -> None:
        """
        最初の問題で学習し直して, 新しいモデルで推論する関数

        Parameters
        ----------
        turn: int = 1
            新しいモデルが学習に使っていない行 (4 行のうち何番目か. 前のモデル
            は最初の行)

        Returns
        ----------
        None
        """
        number = len(self.results) + 1
        bundle = f"r-{number}"
        self.bundles = {**self.bundles, f"result-{number}": bundle}
        self.turns[bundle] = turn
        self.results.append(
            brief("good", created_at=f"209{number}-01-01T10:00:00+09:00")
        )
        self.meter.hits.setdefault(bundle, hits_of(70))

    def held(self) -> list[list[str]]:
        """
        テーマに書いてある, 評価に使う行を読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        held: list[list[str]]
            行
        """
        (evaluation,) = self.themes()[0]["evaluations"]

        return read_rows(evaluation["data"]["source"])

    def waiting(self) -> list[Path]:
        """
        先に取り分けた行のうち, まだ答えを確定していないものを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        places: list[Path]
            theme.yaml の無いフォルダ
        """
        places = [
            path.parent
            for path in self.directory.glob(f"*/{FIRST_FILE}")
            if not (path.parent / THEME_FILE).exists()
        ]

        return places


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Starting]:
    """
    一時ディレクトリを保存場所にした, 1 つ目の答えを決める人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Starting
        利用者
    """
    answers = Starting(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_first_report(answers: Starting) -> None:
    """
    前のモデルが無くても, モデルを学習に使っていない行で測り, 前のモデルの話を
    せずに数を出すことを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    seen = answers.draft()
    assert (seen["measures"], seen["compares"]) == (True, False)
    assert (seen["rows"], seen["sets_aside"]) == (None, False)
    # 開いただけでは待たせず, 測り終えるまで答えを埋めない
    assert answers.asked == [] and answers.meter.asked == []
    assert (seen["verdicts"], seen["draft"]["answer"]) == ([], "")
    assert seen["draft"]["evaluation"]["metric"] == ACCURACY

    found = answers.first()
    report = found["report"]
    assert report["headline"] == "accuracy は 0.600（0.513〜0.682）です。"
    assert report["lead"] == "モデルが学習に使っていない 100 行で測りました。"
    assert (report["detail"], report["compared"]) == (None, True)
    assert [(row["name"], row["value"]) for row in report["rows"]] == [
        ("このモデル", "0.600"),
        ("今のやり方", None),
        ("簡単なやり方（常に「no」を返すモデル）", "0.500"),
    ]
    assert found["name"] == ALONE_ROWS
    evidence = found["draft"]["evidence"][0]
    assert (evidence["kind"], evidence["name"]) == ("measurement", ALONE_ROWS)
    assert "このモデルが 0.600（0.513〜0.682）" in evidence["text"]
    shown = json.dumps([found, evidence], ensure_ascii=False)
    assert not [word for word in RIVAL_WORDS if word in shown]

    # 測ったのは, 学習に使っていない行だけ. 比べる相手は頼まない
    ((bundle, body),) = answers.meter.asked
    assert bundle == "b-1" and "other_bundle" not in body
    (place,) = answers.places()
    assert Path(body["evaluation"]["data"]["source"]).parent == place
    assert len(read_rows(body["evaluation"]["data"]["source"])) == HELD


def test_first_gain(
    answers: Starting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    当たりと答える行を損得で決める問題では precision から始まり, 確定した答えの
    項目は, 答え直すときも替わらないことを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者
    monkeypatch: pytest.MonkeyPatch
        受け渡しの値を足す道具

    Returns
    ----------
    None
    """
    monkeypatch.setitem(HANDOFF, "inference", {"decision": SELECT})
    answers.detail = {**answers.detail, "decision": {"decision": SELECT}}
    seen = answers.draft()
    metric = seen["draft"]["evaluation"]["metric"]
    assert metric == {"name": "precision", "better": "higher"}
    assert metric["name"] in [item["name"] for item in seen["metrics"]]

    found = answers.first(0.5)
    answers.answer(
        question={"text": "使ってよいか", "kind": "usable", "line": 0.5},
        evaluation=answers.evaluation(),
        conclusion={
            **CONCLUSION,
            "verdict": "good",
            "evidence": sent_evidence(found),
        },
        measurement=found["measurement"],
    )
    # 学習し直して答え直すときも, 確定した項目で測る
    answers.retrain()
    assert answers.draft()["metrics"] == []
    report = answers.measured(PROBLEM, line=0.5)["report"]
    assert report["headline"].startswith("accuracy は ")


@pytest.mark.parametrize(
    ("line", "simple", "verdicts", "draft"),
    [
        (0.5, 30, ["good", "unclear", "bad"], "good"),
        # 簡単なやり方でも届く線
        (0.5, 60, ["unclear", "bad"], "unclear"),
        (0.7, 30, ["bad"], "bad"),
        (0.6, 30, [], None),
        # 線が無ければ, 簡単なやり方と比べて良くても条件付きまで
        (None, 30, ["unclear", "bad"], "unclear"),
        # 何も学べていないモデル
        (None, 60, [], None),
    ],
)
def test_first_line(
    answers: Starting,
    line: Optional[float],
    simple: int,
    verdicts: list[str],
    draft: Optional[str],
) -> None:
    """
    線を直すと, 測り直さずに答えだけが変わることを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者
    line: Optional[float]
        使ってよい線
    simple: int
        簡単なやり方の当たった行の数
    verdicts: list[str]
        選べる答え
    draft: Optional[str]
        先に選んでおく答え

    Returns
    ----------
    None
    """
    answers.meter.hits["simple"] = hits_of(simple)
    before = answers.first(0.9)
    found = answers.first(line, reuse=True)
    assert (found["verdicts"], found["draft"]["verdict"]) == (verdicts, draft)
    assert (found["undecided"] is None) == bool(verdicts)
    assert found["measurement"] == before["measurement"]
    assert found["report"]["rows"] == before["report"]["rows"]
    assert len(answers.asked) == len(answers.meter.asked) == 1


def test_first_leaves_nothing(answers: Starting) -> None:
    """
    確定せずに画面を閉じても, 一覧にも問題の設定にも何も増えず, 開き直しても起
    動し直しても取り分け直さないことを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    listed = answers.listed()
    seen = answers.first(0.5)
    assert answers.themes() == [] and answers.listed() == listed
    assert answers.written == [] and answers.draft()["theme"] is None
    again = answers.first(0.5)
    assert again == seen and len(answers.asked) == 1

    # 起動し直した ML-Studio も, 同じ保存場所から前の行を読む
    rows = ThemeStore(answers.directory).read_first(PROBLEM)
    assert rows is not None and rows.bundle == "b-1"
    assert [answers.directory / rows.theme] == answers.waiting()


def test_first_confirmed(answers: Starting) -> None:
    """
    確定すると, 測った行がそのまま次の問いの評価用の行になり, 次の問いで前の
    モデルの欄に出る数が, 1 つ目の答えの数と同じになることを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    seen = answers.first(0.5)
    (place,) = answers.waiting()
    store = ThemeStore(answers.directory)
    rows = store.read_first(PROBLEM)
    done = answers.settle("good", seen, line=0.5)
    theme = done["theme"]
    assert theme["id"] == place.name and answers.waiting() == []
    # 確定した後に, 別の窓が取り分け直しても消さない
    assert rows is not None
    store.drop_first(theme["id"])
    assert (place / THEME_FILE).exists() and len(answers.places()) == 1
    # 記録を消せずに残っても, 確定した後は使わない
    (place / FIRST_FILE).write_text(rows.model_dump_json(), "utf-8")
    assert store.read_first(PROBLEM) is None
    evaluation = theme["evaluations"][0]
    assert evaluation["set_aside"]["problem"] == PROBLEM
    assert evaluation["set_aside"]["original"]["source"] == answers.source
    latest = theme["questions"][0]["conclusions"][-1]
    assert latest["verdict"] == "good" and theme["questions"][0]["marks"] == []
    assert latest["evidence"][0]["kind"] == "measurement"

    # 次の問題には残りの行だけが渡り, もう一度は取り分けない
    problem = str(done["next"]["problem"])
    held = {row[0] for row in read_rows(evaluation["data"]["source"])}
    rest = {row[0] for row in answers.data_of(problem)}
    assert len(held) == HELD and held.isdisjoint(rest)
    assert len(answers.asked) == 1
    answers.infer(problem, "good")
    rows = answers.measured(problem, line=0.5)["report"]["rows"]
    value = seen["report"]["rows"][0]["value"]
    assert (rows[1]["name"], rows[1]["value"]) == ("前のモデル", value)

    # 1 つ目の問いを開き直しても, 同じ結果のまま
    answers.solved, answers.results = PROBLEM, [brief("good")]
    answers.bundles = {}
    again = answers.draft()
    assert (again["measures"], again["compares"]) == (True, False)
    assert again["rows"] == HELD
    kept = answers.measured(PROBLEM, line=0.5)
    assert kept["keeps"] is True and kept["report"] == seen["report"]
    looser = answers.measured(PROBLEM, line=0.3, reuse=True)
    assert looser["keeps"] is False


def test_first_unseen(answers: Starting) -> None:
    """
    測った結果を見ずに確定しようとするか, 見た後に結果が替わっていたら, 断るこ
    とを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    seen = answers.first(0.5)
    blind = {**seen, "measurement": None}
    refused = answers.settle("good", blind, 409, line=0.5)
    assert refused["detail"] == UNSEEN_ROWS
    # 測った答えより良くは答えられない
    refused = answers.settle("good", seen, 400, line=0.7)
    assert ALONE_ROWS in refused["detail"]
    # データが替わると, 測る行も替わる
    rows = read_rows(answers.source)
    write_rows(Path(answers.source), [["member_id", "churned"], *rows[4:]])
    refused = answers.settle("good", seen, 409, line=0.5)
    assert refused["detail"] == CHANGED_ROWS
    assert answers.themes() == []


@pytest.mark.parametrize("change", ["bundle", "data"])
def test_first_again(answers: Starting, change: str) -> None:
    """
    推論パッケージかデータが替わったら取り分け直し, 前の行を残さないことを確か
    める関数

    Parameters
    ----------
    answers: Starting
        利用者
    change: str
        替わったもの

    Returns
    ----------
    None
    """
    answers.first(0.5)
    (place,) = answers.waiting()
    (before,) = answers.places()
    if change == "bundle":
        answers.bundles = {"result-1": "b-2"}
    else:
        rows = read_rows(answers.source)
        write_rows(Path(answers.source), [["member_id", "churned"], *rows[1:]])
    found = answers.first(0.5)
    assert found["report"] is not None and len(answers.asked) == 2
    # 足した行の表を後で数えられるように, 置くフォルダは替えない
    assert answers.waiting() == [place]
    (after,) = answers.places()
    assert after != before and not before.exists()


def test_first_two_windows(answers: Starting) -> None:
    """
    2 つの窓で同時に開いても, 取り分けるのも測るのも同じ行だけになることを確か
    める関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.seconds = 0.05
    with ThreadPoolExecutor() as pool:
        first, second = pool.map(lambda _: answers.first(0.5), range(2))
    assert first["measurement"] == second["measurement"] is not None
    assert len(answers.asked) == 1 and len(answers.waiting()) == 1


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("reason", "取り分けられない訳。"),
        ("stopped", FIRST_REASONS[UNFINISHED]),
        ("gone", LOST_BUNDLE),
        ("broken", FIRST_REASONS[BROKEN_BUNDLE]),
    ],
)
def test_first_not_taken(answers: Starting, case: str, reason: str) -> None:
    """
    取り分けられなければ, 理由を出して推論の結果の判定で決め, 線を直しただけでは
    試し直さないことを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者
    case: str
        取り分けられない訳
    reason: str
        画面に出す理由

    Returns
    ----------
    None
    """
    asked: list[str] = []

    async def refuse(bundle: str, body: dict[str, Any]) -> Any:
        asked.append(bundle)
        if case == "reason":
            return {"reason": reason}
        raise HTTPException(
            {"gone": 404, "broken": 400}.get(case, 500), LOST_FILE
        )

    answers.split = refuse
    if case == "broken":
        answers.unread = {"b-1"}
    found = answers.first(0.5)
    assert (found["reason"], found["report"]) == (reason, None)
    assert found["verdicts"] == ["good", "unclear", "bad"]
    assert found["needs_line"] is True and found["measurement"] is None
    # 前のモデルの話はせず, 線を確かめていないことだけを限界に残す
    assert found["cautions"] == [UNVERIFIED_LINE]
    assert answers.first(None, reuse=True)["cautions"] == []
    assert answers.first(0.6, reuse=True)["reason"] == reason
    assert len(asked) == 1 and answers.waiting() == []
    # 「どれにするか」も, 推論の結果の判定で決める
    chosen = answers.first(None, reuse=True, kind="choose")
    assert chosen["undecided"] is None

    # もう一度測ると試し直す. 見ていた画面のまま確定でき, 次の問いへも進める
    assert answers.first(0.5)["reason"] == reason and len(asked) == 2
    done = answers.settle("good", found, line=0.5)
    assert done["failure"] is None and done["next"]["problem"]


def test_first_other_metric(answers: Starting) -> None:
    """
    自動で測れない項目を書いたら, 取り分けずに理由を出し, 測れる項目に戻すと
    測ることを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    written = answers.evaluation({"name": "売上", "better": "higher"})
    found = answers.first(0.5, evaluation=written)
    assert found["reason"] == UNKNOWN_METRIC.format("売上")
    assert found["report"] is None and answers.asked == []
    assert answers.first(0.5, reuse=True)["report"] is not None

    # 問題のデータと違うデータは測らない
    other = {**written["data"], "source": "/data/other.csv"}
    moved = {**answers.evaluation(), "data": other}
    # (使える行はもうあるが, 別のデータから取り分けたもの)
    found = answers.first(0.5, evaluation=moved)
    assert found["reason"] == FIRST_REASONS[OTHER_DATA]
    # 評価を送らなければ, 何で測るかを決められない
    body = {"kind": "usable"}
    path = f"/problems/{PROBLEM}/measurement"
    refused = answers.call("POST", path, body, 400)
    assert refused["detail"] == NO_EVALUATION


@pytest.mark.parametrize(
    "case", ["parted", "no_file", "moving", "no_result", "unknown_form"]
)
def test_first_not_measured(
    answers: Starting, case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    測れない形の問題は, 今までどおり推論の結果の判定で答えを決めることを確かめ
    る関数

    Parameters
    ----------
    answers: Starting
        利用者
    case: str
        測れない訳
    monkeypatch: pytest.MonkeyPatch
        問題の分け方を替えるもの

    Returns
    ----------
    None
    """
    if case == "parted":
        answers.parts = ["気温", "傘"]
    elif case == "no_file":
        Path(answers.source).unlink()
    elif case == "moving":
        monkeypatch.setitem(HANDOFF["data"], "split", "time")
    elif case == "no_result":
        answers.results = []
    else:
        answers.detail = {}
    seen = answers.draft()
    assert seen["measures"] is False and seen["compares"] is False
    assert answers.asked == []


def test_first_choose(answers: Starting) -> None:
    """
    「どれにするか」と「どうなっているか」では, 測った数を見せ, 確定できるかは
    推論の結果の判定で決めることを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    chosen = answers.first(None, kind="choose")
    assert chosen["report"] is not None and chosen["undecided"] is None
    assert chosen["draft"]["answer"] == chosen["report"]["headline"]
    answers.results = [brief("unclear")]
    unsure = answers.first(None, kind="choose", reuse=True)
    assert unsure["undecided"]["path"] == "/results/result-1"
    told = answers.first(None, kind="describe", reuse=True)
    done = answers.settle(None, told, kind="describe")
    assert done["next"]["problem"]


def test_first_unchecked(answers: Starting) -> None:
    """
    学習に使った行が混ざっていないかを確かめられないときは, 良くても「条件付き」
    までにすることを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.meter.unchecked = {"b-1"}
    found = answers.first(0.5)
    assert found["draft"]["verdict"] == "unclear"
    assert "ただし、このモデルが学習に使った行が" in found["draft"]["answer"]
    assert found["report"]["lead"] == (
        "評価用に取り分けた 100 行で測りました。"
    )


def test_first_learned(answers: Starting) -> None:
    """
    次の問いへ進んだ後に学習し直して, 評価用の行の一部を学習に使っていたら, 行
    は替えずに, 使った行を除いて測ることを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.settle("good", answers.first(0.5), line=0.5)
    answers.retrain()
    answers.meter.hits["r-2"] = [None] * 20 + [1] * 60 + [0] * 20
    seen = answers.draft()
    assert (seen["renewed"], seen["rows"]) == (True, HELD)
    found = answers.measured(PROBLEM, line=0.5)
    assert found["report"]["detail"] is None and len(answers.asked) == 1
    assert found["report"]["lead"] == (
        "評価用に取り分けた 100 行のうち、このモデルが学習に使った 20 行を除いた "
        "80 行で測りました。"
    )


def test_again_rows(answers: Starting) -> None:
    """
    次の問いへ進む前に学習し直したら, 新しいモデルに合わせて取り直した行で測り,
    答えを確定し直したときだけ, その行を評価に書くことを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    first = answers.settle("good", answers.first(0.5), goes=False, line=0.5)
    before, held = answers.themes(), answers.held()
    answers.retrain()
    # 前の行を使っていないので, 除かずに測れる
    seen = answers.draft()
    assert (seen["measures"], seen["rows"]) == (True, None)
    found = answers.measured(PROBLEM, line=0.5)
    assert found["report"]["detail"] == RENEWED_ROWS
    assert found["report"]["lead"] == (
        "モデルが学習に使っていない 100 行で測りました。"
    )
    assert found["report"]["rows"][0]["value"] == "0.700"
    # 線を直しても取り直さない. 確定するまで, テーマには何も書かない
    raised = answers.measured(PROBLEM, line=0.9, reuse=True)
    assert raised["verdicts"] == ["bad"]
    assert len(answers.asked) == 2 and answers.themes() == before
    store = ThemeStore(answers.directory)
    rows = store.read_again(first["theme"]["id"], PROBLEM)
    assert rows is not None and rows.bundle == "r-2"
    assert store.read_first(PROBLEM) is None
    # 別の評価のために取り直した行は使わない
    other = rows.model_copy(update={"evaluation": "0" * 12})
    path = answers.directory / first["theme"]["id"]
    path = path / held_name(AGAIN_FILE, PROBLEM)
    path.write_text(other.model_dump_json(), "utf-8")
    found = answers.measured(PROBLEM, line=0.5)
    assert len(answers.asked) == 3

    done = answers.settle("good", found, line=0.5)
    question = done["theme"]["questions"][0]
    assert [
        read_rows(item["basis"]["evaluation"]["data"]["source"]) == held
        for item in question["conclusions"]
    ] == [True, False]
    assert question["marks"] == [] and answers.held() != held
    assert store.read_again(first["theme"]["id"], PROBLEM) is None
    # 次の問いには, 取り直した行を除いた残りを渡し, 前のモデルの値も同じになる
    problem = str(done["next"]["problem"])
    rest = {row[0] for row in answers.data_of(problem)}
    assert rest.isdisjoint(row[0] for row in answers.held())
    assert {row[0] for row in held} < rest and len(answers.asked) == 3
    answers.infer(problem, "good")
    answers.bundles["result-2"] = "r-2"
    shown = answers.measured(problem, line=0.5)["report"]["rows"]
    assert (shown[1]["name"], shown[1]["value"]) == ("前のモデル", "0.700")


def test_again_data(answers: Starting) -> None:
    """
    答えを確定した後にデータの正解を直して学習し直したら, 直す前の正解では測ら
    ないことを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.settle("good", answers.first(0.5), goes=False, line=0.5)
    fixed = [[row[0], "2"] for row in read_rows(answers.source)]
    write_rows(Path(answers.source), [["member_id", "churned"], *fixed])
    answers.retrain(0)
    found = answers.measured(PROBLEM, line=0.5)
    assert found["report"]["detail"] == RENEWED_ROWS
    asked = answers.meter.asked[-1][1]["evaluation"]["data"]["source"]
    assert {row[1] for row in read_rows(asked)} == {"2"}
    answers.settle("good", found, goes=False, line=0.5)
    assert {row[1] for row in answers.held()} == {"2"}


def test_again_same(answers: Starting) -> None:
    """
    学習し直しても評価に使う行が同じなら, 替えずに前の答えと同じ行で測り, 取り直
    した表を残さないことを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.settle("good", answers.first(0.5), goes=False, line=0.5)
    before, places = answers.themes(), answers.places()
    # 学習し直していなければ, 取り直してもみない
    assert answers.measured(PROBLEM, line=0.5)["keeps"] is True
    assert len(answers.asked) == 1
    answers.retrain(0)
    for line in (0.5, 0.6):
        found = answers.measured(PROBLEM, line=line)
        assert found["report"]["detail"] is None
    assert len(answers.asked) == 2 and answers.places() == places
    answers.settle("good", answers.measured(PROBLEM, line=0.5), line=0.5)
    after = answers.themes()[0]["evaluations"]
    assert after == before[0]["evaluations"]


def test_again_not_taken(answers: Starting) -> None:
    """
    行を取り直せなければ, その理由を出して, 前の答えと同じ行で測ることを確かめ
    る関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.settle("good", answers.first(0.5), goes=False, line=0.5)
    places, split = answers.places(), answers.split
    answers.retrain()
    asked: list[str] = []

    async def refuse(bundle: str, body: dict[str, Any]) -> Any:
        asked.append(bundle)
        return {"reason": "取り分けられない訳。"}

    answers.split = refuse
    detail = KEPT_ROWS.format("取り分けられない訳。")
    for reuse in (False, True):
        found = answers.measured(PROBLEM, line=0.5, reuse=reuse)
        assert found["report"]["detail"] == detail
    assert asked == ["r-2"] and answers.places() == places
    # もう一度測ると, 取り直しも試し直す
    answers.split = split
    found = answers.measured(PROBLEM, line=0.5)
    assert found["report"]["detail"] == RENEWED_ROWS
    # 別の窓が取り直した行に替えていたら, 前に見た結果では確定できない
    answers.retrain(2)
    assert answers.measured(PROBLEM, line=0.5)["report"] is not None
    (theme,) = answers.themes()
    rows = ThemeStore(answers.directory).read_again(theme["id"], PROBLEM)
    assert rows is not None and rows.bundle == "r-3"
    refused = answers.settle("good", found, 409, line=0.5)
    assert refused["detail"] == CHANGED_ROWS
    assert len(answers.places()) == 2


def test_again_lost(answers: Starting) -> None:
    """
    取り直した行の表が, 確定する前に消えていたら断り, 前の評価のままにすること
    を確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    done = answers.settle("good", answers.first(0.5), goes=False, line=0.5)
    answers.retrain()
    answers.measured(PROBLEM, line=0.5)
    store, before = ThemeStore(answers.directory), answers.themes()
    rows = store.read_again(done["theme"]["id"], PROBLEM)
    assert rows is not None
    Path(rows.data.source).unlink()
    body = AnswerInput.model_validate(answers.body())
    with pytest.raises(ThemeError) as error:
        store.answer(PROBLEM, body, rows=rows)
    assert (error.value.status, error.value.detail) == (409, LOST_ROWS)
    assert answers.themes() == before


def test_first_unmeasured_theme(answers: Starting) -> None:
    """
    前に測らずに確定した 1 つ目の答えは, 後で行を取り分けていても, 今までどおり
    推論の結果の判定で見直すことを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.detail = {}
    problem = answers.start()
    answers.solved, answers.results = PROBLEM, [brief("good")]
    answers.bundles, answers.detail = {}, {"output_form": "class"}
    seen = answers.draft()
    assert seen["theme"]["evaluations"][0]["set_aside"] is not None
    assert (seen["measures"], seen["compares"]) == (False, False)
    assert seen["keeps"] is True and seen["verdicts"]
    assert answers.draft(problem)["compares"] is True

    # 次の問いを消してから学習し直しても, 測る問いには変えない
    theme = seen["theme"]
    following = theme["questions"][1]["id"]
    path = f"/themes/{theme['id']}/questions/{following}"
    answers.call("DELETE", f"{path}?revision={theme['revision']}")
    answers.retrain()
    seen = answers.draft()
    assert (seen["renewed"], seen["measures"]) == (True, False)
    assert seen["rows"] == HELD


def test_red_result(answers: Starting) -> None:
    """
    推論の結果の判定が「失敗」なのに, 測った答えが「使ってよい」になるときだけ,
    違う理由を限界の下書きに入れることを確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.results = [brief("bad")]
    head = "推論の結果の判定は「失敗」です。"
    draft = answers.first(0.5)["draft"]
    caution = RED_RESULT.format("失敗", BRIEF["points"][0], "accuracy")
    assert draft["verdict"] == "good" and draft["limits"][0] == caution
    missed = answers.first(0.9)["draft"]
    assert missed["verdict"] == "bad"
    assert not [item for item in missed["limits"] if head in item]
    answers.detail["brief"] = {**BRIEF, "points": []}
    caution = RED_RESULT.format("失敗", "", "accuracy")
    assert answers.first(0.5)["draft"]["limits"][0] == caution
    answers.results = [brief("good")]
    draft = answers.first(0.5)["draft"]
    assert not [item for item in draft["limits"] if head in item]


def test_first_store(answers: Starting) -> None:
    """
    先に取り分けた行の表が消えたら使わず, 確定している間に消えたら断ることを
    確かめる関数

    Parameters
    ----------
    answers: Starting
        利用者

    Returns
    ----------
    None
    """
    answers.first(0.5)
    store = ThemeStore(answers.directory)
    rows = store.read_first(PROBLEM)
    assert rows is not None and store.read_first("0" * 12) is None
    body = AnswerInput.model_validate(answers.body())
    Path(rows.data.source).unlink()
    assert store.read_first(PROBLEM) is None
    with pytest.raises(ThemeError) as error:
        store.answer(PROBLEM, body, rows=rows)
    assert (error.value.status, error.value.detail) == (409, LOST_ROWS)
    # 壊れた記録があっても, ほかの記録は読める
    (answers.directory / rows.theme / FIRST_FILE).write_text("{")
    assert store.read_first(PROBLEM) is None
    assert answers.first(0.5)["reason"] in (None, UNMEASURED)
