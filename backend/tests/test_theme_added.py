"""後から集めた行を評価に足して, 測り直すことのテスト"""

import asyncio
import json
import shutil
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pytest
from ml_quest.conclusion import NOT_CHECKED
from pydantic import ValidationError
from test_answers import OWN_FIELDS, PROBLEM, brief
from test_measures import ACCURACY, HELD, Measuring
from test_theme_choices import (
    Choice,
    Choosing,
    Sorting,
    links,
    offered,
)
from test_theme_columns import ADDED
from test_theme_first import Starting
from test_theme_folders import write_images
from test_theme_held import Refilling
from test_theme_open import asked
from test_theme_rows import read_rows, read_table, write_rows
from test_theme_separate import Separating
from test_themes import marks

from ml_studio.theme_added import (
    LEFT_ADDED,
    LOST_COLUMNS,
    UNCHECKED_MODEL,
    UNCHECKED_REST,
    WRONG_BASE,
    WRONG_COUNT,
    Base,
    Ungrown,
    check_added,
    grow_evaluation,
    grow_first,
    grown_separated,
    growth_base,
    is_checked_model,
)
from ml_studio.theme_api import next_view
from ml_studio.theme_first import RENEWED_ROWS, Firsts, Looked
from ml_studio.theme_held import (
    ADDED_NAME,
    LEFT_IN,
    UNSURE_HELD,
    held_evaluations,
)
from ml_studio.theme_kept import evaluation_changes
from ml_studio.theme_looks import LOOKED, LOOKED_STRICTER, PLAIN_LINE
from ml_studio.theme_measures import Standing
from ml_studio.theme_records import (
    FORMAT_VERSION,
    Added,
    CheckedModel,
    Dropped,
    Evaluation,
    EvaluationData,
    FirstRows,
    Metric,
    Question,
    Separated,
    SetAside,
    Span,
    Theme,
    Undecided,
    evaluation_content,
    extra_rows,
    included_digests,
    is_replaced,
    is_same_evaluation,
    kept_choice,
    lineage_digests,
    previous_question,
    shared_evaluation,
)
from ml_studio.theme_reports import UNCHECKED_PREVIOUS, UNUSED_ROWS
from ml_studio.theme_results import Choices, takes_own_rows
from ml_studio.theme_rows import data_digest, own_model
from ml_studio.theme_store import (
    CHANGED_ROWS,
    FIRST_FILE,
    THEME_FILE,
    ThemeError,
    ThemeStore,
    is_asked_same,
)
from ml_studio.theme_ways import (
    eye_evaluation,
    line_before,
    retakes_rows,
    sharing_questions,
)

# 後から集めた行の番号の始まり (初めのデータの番号とは重ならない) と, 足す数
LATER, COUNT = 1000, 40

# 評価の行で測り, 簡単なやり方を線や今のやり方とは比べていない答えの, 限界の文
WIDER = LOOKED + LOOKED_STRICTER


def later_value(name: str, number: int) -> str:
    """
    後から集めた行の, 1 つの列の値を決める関数

    Parameters
    ----------
    name: str
        列の名前
    number: int
        行の番号

    Returns
    ----------
    value: str
        会員番号は行の番号, 正解は 0 か 1, ほかの列は行ごとに違う小数
    """
    known = {"member_id": str(number), "churned": str(number % 2)}
    value = known.get(name, f"{number * 0.137 + 1:.3f}")

    return value


def write_later(
    base: EvaluationData, place: Path, numbers: range
) -> tuple[EvaluationData, EvaluationData]:
    """
    後から集めたデータと, それを今の評価の行の後ろに足したデータを書く関数

    Parameters
    ----------
    base: EvaluationData
        行を足す, 今の評価の行
    place: Path
        書くフォルダ (まだ無いもの)
    numbers: range
        足す行の番号

    Returns
    ----------
    written: tuple[EvaluationData, EvaluationData]
        後から集めたデータと, 足した後の評価の行
    """
    source = Path(base.source)
    place.mkdir(parents=True)
    paths = place / f"later{source.suffix}", place / f"grown{source.suffix}"
    if source.is_dir():
        write_images(paths[0], numbers)
        shutil.copytree(source, paths[1])
        write_images(paths[1], numbers)
    else:
        header, *rows = read_table(str(source))
        later = [
            [later_value(name, number) for name in header]
            for number in numbers
        ]
        write_rows(paths[0], [header, *later])
        write_rows(paths[1], [header, *rows, *later])
    written = (
        base.model_copy(update={"source": str(paths[0])}),
        base.model_copy(update={"source": str(paths[1])}),
    )

    return written


def digest_of(data: EvaluationData) -> str:
    """
    データの中身を見分ける値を求める関数

    Parameters
    ----------
    data: EvaluationData
        あるデータ

    Returns
    ----------
    digest: str
        data_digest の値
    """
    digest = data_digest(data.source, data.options)
    assert digest is not None

    return digest


def later_record(
    evaluation: str,
    made: SetAside,
    used: EvaluationData,
    base: Base,
    place: Path,
    problem: str,
    models: list[CheckedModel],
    numbers: range,
    **extra: Any,
) -> Added:
    """
    今の評価の行に後から集めた行を足して書き, その記録を作る関数

    Parameters
    ----------
    evaluation: str
        元の評価の識別子
    made: SetAside
        元の評価の行を取り分けた記録
    used: EvaluationData
        今の評価の行
    base: Base
        行を足す表かフォルダ
    place: Path
        書くフォルダ
    problem: str
        答えを言い切れなかった問題の識別子
    models: list[CheckedModel]
        足す行を学習に使っていないと確かめたモデル
    numbers: range
        足す行の番号
    **extra: Any
        上書きする項目

    Returns
    ----------
    added: Added
        行を足した記録
    """
    source, data = write_later(base.data, place, numbers)
    assert digest_of(base.data) == base.digest
    fields = {
        "evaluation": evaluation,
        "evaluation_data": used,
        "evaluation_digest": made.evaluation_digest,
        "base_digest": base.digest,
        "problem": problem,
        "source": source,
        "source_digest": digest_of(source),
        "data": data,
        "digest": digest_of(data),
        "before_rows": base.rows,
        "lost": base.lost,
        "lost_added_rows": base.lost_added_rows,
        "given_rows": len(numbers) + 3,
        "added_rows": len(numbers),
        "left_out": {"rest": 3},
        "key_columns": ["member_id"],
        "models": models,
        "undecided": Undecided(
            measurement="m-1",
            metric=Metric(name="accuracy", better="higher"),
            value=Span(value=0.8, low=0.71, high=0.87),
            gap=Span(value=0.02, low=-0.03, high=0.07),
        ),
        "added_at": "2026-12-20T10:00:00+09:00",
        **extra,
    }

    return Added.model_validate(fields)


def attached_of(user: Measuring, problem: str) -> tuple[Theme, Question]:
    """
    問題の付いた問いを, 記録のまま読む関数

    Parameters
    ----------
    user: Measuring
        利用者
    problem: str
        問題の識別子

    Returns
    ----------
    found: tuple[Theme, Question]
        テーマと問い
    """
    attached = ThemeStore(user.directory).attached(problem)
    assert attached is not None and attached[0].theme is not None

    return attached[0].theme, attached[1]


def record_for(
    user: Measuring, problem: str, numbers: range, **extra: Any
) -> tuple[Theme, Question, Evaluation, Added]:
    """
    答えを言い切れなかった問いの評価に足す行を書き, その記録を作る関数

    Parameters
    ----------
    user: Measuring
        利用者
    problem: str
        答えを言い切れなかった問題の識別子
    numbers: range
        足す行の番号
    **extra: Any
        上書きする記録の項目

    Returns
    ----------
    found: tuple[Theme, Question, Evaluation, Added]
        テーマ, 問い, 元の評価, 行を足した記録
    """
    theme, question = attached_of(user, problem)
    evaluation = theme.evaluation(question.evaluation)
    assert evaluation is not None and evaluation.data is not None
    made = evaluation.set_aside
    assert made is not None
    # 行を取り分けたモデル, 引き継いだモデル, 今のモデル
    first = own_model(theme, made.problem)
    assert first is not None
    seen = {made.problem: (first.result, made.rest_digest)}
    others = [(problem, str(user.results[-1].get("id", "result-1")))]
    if question.inherited is not None:
        kept = question.inherited
        others.append((kept.problem, kept.result))
    for name, result in others:
        data = user.problems[name]["data"]
        digest = data_digest(data["source"], data["options"])
        seen.setdefault(name, (result, digest or ""))
    models = [
        CheckedModel(
            problem=name,
            result=result,
            bundle=user.bundles.get(result, "b-1"),
            data_digest=digest,
        )
        for name, (result, digest) in seen.items()
    ]
    added = later_record(
        evaluation.id,
        made,
        evaluation.data,
        growth_base(question, evaluation.data, made),
        ThemeStore(user.directory).added_place(theme.id),
        problem,
        models,
        numbers,
        **extra,
    )

    return theme, question, evaluation, added


