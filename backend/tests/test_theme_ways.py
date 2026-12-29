"""文を作る課題で, 前のモデルと比べる方法を選んで答えることのテスト"""

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, Optional

import pytest
from ml_provide import side_by_side as sides
from ml_provide.side_by_side_texts import UNCHECKED
from test_answers import ANSWERS, CONCLUSION, HANDOFF, PROBLEM, brief
from test_measures import Meter, sent_evidence
from test_theme_candidates import Lining
from test_theme_sides import (
    NEW,
    NOT_MADE,
    OLD,
    ONE_PERSON,
    SECOND,
    Counted,
    Siding,
)

from ml_studio.theme_records import EYE_METRIC
from ml_studio.theme_sides import (
    CHANGED_DATA,
    COMPARE_FIRST,
    NOT_COMPARED,
    UNCOMPARED,
)
from ml_studio.theme_ways import (
    EYE_SUFFIX,
    JUDGED_KEYS,
    NO_NUMBERS,
    NOT_CHOOSABLE,
)

# 数字で測る項目
CER = {"name": "cer", "better": "lower"}

# 使える 80 件のうち, 2 つのモデルの文が同じだった件と, 作れなかった件の数
SAME, FAILED = 50, 2
USED = 80

# 同じ文を外したことの文
ALIKE = (
    "80 件のうち 50 件は 2 つのモデルの文が同じだったので、違った 28 件だけを見比べ"
    "ました。"
)

# 課題の設定と, 1 つ目の問いに書いた目標は, 見比べでは確かめていない
GOAL = (
    "課題の設定に書いた目標「月の解約の件数を 1,340 件 / 月まで下げる」に届いている"
    "かは、見比べでは確かめていません。"
)
LINE = (
    "使ってよい線に決めた「CER が 0.7 以下」に届いているかは、見比べでは確かめてい"
    "ません。"
)


class Both(Meter):
    """数字で測ることも, 見比べを数えることもできる, 推論の段階の代わり"""

    def __init__(self) -> None:
        super().__init__()
        self.eyes = Counted()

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
        if body["measurement"] in self.eyes.kept:
            return await self.eyes.answer(body)

        return await super().answer(body)


