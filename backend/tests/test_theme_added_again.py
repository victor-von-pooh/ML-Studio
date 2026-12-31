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
from typing import Any, Optional, Union

import pytest
import yaml
from test_answers import NEXT, OWN_FIELDS, PROBLEM, brief
from test_measures import ACCURACY
from test_theme_added import (
    COUNT,
    LATER,
    WIDER,
    add_later,
    added_to,
    attached_of,
    choosing,
    dropped_record,
    grow,
    grow_waiting,
    later_record,
    left_note,
    looked,
    measured_rows,
    record_for,
    refilling,
    split_evaluation,
    starting,
    waiting_record,
)
from test_theme_choices import Choosing
from test_theme_first import Starting
from test_theme_held import Refilling
from test_theme_rows import READING, read_rows, read_table, write_rows
from test_theme_trials import Trying

from ml_studio.theme_added import (
    LEFT_ADDED,
    LEFT_LIMIT,
    WRONG_BASE,
    Base,
    left_words,
    unfit_left,
)
from ml_studio.theme_first import KEPT_ROWS, RENEWED_ROWS, Firsts
from ml_studio.theme_looks import LOOKED
from ml_studio.theme_records import (
    FORMAT_VERSION,
    Added,
    AnswerInput,
    CheckedModel,
    Dropped,
    EvaluationData,
    FirstRows,
    dropped_records,
    looks_of,
    unused_records,
)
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


def settle_first(user: Starting, line: float = 0.5) -> str:
    """
    1 つ目の答えを確定して, 学習し直す前のテーマを作る関数

    Parameters
    ----------
    user: Starting
        利用者
    line: float = 0.5
        使ってよい線

    Returns
    ----------
    theme: str
        テーマの識別子
    """
    user.settle("good", user.first(line), goes=False, line=line)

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


def missing_of(rows: Union[FirstRows, dict[str, Any]]) -> list[Any]:
    """
    外れた記録ごとの, まだ入っていない行の数を集める関数

    Parameters
    ----------
    rows: Union[FirstRows, dict[str, Any]]
        先に取り分けた行か, 評価

    Returns
    ----------
    missing: list[Any]
        行の数. 足した順
    """
    kept = rows if isinstance(rows, dict) else rows.model_dump()
    missing = [item["missing"] for item in kept["dropped"]]

    return missing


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
    limit = left_note(count, LEFT_LIMIT)
    for found in (seen, anew(user) if user.themes() else user.first(0.5)):
        assert found["report"]["detail"] == lead + left_note(count)
        assert limit in found["fixed"]
    user.settle("good", seen, goes=False, line=0.5)
    (theme,) = user.themes()
    latest = theme["questions"][0]["conclusions"][-1]
    assert latest["limits"].count(limit) == 1
    # 確定した後に開き直しても, 答えの限界と画面の文が食い違わない
    found = anew(user)
    assert found["report"]["detail"] == left_note(count)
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
    assert rows is not None and rows.added == []
    assert missing_of(rows) == [COUNT]
    told(starting, seen, COUNT, "")
    (evaluation,) = starting.themes()[0]["evaluations"]
    kept = [item.model_dump(mode="json") for item in rows.dropped]
    assert evaluation["dropped"] == kept
    # 人がデータを替えると, 外れた行の話は当てはまらなくなる. 回数だけを残す
    (theme,) = starting.themes()
    body = {k: evaluation[k] for k in evaluation if k not in OWN_FIELDS}
    data = {**evaluation["data"], "source": starting.source}
    sent = {**body, "revision": theme["revision"], "data": data}
    path = f"/themes/{theme['id']}/evaluations/{evaluation['id']}"
    (moved,) = starting.call("PUT", path, sent, 200)["evaluations"]
    assert moved["dropped"] == [{**kept[0], "missing": None}]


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
    assert (evaluation["added"], missing_of(evaluation)) == ([], [COUNT])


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
    kept = left_note(len(SECOND)) if grown else ""
    assert anew(starting)["report"]["detail"] == RENEWED_ROWS + kept
    starting.retrain(2)
    seen = anew(starting)
    assert measured_rows(starting)[0] == 100
    count = COUNT + len(SECOND) * grown
    rows = ThemeStore(starting.directory).read_again(theme, PROBLEM)
    assert rows is not None and looks_of(rows) == 1 + grown
    told(starting, seen, count, RENEWED_ROWS)
    evaluation = starting.themes()[0]["evaluations"][-1]
    assert missing_of(evaluation) == [len(SECOND)] * grown + [COUNT]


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
    assert missing_of(evaluation) == [COUNT]
    # 外れた行をもう一度足せば, 知らせも限界の文も消え, 回数だけが残る
    grow(starting, PROBLEM)
    seen = anew(starting)
    detail, limits = seen["report"]["detail"], seen["fixed"]
    assert (detail, limits) == (None, [looked(2 + grown)])
    old = [left_note(COUNT, LEFT_LIMIT), looked(1 + grown)]
    assert sorted(seen["unfit"]) == sorted(old)
    starting.settle("good", seen, goes=False, line=0.5)
    latest = starting.themes()[0]["questions"][0]["conclusions"][-1]
    assert left_note(COUNT, LEFT_LIMIT) not in latest["limits"]


