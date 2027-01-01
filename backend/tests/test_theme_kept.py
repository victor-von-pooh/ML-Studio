from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_answers import PROBLEM
from test_measure_reviews import Reviewing

from ml_studio.theme_kept import unkeepable_text
from ml_studio.theme_records import (
    Basis,
    BasisQuestion,
    Conclusion,
    Evaluation,
    Kept,
    Premise,
    Question,
    Theme,
    now_stamp,
)

ACCURACY = {"name": "accuracy", "better": "higher"}
RECALL = {"name": "recall", "better": "higher", "line": 0.6}
MAE = {"name": "mae", "better": "lower", "line": 0.6}
DATA = {"source": "/data/spring.csv"}
DIGEST = "0" * 64

# 答えを確定したときの, 問いと評価の中身
ASKED: dict[str, Any] = {"line": 0.75}
MEASURED: dict[str, Any] = {
    "id": "e1",
    "name": "春の評価",
    "metric": ACCURACY,
    "method": "fixed",
    "data": DATA,
}

# 残した中身から替える, 問いの項目と評価の項目
Items = tuple[dict[str, Any], dict[str, Any]]
SAME: Items = ({}, {})
LINED: Items = ({"line": 0.95}, {})

# 評価に使う行を取り分けた記録
TAKEN = {
    "problem": "p1",
    "original": DATA,
    "original_digest": DIGEST,
    "evaluation_digest": DIGEST,
    "rest": {"source": "/rows/rest.csv"},
    "rest_digest": DIGEST,
    "evaluation_rows": 10,
    "rest_rows": 90,
    "excluded_rows": 0,
}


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


def basis_of(asked: dict[str, Any], measured: dict[str, Any]) -> Basis:
    """
    残した中身を作る関数

    Parameters
    ----------
    asked: dict[str, Any]
        ASKED から替える, 問いの項目
    measured: dict[str, Any]
        MEASURED から替える, 評価の項目

    Returns
    ----------
    basis: Basis
        残した中身 (前提は 1 つ目の問いの 1 番目の答え)
    """
    basis = Basis(
        question=BasisQuestion(text="届くか", **{**ASKED, **asked}),
        evaluation=Evaluation(**{**MEASURED, **measured}),
        premises=[Premise(question="q1", conclusion=1)],
    )

    return basis


def conclusion_of(basis: Basis, version: int = 1, **extra: Any) -> Conclusion:
    """
    確定した答えを作る関数

    Parameters
    ----------
    basis: Basis
        残した中身
    version: int = 1
        答えの番号
    **extra: Any
        上書きする項目

    Returns
    ----------
    conclusion: Conclusion
        答え
    """
    fields = {"answer": "届いた", "version": version, **extra}
    conclusion = Conclusion(basis=basis, confirmed_at=now_stamp(), **fields)

    return conclusion


def told(
    before: Items,
    now: Items,
    kind: str = "usable",
    kept: Items | None = None,
    renewed: bool = False,
    names: dict[str, str] | None = None,
    problem: str | None = "p2",
) -> str | None:
    """
    答えを確定した後に線か評価を替えた, 問題の消えた問いの文を返す関数

    Parameters
    ----------
    before: Items
        確定したときの問いと評価の, ASKED と MEASURED から替える項目
    now: Items
        今の問いと評価の, 替える項目
    kind: str = "usable"
        問い方
    kept: Items | None = None
        「このままでよい」としたときの, 替える項目. していなければ None
    renewed: bool = False
        前提の問いの答えが変わったか
    names: dict[str, str] | None = None
        今ある問題の名前. None なら 1 つ目の問いの問題だけ
    problem: str | None = "p2"
        問いの問題

    Returns
    ----------
    text: str | None
        unkeepable_text の値
    """
    first = basis_of({}, {})
    answered = [conclusion_of(first)]
    if renewed:
        answered.append(conclusion_of(first, 2, answer="届かなかった"))
    question = Question(
        id="q2",
        text="届くか",
        kind=kind,
        evaluation=now[1].get("id", "e1"),
        problem=problem,
        premises=[Premise(question="q1", conclusion=1)],
        conclusions=[conclusion_of(basis_of(*before))],
        kept=(
            Kept(basis=basis_of(*kept), kept_at=now_stamp()) if kept else None
        ),
        **{**ASKED, **now[0]},
    )
    stamp = now_stamp()
    theme = Theme(
        id="t1",
        goal="解約を減らす",
        created_at=stamp,
        updated_at=stamp,
        evaluations=[Evaluation(**{**MEASURED, **now[1]})],
        questions=[
            Question(
                id="q1",
                text="役に立つか",
                kind="describe",
                evaluation=now[1].get("id", "e1"),
                problem="p1",
                conclusions=answered,
            ),
            question,
        ],
    )
    text = unkeepable_text(
        theme, question, {"p1": "解約"} if names is None else names
    )

    return text


