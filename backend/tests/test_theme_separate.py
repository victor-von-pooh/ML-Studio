import asyncio
import shutil
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import ml_quest
import pytest
from fastapi import HTTPException
from ml_inference.widen import OTHER_VALUES
from ml_quest.conclusion import NOT_CHECKED, REACHED
from test_answers import CONCLUSION, NEXT, PROBLEM, brief
from test_measures import (
    HELD,
    NEW_BUNDLE,
    SECOND,
    hits_of,
    sent_evidence,
)
from test_theme_columns import ADDED, FROM_DATA, Widening
from test_theme_rows import read_rows, write_rows

from ml_studio import theme_traces
from ml_studio.theme_columns import (
    KEPT_PREFIX,
    WRITING_PREFIX,
    is_separated,
)
from ml_studio.theme_reports import (
    CHOICE_HEADS,
    HELD_ROWS,
    KEEP_NUMBERS,
    LEARN_AGAIN,
    LEARNED_BEFORE,
    NUMBERED_ROWS,
    PREVIOUS_AGAIN,
    REPLACED_ROWS,
    SAME_ROWS,
    SEPARATE_FIRST,
    TAKE_HELD,
    UNCHECKED_ANSWER,
    UNCHECKED_CHOICE,
    UNCHECKED_PREVIOUS,
    UNUSED_ROWS,
    unsure_text,
    untraced_text,
)
from ml_studio.theme_rows import REPLACED
from ml_studio.theme_separate import (
    COLUMNS_RESET,
    NOT_SEPARATED,
    NOTHING_HELD,
    UNREAD_HELD,
)
from ml_studio.theme_store import CHANGED_THEME, ThemeStore

# 足した列のほかの, 次の問題のデータの列
COLUMNS = ["member_id", "churned", ADDED]