class Reading(Siding, Lining):
    """文を作るモデル 2 つを, 数字か見比べで比べて, 次の問いに答える人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        self.both = Both()
        self.meter = self.both
        self.described = {"description": {"kind": "text"}}
        self.detail = {"output_form": "text"}
        self.results = [brief("good")]
        self.data_now = sides.SAME
        part = {"role": "predict", "target_kind": "text"}
        handoff: dict[str, Any] = {**HANDOFF, "part": part}
        self.settings["handoff"] = handoff

    def judge(self, key: str, value: Any) -> None:
        """
        問題の設定の答えを 1 つ足す関数

        Parameters
        ----------
        key: str
            問いの識別子
        value: Any
            答え

        Returns
        ----------
        None
        """
        questions = self.settings["questions"]
        assert isinstance(questions, list)
        questions.append({"id": key, "value": value})

    def compared(
        self, models: list[sides.Model], body: Mapping[str, Any]
    ) -> sides.Comparison:
        """
        渡されたデータから組を作り終えた, 見比べの記録を作る関数

        Parameters
        ----------
        models: list[sides.Model]
            見比べる 2 つ
        body: Mapping[str, Any]
            始めるときに受けた内容

        Returns
        ----------
        record: sides.Comparison
            まだ答えの無い記録
        """
        given = body["data"]
        assert Path(given["source"]).exists()
        data = sides.Data(
            given["source"], given["options"], "mark", USED, USED, SAME, FAILED
        )
        record = sides.new_comparison("text", models, {"seed": 1}, data)
        record.pairs = sides.shuffled_pairs(USED - SAME - FAILED)
        record.notes = [UNCHECKED]

        return record

    def infer(self, problem: str, level: str) -> None:
        """
        次の問題で推論を済ませ, その推論パッケージだけを登録する関数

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
        super().infer(problem, level)
        self.registered = [NEW]

    def read(self, new: int, old: int) -> None:
        """
        見比べて, 数え終える関数

        Parameters
        ----------
        new: int
            新しいモデルを選ぶ組の数
        old: int
            前のモデルを選ぶ組の数

        Returns
        ----------
        None
        """
        self.meter = self.both.eyes
        self.compare(new, old)
        self.meter = self.both

    def next(self, kind: str = "choose", line: Optional[float] = 0.7) -> str:
        """
        1 つ目の問いに数字で答え, 2 つ目の問題で推論まで済ませる関数

        Parameters
        ----------
        kind: str = "choose"
            2 つ目の問いの問い方
        line: Optional[float] = 0.7
            1 つ目の問いの使ってよい線

        Returns
        ----------
        problem: str
            2 つ目の問題の識別子
        """
        evaluation = {**self.draft()["draft"]["evaluation"], "metric": CER}
        compare = ["新しいモデル", "前のモデル"] if kind == "choose" else []
        asked = {"kind": "usable", "line": line}
        seen = self.call(
            "POST",
            f"/problems/{PROBLEM}/measurement",
            {**asked, "evaluation": evaluation},
        )
        done = self.answer(
            evaluation=evaluation,
            question={**asked, "text": "使ってよいか"},
            conclusion={
                **CONCLUSION,
                "verdict": seen["draft"]["verdict"],
                "evidence": sent_evidence(seen),
            },
            measurement=seen["measurement"],
            next_question={
                "text": "層を足すと良くなるか",
                "kind": kind,
                "compare": compare,
            },
        )
        problem = str(done["next"]["problem"])
        self.infer(problem, "good")

        return problem

    def choose(self, problem: str, way: str, status: int = 200) -> Any:
        """
        前のモデルと比べる方法を選ぶ関数

        Parameters
        ----------
        problem: str
            問題の識別子
        way: str
            numbers か eye
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        found: Any
            応答の JSON
        """
        theme = self.draft(problem)["theme"]
        path = f"/problems/{problem}/comparison-way"
        revision = theme["revision"] if theme else "-"

        return self.call(
            "POST", path, {"way": way, "revision": revision}, status
        )

    def used(self, problem: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """
        問題の付いた問いと, 問いが使う評価を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        used: tuple[dict[str, Any], dict[str, Any]]
            問いと評価
        """
        view = self.draft(problem)
        theme = view["theme"]
        question = next(
            item
            for item in theme["questions"]
            if item["id"] == view["question"]
        )
        evaluation = next(
            item
            for item in theme["evaluations"]
            if item["id"] == question["evaluation"]
        )

        return question, evaluation


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Reading]:
    """
    一時ディレクトリを保存場所にした, 文を作る課題の利用者を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Reading
        利用者
    """
    answers = Reading(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_numbers_first(answers: Reading) -> None:
    """
    良し悪しを人が決めると書いていない課題では, 今までどおり数字で測って答え, 見比べ
    も選べることを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    # 前のモデルが無い 1 つ目の問いでは選べない
    assert answers.draft()["way"] is None
    assert answers.choose(PROBLEM, "eye", 409)["detail"] == NOT_CHOOSABLE
    problem = answers.next()
    view = answers.draft(problem)
    assert view["way"] == {"now": "numbers", "numbers": True}
    assert (view["sided"], view["measures"]) == (False, True)
    seen = answers.seen(problem)
    assert (seen["sides"], seen["report"]["metric"]) == (None, "CER")
    assert len(view["theme"]["evaluations"]) == 1
    # 数字で測っている間は, 見比べを始められない
    answers.open(problem, 409)
    assert answers.started == []


def test_read_and_answer(answers: Reading) -> None:
    """
    見比べを選ぶと, 評価に取り分けた件を 2 つのモデルに渡して見比べ, 数えた結果で答
    えを確定でき, 1 つ目の問いの答えには見直しの印が付かないことを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next()
    before, measured = answers.used(problem)
    answers.choose(problem, "eye")
    question, used = answers.used(problem)
    assert used["id"] != measured["id"]
    assert (used["method"], used["metric"]["name"]) == (
        "human",
        EYE_METRIC["name"],
    )
    assert used["name"] == measured["name"] + EYE_SUFFIX
    # 比べる行は同じもので, 前のモデルと比べ続ける
    first, second = answers.draft(problem)["theme"]["questions"]
    assert (second["compares_with"], second["switched_from"]) == (
        first["id"],
        None,
    )
    assert [item["choice"] for item in second["next_choices"]] == ["new"]
    assert used["data"] == measured["data"]
    assert used["set_aside"] == measured["set_aside"]
    assert {**question, "evaluation": None} == {**before, "evaluation": None}
    theme = answers.draft(problem)["theme"]
    assert theme["evaluations"][0] == measured
    assert theme["questions"][0]["marks"] == []

    view = answers.draft(problem)
    assert view["way"] == {"now": "eye", "numbers": True}
    assert (view["sided"], view["measures"]) == (True, True)
    seen = answers.seen(problem)
    assert seen["sides"]["state"] == "none"
    assert seen["undecided"]["reason"] == UNCOMPARED
    assert seen["undecided"]["next"] == COMPARE_FIRST
    assert seen["fixed"] == [NOT_COMPARED]

    path = answers.open(problem)["path"]
    (body,) = answers.started
    assert body["bundles"] == [OLD, NEW]
    assert body["data"] == {
        "source": measured["data"]["source"],
        "options": measured["data"]["options"],
    }
    begun = answers.seen(problem)["sides"]
    # 数え終えるまでは, 確かめていないことをまだ言わない
    assert (begun["path"], begun["limits"]) == (path, [])
    answers.read(20, 4)
    seen = answers.seen(problem)
    counted = (
        f"{ALIKE}28 組を見比べて、新しいモデルが 20 組、前のモデルが 4 組、同じくら"
        "いが 4 組でした。"
    )
    assert seen["sides"]["alike"] == ALIKE
    assert seen["sides"]["gap"].startswith(
        "違った件だけで数えた、選ばれた割合の差"
    )
    assert seen["draft"]["answer"].endswith(counted)
    assert counted in seen["draft"]["evidence"][0]["text"]
    assert (seen["improved"], seen["undecided"]) == (True, None)
    assert seen["fixed"] == [
        ONE_PERSON,
        "見比べた組が 28 組と少ないので、差があっても分からないことがあります。",
        f"{ALIKE}選ばれた割合は、違った件だけでのものです。",
        UNCHECKED,
        GOAL,
        LINE,
    ]
    done = answers.settle(problem, seen)
    latest = done["theme"]["questions"][1]["conclusions"][-1]
    assert latest["limits"][: len(seen["fixed"])] == seen["fixed"]
    # 新しいモデルは数字で測っていない. 確定した後は方法を替えない
    assert {name for name, _ in answers.both.asked} == {OLD}
    assert answers.draft(problem)["way"] is None
    assert answers.choose(problem, "numbers", 409)["detail"] == NOT_CHOOSABLE


def test_back_to_numbers(answers: Reading) -> None:
    """
    数字に戻すと, 前の問いで使った評価と線に戻り, もう一度見比べを選んでも評価を足さ
    ないことを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next("usable")
    _, measured = answers.used(problem)
    answers.choose(problem, "eye")
    question, _ = answers.used(problem)
    assert question.get("line") is None
    answers.choose(problem, "numbers")
    question, used = answers.used(problem)
    assert (used, question["line"]) == (measured, 0.7)
    assert answers.seen(problem, "usable")["report"]["metric"] == "CER"
    answers.choose(problem, "eye")
    answers.choose(problem, "eye")
    assert len(answers.draft(problem)["theme"]["evaluations"]) == 2


def test_next_keeps_way(answers: Reading) -> None:
    """
    見比べて答えた後の次の問いでも, 同じ行を取り分けたまま見比べから始まり, 数字にも替
    えられることを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next()
    _, measured = answers.used(problem)
    answers.choose(problem, "eye")
    _, eyed = answers.used(problem)
    answers.open(problem)
    answers.read(20, 4)
    answers.settle(problem, answers.seen(problem))
    answers.solved = problem
    added = answers.answer(
        problem,
        question={
            "text": "層を足すと良くなるか",
            "kind": "choose",
            "compare": ["新しいモデル", "前のモデル"],
        },
        conclusion=None,
        next_question={"text": "もっと足すと良くなるか", "kind": "usable"},
    )
    third = str(added["next"]["problem"])
    question, used = answers.used(third)
    assert (used, question["passed"]["reason"]) == (eyed, None)
    answers.solved = third
    answers.infer(third, "good")
    assert answers.draft(third)["way"] == {"now": "eye", "numbers": True}
    answers.choose(third, "numbers")
    assert answers.used(third)[1] == measured


@pytest.mark.parametrize(
    ("key", "value", "eyed"),
    [
        (JUDGED_KEYS[0], "human", True),
        (JUDGED_KEYS[1], ["labels", "human"], True),
        (JUDGED_KEYS[0], "files", False),
        (JUDGED_KEYS[1], ["labels"], False),
    ],
)
def test_first_way(answers: Reading, key: str, value: Any, eyed: bool) -> None:
    """
    人の好みで良し悪しを決める課題でだけ, 初めから見比べが選ばれていて, 使う人が数字
    に替えた後の問いでは数字のままになることを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者
    key: str
        問いの識別子
    value: Any
        問題の設定の答え
    eyed: bool
        見比べから始まるか

    Returns
    ----------
    None
    """
    answers.judge(key, value)
    problem = answers.next()
    way = answers.draft(problem)["way"]
    assert way == {"now": "eye" if eyed else "numbers", "numbers": True}
    if not eyed:
        return
    # 見比べで始まっても, 評価の行は取り分けてあり, 学習には残りだけを使う
    question, used = answers.used(problem)
    assert used["set_aside"] is not None
    assert question["passed"]["reason"] is None

    answers.choose(problem, "numbers")
    seen = answers.seen(problem)
    done = answers.settle(problem, seen)
    theme = done["theme"]
    answers.solved = problem
    added = answers.answer(
        problem,
        question={
            "text": "層を足すと良くなるか",
            "kind": "choose",
            "compare": ["新しいモデル", "前のモデル"],
        },
        conclusion=None,
        next_question={"text": "もっと足すと良くなるか", "kind": "usable"},
    )
    third = str(added["next"]["problem"])
    assert len(added["theme"]["evaluations"]) == len(theme["evaluations"])
    answers.solved = third
    assert answers.used(third)[1]["metric"]["name"] == "cer"


def test_chosen_model(answers: Reading) -> None:
    """
    数字で並べたモデルから選んだものがあれば, 見比べに替えてもそのモデルを前のモデル
    と見比べ, 選んでいなければ一番新しいモデルを見比べることを確かめる関数. 見比べる
    問いでは, モデルを並べる表も, 推論していない学習の案内も出さない

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next()
    answers.results = [brief("good", id=name) for name in (SECOND, "r-3")]
    answers.bundles = {SECOND: NEW, "r-3": "b-3"}
    answers.registered = [NEW, "b-3"]
    done = {"problem_id": problem, "state": "completed"}
    answers.learned = tuple(
        {"id": f"a0000000000{number}", **done} for number in range(5)
    )
    view = answers.draft(problem)
    assert view["models"] == 2
    assert view["left_runs"] > 0
    answers.choose(problem, "eye")
    view = answers.draft(problem)
    assert (view["models"], view["left_runs"]) == (1, 0)

    path = f"/problems/{problem}/side-by-side"
    answers.call("POST", f"{path}?chosen={SECOND}", {}, 201)
    asked = {"kind": "choose", "chosen": SECOND}
    seen = answers.call("POST", f"/problems/{problem}/measurement", asked)
    assert seen["sides"]["path"] is not None
    assert seen["lineup"] is None
    # 見比べたのは選んだモデルなので, 一番新しいモデルの問いには使わない
    assert answers.seen(problem)["sides"]["path"] is None
    answers.record = None
    answers.open(problem)
    assert [item["bundles"] for item in answers.started] == [
        [OLD, NEW],
        [OLD, "b-3"],
    ]


def test_unclear_goes_on(answers: Reading) -> None:
    """
    見比べてもどちらが良いか分からないときに, 初めての答えでも見直しでも, 問い方を「ど
    うなっているか」に替えて, 分からなかったことを答えに残せることを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next()
    answers.choose(problem, "eye")
    answers.open(problem)
    answers.read(20, 4)
    answers.settle(problem, answers.seen(problem))

    # 新しいモデルを作り直して見比べ直したら, 差がはっきりしなかった
    answers.results = [brief("good", id="r-3")]
    answers.bundles, answers.registered = {"r-3": "b-3"}, ["b-3"]
    answers.record = None
    answers.open(problem)
    assert answers.record is not None
    for number, pair in enumerate(answers.record.pairs):
        pair.choice = "left" if number % 2 == pair.left else "right"
    answers.read(0, 0)
    seen = answers.seen(problem)
    assert seen["undecided"] is not None
    answers.settle(problem, seen, 400)
    told = answers.seen(problem, "describe")
    assert (told["undecided"], told["improved"]) == (None, False)
    assert told["draft"]["answer"].startswith(
        "どちらが良いかは、まだ分かりません"
    )
    done = answers.settle(problem, told, kind="describe")
    question = done["theme"]["questions"][1]
    assert question["kind"] == "describe"
    assert len(question["conclusions"]) == 2
    assert set(told["fixed"]) <= set(question["conclusions"][-1]["limits"])


def test_other_forms(answers: Reading) -> None:
    """
    文字起こしのように文でないものから文を作るモデルと, 文を仕分けるモデルでは, 方法を
    選べず, 人の好みで決める課題でも数字で測ることを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    answers.judge(JUDGED_KEYS[0], "human")
    answers.described = {"description": {"kind": "audio"}}
    problem = answers.next()
    assert answers.draft(problem)["way"] is None
    assert answers.used(problem)[1]["method"] == "fixed"
    answers.described = {"description": {"kind": "text"}}
    answers.detail = {"output_form": "class"}
    assert answers.draft(problem)["way"] is None
    assert answers.choose(problem, "eye", 409)["detail"] == NOT_CHOOSABLE


def test_classes_stay_numbers(answers: Reading) -> None:
    """
    正解を人が付けていても, 文を作らない課題では見比べから始めないことを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    answers.judge(JUDGED_KEYS[0], "human")
    handoff: dict[str, Any] = {**HANDOFF, "part": {"target_kind": "class"}}
    answers.settings["handoff"] = handoff
    problem = answers.next()
    assert answers.used(problem)[1]["method"] == "fixed"


def test_remade_problem(answers: Reading) -> None:
    """
    数字で始めた問いの問題を消して作り直しても, 比べる方法が替わらないことを確かめる
    関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next("usable")
    question, measured = answers.used(problem)
    theme = answers.draft(problem)["theme"]
    # 消した後に残るのは, 1 つ目の問題の推論の結果
    answers.judge(JUDGED_KEYS[0], "human")
    del answers.problems[problem]
    answers.solved, answers.results = PROBLEM, [brief("good")]
    answers.registered = [OLD]
    path = f"/themes/{theme['id']}/questions/{question['id']}/problem"
    revision = answers.call("GET", f"/themes/{theme['id']}")["revision"]
    made = answers.call("POST", path, {"revision": revision}, 201)
    again = made["questions"][1]
    assert again["problem"]["id"] != problem
    assert again["evaluation"] == measured["id"]


def test_no_model_before(answers: Reading) -> None:
    """
    前提にする問いが無く, 比べる前のモデルが無い問いでは, 方法を選べないことを確かめ
    る関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next("usable")
    question, _ = answers.used(problem)
    theme = answers.draft(problem)["theme"]
    keys = ("text", "kind", "evaluation", "line")
    sent = {key: question[key] for key in keys} | {
        "premises": [],
        "problem": problem,
        "revision": theme["revision"],
    }
    path = f"/themes/{theme['id']}/questions/{question['id']}"
    answers.call("PUT", path, sent)
    assert answers.draft(problem)["way"] is None
    assert answers.choose(problem, "eye", 409)["detail"] == NOT_CHOOSABLE


def test_changed_data(answers: Reading) -> None:
    """
    見比べを始めた後に評価のデータが変わったら, 前の見比べを使わず, 理由を出すことを確
    かめる関数. 別のデータでの見比べも使わない

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next()
    answers.choose(problem, "eye")
    answers.open(problem)
    answers.read(20, 4)
    assert answers.seen(problem)["sides"]["state"] == "counted"
    answers.data_now = sides.CHANGED
    seen = answers.seen(problem)["sides"]
    assert (seen["state"], seen["notice"]) == ("none", CHANGED_DATA)
    answers.data_now = sides.SAME
    record = answers.record
    assert record is not None and record.data is not None
    record.data = sides.Data("/data/other.csv", None, "mark", USED, USED)
    seen = answers.seen(problem)["sides"]
    assert (seen["state"], seen["notice"]) == ("none", "")


def test_old_limits_are_dropped(answers: Reading) -> None:
    """
    件数の入った見比べの限界は, 数が変われば前の答えのものを残さず, 使う人が書いた限界
    は残すことを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next()
    answers.choose(problem, "eye")
    answers.open(problem)
    answers.read(20, 4)
    old = [
        "見比べた組が 12 組と少ないので、差があっても分からないことがあります。",
        "3 件は、文を作れなかったモデルがあるので、見比べる組から外しました。",
        LINE.replace("0.7", "0.4"),
        NOT_MADE,
    ]
    mine = "短い文だけで見た。"
    seen = answers.seen(problem)
    done = answers.settle(problem, seen, limits=[*old, mine])
    limits = done["theme"]["questions"][1]["conclusions"][-1]["limits"]
    assert limits == [*seen["fixed"], mine]


def test_without_goals(answers: Reading) -> None:
    """
    目標も線も書いていない課題では, 確かめていない目標を限界に入れないことを確かめる
    関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    answers.settings["questions"] = [
        {"id": key, "value": value}
        for key, value in ANSWERS.items()
        if key != "issue.kpi.target"
    ]
    problem = answers.next(line=None)
    answers.choose(problem, "eye")
    answers.open(problem)
    answers.read(20, 4)
    assert answers.seen(problem)["fixed"][-1] == UNCHECKED


def test_no_numbers(answers: Reading) -> None:
    """
    数字で測る評価がテーマに無ければ, 見比べだけになることと, 見比べに使っている行
    は取り直さないことを確かめる関数

    Parameters
    ----------
    answers: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = answers.next()
    answers.choose(problem, "eye")
    # 1 つ目の問題を学習し直しても, 2 つ目の問いが使う行を替えない
    answers.solved = PROBLEM
    later = "2091-01-01T10:00:00+09:00"
    answers.results = [
        brief("good"),
        brief("good", id="r-2", created_at=later),
    ]
    answers.bundles["r-2"] = "r-2"
    answers.registered = [OLD, "r-2"]
    answers.both.hits["r-2"] = answers.both.hits[OLD]
    held = len(answers.asked)
    assert answers.draft()["renewed"] is True
    answers.call(
        "POST", f"/problems/{PROBLEM}/measurement", {"kind": "usable"}
    )
    assert len(answers.asked) == held

    answers.infer(problem, "good")
    theme = answers.draft(problem)["theme"]
    answers.edit_evaluation(theme, method="human", metric=EYE_METRIC)
    assert answers.draft(problem)["way"] == {"now": "eye", "numbers": False}
    assert answers.choose(problem, "numbers", 409)["detail"] == NO_NUMBERS
    assert SECOND == answers.draft(problem)["result"]["id"]
