"""評価に行を足して測り直した回数で, 言い切る線と, 答えに残る限界が変わることのテスト"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import HTTPException
from ml_quest.conclusion import (
    SIMPLE_BEATS_CURRENT,
    SIMPLE_NEAR_CURRENT,
    SIMPLE_UNSURE,
    WIDE_DIFFERENCE,
)
from test_answers import CONCLUSION, PROBLEM
from test_measure_reviews import Reviewing
from test_measures import HELD, NEW_BUNDLE, hits_of, sent_evidence
from test_theme_added import (
    COUNT,
    LATER,
    WIDER,
    added_to,
    choosing,
    dropped_record,
    grow,
    grow_waiting,
    grown_by,
    left_note,
    looked,
    split_evaluation,
    starting,
    theme_of,
)
from test_theme_added_again import put_data
from test_theme_candidates import Lining, lining
from test_theme_choices import Choosing
from test_theme_first import Starting
from test_theme_open import Opening
from test_theme_rivals import ACTUAL, answers
from test_theme_sides import ONE_PERSON, Siding, latest
from test_themes import Themes, themes

from ml_studio.theme_added import LEFT_LIMIT
from ml_studio.theme_candidates import PICKED, WIDTH
from ml_studio.theme_looks import (
    BOTH_WIDTH,
    LOOKED,
    LOOKED_WIDTH,
    PLAIN_CURRENT,
    PLAIN_LINE,
    counted_looks,
    is_looked,
    looked_limits,
    with_looked,
)
from ml_studio.theme_moves import evaluation_rows, looks_record
from ml_studio.theme_records import (
    Dropped,
    Evaluation,
    FirstRows,
    carried_records,
    dropped_records,
    is_look_at,
    looks_of,
    loses_looks,
    origin_marks,
)
from ml_studio.theme_rejudge import WIDE_LINE
from ml_studio.theme_reports import WIDTH_NOTE
from ml_studio.theme_rivals import NO_RIVAL
from ml_studio.theme_store import (
    FIRST_FILE,
    THEME_FILE,
    ThemeStore,
    held_name,
)
from ml_studio.theme_units import ITEMS, worded
from ml_studio.theme_ways import Way, choose_way, eye_evaluation

# 使う用意 (fixture) を, ほかのテストから借りる
__all__ = ["answers", "choosing", "lining", "starting", "themes"]


def lost(count: int) -> list[Dropped]:
    """
    行を足して測り直した後で, その行が評価から外れた記録を作る関数

    Parameters
    ----------
    count: int
        足した回数

    Returns
    ----------
    dropped: list[Dropped]
        行の話はしない記録 (足した回数だけが残る)
    """
    dropped = [
        dropped_record(
            added_to(
                split_evaluation(), "2", added_at=f"2026-12-{day}T10:00:00Z"
            ),
            None,
        )
        for day in range(10, 10 + count)
    ]

    return dropped


def edit_evaluations(user: Any, looks: int, **extra: Any) -> None:
    """
    テーマの記録の全ての評価を, 決まった回数だけ足して測り直したものに書き換える関数

    Parameters
    ----------
    user: Any
        利用者
    looks: int
        足した回数
    **extra: Any
        ほかに書き換える項目

    Returns
    ----------
    None
    """
    (path,) = user.directory.glob(f"*/{THEME_FILE}")
    record = yaml.safe_load(path.read_text("utf-8"))
    dropped = [drop.model_dump(mode="json") for drop in lost(looks)]
    for item in record["evaluations"]:
        item.update(dropped=dropped, **extra)
    path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")


def test_looked_draft(choosing: Choosing) -> None:
    """
    行を足すたびに幅が広がって, 1 度目に届いた線に届かなくなり, 何に合わせて広げたか
    と, 消せない限界が画面に出ることと, 線を下げれば言い切れることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    before = choosing.measured(second, line=0.72)
    assert before["draft"]["verdict"] == "good"
    assert (before["report"]["width"], before["fixed"]) == (WIDTH_NOTE, [])
    widths = [before["report"]["rows"][0]["width"]]
    for count in (1, 2):
        start = LATER * count
        grow(choosing, second, range(start, start + 40))
        seen = choosing.measured(second, line=0.72)
        assert seen["draft"]["verdict"] is None
        assert seen["undecided"]["next"] == WIDE_LINE
        note = LOOKED_WIDTH.format(count)
        assert seen["report"]["width"] == note
        # 根拠の文にも, 広げた幅と, 広げた理由が入る
        assert note in seen["draft"]["evidence"][0]["text"]
        assert seen["fixed"] == [looked(count)]
        widths.append(seen["report"]["rows"][0]["width"])
        assert widths[-1] in seen["draft"]["evidence"][0]["text"]
        # 値は同じなので, 線を下げれば言い切れる. 線だけを替えても限界は残る
        easy = choosing.measured(second, line=0.6, reuse=True)
        assert easy["draft"]["verdict"] == "good"
        assert easy["fixed"] == [looked(count)]
    assert widths == ["0.723〜0.863", "0.705〜0.878", "0.687〜0.893"]