class Separating(Widening):
    """列を足したデータから, 学習の前に評価に使う行を除く人"""

    def held(self, problem: str) -> dict[str, Any]:
        """
        問題のデータに入っている, 評価に使う行を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        view: dict[str, Any]
            応答の JSON
        """
        path = f"/problems/{problem}/evaluation-rows"

        return dict(self.call("GET", path))

    def take(self, problem: str, status: int = 200) -> dict[str, Any]:
        """
        問題のデータから, 評価に使う行を除く関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        view: dict[str, Any]
            応答の JSON
        """
        path = f"/problems/{problem}/evaluation-rows"

        return dict(self.call("POST", path, None, status))

    def record(self, problem: str) -> None:
        """
        問題の今のデータの場所を書いた, 成功の基準に答えていない problem.yaml を置く
        関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        None
        """
        saved = ml_quest.example_problem("解約の引き止め")
        saved["data"] = dict(self.problems[problem]["data"])
        saved = ml_quest.answer(saved, "verification.success", None)
        place = Path(self.file_of(problem))
        place.parent.mkdir(parents=True, exist_ok=True)
        ml_quest.save_problem(saved, place)

    def question(self, problem: str) -> dict[str, Any]:
        """
        問題の付いた問いの記録を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        question: dict[str, Any]
            テーマの中の問い
        """
        theme = self.draft(problem)["theme"]
        question = next(
            item
            for item in theme["questions"]
            if item["problem"] and item["problem"]["id"] == problem
        )

        return dict(question)

    def third(self, problem: str) -> str:
        """
        2 つ目の問いに答えて, 3 つ目の問いの問題を作る関数

        Parameters
        ----------
        problem: str
            2 つ目の問題の識別子

        Returns
        ----------
        made: str
            3 つ目の問題の識別子
        """
        seen = self.measured(problem)
        done = self.answer(
            problem,
            conclusion={
                **CONCLUSION,
                "verdict": seen["draft"]["verdict"],
                "evidence": sent_evidence(seen),
            },
            measurement=seen["measurement"],
            next_question={**NEXT, "text": "年代を足すと良くなるか"},
        )

        return str(done["next"]["problem"])


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Separating]:
    """
    一時ディレクトリを保存場所にした, 評価に使う行を除く人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Separating
        利用者
    """
    answers = Separating(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_held_rows_are_taken_out(answers: Separating) -> None:
    """
    列を足したデータに入っている評価の行を知らせ, 除いたデータに替えると, 評価の
    行を 1 つも外さずに測れることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    nothing = {
        "rows": 0,
        "total": 0,
        "others": 0,
        "rest_rows": 0,
        "columns": [],
        "unsure": None,
        "unit": "行",
        "replaced": False,
    }
    assert answers.held(problem) == {**nothing, "reason": None}
    assert answers.widened == []

    answers.swap(problem)
    # 使う列を絞ってある
    answers.problems[problem]["answers"] = {"information.columns": COLUMNS[:2]}
    found = {
        "rows": HELD,
        "total": HELD,
        "others": 0,
        "rest_rows": 3 * HELD,
        "columns": [ADDED],
        "reason": None,
        "unsure": None,
        "unit": "行",
        "replaced": True,
    }
    assert answers.held(problem) == found
    assert answers.held(problem) == found
    ((bundle, body),) = answers.widened
    assert bundle == "b-1" and "learned_bundle" not in body

    assert answers.take(problem) == {**found, "replaced": False}
    rows = answers.data_of(problem)
    assert len(rows) == 3 * HELD
    assert all(int(row[0]) % 4 for row in rows)
    stored = answers.problems[problem]
    assert stored["answers"] == {"information.columns": COLUMNS[:2]}
    assert answers.held(problem) == {**nothing, "reason": None}

    # 除いたときに書いた表で測るので, 学習した表のままかを 1 度だけ確かめる
    seen = answers.measured(problem, line=0.7)
    assert answers.filled() == 1
    assert seen["report"]["lead"].endswith(FROM_DATA)
    assert f"{HELD} 行" in seen["report"]["lead"]
    record = answers.question(problem)["separated"]
    (sent,) = [
        body
        for _, body in answers.meter.asked
        if body["evaluation"]["data"] == record["evaluation"]
    ]
    assert sent["left_out"] == 0
    assert record["columns"] == [ADDED] and record["left_out"] == {}
    answers.decide(problem, "good", seen, line=0.7)


def test_held_rows_are_told_before_answers(answers: Separating) -> None:
    """
    答えていない必須の問いがあっても, 評価の行が入ったデータに替えたことを, 答えた
    後と同じに知らせ, 除いたデータに替えられることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.problems[problem]["unfinished"] = True
    answers.record(problem)
    kept = answers.held(problem)
    assert (kept["rows"], kept["unsure"], kept["replaced"]) == (0, None, False)

    answers.swap(problem)
    answers.record(problem)
    told = answers.held(problem)
    assert (told["rows"], told["rest_rows"]) == (HELD, 3 * HELD)
    assert told["columns"] == [ADDED] and told["replaced"] is True
    answers.problems[problem]["unfinished"] = False
    assert answers.held(problem) == told

    answers.problems[problem]["unfinished"] = True
    answers.take(problem)
    assert len(answers.data_of(problem)) == 3 * HELD
    answers.record(problem)
    after = answers.held(problem)
    assert (after["rows"], after["replaced"]) == (0, False)

    # 評価の行が 1 つも入っていない表でも, 替えたことは分かる
    answers.swap(problem, missing=4 * HELD - 1, added=None)
    answers.record(problem)
    other = answers.held(problem)
    assert (other["rows"], other["replaced"]) == (0, True)


@pytest.mark.parametrize("broken", ["問題", "データ", "段階"])
def test_unread_data_is_told(answers: Separating, broken: str) -> None:
    """
    問題のデータを読めなければ, 評価の行が入っていないとは答えず, 確かめられないこと
    を知らせることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者
    broken: str
        読めないもの

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    item = answers.problems[problem]
    if broken == "問題":
        # 答えていない問いがあり, 問題のファイルも読めない
        item["unfinished"] = True
    elif broken == "データ":
        Path(item["data"]["source"]).unlink()
    else:
        answers.fail.add("view")
    if broken != "段階":
        told = answers.held(problem)
        assert (told["rows"], told["replaced"]) == (0, True)
        assert told["unsure"] == UNREAD_HELD
        assert answers.take(problem, 409)["detail"] == UNREAD_HELD
    else:
        # (一覧は答えるのに, 問題だけを答えないとき)
        assert answers.held(problem)["unsure"] == UNREAD_HELD
    assert answers.widened == []

    # データを入れていなければ, 比べるものが無い
    answers.fail.clear()
    item.update(unfinished=True, answers={"data.source": None})
    assert answers.held(problem)["unsure"] is None


def test_few_rows_lead_to_taking_out(answers: Separating) -> None:
    """
    測れる行が少なすぎて比べないときに, 除いたデータに替えることを案内し, 替え
    た後は学習し直すことだけを案内することを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    # 新しいモデルは評価の行の多くを学習に使った
    answers.learned = {4 * place for place in range(51)}
    answers.meter.hits[NEW_BUNDLE] = [None] * 51 + hits_of(80)[51:]
    seen = answers.measured(problem)
    assert seen["reason"].endswith(SEPARATE_FIRST)
    assert seen["separable"] is True

    # 替えただけで, まだ学習し直していない
    answers.table = answers.data_of(problem)
    answers.take(problem)
    seen = answers.measured(problem)
    assert seen["reason"] == LEARNED_BEFORE
    assert seen["separable"] is False


@pytest.mark.parametrize(
    ("changed", "numbered"),
    [(1, False), (40, False), (HELD, False), (1, True), (60, True)],
)
def test_changed_values_are_not_called_unused(
    answers: Separating,
    monkeypatch: pytest.MonkeyPatch,
    changed: int,
    numbered: bool,
) -> None:
    """
    評価の行が値の変わった形で問題のデータに入りうるときは, 学習に使っていないと
    言い切らず, 「使ってよい」とも答えないことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者
    monkeypatch: pytest.MonkeyPatch
        差し替えの道具
    changed: int
        値の変わった評価の行の数
    numbered: bool
        番号の列で, 評価の行と同じ人の行を見分けられるか

    Returns
    ----------
    None
    """
    lost, advice = HELD_ROWS.format("member_id", changed), TAKE_HELD
    if not numbered:
        monkeypatch.setattr(theme_traces, "held_numbers", lambda *_: {})
        lost, advice = untraced_text(changed, "churned"), KEEP_NUMBERS
    problem = answers.start()
    # (Rows は 4 行に 1 行を取り分ける)
    answers.swap(problem, changed=range(0, 4 * changed, 4), added=None)
    unsure = None if numbered else unsure_text(changed)
    assert answers.held(problem)["unsure"] == unsure
    answers.meter.needs = {}
    # 線だけを直して, 番号から答えを求め直したときも同じ
    for line, reuse in ((0.6, False), (0.7, True)):
        seen = answers.measured(problem, line=line, reuse=reuse)
        draft = seen["draft"]
        assert draft["verdict"] == "unclear"
        assert UNCHECKED_ANSWER in draft["answer"]
        assert draft["limits"].count(NOT_CHECKED) == 1
        assert lost in draft["limits"] and lost in seen["report"]["notes"]
        assert seen["report"]["lead"].startswith(SAME_ROWS.format(HELD)[:-1])
        assert seen["separable"] is numbered
    assert len(answers.meter.answered) == 1
    low = answers.measured(problem, line=0.95, reuse=True)["draft"]
    assert low["verdict"] == "bad"
    assert NOT_CHECKED in low["limits"]
    # 「どれにするか」では, 新しいモデルのほうが良く見えても選ばない
    chosen = answers.measured(problem, kind="choose", reuse=True)
    assert chosen["draft"]["answer"].startswith(UNCHECKED_CHOICE)
    assert chosen["undecided"]["reason"].endswith(UNCHECKED_CHOICE)
    assert chosen["undecided"]["next"] == advice
    answers.decide(
        problem, None, chosen, 400, kind="choose", compare=["新", "前"]
    )


@pytest.mark.parametrize("numbered", [False, True])
def test_mixed_model_is_not_carried(
    answers: Separating, monkeypatch: pytest.MonkeyPatch, numbered: bool
) -> None:
    """
    前のモデルよりはっきり良く測れても, 評価の行と同じ人の行が学習に使ったデータに
    あると分かっていれば, 「どうなっているか」で引き継ぐほうに選ばないことを確かめ
    る関数

    番号の列が無く, 混ざっているかを確かめられないだけなら選ぶ

    Parameters
    ----------
    answers: Separating
        利用者
    monkeypatch: pytest.MonkeyPatch
        差し替えの道具
    numbered: bool
        番号の列で, 評価の行と同じ人の行を見分けられるか

    Returns
    ----------
    None
    """
    if not numbered:
        monkeypatch.setattr(theme_traces, "held_numbers", lambda *_: {})
    problem = answers.start()
    answers.swap(problem, changed=range(160), added=None)
    answers.meter.needs = {}
    answers.meter.hits[NEW_BUNDLE] = hits_of(100)
    seen = answers.measured(problem, kind="describe")
    assert seen["improved"] is (not numbered)
    assert seen["separable"] is numbered
    assert NOT_CHECKED in seen["draft"]["limits"]


@pytest.mark.parametrize("changed", [1, 40, 60])
def test_changed_rows_are_taken_out(answers: Separating, changed: int) -> None:
    """
    評価の行の値が変わっていても, 番号の列で見分けて全て除き, 足した新しい行だけが
    残れば「使ってよい」と答えることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者
    changed: int
        値の変わった評価の行の数. 半分を超えたら, 推論の段階は分けられない

    Returns
    ----------
    None
    """
    problem = answers.start()
    # 値の変わった行と, 更新する前の行と, 新しい行を積んだ表
    answers.swap(problem, changed=range(0, 4 * changed, 4), added=None)
    source = Path(answers.problems[problem]["data"]["source"])
    header, rows = COLUMNS[:2], read_rows(str(source))
    kept = [["0", "0"]] if changed == 1 else []
    new = [[str(9000 + place), str(place % 2)] for place in range(50)]
    write_rows(source, [header, *rows, *kept, *new])
    if changed > HELD / 2:
        answers.reason = "推論の段階の理由。"
    taken = answers.take(problem)
    assert taken["rows"] == taken["total"] == HELD
    assert (taken["others"], taken["unsure"]) == (len(kept), None)
    left = {int(row[0]) for row in answers.data_of(problem)}
    assert all(number % 4 or number >= 9000 for number in left)
    assert len(left) == 3 * HELD + len(new)
    assert answers.held(problem)["unsure"] is None
    record = answers.question(problem)["separated"]
    assert record["numbers"] == ["member_id"]

    answers.meter.needs = {}
    seen = answers.measured(problem, line=0.7)
    assert seen["draft"]["verdict"] == "good"
    assert NOT_CHECKED not in seen["draft"]["limits"]
    texts = [item["text"] for item in sent_evidence(seen)]
    assert any(NUMBERED_ROWS.format("member_id") in item for item in texts)


@pytest.mark.parametrize("numbered", [False, True])
def test_new_rows_without_held_ones(
    answers: Separating, monkeypatch: pytest.MonkeyPatch, numbered: bool
) -> None:
    """
    渡した残りの行に新しい行を足した表では, 番号の列で見分けられるときだけ言い切り,
    見分けられないことは学習の前にも知らせることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者
    monkeypatch: pytest.MonkeyPatch
        差し替えの道具
    numbered: bool
        番号の列で見分けられるか

    Returns
    ----------
    None
    """
    if not numbered:
        monkeypatch.setattr(theme_traces, "held_numbers", lambda *_: {})
    problem = answers.start()
    answers.meter.needs = {}
    answers.swap(problem, added=None)
    source = Path(answers.problems[problem]["data"]["source"])
    header, rows = COLUMNS[:2], read_rows(str(source))
    rest = [row for row in rows if int(row[0]) % 4]
    new = [[str(9000 + place), str(place % 2)] for place in range(50)]
    write_rows(source, [header, *rest, *new])
    held = answers.held(problem)
    unsure = None if numbered else unsure_text(len(new))
    assert (held["rows"], held["reason"], held["unsure"]) == (0, None, unsure)
    seen = answers.measured(problem, line=0.7)
    assert seen["draft"]["verdict"] == ("good" if numbered else "unclear")
    noted = [item for item in seen["draft"]["limits"] if KEEP_NUMBERS in item]
    assert len(noted) == (0 if numbered else 1)


def test_rows_are_not_told_when_people_look(answers: Separating) -> None:
    """
    行を取り分けた後に, 人の目で見る評価に替えた問いでは, 評価の行のことも見分けられ
    ない行のことも知らせないことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    theme = answers.draft(problem)["theme"]
    changed = answers.edit_evaluation(theme, method="human")
    assert changed["evaluations"][0]["set_aside"] is not None
    held = answers.held(problem)
    assert (held["rows"], held["reason"], held["unsure"]) == (0, None, None)
    assert answers.widened == []


def test_previous_model_that_is_not_traced(answers: Separating) -> None:
    """
    前の問いのモデルが評価の行を学習に使っていないと言い切れなければ, 次の問いで前の
    モデルのままにするとも, 差が無いとも答えないことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.needs = {}
    answers.swap(problem, changed=range(160), added=None)
    third = answers.third(problem)
    # 2 つ目の問いの答えの根拠にした推論の結果は, そのまま残っている
    answers.solved = third
    answers.results = [brief("good", id="third")]
    answers.bundles["third"] = "b-3"
    for hits in (40, 100):
        answers.meter.hits["b-3"] = hits_of(hits)
        seen = answers.measured(third, kind="choose")
        assert UNCHECKED_PREVIOUS in seen["report"]["notes"]
        assert not any(
            KEEP_NUMBERS in item for item in seen["report"]["notes"]
        )
        if hits == 100:
            assert seen["undecided"] is None
            assert seen["draft"]["answer"].startswith(CHOICE_HEADS["first"])
            continue
        assert seen["undecided"]["next"] == PREVIOUS_AGAIN

    # 前の問いで, 評価の行を除いて学習し直してあれば, 今までどおりに答える
    answers.take(problem)
    answers.meter.hits["b-3"] = hits_of(40)
    seen = answers.measured(third, kind="choose")
    assert UNCHECKED_PREVIOUS not in seen["report"]["notes"]
    assert seen["draft"]["answer"].startswith(CHOICE_HEADS["second"])


def test_both_doubts(answers: Separating) -> None:
    """
    学習に使った行を見分けられず, 簡単なやり方よりはっきり良くもないときは, 理由
    を両方出すことを確かめる関数

    学習に使った行は, 簡単なやり方と比べた後で確かめる. 先に「条件付き」に下がっ
    ていても, 後の理由が抜けないようにする

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem, changed=range(4), added=None)
    answers.meter.needs = {}
    # 線には届いていても, 簡単なやり方との差は 3 行だけ
    answers.meter.hits.update({"simple": hits_of(57), NEW_BUNDLE: hits_of(60)})
    for line, reuse in ((0.5, False), (0.49, True)):
        draft = answers.measured(problem, line=line, reuse=reuse)["draft"]
        assert draft["verdict"] == "unclear"
        first, second = draft["answer"].split(UNCHECKED_ANSWER)
        assert first == REACHED
        assert second.startswith("また、簡単なやり方（")
        assert "よりはっきり良いとは言えません。" in second
        assert draft["limits"].count(NOT_CHECKED) == 1
    assert len(answers.meter.answered) == 1


@pytest.mark.parametrize("place", ["残り", "元の表", "除いた表"])
def test_data_replaced_after_learning(answers: Separating, place: str) -> None:
    """
    値の変わった表で学習した後に, データだけを正しい表に替えても, 学習に使ってい
    ないと言い切らず, 学習し直すことを案内することを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者
    place: str
        学習した後に替えた表

    Returns
    ----------
    None
    """
    problem = answers.start()
    rest = answers.problems[problem]["data"]
    answers.swap(problem, changed=range(160), added=None)
    answers.table = answers.data_of(problem)
    answers.swap(problem, added=None)
    if place == "残り":
        answers.problems[problem]["data"] = rest
    elif place == "除いた表":
        answers.take(problem)
    answers.meter.needs = {}
    seen = answers.measured(problem, line=0.7)
    if place == "除いた表":
        # 除いたときに書いた表では測らない
        assert seen["report"]["lead"] == SAME_ROWS.format(HELD)
    assert seen["draft"]["verdict"] == "unclear"
    assert REPLACED_ROWS in seen["draft"]["limits"]
    chosen = answers.measured(problem, kind="choose", reuse=True)
    assert chosen["undecided"]["next"] == LEARN_AGAIN

    # 今のデータで学習し直せば, 新しいモデルの推論パッケージに替わる
    answers.table = None
    answers.bundles[SECOND] = "b-3"
    answers.meter.hits["b-3"] = answers.meter.hits[NEW_BUNDLE]
    seen = answers.measured(problem, line=0.7)
    assert seen["draft"]["verdict"] == "good"
    assert NOT_CHECKED not in seen["draft"]["limits"]


def test_same_rows_are_traced(answers: Separating) -> None:
    """
    評価の行がそのまま問題のデータにあるか, 元の表に無い行が無ければ, 学習に使っ
    た行を見分けられるので, 今までどおりに答えることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.needs = {}
    # 渡した残りの行のまま. 学習した表のままかは, 同じデータでは 1 度だけ調べる
    for _ in range(2):
        seen = answers.measured(problem, line=0.7)
        assert seen["report"]["lead"] == UNUSED_ROWS.format(HELD)
        assert seen["draft"]["verdict"] == "good"
        assert answers.filled() == len(answers.widened) == 1

    # 評価の行も入った元の表で学習し直したが, たまたま学習には使わなかった表と,
    # 行を除いただけの表
    for missing in (0, 4, 240):
        answers.swap(problem, missing, order=-1, added=None)
        seen = answers.measured(problem, line=0.7)
        assert seen["report"]["lead"] == UNUSED_ROWS.format(HELD)
        assert seen["draft"]["verdict"] == "good"
        assert NOT_CHECKED not in seen["draft"]["limits"]

    # 除いたデータに替えた後も同じ
    answers.swap(problem, added=None)
    answers.take(problem)
    seen = answers.measured(problem, line=0.7)
    assert seen["report"]["lead"] == UNUSED_ROWS.format(HELD)


def test_original_table_is_gone(answers: Separating) -> None:
    """
    取り分けた元の表が書き換わっていても, 取り分けた 2 つの表の行だけなら言い切り,
    表を読めなければ控えめに答えることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.needs = {}
    source = Path(answers.source)
    source.write_text(source.read_text() + "9999,1\n")
    seen = answers.measured(problem, line=0.7)
    assert seen["draft"]["verdict"] == "good"
    for missing in (0, 4):
        answers.swap(problem, missing, order=-1, added=None)
        seen = answers.measured(problem, line=0.7)
        assert seen["draft"]["verdict"] == "good"

    data = answers.problems[problem]["data"]
    Path(data["source"]).write_text("")
    seen = answers.measured(problem, line=0.7)
    assert seen["draft"]["verdict"] == "unclear"
    assert not any(KEEP_NUMBERS in item for item in seen["draft"]["limits"])


def test_corrected_answers_are_traced(answers: Separating) -> None:
    """
    正解だけを直した表では, 学習に使った行を今も見分けられるので, 今までどおりに
    答えることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.needs = {}
    answers.swap(problem, changed=range(160), added=None)
    for target, verdict in (("churned", "good"), (None, "unclear")):
        answers.problems[problem]["target"] = target
        seen = answers.measured(problem, line=0.7)
        assert seen["draft"]["verdict"] == verdict


def test_added_column_that_is_not_learned(answers: Separating) -> None:
    """
    足した列を学習に使わなければ, 取り分けたままの行で測り, 学習した表のままかを
    確かめるために書いた表を残さないことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.meter.needs, answers.meter.trained = {}, COLUMNS[:2]
    seen = answers.measured(problem, line=0.7)
    assert seen["report"]["lead"] == UNUSED_ROWS.format(HELD)
    assert seen["draft"]["verdict"] == "good"
    assert answers.filled() == 1
    assert not any(
        place.name.startswith(WRITING_PREFIX) for place in answers.places()
    )


def test_found_rows_are_traced(answers: Separating) -> None:
    """
    足した列の値を入れて測るときも, 値の変わった評価の行がデータにある間は控えめに
    答え, 除いて学習し直した後は, 学習した表のままかを確かめられないときだけ控えめに
    答えることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem, changed=range(40))
    seen = answers.measured(problem, line=0.6)
    assert f"{HELD - 10} 行で測りました" in seen["report"]["lead"]
    assert seen["draft"]["verdict"] == "unclear"
    assert HELD_ROWS.format("member_id", 10) in seen["draft"]["limits"]

    # 除いたときに書いた表で測るとき
    answers.take(problem)
    answers.refusal = HTTPException(500, "答えない段階")
    for refused, verdict in ((True, "unclear"), (False, "good")):
        if not refused:
            answers.refusal = None
        seen = answers.measured(problem, line=0.6)
        assert f"{HELD - 10} 行で測りました" in seen["report"]["lead"]
        assert seen["draft"]["verdict"] == verdict
        assert (NOT_CHECKED in seen["draft"]["limits"]) is refused