# 替えた項目ごとの, 前の値の文と, 確かめられないことの文と, 戻し方の文
@pytest.mark.parametrize(
    ("before", "now", "was", "unknown", "back"),
    [
        (
            ({}, {}),
            ({"line": 0.95}, {}),
            "線が 0.75 ",
            "0.95 に届くか",
            "線を 0.75 に",
        ),
        (
            ({"line": 1000}, {}),
            ({"line": 1200}, {}),
            "線が 1000 ",
            "1200 に届くか",
            "線を 1000 に",
        ),
        (
            ({"line": None}, {}),
            ({}, {}),
            "線が空欄",
            "0.75 に届くか",
            "線を空欄に",
        ),
        (
            ({}, {}),
            ({"line": None}, {}),
            "線が 0.75 ",
            "今の問いでも同じ答えになるか",
            "線を 0.75 に",
        ),
        (
            ({"compare": ["A", "B"]}, {}),
            ({"compare": ["A", "C"]}, {}),
            "比べるものが「A」「B」",
            "今の問いでも同じ答えになるか",
            "比べるものを「A」「B」に",
        ),
        (
            ({"margin": 0.01}, {}),
            ({"margin": 0.02}, {}),
            "気にしない差の範囲が 0.01 ",
            "今の問いでも同じ答えになるか",
            None,
        ),
        (
            ({}, {"metric": {"name": "mae", "better": "lower"}}),
            ({}, {}),
            "測る項目が「MAE」で、良い向きが「小さいほど良い」",
            "今の評価でも同じ答えになるか",
            "測る項目を「mae」に、良い向きを「小さいほど良い」に",
        ),
        (
            ({}, {}),
            ({}, {"method": "moving"}),
            "測り方が「固定のデータ」",
            "今の評価でも同じ答えになるか",
            "測り方を「固定のデータ」に",
        ),
        (
            ({}, {}),
            ({}, {"conditions": "平日の昼"}),
            "測る条件が空欄",
            "今の評価でも同じ答えになるか",
            "測る条件を空欄に",
        ),
        (
            ({}, {"guards": [RECALL]}),
            ({}, {}),
            "しきい値が「recall が 0.6 以上」",
            "今の評価でも同じ答えになるか",
            "しきい値を「recall が 0.6 以上」に",
        ),
        (
            ({}, {}),
            ({}, {"guards": [RECALL]}),
            "しきい値が「無し」",
            "今の評価でも同じ答えになるか",
            "しきい値を「無し」に",
        ),
        # 画面の名前と直す欄の名前が違う項目では, 戻し方に直す欄の名前を書く
        (
            ({}, {"guards": [MAE, RECALL]}),
            ({}, {"guards": [{**MAE, "line": 0.7}, RECALL]}),
            "しきい値が「MAE が 0.6 以下」「recall が 0.6 以上」",
            "今の評価でも同じ答えになるか",
            "しきい値を「mae が 0.6 以下」「recall が 0.6 以上」に",
        ),
        (
            ({}, {"conditions": "平日の昼\n雨の日は除く"}),
            ({}, {"conditions": "平日の昼 雨の日は除く"}),
            "測る条件が「平日の昼\n雨の日は除く」",
            "今の評価でも同じ答えになるか",
            "測る条件を「平日の昼\n雨の日は除く」に",
        ),
        (
            ({}, {}),
            ({}, {"data": {"source": "/data/summer.csv"}}),
            "評価のデータが「spring.csv」",
            "今の評価でも同じ答えになるか",
            None,
        ),
        (
            ({}, {}),
            ({}, {"data": {"source": "/other/spring.csv"}}),
            "評価のデータが今とは別",
            "今の評価でも同じ答えになるか",
            None,
        ),
        (
            ({}, {"data": None, "method": "human"}),
            ({}, {"method": "human"}),
            "評価のデータが空欄",
            "今の評価でも同じ答えになるか",
            None,
        ),
        (
            ({}, {"data": {"source": "/rows/1.csv"}, "set_aside": TAKEN}),
            ({}, {"data": {"source": "/rows/2.csv"}, "set_aside": TAKEN}),
            "評価に使う行が今とは別",
            "今の評価でも同じ答えになるか",
            None,
        ),
        (
            ({}, {"guards": [{**RECALL, "name": "acc"}]}),
            ({}, {"guards": [{**RECALL, "name": "accuracy"}]}),
            "しきい値が「acc が 0.6 以上」",
            "今の評価でも同じ答えになるか",
            "しきい値を「acc が 0.6 以上」に",
        ),
        (
            ({}, {}),
            ({}, {"id": "e2", "name": "夏の評価"}),
            "評価が「春の評価」",
            "今の評価でも同じ答えになるか",
            None,
        ),
        (
            ({}, {}),
            ({"line": 0.95}, {"conditions": "平日の昼"}),
            "線が 0.75 で、測る条件が空欄",
            "今の線と評価でも同じ答えになるか",
            "線を 0.75 に、測る条件を空欄に",
        ),
        (
            ({}, {}),
            ({"line": 0.95}, {"data": {"source": "/data/summer.csv"}}),
            "線が 0.75 で、評価のデータが「spring.csv」",
            "今の線と評価でも同じ答えになるか",
            None,
        ),
    ],
)
def test_changed_items(
    before: Items,
    now: Items,
    was: str,
    unknown: str,
    back: str | None,
) -> None:
    """
    変わった項目ごとに, 前の値と, 画面から戻せるときだけ戻し方を書くことを
    確かめる関数

    Parameters
    ----------
    before: Items
        確定したときの問いと評価の, 替える項目
    now: Items
        今の問いと評価の, 替える項目
    was: str
        前の値の文
    unknown: str
        確かめられないことの文
    back: str | None
        戻し方の文. 画面から戻せなければ None

    Returns
    ----------
    None
    """
    text = told(before, now)
    assert text is not None
    assert text.startswith(
        f"この答えは、{was}のときに確定したものです。問題が消されているので、"
        f"{unknown}は確かめられません。"
    )
    if back is None:
        assert "戻せば" not in text
    else:
        assert f"。{back}戻せば、この答えをそのまま使えます。" in text
    assert text.endswith("で確かめるには、次の問いを足してください。")


