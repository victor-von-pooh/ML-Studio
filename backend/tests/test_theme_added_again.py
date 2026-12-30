"""行を足した記録が, 取り直しや, ほかの画面の操作と重なっても失われないことのテスト"""

import asyncio
import json
import os
import shutil
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import pytest
import yaml
from test_answers import NEXT, OWN_FIELDS, PROBLEM, brief
from test_measures import ACCURACY
from test_theme_added import (
    COUNT,
    LATER,
    attached_of,
    choosing,
    grow,
    grow_waiting,
    later_record,
    measured_rows,
    record_for,
    refilling,
    starting,
    waiting_record,
)
from test_theme_choices import Choosing
from test_theme_first import Starting
from test_theme_held import Refilling
from test_theme_rows import READING, read_rows, read_table, write_rows

from ml_studio.theme_added import (
    LEFT_ADDED,
    LEFT_LIMIT,
    WRONG_BASE,
    Base,
    left_words,
    unfit_left,
)
from ml_studio.theme_first import KEPT_ROWS, RENEWED_ROWS, Firsts, Looked
from ml_studio.theme_measures import Standing
from ml_studio.theme_records import (
    Added,
    AnswerInput,
    CheckedModel,
    FirstRows,
    looks_of,
    with_looks,
)
from ml_studio.theme_results import Choices
from ml_studio.theme_store import (
    ADDED_PREFIX,
    AGAIN_FILE,
    CHANGED_ROWS,
    CHANGED_SPLIT,
    FIRST_FILE,
    LEFTOVER_SECONDS,
    MISSING_THEME,
    ROWS_DIR_NAME,
    THEME_FILE,
    TRIAL_FILE,
    ThemeError,
    ThemeStore,
    best_rows,
    held_name,
)
from ml_studio.theme_units import worded

__all__ = ["choosing", "refilling", "starting"]

# 2 回目と 3 回目に足す行の番号
SECOND = range(2000, 2000 + 10)
THIRD = range(3000, 3000 + 5)


def settle_first(user: Starting) -> str:
    """
    1 つ目の答えを確定して, 学習し直す前のテーマを作る関数

    Parameters
    ----------
    user: Starting
        利用者

    Returns
    ----------
    theme: str
        テーマの識別子
    """
    user.settle("good", user.first(0.5), goes=False, line=0.5)

    return str(user.themes()[0]["id"])


def anew(user: Starting) -> dict[str, Any]:
    """
    答えを確定した 1 つ目の問いを, 今のモデルで測る関数

    Parameters
    ----------
    user: Starting
        利用者

    Returns
    ----------
    seen: dict[str, Any]
        測った結果
    """
    seen = dict(user.measured(PROBLEM, line=0.5))

    return seen


def grow_again(
    user: Starting, theme: str, numbers: range = range(LATER, LATER + COUNT)
) -> FirstRows:
    """
    答えを確定した後に取り直した行に, 行を足す関数

    Parameters
    ----------
    user: Starting
        利用者
    theme: str
        テーマの識別子
    numbers: range = range(LATER, LATER + COUNT)
        足す行の番号

    Returns
    ----------
    grown: FirstRows
        足した後の記録
    """
    rows = ThemeStore(user.directory).read_again(theme, PROBLEM)
    grown = grow_waiting(user, rows, numbers)

    return grown


def interrupt(
    patch: pytest.MonkeyPatch, act: Callable[[ThemeStore], object]
) -> None:
    """
    答えを確定するために測り終えてから書くまでの間に, ほかの画面の操作を 1 度入れる関
    数

    Parameters
    ----------
    patch: pytest.MonkeyPatch
        関数を差し替える道具
    act: Callable[[ThemeStore], object]
        ほかの画面の操作

    Returns
    ----------
    None
    """
    plain, waiting = ThemeStore.answer, [act]

    def answer(self: ThemeStore, *args: Any, **options: Any) -> Any:
        while waiting:
            waiting.pop()(self)
        return plain(self, *args, **options)

    patch.setattr(ThemeStore, "answer", answer)


def between(user: Starting, act: Callable[[], object]) -> None:
    """
    行を取り分けている間に, ほかの画面の操作を 1 度入れる関数

    Parameters
    ----------
    user: Starting
        利用者
    act: Callable[[], object]
        ほかの画面の操作

    Returns
    ----------
    None
    """
    waiting = [act]

    def once() -> None:
        while waiting:
            waiting.pop()()

    user.between = once


def told(user: Starting, seen: dict[str, Any], count: int, lead: str) -> None:
    """
    足した行が外れたことが, 何度見ても出て, 確定した答えの限界にも残ることを確かめる関
    数

    Parameters
    ----------
    user: Starting
        利用者
    seen: dict[str, Any]
        測った結果
    count: int
        外れた行の数
    lead: str
        知らせの前に出る文

    Returns
    ----------
    None
    """
    limit = LEFT_LIMIT.format(count)
    for found in (seen, anew(user) if user.themes() else user.first(0.5)):
        assert found["report"]["detail"] == lead + LEFT_ADDED.format(count)
        assert limit in found["fixed"]
    user.settle("good", seen, goes=False, line=0.5)
    (theme,) = user.themes()
    latest = theme["questions"][0]["conclusions"][-1]
    assert latest["limits"].count(limit) == 1
    # 確定した後に開き直しても, 答えの限界と画面の文が食い違わない
    found = anew(user)
    assert found["report"]["detail"] == LEFT_ADDED.format(count)
    assert (limit in found["fixed"], found["unfit"]) == (True, [])