def test_unanswered_stage_is_asked_again(answers: Separating) -> None:
    """
    学習した表のままかを推論の段階が答えなければ控えめに答え, もう一度開けば確か
    め直すことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.needs = {}
    for status in (500, 400):
        answers.refusal = HTTPException(status, "答えない段階")
        seen = answers.measured(problem, line=0.7)
        assert seen["draft"]["verdict"] == "unclear"
        assert NOT_CHECKED in seen["draft"]["limits"]
        assert not any(
            KEEP_NUMBERS in item for item in seen["draft"]["limits"]
        )
    answers.refusal = None
    seen = answers.measured(problem, line=0.7)
    assert seen["draft"]["verdict"] == "good"


def test_unused_column_after_taking_out(answers: Separating) -> None:
    """
    評価の行を除いたデータで学習し直せば, 足した列を使わないモデルでも, 除いたと
    きに書いた表で全ての行を測れることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.take(problem)
    answers.meter.needs = {}
    seen = answers.measured(problem, line=0.7)
    assert seen["report"]["lead"].startswith(UNUSED_ROWS.format(HELD))
    assert seen["draft"]["verdict"] == "good"
    assert NOT_CHECKED not in seen["draft"]["limits"]


def test_separated_rows_stay(answers: Separating) -> None:
    """
    除いたときに書いた表を記録がある間は消さず, 取り分け直した行や, 替えた後の
    データには使わないことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.take(problem)
    record = answers.question(problem)["separated"]
    place = Path(record["evaluation"]["source"]).parent
    assert not place.name.startswith(KEPT_PREFIX)
    assert Path(record["rest"]["source"]).parent == place

    # また別のデータに替えたら, 今のデータから書いてもらう
    answers.swap(problem, missing=1)
    assert answers.held(problem)["rows"] == HELD - 1
    answers.measured(problem)
    assert [("learned_bundle" in body) for _, body in answers.widened] == [
        False,
        False,
        True,
    ]
    assert place.is_dir()
    answers.take(problem)
    again = answers.question(problem)["separated"]
    assert again["left_out"] == {"missing": 1}
    # 問題を作ったときに渡した行の数は, 書き換えない
    assert answers.question(problem)["passed"]["evaluation_rows"] == HELD
    assert Path(again["evaluation"]["source"]).parent != place

    # 書いた表が消えたら, 使わずに書いてもらう
    shutil.rmtree(Path(again["evaluation"]["source"]).parent)
    answers.measured(problem)
    assert len(answers.widened) == 4


def test_rows_that_are_not_in_the_data(answers: Separating) -> None:
    """
    評価の行が入っていないデータでは何も出さず, 列を足したのに値を入れられない
    ときだけ理由を返すことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.reason = "半分より多く外れました。"
    found = answers.held(problem)
    assert (found["rows"], found["reason"]) == (0, answers.reason)
    assert answers.take(problem, 409) == {"detail": answers.reason}

    # 足した列が無ければ, 取り分けたままの行で測れる
    answers.changed = {"columns": []}
    answers.swap(problem, missing=4 * HELD - 1)
    found = answers.held(problem)
    assert (found["rows"], found["reason"]) == (0, None)
    reason = OTHER_VALUES.format("churned")
    assert answers.take(problem, 409) == {"detail": reason}

    # 評価の行が入っていれば, 分けられない理由を返されても, 中身で見分けて知らせる
    answers.swap(problem)
    source = Path(answers.problems[problem]["data"]["source"])
    source.write_text(source.read_text() + "9999,1,2\n")
    found = answers.held(problem)
    assert (found["rows"], found["reason"]) == (HELD, None)

    # 推論の段階が答えない間は, 知らせない
    answers.refusal = HTTPException(500, "答えない段階")
    source.write_text(source.read_text() + "9998,1,2\n")
    assert answers.held(problem)["rows"] == 0
    assert answers.take(problem, 502) == {"detail": NOT_SEPARATED}

    # テーマに付いていない問題と, 評価の行を取り分けた元の問題
    answers.problems["f" * 12] = {"name": "別の問題", "theme": None}
    assert answers.held("f" * 12)["rows"] == 0
    assert answers.take("f" * 12, 409) == {"detail": NOTHING_HELD}
    answers.refusal, answers.reason = None, None
    assert answers.held(PROBLEM)["total"] == 0
    assert answers.take(PROBLEM, 409) == {"detail": NOTHING_HELD}


