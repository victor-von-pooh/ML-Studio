"""評価に行を足す前に, 画面に出す目安と, 頼む欄の初めの値のテスト"""

import asyncio
import copy
import inspect
import logging
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import ml_quest.conclusion
import ml_quest.measurement
import pytest
from fastapi import HTTPException
from ml_quest.conclusion import NO_LINE, SET_MARGIN, WIDE_GUARD
from test_answers import PROBLEM
from test_measures import HELD, hits_of
from test_theme_added import adding, choosing, starting
from test_theme_added_again import settle_first
from test_theme_candidates import Lining, lining
from test_theme_choices import Choosing, Sorting
from test_theme_first import Starting
from test_theme_items import (
    GATHERED,
    SURE,
    UNSURE,
    ask,
    gather,
    items_body,
    lengthen,
    walk,
    with_adder,
)
from test_theme_rows import write_rows

from ml_studio import (
    theme_candidates,
    theme_first,
    theme_growth,
    theme_rejudge,
)
from ml_studio.theme_candidates import MORE_ROWS
from ml_studio.theme_growth import (
    added_rows,
    column_names,
    growth_view,
    is_growing,
    key_choices,
    measured_rows,
    needed_view,
    other_steps,
    source_state,
)
from ml_studio.theme_item_words import NO_SOURCE, OTHER_SOURCE
from ml_studio.theme_measures import UNKEPT
from ml_studio.theme_needed import MAX_TIMES, Needed, needed_items
from ml_studio.theme_records import Evaluation, EvaluationData
from ml_studio.theme_results import Asked, Measured
from ml_studio.theme_rows import cut_rows, data_digest
from ml_studio.theme_store import ThemeStore
from ml_studio.theme_units import ITEMS, ROWS, worded

__all__ = ["adding", "choosing", "lining", "starting"]

# 件数を見積もれないときの返事
UNKNOWN = {"rows": None, "small": False, "times": MAX_TIMES}


def grouped_by(user: Any, column: str) -> None:
    """
    学習と評価を, 同じ人や物が分かれないように, ある列で分けた問題にする関数

    Parameters
    ----------
    user: Any
        利用者
    column: str
        まとまりの列

    Returns
    ----------
    None
    """
    handoff = copy.deepcopy(user.settings["handoff"])
    handoff["data"]["group_column"] = column
    user.settings["handoff"] = handoff


def estimate(
    user: Any,
    problem: str,
    seen: dict[str, Any],
    status: int = 200,
    **asked: Any,
) -> dict[str, Any]:
    """
    足す件数の目安を頼む関数

    Parameters
    ----------
    user: Any
        利用者
    problem: str
        問題の識別子
    seen: dict[str, Any]
        見ていた測った結果
    status: int = 200
        応答の状態
    **asked: Any
        kind と measurement のほかに送る項目

    Returns
    ----------
    needed: dict[str, Any]
        応答の JSON
    """
    body = {"kind": "usable", "measurement": seen["measurement"], **asked}
    path = f"/problems/{problem}/needed-items"
    needed = user.call("POST", path, body, status)

    return dict(needed)


def reread(
    user: Any, problem: str, cuts: list[str], **asked: Any
) -> list[Optional[int]]:
    """
    結果を読み直してから目安を頼むことを, 3 回繰り返す関数. 目安の頼みがどの回も断られ
    ず, 測り直しも行の取り分け直しもしないことも確かめる

    Parameters
    ----------
    user: Any
        利用者
    problem: str
        問題の識別子
    cuts: list[str]
        行を取り分けた問題 (counted_cuts の値)
    **asked: Any
        kind のほかに送る項目

    Returns
    ----------
    rows: list[Optional[int]]
        回ごとの, 足す件数の目安
    """
    rows = []
    for _ in range(3):
        seen = user.measured(problem, **asked)
        known = len(user.meter.asked), len(cuts)
        rows.append(estimate(user, problem, seen, **asked)["rows"])
        assert (len(user.meter.asked), len(cuts)) == known

    return rows


