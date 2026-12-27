from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from test_answers import PROBLEM, brief
from test_measure_reviews import ASKED, Reviewing
from test_measures import LOST_FILE, NEW_BUNDLE, sent_evidence

from ml_studio.theme_measures import (
    KEEP_LATER,
    KEPT_UNMEASURED,
    NO_REPLY,
    UNCONFIRMED_ROWS,
    UNMEASURED,
    UNREACHED,
    UNSEEN_ROWS,
)

# 試す問い方 (ASKED の鍵)
KINDS = ("lined", "choose", "describe")

# 時間切れを試すときの, 待つ秒数の上限と, 測るのにかかる秒数
LIMIT_SECONDS = 0.05
SLOW_SECONDS = 0.3

# 評価に使う行に, モデルの使う列が無いときの文
NO_COLUMN = "評価に使う行に、列「回数」がありません。"


def lose_answer(answers: Reviewing) -> None:
    """
    前の問いの答えを, 推論の結果を根拠にせずに確定し直す関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    solved, results = answers.solved, answers.results
    answers.solved, answers.results = PROBLEM, [brief("good")]
    theme = answers.themes()[0]
    path = f"/themes/{theme['id']}/questions/{theme['questions'][0]['id']}"
    body = {"answer": "確かめた", "revision": theme["revision"]}
    answers.call(
        "POST", f"{path}/conclusions", {**body, "verdict": "unclear"}, 201
    )
    answers.solved, answers.results = solved, results


def lose_number(answers: Reviewing) -> None:
    """
    推論の段階が, 中身の無い返事をするようにする関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """

    async def empty(bundle: str, body: dict[str, Any]) -> dict[str, Any]:
        return {}

    answers.meter.measure = empty


def slow_down(answers: Reviewing) -> None:
    """
    測るのに, 待つ秒数の上限より長くかかるようにする関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    answers.meter.seconds = SLOW_SECONDS


def lose_bundle(answers: Reviewing, bundle: str) -> None:
    """
    推論の段階から, 推論パッケージの登録を消す関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    bundle: str
        推論パッケージの識別子

    Returns
    ----------
    None
    """
    answers.meter.gone.add(bundle)


def break_bundle(answers: Reviewing, bundle: str) -> None:
    """
    登録してある推論パッケージの, ファイルだけを消す関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    bundle: str
        推論パッケージの識別子

    Returns
    ----------
    None
    """
    answers.meter.broken[bundle] = LOST_FILE
    answers.unread.add(bundle)


# 新しいモデルは測れるが, 前のモデルと比べられない訳
UNCOMPARED: dict[str, Callable[[Reviewing], Any]] = {
    "other_gone": lambda answers: lose_bundle(answers, "b-1"),
    "other_broken": lambda answers: break_bundle(answers, "b-1"),
    "other_column": lambda answers: answers.meter.broken.update(
        {"b-1": NO_COLUMN}
    ),
    "other_answer": lose_answer,
}

# 新しいモデルも測れない訳のうち, 直すまで変わらないもの
REFUSED: dict[str, Callable[[Reviewing], Any]] = {
    "new_gone": lambda answers: lose_bundle(answers, NEW_BUNDLE),
    "new_broken": lambda answers: break_bundle(answers, NEW_BUNDLE),
    "new_column": lambda answers: setattr(
        answers.meter, "refusal", HTTPException(400, NO_COLUMN)
    ),
    "result_gone": lambda answers: answers.fail.add("gone-result"),
}

# 時間を置けば測れるかもしれない訳
PASSING: dict[str, Callable[[Reviewing], Any]] = {
    "failed": lambda answers: setattr(
        answers.meter, "refusal", HTTPException(500, "中の事情")
    ),
    "crashed": lambda answers: setattr(
        answers.meter, "refusal", RuntimeError("落ちた")
    ),
    "late": slow_down,
    "empty": lose_number,
    "result_failed": lambda answers: answers.fail.add("result"),
}

FAILURES = {**UNCOMPARED, **REFUSED, **PASSING}