def test_data_that_was_not_replaced(answers: Separating) -> None:
    """
    データを替えられなければ問題のデータはそのままで, もう一度押せば替えられる
    ことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    before = answers.data_of(problem)
    answers.fail = {"data"}
    assert answers.take(problem, 502) == {"detail": NOT_SEPARATED}
    assert answers.data_of(problem) == before
    assert answers.held(problem)["rows"] == HELD
    # 替わらなかったデータには, 残した記録を使わない
    answers.learned = {0}
    seen = answers.measured(problem)
    assert f"{HELD - 1} 行で測りました" in seen["report"]["lead"]

    answers.fail = set()
    answers.learned = set()
    assert answers.take(problem)["rows"] == HELD
    assert len(answers.data_of(problem)) == 3 * HELD


@pytest.mark.parametrize("times", [1, 2])
def test_columns_that_were_not_kept(
    answers: Separating, monkeypatch: pytest.MonkeyPatch, times: int
) -> None:
    """
    データを替えた後に使う列の答えを戻せなければもう一度送り, それでも戻せなけれ
    ば, データは替えたことと, 使う列を選び直すことを伝えるのを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者
    monkeypatch: pytest.MonkeyPatch
        答えを直す段階を断らせるもの
    times: int
        断る回数

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.problems[problem]["answers"] = {"information.columns": COLUMNS[:2]}
    guard, left = answers.guard, [None] * times

    def refuse(name: str) -> None:
        if name == "answers" and left:
            left.pop()
            raise HTTPException(500, "答えない段階")
        guard(name)

    monkeypatch.setattr(answers, "guard", refuse)
    kept = times == 1
    reply = answers.take(problem, 200 if kept else 502)
    assert len(answers.data_of(problem)) == 3 * HELD
    chosen = answers.problems[problem]["answers"]["information.columns"]
    assert chosen == (COLUMNS[:2] if kept else COLUMNS)
    assert kept or reply == {"detail": COLUMNS_RESET}