@pytest.mark.parametrize("back", [False, True])
def test_left_on_both(starting: Starting, back: bool) -> None:
    """
    取り直した行とテーマの評価の両方に足してあるとき, どちらの行で測っても, もう片方に
    足した行が入っていないことを知らせ, 両方で測り直した回数を残すことを確かめる関数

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
    counts = [COUNT, len(SECOND), len(THIRD)]
    assert missing_of(evaluation) == counts[: 3 if back else 1]
    assert len(evaluation["added"]) == (0 if back else 2)


def put_data(
    user: Union[Starting, Refilling],
    evaluation: dict[str, Any],
    source: str,
    status: int = 200,
    **extra: Any,
) -> None:
    """
    テーマの画面で, 評価のデータを替える関数

    Parameters
    ----------
    user: Union[Starting, Refilling]
        利用者
    evaluation: dict[str, Any]
        直す前の評価
    source: str
        替えるデータの場所
    status: int = 200
        返るはずの状態
    **extra: Any
        上書きする項目

    Returns
    ----------
    None
    """
    (theme,) = user.themes()
    body = {k: evaluation[k] for k in evaluation if k not in OWN_FIELDS}
    body["data"] = {**evaluation["data"], "source": source}
    path = f"/themes/{theme['id']}/evaluations/{evaluation['id']}"
    sent = {**body, "revision": theme["revision"], **extra}
    user.call("PUT", path, sent, status)


@pytest.mark.parametrize("back", [False, True])
@pytest.mark.parametrize("grown", [False, True])
def test_left_with_new_data(
    starting: Starting, grown: bool, back: bool
) -> None:
    """
    取り直した行に足した後, 人が評価のデータを替えると, 当てはまらなくなった行の話は出
    さず, 足して測り直した回数だけを評価に残すことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    grown: bool
        学習し直す前に, テーマの評価にも足してあるか
    back: bool
        データを替える前に, 元の取り分け方に戻るか

    Returns
    ----------
    None
    """
    name = settle_first(starting)
    if grown:
        grow(starting, PROBLEM, SECOND)
    starting.retrain(1)
    anew(starting)
    grow_again(starting, name)
    if back:
        starting.retrain(0)
        anew(starting)
    store = ThemeStore(starting.directory)
    held = store.again_held(name, PROBLEM)
    assert held is not None
    (theme,) = starting.themes()
    evaluation = theme["evaluations"][-1]
    # 断られたときと, 名前だけを直したときは, 取り直した行もそのまま使う
    put_data(starting, evaluation, starting.source, 409, revision="0" * 8)
    kept = evaluation["data"]["source"]
    put_data(starting, evaluation, kept, name="直した名前")
    assert store.again_held(name, PROBLEM) == held
    put_data(starting, evaluation, starting.source)
    assert store.again_held(name, PROBLEM) is None
    seen = starting.draft(PROBLEM)
    starting.settle("unclear", {**seen, "measurement": None}, goes=False)
    (theme,) = starting.themes()
    assert missing_of(theme["evaluations"][-1]) == [None] * (1 + grown)
    latest = theme["questions"][0]["conclusions"][-1]
    texts = [*seen["fixed"], *seen["unfit"], *latest["limits"]]
    assert not [text for text in texts if "後から" in text]


def test_back_for_other_evaluation(starting: Starting) -> None:
    """
    取り直した行が, 問いの今の評価ではないもののために足したものでも, 元の取り分け方に
    戻って測れることを確かめる関数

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
    held = grow_again(starting, theme)
    other = held.model_copy(update={"evaluation": "e-9"})
    store = ThemeStore(starting.directory)
    store.again_path(theme, PROBLEM).write_text(
        other.model_dump_json(), encoding="utf-8"
    )
    starting.retrain(0)
    told(starting, anew(starting), COUNT, "")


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
    assert (seen["report"]["detail"], seen["fixed"]) == (None, [looked(2)])
    assert measured_rows(starting)[0] == 100 + COUNT
    starting.settle("good", seen, goes=False, line=0.5)
    evaluation = starting.themes()[0]["evaluations"][-1]
    assert (len(evaluation["added"]), missing_of(evaluation)) == (1, [0])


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
    assert left_note(COUNT) in anew(starting)["report"]["detail"]
    store = ThemeStore(starting.directory)
    rows = store.read_again(theme, PROBLEM)
    assert rows is not None and Path(rows.data.source).exists()
    starting.retrain(0)
    seen = anew(starting)
    assert (seen["report"]["detail"], seen["fixed"]) == (None, [looked(1)])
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
    (after,) = starting.themes()
    assert len(after["questions"]) == 2
    # 答えに使った評価は変わらないので, 外れた記録も書かない
    assert after["evaluations"][0]["dropped"] == []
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
    limit = left_note(COUNT, LEFT_LIMIT)
    again = looked(1) if settled else looked(1, LOOKED)
    assert seen["fixed"] == [again, limit]
    if settled:
        note = KEPT_ROWS.format("取り分けられない訳。")
        found = seen["report"]["detail"]
        assert found == note + left_note(COUNT)
        starting.settle("good", seen, goes=False, line=0.5)
    else:
        assert seen["reason"] == "取り分けられない訳。"
        starting.settle("unclear", {**seen, "measurement": None}, goes=False)
        # 開き直しても, 確定した答えに残した限界が今も当てはまる
        found = starting.draft(PROBLEM)
        assert (found["fixed"], found["unfit"]) == ([again, limit], [])
    (after,) = starting.themes()
    latest = after["questions"][0]["conclusions"][-1]
    assert latest["limits"].count(limit) == 1
    evaluation = after["evaluations"][-1]
    assert missing_of(evaluation) == [COUNT]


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
    assert seen["report"]["detail"] == lead + left_note(COUNT)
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
    grown = grow_waiting(refilling, rows)
    assert refilling.measured(problem, **body)["fixed"] == [looked(1, WIDER)]
    assert refilling.measured_on() == grown.data.source

    async def refuse(bundle: str, sent: dict[str, Any]) -> dict[str, Any]:
        return {"reason": "取り分けられない訳。"}

    refilling.split = refuse
    refilling.results = [brief("good", id="res-8")]
    refilling.bundles["res-8"], refilling.turns["b-8"] = "b-8", 2
    seen = refilling.measured(problem, **body)
    assert seen["reason"] == "取り分けられない訳。"
    limits = [looked(1, LOOKED), left_note(COUNT, LEFT_LIMIT)]
    assert seen["fixed"] == limits