def add_later(
    user: Measuring, problem: str, rows: Optional[FirstRows], added: Added
) -> None:
    """
    行を足した記録を, 測った行のある所に残す関数

    Parameters
    ----------
    user: Measuring
        利用者
    problem: str
        答えを言い切れなかった問題の識別子
    rows: Optional[FirstRows]
        測った行が, 先に取り分けた行か取り直した行なら, その記録. テーマの評価なら None
    added: Added
        行を足した記録

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        Firsts.add と同じ場合
    """
    firsts: Any = Firsts.__new__(Firsts)
    firsts.store = ThemeStore(user.directory)
    choices = Choices((), None, "", False, None)
    looked = Looked(
        Standing(None, choices, None, False),
        firsts.store.attached(problem),
        rows,
    )
    # 測っている途中から呼ぶテストでは, もう動いているループがある
    with ThreadPoolExecutor(1) as pool:
        pool.submit(asyncio.run, firsts.add(looked, added)).result()


def dropped_record(added: Added, missing: Optional[int] = 0) -> Dropped:
    """
    行を足した記録を, 評価から外れたものにする関数

    Parameters
    ----------
    added: Added
        行を足した記録
    missing: Optional[int] = 0
        まだ入っていない行の数

    Returns
    ----------
    dropped: Dropped
        外れた記録
    """
    dropped = Dropped(added=added, missing=missing)

    return dropped


def left_note(count: int, words: str = LEFT_ADDED) -> str:
    """
    write_later の表に足した行が, 評価に入っていないことの文を作る関数

    Parameters
    ----------
    count: int
        入っていない行の数
    words: str = LEFT_ADDED
        LEFT_ADDED か LEFT_LIMIT

    Returns
    ----------
    note: str
        画面の文
    """
    note = words.format(count, "later.csv")

    return note


def looked(count: int, words: str = WIDER + PLAIN_LINE) -> str:
    """
    結果を見てから行を足して測り直した回数の, 限界の文を作る関数

    Parameters
    ----------
    count: int
        足した回数
    words: str = WIDER + PLAIN_LINE
        線を決めて, 簡単なやり方が線に届くかも見た答えのもの. 評価の行で測らずに答えた
        ときは LOOKED, 線の無い答えでは WIDER か, それに PLAIN_CURRENT を足したもの

    Returns
    ----------
    limit: str
        限界の文
    """
    limit = words.format(count)

    return limit


def grow(
    user: Measuring,
    problem: str,
    numbers: range = range(LATER, LATER + COUNT),
    **extra: Any,
) -> dict[str, Any]:
    """
    後から集めた行を, 答えを言い切れなかった問いの評価に足す関数

    Parameters
    ----------
    user: Measuring
        利用者
    problem: str
        答えを言い切れなかった問題の識別子
    numbers: range = range(LATER, LATER + COUNT)
        足す行の番号
    **extra: Any
        上書きする記録の項目

    Returns
    ----------
    evaluation: dict[str, Any]
        足した後の評価
    """
    *_, added = record_for(user, problem, numbers, **extra)
    add_later(user, problem, None, added)
    evaluation = user.themes()[0]["evaluations"][-1]
    assert evaluation["added"][-1]["digest"] == added.digest

    return dict(evaluation)


def later_of(evaluation: dict[str, Any], user: Choosing) -> set[Any]:
    """
    評価に後から足した全ての行を集める関数

    Parameters
    ----------
    evaluation: dict[str, Any]
        行を足した評価
    user: Choosing
        利用者

    Returns
    ----------
    rows: set[Any]
        行
    """
    found = [
        user.rows_in(item["source"]["source"]) for item in evaluation["added"]
    ]

    return set().union(*found)


@pytest.fixture(params=["table", "folder"])
def adding(
    tmp_path: Path, request: pytest.FixtureRequest
) -> Iterator[Choosing]:
    """
    表の課題と画像のフォルダの課題で, 評価に行を足す人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    request: pytest.FixtureRequest
        課題のデータの種類

    Yields
    ----------
    adding: Choosing
        利用者
    """
    made = Choosing if request.param == "table" else Sorting
    adding = made(tmp_path / "studio" / "themes")
    with adding.client:
        yield adding


@pytest.fixture
def choosing(tmp_path: Path) -> Iterator[Choosing]:
    """
    一時ディレクトリを保存場所にした, 測るものを選ぶ人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    choosing: Choosing
        利用者
    """
    choosing = Choosing(tmp_path / "studio" / "themes")
    with choosing.client:
        yield choosing


@pytest.fixture
def refilling(tmp_path: Path) -> Iterator[Refilling]:
    """
    一時ディレクトリを保存場所にした, 問題のデータを入れ直す人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    refilling: Refilling
        利用者
    """
    refilling = Refilling(tmp_path / "studio" / "themes")
    with refilling.client:
        yield refilling


def test_grown_question(adding: Choosing) -> None:
    """
    行を足すと, 今の問いだけが新しい評価に替わり, 前の問いのモデルと今のモデルを足した
    後の同じ行で比べられ, 前に確定した答えの数と評価は変わらず, 次の問いには足した後の
    評価が引き継がれて, 足した行も学習に入らないことを確かめる関数

    Parameters
    ----------
    adding: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = adding.walk(None)
    before = adding.themes()[0]
    record = attached_of(adding, PROBLEM)[1]
    grown = grow(adding, second)
    (theme,) = adding.themes()
    held, later = adding.taken(0), later_of(grown, adding)
    assert (len(held), len(later)) == (100, COUNT)
    assert adding.taken(1) == held | later

    # 元の評価も, 確定した答えも, 見直しの印も変わらない
    assert theme["evaluations"][0] == before["evaluations"][0]
    pasts = [item["questions"][0]["conclusions"] for item in (theme, before)]
    assert pasts[0] == pasts[1] != []
    assert attached_of(adding, PROBLEM)[1] == record
    assert marks(theme) == [[], []]
    # 替わったのは評価だけで, 比べる相手は同じ
    assert theme["questions"][1]["evaluation"] == grown["id"]
    assert links(theme) == links(before) == [(None, None), (1, None)]
    assert grown["name"] == before["evaluations"][0]["name"]
    counts = [
        grown["set_aside"][key]
        for key in ("evaluation_rows", "added_rows", "rest_rows")
    ]
    assert counts == [100 + COUNT, COUNT, 300]

    # 前の問いのモデルと今のモデルを, 足した後の行で測る. 足した記録は段階に送らない
    assert adding.rival(second) == "b-1"
    assert adding.measured_on() == grown["data"]["source"]
    assert "added" not in adding.meter.asked[-1][1]["evaluation"]

    # 次の問いにも引き継がれ, 足した行も学習に入らない
    third = adding.ready(adding.go(second, None, "問い 3"))
    whole = adding.learned(PROBLEM)
    assert adding.question(third)["evaluation"] == grown["id"]
    assert adding.rival(third) == "b-2"
    assert adding.measured_on() == grown["data"]["source"]
    assert adding.learned(third) == whole - held
    assert not adding.learned(third) & later
    passed = adding.question(third)["passed"]
    names = ("evaluation_rows", "rest_rows", "dropped_rows", "left")
    assert [passed[key] for key in names] == [100, 300, None, None]
    # 答えの根拠には, 測ったときの評価が残る
    adding.go(third, None, next_question=None)
    (theme,) = adding.themes()
    used = [
        item["conclusions"][0]["basis"]["evaluation"]["id"]
        for item in theme["questions"]
    ]
    first = theme["evaluations"][0]["id"]
    assert used == [first, grown["id"], grown["id"]]
    assert marks(theme) == [[], [], []]


def test_grown_twice(adding: Choosing) -> None:
    """
    2 回足すと, 足した回数, 元の評価, 足す前の差が記録から読め, 1 回目の行も残ること
    を確かめる関数

    Parameters
    ----------
    adding: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = adding.walk(None)
    first = adding.question(second)["evaluation"]
    once = grow(adding, second)
    twice = grow(adding, second, range(2000, 2030))
    assert [item["evaluation"] for item in twice["added"]] == [
        first,
        once["id"],
    ]
    assert [item["problem"] for item in twice["added"]] == [second] * 2
    assert twice["added"][0] == once["added"][0]
    assert twice["added"][1]["undecided"] == {
        "measurement": "m-1",
        "metric": ACCURACY,
        "value": {"value": 0.8, "low": 0.71, "high": 0.87},
        "gap": {"value": 0.02, "low": -0.03, "high": 0.07},
    }
    made = twice["set_aside"]
    assert (made["evaluation_rows"], made["added_rows"]) == (170, 70)
    assert len(adding.taken(2)) == 170
    assert adding.rival(second) == "b-1"
    assert adding.measured_on() == twice["data"]["source"]
    third = adding.ready(adding.go(second, None, "問い 3"))
    assert adding.question(third)["evaluation"] == twice["id"]
    assert not adding.learned(third) & adding.taken(2)


def refill_all(
    user: Refilling,
    problem: str,
    evaluation: dict[str, Any],
    change: Callable[[list[str]], list[str]],
    header: Optional[list[str]] = None,
) -> None:
    """
    問題のデータを, 1 つ目の問題の全ての行と, 評価に足した行に入れ直す関数

    Parameters
    ----------
    user: Refilling
        利用者
    problem: str
        問題の識別子
    evaluation: dict[str, Any]
        行を足した評価
    change: Callable[[list[str]], list[str]]
        行から, 入れる行を作る処理
    header: Optional[list[str]] = None
        列の名前. None なら 1 つ目の問題のもの

    Returns
    ----------
    None
    """
    names, *rows = read_table(user.problems[PROBLEM]["data"]["source"])
    for item in evaluation["added"]:
        rows += read_rows(item["source"]["source"])
    path = Path(user.problems[problem]["data"]["source"])
    write_rows(path, [header or names, *(change(row) for row in rows)])