def test_left_before_theme(starting: Starting) -> None:
    """
    まだテーマに無い評価に足した行が, 別の取り分け方になって外れたことを, 確定するまで
    知らせ続けることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    grow_waiting(starting, store.read_first(PROBLEM))
    starting.retrain(1)
    seen = starting.first(0.5)
    rows = store.read_first(PROBLEM)
    assert rows is not None and (rows.added, rows.dropped_looks) == ([], 1)
    assert list(rows.dropped_rows.values()) == [COUNT]
    told(starting, seen, COUNT, "")
    (evaluation,) = starting.themes()[0]["evaluations"]
    assert evaluation["dropped_looks"] == 1
    assert evaluation["dropped_rows"] == rows.dropped_rows
    # 人がデータを替えると, 外れた行の話は当てはまらなくなる. 回数だけを残す
    (theme,) = starting.themes()
    body = {k: evaluation[k] for k in evaluation if k not in OWN_FIELDS}
    data = {**evaluation["data"], "source": starting.source}
    sent = {**body, "revision": theme["revision"], "data": data}
    path = f"/themes/{theme['id']}/evaluations/{evaluation['id']}"
    (moved,) = starting.call("PUT", path, sent, 200)["evaluations"]
    assert (moved["dropped_looks"], moved["dropped_rows"]) == (1, {})


def test_left_from_theme(starting: Starting) -> None:
    """
    テーマの評価に足した行が, 別の取り分け方になって外れたことを, 確定した後まで残すこ
    とを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    settle_first(starting)
    grow(starting, PROBLEM)
    starting.retrain(1)
    told(starting, anew(starting), COUNT, RENEWED_ROWS)
    evaluation = starting.themes()[0]["evaluations"][-1]
    assert (evaluation["added"], evaluation["dropped_looks"]) == ([], 1)


@pytest.mark.parametrize("grown", [False, True])
def test_left_from_again(starting: Starting, grown: bool) -> None:
    """
    取り直した行に足した後, 別の取り分け方で学習し直すと, 取り直した行に足した行も, そ
    の前にテーマの評価に足した行も外れたことを知らせることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    grown: bool
        学習し直す前に, テーマの評価にも足してあるか

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    if grown:
        grow(starting, PROBLEM, SECOND)
    starting.retrain(1)
    anew(starting)
    grow_again(starting, theme)
    kept = LEFT_ADDED.format(len(SECOND)) if grown else ""
    assert anew(starting)["report"]["detail"] == RENEWED_ROWS + kept
    starting.retrain(2)
    seen = anew(starting)
    assert measured_rows(starting)[0] == 100
    count = COUNT + len(SECOND) * grown
    rows = ThemeStore(starting.directory).read_again(theme, PROBLEM)
    assert rows is not None and looks_of(rows) == 1 + grown
    told(starting, seen, count, RENEWED_ROWS)
    evaluation = starting.themes()[0]["evaluations"][-1]
    assert evaluation["dropped_looks"] == 1 + grown


@pytest.mark.parametrize(
    ("grown", "gone"), [(False, False), (True, False), (False, True)]
)
def test_left_on_return(starting: Starting, grown: bool, gone: bool) -> None:
    """
    取り直した行に足した後, 元の取り分け方に戻ると, 元の行で測り, 取り直した行に足した
    行が入っていないことを知らせることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    grown: bool
        学習し直す前に, テーマの評価にも足してあるか
    gone: bool
        取り直した行に足した後の表が, 元の取り分け方に戻る前に消えているか

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    if grown:
        grow(starting, PROBLEM, SECOND)
    starting.retrain(1)
    anew(starting)
    held = grow_again(starting, theme)
    if gone:
        shutil.rmtree(Path(held.data.source).parent)
    starting.retrain(0)
    seen = anew(starting)
    assert measured_rows(starting)[0] == 100 + len(SECOND) * grown
    told(starting, seen, COUNT, "")
    store = ThemeStore(starting.directory)
    assert store.again_held(theme, PROBLEM) is None
    evaluation = starting.themes()[0]["evaluations"][-1]
    assert len(evaluation["added"]) == grown
    # 結果を見てから足した回数は, 使わなかった行の分も数える
    assert evaluation["dropped_looks"] == 1
    # 外れた行をもう一度足せば, 知らせも限界の文も消える
    grow(starting, PROBLEM)
    seen = anew(starting)
    assert (seen["report"]["detail"], seen["fixed"]) == (None, [])
    assert seen["unfit"] == [LEFT_LIMIT.format(COUNT)]
    starting.settle("good", seen, goes=False, line=0.5)
    latest = starting.themes()[0]["questions"][0]["conclusions"][-1]
    assert LEFT_LIMIT.format(COUNT) not in latest["limits"]


@pytest.mark.parametrize("back", [False, True])
def test_left_on_both(starting: Starting, back: bool) -> None:
    """
    取り直した行とテーマの評価の両方に足してあるとき, どちらの行で測っても, もう片方に
    足した行が入っていないことを知らせ, 測り直した回数は多いほうを残すことを確かめる関
    数

    Parameters
    ----------
    starting: Starting
        利用者
    back: bool
        取り直した行の取り分け方に, もう一度戻るか. テーマの評価に足すと, 前に取り直し
        た行は使わなくなるので, 両方に足した行が外れる

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    starting.retrain(1)
    anew(starting)
    grow_again(starting, theme)
    starting.retrain(0)
    anew(starting)
    grow(starting, PROBLEM, SECOND)
    grow(starting, PROBLEM, THIRD)
    if back:
        starting.retrain(1)
    seen, later = anew(starting), len(SECOND) + len(THIRD)
    left, lead = (COUNT + later, RENEWED_ROWS) if back else (COUNT, "")
    assert measured_rows(starting)[0] == 100 + (0 if back else later)
    told(starting, seen, left, lead)
    evaluation = starting.themes()[0]["evaluations"][-1]
    kept = (len(evaluation["added"]), evaluation["dropped_looks"])
    assert kept == ((0, 2) if back else (2, 0))
    assert sum(evaluation["dropped_rows"].values()) == left


def test_looks_unused_again(starting: Starting) -> None:
    """
    評価と取り直した行に同じデータを足し, 元の取り分け方に戻ると, 外れた行は無いので何も
    知らせず, 測り直した回数だけを答えの評価に残すことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    grow(starting, PROBLEM)
    starting.retrain(1)
    anew(starting)
    grow_again(starting, theme)
    starting.retrain(0)
    seen = anew(starting)
    assert (seen["report"]["detail"], seen["fixed"]) == (None, [])
    assert measured_rows(starting)[0] == 100 + COUNT
    starting.settle("good", seen, goes=False, line=0.5)
    evaluation = starting.themes()[0]["evaluations"][-1]
    assert len(evaluation["added"]) == evaluation["dropped_looks"] == 1
    assert evaluation["dropped_rows"] == {}


