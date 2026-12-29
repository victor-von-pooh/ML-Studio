"""2 つのモデルが作ったものを人が見比べた結果で, 次の問いに答えることのテスト"""

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, Optional

import pytest
from fastapi import FastAPI, HTTPException
from ml_provide import measurements
from ml_provide import side_by_side as sides
from test_answers import ANSWERS, CONCLUSION, HANDOFF, PROBLEM, Answers, brief
from test_measures import sent_evidence

from ml_studio.theme_measures import LOST_SIDES, OTHER_SIDES
from ml_studio.theme_records import EYE_METRIC
from ml_studio.theme_sides import (
    ADD_PAIRS,
    CHANGED_SIDES,
    COMPARE_FIRST,
    LOST_NEW,
    LOST_OTHER,
    NOT_COMPARED,
    NOT_SIDED,
    REMADE,
    SIDED_NAME,
    UNCLEAR,
    UNCOMPARED,
    UNREAD_COUNT,
)

# 2 つ目の問いの推論の結果と, 前のモデルと新しいモデルの推論パッケージ
SECOND = "result-second"
OLD, NEW = "b-1", "b-2"

# 見比べを断るときの, 推論の段階の文
REFUSED = "2 つの推論パッケージの中身が同じなので、見比べても差は出ません。"

ONE_PERSON = "見た人は 1 人です。"
ADDED = "30 組を数えて分からなかったので、30 組足しました。"
NOT_MADE = "30 組を数えて分からなかったので、組を足そうとしましたが、作れませんでした。"


class Counted:
    """見比べを数えて残した測った結果から, 本物と同じ返事をするもの"""

    def __init__(self) -> None:
        self.kept: dict[str, dict[str, Any]] = {}

    async def answer(self, body: dict[str, Any]) -> Any:
        """
        測った結果の番号から, 問いに答える関数

        Parameters
        ----------
        body: dict[str, Any]
            question, measurement, other

        Returns
        ----------
        reply: Any
            POST /measurements/answer の応答
        """
        measurements.check_question(body["question"], True)
        numbers = body["measurement"], body["other"]
        if not set(numbers) <= set(self.kept):
            raise HTTPException(404, "無い測った結果")
        new, old = ((number, self.kept[number]) for number in numbers)

        return measurements.comparison_view(
            body["question"], new, None, None, (old, None), False
        )