@pytest.mark.parametrize("wide", [False, True])
@pytest.mark.parametrize("choice", [None, "new"])
def test_refilled_later_rows(
    refilling: Refilling, choice: Choice, wide: bool
) -> None:
    """
    次の問いの問題に, 評価に足した行も入ったデータを入れ直すと, 足した行の数も知らせて,
    「除く」と全て除くことを, 同じ評価の問いでも別のものを測る問いでも確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    choice: Choice
        次の問いで測るもの
    wide: bool
        列を足して入れ直すか

    Returns
    ----------
    None
    """
    second = refilling.walk(None)
    grown = grow(refilling, second)
    third = refilling.ready(refilling.go(second, choice, "問い 3"))
    names = read_table(refilling.problems[PROBLEM]["data"]["source"])[0]
    if wide:
        header = [*names, "calls"]
        refill_all(refilling, third, grown, lambda row: [*row, "3"], header)
    else:
        refill_all(refilling, third, grown, lambda row: row)
    assert refilling.left_in(third) == [100, 100 + COUNT]
    found = refilling.held(third)
    # 元の評価と足した後の評価の, どちらにもある行は 1 度だけ数える
    assert (found["rows"], found["total"]) == (140, 140)
    assert (found["rest_rows"], found["unsure"]) == (300, None)
    taken = refilling.take(third)
    assert (taken["rows"], taken["rest_rows"]) == (140, 300)
    assert refilling.left_in(third) == [0, 0]
    assert len(refilling.learned(third)) == 300
    found = refilling.held(third)
    assert (found["rows"], found["unsure"]) == (0, None)
    if choice is None:
        # 除き直した後も, その次の問いでも, 取り分ける前のデータから除いた数を書く
        fourth = refilling.ready(refilling.go(third, choice, "問い 4"))
        for problem in (third, fourth):
            passed = refilling.question(problem)["passed"]
            counts = passed["evaluation_rows"], passed["rest_rows"]
            assert counts == (100, 300)


@pytest.mark.parametrize("excluded", [0, 2])
@pytest.mark.parametrize("choice", [None, "new"])
def test_changed_later_rows(
    tmp_path: Path, choice: Choice, excluded: int
) -> None:
    """
    入れ直したデータで値が変わっていても, 評価に足した人の行を番号の列で見分けて除くこ
    とを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    choice: Choice
        次の問いで測るもの
    excluded: int
        初めに取り分けたときに, どちらの側にも入れなかった行の数. あれば, 取り分ける前の
        表と比べる

    Returns
    ----------
    None
    """
    refilling = Refilling(tmp_path / "studio" / "themes")
    refilling.renumber(True)

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        found = await refilling.set_aside(bundle, body)
        place = Path(found["rest"]["path"])
        table = read_table(str(place))
        write_rows(place, table[: len(table) - excluded])
        rest = {**found["rest"], "rows": len(table) - 1 - excluded}

        return {**found, "rest": rest, "excluded": excluded}

    refilling.split = split
    with refilling.client:
        second = refilling.walk(None)
        grown = grow(refilling, second)
        third = refilling.ready(refilling.go(second, choice, "問い 3"))
        refill_all(
            refilling, third, grown, lambda row: [row[0], f"{row[1]}5", row[2]]
        )
        held = {row[0] for row in refilling.taken(1)}
        assert len(held) == 140
        assert {row[0] for row in refilling.learned(third)} > held
        found = refilling.held(third)
        # 別のものを測る問いでは, どちらの側にも入れなかった行も一緒に除く
        extra = excluded if choice == "new" else 0
        assert (found["rows"], found["unsure"]) == (140 + extra, None)
        refilling.take(third)
        left = {row[0] for row in refilling.learned(third)}
        assert not left & held
        assert len(left) == 300 - excluded
        if choice is None:
            # 足した行は, 初めに取り分けた行として数えない
            fourth = refilling.ready(refilling.go(third, choice, "問い 4"))
            passed = refilling.question(fourth)["passed"]
            assert passed["evaluation_rows"] == 100


@pytest.mark.parametrize("who", ["previous", "own"])
@pytest.mark.parametrize("mixed", [False, True])
def test_learned_after_grown(
    refilling: Refilling, who: str, mixed: bool
) -> None:
    """
    行を足した後に, 1 つ目の問いで別のデータを使って学習し直すと, 足した行が学習に入っ
    ていないかを確かめ直し, 言い切れなければ知らせることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    who: str
        学習し直したモデルを, 後の問いの前のモデルとして測るか, 1 つ目の問いで測るか
    mixed: bool
        足した人の行が, 値を変えて学習し直したデータに入っているか

    Returns
    ----------
    None
    """
    refilling.renumber(True)
    if who == "previous":
        problem = refilling.walk(None)
    else:
        problem = PROBLEM
        refilling.go(problem, None, next_question=None)
    grown = grow(refilling, problem)
    notes = UNCHECKED_PREVIOUS if who == "previous" else NOT_CHECKED
    found = refilling.measured(problem)
    assert notes not in json.dumps(found, ensure_ascii=False)
    if who == "own":
        # 後の問いがあれば, 1 つ目の問いで学習し直しても行を取り直さない
        refilling.ready(refilling.go(problem, None))

    if mixed:
        source = Path(refilling.problems[PROBLEM]["data"]["source"])
        later = read_rows(grown["added"][0]["source"]["source"])
        changed = [[row[0], f"{row[1]}5", row[2]] for row in later]
        write_rows(source, [*read_table(str(source)), *changed])
    refilling.solved = PROBLEM
    count = len(refilling.asked)
    refilling.results = [
        brief("good", id="again", created_at="2999-01-01T00:00:00Z")
    ]
    refilling.bundles["again"] = "b-5"
    refilling.turns["b-5"] = 0
    if who == "previous":
        # 1 つ目の問いの評価は元のままなので, 足した行のことは知らせない
        refilling.go(PROBLEM, None, answer="学習し直した", next_question=None)
        refilling.show(2)
    found = refilling.measured(problem)
    told = notes in json.dumps(found, ensure_ascii=False)
    assert told is mixed
    assert len(refilling.asked) == count
    assert refilling.measured_on() == grown["data"]["source"]


def test_choices_after_grown(choosing: Choosing) -> None:
    """
    次の問いで選べる評価には足した後のものだけを出し, 足す前の評価で測った問いからは,
    足した後の評価も選べて, どちらを選んでも元の問いのモデルと比べることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    once = grow(choosing, second)
    (theme,) = choosing.themes()
    assert offered(theme, 1) == [("new", None, 1)]
    # 足した後の評価を選んでも, 1 つ目の問いのモデルと比べる
    assert offered(theme, 0) == [("new", None, 1), (1, 1, 1)]
    third = choosing.ready(choosing.go(second, "new", "問い 3"))
    (theme,) = choosing.themes()
    assert offered(theme, 2) == [("new", None, 2), (1, 2, 2)]

    choosing.show(1)
    branch = choosing.ready(
        choosing.answer(
            conclusion=None,
            next_question={
                "text": "足した後の評価で",
                "kind": "usable",
                "evaluation_choice": once["id"],
            },
        )
    )
    assert choosing.question(branch)["evaluation"] == once["id"]
    assert not choosing.learned(branch) & choosing.taken(1)
    assert choosing.rival(branch) == "b-1"
    assert choosing.measured_on() == once["data"]["source"]
    # 別々に足した 2 つの評価は, どちらも選べる
    twice = grow(choosing, branch, range(2000, 2010))
    (theme,) = choosing.themes()
    assert [item["id"] for item in theme["evaluations"][1:]] == [
        once["id"],
        twice["id"],
    ]
    assert offered(theme, 0) == [("new", None, 1), (2, 1, 1)]
    assert offered(theme, 1) == [("new", None, 2), (2, 2, 2)]
    choosing.show(3)
    choosing.go(third, None, next_question=None)


def test_asked_after_grown(choosing: Choosing) -> None:
    """
    次の問いをもう一度送ったとき, 今ある問いの評価が, 送られたものに行を足したものなら
    同じ問いとし, 行を足す前のものなら別の問いにすることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    choosing.show(1)

    def again(choice: Optional[str], text: str) -> str:
        picked = {"evaluation_choice": choice} if choice else {}
        asked = {"text": text, "kind": "usable", **picked}
        done = choosing.answer(conclusion=None, next_question=asked)
        return str(done["next"]["problem"])

    third = again(None, "もう 1 つの問い")
    choosing.asked_problems.append(third)
    choosing.show(2)
    first = choosing.question(second)["evaluation"]
    grown = grow(choosing, second)["id"]
    choosing.show(1)
    # 評価に行を足した問い
    assert again(None, "問い 2") == second
    assert again(first, "問い 2") == second
    assert again(grown, "問い 2") == second
    # 元の評価のままの問い
    assert again(None, "もう 1 つの問い") == third
    assert again(first, "もう 1 つの問い") == third
    other = again(grown, "もう 1 つの問い")
    assert other not in (second, third)
    assert choosing.question(other)["evaluation"] == grown
    assert len(choosing.themes()[0]["questions"]) == 4