def counted_cuts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """
    評価に使う行を取り分けるたびに, 問題を残すようにする関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    cuts: list[str]
        行を取り分けた問題. 取り分けるたびに増える
    """
    cuts: list[str] = []

    async def counted(
        problems: Any, bundle: str, problem: str, *args: Any
    ) -> Any:
        cuts.append(problem)
        return await cut_rows(problems, bundle, problem, *args)

    monkeypatch.setattr(theme_first, "cut_rows", counted)

    return cuts


def evaluation_of(source: Path, **options: Any) -> Evaluation:
    """
    データの場所だけを決めた評価を作る関数

    Parameters
    ----------
    source: Path
        評価のデータの場所
    **options: Any
        読み込みの設定

    Returns
    ----------
    evaluation: Evaluation
        評価
    """
    data = EvaluationData(source=str(source), options=options or None)
    evaluation = Evaluation.model_construct(data=data, added=[], dropped=[])

    return evaluation


@pytest.mark.parametrize("kind", ["usable", "choose"])
def test_growth(
    adding: Choosing, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    言い切れない答えに, 足した回数と, 選べる列が付き, 足して測り直すと, 足した回数と,
    前に選んだ列に替わることと, 足す件数の目安は別に頼むことを確かめる関数

    Parameters
    ----------
    adding: Choosing
        利用者
    kind: str
        問い方
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    asked_rows: list[int] = []

    async def needed(*args: Any) -> Needed:
        asked_rows.append(args[-1])
        return await needed_items(*args)

    monkeypatch.setattr(theme_growth, "needed_items", needed)
    with_adder(adding)
    folder = isinstance(adding, Sorting)
    second = walk(adding, None)
    adding.problems[second]["target"] = "churned"
    adding.meter.hits["b-2"] = hits_of(62)
    if isinstance(adding, Sorting):
        adding.meter.right["b-2"] = 62
    asked: dict[str, Any] = {
        "kind": kind,
        "line": UNSURE if kind == "usable" else None,
    }
    seen = adding.measured(second, **asked)
    growth = seen["growth"]
    # 測った結果は, 目安の計算を待たない
    assert asked_rows == []
    known = len(adding.meter.asked)
    found = estimate(adding, second, seen, **asked)
    assert asked_rows == [HELD]
    # もう測った結果から見積もり, 測り直さない
    assert len(adding.meter.asked) == known
    # 60 対 62 では, 差がとても小さい. それでも言い切れるかは, 足す件数で決まる
    assert found["times"] == MAX_TIMES
    assert found["small"] is (found["rows"] is None)
    if kind == "usable":
        assert found["rows"] > HELD
    # 件数を増やすように勧める文は, 目安に任せる
    kept = seen["undecided"]["next"]
    assert "増やすと" in kept and "増やすと" not in growth["next"]
    assert growth["next"] and growth["widens"] is (kind == "choose")
    assert (SET_MARGIN in growth["next"]) is growth["widens"]
    assert seen["added_rows"] == 0
    assert (growth["looks"], growth["pair"]) == (0, False)
    assert growth["key_columns"] == []
    keys = [] if folder else ["member_id"]
    assert growth["columns"] == keys
    data = gather(adding)
    body = items_body(adding, second, seen, data, key_columns=keys, **asked)
    done = ask(adding, second, body)
    assert (done["added"], done["source"]) == (40, None)
    lengthen(adding, HELD + 40)
    again = adding.measured(second, **asked)
    assert again["items"]["reason"] is None
    assert again["added_rows"] == 40
    estimate(adding, second, again, **asked)
    assert asked_rows == [HELD, HELD + 40]
    assert again["growth"]["looks"] == 1
    assert again["growth"]["key_columns"] == keys


def test_growth_columns(starting: Starting) -> None:
    """
    初めから選んでおく列は, 学習と評価を分けたまとまりの列で, 前に足したときに列を選んで
    いれば, その列になることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    with_adder(starting)
    # 問題の設定に書いた名前は, 端の空白を落としていないことがある
    grouped_by(starting, " member_id ")
    draft = {"evaluation": starting.evaluation()}
    seen = starting.first(UNSURE)
    assert seen["growth"]["key_columns"] == ["member_id"]
    assert seen["growth"]["columns"] == ["member_id", "churned"]
    # 列を選ばずに足しても, まとまりの列は選んだままになる
    for number, (keys, chosen) in enumerate(
        [([], ["member_id"]), (["churned"], ["churned"])]
    ):
        numbers = range(9000 + number * 100, 9040 + number * 100)
        body = items_body(
            starting,
            PROBLEM,
            seen,
            gather(starting, numbers),
            key_columns=keys,
            **draft,
        )
        assert ask(starting, PROBLEM, body)["added"] == 40
        count = HELD + 40 * (number + 1)
        right = [1] * (count * 7 // 10)
        for name in starting.meter.hits:
            starting.meter.hits[name] = [*right, *[0] * (count - len(right))]
        seen = starting.first(UNSURE)
        assert seen["growth"]["looks"] == number + 1
        assert seen["growth"]["key_columns"] == chosen


def test_growth_after_retrain(starting: Starting) -> None:
    """
    学習し直して, 足した行が評価から外れても, 前に選んだ列を初めから選んでおき, 結果を見
    て足した回数は残ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    with_adder(starting)
    draft = {"evaluation": starting.evaluation()}
    seen = starting.first(UNSURE)
    data = gather(starting)
    body = items_body(
        starting, PROBLEM, seen, data, key_columns=["member_id"], **draft
    )
    ask(starting, PROBLEM, body)
    lengthen(starting, HELD + 40)
    starting.first(UNSURE)
    starting.retrain(1)
    lengthen(starting, HELD)
    seen = starting.first(UNSURE)
    (left,) = seen["items"]["left"]
    assert (left["data"]["source"], left["count"]) == (data["source"], 40)
    assert left["key_columns"] == ["member_id"]
    growth = seen["growth"]
    assert (growth["looks"], growth["key_columns"]) == (1, ["member_id"])


def test_no_growth(choosing: Choosing) -> None:
    """
    言い切れた答えと, データの特徴を知る問いのように, 足せない問いには, 目安が付かないこ
    とを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    with_adder(choosing)
    second = walk(choosing, None)
    choosing.meter.hits["b-2"] = hits_of(62)
    unknown = {"rows": None, "small": False, "times": MAX_TIMES}
    seen = choosing.measured(second, line=UNSURE)
    assert seen["growth"] is not None
    assert estimate(choosing, second, seen, line=UNSURE) != unknown
    others: list[dict[str, Any]] = [
        {"line": SURE},
        {"kind": "describe", "line": None},
    ]
    for asked in others:
        seen = choosing.measured(second, **asked)
        assert seen["items"]["reason"] is not None
        assert seen["growth"] is None
        assert estimate(choosing, second, seen, **asked) == unknown


@pytest.mark.parametrize(
    "error", [ZeroDivisionError, KeyError, AttributeError, OSError]
)
def test_growth_without_estimate(
    choosing: Choosing,
    error: type[Exception],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    どんな例外で件数を見積もれなくても, 測った結果と, 足す欄の値は返り, 見積もれないこ
    とを返して, 訳をログに残すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    error: type[Exception]
        見積もるときに起きる例外
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具
    caplog: pytest.LogCaptureFixture
        ログを読む道具

    Returns
    ----------
    None
    """
    with_adder(choosing)
    second = walk(choosing, None)
    choosing.meter.hits["b-2"] = hits_of(62)

    async def broken(*args: Any) -> Needed:
        raise error("form")

    monkeypatch.setattr(theme_growth, "needed_items", broken)
    seen = choosing.measured(second, line=UNSURE)
    assert seen["report"]["lead"]
    assert "member_id" in seen["growth"]["columns"]
    with caplog.at_level(logging.ERROR):
        found = estimate(choosing, second, seen, line=UNSURE)
    assert found == UNKNOWN
    assert error.__name__ in caplog.text


def test_outdated_estimate(choosing: Choosing) -> None:
    """
    ほかの画面で行を足した後に, 足す前の結果を見て目安を頼むと, 測り直さずに断り, 新しい
    結果を見てから頼めば返すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    with_adder(choosing)
    second = walk(choosing, None)
    choosing.meter.hits["b-2"] = hits_of(62)
    asked: dict[str, Any] = {"line": UNSURE}
    seen = choosing.measured(second, **asked)
    ask(choosing, second, items_body(choosing, second, seen, gather(choosing)))
    lengthen(choosing, HELD + 40)
    known = len(choosing.meter.asked)
    refused = {"detail": UNKEPT}
    assert estimate(choosing, second, seen, 409, **asked) == refused
    assert len(choosing.meter.asked) == known
    # ほかの画面で測り終えていても, 前の結果を見ている画面には返さない
    again = choosing.measured(second, **asked)
    assert again["measurement"] != seen["measurement"]
    known = len(choosing.meter.asked)
    assert estimate(choosing, second, seen, 409, **asked) == refused
    assert estimate(choosing, second, again, **asked)["rows"] is not None
    assert len(choosing.meter.asked) == known
    # 番号は省けない (省くと, 古い結果を見ていることに気付けない)
    path = f"/problems/{second}/needed-items"
    choosing.call("POST", path, {"kind": "usable", **asked}, 422)


@pytest.mark.parametrize("place", ["first", "again"])
def test_estimate_after_retrain(
    starting: Starting, place: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    学習し直した後に, 前の結果を見て目安を頼んでも, 評価に使う行を取り分け直さないことを
    確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    place: str
        1 つ目の答えを確定する前 (first) か, 後 (again) か
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    asked: dict[str, Any] = {"line": UNSURE}
    if place == "first":
        asked["evaluation"] = starting.evaluation()
    else:
        settle_first(starting, SURE)
    seen = starting.measured(PROBLEM, **asked)
    assert estimate(starting, PROBLEM, seen, **asked)["rows"] is not None
    cuts = counted_cuts(monkeypatch)
    starting.retrain(1)
    starting.registered = ["r-2"]
    known = len(starting.meter.asked)
    refused = estimate(starting, PROBLEM, seen, 409, **asked)
    assert refused == {"detail": UNKEPT}
    assert (cuts, len(starting.meter.asked)) == ([], known)
    seen = starting.measured(PROBLEM, **asked)
    assert cuts == [PROBLEM]
    assert estimate(starting, PROBLEM, seen, **asked)["rows"] is not None
    assert cuts == [PROBLEM]


@pytest.mark.parametrize(("line", "rows"), [(UNSURE, 290), (0.66, 500)])
@pytest.mark.parametrize("cause", ["refused", "unwritten"])
def test_estimate_without_retake(
    starting: Starting,
    line: float,
    rows: int,
    cause: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    答えを確定した後に学習し直し, 評価の行を取り直せないときも, 前の答えと同じ行で測った
    結果から, 何度読み直しても目安を返すことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    line: float
        使ってよい線
    rows: int
        足す件数の目安
    cause: str
        取り分けを断られる (refused) か, 取り分けた行の記録を書けない (unwritten) か
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    settle_first(starting, SURE)
    starting.retrain()

    async def refuse(bundle: str, body: dict[str, Any]) -> dict[str, Any]:
        return {"reason": "取り分けられない訳。"}

    def fail(*args: Any) -> None:
        raise OSError("ディスクがいっぱい")

    if cause == "refused":
        starting.split = refuse
    else:
        monkeypatch.setattr(ThemeStore, "write_first", fail)
    cuts = counted_cuts(monkeypatch)
    assert reread(starting, PROBLEM, cuts, line=line) == [rows] * 3
    # 読み直すたびに, 取り直しは試している
    assert cuts == [PROBLEM] * 3


@pytest.mark.parametrize("cause", ["unanswered", "unknown"])
def test_estimate_without_answer(
    choosing: Choosing, cause: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    測った結果の番号から答えを求め直せないときも, 何度読み直しても目安を返し, 測ったとき
    と線が違って見積もれなければ, 断らずに見積もれないことを返すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    cause: str
        推論の段階が答えない (unanswered) か, 前のモデルを測れず, 予測できなかった行の
        偏りが番号からは分からない (unknown) か
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    with_adder(choosing)
    second = walk(choosing, None)
    meter = choosing.meter
    meter.hits["b-2"] = hits_of(62)
    seen = choosing.measured(second, line=UNSURE)
    rows = estimate(choosing, second, seen, line=UNSURE)["rows"]
    assert rows is not None
    measure, answer = meter.measure, meter.answer
    lost = {"measurement": None, "reason": "前のモデルは、予測できません。"}
    effect = {"count": 1, "metrics": None, "gap": None, "used": "line"}

    async def half(bundle: str, body: dict[str, Any]) -> dict[str, Any]:
        found = await measure(bundle, body)
        alone = {"other": lost, "gap": None, "gap_reason": lost["reason"]}
        return {**found, **alone, "left_out_effect": effect}

    async def blank(body: dict[str, Any]) -> dict[str, Any]:
        return {**await answer(body), "left_out_effect": None}

    async def silent(body: dict[str, Any]) -> dict[str, Any]:
        raise HTTPException(503, "答えられません。")

    if cause == "unknown":
        monkeypatch.setattr(meter, "measure", half)
        monkeypatch.setattr(meter, "answer", blank)
    else:
        monkeypatch.setattr(meter, "answer", silent)
    assert reread(choosing, second, [], line=UNSURE) == [rows] * 3
    seen = choosing.measured(second, line=UNSURE)
    known = len(meter.asked)
    assert estimate(choosing, second, seen, line=0.66) == UNKNOWN
    assert len(meter.asked) == known
    # 番号が違えば, 答えを求め直せなくても断る
    old = {"measurement": "m" + str(seen["measurement"])}
    refused = estimate(choosing, second, old, 409, line=UNSURE)
    assert refused == {"detail": UNKEPT}


def test_estimate_after_restart(
    starting: Starting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    起動し直して, 測った結果を何も覚えていないときは, 測らずに 1 度だけ断り, 読み直せば何
    度でも目安を返すことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    settle_first(starting, SURE)
    starting.retrain()
    cuts = counted_cuts(monkeypatch)
    seen = starting.measured(PROBLEM, line=UNSURE)
    rows = estimate(starting, PROBLEM, seen, line=UNSURE)["rows"]
    assert rows is not None
    starting.restart()
    known = len(starting.meter.asked), len(cuts)
    refused = estimate(starting, PROBLEM, seen, 409, line=UNSURE)
    assert refused == {"detail": UNKEPT}
    assert (len(starting.meter.asked), len(cuts)) == known
    assert reread(starting, PROBLEM, cuts, line=UNSURE) == [rows] * 3


def test_estimate_while_down(
    choosing: Choosing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    推論の段階が落ちていて, 見ていた結果が替わったかも分からない間は, 替わったとは言わず
    に, 見積もれないことを返すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    with_adder(choosing)
    second = walk(choosing, None)
    choosing.meter.hits["b-2"] = hits_of(62)
    seen = choosing.measured(second, line=UNSURE)

    async def down(self: Any, *args: Any) -> Measured:
        return Measured(None, "落ちています。", passing=True)

    monkeypatch.setattr(theme_candidates.Candidates, "look_over", down)
    assert estimate(choosing, second, seen, line=UNSURE) == UNKNOWN


def test_estimate_in_lineup(
    lining: Lining, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    並べたモデルに, 時間内に測り終わらなかったものがあっても, 見ていた結果が同じなら, そ
    のモデルを測らずに目安を返し, 選んでいないモデルだけが替わったときも, 測らずに断るこ
    とを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ秒数の差し替え

    Returns
    ----------
    None
    """
    problem = lining.start()
    other, _ = lining.build(problem, *map(hits_of, (60, 62)))
    monkeypatch.setattr(theme_candidates, "OTHERS_SECONDS", 0.0)
    seen = lining.measured(problem, line=UNSURE)
    assert seen["lineup"]["waiting"] and seen["growth"] is not None
    monkeypatch.setattr(theme_candidates, "OTHERS_SECONDS", 60.0)
    known = len(lining.meter.asked)
    found = estimate(lining, problem, seen, line=UNSURE)
    assert found["rows"] is not None
    assert len(lining.meter.asked) == known
    seen = lining.measured(problem, line=UNSURE)
    assert not seen["lineup"]["waiting"]
    known = len(lining.meter.asked)
    estimate(lining, problem, seen, line=UNSURE)
    lining.bundles = {**lining.bundles, other: "n-new"}
    lining.registered = list(lining.bundles.values())
    lining.meter.hits["n-new"] = hits_of(61)
    refused = estimate(lining, problem, seen, 409, line=UNSURE)
    assert refused == {"detail": UNKEPT}
    assert len(lining.meter.asked) == known


def test_growth_view(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    画像と領域の組かと, 気にしない範囲を決めると言い切れることがあるかが分かることと, 今
    の評価か, 測った返事が無ければ, 何も返さず, 見積もらないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """

    async def needed(*args: Any) -> Needed:
        return Needed(120)

    monkeypatch.setattr(theme_growth, "needed_items", needed)
    monkeypatch.setattr(theme_growth, "used_evaluation", lambda one: one)
    monkeypatch.setattr(theme_growth, "measured_rows", lambda *args: 20)
    for name in ("images", "masks"):
        (tmp_path / name).mkdir()
    evaluation = evaluation_of(
        tmp_path / "images", masks=str(tmp_path / "masks")
    )
    # フォルダのデータでは, 「行」でなく「件」と書いた文を外す
    answer = {"missing": [worded(MORE_ROWS, ITEMS), SET_MARGIN]}
    folder = {"evaluation": {"data": {"loader": "segmentation_folder"}}}
    measured = SimpleNamespace(reply={"answer": answer, "measurement": folder})

    def looked_at(attached: Any, measured: Any) -> Any:
        return SimpleNamespace(
            attached=attached, standing=SimpleNamespace(measured=measured)
        )

    def view(attached: Any, measured: Any) -> Any:
        return growth_view(looked_at(attached, measured), {})

    def rows(looked: Any) -> Any:
        candidates: Any = None
        asked = Asked("usable", 0.8, None)

        return asyncio.run(needed_view(candidates, looked, asked))["rows"]

    assert rows(looked_at((evaluation,), measured)) == 120
    silent = SimpleNamespace(reply=None)
    for looked in (None, looked_at(None, None), looked_at(None, silent)):
        assert rows(looked) is None
    assert view((evaluation,), measured) == {
        "next": SET_MARGIN,
        "widens": True,
        "looks": 0,
        "columns": [],
        "key_columns": [],
        "pair": True,
    }
    assert view(None, measured) is None
    assert view((None,), measured) is None
    assert view((evaluation,), None) is None
    assert view((evaluation,), silent) is None
    assert view((evaluation,), SimpleNamespace(reply={}))["next"] == ""


@pytest.mark.parametrize("unit", [ROWS, ITEMS])
def test_other_steps(unit: str) -> None:
    """
    件数を増やすように勧める文だけを外し, その訳と, 線や範囲を決めることは残すことと, 増
    やすように勧める文が全て GROWING にあることを確かめる関数

    Parameters
    ----------
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    None
    """
    guard = WIDE_GUARD.format(name="recall")
    missing = [guard, worded(MORE_ROWS, unit), SET_MARGIN, NO_LINE]
    assert other_steps({"missing": missing}, unit) == (
        "しきい値 (recall) を守れているかを言い切れません。"
        f"{SET_MARGIN}{NO_LINE}"
    )
    assert other_steps({}, unit) == ""
    assert not is_growing(f"{guard}ほかの文。", unit)
    words = [
        text
        for module in (
            ml_quest.conclusion,
            ml_quest.measurement,
            theme_rejudge,
        )
        for name, text in inspect.getmembers(module, lambda x: type(x) is str)
        if name != "MORE_ITEMS"
        and text.isprintable()
        and "件数を増やすと" in text
    ]
    assert len(set(words)) >= 5
    for text in [*words, theme_candidates.MORE_ROWS]:
        assert is_growing(worded(text.format(name="mae"), unit), unit)


def test_added_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    後から足した行の数から, 次に足したときに引き継がなかった分を引くことと, 評価が無けれ
    ば 0 になることを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    added = [
        SimpleNamespace(added_rows=40, lost_added_rows=0),
        SimpleNamespace(added_rows=30, lost_added_rows=5),
    ]
    monkeypatch.setattr(theme_growth, "used_evaluation", lambda one: one)
    attached: Any = (SimpleNamespace(added=added),)
    assert added_rows(attached) == 65
    nothing: Any = (None,)
    assert added_rows(nothing) == added_rows(None) == 0


@pytest.mark.parametrize(
    ("line", "marked"), [(UNSURE, True), (SURE, True), (UNSURE, False)]
)
def test_left_source(starting: Starting, line: float, marked: bool) -> None:
    """
    外れた行を足し直すときは, 言い切れていてもいなくても, 前と中身の違うデータを足さず,
    見つからないのか, 中身が違うのかを分けて返し, 移した先を選べば足し直せることを確かめ
    る関数

    Parameters
    ----------
    starting: Starting
        利用者
    line: float
        使ってよい線 (まだ言い切れない線と, 言い切れる線)
    marked: bool
        最後に, 移した先から足し直すか. 偽なら, 中身の違うデータを新しいデータとして足す

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    draft = {"evaluation": starting.evaluation()}
    seen, data = starting.first(UNSURE), gather(starting)
    body = items_body(starting, PROBLEM, seen, data, **draft)
    ask(starting, PROBLEM, body)
    lengthen(starting, HELD + 40)
    starting.first(UNSURE)
    starting.retrain(1)
    lengthen(starting, HELD)
    seen = starting.first(line)
    (left,) = seen["items"]["left"]
    place = Path(left["data"]["source"])
    asked = len(adder.asked)

    def again(source: Path, digest: Any = left["digest"]) -> dict[str, Any]:
        body = items_body(
            starting,
            PROBLEM,
            seen,
            {**left["data"], "source": str(source)},
            key_columns=left["key_columns"],
            line=line,
            left_digest=digest,
            **draft,
        )

        return ask(starting, PROBLEM, body)

    moved = place.with_name("moved.csv")
    shutil.move(place, moved)
    done = again(place)
    assert (done["added"], done["source"]) == (0, "gone")
    # 言い切れた答えでは, 足せない理由と, 代わりにできることを返す
    decided = seen["items"]["reason"]
    assert done["reason"] == (NO_SOURCE if line == UNSURE else decided)
    raw = moved.read_bytes()
    (*_, last) = raw.splitlines(keepends=True)
    row = last.replace(str(max(GATHERED)).encode(), b"9999")
    for content in (raw + row, raw.replace(last, b""), raw.replace(last, row)):
        assert content != raw
        place.write_bytes(content)
        done = again(place)
        assert (done["added"], done["source"]) == (0, "other")
        assert done["reason"] == (OTHER_SOURCE if line == UNSURE else decided)
    # ほかの外れた行のデータと同じでも, 頼まれた行のデータと違えば足さない
    done = again(moved, "0" * 64)
    assert (done["added"], done["source"]) == (0, "other")
    assert done["reason"] == OTHER_SOURCE
    # 頼んだだけでは, 足した回数も, 外れた行も変わらない
    assert len(adder.asked) == asked
    now = starting.first(line)
    assert now["measurement"] == seen["measurement"]
    assert (now["items"], now["growth"]) == (seen["items"], seen["growth"])
    done = again(moved) if marked else again(place, None)
    assert (done["added"], done["source"]) == (40, None)


def test_source_state(tmp_path: Path) -> None:
    """
    選んだデータを, 今も外れている記録のデータとだけ比べ, 画像と離れた領域の中身も比べる
    ことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    images, masks = tmp_path / "images", tmp_path / "masks"
    for folder in (images, masks):
        folder.mkdir()
        (folder / "a.png").write_bytes(b"first")
    data = EvaluationData(source=str(images), options={"masks": str(masks)})
    digest = data_digest(data.source, data.options)
    assert digest is not None

    def dropped(source_digest: str, missing: Optional[int]) -> Any:
        added = SimpleNamespace(source_digest=source_digest)
        return SimpleNamespace(added=added, missing=missing)

    here, other = dropped(digest, 4), dropped("0" * 64, 4)
    assert source_state([other, here], data) == "same"
    assert source_state([other], data) == "other"
    # 外れた行がもう無い記録とは比べない
    assert source_state([other, dropped(digest, 0)], data) == "other"
    # 足し直すように頼まれたときは, その行のデータとだけ比べる
    assert source_state([other, here], data, digest) == "same"
    assert source_state([other, here], data, "0" * 64) == "other"
    (masks / "a.png").write_bytes(b"second")
    assert source_state([here], data) == "other"
    shutil.rmtree(masks)
    assert source_state([here], data) == "gone"
    for left in ([], [dropped(digest, None)]):
        assert source_state(left, data) is None
        assert source_state(left, data, digest) == "gone"


def test_measured_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    測れなかった行は, 目安の元にする行の数に入れず, 1 行も測れないか, 行の数が分からなく
    ても, 1 より小さくしないことを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    looked: Any = SimpleNamespace(attached=None)
    reply = {
        "measurement": {"left_out": {"unlabeled": 3}},
        "widened": {"left_out": {"unlabeled": 1, "unmatched": 2}},
    }
    for total, rows in ((20, 14), (6, 1), (None, 1)):
        monkeypatch.setattr(
            theme_growth,
            "evaluation_rows",
            lambda attached, origin=None, total=total: total,
        )
        assert measured_rows(reply, looked) == rows


def test_column_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    表なら表の列を, フォルダなら直下の表の列だけを, いつも同じ順に読み, 読めない表があれ
    ば空になることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数を差し替える道具

    Returns
    ----------
    None
    """
    table = tmp_path / "rows.csv"
    write_rows(table, [["id", "年齢", "y"], ["1", "20", "0"]])
    monkeypatch.setenv("HOME", str(tmp_path))
    for source in (str(table), "~/rows.csv"):
        names = column_names(EvaluationData(source=source))
        assert names == ["id", "年齢", "y"]
    folder = tmp_path / "images"
    (folder / "cats").mkdir(parents=True)
    # 表でないファイルと, 表のような名前のフォルダは読まない
    (folder / "cover.png").write_bytes(b"image")
    (folder / "old.csv").mkdir()
    data = EvaluationData(source=str(folder))
    assert column_names(data) == []
    write_rows(folder / "metadata.csv", [["file_name", "camera"], ["a", "1"]])
    # 直下でない表は, 正解や説明の表ではない
    write_rows(folder / "cats" / "notes.csv", [["memo"], ["a"]])
    for source in (str(folder), "~/images"):
        names = column_names(EvaluationData(source=source))
        assert names == ["file_name", "camera"]
    for name in "dbfaec":
        write_rows(folder / f"{name}.csv", [["file_name", name], ["a", "1"]])
    assert column_names(data) == ["file_name", *"abcdef", "camera"]
    (folder / "z.xlsx").write_bytes(b"not a workbook")
    assert column_names(data) == []
    for name in ("gone.csv", "broken.xlsx"):
        place = tmp_path / name
        if name.startswith("broken"):
            place.write_bytes(b"not a workbook")
        assert column_names(EvaluationData(source=str(place))) == []


def test_key_choices(tmp_path: Path) -> None:
    """
    正解の列は選べず, 評価に無いまとまりの列は初めから選ばず, 画像と領域の組では列を選べ
    ないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    table = tmp_path / "rows.csv"
    write_rows(table, [["id", " site ", "y", "z"], ["1", "a", "0", "1"]])
    evaluation = evaluation_of(table)
    for data, columns, keys in (
        ({"target": "y"}, ["id", " site ", "z"], []),
        ({"targets": ["y", "z"]}, ["id", " site "], []),
        ({"target": "y", "group_column": "id"}, ["id", " site ", "z"], ["id"]),
        ({"group_column": "site"}, ["id", " site ", "y", "z"], [" site "]),
        ({"group_column": "gone"}, ["id", " site ", "y", "z"], []),
    ):
        found = key_choices(evaluation, {"data": data})
        assert found == {"columns": columns, "key_columns": keys}
    nothing = Evaluation.model_construct(data=None, added=[], dropped=[])
    assert key_choices(nothing, {}) == {"columns": [], "key_columns": []}
    folder = tmp_path / "cells"
    for name in ("images", "masks"):
        (folder / name).mkdir(parents=True)
        (folder / name / "1.png").write_text(name, encoding="utf-8")
    write_rows(folder / "images" / "metadata.csv", [["file_name"], ["1.png"]])
    pair = evaluation_of(folder / "images", masks=str(folder / "masks"))
    assert key_choices(pair, {"data": {"group_column": "file_name"}}) == {
        "columns": [],
        "key_columns": [],
    }