def test_left_unused_again(starting: Starting) -> None:
    """
    取り直した行に何も足していなければ, 元の取り分け方に戻ったときに記録も表も消え, 何
    も知らせないことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    grow(starting, PROBLEM)
    starting.retrain(1)
    assert LEFT_ADDED.format(COUNT) in anew(starting)["report"]["detail"]
    store = ThemeStore(starting.directory)
    rows = store.read_again(theme, PROBLEM)
    assert rows is not None and Path(rows.data.source).exists()
    starting.retrain(0)
    seen = anew(starting)
    assert (seen["report"]["detail"], seen["fixed"]) == (None, [])
    assert store.again_held(theme, PROBLEM) is None
    assert not Path(rows.data.source).exists()


def test_kept_without_answer(starting: Starting) -> None:
    """
    答えを確定し直さずに次の問いだけを足しても, 取り直した行に足した行は残ることを確か
    める関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    starting.retrain(1)
    anew(starting)
    grown = grow_again(starting, theme)
    # 問題を作らない次の問いは, 測り直さなくても足せる
    starting.answer(
        conclusion=None, next_question={**NEXT}, with_problem=False
    )
    assert len(starting.themes()[0]["questions"]) == 2
    assert ThemeStore(starting.directory).read_again(theme, PROBLEM) == grown
    anew(starting)
    assert measured_rows(starting)[0] == 100 + COUNT


@pytest.mark.parametrize("settled", [False, True])
def test_left_unmatched(starting: Starting, settled: bool) -> None:
    """
    学習し直した後に行を取り分けられなくても, 前に足した行を使っていないことを知らせ,
    確定した答えの限界に残すことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    settled: bool
        1 つ目の答えを確定した後か

    Returns
    ----------
    None
    """
    store = ThemeStore(starting.directory)
    if settled:
        theme = settle_first(starting)
        starting.retrain(1)
        anew(starting)
        grow_again(starting, theme)
    else:
        starting.first(0.5)
        grow_waiting(starting, store.read_first(PROBLEM))

    async def refuse(bundle: str, body: dict[str, Any]) -> dict[str, Any]:
        return {"reason": "取り分けられない訳。"}

    starting.split = refuse
    starting.retrain(2)
    seen = anew(starting) if settled else starting.first(0.5)
    limit = LEFT_LIMIT.format(COUNT)
    assert seen["fixed"] == [limit]
    if settled:
        note = KEPT_ROWS.format("取り分けられない訳。")
        found = seen["report"]["detail"]
        assert found == note + LEFT_ADDED.format(COUNT)
        starting.settle("good", seen, goes=False, line=0.5)
    else:
        assert seen["reason"] == "取り分けられない訳。"
        starting.settle("unclear", {**seen, "measurement": None}, goes=False)
    (after,) = starting.themes()
    latest = after["questions"][0]["conclusions"][-1]
    assert latest["limits"].count(limit) == 1
    evaluation = after["evaluations"][-1]
    assert list(evaluation["dropped_rows"].values()) == [COUNT]
    assert evaluation["dropped_looks"] == 1


@pytest.mark.parametrize("settled", [False, True])
def test_left_with_lost_table(starting: Starting, settled: bool) -> None:
    """
    足した後の表が消えても, 取り分け直したときに, 足した行が外れたことを知らせることを
    確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    settled: bool
        1 つ目の答えを確定した後か

    Returns
    ----------
    None
    """
    store = ThemeStore(starting.directory)
    if settled:
        theme = settle_first(starting)
        starting.retrain(1)
        anew(starting)
        grown = grow_again(starting, theme)
    else:
        starting.first(0.5)
        grown = grow_waiting(starting, store.read_first(PROBLEM))
    shutil.rmtree(Path(grown.data.source).parent)
    seen = anew(starting) if settled else starting.first(0.5)
    lead = RENEWED_ROWS if settled else ""
    assert seen["report"]["detail"] == lead + LEFT_ADDED.format(COUNT)
    assert measured_rows(starting)[0] == 100


def undecided_question(user: Refilling) -> str:
    """
    同じテーマに, 別のデータを使い, 何で測るかをまだ決めていない問いを作る関数

    Parameters
    ----------
    user: Refilling
        利用者

    Returns
    ----------
    problem: str
        問題の識別子
    """
    user.go(PROBLEM, None, next_question=None)
    names, *rows = read_table(user.problems[PROBLEM]["data"]["source"])
    apart = [[str(int(row[0]) + 5000), *row[1:]] for row in rows]
    problem = user.separate_question([names, *apart])
    user.meter.hits["b-7"] = user.meter.hits["b-1"]
    user.solved, user.results = problem, [brief("good", id="res-7")]
    user.bundles["res-7"], user.turns["b-7"] = "b-7", 1

    return problem


def other_question(user: Refilling) -> str:
    """
    同じテーマに, 別のデータで行を取り分けて答えを確定した, もう 1 つの問いを作る関数

    Parameters
    ----------
    user: Refilling
        利用者

    Returns
    ----------
    problem: str
        問題の識別子
    """
    problem = undecided_question(user)
    user.go(problem, None, "x", next_question=None)

    return problem


