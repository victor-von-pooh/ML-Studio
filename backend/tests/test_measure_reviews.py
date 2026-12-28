from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_answers import CONCLUSION, PROBLEM, brief
from test_measures import (
    NEW_BUNDLE,
    SECOND,
    Measuring,
    hits_of,
    sent_evidence,
)

from ml_studio.answer_api import CHANGED_RESULT
from ml_studio.theme_measures import (
    ALONE_ROWS_NOW,
    CHANGED_ROWS,
    FIRST_ROWS,
    KEEP_NOTHING,
    KEEP_UNDECIDED,
    LOST_RESULT,
    NEW_RESULT,
    NO_ANSWERED,
    OTHER_ANSWER,
    UNCHECKED_ROWS,
    UNREACHED,
    UNSEEN_ROWS,
    UNSET_ROWS,
)
from ml_studio.theme_results import UNDECIDED_CHOICE

# 答えを確定したときの, 2 つ目の問いの問い方と線
ASKED: dict[str, dict[str, Any]] = {
    "lined": {"kind": "usable", "line": 0.7},
    "lineless": {"kind": "usable"},
    "choose": {"kind": "choose", "compare": ["新しいモデル", "前のモデル"]},
    "describe": {"kind": "describe"},
}

# 使う人が, 下書きに書き足した言葉と限界
WORDS = "現場の感覚とも合う。"
OWN_LIMIT = "夜の問い合わせでは確かめていない。"

# 確定した後に替えるもののうち, 答えを見直す必要があるもの. 測った結果が残って
# いる推論パッケージを同じ場所で作り直した場合 (..._rebuilt) は, テーマに何も
# 書かれない
CHANGES = (
    "previous",
    "previous_rebuilt",
    "previous_lost",
    "new",
    "new_rebuilt",
    "line",
    "metric",
    "guard",
    "rows",
    "unset",
)

# 比べられなくなって, 言い切れない組み合わせ
UNCOMPARABLE = ("choose", "previous_lost")