def test_new_measure_after_grown(choosing: Choosing) -> None:
    """
    別のものを測る問いの評価に行を足しても, 同じ文の問いをもう一度送ったときに, 今ある
    問いを返すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk("new")
    choosing.go(second, None, next_question=None)
    grow(choosing, second)
    choosing.show(1)
    done = choosing.answer(
        conclusion=None,
        next_question={
            "text": "問い 2",
            "kind": "usable",
            "evaluation_choice": "new",
        },
    )
    assert done["next"]["problem"] == second


@pytest.mark.parametrize("chosen", [False, True])
def test_waiting_question(choosing: Choosing, chosen: bool) -> None:
    """
    行を足す前に, 答えから次の問いを足してあれば, まだ問題の無いその問いも足した後の評
    価で測ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    chosen: bool
        次の問いで, 測るものを評価の識別子で選んであるか

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    done = choosing.go(second, None, "問い 3", with_problem=False)
    theme = done["theme"]
    asked = theme["questions"][-1]
    if chosen:

        def pick(record: dict[str, Any]) -> None:
            used = record["evaluations"][0]["id"]
            record["questions"][-1]["evaluation_choice"] = used

        choosing.edit_record(pick)
    choosing.show(2)
    grown = grow(choosing, second)
    (theme,) = choosing.themes()
    last = theme["questions"][-1]
    assert last["evaluation_choice"] == (grown["id"] if chosen else None)
    assert last["start"] == {"kind": "carried", "evaluation": grown["id"]}
    theme = choosing.make(theme, asked["id"], 201)
    third = choosing.ready(
        {"next": {"problem": theme["questions"][-1]["problem"]["id"]}}
    )
    assert choosing.question(third)["evaluation"] == grown["id"]
    assert not choosing.learned(third) & choosing.taken(1)


def test_rows_stay_after_grown(refilling: Refilling) -> None:
    """
    後の問いが行を足した評価で測っていれば, 前の問いで学習し直しても, 評価に使う行を取
    り直さないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk(None)
    grow(refilling, second)
    theme, question = attached_of(refilling, PROBLEM)
    last = theme.questions[1]
    assert takes_own_rows(theme, question)
    assert not takes_own_rows(theme, last)
    assert [item.id for item in sharing_questions(theme, question)] == [
        question.id,
        last.id,
    ]
    assert not retakes_rows(theme, question)
    # 問題のデータを渡した記録だけでも, 足す前の行を除いたと分かる
    dropped = last.model_copy(update={"passed": None, "premises": []})
    assert dropped.held_digests is not None
    other = theme.model_copy(update={"questions": [question, dropped]})
    assert not takes_own_rows(other, dropped)
    # 別のものを測る問いに, 足す前の行を除いて渡した後で, 行を足したとき
    alone = question.model_copy(update={"evaluation": theme.evaluations[1].id})
    measured = dropped.model_copy(update={"evaluation": None})
    other = theme.model_copy(update={"questions": [alone, measured]})
    assert sharing_questions(other, alone) == [alone]
    assert not retakes_rows(other, alone)
    blank = measured.model_copy(update={"held_digests": []})
    other = theme.model_copy(update={"questions": [alone, blank]})
    assert retakes_rows(other, alone)
    old = refilling.taken(0), refilling.taken(1)
    refilling.learn_anew(PROBLEM)
    assert (refilling.taken(0), refilling.taken(1)) == old


def test_edited_after_grown(choosing: Choosing) -> None:
    """
    行を足した評価の名前や項目を直しても足した記録は残り, データを替えると外れること
    と, 人が足した記録を送ると断ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    grown = grow(choosing, second)

    def put(status: int = 200, **extra: Any) -> dict[str, Any]:
        (theme,) = choosing.themes()
        used = theme["evaluations"][1]
        body = {key: used[key] for key in used if key not in OWN_FIELDS}
        path = f"/themes/{theme['id']}/evaluations/{used['id']}"
        sent = {**body, "revision": theme["revision"], **extra}
        return dict(choosing.call("PUT", path, sent, status))

    refused = put(422, added=grown["added"])
    assert "added" in refused["detail"]
    renamed = put(name="足した後の評価")["evaluations"][1]
    assert renamed == {**grown, "name": "足した後の評価"}
    # 名前が違っても, 前の問いと同じ評価として比べ続ける
    assert choosing.rival(second) == "b-1"
    moved = put(data={**grown["data"], "source": choosing.source})
    changed = moved["evaluations"][1]
    assert (changed["added"], changed["set_aside"]) == ([], None)
    # 前に足した行の話は, 替えたデータには当てはまらない. 回数だけを残す
    assert changed["dropped"] == [
        {"added": grown["added"][0], "missing": None}
    ]
    assert len(moved["evaluations"][0]["set_aside"]) == len(grown["set_aside"])


def test_refused_growth(choosing: Choosing) -> None:
    """
    行を足している間に, 問いの評価か問題か, 評価の中身が替わっていれば断り, テーマが元
    のままなことを確かめる関数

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
    path = choosing.directory / theme.id / THEME_FILE
    kept = path.read_bytes()

    def refuse(
        wrong: Evaluation,
        record: Added,
        why: str,
        asked: Question = question,
    ) -> None:
        with pytest.raises(ThemeError) as raised:
            store.add_rows(theme.id, asked, wrong, record, [])
        assert (raised.value.status, raised.value.detail) == (409, why)

    first = theme.questions[0]
    data = EvaluationData(source=choosing.source)
    moved = before.model_copy(update={"data": data})
    taken = before.model_copy(update={"set_aside": None})
    refuse(moved, added, CHANGED_ROWS)
    refuse(taken, added, CHANGED_ROWS)
    other = added.model_copy(update={"problem": first.problem})
    refuse(before, other, CHANGED_ROWS)
    wrong = added.model_copy(update={"evaluation_digest": "0" * 64})
    refuse(before, wrong, WRONG_BASE)
    # 足している間に, 問題のデータから評価に使う行を除き直した
    made = before.set_aside
    assert made is not None and before.data is not None
    separated = Separated(
        set_aside_digest=made.evaluation_digest,
        evaluation=before.data,
        evaluation_digest=made.evaluation_digest,
        rest=made.rest,
        rest_digest=made.rest_digest,
        rest_rows=made.rest_rows,
    )
    asked = question.model_copy(update={"separated": separated})
    refuse(before, added, CHANGED_ROWS, asked)
    # 足した後の表が, 記録する前に消えた
    gone = added.data.model_copy(update={"source": "/data/gone.csv"})
    lost = added.model_copy(update={"data": gone})
    refuse(before, lost, CHANGED_ROWS)
    assert path.read_bytes() == kept

    # 足している間に, ほかの画面で外れた記録が増えた
    more = before.model_copy(update={"dropped": [dropped_record(added)]})
    refuse(more, added, CHANGED_ROWS)

    # 元の違う評価の結果を見て足した記録は, 足した後の評価に書かない
    other = added.model_copy(
        update={
            "evaluation": "e" * 12,
            "evaluation_digest": "8" * 64,
            "digest": "9" * 64,
        }
    )
    apart = [dropped_record(other)]
    grown = store.add_rows(theme.id, question, before, added, apart).theme
    assert grown is not None and grown.evaluations[-1].dropped == []
    # 同じ足し方をもう一度送っても, 2 つ目の評価はできない
    refuse(before, added, CHANGED_ROWS)
    assert len(choosing.themes()[0]["evaluations"]) == 2
    with pytest.raises(ThemeError) as raised:
        missing = question.model_copy(update={"id": "0" * 12})
        store.add_rows(theme.id, missing, before, added, [])
    assert raised.value.status == 404


@pytest.mark.parametrize("version", [13, 14, 15])
def test_older_records(choosing: Choosing, version: int) -> None:
    """
    足した記録の無い版の記録がそのまま読めて, 次の問いへも進め, 行も足せることを確かめ
    る関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    version: int
        記録の版

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    (theme,) = choosing.themes()

    def older(record: dict[str, Any]) -> None:
        assert record["format_version"] == FORMAT_VERSION
        record["format_version"] = version
        past = [
            item["basis"]["evaluation"]
            for question in record["questions"]
            for item in question["conclusions"]
        ]
        for item in [*record["evaluations"], *past]:
            for name in ("added", "dropped"):
                del item[name]
            if item["set_aside"]:
                del item["set_aside"]["added_rows"]

    choosing.edit_record(older)
    (found,) = choosing.themes()
    assert found["broken"] is False
    names = ("evaluations", "questions")
    assert [found[name] for name in names] == [theme[name] for name in names]
    assert found["evaluations"][0]["added"] == []
    assert found["evaluations"][0]["set_aside"]["added_rows"] == 0
    grown = grow(choosing, second)
    third = choosing.ready(choosing.go(second, None, "問い 3"))
    assert choosing.question(third)["evaluation"] == grown["id"]
    assert choosing.rival(third) == "b-2"


@pytest.fixture
def starting(tmp_path: Path) -> Iterator[Starting]:
    """
    一時ディレクトリを保存場所にした, 1 つ目の答えを決める人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    starting: Starting
        利用者
    """
    starting = Starting(tmp_path / "studio" / "themes")
    with starting.client:
        yield starting


def waiting_record(
    user: Measuring,
    rows: FirstRows,
    numbers: range = range(LATER, LATER + COUNT),
) -> Added:
    """
    まだテーマに無い評価の行に足す行を書き, その記録を作る関数

    Parameters
    ----------
    user: Measuring
        利用者
    rows: FirstRows
        先に取り分けた行
    numbers: range = range(LATER, LATER + COUNT)
        足す行の番号

    Returns
    ----------
    added: Added
        行を足した記録
    """
    model = CheckedModel(
        problem=PROBLEM,
        result="result-1",
        bundle=rows.bundle,
        data_digest=rows.made.rest_digest,
    )
    made = rows.made
    counts = made.evaluation_digest, made.evaluation_rows
    added = later_record(
        rows.evaluation,
        made,
        rows.data,
        Base(rows.data, *counts, {}, 0),
        ThemeStore(user.directory).added_place(rows.theme),
        PROBLEM,
        [model],
        numbers,
    )

    return added


