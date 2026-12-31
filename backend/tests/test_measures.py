import asyncio
import hashlib
import json
import threading
import time
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

import ml_quest
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from ml_inference.widen import NO_COLUMNS
from test_answers import CONCLUSION, JOB, PROBLEM, brief
from test_theme_rows import ROWS, Rows, read_rows, write_rows

from ml_studio.answer_api import UNVERIFIED_LINE
from ml_studio.studio import create_studio_api
from ml_studio.theme_drafts import (
    Settings,
    gain_decision,
    metric_choices,
    metric_draft,
)
from ml_studio.theme_measures import (
    BROKEN_NEW,
    BROKEN_OTHER,
    CHANGED_ROWS,
    LOST_BUNDLE,
    LOST_OTHER,
    NO_ANSWERED,
    UNCONFIRMED_ROWS,
    UNMEASURED,
    UNSEEN_ROWS,
)
from ml_studio.theme_reports import (
    CHOICE_HEADS,
    NO_GAP,
    ONLY_NEW,
    ONLY_PREVIOUS,
    UNCOMPARED,
)
from ml_studio.theme_results import (
    ALONE_ROWS,
    COMPARED_ROWS,
    OPEN_AGAIN,
    UNANSWERED,
    UNDECIDED_CHOICE,
    UNDECIDED_ROWS,
    Measured,
)
from ml_studio.theme_rows import INFER_AGAIN
from ml_studio.theme_store import CHANGED_THEME

# 評価に取り分ける行の数 (Rows は 4 行に 1 行を取り分ける)
HELD = 100

# 2 つ目の問題の推論の結果と, その推論パッケージ
SECOND = "result-second"
NEW_BUNDLE = "b-2"

# 分類で測る項目
ACCURACY = {"name": "accuracy", "better": "higher"}

# 当たりと答える行を損得で決める意思決定
SELECT = {
    "type": "select",
    "positive": "はい",
    "value": 24000,
    "cost": 1000,
    "effect": 0.3,
}
TRIAGE = {
    "type": "triage",
    "positive": "はい",
    "miss_cost": 40,
    "false_alarm_cost": 10,
}

# 推論パッケージのファイルが消えたときの, 推論の段階の文
LOST_FILE = "/長い/場所/inference に inference.yaml がありません。"

# 前のモデルを測れないので答えを出せないときの, 推論の段階の文
NO_CHOICE = "比べる相手を測れなかったので、答えを出せません。"

# モデルとやり方の, 評価に使う行ごとの当たり (1 は当たり, 0 は外れ, None は学習
# に使ったので数えない)
Hits = list[Optional[int]]


def hits_of(right: int, start: int = 0) -> Hits:
    """
    続いた行だけが当たった, 行ごとの当たりを作る関数

    Parameters
    ----------
    right: int
        当たった行の数
    start: int = 0
        当たりの始まる行

    Returns
    ----------
    hits: Hits
        HELD 行の当たり
    """
    hits: Hits = [int(start <= index < start + right) for index in range(HELD)]

    return hits


def measurable(
    found: Optional[dict[str, Any]],
) -> Optional[dict[str, Any]]:
    """
    値の無い簡単なやり方の結果を, 本物と同じく, 無いものとして返す関数

    Parameters
    ----------
    found: Optional[dict[str, Any]]
        測った結果

    Returns
    ----------
    found: Optional[dict[str, Any]]
        値があれば, そのまま
    """
    valued = found is not None and found["metrics"][0]["value"] is not None

    return found if valued else None


def sent_evidence(seen: Mapping[str, Any]) -> list[dict[str, Any]]:
    """
    下書きの根拠を, 答えを確定するときに送る形にする関数

    Parameters
    ----------
    seen: Mapping[str, Any]
        見ていた下書き (Measuring.measured の値)

    Returns
    ----------
    evidence: list[dict[str, Any]]
        kind, id, problem, text だけの根拠
    """
    names = ("kind", "id", "problem", "text")
    evidence = [
        {name: item[name] for name in names}
        for item in seen["draft"]["evidence"]
    ]

    return evidence