class Siding(Answers):
    """
    画像を作るモデル 2 つを見比べて, 次の問いに答える人

    推論の段階の代わりは, 組を並べて人が答える所だけ. 数え方, 測った結果, 返事
    の形は ML-Provide のものを使う
    """

    def __init__(self, directory: Path):
        # 見比べの記録 (まだ始めていなければ None), 作り直す前の記録 (新しい順),
        # 始めたときと違う推論パッケージの今の様子, 始めるときに受けた内容, 断る
        # 状態と理由, 記録の 2 つの並びを逆にするか, 2 つのモデルに渡すデータの今の
        # 様子 (画像を作るモデルには渡さないので None)
        self.record: Optional[sides.Comparison] = None
        self.older: list[tuple[sides.Comparison, dict[str, str]]] = []
        self.now: dict[str, str] = {}
        self.started: list[dict[str, Any]] = []
        self.refusal: Optional[tuple[int, str]] = None
        self.reverse = False
        self.data_now: Optional[str] = None
        super().__init__(directory)
        self.meter = Counted()
        self.described = {"description": {"kind": "noise"}}
        self.detail = {"output_form": "image"}
        self.results = [brief("unknown")]

    def infer_stage(self) -> FastAPI:
        """
        見比べの API を足した, 推論の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = super().infer_stage()

        def view(
            record: sides.Comparison, now: Mapping[str, str]
        ) -> dict[str, Any]:
            states = [
                now.get(model.bundle, sides.SAME) for model in record.models
            ]
            return dict(
                sides.comparison_view(record, None, states, self.data_now)
            )

        @stage.get("/side-by-side")
        def records(bundle: str) -> list[Any]:
            found = list(self.older)
            if self.record is not None:
                found.insert(0, (self.record, self.now))
            return [
                view(record, now)
                for record, now in found
                if bundle in [model.bundle for model in record.models]
            ]

        @stage.post("/side-by-side")
        def start(body: dict[str, Any]) -> Any:
            if self.refusal is not None:
                raise HTTPException(*self.refusal)
            self.started.append(body)
            if self.record is None:
                names = body["bundles"]
                models = [
                    sides.Model(name, f"モデル {name}", None, f"mark-{name}")
                    for name in (names[::-1] if self.reverse else names)
                ]
                self.record = self.compared(models, body)
                self.record.made = len(self.record.pairs)
            return view(self.record, self.now)

        return stage

    def compared(
        self, models: list[sides.Model], body: Mapping[str, Any]
    ) -> sides.Comparison:
        """
        見比べの記録を作る関数

        Parameters
        ----------
        models: list[sides.Model]
            見比べる 2 つ
        body: Mapping[str, Any]
            始めるときに受けた内容

        Returns
        ----------
        record: sides.Comparison
            まだ答えの無い記録. 画像を作るモデルには, データを渡さない
        """
        assert set(body) == {"bundles"}
        record = sides.new_comparison("image", models, {})

        return record

    def remake(self, *bundles: str) -> None:
        """
        推論パッケージを, 同じ登録のまま違う中身に作り直す関数

        前の見比べの記録は残り, 次に始めると新しい記録になる

        Parameters
        ----------
        *bundles: str
            作り直す推論パッケージ

        Returns
        ----------
        None
        """
        assert self.record is not None
        self.older.insert(
            0, (self.record, dict.fromkeys(bundles, sides.CHANGED))
        )
        self.record = None

    def compare(self, new: int, old: int) -> None:
        """
        まだ答えていない組に答えて, 数え終える関数

        Parameters
        ----------
        new: int
            新しいモデルを選ぶ組の数
        old: int
            前のモデルを選ぶ組の数 (残りの組は, 同じくらい)

        Returns
        ----------
        None
        """
        record = self.record
        assert record is not None
        rest = [pair for pair in record.pairs if pair.choice is None]
        names = [model.bundle for model in record.models]
        for index, pair in enumerate(rest):
            pair.choice = "same"
            if index < new + old:
                wanted = names.index(NEW if index < new else OLD)
                pair.choice = "left" if pair.left == wanted else "right"
        now = f"2026-12-0{len(record.counts) + 1}T10:00:00+09:00"
        results = sides.counted_results(record, now)
        self.meter.kept.update(results)
        record.counts.append(
            sides.Count(len(record.pairs), now, [name for name, _ in results])
        )

    def begin(self, kind: str = "choose") -> str:
        """
        1 つ目の問いに人の目の評価で答え, 2 つ目の問題で推論まで済ませる関数

        Parameters
        ----------
        kind: str = "choose"
            2 つ目の問いの問い方

        Returns
        ----------
        problem: str
            2 つ目の問題の識別子
        """
        evaluation = {
            "name": "作った画像の評価",
            "metric": {"name": "人の目で見た良さ", "better": "higher"},
            "method": "human",
        }
        compare = ["新しいモデル", "前のモデル"] if kind == "choose" else []
        asked = {"text": "層を足すと良くなるか", "kind": kind}
        done = self.answer(
            evaluation=evaluation,
            next_question={**asked, "compare": compare},
        )
        problem = str(done["next"]["problem"])
        self.solved = problem
        self.results = [brief("unknown", id=SECOND)]
        self.bundles = {SECOND: NEW}

        return problem

    def seen(self, problem: str, kind: str = "choose") -> dict[str, Any]:
        """
        見比べの様子と, 答えの下書きを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子
        kind: str = "choose"
            問い方

        Returns
        ----------
        found: dict[str, Any]
            POST /problems/{problem}/measurement の応答
        """
        path = f"/problems/{problem}/measurement"

        return dict(self.call("POST", path, {"kind": kind}))

    def open(self, problem: str, status: int = 201) -> dict[str, Any]:
        """
        見比べるボタンを押す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 201
            返るはずの状態の数

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        path = f"/problems/{problem}/side-by-side"

        return dict(self.call("POST", path, {}, status))

    def settle(
        self,
        problem: str,
        seen: Mapping[str, Any],
        status: int = 201,
        kind: str = "choose",
        **extra: Any,
    ) -> dict[str, Any]:
        """
        見ていた下書きから, 2 つ目の問いの答えを確定する関数

        Parameters
        ----------
        problem: str
            問題の識別子
        seen: Mapping[str, Any]
            見ていた下書き (seen の値)
        status: int = 201
            返るはずの状態の数
        kind: str = "choose"
            問い方
        **extra: Any
            上書きする答えの項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        compare = ["新しいモデル", "前のモデル"] if kind == "choose" else []
        found = self.answer(
            problem,
            status,
            question={
                "text": "層を足すと良くなるか",
                "kind": kind,
                "compare": compare,
            },
            conclusion={
                **CONCLUSION,
                "verdict": "unclear" if kind == "usable" else None,
                "evidence": sent_evidence(seen),
                **extra,
            },
            next_question=None,
            measurement=seen["measurement"],
        )

        return found


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Siding]:
    """
    一時ディレクトリを保存場所にした, 見比べて答える人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Siding
        利用者
    """
    answers = Siding(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def latest(answers: Siding, problem: str) -> dict[str, Any]:
    """
    問題の付いた問いの, 最後に確定した答えを読む関数

    Parameters
    ----------
    answers: Siding
        利用者
    problem: str
        問題の識別子

    Returns
    ----------
    conclusion: dict[str, Any]
        確定した答え
    """
    view = answers.draft(problem)
    question = next(
        item
        for item in view["theme"]["questions"]
        if item["id"] == view["question"]
    )

    return dict(question["conclusions"][-1])


def test_reselected(answers: Siding) -> None:
    """
    同じ答えで引き継ぐモデルを選び直して別の問いを足しても, 先に作った問いは始まりに
    したモデルと見比べ続けることを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    answers.open(second)
    answers.compare(12, 2)
    made = []
    for text, pick in (("1 つ目", "previous"), ("2 つ目", "new")):
        seen = answers.seen(second)
        done = answers.answer(
            second,
            question={
                "text": "層を足すと良くなるか",
                "kind": "choose",
                "compare": ["新しいモデル", "前のモデル"],
            },
            conclusion={
                **CONCLUSION,
                "verdict": None,
                "evidence": sent_evidence(seen),
                "carries": pick,
            },
            next_question={"text": text, "kind": "describe"},
            measurement=seen["measurement"],
            previous=answers.draft(second)["previous"]["result"],
        )
        made.append(done["next"]["problem"])
    answers.results = [brief("unknown", id="result-later")]
    answers.bundles["result-later"] = "b-later"
    for problem, bundle in zip(made, (OLD, NEW), strict=True):
        answers.solved, answers.record = problem, None
        answers.open(problem)
        assert set(answers.started[-1]["bundles"]) == {"b-later", bundle}