def recover(answers: Reviewing) -> None:
    """
    測れない訳を全て無くす関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    meter = answers.meter
    meter.gone, meter.broken, meter.refusal = set(), {}, None
    meter.seconds = 0.0
    vars(meter).pop("measure", None)
    answers.unread = set()
    answers.fail = set()


@pytest.fixture
def answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Reviewing]:
    """
    一時ディレクトリを保存場所にし, 待つ秒数の上限を短くした, 答えを見直す人を
    作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの

    Yields
    ----------
    answers: Reviewing
        利用者
    """
    answers = Reviewing(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def limit_wait(monkeypatch: pytest.MonkeyPatch, reason: str) -> None:
    """
    時間切れを試すときだけ, 待つ秒数の上限を短くする関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        上限を差し替えるもの
    reason: str
        FAILURES の鍵

    Returns
    ----------
    None
    """
    if reason == "late":
        name = "ml_studio.theme_measures.MEASURE_SECONDS"
        monkeypatch.setattr(name, LIMIT_SECONDS)


def measured_body(name: str) -> dict[str, Any]:
    """
    問い方と線を, 測る API に送る形にする関数

    Parameters
    ----------
    name: str
        ASKED の鍵

    Returns
    ----------
    body: dict[str, Any]
        kind と, あれば line
    """
    names = ("kind", "line")
    body = {key: value for key, value in ASKED[name].items() if key in names}

    return body


def conclusion_of(kind: str, seen: dict[str, Any]) -> dict[str, Any]:
    """
    見ている下書きのまま確定する, 答えの項目を作る関数

    Parameters
    ----------
    kind: str
        問い方
    seen: dict[str, Any]
        見ている下書き (measured の値)

    Returns
    ----------
    conclusion: dict[str, Any]
        送る答え
    """
    draft = seen["draft"]
    conclusion = {
        "answer": draft["answer"] or "分かったこと",
        "verdict": draft["verdict"] if kind == "usable" else None,
        "limits": draft["limits"],
        "evidence": sent_evidence(seen),
    }

    return conclusion


def mark(answers: Reviewing, problem: str, words: str) -> None:
    """
    測り方の書き方だけを直して, 見直しの印を付ける関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    problem: str
        2 つ目の問題の識別子
    words: str
        測る条件の文

    Returns
    ----------
    None
    """
    theme = answers.draft(problem)["theme"]
    answers.edit_evaluation(theme, conditions=words)
    assert answers.question(problem)["marks"] != []


@pytest.mark.parametrize("reason", ["none", *FAILURES])
def test_same_measurement(
    answers: Reviewing, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    """
    測れない訳がどれでも, 測った結果は問い方と線に依らず同じで, 前のモデルと
    比べられないだけなら, 新しいモデルを測った結果はいつも出ることを確かめる
    関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの
    reason: str
        測れない訳 (FAILURES の鍵か, 測れる none)

    Returns
    ----------
    None
    """
    problem = answers.start(**ASKED["choose"])
    limit_wait(monkeypatch, reason)
    if reason in FAILURES:
        FAILURES[reason](answers)
    found = [
        answers.measured(problem, **measured_body(name), reuse=reuse)
        for reuse in (False, True)
        for name in KINDS
    ]
    assert len({item["measurement"] for item in found}) == 1
    assert len({item["reason"] for item in found}) == 1
    for item in found:
        if reason == "none" or reason in UNCOMPARED:
            assert item["report"]["compared"] is (reason == "none")
            assert item["reason"] is None
        else:
            assert item["report"] is None and item["reason"]


@pytest.mark.parametrize("last", KINDS)
@pytest.mark.parametrize("reason", ["none", *FAILURES])
def test_confirm_unchanged(
    answers: Reviewing,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
    last: str,
) -> None:
    """
    開いたときから何も変わっていなければ, 測れない訳がどれでも, 問い方を替えた
    後でも, 見た下書きのまま 1 度で確定できて, 「このままでよい」も断られない
    ことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの
    reason: str
        測れない訳 (FAILURES の鍵か, 測れる none)
    last: str
        確定するときの問い方 (KINDS の値)

    Returns
    ----------
    None
    """
    problem = answers.start(**ASKED["choose"])
    limit_wait(monkeypatch, reason)
    if reason in FAILURES:
        FAILURES[reason](answers)
    answers.measured(problem, **measured_body("choose"))
    seen = answers.measured(problem, **measured_body(last), reuse=True)

    # 言い切れるなら 1 度で確定でき, 言い切れないなら理由が出る
    kind = ASKED[last]["kind"]
    stuck = kind == "choose" and reason != "none"
    assert (seen["undecided"] is not None and kind != "describe") is stuck
    question = {"text": "長く学習すると良くなるか", **ASKED[last]}
    sent = {
        "question": question,
        "conclusion": conclusion_of(kind, seen),
        "next_question": None,
        "measurement": seen["measurement"],
    }
    if stuck:
        refused = answers.answer(problem, 400, **sent)
        assert seen["undecided"]["reason"] in refused["detail"]
        # 案内のとおり「どうなっているか」に替えれば, 1 度で確定できる
        told = answers.measured(problem, kind="describe", reuse=True)
        assert told["measurement"] == seen["measurement"]
        sent["question"] = {**question, "kind": "describe", "compare": []}
        sent["conclusion"] = conclusion_of("describe", told)
    answers.answer(problem, **sent)

    # 書き方だけを直した後の「このままでよい」も通る
    mark(answers, problem, "平日の昼に測る")
    answers.keep(problem)
    assert answers.question(problem)["marks"] == []


@pytest.mark.parametrize("asked", KINDS)
@pytest.mark.parametrize("reason", ["none", *FAILURES])
def test_confirm_theme_unchanged(
    answers: Reviewing,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
    asked: str,
) -> None:
    """
    テーマの API からも, 何も変わっていなければ, 見た下書きのまま 1 度で確定
    できることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの
    reason: str
        測れない訳 (FAILURES の鍵か, 測れる none)
    asked: str
        問い方と線 (KINDS の値)

    Returns
    ----------
    None
    """
    problem = answers.start(**ASKED[asked])
    limit_wait(monkeypatch, reason)
    if reason in FAILURES:
        FAILURES[reason](answers)
    seen = answers.look(problem)
    kind = ASKED[asked]["kind"]
    theme = answers.draft(problem)["theme"]
    path = f"/themes/{theme['id']}/questions/{theme['questions'][1]['id']}"
    stuck = kind == "choose" and reason != "none"
    answers.call(
        "POST",
        f"{path}/conclusions",
        {**conclusion_of(kind, seen), "revision": theme["revision"]},
        400 if stuck else 201,
    )


@pytest.mark.parametrize("asked", KINDS)
@pytest.mark.parametrize(
    "reason",
    # 確定し直した前の問いの答えは, 元に戻せない
    [name for name in FAILURES if name != "other_answer"],
)
def test_kept_after_failure(
    answers: Reviewing,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
    asked: str,
) -> None:
    """
    測って確定した後に測れなくなったら, 「このままでよい」は訳を伝えて断り,
    直ればすぐに通ることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの
    reason: str
        測れない訳 (FAILURES の鍵)
    asked: str
        問い方と線 (KINDS の値)

    Returns
    ----------
    None
    """
    problem = answers.settled(asked)
    mark(answers, problem, "平日の昼に測る")
    limit_wait(monkeypatch, reason)
    FAILURES[reason](answers)
    refused = [answers.keep(problem, 409)["detail"] for _ in range(2)]
    assert refused[0] == refused[1]
    later = refused[0].endswith(KEEP_LATER.split("{}")[1])
    assert later is (reason in PASSING)
    # 起きていないことは言わず, このまま測り直せない画面で測り直しを勧めない
    assert "変わりました" not in refused[0]
    assert "もう一度測って" not in refused[0]

    recover(answers)
    answers.keep(problem)
    assert answers.question(problem)["marks"] == []


@pytest.mark.parametrize("reason", [*REFUSED, *PASSING])
def test_failure_at_confirm(
    answers: Reviewing, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    """
    測れた結果を見てから確定するときに測れなければ, 結果が変わったとは言わずに
    断り, 直れば同じ下書きのまま確定できることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの
    reason: str
        測れない訳 (REFUSED か PASSING の鍵)

    Returns
    ----------
    None
    """
    problem = answers.start(**ASKED["lined"])
    seen = answers.look(problem)
    limit_wait(monkeypatch, reason)
    FAILURES[reason](answers)
    theme = answers.draft(problem)["theme"]
    path = f"/themes/{theme['id']}/questions/{theme['questions'][1]['id']}"
    sent = {**conclusion_of("usable", seen), "revision": theme["revision"]}
    refused = [
        answers.settle(problem, seen, 409),
        answers.call("POST", f"{path}/conclusions", sent, 409),
    ]
    for found in refused:
        head, tail = UNCONFIRMED_ROWS.split("{}")
        assert found["detail"].startswith(head)
        assert found["detail"].endswith(tail)
    recover(answers)
    answers.settle(problem, seen)


@pytest.mark.parametrize("reason", [*REFUSED, *PASSING])
def test_recovered_at_confirm(
    answers: Reviewing, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    """
    測れないのを見て書いた答えは, 確定するときに測れていれば, 結果を見てもらう
    ことを確かめる関数. 時間切れだけは, もう一度待たせずに確定する

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの
    reason: str
        測れない訳 (REFUSED か PASSING の鍵)

    Returns
    ----------
    None
    """
    problem = answers.start(**ASKED["lined"])
    limit_wait(monkeypatch, reason)
    FAILURES[reason](answers)
    seen = answers.look(problem)
    recover(answers)
    if reason == "late":
        answers.settle(problem, seen)
        return
    refused = answers.settle(problem, seen, 409)
    assert refused["detail"] == UNSEEN_ROWS
    answers.settle(problem, answers.look(problem))


@pytest.mark.parametrize("measured", [True, False])
def test_theme_confirm_waits(
    answers: Reviewing, monkeypatch: pytest.MonkeyPatch, measured: bool
) -> None:
    """
    テーマの API からの確定は, 測れた結果を見て書いた答えなら時間切れの後にも
    測り直し, 測れないのを見て書いた答えなら, もう一度待たせないことを確かめる
    関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの
    measured: bool
        測れた結果を見て書いたか

    Returns
    ----------
    None
    """
    problem = answers.start(**ASKED["lined"])
    before = answers.look(problem)
    limit_wait(monkeypatch, "late")
    slow_down(answers)
    after = answers.look(problem)
    assert before["measurement"] and after["measurement"] is None
    recover(answers)

    seen = before if measured else after
    theme = answers.draft(problem)["theme"]
    asked = len(answers.meter.asked)
    answers.call(
        "POST",
        f"/themes/{theme['id']}/questions/{theme['questions'][1]['id']}"
        "/conclusions",
        {**conclusion_of("usable", seen), "revision": theme["revision"]},
        201,
    )
    assert len(answers.meter.asked) - asked == int(measured)


@pytest.mark.parametrize(
    ("reason", "words"),
    [
        ("late", UNREACHED),
        ("crashed", NO_REPLY),
        ("failed", UNMEASURED),
        ("empty", UNMEASURED),
        ("result_failed", UNMEASURED),
    ],
)
def test_reason(
    answers: Reviewing,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
    words: str,
) -> None:
    """
    時間切れ, 落ちた, 測れなかったを, 言い分けることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の上限を短くするもの
    reason: str
        測れない訳 (PASSING の鍵)
    words: str
        画面に出る理由

    Returns
    ----------
    None
    """
    problem = answers.settled("lined")
    limit_wait(monkeypatch, reason)
    PASSING[reason](answers)
    assert answers.look(problem)["reason"] == words
    mark(answers, problem, "平日の昼に測る")
    refused = answers.keep(problem, 409)["detail"]
    assert refused == KEEP_LATER.format(words.split("。")[0] + "。")


def test_keep_waits(
    answers: Reviewing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    「このままでよい」は, 時間切れになった後も, 押すたびに測り直すことを確かめる
    関数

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
    problem = answers.settled("lined")
    mark(answers, problem, "平日の昼に測る")
    limit_wait(monkeypatch, "late")
    slow_down(answers)
    for _ in range(2):
        asked = len(answers.meter.asked)
        answers.keep(problem, 409)
        assert len(answers.meter.asked) == asked + 1


@pytest.mark.parametrize("left", [True, False])
@pytest.mark.parametrize("asked", KINDS)
def test_deleted_problem(answers: Reviewing, asked: str, left: bool) -> None:
    """
    問題を消した後に前提の答えが変わっただけなら, 測り直していないことを残して
    「このままでよい」とできることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    asked: str
        問い方と線 (KINDS の値)
    left: bool
        問題を消した後も, 推論の結果が残っているか

    Returns
    ----------
    None
    """
    problem = answers.settled(asked)
    answers.again(problem, answer="長く学習し直した答え")
    del answers.problems[problem]
    if not left:
        answers.results = []
    theme = answers.themes()[0]
    question = theme["questions"][1]
    assert question["problem"]["missing"] is True
    assert [mark["target"] for mark in question["marks"]] == ["premise"]
    assert question["unkeepable"] is None
    path = f"/themes/{theme['id']}/questions/{question['id']}/kept"
    counted = len(answers.meter.asked)
    kept = answers.call("POST", path, {"revision": theme["revision"]})
    (_, now) = kept["questions"]
    assert now["marks"] == []
    assert now["kept"]["unmeasured"] == KEPT_UNMEASURED
    assert now["conclusions"] == question["conclusions"]
    assert len(answers.meter.asked) == counted


def test_deleted_unmeasured(answers: Reviewing) -> None:
    """
    測らずに答えた問いでは, 問題を消した後に「このままでよい」としても, 測り
    直していないとは書かないことを確かめる関数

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
    answers.again(problem, answer="長く学習し直した答え")
    del answers.problems[problem]
    theme = answers.themes()[0]
    question = theme["questions"][1]
    path = f"/themes/{theme['id']}/questions/{question['id']}/kept"
    kept = answers.call("POST", path, {"revision": theme["revision"]})
    assert kept["questions"][1]["marks"] == []
    assert kept["questions"][1]["kept"]["unmeasured"] is None