def test_kept_limits(choosing: Choosing) -> None:
    """
    限界の文は, 送らなくても確定した答えに入り, 回数の違う文は外れ, 答えを直しても, 次
    の問いで同じ評価を使っても残ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    grow(choosing, second)
    third = choosing.ready(choosing.go(second, None, "問い 3"))
    (theme,) = choosing.themes()
    first, now = [item["conclusions"] for item in theme["questions"][:2]]
    assert not any(is_looked(limit) for limit in first[0]["limits"])
    assert now[0]["limits"][0] == looked(1, WIDER)
    assert now[0]["basis"]["evaluation"]["dropped"] == []

    # 次の問いで行を足していなくても, 同じ評価を使うので引き継ぐ
    seen = choosing.measured(third, line=0.72)
    assert seen["fixed"] == [looked(1)]
    assert seen["report"]["width"] == LOOKED_WIDTH.format(1)
    grow(choosing, third, range(2000, 2040))
    seen = choosing.measured(third, line=0.72)
    assert seen["fixed"] == [looked(2)]
    # 前の回数の文を送っても, 今の回数の文に替わる
    choosing.go(
        third,
        None,
        next_question=None,
        conclusion={
            **CONCLUSION,
            "evidence": sent_evidence(choosing.measured(third)),
            "limits": [looked(1), "件数が少ない。"],
        },
    )
    kept = choosing.themes()[0]["questions"][2]["conclusions"][0]["limits"]
    assert kept == [looked(2, WIDER), "件数が少ない。"]

    # 問いの画面から答えを直しても残る
    (theme,) = choosing.themes()
    question = theme["questions"][2]
    path = f"/themes/{theme['id']}/questions/{question['id']}/conclusions"
    body = {
        "revision": theme["revision"],
        "answer": "まだ言い切れない。",
        "verdict": "unclear",
        "evidence": sent_evidence(choosing.measured(third)),
        "limits": ["件数が少ない。"],
    }
    choosing.call("POST", path, body, 201)
    (theme,) = choosing.themes()
    conclusions = theme["questions"][2]["conclusions"]
    assert len(conclusions) == 2
    assert conclusions[1]["limits"] == [looked(2, WIDER), "件数が少ない。"]


def test_looked_choice(choosing: Choosing) -> None:
    """
    「どれにするか」の答えと, 前のモデルより良くなったかも, 広げた幅で決めることを確か
    める関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    choosing.meter.hits["b-2"] = hits_of(65)
    before = choosing.measured(second, kind="choose")
    assert (before["undecided"], before["improved"]) == (None, True)
    grow(choosing, second)
    seen = choosing.measured(second, kind="choose")
    assert seen["undecided"] is not None and not seen["improved"]
    assert seen["fixed"] == [looked(1, WIDER)]
    # 前のモデルのほうが良いときも同じ
    choosing.meter.hits["b-2"] = hits_of(55)
    seen = choosing.measured(second, kind="choose")
    assert seen["undecided"] is not None and not seen["worsened"]
    # はっきり違えば, 足した後でも選べる
    choosing.meter.hits["b-2"] = hits_of(80)
    seen = choosing.measured(second, kind="choose")
    assert (seen["undecided"], seen["improved"]) == (None, True)


def test_looked_lineup(lining: Lining) -> None:
    """
    モデルを並べて選ぶときは, モデルの数と足した回数の両方で幅を広げることを確かめる関
    数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    problem = lining.start()
    lining.build(problem, hits_of(50), hits_of(50, 30), hits_of(80))
    before = lining.measured(problem, line=0.68)
    assert before["lineup"]["width"] == WIDTH.format(3)
    assert before["draft"]["verdict"] == "good"
    grow(lining, problem)
    seen = lining.measured(problem, line=0.68)
    assert seen["lineup"]["width"] == BOTH_WIDTH.format(3, 1)
    assert seen["report"]["width"] == BOTH_WIDTH.format(3, 1)
    assert seen["undecided"]["next"] == WIDE_LINE
    widths = [
        [row["width"] for row in found["lineup"]["rows"]]
        for found in (before, seen)
    ]
    assert widths[0][0] == "0.694〜0.887" and widths[1][0] == "0.677〜0.901"
    assert seen["fixed"][-1] == looked(1)
    assert PICKED.format(3) in "".join(seen["draft"]["limits"])
    # 広げた幅でも届く線なら, 使ってよいと言える
    seen = lining.measured(problem, line=0.6, reuse=True)
    assert seen["draft"]["verdict"] == "good"


def test_looked_unmeasured(choosing: Choosing) -> None:
    """
    行を足した後に測れなくても, 足して測り直したことは限界に残り, 広げた幅の話は出な
    いことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    grow(choosing, second)
    choosing.meter.broken["b-2"] = "読めないファイル"
    seen = choosing.measured(second)
    assert seen["measurement"] is None
    assert seen["fixed"] == [looked(1, LOOKED)]


@pytest.mark.parametrize("gone", [False, True])
def test_retaken_rows(starting: Starting, gone: bool) -> None:
    """
    まだテーマに無い評価の行に足した後で, 学習し直して行を取り直しても, 足した回数は 0
    に戻らず, 確定した評価と次の問いにも残ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    gone: bool
        取り分けた行の表が, 学習し直す前に消えたか

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    grown = grow_waiting(starting, store.read_first(PROBLEM))
    assert looks_of(grown) == 1 and grown.dropped == []
    assert starting.first(0.5)["fixed"] == [looked(1)]
    if gone:
        Path(grown.data.source).unlink()
        assert store.read_first(PROBLEM) is None
    starting.retrain(1)
    seen = starting.first(0.5)
    rows = store.read_first(PROBLEM)
    assert rows is not None and rows.added == []
    assert (len(rows.dropped), looks_of(rows)) == (1, 1)
    assert seen["fixed"] == [looked(1), left_note(COUNT, LEFT_LIMIT)]
    assert seen["report"]["width"] == LOOKED_WIDTH.format(1)
    assert seen["report"]["detail"] == left_note(COUNT)
    # もう一度取り直しても, 取り直した行に足しても, 二重に数えない
    starting.retrain(2)
    starting.first(0.5)
    again = grow_waiting(starting, store.read_first(PROBLEM))
    assert (len(again.dropped), looks_of(again)) == (1, 2)
    seen = starting.first(0.5)
    assert seen["fixed"] == [looked(2)]

    done = starting.settle("good", seen, line=0.5)
    (theme,) = starting.themes()
    (evaluation,) = theme["evaluations"]
    assert [len(evaluation[key]) for key in ("dropped", "added")] == [1, 1]
    conclusion = theme["questions"][0]["conclusions"][0]
    assert conclusion["limits"][0] == looked(2)
    assert len(conclusion["basis"]["evaluation"]["dropped"]) == 1
    # 次の問いは, 同じ評価の行を見て決めた答えの続きなので, 回数も引き継ぐ
    problem = str(done["next"]["problem"])
    starting.infer(problem, "good")
    assert starting.measured(problem, line=0.5)["fixed"] == [looked(2)]


def test_looks_after_return(starting: Starting) -> None:
    """
    答えを確定した評価の行を取り直してから足し, 学習し直して元の評価の行に戻っても, 見
    た回数は減らないことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    grow(starting, PROBLEM)
    starting.retrain(1)
    left = left_note(COUNT, LEFT_LIMIT)
    assert starting.measured(PROBLEM, line=0.5)["fixed"] == [looked(1), left]
    store = ThemeStore(starting.directory)
    theme_id = starting.themes()[0]["id"]
    rows = store.read_again(theme_id, PROBLEM)
    assert rows is not None and (rows.added, looks_of(rows)) == ([], 1)
    again = grow_waiting(starting, rows)
    assert looks_of(again) == 2
    assert starting.measured(PROBLEM, line=0.5)["fixed"] == [looked(2)]
    # さらに取り直しても, 前に取り直した行で足した分も引き継ぐ
    starting.retrain(2)
    assert starting.measured(PROBLEM, line=0.5)["fixed"] == [looked(2), left]
    rows = store.read_again(theme_id, PROBLEM)
    assert rows is not None and (rows.added, looks_of(rows)) == ([], 2)
    # 元の評価の行を学習に使っていないモデルに戻る. 取り直した行の表が消えても数える
    Path(rows.data.source).unlink()
    starting.retrain(0)
    seen = starting.measured(PROBLEM, line=0.5)
    assert seen["report"]["detail"] is None
    assert seen["fixed"] == [looked(2)]
    assert seen["report"]["width"] == LOOKED_WIDTH.format(2)
    starting.settle("good", seen, goes=False, line=0.5)
    used = starting.themes()[0]["evaluations"][1]
    assert [len(used[key]) for key in ("dropped", "added")] == [1, 1]