def test_compare_first(answers: Siding) -> None:
    """
    見比べる前は「どれにするか」に答えられず, 始めた見比べの続きを開けることを
    確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者

    Returns
    ----------
    None
    """
    # 前のモデルが無い 1 つ目の問いでは, 今までと同じ
    assert answers.draft()["sided"] is False
    answers.open(PROBLEM, 409)
    problem = answers.begin()
    view = answers.draft(problem)
    assert (view["measures"], view["sided"]) == (True, True)
    assert view["previous"]["id"] == PROBLEM

    seen = answers.seen(problem)
    assert seen["sides"]["state"] == "none"
    assert (seen["measurement"], seen["name"]) == (None, None)
    assert seen["undecided"]["reason"] == UNCOMPARED
    assert seen["undecided"]["next"] == COMPARE_FIRST
    refused = answers.settle(problem, seen, 400)
    assert UNCOMPARED in refused["detail"]

    # 始めると見比べる画面のパスが返り, 答えた数が進む. 押し直しても続きになる
    path = answers.open(problem)["path"]
    assert answers.started == [{"bundles": [OLD, NEW]}]
    assert answers.record is not None
    assert path == f"/side-by-side/{answers.record.id}"
    answers.record.pairs[0].choice = "same"
    assert answers.open(problem)["path"] == path
    sides_now = answers.seen(problem)["sides"]
    assert sides_now["path"] == path
    assert sides_now["state"] == "answering"
    assert (sides_now["answered"], sides_now["total"]) == (1, 30)
    # 途中の数は出さない
    assert sides_now["rows"] == []


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(
    ("new", "old", "head", "gap", "improved"),
    [
        (22, 5, "新しいモデルを選びます。", "+57 ポイント（+30〜+75）", True),
        (
            5,
            22,
            "前のモデルのままにします。",
            "-57 ポイント（-75〜-30）",
            False,
        ),
    ],
)
def test_counted(
    answers: Siding,
    reverse: bool,
    new: int,
    old: int,
    head: str,
    gap: str,
    improved: bool,
) -> None:
    """
    見比べ終えると, 数えた結果と答えの下書きが入り, そのまま確定できることを
    確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者
    reverse: bool
        推論の段階の記録の, 2 つのモデルの並びが逆か
    new: int
        新しいモデルを選んだ組の数
    old: int
        前のモデルを選んだ組の数
    head: str
        答えの下書きの初めの文
    gap: str
        選ばれた割合の差
    improved: bool
        次の問いに, 新しいモデルを引き継ぐ下書きにするか

    Returns
    ----------
    None
    """
    answers.reverse = reverse
    problem = answers.begin()
    answers.open(problem)
    answers.compare(new, old)

    seen = answers.seen(problem)
    counted = (
        f"30 組を見比べて、新しいモデルが {new} 組、前のモデルが {old} 組、"
        "同じくらいが 3 組でした。"
    )
    assert seen["draft"]["answer"] == head + counted
    assert (seen["undecided"], seen["improved"]) == (None, improved)
    assert seen["worsened"] is not improved
    assert (seen["name"], seen["report"]) == (SIDED_NAME, None)
    assert seen["fixed"] == [ONE_PERSON]
    assert [row["count"] for row in seen["sides"]["rows"]] == [new, old, 3]
    assert gap in seen["sides"]["gap"]
    evidence = seen["draft"]["evidence"][0]
    assert evidence["kind"] == "measurement"
    assert evidence["text"] == counted + seen["sides"]["gap"]

    # 限界から消して送っても, 見た人の数は残る
    answers.settle(problem, seen, limits=["暗い絵は少ない"])
    kept = latest(answers, problem)
    assert kept["limits"] == [ONE_PERSON, "暗い絵は少ない"]
    again = answers.seen(problem)
    assert again["keeps"] is True
    assert again["measurement"] == seen["measurement"]