def test_linked_rows_are_counted(answers: Separating) -> None:
    """
    評価の行と同じ会員の行なども一緒に除くときは, その行の数も返すことを確かめる
    関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem, missing=4)
    # (0 と 4 で割り切れる番号が, 評価の行)
    answers.linked = {5, 6, 7, 9}
    for found in (answers.held(problem), answers.take(problem)):
        assert (found["rows"], found["others"]) == (HELD - 1, 4)
        assert found["rest_rows"] == 3 * HELD - 3 - 4


def test_known_until_the_rows_change(answers: Separating) -> None:
    """
    同じデータは 1 度だけ調べ, 分けた表が消えたときと, データの中身か読み方が替
    わったときは調べ直すことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.wait = 0.05

    async def together() -> list[Any]:
        return list(
            await asyncio.gather(
                *(asyncio.to_thread(answers.held, problem) for _ in range(3))
            )
        )

    assert [item["rows"] for item in asyncio.run(together())] == [HELD] * 3
    assert len(answers.widened) == 1
    (kept,) = [
        place
        for place in answers.places()
        if place.name.startswith(KEPT_PREFIX)
    ]
    shutil.rmtree(kept)
    assert answers.held(problem)["rows"] == HELD
    assert len(answers.widened) == 2
    answers.problems[problem]["data"]["options"] = {"sep": ",", "header": 0}
    answers.held(problem)
    assert len(answers.widened) == 3