def test_confirm_after_return(starting: Starting) -> None:
    """
    取り直した行に足した後で, 元の評価の行に戻り, 問いの画面から答えを確定しても, 足し
    た回数が評価と限界に残ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    starting.retrain(1)
    starting.measured(PROBLEM, line=0.5)
    (theme,) = starting.themes()
    store = ThemeStore(starting.directory)
    grow_waiting(starting, store.read_again(theme["id"], PROBLEM))
    starting.retrain(0)
    seen = starting.measured(PROBLEM, line=0.5)
    question = theme["questions"][0]
    path = f"/themes/{theme['id']}/questions/{question['id']}/conclusions"
    body = {
        "revision": theme["revision"],
        "answer": "使える。",
        "verdict": "good",
        "evidence": sent_evidence(seen),
        "limits": ["件数が少ない。"],
    }
    starting.call("POST", path, body, 201)
    (evaluation,) = starting.themes()[0]["evaluations"]
    assert (evaluation["added"], len(evaluation["dropped"])) == ([], 1)
    after = starting.themes()[0]["questions"][0]["conclusions"][-1]
    assert after["limits"][0] == looked(1)


def choose_evaluation(user: Any, place: int, evaluation: str) -> str:
    """
    問いの評価を, 行を足す前のものに選び直す関数

    Parameters
    ----------
    user: Any
        利用者
    place: int
        テーマの問いの中での順番 (0 から)
    evaluation: str
        足す前の評価の識別子

    Returns
    ----------
    path: str
        問いの API の場所
    """
    (theme,) = user.themes()
    question = theme["questions"][place]
    assert question["evaluation"] != evaluation
    keys = ("text", "kind", "line", "margin", "compare", "premises")
    body = {
        **{key: question[key] for key in keys},
        "problem": question["problem"]["id"],
        "evaluation": evaluation,
        "revision": theme["revision"],
    }
    path = f"/themes/{theme['id']}/questions/{question['id']}"
    user.call("PUT", path, body)
    kept = user.themes()[0]["questions"][place]
    assert kept["evaluation"] == evaluation

    return path


def test_older_evaluation_again(choosing: Choosing) -> None:
    """
    行を足した問いの評価を, 足す前のものに選び直しても, 線は元に戻らず, 限界の文も残
    り, 続きから数えることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    plain = choosing.measured(second, line=0.72)
    assert (plain["draft"]["verdict"], plain["fixed"]) == ("good", [])
    first = choosing.question(second)["evaluation"]
    marks = choosing.themes()[0]["questions"][0]["marks"]

    def choose_first() -> str:
        return choose_evaluation(choosing, 1, first)

    grow(choosing, second)
    choose_first()
    seen = choosing.measured(second, line=0.72)
    assert seen["draft"]["verdict"] is None
    assert seen["undecided"]["next"] == WIDE_LINE
    assert seen["report"]["width"] == LOOKED_WIDTH.format(1)
    assert seen["fixed"] == [looked(1)]
    # 足す前の評価に, 別の行を足しても続きから数える
    grown = grow(choosing, second, range(2000, 2040))
    assert [len(grown[key]) for key in ("dropped", "added")] == [1, 1]
    assert choosing.measured(second)["fixed"] == [looked(2, WIDER)]

    # 問いの画面から確定しても残る. 同じ評価で確定した前の問いに, 見直しの印は付かない
    path = choose_first()
    seen = choosing.measured(second, line=0.72)
    assert seen["fixed"] == [looked(2)]
    (theme,) = choosing.themes()
    body = {
        "revision": theme["revision"],
        "answer": "まだ言い切れない。",
        "verdict": "unclear",
        "evidence": sent_evidence(seen),
        "limits": ["件数が少ない。"],
    }
    choosing.call("POST", f"{path}/conclusions", body, 201)
    (theme,) = choosing.themes()
    before, now = theme["questions"][:2]
    assert before["marks"] == marks
    (conclusion,) = now["conclusions"]
    assert conclusion["limits"] == [looked(2, WIDER), "件数が少ない。"]
    kept = conclusion["basis"]["evaluation"]["dropped"]
    # 自分で選び直したので, 足した行が入っていないことは知らせず, 回数だけが残る
    assert [item["missing"] for item in kept] == [None, None]