def test_added_pairs(answers: Siding) -> None:
    """
    はっきりしなければ「まだ分からない」になり, 1 度だけ足した組も答えに残る
    ことを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.open(problem)
    answers.compare(15, 10)
    seen = answers.seen(problem)
    assert seen["sides"]["can_add"] is True
    assert seen["undecided"]["reason"] == UNCLEAR.format(30)
    assert seen["undecided"]["next"] == ADD_PAIRS
    answers.settle(problem, seen, 400)

    # 足した組を見終えるまでは, 前に数えた結果も使わない
    assert answers.record is not None
    answers.record.pairs += sides.shuffled_pairs()
    answers.record.made = len(answers.record.pairs)
    waiting = answers.seen(problem)
    assert (waiting["measurement"], waiting["sides"]["answered"]) == (None, 30)
    assert waiting["sides"]["total"] == 60
    answers.compare(15, 11)
    seen = answers.seen(problem)
    assert seen["fixed"] == [ONE_PERSON, ADDED]
    assert {NOT_COMPARED, NOT_MADE} <= set(seen["unfit"])
    assert seen["sides"]["can_add"] is False
    assert seen["undecided"] == {
        "reason": UNCLEAR.format(60),
        "next": "",
        "path": None,
    }
    # 分からなかったことを「どうなっているか」に残して, 先へ進める
    told = answers.seen(problem, "describe")
    assert told["draft"]["answer"].startswith(
        "どちらが良いかは、まだ分かりません"
    )
    assert told["improved"] is False
    answers.settle(problem, told, kind="describe")
    assert latest(answers, problem)["limits"][:2] == [ONE_PERSON, ADDED]


@pytest.mark.parametrize("kind", ["usable", "describe"])
def test_not_compared(answers: Siding, kind: str) -> None:
    """
    見比べずに確定した答えには, 見比べていないことが限界に必ず残ることを確かめ
    る関数

    Parameters
    ----------
    answers: Siding
        利用者
    kind: str
        問い方

    Returns
    ----------
    None
    """
    problem = answers.begin(kind)
    seen = answers.seen(problem, kind)
    assert (seen["undecided"], seen["fixed"]) == (None, [NOT_COMPARED])
    assert NOT_COMPARED not in seen["draft"]["limits"]
    answers.settle(problem, seen, kind=kind, limits=[])
    assert latest(answers, problem)["limits"] == [NOT_COMPARED]

    # テーマの画面から確定しても残る. 書いてあれば重ねない
    theme = answers.themes()[0]
    question = theme["questions"][-1]
    path = f"/themes/{theme['id']}/questions/{question['id']}/conclusions"
    body = {
        **CONCLUSION,
        "verdict": "bad" if kind == "usable" else None,
        "evidence": sent_evidence(seen),
        "revision": theme["revision"],
    }
    for limits, kept in (
        ([], [NOT_COMPARED]),
        (["暗い", NOT_COMPARED], ["暗い", NOT_COMPARED]),
    ):
        view = answers.call("POST", path, {**body, "limits": limits}, 201)
        body["revision"] = view["revision"]
        assert latest(answers, problem)["limits"] == kept


def test_changed_sides(answers: Siding) -> None:
    """
    画面を開いた後に見比べ終えたら, 結果を見ずには確定できないことと, 確定した
    後に見比べたら, 前の答えのままにできないことを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin("describe")
    before = answers.seen(problem, "describe")
    answers.settle(problem, before, kind="describe")
    answers.open(problem)
    answers.compare(22, 5)
    refused = answers.settle(problem, before, 409, kind="describe")
    assert refused["detail"] == CHANGED_SIDES
    after = answers.seen(problem, "describe")
    assert after["keeps"] is False
    assert NOT_COMPARED in after["unfit"]
    assert ONE_PERSON not in after["unfit"]
    # 前の答えの限界をそのまま送っても, 見比べていないことは外れる
    limits = latest(answers, problem)["limits"]
    assert limits[0] == NOT_COMPARED
    answers.settle(problem, after, kind="describe", limits=limits)
    assert latest(answers, problem)["limits"] == [ONE_PERSON, *limits[1:]]