def test_whole_text() -> None:
    """
    線を替えたときの文を, 全て読んで確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    decided = (
        "この答えは、線が 0.75 のときに確定したものです。問題が消されているので、"
        "0.95 に届くかは確かめられません。"
    )
    assert told(SAME, LINED) == (
        f"{decided}線を 0.75 に戻せば、この答えをそのまま使えます。今の線で"
        "確かめるには、次の問いを足してください。"
    )
    # 前提の答えも変わっていれば, 線を戻しても見直しの印は残る
    assert told(SAME, LINED, renewed=True) == (
        f"{decided}線を 0.75 に戻せば、「このままでよい」を選べます。今の線で"
        "確かめるには、次の問いを足してください。"
    )
    # 引き継ぐ問題が残っていなければ, 次の問いの問題は作れない
    assert told(SAME, LINED, names={"p9": "ほかのテーマの問題"}) == (
        f"{decided}線を 0.75 に戻せば、この答えをそのまま使えます。このテーマには"
        "問題が 1 つも残っていないので、今の線で確かめるには、ホームで新しい"
        "問題を作ってください。"
    )


def test_kept_basis() -> None:
    """
    答えか「このままでよい」のどちらかと線も評価も同じなら止めず, どちらとも
    違えば新しいほうと比べることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    second: Items = ({"line": 0.8}, {})
    assert told(SAME, SAME, kept=second, renewed=True) is None
    assert told(SAME, second, kept=second, renewed=True) is None
    text = told(SAME, LINED, kept=second)
    assert text is not None
    assert text.startswith(
        "この答えは、線が 0.8 のときに「このままでよい」としたものです。"
    )
    assert "線を 0.8 に戻せば" in text
    # 確定したときも同じ線なら, 確定したときの線として書く
    text = told(second, LINED, kept=second)
    assert text is not None
    assert text.startswith("この答えは、線が 0.8 のときに確定したものです。")
    # 線は片方と, 評価はもう片方と同じでも, 誰も見ていない組み合わせになる
    mixed: Items = ({"line": 0.8}, {"conditions": "平日の昼"})
    assert told(SAME, second, kept=mixed, names={"p1": "解約"}) is not None