def test_left_undecided(refilling: Refilling) -> None:
    """
    テーマに付いていて評価をまだ決めていない問いでも, 取り分けた行に足して測り, 学習し直
    した後に取り分けられなければ, 足した行を使っていないことを知らせることを確かめる関
    数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    problem = undecided_question(refilling)
    drafted = refilling.draft(problem)["draft"]["evaluation"]
    body = {"evaluation": {**drafted, "metric": ACCURACY}}
    refilling.measured(problem, **body)
    store = ThemeStore(refilling.directory)
    rows = store.read_first(problem, refilling.themes()[0]["id"])
    assert rows is not None and rows.made.problem == problem
    grown = store.add_first_rows(rows, waiting_record(refilling, rows))
    assert refilling.measured(problem, **body)["fixed"] == []
    assert refilling.measured_on() == grown.data.source

    async def refuse(bundle: str, sent: dict[str, Any]) -> dict[str, Any]:
        return {"reason": "取り分けられない訳。"}

    refilling.split = refuse
    refilling.results = [brief("good", id="res-8")]
    refilling.bundles["res-8"], refilling.turns["b-8"] = "b-8", 2
    seen = refilling.measured(problem, **body)
    assert seen["reason"] == "取り分けられない訳。"
    assert seen["fixed"] == [LEFT_LIMIT.format(COUNT)]


def test_again_by_question(refilling: Refilling) -> None:
    """
    取り直した行の記録を問題ごとに分け, 1 つの問いの取り直しが, 別の問いで足した行を消
    さないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    other = other_question(refilling)

    def learn(problem: str, bundle: str, turn: int) -> dict[str, Any]:
        refilling.turns[bundle] = turn
        refilling.meter.hits[bundle] = refilling.meter.hits["b-1"]
        stamp = "2999-01-01T00:00:00Z"
        result = brief("good", id=f"r-{bundle}", created_at=stamp)
        refilling.solved, refilling.results = problem, [result]
        refilling.bundles[f"r-{bundle}"] = bundle
        return dict(refilling.measured(problem))

    assert learn(PROBLEM, "b-8", 3)["report"]["detail"] == RENEWED_ROWS
    store = ThemeStore(refilling.directory)
    theme = refilling.themes()[0]["id"]
    rows = store.read_again(theme, PROBLEM)
    assert rows is not None
    grown = store.add_first_rows(rows, waiting_record(refilling, rows))
    assert learn(other, "b-9", 2)["report"]["detail"] == RENEWED_ROWS
    names = {held_name(AGAIN_FILE, item) for item in (PROBLEM, other)}
    found = {path.name for path in (store.themes_dir / theme).glob("again*")}
    assert found == names
    seen = learn(PROBLEM, "b-8", 3)
    assert seen["report"]["detail"] == RENEWED_ROWS
    assert store.read_again(theme, PROBLEM) == grown
    assert refilling.measured_on() == grown.data.source