def test_next_question_keeps_the_added_column(answers: Separating) -> None:
    """
    列を足して評価の行を除いた問題の次の問いにも, 足した列のある残りの行を渡し,
    同じ行で測れることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.take(problem)
    made = answers.third(problem)
    assert answers.data_of(made) == answers.data_of(problem)
    before, after = answers.question(problem), answers.question(made)
    assert after["separated"] == before["separated"]
    assert after["passed"]["evaluation_rows"] == HELD
    assert after["passed"]["rest_rows"] == 3 * HELD
    assert answers.held(made)["rows"] == 0

    # 前のモデルが足した列を使っていても, 同じ行は初めのモデルの列で探す
    answers.swap(made)
    answers.meter.needs["b-3"] = ADDED
    answers.meter.hits["b-3"] = answers.meter.hits[NEW_BUNDLE]
    answers.bundles[made] = "b-3"
    assert answers.held(made)["rows"] == HELD
    assert {bundle for bundle, _ in answers.widened} == {"b-1"}


def test_next_question_counts_the_rows_in_the_data(
    answers: Separating,
) -> None:
    """
    前の問題のデータに無かった評価の行は, 次の問題に渡すときに除いた行に数えず,
    除いた記録は問題の側には書かないことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem, missing=1)
    made = answers.third(problem)
    after = answers.question(made)
    assert after["separated"]["left_out"] == {"missing": 1}
    assert after["passed"]["evaluation_rows"] == HELD - 1
    written = answers.problems[made]["theme"]["question"]
    assert {"separated", "held_digests"}.isdisjoint(written)