def grow_waiting(
    user: Measuring,
    rows: Optional[FirstRows],
    numbers: range = range(LATER, LATER + COUNT),
) -> FirstRows:
    """
    まだテーマに無い評価の行に, 後から集めた行を足す関数

    Parameters
    ----------
    user: Measuring
        利用者
    rows: Optional[FirstRows]
        先に取り分けた行
    numbers: range = range(LATER, LATER + COUNT)
        足す行の番号

    Returns
    ----------
    grown: FirstRows
        足した後の記録
    """
    assert rows is not None
    problem = rows.made.problem
    added = waiting_record(user, rows, numbers)
    add_later(user, problem, rows, added)
    # 読んだ後に替わった記録には足さない
    with pytest.raises(ThemeError) as raised:
        add_later(user, problem, rows, added)
    assert (raised.value.status, raised.value.detail) == (409, CHANGED_ROWS)
    store = ThemeStore(user.directory)
    held = [store.first_held(problem), store.again_held(rows.theme, problem)]
    held.append(store.first_held(problem, rows.theme))
    (grown,) = [item for item in held if item and item.added[-1:] == [added]]

    return grown


def measured_rows(user: Starting) -> tuple[int, str]:
    """
    最後に測った表の行の数と, その場所を返す関数

    Parameters
    ----------
    user: Starting
        利用者

    Returns
    ----------
    found: tuple[int, str]
        行の数と, 表の場所
    """
    source = user.meter.asked[-1][1]["evaluation"]["data"]["source"]

    return len(read_rows(source)), source


@pytest.mark.parametrize("turn", [0, 1])
def test_first_rows_grown(starting: Starting, turn: int) -> None:
    """
    まだテーマに無い評価の行にも足せて, 答えを確定すると足した記録ごと評価になること
    と, 学習し直しても同じ取り分け方なら足した行が残り, 別の取り分け方なら外れたことを
    知らせることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    turn: int
        学習し直したモデルが学習に使っていない行 (0 なら前のモデルと同じ)

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    before = store.read_first(PROBLEM)
    assert before is not None and before.added == []
    grown = grow_waiting(starting, before)
    assert (grown.theme, grown.evaluation) == (before.theme, before.evaluation)
    seen = starting.first(0.5)
    assert measured_rows(starting) == (100 + COUNT, grown.data.source)
    assert starting.themes() == [] and len(starting.asked) == 1
    assert seen["report"]["detail"] is None

    # 学習し直す
    starting.retrain(turn)
    seen = starting.first(0.5)
    rows = store.read_first(PROBLEM)
    assert rows is not None and rows.bundle == "r-2"
    assert len(starting.asked) == 2
    if turn:
        assert rows.added == [] and rows.made.added_rows == 0
        assert seen["report"]["detail"] == left_note(COUNT)
        assert measured_rows(starting)[0] == 100
    else:
        assert rows == grown.model_copy(update={"bundle": "r-2"})
        assert seen["report"]["detail"] is None
        assert measured_rows(starting) == (140, grown.data.source)

    done = starting.settle("good", seen, line=0.5)
    (theme,) = starting.themes()
    (evaluation,) = theme["evaluations"]
    assert evaluation["id"] == rows.evaluation
    assert evaluation["set_aside"]["added_rows"] == (0 if turn else COUNT)
    assert [item["digest"] for item in evaluation["added"]] == [
        item.digest for item in rows.added
    ]
    basis = theme["questions"][0]["conclusions"][0]["basis"]["evaluation"]
    assert basis["added"] == evaluation["added"]
    # 次の問いの学習データに, 足した行は入らない
    problem = str(done["next"]["problem"])
    rest = {row[0] for row in starting.data_of(problem)}
    held = {row[0] for row in starting.held()}
    assert len(rest) == 300 and not rest & held
    assert len(held) == (100 if turn else 140)


@pytest.mark.parametrize("turn", [0, 1])
def test_settled_rows_grown(starting: Starting, turn: int) -> None:
    """
    答えを確定した評価に行を足してから学習し直すと, 同じ取り分け方なら足した行のままで
    測り, 別の取り分け方なら, 取り直した行に足した行が入っていないことを知らせることを
    確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    turn: int
        学習し直したモデルが学習に使っていない行 (0 なら前のモデルと同じ)

    Returns
    ----------
    None
    """
    starting.settle("good", starting.first(0.5), goes=False, line=0.5)
    grown = grow(starting, PROBLEM)
    assert starting.measured(PROBLEM, line=0.5)["report"]["detail"] is None
    assert measured_rows(starting) == (140, grown["data"]["source"])
    starting.retrain(turn)
    seen = starting.measured(PROBLEM, line=0.5)
    if turn == 0:
        assert seen["report"]["detail"] is None
        assert measured_rows(starting) == (140, grown["data"]["source"])
        starting.settle("good", seen, goes=False, line=0.5)
        assert starting.themes()[0]["evaluations"][1] == grown
        return
    left = left_note(COUNT)
    assert seen["report"]["detail"] == RENEWED_ROWS + left
    assert measured_rows(starting)[0] == 100

    # 取り直した行にも足せる. 使っていない表を片付けても, 足した表は残る
    store = ThemeStore(starting.directory)
    theme_id = starting.themes()[0]["id"]
    rows = store.read_again(theme_id, PROBLEM)
    again = grow_waiting(starting, rows)
    store.clear_rows(theme_id)
    assert Path(again.data.source).exists()
    seen = starting.measured(PROBLEM, line=0.5)
    assert seen["report"]["detail"] == RENEWED_ROWS
    assert measured_rows(starting) == (140, again.data.source)
    # もう一度学習し直しても, 同じ取り分け方なら残る
    starting.retrain(turn)
    seen = starting.measured(PROBLEM, line=0.5)
    assert seen["report"]["detail"] == RENEWED_ROWS
    assert measured_rows(starting) == (140, again.data.source)
    starting.settle("good", seen, goes=False, line=0.5)
    evaluation = starting.themes()[0]["evaluations"][1]
    assert evaluation["id"] == grown["id"]
    assert evaluation["data"]["source"] == again.data.source
    # 前の行に足した記録は, 取り直した行のものに替わる
    digests = [item["digest"] for item in evaluation["added"]]
    assert digests == [item.digest for item in again.added]
    assert digests != [item["digest"] for item in grown["added"]]


def test_older_first_rows(starting: Starting) -> None:
    """
    足した記録の無い版の, 先に取り分けた行の記録がそのまま読めることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.first(0.5)
    (path,) = starting.directory.glob(f"*/{FIRST_FILE}")
    store = ThemeStore(starting.directory)
    before = store.read_first(PROBLEM)
    record = json.loads(path.read_text("utf-8"))
    del record["added"], record["made"]["added_rows"]
    del record["dropped"], record["back"]
    path.write_text(json.dumps(record), "utf-8")
    assert before is not None and store.read_first(PROBLEM) == before


def split_evaluation(identifier: str = "e1", mark: str = "1") -> Evaluation:
    """
    行を取り分けた, 測り方の決まった評価を作る関数

    Parameters
    ----------
    identifier: str = "e1"
        評価の識別子
    mark: str = "1"
        評価に使う行の中身の値にする文字

    Returns
    ----------
    evaluation: Evaluation
        100 行を取り分け, 300 行を残した評価
    """
    data = {"source": f"/data/{mark}.csv", "loader": "csv", "options": None}
    evaluation = Evaluation.model_validate(
        {
            "id": identifier,
            "name": "来月の会員",
            "metric": ACCURACY,
            "method": "fixed",
            "data": data,
            "set_aside": {
                "problem": PROBLEM,
                "original": {**data, "source": "/data/churn.csv"},
                "original_digest": "a" * 64,
                "evaluation_digest": mark * 64,
                "rest": {**data, "source": "/data/rest.csv"},
                "rest_digest": "b" * 64,
                "evaluation_rows": 100,
                "rest_rows": 300,
                "excluded_rows": 0,
            },
        }
    )

    return evaluation


def added_to(first: Evaluation, mark: str, /, **extra: Any) -> Added:
    """
    評価に 20 行を足した記録を作る関数

    Parameters
    ----------
    first: Evaluation
        元の評価
    mark: str
        足した後の行の中身の値にする文字
    **extra: Any
        上書きする項目

    Returns
    ----------
    added: Added
        行を足した記録
    """
    made = first.set_aside
    assert made is not None
    data = EvaluationData(source=f"/data/{mark}.csv", loader="csv")
    model = {"problem": PROBLEM, "result": "r-1", "bundle": "b-1"}
    fields = {
        "evaluation": first.id,
        "evaluation_data": first.data,
        "evaluation_digest": made.evaluation_digest,
        "base_digest": made.evaluation_digest,
        "problem": PROBLEM,
        "source": EvaluationData(source=f"/data/later-{mark}.csv"),
        "source_digest": "c" * 64,
        "data": data,
        "digest": mark * 64,
        "before_rows": made.evaluation_rows,
        "given_rows": 22,
        "added_rows": 20,
        "left_out": {"rest": 2},
        "key_columns": ["member_id"],
        "models": [{**model, "data_digest": made.rest_digest}],
        "undecided": {"measurement": "m-1", "metric": ACCURACY},
        "added_at": "2026-12-20T10:00:00+09:00",
        **extra,
    }

    return Added.model_validate(fields)