def test_again_by_question(refilling: Refilling) -> None:
    """
    取り直した行の記録を問題ごとに分け, 1 つの問いの取り直しも, 評価のデータを替えるこ
    とも, 別の問いで足した行を消さないことを確かめる関数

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
    grown = grow_waiting(refilling, rows)
    assert learn(other, "b-9", 2)["report"]["detail"] == RENEWED_ROWS
    names = {held_name(AGAIN_FILE, item) for item in (PROBLEM, other)}
    found = {path.name for path in (store.themes_dir / theme).glob("again*")}
    assert found == names
    seen = learn(PROBLEM, "b-8", 3)
    assert seen["report"]["detail"] == RENEWED_ROWS
    assert store.read_again(theme, PROBLEM) == grown
    assert refilling.measured_on() == grown.data.source
    (stored,) = refilling.themes()
    used = {
        item["problem"]["id"]: item["evaluation"]
        for item in stored["questions"]
    }
    (evaluation,) = [
        item for item in stored["evaluations"] if item["id"] == used[other]
    ]
    assert evaluation["id"] != used[PROBLEM]
    put_data(refilling, evaluation, refilling.source)
    assert store.again_held(theme, other) is None
    assert store.again_held(theme, PROBLEM) == grown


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
    # 開き直せば, 足した行で確定できる. 1 回足したので, 前と同じ線には届かない
    assert starting.first(0.5)["undecided"] is not None
    starting.settle("good", starting.first(0.48), line=0.48)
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
    interrupt(monkeypatch, lambda store: store.add_first_rows(rows, added, []))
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
            store.add_first_rows(before, added, [])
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
    left = left_note(count) if turn else None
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
    left = "" if turn == 1 else left_note(COUNT)
    assert seen["report"]["detail"] == RENEWED_ROWS + left
    assert measured_rows(starting)[0] == 100 + (COUNT if turn == 1 else 0)
    # 使わなかった取り分けの表は残らない. 外れた記録が指す表は, 数え直すのに使うので残る
    rows = ThemeStore(starting.directory).read_again(theme, PROBLEM)
    (evaluation,) = starting.themes()[0]["evaluations"]
    assert rows is not None
    used = [
        evaluation["data"]["source"],
        evaluation["set_aside"]["rest"]["source"],
        rows.data.source,
        rows.made.rest.source,
        *(item.added.evaluation_data.source for item in rows.dropped),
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
    for wrong in ({"theme": "0" * 12}, {"evaluation": "0" * 12}):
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
        store.add_first_rows(rows, wrong, [])
    assert (raised.value.status, raised.value.detail) == (409, WRONG_BASE)
    shutil.rmtree(Path(added.data.source).parent)
    with pytest.raises(ThemeError) as raised:
        store.add_first_rows(rows, added, [])
    assert (raised.value.status, raised.value.detail) == (409, CHANGED_ROWS)
    assert store.read_first(PROBLEM) == rows


@pytest.mark.parametrize("version", [15, 16, 17, FORMAT_VERSION])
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
    assert record["format_version"] == FORMAT_VERSION
    # 今の版のテーマは, 見ている画面を開き直さなくてよいように, 書き直さない
    assert (path.read_bytes() == kept) is (version == FORMAT_VERSION)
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
        for key in ("added", "added_rows", "dropped", "back"):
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
    left = [dropped_record(item, 3) for item in grown.added]
    moved = grown.model_copy(update={"added": [], "dropped": left})
    other = starting.directory / grown.theme / FIRST_FILE
    other.write_text(moved.model_dump_json(), "utf-8")
    assert best_rows(paths, PROBLEM) == moved
    # 測り直した回数が少なくても, 足した行が入っているほうを使う
    other.write_text(grown.model_dump_json(), "utf-8")
    thrice = [left[0].model_dump(mode="json")] * 3
    path.write_text(json.dumps({**old, "theme": name, "dropped": thrice}))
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
    store.add_rows(theme.id, question, before, added, [])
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
            store.add_rows(theme.id, question, before, added, [])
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

    def add(rows: Optional[FirstRows], added: Added) -> None:
        add_later(starting, PROBLEM, rows, added)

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
    theme = settle_first(starting, 0.48)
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


def test_dropped_records() -> None:
    """
    外れた記録を, 足した順に 1 度ずつ集め, 今の行に入っている記録と, 前の行のために書い
    た数え直しは使わないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    one, two, three = [
        added_to(first, mark, added_at=f"2026-12-2{mark}T10:00:00+09:00")
        for mark in "234"
    ]
    used = first.model_copy(
        update={"added": [two], "dropped": [dropped_record(one, 5)]}
    )
    made = first.set_aside
    assert made is not None and first.data is not None
    held = FirstRows(
        theme="0" * 12,
        evaluation=first.id,
        bundle="b-1",
        data=first.data,
        made=made.model_copy(update={"evaluation_digest": "9" * 64}),
        added=[three],
        dropped=[dropped_record(one, 7), dropped_record(two, 20)],
    )
    # 取り直した行に足した 20 行は, まだ数え直していない
    left = [dropped_record(one, 5), dropped_record(three, 20)]
    assert dropped_records(used, held) == left
    assert dropped_records(held, used) == held.dropped
    assert dropped_records(None, held, used) == [*held.dropped, left[1]]
    assert dropped_records(used, None) == used.dropped
    assert dropped_records(None, None) == []
    # 集める順ではなく, 足した順に並べる
    late = first.model_copy(update={"dropped": [left[1]]})
    early = first.model_copy(update={"added": [one]})
    kept = [item.added for item in dropped_records(late, early)]
    assert kept == [one, three]
    assert [looks_of(item) for item in (used, held)] == [2, 3]

    assert unused_records(used, None) == used.dropped
    assert unused_records(used, held) == left
    # 元の取り分け方に戻ったときに数え直したものは, その評価のときだけ使う
    counted = [dropped_record(one, 0), dropped_record(three, 1)]
    back = held.model_copy(update={"back": counted})
    assert unused_records(used, back) == counted
    other = used.model_copy(update={"id": "e9"})
    assert unused_records(other, back) == left
    # 数え直した後で, 評価を選び直して加わった記録も落とさない
    back = held.model_copy(update={"back": counted[1:]})
    assert unused_records(used, back) == [left[0], counted[1]]
    # 行の話をしないと決めた記録があれば, 渡した順によらずそれを使う
    silent = first.model_copy(update={"dropped": [dropped_record(one, None)]})
    for pair in ((held, silent), (silent, held)):
        assert dropped_records(None, *pair)[0] == silent.dropped[0]
    # 取り直した行に替えた評価では, その行の記録だけを使う
    same = used.model_copy(update={"set_aside": held.made})
    assert unused_records(same, back) == used.dropped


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
    # 問題のデータに入れた行は, 評価に足し直せないので知らせない
    assert missing_of(rows) == [0 if refilled else COUNT]
    left = None if refilled else left_note(COUNT)
    assert seen["report"]["detail"] == left
    held = {tuple(row) for row in read_rows(rows.data.source)}
    learned = {tuple(row) for row in read_rows(rows.made.rest.source)}
    assert not held & learned