def test_taken_out_only_once(answers: Separating) -> None:
    """
    2 つの窓で同時に除いても 1 度だけ替えることを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.wait = 0.05
    path = f"/problems/{problem}/evaluation-rows"

    async def together() -> list[int]:
        replies = await asyncio.gather(
            *(asyncio.to_thread(answers.client.post, path) for _ in range(2))
        )
        return sorted(reply.status_code for reply in replies)

    assert asyncio.run(together()) == [200, 409]
    assert len(answers.data_of(problem)) == 3 * HELD


def test_question_changed_while_taking_out(
    answers: Separating, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    除いている間に問いの問題が替わっていたら, 記録もデータも替えず, 書いた表も残
    さないことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者
    monkeypatch: pytest.MonkeyPatch
        記録する関数を差し替えるもの

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    separate = ThemeStore.separate

    def late(self: ThemeStore, *sent: Any) -> Any:
        theme, question, _, *rest = sent
        return separate(self, theme, question, "f" * 12, *rest)

    monkeypatch.setattr(ThemeStore, "separate", late)
    before = set(answers.places())
    assert answers.take(problem, 409) == {"detail": CHANGED_THEME}
    assert answers.question(problem)["separated"] is None
    assert len(answers.data_of(problem)) == 4 * HELD
    assert set(answers.places()) == before


def test_record_of_other_rows() -> None:
    """
    評価の行を取り分け直したら, 前に除いた記録を使わないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    record = SimpleNamespace(set_aside_digest="前", rest_digest="残り")
    question: Any = SimpleNamespace(separated=record)
    for digest, separated in (("前", True), ("後", False)):
        made: Any = SimpleNamespace(evaluation_digest=digest)
        assert is_separated(question, made, "残り") is separated


