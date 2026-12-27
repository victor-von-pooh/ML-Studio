import asyncio
import shutil
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from ml_quest.conclusion import NOT_CHECKED
from test_answers import CONCLUSION, NEXT, PROBLEM
from test_measures import HELD, NEW_BUNDLE, hits_of, sent_evidence
from test_theme_columns import ADDED, FROM_DATA, Widening
from test_theme_rows import read_rows

from ml_studio.theme_columns import KEPT_PREFIX, is_separated
from ml_studio.theme_reports import (
    CHANGED_COLUMN,
    KEEP_VALUES,
    LEARN_AGAIN,
    SAME_ROWS,
    SEPARATE_FIRST,
    UNCHECKED_ANSWER,
    UNCHECKED_CHOICE,
    UNTRACED_ROWS,
    UNUSED_ROWS,
)
from ml_studio.theme_rows import REPLACED
from ml_studio.theme_separate import NOT_SEPARATED, NOTHING_HELD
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
    nothing = {"rows": 0, "total": 0, "rest_rows": 0, "columns": []}
    assert answers.held(problem) == {**nothing, "reason": None}
    assert answers.widened == []

    answers.swap(problem)
    # 使う列を絞ってある
    answers.problems[problem]["answers"] = {"information.columns": COLUMNS[:2]}
    found = {
        "rows": HELD,
        "total": HELD,
        "rest_rows": 3 * HELD,
        "columns": [ADDED],
        "reason": None,
    }
    assert answers.held(problem) == found
    assert answers.held(problem) == found
    ((bundle, body),) = answers.widened
    assert bundle == "b-1" and "learned_bundle" not in body

    assert answers.take(problem) == found
    rows = answers.data_of(problem)
    assert len(rows) == 3 * HELD
    assert all(int(row[0]) % 4 for row in rows)
    stored = answers.problems[problem]
    assert stored["answers"] == {"information.columns": COLUMNS[:2]}
    assert answers.held(problem) == {**nothing, "reason": None}

    # 除いたときに書いた表で測るので, もう一度は書いてもらわない
    seen = answers.measured(problem, line=0.7)
    assert len(answers.widened) == 1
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
    answers.take(problem)
    seen = answers.measured(problem)
    assert seen["reason"].endswith(LEARN_AGAIN)
    assert SEPARATE_FIRST not in seen["reason"]
    assert seen["separable"] is False


@pytest.mark.parametrize("missing", [0, 1, 60])
def test_changed_values_are_not_called_unused(
    answers: Separating, missing: int
) -> None:
    """
    評価の行が値の変わった形で問題のデータに入りうるときは, 学習に使っていないと
    言い切らず, 「使ってよい」とも答えないことを確かめる関数

    Parameters
    ----------
    answers: Separating
        利用者
    missing: int
        問題のデータに無い評価の行の数. 0 なら, 全ての行の値が変わったデータ. 半
        分を超えたら, 推論の段階が残りの行を書かないデータ

    Returns
    ----------
    None
    """
    problem = answers.start()
    # (Rows は 4 行に 1 行を取り分ける)
    answers.swap(problem, 4 * missing, changed=not missing, added=None)
    answers.reason = "推論の段階の理由。" if missing > HELD / 2 else None
    answers.meter.needs = {}
    column = "" if missing else CHANGED_COLUMN.format("churned")
    lost = UNTRACED_ROWS.format(missing or HELD, column)
    # 線だけを直して, 番号から答えを求め直したときも同じ
    for line, reuse in ((0.6, False), (0.7, True)):
        seen = answers.measured(problem, line=line, reuse=reuse)
        draft = seen["draft"]
        assert draft["verdict"] == "unclear"
        assert UNCHECKED_ANSWER in draft["answer"]
        assert draft["limits"].count(NOT_CHECKED) == 1
        assert lost in draft["limits"] and lost in seen["report"]["notes"]
        assert seen["report"]["lead"] == SAME_ROWS.format(HELD)
    assert len(answers.meter.answered) == 1
    low = answers.measured(problem, line=0.95, reuse=True)["draft"]
    assert low["verdict"] == "bad"
    assert NOT_CHECKED in low["limits"]
    # 「どれにするか」では, 新しいモデルのほうが良く見えても選ばない
    chosen = answers.measured(problem, kind="choose", reuse=True)
    assert chosen["draft"]["answer"].startswith(UNCHECKED_CHOICE)
    assert chosen["undecided"]["reason"].endswith(UNCHECKED_CHOICE)
    assert chosen["undecided"]["next"] == KEEP_VALUES
    answers.decide(
        problem, None, chosen, 400, kind="choose", compare=["新", "前"]
    )


def test_same_rows_are_traced(answers: Separating) -> None:
    """
    評価の行がそのまま問題のデータにあれば, 学習に使った行を見分けられるので, 今
    までどおりに答え, 調べられないときだけ控えめに答えることを確かめる関数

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
    # 渡した残りの行のままなら, 調べるまでもない
    seen = answers.measured(problem, line=0.7)
    assert seen["report"]["lead"] == UNUSED_ROWS.format(HELD)
    assert seen["draft"]["verdict"] == "good"
    assert answers.widened == []

    # 評価の行も入った元の表で学習し直したが, たまたま学習には使わなかった
    answers.swap(problem, added=None)
    seen = answers.measured(problem, line=0.7)
    assert seen["report"]["lead"] == UNUSED_ROWS.format(HELD)
    assert seen["draft"]["verdict"] == "good"
    assert NOT_CHECKED not in seen["draft"]["limits"]
    assert len(answers.widened) == 1

    # 除いたデータに替えた後も同じ
    answers.take(problem)
    seen = answers.measured(problem, line=0.7)
    assert seen["report"]["lead"] == UNUSED_ROWS.format(HELD)
    assert len(answers.widened) == 1

    # 推論の段階が答えないか断れば, 何行見つからないかは書けない
    answers.swap(problem, order=-1, added=None)
    for status in (500, 400):
        answers.refusal = HTTPException(status, "答えない段階")
        seen = answers.measured(problem, line=0.7)
        assert seen["draft"]["verdict"] == "unclear"
        assert NOT_CHECKED in seen["draft"]["limits"]
        assert not any(KEEP_VALUES in item for item in seen["draft"]["limits"])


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
    assert len(answers.widened) == 1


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
    source = Path(answers.problems[problem]["data"]["source"])
    source.write_text(source.read_text() + "9999,1,2\n")
    assert answers.held(problem)["reason"] is None
    assert answers.take(problem, 409) == {"detail": answers.reason}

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
    assert "separated" not in answers.problems[made]["theme"]["question"]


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
    評価の行を除かないまま次の問いへ進んでも, 次の問題には除いた行を渡し, 除けな
    ければ丸ごと渡して理由を残すことを確かめる関数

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
        assert len(answers.data_of(made)) == 4 * HELD

        # 後で評価の行を除けば, 比べられる問いになる
        answers.reason = None
        assert answers.draft(made)["unmatched"] == REPLACED.reason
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