class Reviewing(Measuring):
    """答えを確定した後に, 元にしたものを替えて見直す人"""

    def settled(self, name: str) -> str:
        """
        2 つ目の問いの答えを, 書き足した言葉と一緒に確定する関数

        Parameters
        ----------
        name: str
            ASKED の鍵

        Returns
        ----------
        problem: str
            2 つ目の問題の識別子
        """
        self.meter.hits["current"] = hits_of(55)
        problem = self.start(**ASKED[name])
        self.settle(problem, self.look(problem))

        return problem

    def question(self, problem: str) -> dict[str, Any]:
        """
        テーマに残っている, 2 つ目の問いを読む関数

        Parameters
        ----------
        problem: str
            2 つ目の問題の識別子

        Returns
        ----------
        question: dict[str, Any]
            question_view の値
        """
        question = self.draft(problem)["theme"]["questions"][1]

        return dict(question)

    def look(self, problem: str) -> dict[str, Any]:
        """
        答えを決める画面を開いて, テーマに書いてある問いで測る関数

        Parameters
        ----------
        problem: str
            2 つ目の問題の識別子

        Returns
        ----------
        found: dict[str, Any]
            測る問いでは measured の値, でなければ GET の応答 (番号は None)
        """
        seen = self.draft(problem)
        if not seen["measures"]:
            return {**seen, "measurement": None, "report": None}
        question = seen["theme"]["questions"][1]
        found = self.measured(
            problem, **{key: question[key] for key in ("kind", "line")}
        )

        return found

    def settle(
        self,
        problem: str,
        seen: dict[str, Any],
        status: int = 201,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        見ている下書きに言葉を書き足して, 答えを確定する関数

        Parameters
        ----------
        problem: str
            2 つ目の問題の識別子
        seen: dict[str, Any]
            見ている下書き (look の値)
        status: int = 201
            返るはずの状態の数
        **extra: Any
            上書きする答えの項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        question = self.question(problem)
        names = ("text", "kind", "line", "margin", "compare")
        draft = seen["draft"]
        usable = question["kind"] == "usable"
        found = self.answer(
            problem,
            status,
            question={name: question[name] for name in names},
            conclusion={
                "answer": draft["answer"] + WORDS,
                "verdict": draft["verdict"] if usable else None,
                "limits": [*draft["limits"], OWN_LIMIT],
                "evidence": sent_evidence(seen),
                **extra,
            },
            next_question=None,
            measurement=seen["measurement"],
        )

        return found

    def keep(self, problem: str, status: int = 200) -> Any:
        """
        テーマの画面で「このままでよい」を押す関数

        Parameters
        ----------
        problem: str
            2 つ目の問題の識別子
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        found: Any
            応答の JSON
        """
        theme = self.draft(problem)["theme"]
        path = f"/themes/{theme['id']}/questions/{theme['questions'][1]['id']}"

        return self.call(
            "POST", f"{path}/kept", {"revision": theme["revision"]}, status
        )

    def again(self, problem: str, **extra: Any) -> None:
        """
        1 つ目の問いの答えを確定し直す関数

        Parameters
        ----------
        problem: str
            2 つ目の問題の識別子
        **extra: Any
            上書きする答えの項目

        Returns
        ----------
        None
        """
        solved, results = self.solved, self.results
        self.solved, self.results = PROBLEM, [brief("good", id="first-2")]
        evidence = [{"kind": "result", "id": "first-2", "problem": PROBLEM}]
        self.answer(
            conclusion={**CONCLUSION, "evidence": evidence, **extra},
            next_question=None,
        )
        self.solved, self.results = solved, results

    def change(self, problem: str, name: str) -> None:
        """
        答えの元にしたものを, 1 つだけ替える関数

        Parameters
        ----------
        problem: str
            2 つ目の問題の識別子
        name: str
            CHANGES の値

        Returns
        ----------
        None
        """
        hits, theme = self.meter.hits, self.draft(problem)["theme"]
        if name == "previous":
            # 長く学習し直した前のモデルのほうが, 新しいモデルより良い
            hits["b-9"] = hits_of(95)
            self.bundles["first-2"] = "b-9"
            self.again(problem, answer="長く学習し直した答え")
        elif name == "previous_rebuilt":
            for bundle in {"b-1", "b-9"} & set(hits):
                hits[bundle] = hits_of(97)
        elif name == "previous_lost":
            self.meter.gone = {"b-1", "b-9"}
        elif name == "new":
            hits["b-3"] = hits_of(20)
            self.results = [
                brief("good", id="new-2", created_at="2999-01-01T00:00:00Z")
            ]
            self.bundles["new-2"] = "b-3"
        elif name == "new_rebuilt":
            for bundle in {NEW_BUNDLE, "b-3"} & set(hits):
                hits[bundle] = hits_of(25)
        elif name == "line":
            question = theme["questions"][1]
            names = ("text", "kind", "evaluation", "margin", "compare")
            self.call(
                "PUT",
                f"/themes/{theme['id']}/questions/{question['id']}",
                {
                    **{key: question[key] for key in names},
                    "premises": question["premises"],
                    "problem": problem,
                    "line": 0.95,
                    "revision": theme["revision"],
                },
            )
        elif name == "metric":
            other = {"name": "f1", "better": "higher"}
            self.edit_evaluation(theme, metric=other)
        elif name == "guard":
            guard = {"name": "recall", "better": "higher", "line": 0.99}
            self.edit_evaluation(theme, guards=[guard])
        else:
            # 元のデータを指し直すと, 評価用の行は取り分けていないことになる
            original = theme["evaluations"][0]["set_aside"]["original"]
            self.edit_evaluation(theme, data=original)
        if name == "rows":
            # 1 つ目の問いからもう一度進むと, 別の行が取り分けられる
            self.turns = {"b-1": 1, "b-9": 1}
            solved, results = self.solved, self.results
            self.solved, self.results = PROBLEM, [brief("good")]
            self.answer(
                conclusion=None,
                next_question={"text": "別の問い", "kind": "describe"},
            )
            self.solved, self.results = solved, results
            assert self.draft(problem)["measures"]
            for bundle in {NEW_BUNDLE, "b-3"} & set(hits):
                hits[bundle] = hits_of(30)


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Reviewing]:
    """
    一時ディレクトリを保存場所にした, 答えを見直す人を作る関数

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


def check_saved(answers: Reviewing, problem: str) -> None:
    """
    残っている答えの, 答えと文と根拠が, 今測った結果とそろうことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    problem: str
        2 つ目の問題の識別子

    Returns
    ----------
    None
    """
    now, question = answers.look(problem), answers.question(problem)
    latest = question["conclusions"][-1]
    assert question["marks"] == []
    assert now["keeps"] is True
    assert latest["answer"] == now["draft"]["answer"] + WORDS
    if question["kind"] == "usable":
        assert latest["verdict"] == now["draft"]["verdict"]
        assert latest["verdict"] in now["verdicts"]
    texts = [
        [item["text"] for item in evidence if item["kind"] == "measurement"]
        for evidence in (latest["evidence"], now["draft"]["evidence"])
    ]
    assert texts[0] == texts[1]
    if now["report"] is not None:
        (words,) = texts[0]
        assert now["report"]["headline"] in words
        assert now["report"]["headline"] in latest["answer"]
        for row in now["report"]["rows"]:
            assert row["value"] is None or row["value"] in words


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("asked", list(ASKED))
def test_changed(answers: Reviewing, asked: str, change: str) -> None:
    """
    答えを確定した後に元にしたものを 1 つ替えると, 前の答えも根拠もそのままは
    残せず, 確定し直した答えが今測った結果とそろうことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    asked: str
        問い方と線 (ASKED の鍵)
    change: str
        替えるもの (CHANGES の値)

    Returns
    ----------
    None
    """
    if change == "line" and asked not in ("lined", "lineless"):
        pytest.skip("線を使わない問い方")
    problem = answers.settled(asked)
    check_saved(answers, problem)
    old = answers.look(problem)
    before = answers.question(problem)
    answers.change(problem, change)

    # 画面は, 前の答えではなく, 今測った結果の下書きを出す
    now = answers.look(problem)
    assert now["keeps"] is False

    # 見直しの印が付いていても, 「このままでよい」では残せない
    marked = answers.question(problem)["marks"]
    if marked:
        refused = answers.keep(problem, 409)
        stuck = (asked, change) == UNCOMPARABLE
        step = KEEP_UNDECIDED if stuck else KEEP_NOTHING
        assert refused["detail"].endswith(step)
        if change == "unset":
            assert refused["detail"] == UNSET_ROWS + step
        assert answers.question(problem)["marks"] == marked

    # 前の下書きのままでは, 番号を今のものにしても確定できない
    measures = now["measurement"] != old["measurement"]
    if measures:
        refused = answers.settle(problem, old, 409)
        words = (CHANGED_ROWS, CHANGED_RESULT)
        assert refused["detail"] in words
        mixed = {**old, "measurement": now["measurement"]}
        usable = before["kind"] == "usable"
        verdict = now["draft"]["verdict"] if usable else None
        status = 400 if (asked, change) == UNCOMPARABLE else 409
        answers.settle(problem, mixed, status, verdict=verdict)
    else:
        assert change == "line"
        answers.settle(problem, old, 400)
    assert answers.question(problem)["conclusions"] == before["conclusions"]

    # 今の下書きなら確定できて, 前の答えも残る. 比べられなくなった「どれに
    # するか」だけは, 言い切れないので確定できない
    if (asked, change) == UNCOMPARABLE:
        assert UNDECIDED_CHOICE in now["undecided"]["reason"]
        refused = answers.settle(problem, now, 400)
        assert UNDECIDED_CHOICE in refused["detail"]
        return
    answers.settle(problem, now)
    check_saved(answers, problem)
    after = answers.question(problem)["conclusions"]
    assert after[:-1] == before["conclusions"]


def test_changed_in_turn(answers: Reviewing) -> None:
    """
    1 つずつ替えて確定し直すことを続けても, いつも今測った結果とそろうことを
    確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    for change in CHANGES:
        answers.change(problem, change)
        now = answers.look(problem)
        # 線を替えても, 前から届いていなければ同じことが言える
        assert now["keeps"] is (change == "line")
        answers.settle(problem, now)
        check_saved(answers, problem)
    assert len(answers.question(problem)["conclusions"]) == len(CHANGES) + 1