@pytest.mark.parametrize("fits", [True, False])
def test_next_question_without_taking_out(
    answers: Separating, fits: bool
) -> None:
    """
    評価の行を除かないまま次の問いへ進んでも, 次の問題には除いた行を渡し, 足した列の
    値を評価の行に入れられなければ, 除いて渡しても理由を残すことを確かめる関数

    値を入れられなかったときは, 次の問題のデータに評価の行がもう無い. 比べられるように
    するには「除く」だけでは足りず, 全ての行を入れ直してから除く

    Parameters
    ----------
    answers: Separating
        利用者
    fits: bool
        評価の行に, 足した列の値を入れられるか

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    if not fits:
        answers.reason = "半分より多く外れました。"
    made = answers.third(problem)
    after = answers.question(made)
    if not fits:
        assert after["separated"] is None
        assert after["passed"]["reason"] == REPLACED.reason
        assert after["passed"]["dropped_rows"] == HELD
        assert after["passed"]["left"] is None
        assert len(answers.data_of(made)) == 3 * HELD

        # 値を入れられるようになった後に, 全ての行を入れ直して評価の行を除けば, 比べら
        # れる問いになる
        answers.reason = None
        assert answers.draft(made)["unmatched"] == REPLACED.reason
        answers.swap(made)
        answers.take(made)
        assert answers.draft(made)["unmatched"] is None
        after = answers.question(made)
    rows = read_rows(answers.problems[made]["data"]["source"])
    assert len(rows) == 3 * HELD and len(rows[0]) == 3
    assert after["separated"]["rest_rows"] == 3 * HELD
    assert after["passed"]["reason"] is None
    assert answers.question(problem)["separated"] is None


def test_problem_of_the_question_is_changed(answers: Separating) -> None:
    """
    問いの問題を外したら, 除いた記録も外すことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.take(problem)
    theme = answers.draft(PROBLEM)["theme"]
    question = theme["questions"][1]
    sent = {
        key: question[key]
        for key in ("text", "kind", "line", "margin", "evaluation", "compare")
    }
    path = f"/themes/{theme['id']}/questions/{question['id']}"
    body = {
        **sent,
        "premises": question["premises"],
        "problem": problem,
        "revision": theme["revision"],
    }
    kept = answers.call("PUT", path, {**body, "text": "文だけを直す"})
    assert kept["questions"][1]["separated"] is not None
    body["revision"] = kept["revision"]
    gone = answers.call("PUT", path, {**body, "problem": None})
    assert gone["questions"][1]["separated"] is None