def test_unfit_limits(answers: Siding) -> None:
    """
    前の答えの限界に残っている見比べの文が, 今の様子に合わなければ, 確定する
    ときに外れることを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin("describe")
    answers.open(problem)
    answers.compare(15, 10)
    # 組を足そうとして, 作れなかった
    assert answers.record is not None
    answers.record.error = "作れませんでした。"
    seen = answers.seen(problem, "describe")
    assert seen["fixed"] == [ONE_PERSON, NOT_MADE]
    answers.settle(problem, seen, kind="describe", limits=["暗い"])

    # もう一度足したら作れたので, 作れなかったことは外れる
    answers.record.error = None
    answers.record.pairs += sides.shuffled_pairs()
    answers.record.made = len(answers.record.pairs)
    answers.compare(15, 11)
    seen = answers.seen(problem, "describe")
    limits = latest(answers, problem)["limits"]
    assert limits == [ONE_PERSON, NOT_MADE, "暗い"]
    answers.settle(problem, seen, kind="describe", limits=limits)
    limits = latest(answers, problem)["limits"]
    assert set(limits) == {ONE_PERSON, ADDED, "暗い"}

    # 見比べの記録を消したら, 見た人の数も組を足したことも外れる
    answers.record = None
    seen = answers.seen(problem, "describe")
    assert {ONE_PERSON, ADDED} <= set(seen["unfit"])
    answers.settle(problem, seen, kind="describe", limits=limits)
    assert latest(answers, problem)["limits"] == [NOT_COMPARED, "暗い"]


@pytest.mark.parametrize(
    ("bundles", "names"),
    [
        ([NEW], "新しいモデル"),
        ([OLD], "前のモデル"),
        ([OLD, NEW], "新しいモデルと前のモデル"),
    ],
)
def test_remade_bundle(
    answers: Siding, bundles: list[str], names: str
) -> None:
    """
    数え終えた後に推論パッケージが作り直されたら, 前の数では答えられず, もう一
    度見比べるよう案内することを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者
    bundles: list[str]
        作り直した推論パッケージ
    names: str
        案内に出る, 作り直したモデルの呼び方

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.open(problem)
    answers.compare(22, 5)
    counted = answers.seen(problem)
    assert counted["sides"]["notice"] == ""
    answers.settle(problem, counted)

    answers.remake(*bundles)
    seen = answers.seen(problem)
    assert (seen["measurement"], seen["reason"]) == (None, None)
    assert (seen["keeps"], seen["fixed"]) == (False, [NOT_COMPARED])
    assert seen["undecided"]["reason"] == UNCOMPARED
    view = seen["sides"]
    assert (view["state"], view["path"], view["rows"]) == ("none", None, [])
    assert view["notice"] == REMADE.format(names)
    # 作り直す前に開いた画面からも, 前の数では確定できない
    refused = answers.settle(problem, counted, 409)
    assert refused["detail"] == CHANGED_SIDES
    answers.settle(problem, seen, 400)

    # 見比べ直せば, 前の記録が残っていても, 今の数で答えられる
    answers.open(problem)
    assert answers.seen(problem)["sides"]["notice"] == ""
    answers.compare(5, 22)
    again = answers.seen(problem)
    counts = [row["count"] for row in again["sides"]["rows"]]
    assert counts == [5, 22, 3]
    answers.settle(problem, again)