def grown_by(evaluation: Evaluation, mark: str, **extra: Any) -> Evaluation:
    """
    評価に 20 行を足した, 新しい評価を作る関数

    Parameters
    ----------
    evaluation: Evaluation
        元の評価
    mark: str
        足した後の行の中身の値にする文字. 識別子にも使う
    **extra: Any
        上書きする記録の項目

    Returns
    ----------
    grown: Evaluation
        足した後の評価
    """
    added = added_to(evaluation, mark, **extra)

    return grow_evaluation(evaluation, f"e{mark}", added, [])


def eyed(evaluation: Evaluation) -> Evaluation:
    """
    比べる方法だけを人の目に替えた, 別の評価を作る関数

    Parameters
    ----------
    evaluation: Evaluation
        数字で測る評価

    Returns
    ----------
    human: Evaluation
        行を取り分けた記録も, 足した記録も同じ, 人の目で見る評価
    """
    human = Evaluation.model_validate(
        {
            **evaluation.model_dump(),
            **eye_evaluation(evaluation).model_dump(exclude={"id"}),
            "id": f"{evaluation.id}-eye",
        }
    )

    return human


def theme_of(*evaluations: Evaluation, uses: tuple[int, ...] = ()) -> Theme:
    """
    前の問いを前提にした問いを並べた, テーマを作る関数

    Parameters
    ----------
    *evaluations: Evaluation
        テーマの評価
    uses: tuple[int, ...] = ()
        問いの順の, 測る評価の番号. 無ければ, 評価ごとに 1 つずつ問いを作る

    Returns
    ----------
    theme: Theme
        問いの順に q1, q2 と名前を付けたテーマ
    """
    questions = [
        asked(
            number,
            number - 1 or None,
            evaluations[place].id,
            f"{number:012x}",
            f"{number:012x}",
        )
        for number, place in enumerate(
            uses or tuple(range(len(evaluations))), start=1
        )
    ]
    theme = Theme.model_validate(
        {
            "id": "t1",
            "goal": "目指すこと",
            "created_at": "2026-12-01T09:00:00+09:00",
            "updated_at": "2026-12-01T09:00:00+09:00",
            "evaluations": [item.model_dump() for item in evaluations],
            "questions": [item.model_dump() for item in questions],
        }
    )

    return theme


def test_same_measure_after_grown() -> None:
    """
    行を足した評価と元の評価, 別々に足した評価, 人の目で見る評価から足したものは同じ評
    価とみなし, 初めに取り分けた行の違う評価は同じとみなさないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    once, other = grown_by(first, "2"), grown_by(first, "3")
    twice = grown_by(once, "4")
    # 行を取り分け直すか, データを替えた後の元の評価
    renewed = split_evaluation(mark="5")
    blank = first.model_copy(update={"set_aside": None})
    cases = [
        (first, once, True),
        (once, first, True),
        (first, twice, True),
        (once, twice, True),
        (once, other, True),
        (other, twice, True),
        (eyed(first), once, True),
        (first, grown_by(eyed(first), "6"), True),
        (once, eyed(once), True),
        (first, eyed(once), True),
        (renewed, once, False),
        (blank, once, False),
        # たまたま同じ行を取り分けた, 別の評価
        (split_evaluation("e9"), once, False),
        (split_evaluation("e9", "7"), once, False),
        (grown_by(split_evaluation("e9"), "8"), once, False),
    ]
    for one, two, same in cases:
        theme = theme_of(one, two)
        last = theme.questions[1]
        assert is_same_evaluation(theme, last, one.id) is same
        assert (previous_question(theme, last) is not None) is same


@pytest.mark.parametrize(
    ("lost", "added", "fits"),
    [(20, 20, True), (110, 10, True), (110, 9, False), (10, 11, False)],
)
def test_lost_counts(lost: int, added: int, fits: bool) -> None:
    """
    落ちた行を, 初めに取り分けた 100 行と, 前に足した 20 行のどちらかに分けられない記録
    を断ることを確かめる関数

    Parameters
    ----------
    lost: int
        落ちた行の数
    added: int
        そのうち, 前に足した行の数
    fits: bool
        分けられるか

    Returns
    ----------
    None
    """
    once = grown_by(split_evaluation(), "2")
    made = once.set_aside
    assert made is not None and made.split_rows() == 100
    counts = {"lost": {"missing": lost}, "lost_added_rows": added}
    record = added_to(once, "3", before_rows=120 - lost, **counts)
    if fits:
        check_added(once.id, made, record)
        return
    with pytest.raises(Ungrown) as raised:
        check_added(once.id, made, record)
    assert raised.value.words == WRONG_COUNT


def test_refused_records() -> None:
    """
    別の評価の記録, 行の数の合わない記録, 取り分けた残りの行や今の問題のモデルと照らし
    ていない記録を断ることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    made = first.set_aside
    assert made is not None
    rest = {"result": "r-1", "bundle": "b-1", "data_digest": "b" * 64}
    cases: list[tuple[dict[str, Any], Optional[str]]] = [
        ({}, None),
        ({"evaluation": "e2"}, WRONG_BASE),
        ({"evaluation_digest": "2" * 64}, WRONG_BASE),
        ({"before_rows": 99}, WRONG_COUNT),
        ({"before_rows": 99, "lost": {"missing": 1}}, None),
        ({"before_rows": 99, "lost": {"missing": 2}}, WRONG_COUNT),
        # 前に足した行の無い評価から, 前に足した行は落ちない
        (
            {
                "before_rows": 99,
                "lost": {"missing": 1},
                "lost_added_rows": 1,
            },
            WRONG_COUNT,
        ),
        ({"given_rows": 23}, WRONG_COUNT),
        ({"left_out": {}}, WRONG_COUNT),
        (
            {
                "models": [
                    {**rest, "problem": PROBLEM, "data_digest": "d" * 64}
                ]
            },
            UNCHECKED_REST,
        ),
        (
            {"problem": "2" * 12, "models": [{**rest, "problem": PROBLEM}]},
            UNCHECKED_MODEL,
        ),
    ]
    rows = FirstRows(
        theme="0" * 12,
        evaluation=first.id,
        bundle="b-1",
        data=first.data or EvaluationData(source="/data/1.csv"),
        made=made,
        back=[],
    )
    for extra, why in cases:
        added = added_to(first, "2", **extra)
        if why is None:
            check_added(first.id, made, added)
            grown = grow_evaluation(first, "e2", added, [])
            waiting = grow_first(rows, added, [])
            assert waiting.made == grown.set_aside
            assert (waiting.data, waiting.added) == (grown.data, [added])
            assert (waiting.evaluation, waiting.bundle) == ("e1", "b-1")
            # 元の取り分け方に戻って数え直したものは, 足した後には当てはまらない
            assert waiting.back is None
            continue
        for refuse in (
            lambda record: check_added(first.id, made, record),
            lambda record: grow_evaluation(first, "e2", record, []),
            lambda record: grow_first(rows, record, []),
        ):
            with pytest.raises(Ungrown) as raised:
                refuse(added)
            assert raised.value.words == why
    blank = first.model_copy(update={"set_aside": None})
    with pytest.raises(Ungrown) as raised:
        grow_evaluation(blank, "e2", added_to(first, "2"), [])
    assert raised.value.words == WRONG_BASE
    # 元の評価と記録は書き換えない
    assert first == split_evaluation() and rows.added == []
    # 照らしたモデルの無い記録と, 足した行の無い記録は作れない
    for extra in ({"models": []}, {"added_rows": 0, "given_rows": 2}):
        with pytest.raises(ValidationError):
            added_to(first, "2", **extra)


def test_counts_after_grown() -> None:
    """
    取り分ける前のデータの行の数と足した行の数を混ぜずに, どの評価の行も 1 度だけ数え
    ることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    once = grown_by(first, "2")
    twice = grown_by(once, "3", before_rows=110, lost={"missing": 10})
    numbers = []
    for item in (first, once, twice):
        made = item.set_aside
        assert made is not None
        numbers.append(
            (
                made.evaluation_rows,
                made.added_rows,
                made.split_rows(),
                made.excluded_rows,
            )
        )
        # 取り分ける前の行の数は変わらない
        total = made.split_rows() + made.rest_rows + made.excluded_rows
        assert total == 400
    assert numbers == [(100, 0, 100, 0), (120, 20, 100, 0), (130, 40, 90, 10)]

    digests = [mark * 64 for mark in "123"]
    assert lineage_digests(twice) == frozenset(digests)
    # 引き継がなかった行があれば, 元の評価の行が全て入っているとは言えない
    assert included_digests(twice) == {digests[2]}
    assert included_digests(once) == set(digests[:2])
    assert lineage_digests(first) == included_digests(first) == {digests[0]}
    blank = first.model_copy(update={"set_aside": None})
    assert lineage_digests(blank) == included_digests(blank) == frozenset()
    counts = [
        extra_rows(once, frozenset()),
        extra_rows(once, included_digests(first)),
        extra_rows(grown_by(once, "4"), included_digests(first)),
        extra_rows(grown_by(once, "4"), included_digests(once)),
        extra_rows(twice, included_digests(once)),
        extra_rows(blank, frozenset()),
    ]
    assert counts == [120, 20, 40, 20, 20, 0]
    # 引き継がなかった行がどれかは分からないので, その前の評価とは重ねない
    assert extra_rows(twice, included_digests(first)) == 130


def test_held_after_grown() -> None:
    """
    次の問題のデータから除く評価に, 足した後の評価を必ず入れ, その行に全て入っている元
    の評価は重ねないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    once, other = grown_by(first, "2"), grown_by(first, "3")
    twice = grown_by(once, "4")
    lost = grown_by(once, "5", before_rows=110, lost={"missing": 10})

    def held(used: Optional[Evaluation], *items: Evaluation) -> list[str]:
        return [item.id for item in held_evaluations(theme_of(*items), used)]

    assert held(None, first, once) == ["e2"]
    assert held(first, first, once) == ["e2"]
    assert held(once, first, once) == []
    assert held(None, first, once, twice) == ["e4"]
    assert held(once, first, once, twice) == ["e4"]
    assert held(None, first, once, other) == ["e3", "e2"]
    assert held(once, first, once, other) == ["e3"]
    # 引き継がなかった行は, 元の評価の行として除き続ける
    assert held(lost, first, once, lost) == ["e2"]
    assert held(None, first, once, lost) == ["e5", "e2"]