def test_answer_with_older_evaluation(choosing: Choosing) -> None:
    """
    足す前の評価に選び直した問いを, 答えの画面から確定しても, 足した回数が評価と限界に
    残ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    first = choosing.question(second)["evaluation"]
    grow(choosing, second)
    choose_evaluation(choosing, 1, first)
    choosing.go(second, None, next_question=None)
    (conclusion,) = choosing.question(second)["conclusions"]
    assert conclusion["limits"][0] == looked(1, WIDER)
    evaluation = choosing.themes()[0]["evaluations"][0]
    assert evaluation["id"] == first and len(evaluation["dropped"]) == 1


def test_older_evaluation_retaken(starting: Starting) -> None:
    """
    足す前の評価に選び直した後で, 学習し直して行を取り直しても, 足した回数が取り直した
    行と確定した評価に残ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    first = starting.themes()[0]["questions"][0]["evaluation"]
    grow(starting, PROBLEM)
    choose_evaluation(starting, 0, first)
    starting.retrain(1)
    seen = starting.measured(PROBLEM, line=0.5)
    assert seen["fixed"] == [looked(1)]
    theme_id = starting.themes()[0]["id"]
    rows = ThemeStore(starting.directory).read_again(theme_id, PROBLEM)
    assert rows is not None and (rows.added, looks_of(rows)) == ([], 1)
    starting.settle("good", seen, goes=False, line=0.5)
    used = starting.themes()[0]["evaluations"][0]
    assert used["id"] == first and len(used["dropped"]) == 1
    assert starting.measured(PROBLEM, line=0.5)["fixed"] == [looked(1)]


def looks_on(user: Any, evaluation: str) -> int:
    """
    テーマの評価に残っている, 行を足した回数を読む関数

    Parameters
    ----------
    user: Any
        利用者
    evaluation: str
        評価の識別子

    Returns
    ----------
    looks: int
        今の行に入っている記録と, 外れた記録の数
    """
    (theme,) = user.themes()
    (used,) = [
        item for item in theme["evaluations"] if item["id"] == evaluation
    ]

    return len(used["dropped"]) + len(used["added"])


def test_grown_evaluation_deleted(choosing: Choosing) -> None:
    """
    足す前の評価に選び直してから, 足した評価を消しても, 足した回数が残ることを確かめる
    関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    first = choosing.question(second)["evaluation"]
    grown = grow(choosing, second)
    choose_evaluation(choosing, 1, first)
    (theme,) = choosing.themes()
    path = f"/themes/{theme['id']}/evaluations/{grown['id']}"
    choosing.call("DELETE", f"{path}?revision={theme['revision']}")
    assert looks_on(choosing, first) == 1
    assert choosing.measured(second, line=0.72)["fixed"] == [looked(1)]
    # 続けて足しても, 続きから数える
    grow(choosing, second, range(2000, 2040))
    assert choosing.measured(second)["fixed"] == [looked(2, WIDER)]


def test_older_evaluation_replaced(starting: Starting) -> None:
    """
    足す前の評価に選び直してから, その評価のデータを替えても, 足した回数が残ることを確
    かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    first = starting.themes()[0]["questions"][0]["evaluation"]
    grow(starting, PROBLEM)
    choose_evaluation(starting, 0, first)
    evaluation = starting.themes()[0]["evaluations"][0]
    put_data(starting, evaluation, starting.source)
    kept = starting.themes()[0]["evaluations"][0]
    assert (kept["id"], kept["set_aside"]) == (first, None)
    assert [item["missing"] for item in kept["dropped"]] == [None]
    assert starting.draft(PROBLEM)["fixed"] == [looked(1, LOOKED)]


@pytest.mark.parametrize("replaced", [True, False])
def test_emptied_grown_evaluation(starting: Starting, replaced: bool) -> None:
    """
    足した評価のデータを替えるか, 学習し直して行を取り直して, 足した記録が全て外れた後
    で, 足す前の評価を選び直しても, 足した回数が残ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    replaced: bool
        データを替えるか. False なら, 行を取り直して答えを確定し直す

    Returns
    ----------
    None
    """
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    first = starting.themes()[0]["questions"][0]["evaluation"]
    grown = grow(starting, PROBLEM)
    if replaced:
        put_data(starting, grown, starting.source)
    else:
        starting.retrain(1)
        seen = starting.measured(PROBLEM, line=0.5)
        starting.settle("good", seen, goes=False, line=0.5)
    kept = starting.themes()[0]["evaluations"][1]
    assert (kept["added"], len(kept["dropped"])) == ([], 1)
    choose_evaluation(starting, 0, first)
    assert looks_on(starting, first) == 1


@pytest.mark.parametrize("settled", [True, False])
def test_grown_evaluation_again(starting: Starting, settled: bool) -> None:
    """
    足す前の評価の行を取り直して別の行を足した後で, 前に足した評価を選んでも, どちらの
    回数も残ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    settled: bool
        選ぶ前に, 取り直した行で答えを確定し直すか

    Returns
    ----------
    None
    """
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    first = starting.themes()[0]["questions"][0]["evaluation"]
    grown = grow(starting, PROBLEM)["id"]
    choose_evaluation(starting, 0, first)
    starting.retrain(1)
    starting.measured(PROBLEM, line=0.5)
    theme_id = starting.themes()[0]["id"]
    store = ThemeStore(starting.directory)
    grow_waiting(starting, store.read_again(theme_id, PROBLEM))
    seen = starting.measured(PROBLEM, line=0.5)
    assert seen["fixed"] == [looked(2)]
    if settled:
        starting.settle("good", seen, goes=False, line=0.5)
        assert looks_on(starting, first) == 2
    choose_evaluation(starting, 0, grown)
    assert looks_on(starting, grown) == 2
    # 自分で選び直したので, 行が入っていないことは限界で知らせない
    assert starting.measured(PROBLEM, line=0.5)["fixed"] == [looked(2)]
    # 元に戻しても, 同じ記録を 2 度数えない
    choose_evaluation(starting, 0, first)
    assert looks_on(starting, first) == 2
    assert starting.measured(PROBLEM, line=0.5)["fixed"] == [looked(2)]


@pytest.mark.parametrize("turned", [False, True])
def test_older_evaluation_held(starting: Starting, turned: bool) -> None:
    """
    足す前の評価の行を先に取り直してあるときに, その評価を選び直しても, 後から足した回
    数が残ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    turned: bool
        取り直した行に足してから, 元の取り分け方のモデルに戻すか

    Returns
    ----------
    None
    """
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    first = starting.themes()[0]["questions"][0]["evaluation"]
    starting.retrain(1)
    starting.measured(PROBLEM, line=0.5)
    theme_id = starting.themes()[0]["id"]
    store = ThemeStore(starting.directory)
    rows = store.read_again(theme_id, PROBLEM)
    assert rows is not None and rows.evaluation == first
    if turned:
        grow_waiting(starting, rows)
        starting.retrain(0)
        starting.measured(PROBLEM, line=0.5)
        back = store.again_held(theme_id, PROBLEM)
        assert back is not None and len(back.back or []) == 1
    grow(starting, PROBLEM, range(2000, 2040))
    choose_evaluation(starting, 0, first)
    seen = starting.measured(PROBLEM, line=0.5)
    assert seen["fixed"][0] == looked(1 + turned)
    starting.settle("good", seen, goes=False, line=0.5)
    assert looks_on(starting, first) == 1 + turned