def test_reasked(answers: Reviewing) -> None:
    """
    前に確定した答えは, 問い方を替えた下書きには入れないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    assert answers.look(problem)["keeps"] is True
    assert answers.measured(problem, kind="describe")["keeps"] is False


@pytest.mark.parametrize("change", ["previous", "new", "metric"])
def test_changed_while_open(answers: Reviewing, change: str) -> None:
    """
    画面を開いた後に測るものが替わったら, 線を直しただけのときも, 覚えている
    結果から答えを求めずに測り直すことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    change: str
        替えるもの (CHANGES の値)

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    before = answers.look(problem)
    answers.change(problem, change)
    now = answers.measured(problem, line=0.6, reuse=True)
    assert now["measurement"] != before["measurement"]
    assert now["measurement"] == answers.look(problem)["measurement"]


@pytest.mark.parametrize("asked", list(ASKED))
def test_kept(answers: Reviewing, asked: str) -> None:
    """
    測った数も言えることも変わらない直しなら, 「このままでよい」で前の答えを
    残せることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    asked: str
        問い方と線 (ASKED の鍵)

    Returns
    ----------
    None
    """
    problem = answers.settled(asked)
    theme = answers.draft(problem)["theme"]

    # 測る条件の書き方だけを直すと, 測った結果の番号は変わっても数は同じ
    answers.edit_evaluation(theme, conditions="平日の昼に測る")
    now = answers.look(problem)
    assert now["keeps"] is True
    assert answers.question(problem)["marks"] != []
    answers.keep(problem)
    check_saved(answers, problem)

    # 前の問いの答えの文だけが変わった
    answers.bundles["first-2"] = "b-1"
    answers.again(problem, answer="言い方を直した答え")
    assert answers.question(problem)["marks"] != []
    answers.keep(problem)
    check_saved(answers, problem)

    # 確定し直すときの根拠は, 今測った結果の番号になる
    answers.settle(problem, now)
    (sent, *_) = answers.question(problem)["conclusions"][-1]["evidence"]
    assert sent["id"] == now["draft"]["evidence"][0]["id"]