class Meter:
    """
    推論の段階の代わりに, 評価に使う行でモデルを測るもの

    1 件ごとの当たりだけをここで決め, 値と幅と答えは ML-Quest の関数で求める
    (本物と同じ)
    """

    def __init__(self) -> None:
        # 行ごとの当たり (推論パッケージの識別子か, 簡単なやり方の simple と
        # 今のやり方の current から), 受けた内容, 測るのにかかる秒数, 測るとき
        # に起こすエラー (HTTPException なら断る文, ほかは返事をせずに落ちる),
        # 無い推論パッケージ, 測れない推論パッケージとその理由, 学習に使った行
        # を照らし合わせられない推論パッケージ, 番号から差を求められないか, 正解
        # が当たりの行 (precision と recall を測るときに使う), 当たりと答える行を
        # 決めた損得 (結果に残すだけ), 評価に使うデータの数え方
        self.hits: dict[str, Hits] = {
            "b-1": hits_of(60),
            NEW_BUNDLE: hits_of(80),
            "simple": hits_of(45),
        }
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.answered: list[dict[str, Any]] = []
        self.seconds = 0.0
        self.refusal: Optional[Exception] = None
        self.gone: set[str] = set()
        self.broken: dict[Optional[str], str] = {}
        self.unchecked: set[str] = set()
        self.unpaired = False
        self.actual: Optional[list[int]] = None
        self.decision: Optional[dict[str, Any]] = None
        self.kept: dict[str, dict[str, Any]] = {}
        self.unit = "行"

    def pairs(self, metric: str, index: int, hit: int) -> list[int]:
        """
        1 つの行の, 分子と分母を返す関数

        Parameters
        ----------
        metric: str
            測る項目
        index: int
            行の番号
        hit: int
            当たりなら 1, 外れなら 0

        Returns
        ----------
        pairs: list[int]
            分子と分母. precision の分母は当たりと予測した行, recall の分母は
            正解が当たりの行
        """
        if self.actual is None or metric not in ("precision", "recall"):
            return [hit, 1]
        actual = self.actual[index]
        base = actual if metric == "recall" else int(actual == hit)

        return [hit * base, base]

    def found(self, number: str) -> dict[str, Any]:
        """
        測った結果を, 1 件ごとの数も入れて返す関数

        Parameters
        ----------
        number: str
            測った結果の番号

        Returns
        ----------
        found: dict[str, Any]
            ml_quest.measured の値

        Raises
        ----------
        HTTPException
            番号の結果が無ければ 404
        """
        if number not in self.kept or self.unpaired:
            raise HTTPException(404, "無い測った結果")

        return self.kept[number]

    def result(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        """
        1 つのモデルかやり方を測った結果を作る関数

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
        metrics = [body["evaluation"]["metric"]]
        metrics += body["evaluation"].get("guards", [])
        items = [
            {
                "id": str(index),
                "values": {
                    item["name"]: self.pairs(item["name"], index, hit)
                    for item in metrics
                },
            }
            for index, hit in enumerate(self.hits[name])
            if hit is not None
        ]
        kinds = {"simple": "simple", "current": "current"}
        names = {"simple": "常に「no」を返すモデル"}
        reading = {} if self.decision is None else {"decision": self.decision}
        result: dict[str, Any] = ml_quest.measured(
            body["evaluation"],
            {
                "kind": kinds.get(name, "bundle"),
                "name": names.get(name, name),
                "reading": reading,
            },
            items,
            self.unit,
            "2026-11-03T10:00:00+09:00",
            "data-1",
            {"learned": self.hits[name].count(None)},
            None if name in kinds else name not in self.unchecked,
        )
        # 本物と同じく, 同じ場所で作り直したモデルは番号が変わる
        content = json.dumps(items).encode()
        marks = (
            result["evaluation"]["version"][:8],
            hashlib.sha256(content).hexdigest()[:8],
        )
        number = "-".join(["m", name, *marks])
        self.kept[number] = result

        return {"id": number, **result}

    def judge(
        self,
        question: Optional[dict[str, Any]],
        found: dict[str, Optional[dict[str, Any]]],
    ) -> dict[str, Any]:
        """
        測った結果から, 問いの答えの項目を作る関数

        Parameters
        ----------
        question: Optional[dict[str, Any]]
            送られた問い
        found: dict[str, Optional[dict[str, Any]]]
            new, other, current, simple の測った結果

        Returns
        ----------
        body: dict[str, Any]
            answer と answer_reason
        """
        if question is None:
            return {"answer": None, "answer_reason": None}
        if question["kind"] == "choose" and found["other"] is None:
            return {"answer": None, "answer_reason": NO_CHOICE}
        if question["kind"] == "choose":
            choice = ml_quest.judge_choice(
                found["new"], found["other"], question.get("margin")
            )
            answer = {"kind": "choose", **asdict(choice)}
        else:
            usable = ml_quest.judge_usable(
                found["new"],
                question.get("line"),
                found["current"],
                measurable(found["simple"]),
            )
            answer = {"kind": "usable", **asdict(usable)}

        return {"answer": answer, "answer_reason": None}

    async def measure(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        評価に使う行でモデルを測り, 本物と同じ形で返す関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        body: dict[str, Any]
            evaluation, question, other_bundle, set_aside

        Returns
        ----------
        reply: Any
            測った結果

        Raises
        ----------
        Exception
            エラーを起こすように決めてある場合
        HTTPException
            推論パッケージが無いか, 新しいモデルを測れない場合
        """
        self.asked.append((bundle, body))
        await asyncio.sleep(self.seconds)
        if self.refusal is not None:
            raise self.refusal
        other = body.get("other_bundle")
        if {bundle, other} & self.gone:
            raise HTTPException(404, "無い推論パッケージ")
        if bundle in self.broken:
            raise HTTPException(400, LOST_FILE)
        # 測れない相手がいても, 新しいモデルは測る
        known, other = other, None if other in self.broken else other
        names = {
            "new": bundle,
            "other": other,
            "current": "current" if "current" in self.hits else None,
            "simple": "simple",
        }
        found = {
            key: self.result(name, body) if name else None
            for key, name in names.items()
        }
        new, before = found["new"], found["other"]
        assert new is not None and found["simple"] is not None
        gap = None
        if before is not None:
            # 双方の値は, 両方で測れた件だけのもの
            pairs = [
                pair
                for pair in zip(
                    self.hits[bundle], self.hits[str(other)], strict=True
                )
                if None not in pair
            ]
            sides = [
                sum(int(pair[side] or 0) for pair in pairs) / len(pairs)
                for side in (0, 1)
            ]
            metric = new["metrics"][0]
            interval = ml_quest.difference(
                new, before, metric["name"], metric["form"]
            )
            gap = {
                **asdict(interval),
                "measurement": sides[0],
                "other": sides[1],
                "notes": [],
            }

        def view(result: Optional[dict[str, Any]]) -> Any:
            if result is None:
                return None
            kept = {k: v for k, v in result.items() if k != "items"}
            return {**kept, "notes": []}

        reply = {
            "measurement": view(new),
            "current": {
                "measurement": view(found["current"]),
                "reason": None if found["current"] else "今のやり方が無い。",
            },
            "simple": {
                "measurement": view(measurable(found["simple"])),
                "reason": None,
                "candidates": [found["simple"]["id"]],
            },
            "other": {
                "measurement": view(before),
                "reason": self.broken.get(known),
            },
            "gap": gap,
            "gap_reason": None if gap else "比べる相手を測れませんでした。",
            **self.judge(body.get("question"), found),
        }

        return json.loads(json.dumps(reply))

    async def answer(self, body: dict[str, Any]) -> Any:
        """
        測った結果の番号から, 答えか, 比べる相手との差だけを求め直す関数

        Parameters
        ----------
        body: dict[str, Any]
            question, measurement, current, simple, other, set_aside. 差だけな
            ら measurement, other, set_aside

        Returns
        ----------
        reply: Any
            answer と answer_reason. 差だけなら gap と gap_reason

        Raises
        ----------
        HTTPException
            番号の結果が無ければ 404
        """
        if "question" not in body:
            pair = [self.found(body[key]) for key in ("measurement", "other")]
            main = pair[0]["metrics"][0]
            gap = ml_quest.difference(*pair, main["name"], main["form"])
            return {"gap": asdict(gap), "gap_reason": gap.reason}
        self.answered.append(body)
        numbers = {
            "new": body["measurement"],
            "other": body["other"],
            "current": body["current"],
            "simple": body["simple"][0],
        }
        if not {item for item in numbers.values() if item} <= set(self.kept):
            raise HTTPException(404, "無い測った結果")
        found = {
            key: self.kept[number] if number else None
            for key, number in numbers.items()
        }

        return self.judge(body["question"], found)


class Measuring(Rows):
    """前のモデルと同じ行で測ってから, 次の問いに答える人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        rows = [[str(index), str(index % 2)] for index in range(4 * HELD)]
        write_rows(Path(self.source), [ROWS[0], *rows])
        self.meter = Meter()
        self.widen = self.same_table

    async def same_table(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        推論の段階の代わりに, 問題のデータが新しいモデルの学習した表のままで, 足し
        た列が無いことを返す関数

        Parameters
        ----------
        bundle: str
            評価の行を取り分けたモデルの推論パッケージの識別子
        body: dict[str, Any]
            evaluation, source, learned_bundle, directory など

        Returns
        ----------
        found: Any
            列の値を入れられない理由
        """
        assert "learned_bundle" in body
        found = {"total": HELD, "columns": [], "reason": NO_COLUMNS}

        return found

    def start(self, metric: dict[str, str] = ACCURACY, **extra: Any) -> str:
        """
        1 つ目の問いに答えて次の問題を作り, 推論まで済ませる関数

        Parameters
        ----------
        metric: dict[str, str] = ACCURACY
            評価の測る項目
        **extra: Any
            上書きする次の問いの項目

        Returns
        ----------
        problem: str
            2 つ目の問題の識別子
        """
        evaluation = {**self.draft()["draft"]["evaluation"], "metric": metric}
        asked = {"text": "長く学習すると良くなるか", "kind": "usable", **extra}
        done = self.answer(evaluation=evaluation, next_question=asked)
        problem = str(done["next"]["problem"])
        self.infer(problem, "good")

        return problem

    def infer(self, problem: str, level: str) -> None:
        """
        2 つ目の問題で推論を済ませる関数

        Parameters
        ----------
        problem: str
            問題の識別子
        level: str
            推論の結果の判定の色

        Returns
        ----------
        None
        """
        self.solved = problem
        self.results = [brief(level, id=SECOND)]
        self.bundles = {SECOND: NEW_BUNDLE}

    def measured(self, problem: str, **extra: Any) -> dict[str, Any]:
        """
        前のモデルと同じ行で測った下書きを読む関数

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
        body = {"kind": "usable", **extra}
        found = self.call("POST", f"/problems/{problem}/measurement", body)

        return dict(found)

    def decide(
        self,
        problem: str,
        verdict: Optional[str],
        seen: Mapping[str, Any],
        status: int = 201,
        **question: Any,
    ) -> dict[str, Any]:
        """
        測った結果を見てから, 2 つ目の問いの答えを確定する関数

        Parameters
        ----------
        problem: str
            問題の識別子
        verdict: Optional[str]
            「使ってよいか」の答え
        seen: Mapping[str, Any]
            見ていた下書き (measured の値)
        status: int = 201
            返るはずの状態の数
        **question: Any
            上書きする問いの項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        found = self.answer(
            problem,
            status,
            question={
                "text": "長く学習すると良くなるか",
                "kind": "usable",
                **question,
            },
            conclusion={
                **CONCLUSION,
                "verdict": verdict,
                "evidence": sent_evidence(seen),
            },
            next_question=None,
            measurement=seen["measurement"],
        )

        return found


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Measuring]:
    """
    一時ディレクトリを保存場所にした, 測ってから答える人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Measuring
        利用者
    """
    answers = Measuring(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_measured_draft(answers: Measuring) -> None:
    """
    2 つ目の問いの答えを決める画面で, 前のモデルと同じ行で測った結果が, 差と
    幅の文と, 答えの下書きになることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()

    # 測り終えるまでは, 推論の結果で下書きを埋めない
    seen = answers.draft(problem)
    assert (seen["measures"], seen["rows"]) == (True, HELD)
    assert seen["unmatched"] is None and seen["sets_aside"] is False
    assert (seen["verdicts"], seen["undecided"]) == ([], None)
    blank: dict[str, Any] = {
        "answer": "",
        "verdict": None,
        "evidence": [],
        "limits": [],
    }
    assert {key: seen["draft"][key] for key in blank} == blank
    assert answers.meter.asked == []

    found = answers.measured(problem, line=0.7)
    gap = "前のモデルより、100 件あたり 20 件多く当たります（差の幅は 14〜27 件）。"
    assert found["reason"] is None
    report = found["report"]
    assert (report["headline"], report["detail"]) == (gap, None)
    assert report["lead"] == (
        "どのモデルも学習に使っていない、評価用の同じ 100 行で測りました。"
    )
    assert [(row["name"], row["value"]) for row in report["rows"]] == [
        ("新しいモデル", "0.800"),
        ("前のモデル", "0.600"),
        ("今のやり方", None),
        ("簡単なやり方（常に「no」を返すモデル）", "0.450"),
    ]
    assert report["rows"][2]["note"] == "今のやり方が無い。"
    draft = found["draft"]
    assert draft["answer"] == f"使ってよい線に届いています。{gap}"
    assert (draft["verdict"], found["undecided"]) == ("good", None)
    assert found["verdicts"] == ["good", "unclear", "bad"]
    assert [item["kind"] for item in draft["evidence"]] == [
        "measurement",
        "result",
        "experiment",
    ]
    evidence = draft["evidence"][0]
    assert evidence["id"].startswith(f"m-{NEW_BUNDLE}-")
    assert evidence["problem"] == problem and evidence["path"] is None
    for words in (gap, "新しいモデルが 0.800", "前のモデルが 0.600", "100 行"):
        assert words in evidence["text"]
    # 推論の結果の限界も残る
    assert "件数が少ない。" in draft["limits"]

    # 頼んだ内容
    ((bundle, body),) = answers.meter.asked
    question = answers.draft(problem)["theme"]["questions"][1]
    evaluation = answers.draft(problem)["theme"]["evaluations"][0]
    assert (bundle, body["other_bundle"]) == (NEW_BUNDLE, "b-1")
    assert body["set_aside"] is True
    assert body["question"] == {
        "id": question["id"],
        "text": question["text"],
        "kind": "usable",
        "line": 0.7,
    }
    assert body["evaluation"]["data"] == evaluation["data"]
    assert body["evaluation"]["metric"]["name"] == "accuracy"
    assert "set_aside" not in body["evaluation"]
    version = ml_quest.evaluation_version(body["evaluation"])
    assert body["evaluation"]["version"] == version
    # 評価に使う行は, 新しいモデルの学習に入っていない
    held = {row[0] for row in read_rows(evaluation["data"]["source"])}
    rest = {row[0] for row in answers.data_of(problem)}
    assert len(held) == HELD and held.isdisjoint(rest)


def test_line_changed(answers: Measuring) -> None:
    """
    線や問い方を変えても測り直さず, 答えだけを求め直すことを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    first = answers.measured(problem, line=0.7)
    # 線が幅の中にあれば, まだ言い切れない
    unsure = answers.measured(problem, line=0.8, reuse=True)
    assert (unsure["verdicts"], unsure["draft"]["verdict"]) == ([], None)
    assert unsure["undecided"]["reason"] == UNDECIDED_ROWS.format(
        COMPARED_ROWS
    )
    assert "信頼区間が線をまたいでいます" in unsure["undecided"]["next"]
    assert unsure["measurement"] == first["measurement"]
    assert first["name"] == COMPARED_ROWS and COMPARED_ROWS in first["ground"]
    assert unsure["report"] == first["report"]
    missed = answers.measured(problem, line=0.95, reuse=True)
    assert missed["verdicts"] == ["bad"]
    assert missed["draft"]["verdict"] == "bad"

    # 線が無ければ, 簡単なやり方と比べるだけなので「使ってよい」は選べない
    lineless = answers.measured(problem, reuse=True)
    assert lineless["verdicts"] == ["unclear", "bad"]

    # 「どれにするか」は前のモデルと比べて選び, 「どうなっているか」は答えを
    # 求めない
    chosen = answers.measured(problem, kind="choose", reuse=True)
    gap = first["report"]["headline"]
    assert chosen["draft"]["answer"] == CHOICE_HEADS["first"] + gap
    assert chosen["undecided"] is None and chosen["verdicts"] == []
    same = answers.measured(problem, kind="choose", margin=0.5, reuse=True)
    assert same["draft"]["answer"].startswith(CHOICE_HEADS["same"])
    told = answers.measured(problem, kind="describe", reuse=True)
    assert told["draft"]["answer"] == gap

    assert len(answers.meter.asked) == 1
    assert len(answers.meter.answered) == 5
    sent = answers.meter.answered[0]
    evidence = first["draft"]["evidence"][0]
    assert sent["measurement"] == evidence["id"]
    assert sent["set_aside"] is True and sent["current"] is None
    assert sent["other"].startswith("m-b-1-")

    # 画面を開いたときと, 頼まれたときは, 測ってもらう
    answers.measured(problem)
    assert len(answers.meter.asked) == 2
    # 付け忘れると, 比べられないモデルを断ってもらえない
    sent_all = [body for _, body in answers.meter.asked]
    sent_all += answers.meter.answered
    assert all(body["set_aside"] is True for body in sent_all)


def test_confirm(answers: Measuring) -> None:
    """
    測った答えで確定でき, 根拠に測った結果が残ることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    # 今のやり方より良いと測れたら, 線が無くても使ってよいと答えられる
    answers.meter.hits["current"] = hits_of(55)
    found = answers.measured(problem)
    assert (found["draft"]["verdict"], found["needs_line"]) == ("good", False)
    theme = answers.decide(problem, "good", found)["theme"]
    question = theme["questions"][1]
    assert question["conclusions"][0]["verdict"] == "good"
    evidence = question["conclusions"][0]["evidence"]
    kinds = [item["kind"] for item in evidence]
    assert kinds == ["measurement", "result", "experiment"]
    assert evidence[0]["text"] == found["draft"]["evidence"][0]["text"]
    assert question["marks"] == [] and theme["questions"][0]["marks"] == []


def test_confirm_refused(answers: Measuring) -> None:
    """
    推論の結果の判定が緑でも, 測った答えがまだ分からなければ確定を断ることを
    確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    found = answers.measured(problem, line=0.8)
    refused = answers.decide(problem, "unclear", found, 400, line=0.8)
    assert UNDECIDED_ROWS.format(COMPARED_ROWS) in refused["detail"]
    assert (
        "測る件数を増やすと、はっきりすることがあります。" in refused["detail"]
    )

    # 測った答えより良い答えは選べず, 控えめな答えは選べる
    refused = answers.decide(problem, "good", found, 400)
    assert refused["detail"] == (
        "前のモデルと同じ行で測った結果が「条件付き」なので、選べる答えは"
        "「条件付き」「使えない」だけです。"
    )
    theme = answers.draft(problem)["theme"]
    path = f"/themes/{theme['id']}/questions/{theme['questions'][1]['id']}"
    body = {**CONCLUSION, "verdict": "good", "revision": theme["revision"]}
    refused = answers.call("POST", f"{path}/conclusions", body, 400)
    assert "前のモデルと同じ行で測った結果が" in refused["detail"]
    assert answers.decide(problem, "bad", found)["failure"] is None


def test_confirm_theme(answers: Measuring) -> None:
    """
    テーマの API から確定しても, 測った答えで決めることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.infer(problem, "unknown")
    answers.meter.hits["current"] = hits_of(55)
    theme = answers.draft(problem)["theme"]
    path = f"/themes/{theme['id']}/questions/{theme['questions'][1]['id']}"
    body = {**CONCLUSION, "verdict": "good", "revision": theme["revision"]}
    # 測った結果を根拠に入れずには, 確定できない
    refused = answers.call("POST", f"{path}/conclusions", body, 409)
    assert refused["detail"] == UNSEEN_ROWS
    body["evidence"] = sent_evidence(answers.measured(problem))
    done = answers.call("POST", f"{path}/conclusions", body, 201)
    assert done["questions"][1]["conclusions"][0]["verdict"] == "good"


@pytest.mark.parametrize("seen", [None, "m-old"])
def test_confirm_changed(answers: Measuring, seen: Optional[str]) -> None:
    """
    見ていない測った結果では, 答えを確定しないことを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者
    seen: Optional[str]
        見ていた測った結果の番号

    Returns
    ----------
    None
    """
    problem = answers.start()
    found = {**answers.measured(problem, line=0.7), "measurement": seen}
    refused = answers.decide(problem, "good", found, 409, line=0.7)
    assert refused["detail"] == (CHANGED_ROWS if seen else UNSEEN_ROWS)


def test_restart(answers: Measuring) -> None:
    """
    ML-Studio を起動し直して測った結果を忘れても, 同じ結果で確定できることを
    確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    found = answers.measured(problem, line=0.7)
    apis = {
        "problem": answers.problem_stage(),
        "train": answers.train_stage(),
        "infer": answers.infer_stage(),
    }
    with TestClient(
        create_studio_api(apis, themes_dir=answers.directory)
    ) as client:
        answers.client = client
        again = answers.measured(problem, line=0.7, reuse=True)
        assert again["measurement"] == found["measurement"]
        done = answers.decide(problem, "good", found, line=0.7)
    assert done["failure"] is None


def test_lost_numbers(answers: Measuring) -> None:
    """
    推論の段階の測った結果が消えていたら, 測り直して答えることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.measured(problem, line=0.7)
    answers.meter.kept.clear()
    found = answers.measured(problem, line=0.95, reuse=True)
    assert found["verdicts"] == ["bad"]
    assert len(answers.meter.asked) == 2


@pytest.mark.parametrize(
    ("new", "previous", "expected"),
    [
        (
            ["売れた数_lag7", "気温"],
            ["売れた数_lag7"],
            ONLY_NEW.format("気温"),
        ),
        (
            ["気温", "売れた数_lag7"],
            [
                "売れた数_lag1",
                "売れた数_lag2",
                "売れた数_lag3",
                "売れた数_lag4",
            ],
            ONLY_NEW.format("気温、売れた数_lag7")
            + ONLY_PREVIOUS.format(
                "売れた数_lag1、売れた数_lag2、売れた数_lag3 など 4 列"
            ),
        ),
        (["曜日", "気温"], ["気温", "曜日"], None),
        # 文や画像を受け取るモデルか, 列が分からないモデル
        (["気温"], [], None),
        (["気温"], None, None),
        (None, ["気温"], None),
    ],
)
def test_inputs(
    answers: Measuring,
    new: Optional[list[str]],
    previous: Optional[list[str]],
    expected: Optional[str],
) -> None:
    """
    2 つのモデルの片方だけが入力に使う列を, 名前だけで知らせることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者
    new: Optional[list[str]]
        新しいモデルが入力に使う列. 推論の段階が返さなければ None
    previous: Optional[list[str]]
        前のモデルが入力に使う列
    expected: Optional[str]
        出る文

    Returns
    ----------
    None
    """
    problem = answers.start()
    pairs = {NEW_BUNDLE: new, "b-1": previous}
    answers.columns = {
        key: names for key, names in pairs.items() if names is not None
    }
    found = answers.measured(problem, line=0.7)
    assert found["report"]["inputs"] == expected
    # 線だけを直して答えを求め直しても残る. 違いは事実なので, 答えの限界には入れない
    again = answers.measured(problem, line=0.95, reuse=True)
    assert again["report"]["inputs"] == expected
    assert len(answers.meter.asked) == 1
    assert expected not in again["cautions"]


def test_alone_inputs(answers: Measuring) -> None:
    """
    前のモデルと比べられなければ, 入力に使う列の違いを出さないことを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.columns = {NEW_BUNDLE: ["気温"], "b-1": ["曜日"]}
    answers.meter.gone = {"b-1"}
    found = answers.measured(problem, line=0.7)
    assert found["report"]["compared"] is False
    assert found["report"]["inputs"] is None


def test_number() -> None:
    """
    測ったもののどれか 1 つでも替わるか, 測れない理由が替われば, 測った結果の
    番号も替わることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    reply: dict[str, Any] = {
        "measurement": {"id": "m-new"},
        "other": {"measurement": {"id": "m-other"}},
        "current": {"measurement": None, "reason": "書いていません。"},
        "simple": {"candidates": ["m-simple"]},
        "gap_reason": None,
    }
    changes: list[dict[str, Any]] = [
        {},
        {"measurement": {"id": "m-new-2"}},
        {"other": {"measurement": {"id": "m-other-2"}}},
        {"other": None},
        {"other": None, "gap_reason": "前のモデルがありません。"},
        {"current": {"measurement": {"id": "m-current"}}},
        {"current": {"measurement": None, "reason": "読めません。"}},
        {"simple": {"candidates": ["m-simple", "m-simple-2"]}},
    ]
    numbers = {Measured({**reply, **change}).number() for change in changes}
    assert len(numbers) == len(changes)
    # 線を替えて答えだけを求め直しても, 番号は替わらない
    answered = Measured({**reply, "answer": {"value": "good"}})
    assert answered.number() == Measured(reply).number()
    assert Measured(None, "測れません。").number() is None


def test_unanswered(
    answers: Measuring, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    問いを送ったのに答えが返らなければ, 測った数は見せたまま, 推論の結果の判定
    で答えを決めずに, 答えられない理由を出すことを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者
    monkeypatch: pytest.MonkeyPatch
        答えを返さないようにするもの

    Returns
    ----------
    None
    """
    problem = answers.start()
    empty = {"answer": None, "answer_reason": "答えを求められません。"}
    monkeypatch.setattr(answers.meter, "judge", lambda *_: empty)
    for asked in ({"line": 0.95}, {"kind": "choose"}):
        found = answers.measured(problem, **asked)
        assert found["report"] is not None and found["reason"] is None
        assert found["verdicts"] == []
        reason = UNANSWERED.format(COMPARED_ROWS, empty["answer_reason"])
        assert found["undecided"] == {
            "reason": reason,
            "next": OPEN_AGAIN,
            "path": None,
        }
    # 前のモデルを測れなくても, 「使ってよいか」では比べられないことを理由にしない
    answers.meter.broken["b-1"] = LOST_FILE
    alone = answers.measured(problem, line=0.95)
    reason = UNANSWERED.format(ALONE_ROWS, empty["answer_reason"])
    assert alone["undecided"]["reason"] == reason
    answers.meter.broken.clear()

    # 「どうなっているか」では答えを求めないので, そのまま確定できる
    told = answers.measured(problem, kind="describe")
    assert told["measurement"] == found["measurement"]
    assert told["undecided"] is None
    answers.decide(problem, None, told, kind="describe")


@pytest.mark.parametrize(
    ("status", "detail", "reason"),
    [
        (400, "評価に使う行に、列「回数」がありません。", None),
        (500, "中の事情", UNMEASURED),
        (404, "無い推論パッケージ", LOST_BUNDLE),
    ],
)
def test_unmeasured(
    answers: Measuring, status: int, detail: str, reason: Optional[str]
) -> None:
    """
    測れないときは理由を返し, 推論の結果の判定で確定できることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者
    status: int
        推論の段階が返す状態の数
    detail: str
        推論の段階の文
    reason: Optional[str]
        画面に出す理由. 段階の文をそのまま出すなら None

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.refusal = HTTPException(status, detail)
    found = answers.measured(problem, line=0.8)
    assert found["reason"] == (reason or detail)
    assert found["measurement"] is None and found["report"] is None
    # 推論の結果の判定 (緑) で決める
    assert found["verdicts"] == ["good", "unclear", "bad"]
    assert (found["draft"]["verdict"], found["needs_line"]) == (
        "unclear",
        True,
    )
    kinds = [item["kind"] for item in found["draft"]["evidence"]]
    assert kinds == ["result", "experiment"]
    # 前のモデルと比べていないことを, 答えの限界に残す
    first, *others = found["draft"]["limits"]
    assert first == UNCOMPARED.format(found["reason"].split("。")[0] + "。")
    assert others[-1] == "件数が少ない。"
    asked = len(answers.meter.asked)

    # 線を替えても, 測れなかったものを何度も測らない
    lined = answers.measured(problem, line=0.7, reuse=True)
    assert len(answers.meter.asked) == asked
    assert UNVERIFIED_LINE in lined["draft"]["limits"]
    # 線が無いか, 問い方が違えば, 線のことは書かない
    for other in ({}, {"kind": "describe"}, {"kind": "choose"}):
        found = answers.measured(problem, reuse=True, **other)
        assert UNVERIFIED_LINE not in found["draft"]["limits"]
    # 「使ってよい」を選べなければ, 線に届いたかを断る必要も無い
    answers.results = [brief("bad")]
    unusable = answers.measured(problem, line=0.7, reuse=True)
    assert unusable["verdicts"] == ["bad"]
    assert UNVERIFIED_LINE not in unusable["draft"]["limits"]
    answers.results = [brief("good")]
    # 直した後に開き直せば測り直す
    answers.meter.refusal = None
    again = answers.measured(problem, line=0.7)
    assert again["report"] is not None and again["measurement"]
    assert UNVERIFIED_LINE not in again["draft"]["limits"]
    # 測れないものを見て書いた答えは, 測れるようになっていれば確定しない
    refused = answers.decide(problem, "good", lined, 409, line=0.7)
    assert refused["detail"] == UNSEEN_ROWS
    answers.meter.refusal = HTTPException(status, detail)
    done = answers.decide(problem, "good", lined, line=0.7)
    assert done["failure"] is None

    # 測れた結果を見て書いた答えは, 確定するときに測れなければ確定しない
    first = found["reason"].split("。")[0] + "。"
    refused = answers.decide(problem, "good", again, 409, line=0.7)
    assert refused["detail"] == UNCONFIRMED_ROWS.format(first)


@pytest.mark.parametrize("lost", ["other", "evidence", "experiment"])
def test_alone(answers: Measuring, lost: str) -> None:
    """
    前のモデルと比べられなくても, 新しいモデルは測れることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者
    lost: str
        前のモデルが分からない訳 (推論パッケージが消えた, 前の問いの答えを,
        推論の結果を根拠にせずに確定し直した, 実験だけを根拠に確定し直した)

    Returns
    ----------
    None
    """
    problem = answers.start()
    reason = LOST_OTHER
    if lost == "other":
        answers.meter.gone = {"b-1"}
    else:
        reason = NO_ANSWERED
        theme = answers.draft(problem)["theme"]
        path = f"/themes/{theme['id']}/questions/{theme['questions'][0]['id']}"
        body = {"answer": "確かめた", "revision": theme["revision"]}
        if lost == "experiment":
            run = {"kind": "experiment", "id": JOB, "problem": PROBLEM}
            body["evidence"] = [{**run, "text": "学習した実験"}]
        verdict = theme["questions"][0]["kind"] == "usable"
        answers.results.append(brief("good"))
        answers.solved = PROBLEM
        answers.call(
            "POST",
            f"{path}/conclusions",
            {**body, **({"verdict": "unclear"} if verdict else {})},
            201,
        )
        answers.infer(problem, "good")
    found = answers.measured(problem, line=0.7)
    report = found["report"]
    assert report["headline"] + (report["detail"] or "") == NO_GAP.format(
        reason
    )
    names = [row["name"] for row in found["report"]["rows"]]
    assert "前のモデル" not in names and names[0] == "新しいモデル"
    assert found["draft"]["verdict"] == "good"

    # 比べていないことを限界にも残す
    first = reason.split("。")[0] + "。"
    assert found["draft"]["limits"][0] == UNCOMPARED.format(first)
    assert found["cautions"][0] == UNCOMPARED.format(first)
    assert report["compared"] is False

    # 「どれにするか」は比べられなければ言い切れないので, 確定できない
    chosen = answers.measured(problem, kind="choose", reuse=True)
    undecided = chosen["undecided"]
    assert undecided["reason"] == UNDECIDED_CHOICE + first
    assert undecided["reason"] + undecided["next"] == UNDECIDED_CHOICE + reason
    assert answers.meter.answered == []
    refused = answers.decide(
        problem, None, chosen, 400, kind="choose", compare=["新", "前"]
    )
    assert UNDECIDED_CHOICE in refused["detail"]
    # 「どうなっているか」なら, 分かったことだけを残せる
    told = answers.measured(problem, kind="describe", reuse=True)
    done = answers.decide(problem, None, told, kind="describe")
    assert done["failure"] is None


def test_broken_new(answers: Measuring) -> None:
    """
    新しいモデルの推論パッケージのファイルが消えていたら, 長い場所の入った段階の
    文の代わりに, 作り直し方を理由にすることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.broken = {NEW_BUNDLE: LOST_FILE}
    # 推論の段階が読めると言うなら, 段階の文をそのまま出す
    found = answers.measured(problem, line=0.7)
    assert found["reason"] == LOST_FILE
    answers.unread = {NEW_BUNDLE}
    found = answers.measured(problem, line=0.7)
    assert found["reason"] == BROKEN_NEW and found["report"] is None
    assert found["verdicts"] == ["good", "unclear", "bad"]
    # 比べてもいないので, 「どれにするか」は確定できない
    chosen = answers.measured(problem, kind="choose", reuse=True)
    first, rest = BROKEN_NEW.split("。", 1)
    assert chosen["undecided"] == {
        "reason": f"{UNDECIDED_CHOICE}{first}。",
        "next": rest,
        "path": None,
    }


@pytest.mark.parametrize("unread", [True, False])
def test_broken_previous(answers: Measuring, unread: bool) -> None:
    """
    前のモデルを測れないときは, 比べられない訳を画面に出し, 答えの下書きには次に
    することを入れないことを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者
    unread: bool
        前のモデルの推論パッケージのファイルが消えているか. 偽なら, 評価に使う
        行の列が足りない

    Returns
    ----------
    None
    """
    problem = answers.start()
    why = "列 (回数) がありません。" + "データを選び直してください。"
    answers.meter.broken = {"b-1": LOST_FILE if unread else why}
    answers.unread = {"b-1"} if unread else set()
    found = answers.measured(problem, line=0.7)
    reason = BROKEN_OTHER if unread else why
    first = NO_GAP.format(reason.split("。")[0] + "。")
    report = found["report"]
    assert report["headline"] == first
    assert report["detail"] and first + report["detail"] == NO_GAP.format(
        reason
    )
    assert (found["reason"], found["draft"]["verdict"]) == (None, "good")
    assert found["name"] == ALONE_ROWS and ALONE_ROWS in found["ground"]
    unsure = answers.measured(problem, line=0.8, reuse=True)
    assert ALONE_ROWS in unsure["undecided"]["reason"]
    assert found["draft"]["answer"].endswith(first)
    evidence = found["draft"]["evidence"][0]["text"]
    assert first in evidence and reason not in evidence

    # ファイルを元に戻して開き直すと, 比べた結果に替わる
    answers.meter.broken, answers.unread = {}, set()
    again = answers.measured(problem, line=0.7)
    assert again["report"]["compared"] is True
    assert again["measurement"] != found["measurement"]


def test_unmatched(answers: Measuring) -> None:
    """
    評価に使う行を取り分けていない問題では測らず, 理由を返すことを確かめる
    関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    answers.split = None
    problem = answers.start()
    seen = answers.draft(problem)
    passed = seen["theme"]["questions"][1]["passed"]
    assert seen["measures"] is False
    assert seen["unmatched"] == passed["reason"] is not None
    # 次にすることの文は, 限界には入れない
    assert passed["again"] == INFER_AGAIN
    why = passed["reason"]
    assert seen["draft"]["limits"][0] == UNCOMPARED.format(why)
    assert seen["verdicts"] == ["good", "unclear", "bad"]
    refused = answers.client.post(
        f"/problems/{problem}/measurement", json={"kind": "usable"}
    )
    assert refused.status_code == 409
    assert refused.json()["detail"] == CHANGED_THEME
    assert answers.meter.asked == []

    # 1 つ目の問いには前のモデルが無いので, 測らず, 限界にも書かない
    before = answers.draft(PROBLEM)
    assert before["measures"] is False
    head = UNCOMPARED.format("")
    assert not any(item.startswith(head) for item in before["draft"]["limits"])


def test_same_time(answers: Measuring) -> None:
    """
    測っている間に線を直しても, 同じものを重ねて測らないことを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.seconds = 0.3
    with ThreadPoolExecutor(3) as pool:
        found = list(
            pool.map(
                lambda line: answers.measured(problem, line=line, reuse=True),
                (0.7, 0.8, 0.95),
            )
        )
    assert len(answers.meter.asked) == 1
    assert [item["verdicts"] for item in found] == [
        ["good", "unclear", "bad"],
        [],
        ["bad"],
    ]


def test_waits_alone(answers: Measuring) -> None:
    """
    測っている間も, ほかの API が待たされないことを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.seconds = 1.0
    done = threading.Event()

    def ask() -> None:
        answers.measured(problem, line=0.7)
        done.set()

    with ThreadPoolExecutor(1) as pool:
        asked = pool.submit(ask)
        while not answers.meter.asked:
            time.sleep(0.01)
        answers.draft(problem)
        assert not done.is_set()
        asked.result()


def test_home(answers: Measuring) -> None:
    """
    推論の結果の判定がはっきりしなくても, 測って答える問いは, 答えを決める画面
    へ進めることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    found = answers.measured(problem, line=0.7)
    answers.decide(problem, "good", found, line=0.7)
    answers.results = [
        brief("unknown", id="later", created_at="2999-01-01T00:00:00+09:00")
    ]
    seen = answers.draft(problem)
    assert (seen["renewed"], seen["measures"]) == (True, True)
    view = answers.call("GET", f"/problems/{problem}")
    assert view["theme"]["renewed"] is True
    assert view["theme"]["decidable"] is True


@pytest.mark.parametrize(
    ("detail", "positive", "names"),
    [
        ({"output_form": "class"}, None, ["accuracy", "loss"]),
        (
            {"output_form": "class"},
            "yes",
            ["accuracy", "loss", "precision", "recall"],
        ),
        ({"output_form": "value"}, None, ["mae", "rmse"]),
        ({"output_form": "text"}, None, ["cer"]),
        ({"output_form": "mask"}, None, []),
        ({}, None, []),
        # 並べ替えの答えは, 1 件に 1 つの正解が無い
        ({"output_form": "value", "ranking": {"k": 3}}, None, []),
    ],
)
def test_metric_choices(
    detail: dict[str, Any], positive: Optional[str], names: list[str]
) -> None:
    """
    測る項目の選択肢が, 推論の段階が測れるものだけになることを確かめる関数

    Parameters
    ----------
    detail: dict[str, Any]
        推論の結果の中身
    positive: Optional[str]
        陽性のクラス
    names: list[str]
        選べるはずの項目

    Returns
    ----------
    None
    """
    decision = {"type": "select", "positive": positive}
    settings = Settings("", {}, {"inference": {"decision": decision}})
    choices = metric_choices(settings, detail)
    assert [item["name"] for item in choices] == names
    # loss では比べられない相手があるので, 分類では accuracy から始める
    metric = {"name": "loss", "better": "lower"}
    first = names[0] if names else "loss"
    assert metric_draft(metric, choices)["name"] == first
    # 学習の指標が測れるものなら替えない
    for item in choices:
        if item["note"] is None:
            assert metric_draft(item, choices)["name"] == item["name"]


@pytest.mark.parametrize(
    ("asked", "used", "start", "line"),
    [
        (SELECT, SELECT, "precision", "0.139（13.9%）"),
        (TRIAGE, TRIAGE, "precision", "0.2（20%）"),
        # 損得が列の名前なら, 境は行ごとに違う
        ({**SELECT, "cost": "費用"}, SELECT, "precision", None),
        # どの行も得にならない損得
        ({**SELECT, "cost": 9000}, SELECT, "precision", None),
        # 推論の段階が損得で決めないか, 当たりの確率だけでは決まらない問題
        ({**SELECT, "effect_kind": "uplift"}, SELECT, "accuracy", None),
        (SELECT, {**SELECT, "effect_kind": "uplift"}, "accuracy", None),
        (SELECT, None, "accuracy", None),
        ({"type": "quantity", "positive": "はい"}, SELECT, "accuracy", None),
        ({**SELECT, "positive": None}, SELECT, "accuracy", None),
    ],
)
def test_gain_metric(
    asked: dict[str, Any],
    used: Optional[dict[str, Any]],
    start: str,
    line: Optional[str],
) -> None:
    """
    当たりと答える行を損得で決めて測る問題でだけ, 測る項目の下書きを precision
    にすることを確かめる関数

    Parameters
    ----------
    asked: dict[str, Any]
        問題の設定の意思決定
    used: Optional[dict[str, Any]]
        推論の段階が決めるのに使った意思決定. 決めていなければ None
    start: str
        学習の指標が loss のときの下書き
    line: Optional[str]
        precision に添える文にある境. 文が無ければ None

    Returns
    ----------
    None
    """
    settings = Settings("", {}, {"inference": {"decision": asked}})
    detail = {
        "output_form": "class",
        "decision": None if used is None else {"decision": used},
    }
    choices = metric_choices(settings, detail)
    gains = gain_decision(settings, detail) is not None
    assert gains is (start == "precision")

    def draft(name: str) -> str:
        metric = {"name": name, "better": "higher"}
        return str(metric_draft(metric, choices, gains)["name"])

    # 線を書けないか, 測れない学習の指標だけを替える
    assert [draft("loss"), draft("roc_auc")] == [start, start]
    assert draft("accuracy") == "accuracy"
    if gains:
        assert [draft("precision"), draft("recall")] == ["precision", "recall"]
    notes = {item["name"]: item["note"] for item in choices}
    assert (
        "使ってよいかを決められません" in (notes["accuracy"] or "")
    ) is gains
    shown = notes.get("precision")
    assert shown is None if line is None else line in str(shown)


def test_metric_draft(answers: Measuring) -> None:
    """
    初めての答えでだけ, 測る項目を選べることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    seen = answers.draft()
    assert seen["metrics"] == []
    assert seen["draft"]["evaluation"]["metric"]["name"] == "roc_auc"
    answers.detail = {"output_form": "class"}
    seen = answers.draft()
    assert [item["name"] for item in seen["metrics"]] == ["accuracy", "loss"]
    assert seen["draft"]["evaluation"]["metric"] == ACCURACY
    assert seen["metrics"][0]["note"] is None
    assert "今のやり方と簡単なやり方" in seen["metrics"][1]["note"]

    # 測る 1 つ目の問いは test_theme_first.py で確かめる
    answers.detail = {}
    problem = answers.start()
    answers.detail = {"output_form": "class"}
    assert answers.draft(problem)["metrics"] == []

    # 取り分けられない問題では, 同じ行で測らないので選ばせない
    Path(answers.source).unlink()
    answers.solved = "c" * 12
    lost = {"source": answers.source, "loader": "csv", "options": None}
    item = {"name": "別の問題", "theme": None, "data": lost}
    answers.problems[answers.solved] = item
    assert answers.draft(answers.solved)["metrics"] == []