def test_replaced_and_kept_choice() -> None:
    """
    同じ測り方のまま行を足した評価があるときだけ, 元の評価を選べなくすることと, 問いの
    評価を替えたときに, 足した行の抜けた評価を後の問いに引き継がないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    once, other = grown_by(first, "2"), grown_by(first, "3")
    seen = eyed(once)
    theme = theme_of(first, once, other, seen, split_evaluation("e9", "7"))
    assert [is_replaced(theme, item) for item in theme.evaluations] == [
        True,
        False,
        False,
        False,
        False,
    ]
    # 元の評価に別の行を足していった評価は, 足した回数が多くても替わりにならない
    assert not is_replaced(theme_of(once, grown_by(other, "4")), once)
    # 人の目で見る評価から選べるのは, 同じ測り方で行を足したものだけ
    human = eyed(first)
    theme = theme_of(human, once)
    assert not is_replaced(theme, human)
    assert [item["choice"] for item in choices(theme, 0)] == ["new"]
    theme = theme_of(once, seen)
    assert [item["choice"] for item in choices(theme, 0)] == ["new"]
    theme = theme_of(first, once)
    assert [item["choice"] for item in choices(theme, 0)] == ["new", "e2"]
    assert [item["choice"] for item in choices(theme, 1)] == ["new"]
    # 同じ評価に別々に足したものは, 続きではないので選べない
    theme = theme_of(once, other)
    assert [item["choice"] for item in choices(theme, 0)] == ["new"]

    # 足す前の評価で測っていた後の問いには, 足した後の評価を選び直す
    theme = theme_of(first, once, uses=(0, 1, 1))
    _, second, last = theme.questions
    waiting = last.model_copy(update={"evaluation": None, "problem": None})
    assert kept_choice(theme, second, waiting) is None
    old = waiting.model_copy(update={"evaluation_choice": first.id})
    assert kept_choice(theme, second, old) == once.id
    # 前の問いに答えないまま問題を外しても, 同じ
    theme.questions[0].evaluation = None
    assert kept_choice(theme, theme.questions[0], waiting) is None


@pytest.mark.parametrize(
    ("uses", "choice", "same"),
    [
        # 前の問いと同じものを測ると送った. 今ある問いの評価は, 足した後と足す前
        ((0, 1), None, True),
        ((1, 1), None, True),
        ((1, 0), None, False),
        ((1, 2), None, False),
        # 別のものを測ると送った. 今ある問いより前に, 組の評価を使った問いがあるか
        ((3, 1), "new", True),
        ((3, 1, 0), "new", False),
        ((3, 0, 1), "new", False),
        ((3, 1, 1), "new", False),
        ((0, 1), "new", False),
    ],
)
def test_asked_same_measure(
    uses: tuple[int, ...], choice: Optional[str], same: bool
) -> None:
    """
    もう一度送られた問いを, 評価に行を足す前と後のどちらなら今ある問いとみなすかを確か
    める関数

    Parameters
    ----------
    uses: tuple[int, ...]
        問いの順の, 測る評価の番号 (元の評価, 行を足した評価, 別の行を足した評価, 組で
        ない評価)
    choice: Optional[str]
        送られた, 測るもの
    same: bool
        今ある問い (最後の問い) とみなすか

    Returns
    ----------
    None
    """
    first = split_evaluation()
    theme = theme_of(
        first,
        grown_by(first, "2"),
        grown_by(first, "3"),
        split_evaluation("e9", "7"),
        uses=uses,
    )
    before, *_, last = theme.questions
    assert is_asked_same(theme, last, choice, before) is same


def choices(theme: Theme, number: int) -> list[dict[str, Any]]:
    """
    次の問いで選べる評価を集める関数

    Parameters
    ----------
    theme: Theme
        テーマ
    number: int
        問いの番号 (0 から)

    Returns
    ----------
    found: list[dict[str, Any]]
        next_view の値
    """
    question = theme.questions[number]
    names = {item.problem or "": "" for item in theme.questions}

    return next_view(theme, question, names)


def test_line_after_grown() -> None:
    """
    行を足す前の評価の値に決めた線を, 測る項目が同じ間だけ, 足した後の評価でも使うこと
    を確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    once = grown_by(first, "2")
    metric = {"name": "f1", "better": "higher"}
    other = Evaluation.model_validate(
        {**once.model_dump(), "id": "e3", "metric": metric}
    )
    theme = theme_of(first, once, other, uses=(0, 1))
    theme.questions[0].line = 0.7
    last = theme.questions[1]
    assert line_before(theme, last, once) == 0.7
    assert line_before(theme, last, other) is None
    assert line_before(theme, last, split_evaluation("e9", "7")) is None


def test_words_of_change() -> None:
    """
    前に見直したときの評価との違いを, 別の評価に替わったのでなく, 足した行の数で書くこ
    とを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    once, other = grown_by(first, "2"), grown_by(first, "3")
    twice = grown_by(once, "4")
    cases = [
        (first, once, ["評価に、後から集めた 20 行を足す前"]),
        (first, twice, ["評価に、後から集めた 40 行を足す前"]),
        (twice, once, ["評価に、後から集めた 20 行を足した後"]),
        (once, other, ["評価に使う行が今とは別"]),
        (other, twice, ["評価に使う行が今とは別"]),
        (first, split_evaluation("e9", "7"), ["評価が「来月の会員」"]),
    ]
    for before, now, words in cases:
        found = [item.was for item in evaluation_changes(before, now)]
        assert found == words


def test_sent_evaluation() -> None:
    """
    足した記録と外れた記録を推論の段階に送らず, 評価のバージョンも変えないことを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    once = grown_by(split_evaluation(), "2")
    sent = shared_evaluation(once)
    assert not {"added", "set_aside"} & set(sent)
    plain = once.model_copy(update={"added": []})
    assert shared_evaluation(plain) == sent
    left = [dropped_record(added_to(once, "3"))]
    dropped = once.model_copy(update={"dropped": left})
    assert shared_evaluation(dropped) == sent
    first, *others = [
        evaluation_content(item) for item in (once, plain, dropped)
    ]
    assert first is not None and others == [first, first]


def test_checked_models() -> None:
    """
    足したどの回にも照らしたモデルだけを, 確かめてあるとすることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    once = grown_by(split_evaluation(), "2")
    model = {"bundle": "b-2", "data_digest": "b" * 64}
    models = [
        {**model, "problem": PROBLEM, "result": "r-1"},
        {**model, "problem": "2" * 12, "result": "r-2"},
    ]
    twice = grown_by(once, "3", models=models)
    assert is_checked_model([], "2" * 12, "r-2")
    assert is_checked_model(twice.added, PROBLEM, "r-1")
    for problem, result in (
        ("2" * 12, "r-2"),
        (PROBLEM, "r-2"),
        (PROBLEM, None),
    ):
        assert not is_checked_model(twice.added, problem, result)


def test_separated_after_grown() -> None:
    """
    問題のデータから評価に使う行を除き直した記録を, 足した後の評価のものにし, 足した行
    と照らしていないデータの記録は替えないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    made = first.set_aside
    assert made is not None
    data = EvaluationData(source="/data/wide.csv", loader="csv")
    record = Separated(
        set_aside_digest=made.evaluation_digest,
        evaluation=data,
        evaluation_digest="d" * 64,
        rest=data,
        rest_digest="e" * 64,
        rest_rows=250,
        left_out={"missing": 2},
        columns=["calls"],
        numbers=["member_id", "order_id"],
    )
    question = theme_of(first).questions[0]
    question.separated = record
    rest = {"problem": PROBLEM, "result": "r-1", "bundle": "b-1"}
    models = [
        {**rest, "data_digest": "b" * 64},
        {**rest, "problem": "2" * 12, "data_digest": "e" * 64},
    ]
    wide = {
        "base_digest": "d" * 64,
        "before_rows": 98,
        "lost": {"missing": 2},
        "models": models,
    }
    added = added_to(first, "2", **wide)
    changed = record.model_copy(
        update={
            "set_aside_digest": "2" * 64,
            "evaluation": added.data,
            "evaluation_digest": "2" * 64,
            "added_rows": 20,
            "left_out": {},
            "numbers": ["member_id"],
        }
    )
    assert grown_separated(question, made, added) == changed
    assert question.separated == record
    # 元の評価の行に足すと, 足した列の値が抜ける
    with pytest.raises(Ungrown) as raised:
        grown_separated(question, made, added_to(first, "2", models=models))
    assert raised.value.words == LOST_COLUMNS
    # 除いた後のデータを足した行と照らしていないか, 別の行を除いた記録
    apart = added_to(first, "2", base_digest="d" * 64)
    assert grown_separated(question, made, apart) == record
    question.separated = record.model_copy(
        update={"set_aside_digest": "9" * 64}
    )
    assert grown_separated(question, made, added) == question.separated
    question.separated = None
    assert grown_separated(question, made, added) is None
    # 列を足していなければ, 除いた後の表に無い行があっても, 元の評価の行に足してよい
    question.separated = record.model_copy(update={"columns": []})
    added = added_to(first, "2", models=models)
    found = grown_separated(question, made, added)
    assert found is not None and found.evaluation_digest == "2" * 64