def test_other_way_of_older_evaluation(choosing: Choosing) -> None:
    """
    人の目で比べる評価に行を足し, 足す前のものに選び直してから, 数字で比べる方法に戻し
    ても, 足した回数が残ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    first = choosing.question(second)["evaluation"]
    store = ThemeStore(choosing.directory)

    def change(way: Way) -> str:
        (theme,) = choosing.themes()
        place = theme["questions"][1]["id"]
        choose_way(store, theme["id"], theme["revision"], place, way)
        return str(choosing.question(second)["evaluation"])

    eye = change("eye")
    grow(choosing, second)
    choose_evaluation(choosing, 1, eye)
    assert looks_on(choosing, eye) == 1
    assert change("numbers") == first
    assert looks_on(choosing, first) == 1


def test_question_made_again(choosing: Choosing) -> None:
    """
    問いを消して, 同じ問題と足す前の評価で作り直しても, 足した回数が残ることを確かめる
    関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    question = choosing.question(second)
    grow(choosing, second)
    (theme,) = choosing.themes()
    path = f"/themes/{theme['id']}/questions"
    place = f"{path}/{question['id']}?revision={theme['revision']}"
    choosing.call("DELETE", place)
    keys = ("text", "kind", "line", "margin", "compare", "premises")
    body = {
        **{key: question[key] for key in keys},
        "problem": second,
        "evaluation": question["evaluation"],
    }
    choosing.call("POST", path, body, 201)
    assert looks_on(choosing, question["evaluation"]) == 1


def grown_for(evaluation: Evaluation, mark: str, problem: str) -> Evaluation:
    """
    決まった問題のために, 評価に行を足す関数

    Parameters
    ----------
    evaluation: Evaluation
        足す前の評価
    mark: str
        足した後の行の中身の値にする文字
    problem: str
        答えを言い切れなかった問題の識別子

    Returns
    ----------
    grown: Evaluation
        足した後の評価
    """
    model = {
        "problem": problem,
        "result": "r-1",
        "bundle": "b-1",
        "data_digest": "b" * 64,
    }
    grown = grown_by(evaluation, mark, problem=problem, models=[model])

    return grown


def test_carried_records() -> None:
    """
    評価を選び直すと, それまで測っていた評価の全ての記録と, その問いのために足した所ま
    での記録だけを引き継ぎ, 取り分けの違う評価の記録は数えないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    problems = [f"{number:012x}" for number in range(1, 5)]

    first = split_evaluation()
    once = grown_for(first, "2", problems[0])
    twice = grown_for(once, "3", problems[1])
    other = grown_for(split_evaluation("e9", "9"), "8", problems[2])
    theme = theme_of(first, once, twice, other, uses=(0, 1, 0, 2))

    def carried(
        used: Evaluation, left: Optional[Evaluation], place: int
    ) -> list[tuple[str, Optional[int]]]:
        found = carried_records(theme, used, left, problems[place], None)

        return [(drop.added.digest[0], drop.missing) for drop in found]

    # ほかの問いのために足した分も, その行で測っていたので引き継ぐ
    assert carried(first, once, 1) == [("2", None), ("3", None)]
    assert carried(first, once, 3) == [("2", None)]
    assert carried(first, twice, 3) == [("2", None), ("3", None)]
    # 別に取り分けた評価との間では引き継がない. 間に別の評価を挟んで戻っても, 自分の問
    # いのために足した所までは残る
    assert carried(other, twice, 1) == []
    assert carried(first, other, 0) == [("2", None)]
    assert carried(first, other, 1) == [("2", None), ("3", None)]
    assert carried(first, other, 2) == carried(first, None, 3) == []
    # 今の評価に入っている記録は, 二重に数えない
    assert carried(twice, first, 0) == []
    assert carried(once, twice, 0) == [("3", None)]
    # 前に外れた行の数は, そのまま残す
    kept = dropped_records(None, once)
    used = first.model_copy(update={"dropped": kept})
    assert carried(used, twice, 0) == [("2", 20), ("3", None)]


def test_carried_held() -> None:
    """
    問題の記録は, その問題のデータから取り分けた評価には全て, ほかの評価には, その評価の
    結果を見て足したものだけを書くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    other = "f" * 12
    first, apart = split_evaluation(), split_evaluation("e9", "9")
    assert apart.set_aside is not None
    made = apart.set_aside.model_copy(update={"problem": other})
    mine = apart.model_copy(update={"set_aside": made})
    once = grown_for(first, "2", other)
    # 自分の行に 1 回, first の行に 1 回足した問題. ほかの問題のための記録も残っている
    grown = grown_for(mine, "8", other)
    grown.dropped = [
        *dropped_records(None, once),
        *dropped_records(
            None, grown_for(split_evaluation("e5", "5"), "6", PROBLEM)
        ),
    ]
    rows = evaluation_rows("a" * 12, grown, other)

    def carried(
        used: Evaluation,
        left: Optional[Evaluation],
        held: Optional[FirstRows],
        *others: Evaluation,
    ) -> list[str]:
        theme = theme_of(used, *others)
        found = carried_records(theme, used, left, other, held)

        return sorted(drop.added.digest[0] for drop in found)

    # それまで測っていた評価にあっても, 評価の外の記録にあっても同じ
    for left, held in ((None, rows), (grown, None)):
        assert carried(mine, left, held) == ["2", "8"]
        assert carried(first, left, held) == ["2"]
        assert carried(apart, left, held) == ["8"]
        assert carried(split_evaluation("e7", "7"), left, held) == []
    # 間の評価が残っていれば, その結果を見て足した記録も, 元が同じ評価のもの
    between = grown_for(first, "2", PROBLEM)
    twice = grown_for(between, "3", other)
    held = looks_record("a" * 12, twice, other, Path("/data/none"))
    assert carried(first, None, held, between) == ["3"]
    assert carried(first, None, held) == []
    # 間の評価が残っていなくても, 続けて足した記録があれば分かる
    (told,) = dropped_records(None, held)
    assert held is not None
    held = held.model_copy(
        update={"dropped": [*dropped_records(None, once), told]}
    )
    assert carried(first, None, held) == ["2", "3"]
    assert carried(apart, None, held) == []
    # 元が同じ評価で測っていれば, その評価の全ての記録を引き継ぐ
    between.dropped = dropped_records(None, grown_for(apart, "8", PROBLEM))
    assert carried(first, between, None, between) == ["2", "8"]