def named_record(name: str, missing: Optional[int]) -> Dropped:
    """
    あるファイルの行を足した記録が, 外れたものを作る関数

    Parameters
    ----------
    name: str
        ファイルの名前
    missing: Optional[int]
        まだ入っていない行の数

    Returns
    ----------
    dropped: Dropped
        外れた記録
    """
    source = EvaluationData(source=f"/data/{name}")
    added = added_to(split_evaluation(), "2", source=source)
    dropped = dropped_record(added, missing)

    return dropped


def test_left_words() -> None:
    """
    外れた行の文に, まだ入っていない行の数とファイルの名前を出し, 数や名前が違っても今
    は当てはまらない文だと見分けることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    many = named_record("12 月.csv", 1200)
    few = named_record("1 月.csv", 40)
    gone = [named_record("古い.csv", missing) for missing in (0, None)]
    assert left_words(LEFT_ADDED, [], "行") == ""
    assert left_words(LEFT_ADDED, gone, "行") == ""
    assert left_words(LEFT_ADDED, [*gone, many], "行") == (
        "後から評価に足した 1,200 行（12 月.csv）は入っていません。その行も使うに"
        "は、もう一度足してください。"
    )
    # 同じ名前は 1 度だけ, 名前が多ければ初めの 3 つだけを書く
    assert "1,280 行（12 月.csv、1 月.csv）は" in left_words(
        LEFT_LIMIT, [many, few, few], "行"
    )
    more = [named_record(f"{number}.csv", 1) for number in range(4)]
    assert "3 行（0.csv、1.csv、2.csv）は" in left_words(
        LEFT_LIMIT, more[:3], "行"
    )
    assert "4 行（0.csv、1.csv、2.csv など）は" in left_words(
        LEFT_LIMIT, more, "行"
    )
    limits = [left_words(LEFT_LIMIT, left, "行") for left in ([few], [many])]
    pictures = left_words(LEFT_LIMIT, [few], "件")
    assert "行" not in pictures.replace("行い", "")
    for detail in (CHANGED_ROWS, CHANGED_SPLIT):
        assert "行" not in worded(detail, "件")
    odd = left_words(LEFT_LIMIT, [named_record("改\n行.csv", 3)], "行")
    written = ["人の書いた限界", *limits, pictures, odd]
    assert unfit_left(written, []) == [*limits, pictures, odd]
    assert unfit_left(written, [limits[0], odd]) == [limits[1], pictures]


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
    (first,) = attached_of(choosing, second)[0].evaluations
    left = dropped_record(added_to(first, "2", problem=PROBLEM), 7)

    def drop(record: dict[str, Any]) -> None:
        kept = left.model_dump(mode="json")
        record["evaluations"][0]["dropped"] = [kept]

    choosing.edit_record(drop)
    store = ThemeStore(choosing.directory)
    counts = []
    for problem in (PROBLEM, second):
        attached = store.attached(problem)
        assert attached is not None
        counts.append(store.left_records(attached))
    assert counts == [[left], []]
    seen = choosing.measured(second)
    # 同じ行を見て決めるので, 測り直した回数だけは引き継ぐ
    assert (seen["report"]["detail"], seen["fixed"]) == (
        None,
        [looked(1, WIDER)],
    )
    kept = attached_of(choosing, second)[0].evaluations[0]
    assert kept.dropped == [left] and looks_of(kept) == 1


def test_looks_of_own_environment(tmp_path: Path) -> None:
    """
    環境に替える前の評価で, 行を足して測り直した回数を, 別の環境で比べる新しい評価に引き
    継がないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    answers = Trying(tmp_path / "studio" / "themes")
    with answers.client:
        answers.change("2" * 64)
        problem = answers.begin()
        (path,) = answers.directory.glob("*/theme.yaml")
        record = yaml.safe_load(path.read_text("utf-8"))
        left = [
            dropped_record(added_to(split_evaluation(), mark)).model_dump(
                mode="json"
            )
            for mark in "23"
        ]
        record["evaluations"][0]["dropped"] = left
        path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
        answers.run(problem, simulator=True, environment="own")
        (theme,) = answers.themes()
        looks = [len(item["dropped"]) for item in theme["evaluations"]]
        assert looks == [2, 0]