@pytest.mark.parametrize(
    ("line", "kept"), [(0.65, True), (0.8, False), (None, False)]
)
def test_kept_line(answers: Reviewing, line: Any, kept: bool) -> None:
    """
    線を直しても同じことが言えるときだけ, 「このままでよい」を選べることを
    確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    line: Any
        直した線
    kept: bool
        このままにできるか

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    theme = answers.draft(problem)["theme"]
    question = theme["questions"][1]
    names = ("text", "kind", "evaluation", "margin", "compare", "premises")
    answers.call(
        "PUT",
        f"/themes/{theme['id']}/questions/{question['id']}",
        {
            **{key: question[key] for key in names},
            "problem": problem,
            "line": line,
            "revision": theme["revision"],
        },
    )
    assert answers.look(problem)["keeps"] is kept
    if kept:
        answers.keep(problem)
        check_saved(answers, problem)
        return
    refused = answers.keep(problem, 409)["detail"]
    if line is not None:
        # 0.8 では言い切れないので, 見直す画面でも確定できない. 次の問いへは,
        # 前の答えを残したまま進める
        stuck = answers.look(problem)["undecided"]
        words = stuck["reason"] + stuck["next"]
        assert refused == words + KEEP_UNDECIDED
        answers.answer(
            problem,
            conclusion=None,
            next_question={"text": "次の問い", "kind": "describe"},
        )
        return
    if line is None:
        # 今のやり方より良いので「使ってよい」は選べるが, 文が合わない
        assert refused == OTHER_ANSWER + KEEP_NOTHING


def test_kept_low(answers: Reviewing) -> None:
    """
    線を下げて, 前より良い答えを言えるようになったときも, 「届いていない」と
    書いた答えをそのままにはしないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start(line=0.95)
    found = answers.look(problem)
    assert found["draft"]["verdict"] == "bad"
    answers.settle(problem, found)
    theme = answers.draft(problem)["theme"]
    question = theme["questions"][1]
    names = ("text", "kind", "evaluation", "margin", "compare", "premises")
    answers.call(
        "PUT",
        f"/themes/{theme['id']}/questions/{question['id']}",
        {
            **{key: question[key] for key in names},
            "problem": problem,
            "line": 0.5,
            "revision": theme["revision"],
        },
    )
    refused = answers.keep(problem, 409)["detail"]
    assert refused == OTHER_ANSWER + KEEP_NOTHING


@pytest.mark.parametrize("measured", [True, False])
def test_kept_renewed(answers: Reviewing, measured: bool) -> None:
    """
    新しい推論の結果が出たら, 測った数が同じでも, 前の答えをそのままには
    せず, 新しい結果で確定し直すことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    measured: bool
        前のモデルと同じ行で測る問いか

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    if not measured:
        answers.change(problem, "unset")
        answers.settle(problem, answers.look(problem))
    theme = answers.draft(problem)["theme"]
    answers.edit_evaluation(theme, conditions="平日の昼に測る")
    answers.results = [
        brief("good", id="new-2", created_at="2999-01-01T00:00:00Z")
    ]
    answers.bundles["new-2"] = NEW_BUNDLE
    now = answers.look(problem)
    assert now["keeps"] is False
    assert (now["report"] is not None) is measured
    refused = answers.keep(problem, 409)["detail"]
    assert refused == NEW_RESULT + KEEP_NOTHING
    answers.settle(problem, now)
    assert answers.question(problem)["marks"] == []


def test_kept_unready(answers: Reviewing) -> None:
    """
    測らない問いでも, 推論の結果の判定から選べなくなった答えは, このままに
    できないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    answers.change(problem, "unset")
    answers.settle(problem, answers.look(problem))
    theme = answers.draft(problem)["theme"]
    answers.edit_evaluation(theme, conditions="平日の昼に測る")
    answers.results = [brief("bad")]
    refused = answers.keep(problem, 409)["detail"]
    assert refused.endswith(KEEP_NOTHING)
    answers.results = [brief("good")]
    answers.keep(problem)
    assert answers.question(problem)["marks"] == []