def test_loses_looks() -> None:
    """
    元が同じ評価が残るのに, そのどれにも無い記録があるときだけ, 評価を消すと回数が分か
    らなくなるとすることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first, apart = split_evaluation(), split_evaluation("e9", "9")
    once = grown_for(first, "2", PROBLEM)
    records = dropped_records(None, once)
    emptied = once.model_copy(
        update={"set_aside": None, "added": [], "dropped": records}
    )
    eye = eye_evaluation(first)
    told = eye.model_copy(update={"dropped": records})

    def loses(
        gone: Evaluation,
        *others: Evaluation,
        names: Optional[tuple[str, ...]] = None,
    ) -> bool:
        return loses_looks(theme_of(gone, *others), gone, names)

    # データを替えて外れた記録も, 足す前の評価の結果を見たもの
    for gone in (once, emptied):
        assert loses(gone, first) and loses(gone, first, names=(PROBLEM,))
        assert not loses(gone, first, names=())
        assert not loses(gone) and not loses(gone, apart)
        # 残る評価の 1 つにあれば分かる
        assert loses(gone, first, eye) and not loses(gone, first, told)
    assert not loses(first, once)
    # 間の評価を消した後に, 元の評価に 1 回目の記録だけがあっても, 2 回目は分からない
    twice = grown_for(once, "3", PROBLEM)
    twice = twice.model_copy(
        update={
            "set_aside": None,
            "added": [],
            "dropped": dropped_records(None, twice),
        }
    )
    assert loses(twice, first.model_copy(update={"dropped": records}))
    assert not loses(
        twice, first.model_copy(update={"dropped": twice.dropped})
    )
    assert not loses(twice, apart)
    # 元が同じ評価には, その評価にしか無い記録を全て残す
    spare = dropped_records(None, grown_for(apart, "8", PROBLEM))
    assert loses(told.model_copy(update={"dropped": spare}), first)


def test_carry_looks(tmp_path: Path) -> None:
    """
    回数を書くのは, 問題を測っていた問いの評価を替えたときだけで, 評価と一緒に問題を外し
    ても書くことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    first = split_evaluation()
    grown = grown_for(first, "2", "9" * 12)
    store = ThemeStore(tmp_path / "themes")

    def carried(problem: Optional[str], before: Optional[str]) -> int:
        theme = theme_of(first, grown, uses=(0, 0))
        question = theme.questions[1].model_copy(update={"problem": problem})
        left = {"evaluation": grown.id, "problem": before}
        store.carry_looks(theme, question, question.model_copy(update=left))
        return looks_of(theme.evaluations[0])

    problem = "2" * 12
    assert carried(problem, problem) == carried(None, problem) == 1
    # まだ問題の無かった問いは, 足した評価の結果を見ていない
    assert carried(problem, None) == carried(None, None) == 0


def test_origin_marks() -> None:
    """
    行を取り直した後も, データを替えた後も, 比べる方法を替えた後も, 元が同じ評価を見分
    けて, 外れた記録の話だけでは同じとしないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    grown = grown_by(first, "2")
    # 足した記録が全て外れた評価
    emptied = grown.model_copy(
        update={
            "set_aside": None,
            "added": [],
            "dropped": dropped_records(None, grown),
        }
    )

    def paired(one: Evaluation, two: Evaluation) -> bool:
        return not origin_marks(one).isdisjoint(origin_marks(two))

    retaken = split_evaluation(first.id, "7")
    moved = first.model_copy(update={"set_aside": None})
    for item in (first, retaken, moved, eye_evaluation(first), emptied):
        assert paired(item, grown)
        assert paired(item, emptied) == (item is emptied)
    # 外れた記録は, 足す前の評価の結果を見て足したもの
    (drop,) = emptied.dropped
    for item in (first, retaken, moved, eye_evaluation(first), grown):
        assert is_look_at(drop.added, origin_marks(item))
    for item in (split_evaluation("e9", "9"), eye_evaluation(retaken)):
        assert not is_look_at(drop.added, origin_marks(item))
        assert not paired(item, grown)
        assert not paired(item, moved)


def test_lost_first_rows(starting: Starting) -> None:
    """
    足した後に学習し直して, 行を取り分けられず, 測らずに答えを確定しても, 足した回数が
    評価と限界に残ることを確かめる関数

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

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        raise HTTPException(400, "この形のデータは取り分けられません。")

    starting.split = split
    starting.retrain(1)
    seen = starting.first(0.5)
    assert seen["measurement"] is None
    limits = [looked(1, LOOKED), left_note(COUNT, LEFT_LIMIT)]
    assert seen["fixed"] == limits
    starting.settle("unclear", seen, goes=False)
    (theme,) = starting.themes()
    (evaluation,) = theme["evaluations"]
    assert (evaluation["added"], len(evaluation["dropped"])) == ([], 1)
    (conclusion,) = theme["questions"][0]["conclusions"]
    assert conclusion["limits"][:2] == limits


@pytest.fixture
def opening(tmp_path: Path) -> Iterator[Opening]:
    """
    一時ディレクトリを保存場所にした, 問題の無い問いから始める人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    opening: Opening
        利用者
    """
    opening = Opening(tmp_path / "studio" / "themes")
    with opening.client:
        yield opening