def test_drop_held(choosing: Choosing) -> None:
    """
    問いを消すと, その問題のために先に取り分けた行と取り直した行の記録も消え, ほかの問
    いのものは残ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    (theme,) = choosing.themes()
    place = choosing.directory / theme["id"]
    names = [FIRST_FILE, TRIAL_FILE, AGAIN_FILE]
    gone = [place / held_name(name, "e" * 12) for name in names]
    kept = [place / held_name(name, second) for name in names]
    for path in (*gone, *kept):
        path.write_text("{}", "utf-8")
    ThemeStore(choosing.directory).clear_rows(theme["id"])
    assert [path.exists() for path in gone] == [False] * 3
    assert [path.exists() for path in kept] == [True] * 3


def test_confirm_first_growing(
    starting: Starting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    1 つ目の答えの確定と行を足すのが重なると, 確定を断り, 足した行は残ることを確かめる
    関数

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
    seen = starting.first(0.5)
    grown: list[FirstRows] = []

    def act(store: ThemeStore) -> None:
        grown.append(grow_waiting(starting, store.read_first(PROBLEM)))

    interrupt(monkeypatch, act)
    refused = starting.settle("good", seen, 409, line=0.5)
    assert refused["detail"] == CHANGED_SPLIT
    store = ThemeStore(starting.directory)
    assert starting.themes() == [] and store.read_first(PROBLEM) == grown[0]
    # 開き直せば, 足した行で確定できる
    starting.settle("good", starting.first(0.5), line=0.5)
    (evaluation,) = starting.themes()[0]["evaluations"]
    assert evaluation["set_aside"]["added_rows"] == COUNT


def test_confirm_held_growing(
    choosing: Choosing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    評価の決まっていない後の問いでも, 確定と行を足すのが重なると確定を断り, 足した行で
    確定し直せることを確かめる関数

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
    second = choosing.walk("new")
    drafted = choosing.draft(second)["draft"]["evaluation"]
    evaluation = {**drafted, "metric": ACCURACY}
    choosing.measured(second, evaluation=evaluation)
    (theme,) = choosing.themes()
    store = ThemeStore(choosing.directory)
    rows = store.read_first(second, theme["id"])
    assert rows is not None
    model = CheckedModel(
        problem=second,
        result="result-of-2",
        bundle=rows.bundle,
        data_digest=rows.made.rest_digest,
    )
    counts = rows.made.evaluation_digest, rows.made.evaluation_rows
    added = later_record(
        rows.evaluation,
        rows.made,
        rows.data,
        Base(rows.data, *counts, {}, 0),
        store.added_place(rows.theme),
        second,
        [model],
        range(LATER, LATER + COUNT),
    )
    interrupt(monkeypatch, lambda store: store.add_first_rows(rows, added))
    with pytest.raises(AssertionError, match="409"):
        choosing.go(second, None, next_question=None)
    grown = store.read_first(second, theme["id"])
    assert grown is not None and grown.added == [added]
    # 足したので, 前に見ていたテーマのバージョンのままで確定できる
    choosing.measured(second, evaluation=evaluation)
    choosing.go(second, None, next_question=None)
    last = choosing.themes()[0]["evaluations"][-1]
    assert last["set_aside"]["added_rows"] == COUNT
    assert store.first_held(second, theme["id"]) is None


def test_confirm_again_growing(
    starting: Starting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    取り直した行での確定し直しと行を足すのが重なると, 確定を断り, 足した行は残ることを
    確かめる関数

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
    theme = settle_first(starting)
    starting.retrain(1)
    seen = anew(starting)
    interrupt(monkeypatch, lambda store: grow_again(starting, theme))
    refused = starting.settle("good", seen, 409, goes=False, line=0.5)
    assert refused["detail"] == CHANGED_SPLIT
    rows = ThemeStore(starting.directory).read_again(theme, PROBLEM)
    assert rows is not None and rows.made.added_rows == COUNT
    starting.settle("good", anew(starting), goes=False, line=0.5)
    evaluation = starting.themes()[0]["evaluations"][-1]
    assert evaluation["set_aside"]["added_rows"] == COUNT


def test_records_dropped_locked(
    starting: Starting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    答えを確定した後に記録を消すのは, 書くロックを取ったままなことを確かめる関数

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
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    rows = store.read_first(PROBLEM)
    plain, seen = Path.unlink, []

    def unlink(path: Path, missing_ok: bool = False) -> None:
        if path.suffix == ".json":
            seen.append(store.lock.locked())
        plain(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    store.answer(
        PROBLEM, AnswerInput.model_validate(starting.body()), rows=rows
    )
    assert seen and all(seen)


def test_refused_after_settled(starting: Starting) -> None:
    """
    答えを確定した後に, 前の記録のファイルが残っていても, 誰も読まない記録には足さない
    ことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    seen = starting.first(0.5)
    store = ThemeStore(starting.directory)
    before = store.read_first(PROBLEM)
    assert before is not None
    path = starting.directory / before.theme / FIRST_FILE
    kept, added = path.read_bytes(), waiting_record(starting, before)
    starting.settle("good", seen, goes=False, line=0.5)
    path.write_bytes(kept)

    def refuse() -> None:
        with pytest.raises(ThemeError) as raised:
            store.add_first_rows(before, added)
        found = raised.value.status, raised.value.detail
        assert found == (409, CHANGED_ROWS)
        assert path.read_bytes() == kept

    refuse()
    # 問いを消して, どのテーマにも付いていない問題に戻っても同じ
    (theme,) = starting.themes()
    asked, revision = theme["questions"][0]["id"], theme["revision"]
    place = f"/themes/{theme['id']}/questions/{asked}?revision={revision}"
    starting.call("DELETE", place, None, 200)
    refuse()


@pytest.mark.parametrize("turn", [0, 1])
@pytest.mark.parametrize("before", [False, True])
def test_grown_while_cutting(
    starting: Starting, before: bool, turn: int
) -> None:
    """
    学習し直した後に行を取り分けている間に, ほかの画面で行を足しても, 足した行を引き継
    ぐか, 外れたことを知らせることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    before: bool
        取り分ける前にも足してあるか
    turn: int
        学習し直したモデルが学習に使っていない行 (0 なら前のモデルと同じ)

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    if before:
        grow_waiting(starting, store.read_first(PROBLEM))
    starting.retrain(turn)
    between(
        starting,
        lambda: grow_waiting(starting, store.read_first(PROBLEM), SECOND),
    )
    seen = starting.first(0.5)
    count = COUNT * before + len(SECOND)
    left = LEFT_ADDED.format(count) if turn else None
    assert seen["report"]["detail"] == left
    assert measured_rows(starting)[0] == 100 + (0 if turn else count)
    rows = store.read_first(PROBLEM)
    assert rows is not None and looks_of(rows) == 1 + before
    # 使わなかった取り分けの表は残らない
    assert [path.name for path in starting.directory.iterdir()] == [rows.theme]


@pytest.mark.parametrize("turn", [1, 2])
def test_grown_while_retaking(starting: Starting, turn: int) -> None:
    """
    答えを確定した後の取り直しの間に, 前に取り直した行に足しても, 足した行を引き継ぐ
    か, 外れたことを知らせることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    turn: int
        もう一度学習し直したモデルが学習に使っていない行 (1 なら前のモデルと同じ)

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    starting.retrain(1)
    anew(starting)
    starting.retrain(turn)
    between(starting, lambda: grow_again(starting, theme))
    seen = anew(starting)
    left = "" if turn == 1 else LEFT_ADDED.format(COUNT)
    assert seen["report"]["detail"] == RENEWED_ROWS + left
    assert measured_rows(starting)[0] == 100 + (COUNT if turn == 1 else 0)
    # 使わなかった取り分けの表は残らない. 外れた行を足した表は, 書いている途中のものと見分
    # けられないので, しばらく残る
    rows = ThemeStore(starting.directory).read_again(theme, PROBLEM)
    (evaluation,) = starting.themes()[0]["evaluations"]
    assert rows is not None
    used = [
        evaluation["data"]["source"],
        evaluation["set_aside"]["rest"]["source"],
        rows.data.source,
        rows.made.rest.source,
    ]
    place = starting.directory / theme / ROWS_DIR_NAME
    kept = {Path(source).relative_to(place).parts[0] for source in used}
    more = {path.name for path in place.iterdir()} - kept
    assert [name for name in more if not name.startswith(ADDED_PREFIX)] == []