def test_keep_sides(answers: Siding) -> None:
    """
    前提の答えが変わっても, 見比べた結果が同じなら前の答えのままにでき, 組を足
    したら, 見比べ終えていなくてもできないことを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者

    Returns
    ----------
    None
    """

    def keep(answer: str, status: int) -> Any:
        # 前提にした 1 つ目の答えを直すと, 2 つ目の問いに見直しの印が付く
        solved, results = answers.solved, answers.results
        answers.solved, answers.results = PROBLEM, [brief("good")]
        conclusion = {**CONCLUSION, "answer": answer}
        answers.answer(conclusion=conclusion, next_question=None)
        answers.solved, answers.results = solved, results
        theme = answers.draft(problem)["theme"]
        question = theme["questions"][1]
        assert question["marks"]
        path = f"/themes/{theme['id']}/questions/{question['id']}/kept"
        body = {"revision": theme["revision"]}
        return answers.call("POST", path, body, status)

    problem = answers.begin("describe")
    answers.open(problem)
    answers.compare(15, 10)
    seen = answers.seen(problem, "describe")
    answers.settle(problem, seen, kind="describe")
    assert keep("直した", 200)["questions"][1]["marks"] == []

    assert answers.record is not None
    answers.record.pairs += sides.shuffled_pairs()
    answers.record.made = len(answers.record.pairs)
    assert LOST_SIDES in keep("また直した", 409)["detail"]
    answers.compare(15, 11)
    assert OTHER_SIDES in keep("もう一度直した", 409)["detail"]


@pytest.mark.parametrize(
    ("lost", "reason"), [("new", LOST_NEW), ("old", LOST_OTHER)]
)
def test_lost_bundle(answers: Siding, lost: str, reason: str) -> None:
    """
    推論パッケージが残っていなければ, 見比べられない理由を出すことを確かめる
    関数

    Parameters
    ----------
    answers: Siding
        利用者
    lost: str
        残っていないモデル
    reason: str
        理由の文

    Returns
    ----------
    None
    """
    problem = answers.begin()
    if lost == "new":
        answers.bundles[SECOND] = ""
    else:
        answers.bundles["result-1"] = ""
    seen = answers.seen(problem)
    assert seen["reason"] == reason
    assert seen["undecided"]["reason"] == reason
    assert answers.open(problem, 409)["detail"] == reason