def test_lost_rows_in_theme(opening: Opening) -> None:
    """
    テーマにあって評価の決まっていない問いでも, 行の表が消えて取り分け直せないときに,
    足した回数が評価と限界に残ることを確かめる関数

    Parameters
    ----------
    opening: Opening
        利用者

    Returns
    ----------
    None
    """
    _, problem = opening.grow()
    opening.tried(problem)
    (path,) = opening.directory.glob(f"*/{held_name(FIRST_FILE, problem)}")
    record = json.loads(path.read_text("utf-8"))
    record["dropped"] = [drop.model_dump(mode="json") for drop in lost(1)]
    path.write_text(json.dumps(record), "utf-8")
    Path(record["data"]["source"]).unlink()

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        raise HTTPException(400, "この形のデータは取り分けられません。")

    opening.split = split
    seen = opening.tried(problem)
    assert seen["measurement"] is None
    assert seen["fixed"] == [looked(1, LOOKED)]
    theme = opening.decided(problem, next_question=None)["theme"]
    assert len(theme["evaluations"][-1]["dropped"]) == 1
    (conclusion,) = theme["questions"][-1]["conclusions"]
    assert conclusion["limits"][0] == looked(1, LOOKED)


def test_lookless_question(themes: Themes) -> None:
    """
    問題の付いていない問いの答えにも, 使う評価で足して測り直した回数が残ることを確か
    める関数

    Parameters
    ----------
    themes: Themes
        利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どうなっているか")
    themes.confirm(theme, 0, limits=["件数が少ない。"])
    edit_evaluations(themes, 2)
    found = themes.confirm(theme, 0, limits=[looked(1), "件数が少ない。"])
    before, after = [
        item["limits"] for item in found["questions"][0]["conclusions"]
    ]
    assert before == ["件数が少ない。"]
    assert after == [looked(2, LOOKED), "件数が少ない。"]


@pytest.mark.parametrize("name", ["accuracy", "precision"])
def test_looked_rivals(answers: Reviewing, name: str) -> None:
    """
    簡単なやり方より良いかも, 足した回数に合わせて広げた幅で決めることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    name: str
        測る項目. precision では, いつも当たりを返すやり方と比べる

    Returns
    ----------
    None
    """
    answers.meter.hits.update({"simple": hits_of(75), "b-2": hits_of(80)})
    if name == "precision":
        answers.meter.actual = ACTUAL
        answers.meter.hits["simple"] = [1 - one for one in ACTUAL]
        answers.meter.hits[NEW_BUNDLE] = hits_of(60)
    problem = answers.start({"name": name, "better": "higher"})
    verdicts = []
    for looks in (0, 1):
        edit_evaluations(answers, looks)
        seen = answers.measured(problem)
        verdicts.append(seen["draft"]["verdict"])
    assert verdicts == ["unclear", None]
    assert seen["undecided"]["next"].startswith(WIDE_DIFFERENCE)


@pytest.mark.parametrize(
    ("current", "verdict", "words"),
    [
        # 3 回足したときの幅で見ると, はっきりしなくなる数
        (37, "unclear", SIMPLE_BEATS_CURRENT),
        (48, "unclear", SIMPLE_NEAR_CURRENT),
        (55, "good", SIMPLE_UNSURE),
    ],
)
def test_looked_current(
    answers: Reviewing, current: int, verdict: str, words: str
) -> None:
    """
    替えた簡単なやり方が今のやり方より良いかは, 行を足した後も広げない幅で見て, そのこ
    とを限界に残すことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    current: int
        今のやり方が当てた行の数
    verdict: str
        先に選んでおくはずの答え
    words: str
        答えの理由か限界に入るはずの文

    Returns
    ----------
    None
    """
    answers.meter.actual = ACTUAL
    answers.meter.hits["simple"] = [1 - one for one in ACTUAL]
    answers.meter.hits["current"] = hits_of(current)
    answers.meter.hits[NEW_BUNDLE] = hits_of(HELD)
    problem = answers.start({"name": "precision", "better": "higher"})
    for looks in (0, 3):
        edit_evaluations(answers, looks)
        seen = answers.measured(problem)
        draft = seen["draft"]
        assert draft["verdict"] == verdict
        assert words in " ".join([draft["answer"], *draft["limits"]])
        noted = [looked(looks, WIDER + PLAIN_CURRENT)] if looks else []
        assert seen["fixed"] == noted


def test_looked_guards(answers: Reviewing) -> None:
    """
    しきい値を守れないので比べる相手から外す簡単なやり方も, 広げた幅で決めることを確かめ
    る関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    answers.meter.hits.update({"simple": hits_of(50), "b-2": hits_of(90)})
    problem = answers.start()
    guards = [{"name": "pass_rate", "better": "higher", "line": 0.62}]
    notes, guarded = [], []
    for looks in (0, 2):
        edit_evaluations(answers, looks, guards=guards)
        seen = answers.measured(problem, line=0.6)
        assert seen["draft"]["verdict"] == "good"
        notes.append(seen["report"]["rows"][-1]["note"])
        guarded.append(seen["report"]["guards"])
    assert notes == [NO_RIVAL, None]
    # 新しいモデルのしきい値の文にも, 広げた幅を出す
    words = "しきい値（要件を満たした割合 0.62 以上）を守れています。"
    assert guarded == [
        [f"{words}新しいモデルの値は 0.900（{width}）です。"]
        for width in ("0.836〜0.945", "0.807〜0.965")
    ]
    # 守れているかを広げた幅で言い切れなければ, まだ分からない
    guards[0]["line"] = 0.83
    verdicts = []
    for looks in (0, 1):
        edit_evaluations(answers, looks, guards=guards)
        seen = answers.measured(problem, line=0.6)
        verdicts.append(seen["draft"]["verdict"])
    assert verdicts == ["good", None]


def test_look_numbers(answers: Reviewing) -> None:
    """
    足した回数だけが変わっても, 前に見ていた結果では答えを確定できず, 足していなければ
    番号が変わらないことを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    first = answers.measured(problem, line=0.6)
    assert (
        answers.measured(problem, line=0.6)["measurement"]
        == (first["measurement"])
    )
    edit_evaluations(answers, 1)
    after = answers.measured(problem, line=0.6)
    assert after["measurement"] != first["measurement"]
    answers.decide(problem, "good", first, 409, line=0.6)
    answers.decide(problem, "good", after, line=0.6)
    (conclusion,) = answers.question(problem)["conclusions"]
    assert conclusion["limits"][0] == looked(1)


def test_unlooked_evaluations() -> None:
    """
    行で測らない評価では回数を数えず, 同じ行を人の目で見る評価には引き継ぐことを確かめ
    る関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    plain = split_evaluation()
    assert counted_looks(None) == counted_looks(plain) == 0
    used = plain.model_copy(update={"dropped": lost(2)})
    assert counted_looks(used) == 2
    eyed = eye_evaluation(used)
    assert (eyed.method, counted_looks(eyed)) == ("human", 2)
    for method in ("moving", "environment"):
        moved = used.model_copy(update={"method": method})
        assert counted_looks(moved) == 0
        assert looked_limits(moved, True) == []