def test_taken_by_other_window(
    starting: Starting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    取り分けている間に, 別の窓が同じモデルで取り分け終えていれば, 自分の結果を捨てて,
    その行を使うことを確かめる関数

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
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    before = store.read_first(PROBLEM)
    assert before is not None
    starting.retrain(0)
    fresh = before.model_copy(update={"bundle": "r-2"})
    between(starting, lambda: store.write_first(fresh, before))
    starting.first(0.5)
    assert store.read_first(PROBLEM) == fresh
    assert measured_rows(starting)[1] == before.data.source
    assert [path.name for path in starting.directory.iterdir()] == [
        before.theme
    ]

    # 答えを確定した後の取り直しでも同じ
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    theme = starting.themes()[0]["id"]
    starting.retrain(1)
    anew(starting)
    again = store.read_again(theme, PROBLEM)
    assert again is not None
    place = starting.directory / theme / ROWS_DIR_NAME
    kept = sorted(place.iterdir())
    starting.retrain(1)
    fresh = again.model_copy(update={"bundle": "r-4"})
    between(starting, lambda: store.write_first(fresh, again, theme))
    anew(starting)
    assert store.read_again(theme, PROBLEM) == fresh
    assert measured_rows(starting)[1] == again.data.source
    assert sorted(place.iterdir()) == kept


def test_refused_writes(starting: Starting) -> None:
    """
    取り分けた行の記録を, 読んだときのままのときだけ書き, テーマや問いの状態が替わって
    いれば断ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    rows = store.read_first(PROBLEM)
    assert rows is not None
    fresh = rows.model_copy(update={"bundle": "r-9"})

    def refuse(
        record: FirstRows,
        before: Optional[FirstRows],
        theme: Optional[str],
        status: int = 409,
        detail: str = CHANGED_SPLIT,
    ) -> None:
        with pytest.raises(ThemeError) as raised:
            store.write_first(record, before, theme)
        assert (raised.value.status, raised.value.detail) == (status, detail)

    refuse(fresh, None, None)
    refuse(fresh, fresh, None)
    refuse(fresh, rows, rows.theme, 404, MISSING_THEME)
    store.write_first(fresh, rows)
    assert store.read_first(PROBLEM) == fresh

    # 答えを確定した後は, 取り直した行として, 今の評価のものだけを書く
    theme = settle_first(starting)
    assert store.first_held(PROBLEM) is None
    refuse(rows, None, None)
    (seen,) = starting.themes()
    used, asked = seen["evaluations"][0]["id"], seen["questions"][0]["id"]
    again = rows.model_copy(update={"theme": theme, "evaluation": used})
    for wrong in ({"theme": rows.theme}, {"evaluation": "0" * 12}):
        refuse(again.model_copy(update=wrong), None, theme)
    store.write_first(again, None, theme)
    assert store.again_held(theme, PROBLEM) == again

    # 取り分けている間に問いが消えていれば, 誰も読まない記録を残さない
    place = f"/themes/{theme}/questions/{asked}"
    starting.call("DELETE", f"{place}?revision={seen['revision']}", None, 200)
    refuse(again, None, theme)
    assert not (starting.directory / theme / FIRST_FILE).exists()


def test_drop_again(starting: Starting) -> None:
    """
    要らなくなった取り直した行を消す前に, ほかの画面で書き替わっていれば, 新しい記録を
    消さないことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    rows = store.read_first(PROBLEM)
    assert rows is not None
    theme = settle_first(starting)
    used = starting.themes()[0]["evaluations"][0]["id"]
    seen = rows.model_copy(update={"theme": theme, "evaluation": used})
    newer = seen.model_copy(update={"bundle": "r-9"})
    store.write_first(seen, None, theme)
    store.write_first(newer, seen, theme)
    store.drop_again(seen)
    assert store.again_held(theme, PROBLEM) == newer
    store.drop_again(newer)
    assert store.again_held(theme, PROBLEM) is None


def test_missing_first_table(starting: Starting) -> None:
    """
    足した後の表が, 記録する前に消えていれば, 記録を元のままにして断ることを確かめる関
    数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    rows = store.read_first(PROBLEM)
    assert rows is not None
    added = waiting_record(starting, rows)
    wrong = added.model_copy(update={"evaluation_digest": "0" * 64})
    with pytest.raises(ThemeError) as raised:
        store.add_first_rows(rows, wrong)
    assert (raised.value.status, raised.value.detail) == (409, WRONG_BASE)
    shutil.rmtree(Path(added.data.source).parent)
    with pytest.raises(ThemeError) as raised:
        store.add_first_rows(rows, added)
    assert (raised.value.status, raised.value.detail) == (409, CHANGED_ROWS)
    assert store.read_first(PROBLEM) == rows


@pytest.mark.parametrize("version", [15, 16])
def test_renewed_file(starting: Starting, version: int) -> None:
    """
    取り直した行に足す前に, 前の版で書いたテーマを今の版で書き直し, 前の版が記録を上書
    きできないようにすることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    version: int
        テーマのファイルの版

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    starting.retrain(1)
    anew(starting)
    path = starting.directory / theme / THEME_FILE
    record = yaml.safe_load(path.read_text("utf-8"))
    record["format_version"] = version
    path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    kept = path.read_bytes()
    seen = starting.themes()[0]
    grown = grow_again(starting, theme)
    record = yaml.safe_load(path.read_text("utf-8"))
    assert record["format_version"] == 16
    # 今の版のテーマは, 見ている画面を開き直さなくてよいように, 書き直さない
    assert (path.read_bytes() == kept) is (version == 16)
    after = starting.themes()[0]
    assert (after["evaluations"], after["updated_at"]) == (
        seen["evaluations"],
        seen["updated_at"],
    )
    assert ThemeStore(starting.directory).read_again(theme, PROBLEM) == grown


@pytest.mark.parametrize("name", ["0" * 12, "f" * 12])
def test_best_record(starting: Starting, name: str) -> None:
    """
    前の版が, 行を足した記録を読めずに別のフォルダにもう 1 つ書いても, 足した記録のほう
    を使い, その表が消えていれば残っているほうを使うことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    name: str
        前の版が書いたフォルダの名前 (足した記録より先か後に並ぶ)

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    rows = store.read_first(PROBLEM)
    assert rows is not None
    place = starting.directory / name
    shutil.copytree(starting.directory / rows.theme, place)
    old = json.loads(
        rows.model_dump_json().replace(f"/{rows.theme}/", f"/{name}/")
    )
    for item in (old, old["made"]):
        for key in ("added", "added_rows", "dropped_looks", "dropped_rows"):
            item.pop(key, None)
    # 1 つだけのときの記録に足した後で, 前の版が書いた形
    path = place / FIRST_FILE
    path.unlink()
    grown = grow_waiting(starting, rows)
    path.write_text(json.dumps({**old, "theme": name}), "utf-8")
    assert store.read_first(PROBLEM) == grown
    starting.first(0.5)
    assert measured_rows(starting)[0] == 100 + COUNT
    paths = store.first_paths(PROBLEM)
    assert len(paths) == 2 and best_rows(paths, PROBLEM) == grown
    # 足した行が外れたことの記録も, 何も無いものより先に使う
    moved = grown.model_copy(update={"added": [], "dropped_looks": 1})
    other = starting.directory / grown.theme / FIRST_FILE
    other.write_text(moved.model_dump_json(), "utf-8")
    assert best_rows(paths, PROBLEM) == moved
    # 測り直した回数が少なくても, 足した行が入っているほうを使う
    other.write_text(grown.model_dump_json(), "utf-8")
    path.write_text(json.dumps({**old, "theme": name, "dropped_looks": 3}))
    assert best_rows(paths, PROBLEM) == grown
    shutil.rmtree(Path(grown.data.source).parent)
    found = store.read_first(PROBLEM)
    assert found is not None and found.theme == name


def test_added_folder_kept(choosing: Choosing) -> None:
    """
    足した行を書いている途中の表を, ほかの問いの片付けが消さず, 記録に残らないまま長く
    残ったものと, 使わなくなったものだけを消すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    numbers = range(LATER, LATER + COUNT)
    theme, question, before, added = record_for(choosing, second, numbers)
    store = ThemeStore(choosing.directory)
    place = Path(added.data.source).parent
    assert place.name.startswith(ADDED_PREFIX)
    store.clear_rows(theme.id)
    assert place.exists()
    store.add_rows(theme.id, question, before, added)
    old = time.time() - LEFTOVER_SECONDS - 60
    left = store.added_place(theme.id)
    left.mkdir()
    for item in (place, left):
        os.utime(item, (old, old))
    store.clear_rows(theme.id)
    assert (place.exists(), left.exists()) == (True, False)


def test_growing_threads(choosing: Choosing) -> None:
    """
    同じ問いに同時に足しても, 1 つだけが足され, ほかは断られることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    records = [
        record_for(choosing, second, range(start, start + COUNT))
        for start in range(LATER, LATER + 400, 100)
    ]
    store, said = ThemeStore(choosing.directory), []

    def act(number: int) -> None:
        theme, question, before, added = records[number]
        try:
            store.add_rows(theme.id, question, before, added)
        except ThemeError as error:
            said.append((error.status, error.detail))

    threads = [
        threading.Thread(target=act, args=(number,)) for number in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert said == [(409, CHANGED_ROWS)] * 3
    assert len(choosing.themes()[0]["evaluations"]) == 2


def looked_at(user: Starting, rows: Optional[FirstRows]) -> Looked:
    """
    1 つ目の問いを測って分かったことを作る関数

    Parameters
    ----------
    user: Starting
        利用者
    rows: Optional[FirstRows]
        答えを確定するときに評価へ書く行

    Returns
    ----------
    looked: Looked
        問題の付いた問いと行
    """
    attached = ThemeStore(user.directory).attached(PROBLEM)
    choices = Choices((), None, "", False, None)
    looked = Looked(Standing(None, choices, None, False), attached, rows)

    return looked


def test_place_to_add(starting: Starting) -> None:
    """
    行を足す記録を, 測った行がどこにあるかから選ぶことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    store = ThemeStore(starting.directory)
    firsts: Any = Firsts.__new__(Firsts)
    firsts.store = store

    def add(rows: Optional[FirstRows], added: Added) -> None:
        asyncio.run(firsts.add(looked_at(starting, rows), added))

    # まだテーマに無い評価
    starting.first(0.5)
    rows = store.read_first(PROBLEM)
    assert rows is not None
    add(rows, waiting_record(starting, rows))
    assert starting.first(0.5)["report"] is not None
    assert measured_rows(starting)[0] == 100 + COUNT
    with pytest.raises(ThemeError) as raised:
        # 評価の行がどこにも無い
        add(None, waiting_record(starting, rows))
    assert (raised.value.status, raised.value.detail) == (409, WRONG_BASE)

    # テーマの評価
    theme = settle_first(starting)
    *_, added = record_for(starting, PROBLEM, SECOND)
    add(None, added)
    anew(starting)
    assert measured_rows(starting)[0] == 100 + COUNT + len(SECOND)

    # 取り直した行. テーマの評価に足しても, 測る行は変わらない
    starting.retrain(1)
    anew(starting)
    again = store.read_again(theme, PROBLEM)
    assert again is not None
    kept = starting.themes()[0]["evaluations"]
    add(again, waiting_record(starting, again, THIRD))
    anew(starting)
    assert measured_rows(starting)[0] == 100 + len(THIRD)
    assert starting.themes()[0]["evaluations"] == kept


def test_with_looks(starting: Starting) -> None:
    """
    前の行で測り直した回数を引き継いでも, 今の行の回数より少なくしないことを確かめる関
    数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.first(0.5)
    rows = ThemeStore(starting.directory).read_first(PROBLEM)
    grown = grow_waiting(starting, rows)
    twice = grown.model_copy(update={"dropped_looks": 1})
    assert [looks_of(with_looks(twice, count)) for count in (0, 2, 5)] == [
        2,
        2,
        5,
    ]
    assert with_looks(twice, 5).added == grown.added


def test_lock_of(starting: Starting) -> None:
    """
    テーマに付いた問いでは, 次の問題を作るのと同じロックを, 付いていなければ問題ごとの
    ロックを取ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    stored = ThemeStore(starting.directory).read(settle_first(starting))
    firsts: Any = Firsts.__new__(Firsts)
    firsts.locks = defaultdict(asyncio.Lock)
    firsts.problems = SimpleNamespace(making=defaultdict(asyncio.Lock))
    assert firsts.lock_of(PROBLEM, stored) is firsts.problems.making[stored.id]
    assert firsts.lock_of(PROBLEM, None) is firsts.locks[PROBLEM]
    assert firsts.lock_of("e" * 12, None) is not firsts.locks[PROBLEM]


def rest_with_later(
    user: Starting, grown: FirstRows, refilled: bool, kept: bool
) -> Callable[[str, dict[str, Any]], Any]:
    """
    評価に使う行は前と同じで, 足した行が残りの行か問題のデータに入る取り分けを作る関数

    Parameters
    ----------
    user: Starting
        利用者
    grown: FirstRows
        行を足した後の記録
    refilled: bool
        足した行が, 問題のデータに入っているか
    kept: bool
        足した行が, 残りの行に入っているか. 入っていなければ, 取り分けるときに除く

    Returns
    ----------
    split: Callable[[str, dict[str, Any]], Any]
        推論の段階の代わりに, 行を取り分ける関数
    """
    source = Path(user.problems[PROBLEM]["data"]["source"])
    header, *rows = read_table(str(source))
    held = rows[::4]
    later = read_rows(grown.added[0].source.source)
    if refilled:
        write_rows(source, [header, *rows, *later])
    rest = [row for row in rows if row not in held] + (later if kept else [])

    async def split(bundle: str, body: dict[str, Any]) -> dict[str, Any]:
        place = Path(body["directory"])
        place.mkdir(parents=True)
        sides = {
            "evaluation": (held, READING),
            "rest": (rest, {"sep": ","}),
        }
        excluded = 0 if kept else len(later)
        reply: dict[str, Any] = {"reason": None, "excluded": excluded}
        for name, (part, options) in sides.items():
            path = place / f"churn_{name}.csv"
            write_rows(path, [header, *part])
            reply[name] = {
                "path": str(path),
                "rows": len(part),
                "options": options,
            }
        return reply

    return split


@pytest.mark.parametrize(
    ("refilled", "kept"), [(True, True), (True, False), (False, True)]
)
def test_same_rows_other_rest(
    starting: Starting, refilled: bool, kept: bool
) -> None:
    """
    取り分け直した評価の行が同じでも, 学習に使ったデータか残りの行に足した行が入ってい
    れば, 足した行を引き継がないことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    refilled: bool
        rest_with_later と同じ
    kept: bool
        rest_with_later と同じ

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    first = store.read_first(PROBLEM)
    grown = grow_waiting(starting, first)
    split = rest_with_later(starting, grown, refilled, kept)
    starting.retrain(0)
    starting.split = split
    seen = starting.first(0.5)
    rows = store.read_first(PROBLEM)
    assert first is not None and rows is not None
    # 評価に使う行は, 足す前と同じ
    now, made = rows.made, first.made
    assert now.evaluation_digest == made.evaluation_digest
    assert (now.original_digest != made.original_digest) is refilled
    assert (now.rest_digest != made.rest_digest) is kept
    assert rows.added == []
    assert seen["report"]["detail"] == LEFT_ADDED.format(COUNT)
    held = {tuple(row) for row in read_rows(rows.data.source)}
    learned = {tuple(row) for row in read_rows(rows.made.rest.source)}
    assert not held & learned


def test_left_words() -> None:
    """
    外れた行の文を, 数え方に合わせ, 数が違っても今は当てはまらない文だと見分けることを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert left_words(LEFT_ADDED, 0, "行") == ""
    assert left_words(LEFT_ADDED, 1200, "行") == (
        "後から評価に足した 1,200 行は入っていません。その行も使うには、もう一度足し"
        "てください。"
    )
    limits = [left_words(LEFT_LIMIT, count, "行") for count in (40, 1200)]
    pictures = left_words(LEFT_LIMIT, 40, "件")
    assert "行" not in pictures.replace("行い", "")
    for detail in (CHANGED_ROWS, CHANGED_SPLIT):
        assert "行" not in worded(detail, "件")
    written = ["人の書いた限界", *limits, pictures]
    assert unfit_left(written, []) == [*limits, pictures]
    assert unfit_left(written, limits[:1]) == [limits[1], pictures]


def test_kept_question(choosing: Choosing) -> None:
    """
    別の問いの問題のデータから取り分けた評価を使う問いでは, 前の問いで外れた行のことを
    知らせないことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)

    def drop(record: dict[str, Any]) -> None:
        record["evaluations"][0]["dropped_rows"] = {"a" * 64: 7}
        record["evaluations"][0]["dropped_looks"] = 1

    choosing.edit_record(drop)
    store = ThemeStore(choosing.directory)
    counts = []
    for problem in (PROBLEM, second):
        attached = store.attached(problem)
        assert attached is not None
        counts.append(store.left_rows(attached))
    assert counts == [7, 0]
    seen = choosing.measured(second)
    assert (seen["report"]["detail"], seen["fixed"]) == (None, [])
    theme, _ = attached_of(choosing, second)
    assert theme.evaluations[0].dropped_looks == 1