def test_kept_unmeasured(answers: Reviewing) -> None:
    """
    測り直せないか, 推論の結果が消えていれば, 測って確定した答えをこのままに
    できないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    theme = answers.draft(problem)["theme"]
    answers.edit_evaluation(theme, conditions="平日の昼に測る")
    answers.meter.gone = {NEW_BUNDLE}
    refused = answers.keep(problem, 409)["detail"]
    assert refused.startswith(UNCHECKED_ROWS.format("推論の結果の元の"))
    assert refused.endswith(KEEP_NOTHING)
    # 推論の結果が無ければ, 見直す画面でも確定できない
    answers.meter.gone = set()
    answers.results = []
    refused = answers.keep(problem, 409)["detail"]
    assert refused == UNCHECKED_ROWS.format(LOST_RESULT) + KEEP_UNDECIDED


def test_theme_api(answers: Reviewing) -> None:
    """
    テーマの API から確定するときも, 今測った結果でない根拠を断ることを確かめる
    関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.settled("describe")
    old = answers.look(problem)
    answers.change(problem, "previous_rebuilt")
    theme = answers.draft(problem)["theme"]
    path = f"/themes/{theme['id']}/questions/{theme['questions'][1]['id']}"
    body = {"answer": "分かったこと", "revision": theme["revision"]}
    evidence = sent_evidence(old)
    for sent in (evidence, evidence[1:], []):
        refused = answers.call(
            "POST", f"{path}/conclusions", {**body, "evidence": sent}, 409
        )
        words = CHANGED_ROWS if sent == evidence else UNSEEN_ROWS
        assert refused["detail"] == words
    now = sent_evidence(answers.look(problem))
    twice = [now[0], *now]
    answers.call(
        "POST", f"{path}/conclusions", {**body, "evidence": twice}, 409
    )
    done = answers.call(
        "POST", f"{path}/conclusions", {**body, "evidence": now}, 201
    )
    saved = done["questions"][1]["conclusions"][-1]["evidence"][0]
    assert saved["text"] == now[0]["text"]


def test_before_measuring(answers: Reviewing) -> None:
    """
    推論の結果だけで確定した答えも, 測れるようになったら, 測った結果で確定し
    直すことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    answers.meter.gone = {NEW_BUNDLE}
    problem = answers.settled("lined")
    first = answers.question(problem)["conclusions"][0]
    assert "measurement" not in [item["kind"] for item in first["evidence"]]
    assert answers.look(problem)["keeps"] is True
    answers.meter.gone = set()
    theme = answers.draft(problem)["theme"]
    answers.edit_evaluation(theme, conditions="平日の昼に測る")
    now = answers.look(problem)
    assert now["keeps"] is False
    refused = answers.keep(problem, 409)["detail"]
    assert refused == FIRST_ROWS + KEEP_NOTHING
    answers.settle(problem, now)
    check_saved(answers, problem)


def test_late(answers: Reviewing, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    時間内に測り終わらなかったものは, 確定するときにもう一度待たせず, 画面を
    開き直すと待つことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの

    Returns
    ----------
    None
    """
    problem = answers.start(line=0.7)
    monkeypatch.setattr("ml_studio.theme_measures.MEASURE_SECONDS", 0.05)
    answers.meter.seconds = 0.4
    late = answers.look(problem)
    assert late["reason"] == UNREACHED
    asked = len(answers.meter.asked)
    answers.settle(problem, late)
    assert len(answers.meter.asked) == asked
    answers.meter.seconds = 0.0
    assert answers.look(problem)["report"] is not None


def test_lost_previous_answer(answers: Reviewing) -> None:
    """
    前の問いの答えの根拠から推論の結果が無くなったら, 比べた答えをそのままに
    しないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    answers.again(problem, answer="自分で確かめた答え", evidence=[])
    refused = answers.keep(problem, 409)["detail"]
    assert refused == ALONE_ROWS_NOW.format(NO_ANSWERED) + KEEP_NOTHING
    found = answers.look(problem)
    assert NO_ANSWERED in found["report"]["headline"]
    assert found["draft"]["evidence"][1]["id"] == SECOND