@pytest.mark.parametrize(
    ("bundle", "reason"), [(NEW, LOST_NEW), (OLD, LOST_OTHER)]
)
@pytest.mark.parametrize("sign", ["gone", "broken", "missing"])
def test_deleted_bundle(
    answers: Siding, sign: str, bundle: str, reason: str
) -> None:
    """
    推論パッケージの登録を消したか, ファイルを読めなければ, 登録し直すことを案内
    することを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者
    sign: str
        推論の段階の答え (登録が無い, 登録を読めない, 見比べの記録に無いと
        ある)
    bundle: str
        残っていない推論パッケージ
    reason: str
        理由の文

    Returns
    ----------
    None
    """
    problem = answers.begin()
    if sign == "missing":
        answers.open(problem)
        answers.compare(22, 5)
        answers.now = {bundle: sides.MISSING}
    else:
        (answers.gone if sign == "gone" else answers.unread).add(bundle)
        answers.refusal = (404, f"推論パッケージ {bundle} が見つかりません。")
        assert answers.open(problem, 409)["detail"] == reason
    seen = answers.seen(problem)
    assert (seen["measurement"], seen["reason"]) == (None, reason)
    assert seen["undecided"]["reason"] == reason
    view = seen["sides"]
    assert (view["state"], view["notice"]) == ("none", "")


@pytest.mark.parametrize(
    ("kind", "target", "eyed"),
    [
        ("noise", "image", True),
        # 表を作る問題と, 条件から画像を作る問題は見比べられない
        ("noise", "table", False),
        ("table", "image", False),
    ],
)
def test_eyed_draft(
    answers: Siding, kind: str, target: str, eyed: bool
) -> None:
    """
    評価の下書きを人の目で見た良さにするのは, 見比べて答えられる問題だけで, ほ
    かは課題の数字のままにすることを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者
    kind: str
        推論パッケージの種類
    target: str
        作るもの
    eyed: bool
        人の目で見た良さにするか

    Returns
    ----------
    None
    """
    part = {"role": "generate", "target_kind": target}
    answers.settings["parts"] = [{"handoff": {**HANDOFF, "part": part}}]
    answers.described = {"description": {"kind": kind}}
    drafted = answers.draft()["draft"]["evaluation"]
    name = EYE_METRIC["name"] if eyed else ANSWERS["issue.kpi.name"]
    assert (drafted["metric"]["name"], drafted["method"]) == (name, "human")


def test_refused_start(answers: Siding) -> None:
    """
    見比べを始められなければ, 推論の段階の理由をそのまま出し, 数えた結果を読め
    なければ, 答えの代わりにそのことを出すことを確かめる関数

    Parameters
    ----------
    answers: Siding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.refusal = (400, REFUSED)
    assert answers.open(problem, 409)["detail"] == REFUSED
    answers.refusal = None
    answers.open(problem)
    answers.compare(22, 5)
    answers.meter.kept.clear()
    seen = answers.seen(problem)
    assert (seen["measurement"], seen["reason"]) == (None, UNREAD_COUNT)


@pytest.mark.parametrize(
    ("described", "detail"),
    [
        ({"description": {"kind": "table"}}, {"output_form": "image"}),
        ({"description": {"kind": "noise"}}, {"output_form": "table"}),
    ],
)
def test_other_outputs(
    answers: Siding, described: dict[str, Any], detail: dict[str, Any]
) -> None:
    """
    ノイズから画像を作るモデルでなければ, 今までどおりに答えることを確かめる
    関数

    Parameters
    ----------
    answers: Siding
        利用者
    described: dict[str, Any]
        推論パッケージに足す項目
    detail: dict[str, Any]
        推論の結果の中身に足す項目

    Returns
    ----------
    None
    """
    problem = answers.begin("usable")
    answers.described, answers.detail = described, detail
    view = answers.draft(problem)
    assert (view["sided"], view["measures"]) == (False, False)
    assert (view["fixed"], len(view["verdicts"])) == ([], 3)
    assert answers.open(problem, 409)["detail"] == NOT_SIDED