@pytest.mark.parametrize("again", [False, True])
def test_grown_with_columns(tmp_path: Path, again: bool) -> None:
    """
    列を足したデータの問いで評価に行を足しても, 足した列の値の入った行で, 前のモデルと
    比べられることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    again: bool
        次の問いへ進む前に, 足した行も入ったデータを入れ直して除くか

    Returns
    ----------
    None
    """
    separating = Separating(tmp_path / "studio" / "themes")
    hits = separating.meter.hits
    hits.update({name: found * 2 for name, found in hits.items()})
    with separating.client:
        problem = separating.start()
        separating.swap(problem)
        separating.take(problem)
        before = separating.question(problem)
        assert before["separated"]["columns"] == [ADDED]
        grown = grow(separating, problem, range(4 * HELD, 4 * HELD + COUNT))
        after = separating.question(problem)
        record = after["separated"]
        assert record["evaluation"] == grown["data"]
        assert record["rest"] == before["separated"]["rest"]
        # 問題を作ったときに渡したデータの記録は, そのときのまま
        assert after["passed"] == before["passed"]

        seen = separating.measured(problem, line=0.5)
        assert (seen["reason"], seen["undecided"]) == (None, None)
        # 足した後の評価の行に, 初めから足した列の値が入っている
        assert seen["report"]["lead"] == UNUSED_ROWS.format(HELD + COUNT)
        assert separating.meter.asked[-1][1]["other_bundle"] == "b-1"
        (header, *rows) = read_table(record["evaluation"]["source"])
        assert (ADDED in header, len(rows)) == (True, HELD + COUNT)
        # 除いた後のデータのままなら, もう一度除くようには知らせない
        found = separating.held(problem)
        assert (found["rows"], found["replaced"]) == (0, False)

        if again:
            # もう一度入れ直しても, 足した行も一緒に除ける
            table = read_table(separating.problems[problem]["data"]["source"])
            later = [list(row) for row in rows]
            source = Path(separating.problems[problem]["data"]["source"])
            write_rows(source, [*table, *later])
            assert separating.held(problem)["rows"] == HELD + COUNT
            separating.take(problem)
            assert len(separating.data_of(problem)) == 3 * HELD
            passed = separating.question(problem)["passed"]
            digest = grown["set_aside"]["evaluation_digest"]
            assert passed["evaluation_digest"] == digest
            counts = passed["evaluation_rows"], passed["rest_rows"]
            assert counts == (HELD, 3 * HELD)

        # 次の問いには, 足した列も入った残りの行だけを渡す
        third = separating.third(problem)
        assert separating.question(third)["evaluation"] == grown["id"]
        table = read_table(separating.problems[third]["data"]["source"])
        assert (ADDED in table[0], len(table) - 1) == (True, 3 * HELD)
        held = {row[0] for row in rows}
        assert held.isdisjoint(row[0] for row in table)
        # 足した行は, 初めから取り分ける前のデータに無い
        passed = separating.question(third)["passed"]
        counts = passed["evaluation_rows"], passed["rest_rows"]
        assert counts == (HELD, 3 * HELD)


@pytest.mark.parametrize("choice", [None, "new"])
def test_refilled_later_images(tmp_path: Path, choice: Choice) -> None:
    """
    画像のフォルダを入れ直しても, 評価に足した画像も知らせて除き, 取り分ける前のフォル
    ダに戻したときは, 初めからそこに無い足した画像を数えないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    choice: Choice
        次の問いで測るもの

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    sorting.excluded = {"circle/0002.png"}
    with sorting.client:
        second = sorting.walk(None)
        grown = grow(sorting, second)
        third = sorting.ready(sorting.go(second, choice, "問い 3"))
        other = tmp_path / "other" / "shapes"
        shutil.copytree(sorting.source, other)
        numbers = range(LATER, LATER + COUNT)
        write_images(other, numbers)
        path = f"/problems/{third}/evaluation-rows"
        held = sorting.taken(1)
        # 取り分ける前のフォルダなら, どちらの側にも入れなかった画像も一緒に除く
        for folder, count, rest in (
            (Path(sorting.source), 100, 299),
            (other, 140, 300),
        ):
            sorting.choose(third, folder)
            assert len(sorting.learned(third) & held) == count
            found = sorting.call("GET", path)
            assert (found["rows"], found["total"]) == (count, 140)
            sorting.call("POST", path, None)
            assert not sorting.learned(third) & held
            assert len(sorting.learned(third)) == rest
        assert later_of(grown, sorting) <= held
        if choice is None:
            # 足した画像は, 初めに取り分けた画像として数えない
            fourth = sorting.ready(sorting.go(third, choice, "問い 4"))
            passed = sorting.question(fourth)["passed"]
            assert passed["evaluation_rows"] == 100


@pytest.mark.parametrize("gone", [False, True])
def test_original_table_again(refilling: Refilling, gone: bool) -> None:
    """
    取り分ける前と同じ表に戻したときは, 初めからその表に無い足した行を, 見つからない行
    とも, 除いた行とも数えないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    gone: bool
        行を取り分けたモデルが消えていて, 取り分けたときの残りの行をそのまま使うか

    Returns
    ----------
    None
    """

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        found = await refilling.set_aside(bundle, body)
        place = Path(found["rest"]["path"])
        *kept, _, _ = read_table(str(place))
        write_rows(place, kept)
        rest = {**found["rest"], "rows": len(kept) - 1}

        return {**found, "rest": rest, "excluded": 2}

    refilling.split = split
    second = refilling.walk(None)
    grow(refilling, second)
    data = refilling.problems[second]["data"]
    first = refilling.problems[PROBLEM]["data"]
    shutil.copyfile(first["source"], data["source"])
    data.update(options=first["options"])
    if gone:
        refilling.widening.meter.gone.add("b-1")
    found = refilling.held(second)
    assert (found["rows"], found["unsure"]) == (100, None)
    refilling.take(second)
    assert refilling.left_in(second) == [0, 0]
    passed = refilling.question(second)["passed"]
    keys = ("evaluation_rows", "rest_rows", "excluded_rows")
    counts = [298, 2] if gone else [300, 0]
    assert [passed[key] for key in keys] == [100, *counts]


def test_remade_before_grown(refilling: Refilling) -> None:
    """
    前の問いの問題を作り直した後に, 後の問いの評価に行を足しても, 作り直した問題に入っ
    た足した行を知らせて除くことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk("new", "new")
    refilling.go(third, None, next_question=None)
    again = refilling.remake(1)
    assert refilling.left_in(again) == [0, 0, 0]
    refilling.show(3)
    grown = grow(refilling, third)
    refill_all(refilling, again, grown, lambda row: row)
    assert refilling.left_in(again) == [100, 75, 57, 57 + COUNT]
    found = refilling.held(again)
    assert (found["rows"], found["total"]) == (232 + COUNT,) * 2
    refilling.take(again)
    assert refilling.left_in(again) == [0, 0, 0, 0]


def test_remade_with_older(refilling: Refilling) -> None:
    """
    行を足す前の評価のまま残る問いの問題を作り直しても, 後の問いで足した行を知らせて除
    き, 元の評価の行を 2 度数えないことを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    third = refilling.walk(None, None)
    grown = grow(refilling, third)
    refilling.go(third, None, next_question=None)
    again = refilling.remake(1)
    assert refilling.question(again)["evaluation"] != grown["id"]
    refill_all(refilling, again, grown, lambda row: row)
    assert refilling.left_in(again) == [100, 100 + COUNT]
    found = refilling.held(again)
    assert (found["rows"], found["total"]) == (100 + COUNT,) * 2
    refilling.take(again)
    assert refilling.left_in(again) == [0, 0]


def test_unsure_later_rows(tmp_path: Path) -> None:
    """
    足した後の評価に使う行を見分けられないことを, 後から足した分を含む評価の行として知
    らせることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    refilling = Refilling(tmp_path / "studio" / "themes")
    # 番号の列が無ければ, 値の変わった行を見分けられない
    refilling.renumber(False)
    with refilling.client:
        second = refilling.walk(None)
        grown = grow(refilling, second)
        third = refilling.ready(refilling.go(second, "new", "問い 3"))
        refill_all(
            refilling, third, grown, lambda row: [row[0], f"{row[1]}5", row[2]]
        )
        name = f"「解約の引き止め」の評価{ADDED_NAME}"
        words = UNSURE_HELD.format(name, 140) + LEFT_IN
        assert refilling.held(third)["unsure"] == words