def test_nothing_to_stop() -> None:
    """
    前の答えのままにしてよい問いでは, 何も言わないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert told(SAME, SAME) is None
    assert told(SAME, SAME, renewed=True) is None
    assert told(SAME, ({}, {"name": "名前だけ替えた評価"})) is None
    # 線の要らない問い方では, 線を替えても答えは変わらない
    assert told(SAME, LINED, kind="describe") is None
    assert told(SAME, LINED, kind="choose") is None
    # 問題が消えたのでなく, もともと問題の無い問い
    assert told(SAME, LINED, problem=None) is None
    # 問題が残っていれば, 測り直して決める
    assert told(SAME, LINED, names={"p1": "解約", "p2": "次"}) is None


def edit_line(answers: Reviewing, line: float | None) -> dict[str, Any]:
    """
    テーマの画面で, 2 つ目の問いの線を直す関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    line: float | None
        線

    Returns
    ----------
    question: dict[str, Any]
        直した問い
    """
    (theme,) = answers.themes()
    before = theme["questions"][1]
    names = ("text", "kind", "evaluation", "margin", "compare", "premises")
    now = answers.call(
        "PUT",
        f"/themes/{theme['id']}/questions/{before['id']}",
        {
            **{name: before[name] for name in names},
            "problem": before["problem"]["id"],
            "line": line,
            "revision": theme["revision"],
        },
    )
    question = dict(now["questions"][1])

    return question


@pytest.mark.parametrize("measured", [True, False])
@pytest.mark.parametrize("item", ["line", "conditions"])
def test_refused_until_restored(
    answers: Reviewing, item: str, measured: bool
) -> None:
    """
    問題を消した後に線か評価を替えると「このままでよい」を断って印を残し, 元に
    戻すと印が消えることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    item: str
        替えるもの
    measured: bool
        評価用の行で測って答えたか

    Returns
    ----------
    None
    """

    def change(value: Any) -> dict[str, Any]:
        """
        線か測る条件を直す関数

        Parameters
        ----------
        value: Any
            直した後の値

        Returns
        ----------
        question: dict[str, Any]
            直した後の 2 つ目の問い
        """
        if item == "line":
            return edit_line(answers, value)
        answers.edit_evaluation(answers.themes()[0], conditions=value)
        return dict(answers.themes()[0]["questions"][1])

    if not measured:
        answers.meter.gone = {"b-2"}
    problem = answers.settled("lined")
    del answers.problems[problem]
    before, after = (0.7, 0.95) if item == "line" else (None, "平日の昼")
    question = change(after)
    marks = question["marks"]
    assert [mark["target"] for mark in marks] == [
        "question" if item == "line" else "evaluation"
    ]
    (theme,) = answers.themes()
    path = f"/themes/{theme['id']}/questions/{question['id']}/kept"
    counted = len(answers.meter.asked)
    refused = answers.call("POST", path, {"revision": theme["revision"]}, 409)
    assert refused["detail"] == question["unkeepable"]
    (theme,) = answers.themes()
    assert theme["questions"][1] == question
    assert len(answers.meter.asked) == counted
    restored = change(before)
    assert restored["marks"] == []
    assert restored["unkeepable"] is None
    assert restored["conclusions"] == question["conclusions"]


def test_line_of_described(answers: Reviewing) -> None:
    """
    「どうなっているか」の問いでは, 問題を消した後に線だけを替えても「この
    ままでよい」とできることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    del answers.problems[answers.settled("describe")]
    question = edit_line(answers, 0.95)
    assert question["marks"]
    assert question["unkeepable"] is None
    (theme,) = answers.themes()
    path = f"/themes/{theme['id']}/questions/{question['id']}/kept"
    kept = answers.call("POST", path, {"revision": theme["revision"]})
    assert kept["questions"][1]["marks"] == []


def test_next_after_deletion(answers: Reviewing) -> None:
    """
    問題が消えた問いの答えを前提に, 次の問いを足して問題まで作れることを確かめる
    関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    del answers.problems[answers.settled("lined")]
    before = edit_line(answers, 0.95)
    (theme,) = answers.themes()
    path = f"/themes/{theme['id']}/questions"
    added = answers.call(
        "POST",
        path,
        {
            "text": "0.95 に届くか",
            "kind": "usable",
            "evaluation": before["evaluation"],
            "line": before["line"],
            "premises": [{"question": before["id"], "conclusion": 1}],
        },
        201,
    )
    question = added["questions"][2]
    assert question["marks"] == []
    made = answers.call(
        "POST",
        f"{path}/{question['id']}/problem",
        {"revision": added["revision"]},
        201,
    )
    problem = made["questions"][2]["problem"]
    assert problem["missing"] is False
    assert problem["id"] != PROBLEM