def test_looked_words() -> None:
    """
    限界の文を, 回数や数え方が違っても見分け, 今の回数の文だけを残すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    used = split_evaluation().model_copy(update={"dropped": lost(3)})
    (limit,) = looked_limits(used, True)
    assert limit == looked(3, WIDER) and limit.startswith(looked(3, LOOKED))
    assert looked_limits(used, False, PLAIN_LINE) == [looked(3, LOOKED)]
    assert looked_limits(used, True, PLAIN_LINE) == [looked(3)]
    others = [looked(1), looked(12, LOOKED), worded(looked(3), ITEMS)]
    others.append(looked(2, WIDER + PLAIN_CURRENT))
    assert others[2] != looked(3)
    assert all(is_looked(item) for item in [limit, looked(3), *others])
    for other in ("件数が少ない。", limit[:-1], f"{limit}追記"):
        assert not is_looked(other)
    kept = with_looked([others[1], "件数が少ない。"], used, True)
    assert kept == [limit, "件数が少ない。"]
    # 回数や数え方が違う文に, 簡単なやり方についての文が続いていれば, 初めのものを移す
    for stale, plain in (
        (others, PLAIN_LINE),
        (others[::-1], PLAIN_CURRENT),
        (others[1:3], PLAIN_LINE),
    ):
        kept = with_looked([*stale, "件数が少ない。"], used, True)
        assert kept == [looked(3, WIDER + plain), "件数が少ない。"]
    # 違う文の終わりが同じでも, 移さない
    ended = f"件数が少ない。{PLAIN_LINE}"
    assert with_looked([ended], used, True) == [limit, ended]
    # もう入っていれば, 並びを変えない. 簡単なやり方についての文が付いていても同じ
    fitting = [
        looked(3, WIDER + plain) for plain in ("", PLAIN_LINE, PLAIN_CURRENT)
    ]
    for sent in fitting:
        settled = with_looked(["件数が少ない。", sent], used, True)
        assert settled == ["件数が少ない。", sent]
        # 評価の行で測っていない答えには, どの形も合わない
        assert with_looked([sent], used, False) == [looked(3, LOOKED)]
    # 簡単なやり方についての文が 2 つあれば, 初めのものだけを残す
    assert with_looked(fitting, used, True) == fitting[1:2]
    assert with_looked(fitting[::-1], used, True) == fitting[-1:]
    assert with_looked([limit, "件数が少ない。"], None, True) == [
        "件数が少ない。"
    ]


def test_plain_limits(choosing: Choosing) -> None:
    """
    広げない幅で見た所があることは, 簡単なやり方を線か今のやり方と比べた「使ってよい
    か」の答えの限界にだけ入り, 線を外して答え直すと外れることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    grow(choosing, second)

    def fixed(**extra: Any) -> list[str]:
        return list(choosing.measured(second, **extra)["fixed"])

    assert fixed(line=0.72) == [looked(1)]
    for asked in ({}, {"kind": "choose"}, {"kind": "describe"}):
        assert fixed(**asked) == [looked(1, WIDER)]
    simple = choosing.meter.hits["simple"]
    choosing.meter.hits["current"] = hits_of(50)
    assert fixed(line=0.72) == [looked(1)]
    assert fixed() == [looked(1, WIDER + PLAIN_CURRENT)]
    assert fixed(kind="choose") == [looked(1, WIDER)]
    # 簡単なやり方を測れなければ, 比べていない
    choosing.meter.hits["simple"] = [None] * len(simple)
    assert fixed(line=0.72) == fixed() == [looked(1, WIDER)]


class Eyeing(Siding):
    """見比べて数えた結果を, 1 件ごとの数まで読める人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        self.meter.found = self.found

    def found(self, number: str) -> dict[str, Any]:
        """
        測った結果を, 1 件ごとの数も入れて返す関数

        Parameters
        ----------
        number: str
            測った結果の番号

        Returns
        ----------
        found: dict[str, Any]
            残してある結果
        """
        return dict(self.meter.kept[number])


@pytest.fixture
def eyeing(tmp_path: Path) -> Iterator[Eyeing]:
    """
    一時ディレクトリを保存場所にした, 見比べて答える人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    eyeing: Eyeing
        利用者
    """
    eyeing = Eyeing(tmp_path / "studio" / "themes")
    with eyeing.client:
        yield eyeing


@pytest.mark.parametrize(
    ("new", "old", "looks", "decided"),
    [(17, 7, 0, True), (17, 7, 1, False), (22, 5, 1, True)],
)
def test_looked_sides(
    eyeing: Eyeing, new: int, old: int, looks: int, decided: bool
) -> None:
    """
    人の目で見比べた答えも, 行を足した回数に合わせて広げた幅で決めることを確かめる関数

    Parameters
    ----------
    eyeing: Eyeing
        利用者
    new: int
        新しいモデルを選んだ組の数
    old: int
        前のモデルを選んだ組の数
    looks: int
        行を足した回数
    decided: bool
        新しいモデルが良いと言い切れるか

    Returns
    ----------
    None
    """
    problem = eyeing.begin()
    edit_evaluations(eyeing, looks)
    eyeing.open(problem)
    eyeing.compare(new, old)
    seen = eyeing.seen(problem)
    assert (seen["undecided"] is None) == decided
    assert seen["improved"] == decided
    note = LOOKED_WIDTH.format(looks)
    assert seen["sides"]["gap"].endswith(note) == (looks > 0)
    limits = [ONE_PERSON, *([looked(looks, WIDER)] if looks else [])]
    assert seen["fixed"] == limits
    if decided:
        eyeing.settle(problem, seen, limits=[])
        assert latest(eyeing, problem)["limits"] == limits
