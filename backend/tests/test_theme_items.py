"""言い切れない問いの評価に, 後から集めた行を足す API のテスト"""

import asyncio
import os
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional, Union, cast

import pytest
import yaml
from fastapi import HTTPException
from ml_quest.conclusion import NOT_CHECKED
from test_answers import CONCLUSION, PROBLEM, brief
from test_measures import ACCURACY, HELD, Hits, hits_of, sent_evidence
from test_theme_added import (
    LATER,
    adding,
    attached_of,
    choosing,
    later_value,
    left_note,
    looked,
    refilling,
    starting,
)
from test_theme_added_again import (
    missing_of,
    settle_first,
    undecided_question,
)
from test_theme_candidates import RUNS, Lining
from test_theme_choices import Choosing, Sorting
from test_theme_columns import ADDED
from test_theme_first import Starting
from test_theme_folders import LOADER, write_images
from test_theme_held import Refilling
from test_theme_looks import looks_on
from test_theme_rows import read_table, write_rows
from test_theme_separate import Separating

from ml_studio import theme_items
from ml_studio.theme_added import LEFT_LIMIT
from ml_studio.theme_candidates import MAX_MODELS
from ml_studio.theme_first import RENEWED_ROWS, Firsts
from ml_studio.theme_folders import RECIPE_FILE, folder_contents
from ml_studio.theme_item_words import (
    CHANGED_DATA,
    CLEARED,
    COLUMNS_FIRST,
    DECIDED,
    KEYS_BEFORE,
    LATE,
    LEARN_THIS,
    LEAVES_MODELS,
    LEFT_AGAIN,
    LEFT_LEARN,
    LEFT_MODELS,
    LEFT_WORDS,
    LOST_BUNDLE,
    LOST_DATA,
    LOST_EVALUATION,
    LOST_MODEL,
    LOST_REST,
    MODELS,
    NO_SOURCE,
    NOT_MEASURED,
    OLD_PROVIDER,
    OTHER_CHOICE,
    OTHER_READING,
    OTHER_SPLIT,
    OTHER_TRAINED,
    PLACES,
    REMAKE_THAT,
    REMAKE_THIS,
    SEPARATE_THIS,
    UNFINISHED,
    UNWRITTEN,
    Compared,
    models_note,
)
from ml_studio.theme_items import (
    ADD_SECONDS,
    CHANGED_RESULT,
    LOST_PROBLEM,
    Items,
    distinct_models,
    without_model,
)
from ml_studio.theme_looks import LOOKED
from ml_studio.theme_measures import INFER_FIRST
from ml_studio.theme_pairs import Grouped
from ml_studio.theme_records import (
    Added,
    Evaluation,
    EvaluationData,
    Model,
    looks_of,
)
from ml_studio.theme_reports import UNCHECKED_PREVIOUS, UNSEEN_PEOPLE
from ml_studio.theme_rows import (
    POINT_AGAIN,
    SET_ASIDE_SECONDS,
    TAKE_AGAIN,
    data_digest,
)
from ml_studio.theme_store import (
    ADDED_PREFIX,
    CHANGED_ROWS,
    CHANGED_THEME,
    LEFTOVER_SECONDS,
    NEEDED_LOOKS,
    ROWS_DIR_NAME,
    THEME_FILE,
    ThemeStore,
)
from ml_studio.theme_traces import Tracing
from ml_studio.theme_units import ROWS, worded

__all__ = ["adding", "choosing", "refilling", "starting"]

# 推論の段階が足さなかった理由と, 足した結果に添える知らせの文
NOTHING = "足せる行がありません。"
NOTE = "列「age」の値の書き方が、今まで (例: 1.0) と足すデータ (例: 1) で違います。"

# 言い切れない線と言い切れる線. モデルは, 100 行のうち 60 行か 70 行を当てる
UNSURE, SURE = 0.65, 0.5

# 後から集めた行の番号
GATHERED = range(LATER, LATER + 40)


def rows_of(source: str, header: Optional[list[str]] = None) -> dict[Any, Any]:
    """
    表の行か, フォルダの画像を, 中身で見分けられる形で並べる関数

    Parameters
    ----------
    source: str
        データの場所
    header: Optional[list[str]] = None
        表で見る列. None なら全ての列. フォルダでは使わない

    Returns
    ----------
    rows: dict[Any, Any]
        中身から, 書いてある行か画像の場所への表
    """
    if Path(source).is_dir():
        contents = folder_contents(Path(source))
        return {digest: name for name, digest in contents.items()}
    names, *rows = read_table(source)
    places = [names.index(name) for name in header or names if name in names]

    return {tuple(row[place] for place in places): row for row in rows}


class Adder:
    """推論の段階の代わりに, 後から集めたデータを今の評価に足すもの"""

    def __init__(self) -> None:
        # 受けた内容, かかる秒数, 書いた後に割り込む操作, 起こすエラー, 返事に重ねる項
        # 目, 学習に使った行を見分けられない推論パッケージと, その理由か断るエラー
        self.asked: list[dict[str, Any]] = []
        self.seconds = 0.0
        self.between: Optional[Callable[[], object]] = None
        self.refusal: Optional[Exception] = None
        self.extra: dict[str, Any] = {}
        self.unsure: dict[str, Union[str, HTTPException]] = {}

    async def add(self, body: dict[str, Any]) -> dict[str, Any]:
        """
        どのモデルの学習データにも, 今の評価にも無い行だけを足して書く関数

        Parameters
        ----------
        body: dict[str, Any]
            evaluation, source, models, directory など

        Returns
        ----------
        reply: dict[str, Any]
            本物の add-items と同じ形の返事

        Raises
        ----------
        Exception
            refusal があればそれ
        """
        self.asked.append(body)
        await asyncio.sleep(self.seconds)
        if self.refusal is not None:
            raise self.refusal
        place, base = Path(body["directory"]), Path(body["evaluation"])
        assert not place.exists() and place.parent.parent.exists()
        header = None if base.is_dir() else read_table(str(base))[0]
        held = rows_of(str(base), header)
        given = rows_of(body["source"], header)
        learned = {
            row
            for model in body["models"]
            for row in rows_of(model["source"], header)
        }
        added = {
            row: item
            for row, item in given.items()
            if row not in held and row not in learned
        }
        counts: dict[str, int] = {
            "learned": len(given.keys() & learned),
            "repeated": len(given.keys() & held.keys() - learned),
        }
        reply: dict[str, Any] = {
            "evaluation": None,
            "before": len(held),
            "given": len(given),
            "added": len(added),
            "left_out": {**dict.fromkeys(LEFT_WORDS, 0), **counts},
            "unused_columns": [],
            "unit": "件" if base.is_dir() else "行",
            "notes": [],
            "reason": None if added else NOTHING,
            "reason_model": None,
        }
        for number, model in enumerate(body["models"]):
            if model["bundle"] in self.unsure:
                reason = self.unsure[model["bundle"]]
                if isinstance(reason, HTTPException):
                    raise reason
                lost = {"added": 0, "reason": reason, "reason_model": number}
                return {**reply, **lost}
        reason = self.extra.get("reason", reply["reason"])
        if reason is not None:
            return {**reply, "reason": reason, "added": 0, **self.extra}
        path = place / f"{base.stem}_added{base.suffix}"
        if header is None:
            shutil.copytree(base, path)
            for name in added.values():
                (path / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(Path(body["source"]) / name, path / name)
        else:
            place.mkdir(parents=True)
            whole = [*read_table(str(base)), *map(list, added)]
            write_rows(path, whole)
        reply["evaluation"] = {
            "path": str(path),
            "rows": len(held) + len(added),
            "options": body["evaluation_options"],
            "loader": "csv" if header else LOADER,
        }
        if self.between is not None:
            self.between()

        return {**reply, **self.extra}


def with_adder(user: Any) -> Adder:
    """
    推論の段階の代わりに, 行を足す API を付ける関数

    Parameters
    ----------
    user: Any
        利用者

    Returns
    ----------
    adder: Adder
        行を足すもの
    """
    adder = Adder()
    user.adder = adder.add

    return adder


def walk(user: Any, *choices: Any) -> str:
    """
    選んだものを測る問題を順に作り, 最後の問題のモデルを登録する関数

    Parameters
    ----------
    user: Any
        利用者
    *choices: Any
        2 つ目の問いから順の, 測るもの

    Returns
    ----------
    problem: str
        最後の問題の識別子
    """
    problem = str(user.walk(*choices))
    user.registered = [user.bundles[user.results[-1]["id"]]]

    return problem


def gather(
    user: Any, numbers: range = GATHERED, name: str = "later", also: str = ""
) -> dict[str, Any]:
    """
    後から集めたデータを, 1 つ目の問題のデータと同じ形で書く関数

    Parameters
    ----------
    user: Any
        利用者
    numbers: range = GATHERED
        行の番号
    name: str = "later"
        ファイルかフォルダの名前
    also: str = ""
        一緒に入れる行のデータの場所. 無ければ空

    Returns
    ----------
    data: dict[str, Any]
        source と options
    """
    used = user.problems[PROBLEM]["data"]
    place = user.directory.parent / f"{name}{Path(used['source']).suffix}"
    if Path(used["source"]).is_dir():
        shutil.rmtree(place, ignore_errors=True)
        if also:
            shutil.copytree(also, place)
        write_images(place, numbers)
    else:
        header = read_table(used["source"])[0]
        rows = [
            [later_value(column, number) for column in header]
            for number in numbers
        ]
        known = read_table(also)[1:] if also else []
        write_rows(place, [header, *known, *rows])

    return {"source": str(place), "options": used["options"]}


def items_body(
    user: Any, problem: str, seen: dict[str, Any], data: Any, **extra: Any
) -> dict[str, Any]:
    """
    行を足すように頼む内容を, 見ていた画面から作る関数

    Parameters
    ----------
    user: Any
        利用者
    problem: str
        問題の識別子
    seen: dict[str, Any]
        見ていた測った結果
    data: Any
        足すデータ
    **extra: Any
        上書きする項目

    Returns
    ----------
    body: dict[str, Any]
        送る内容
    """
    theme = user.draft(problem)["theme"]
    body = {
        "data": data,
        "kind": "usable",
        "line": UNSURE,
        "measurement": seen["measurement"],
        "revision": theme and theme["revision"],
        **extra,
    }

    return body


def ask(
    user: Any, problem: str, body: dict[str, Any], status: int = 200
) -> dict[str, Any]:
    """
    評価に行を足すように頼む関数

    Parameters
    ----------
    user: Any
        利用者
    problem: str
        問題の識別子
    body: dict[str, Any]
        items_body の値
    status: int = 200
        返るはずの状態の数

    Returns
    ----------
    found: dict[str, Any]
        応答の JSON
    """
    path = f"/problems/{problem}/evaluation-items"

    return dict(user.call("POST", path, body, status))


def shelf(user: Any) -> dict[str, bytes]:
    """
    テーマの保存場所にある全てのファイルの中身を読む関数

    Parameters
    ----------
    user: Any
        利用者

    Returns
    ----------
    files: dict[str, bytes]
        場所から中身への表
    """
    files = {
        str(path.relative_to(user.directory)): path.read_bytes()
        for path in user.directory.rglob("*")
        if path.is_file()
    }

    return files


def refused(
    user: Any, problem: str, body: dict[str, Any], status: int = 200
) -> str:
    """
    足せないことと, 評価も記録も書いたフォルダも元のままであることを確かめる関数

    Parameters
    ----------
    user: Any
        利用者
    problem: str
        問題の識別子
    body: dict[str, Any]
        items_body の値
    status: int = 200
        返るはずの状態の数

    Returns
    ----------
    reason: str
        足せない理由か, 断る文
    """
    before = shelf(user)
    found = ask(user, problem, body, status)
    after = shelf(user)
    assert after.keys() == before.keys()
    assert after == before
    if status != 200:
        return str(found["detail"])
    assert found["added"] == 0 and found["after"] == found["before"]
    assert found["revision"] == body["revision"]

    return str(found["reason"])


def lengthen(user: Any, count: int) -> None:
    """
    足した後の行でも測れるように, 行ごとの当たりを同じ割合で増やす関数

    Parameters
    ----------
    user: Any
        利用者
    count: int
        足した後の行の数

    Returns
    ----------
    None
    """
    hits = user.meter.hits
    for name, found in hits.items():
        times = -(-count // len(found))
        hits[name] = (found * times)[:count]


@pytest.mark.parametrize("kind", ["usable", "choose"])
def test_add_items(adding: Choosing, kind: str) -> None:
    """
    比べる全てのモデルと, それぞれの学習に渡したデータを推論の段階に渡し, 足した評価が今
    の問いの評価になり, 測り直すと増えた行で答えが出ることを確かめる関数

    Parameters
    ----------
    adding: Choosing
        利用者
    kind: str
        問い方

    Returns
    ----------
    None
    """
    adder = with_adder(adding)
    adder.extra = {"unused_columns": ["memo", " "], "notes": [NOTE]}
    second = walk(adding, None)
    adding.meter.hits["b-2"] = hits_of(62)
    if isinstance(adding, Sorting):
        adding.meter.right["b-2"] = 62
    asked = {"kind": kind, "line": 0.62 if kind == "usable" else None}
    seen = adding.measured(second, **asked)
    assert seen["undecided"] is not None
    assert seen["items"] == {"reason": None, "left": [], "notes": []}
    before = attached_of(adding, second)[0].evaluations[0]
    assert before.data is not None and before.set_aside is not None
    held = adding.problems[second]["data"]["source"]
    # 学習に使った行と, もう評価にある行は足さない
    data = gather(adding, also=before.data.source)
    keys = ["member_id"]
    body = items_body(adding, second, seen, data, key_columns=keys, **asked)
    found = ask(adding, second, body)

    (sent,) = adder.asked
    rest = before.set_aside.rest
    assert [item["bundle"] for item in sent["models"]] == ["b-2", "b-1"]
    assert [item["source"] for item in sent["models"]] == [held, rest.source]
    assert sent["models"][1]["options"] == rest.options
    assert sent["evaluation"] == before.data.source
    assert sent["evaluation_options"] == before.data.options
    assert (sent["source"], sent["options"]) == tuple(data.values())
    assert sent["key_columns"] == keys

    unit = "件" if isinstance(adding, Sorting) else "行"
    (theme,) = adding.themes()
    left = {
        "name": "repeated",
        "text": worded(LEFT_WORDS["repeated"], unit),
        "count": HELD,
    }
    assert found == {
        "added": 40,
        "given": HELD + 40,
        "left_out": [left],
        "before": HELD,
        "after": HELD + 40,
        "unused_columns": ["memo"],
        "notes": [NOTE],
        "unit": unit,
        "reason": None,
        "revision": theme["revision"],
        "source": None,
    }
    question, grown = theme["questions"][1], theme["evaluations"][1]
    assert question["evaluation"] == grown["id"]
    assert adding.taken(1) - adding.taken(0) == set(
        rows_of(gather(adding)["source"])
    )
    # 学習の段階などが読む, 問題に書いてある評価も替わる
    written = adding.problems[second]["theme"]["evaluation"]
    assert written["data"]["source"] == grown["data"]["source"]
    (record,) = grown["added"]
    counts = ("before_rows", "added_rows", "given_rows", "left_out")
    assert [record[name] for name in counts] == [
        HELD,
        40,
        HELD + 40,
        {"repeated": HELD},
    ]
    assert record["evaluation_data"]["source"] == before.data.source
    assert record["source_digest"] == data_digest(
        gather(adding, also=before.data.source)["source"]
    )
    assert record["key_columns"] == keys
    second_result = adding.results[-1]["id"]
    models = [
        (item["problem"], item["result"], item["bundle"])
        for item in record["models"]
    ]
    assert models == [
        (second, second_result, "b-2"),
        (PROBLEM, "result-1", "b-1"),
    ]
    digests = [item["data_digest"] for item in record["models"]]
    assert digests == [data_digest(held), before.set_aside.rest_digest]
    unsure = record["undecided"]
    assert unsure["measurement"] == seen["measurement"]
    assert unsure["value"]["value"] == 0.62
    assert unsure["gap"]["value"] == pytest.approx(0.02)

    # 前の測定は使わず, 増えた行で測り直して言い切れる
    lengthen(adding, HELD + 40)
    for name in ("b-1", "b-2"):
        adding.meter.hits[name] = [1] * 40 + adding.meter.hits[name][:100]
    if isinstance(adding, Sorting):
        adding.meter.right = {"b-1": 60, "b-2": 62, "simple": 50}
    again = adding.measured(second, reuse=True, **asked)
    assert adding.measured_on() == grown["data"]["source"]
    assert again["measurement"] != seen["measurement"]
    assert again["report"]["lead"].count("140") == 1
    assert NOTE in again["fixed"]
    assert again["unfit"] == []


def test_answer_with_notes(starting: Starting) -> None:
    """
    足した結果に添えられた知らせが, その行で測って確定した答えの限界に 1 度だけ残り, 行
    が外れると外れることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    adder.extra = {"notes": [NOTE, "もう 1 つの知らせ。", NOTE]}
    seen = starting.first(UNSURE)
    draft = {"evaluation": starting.evaluation()}
    data = gather(starting)
    ask(starting, PROBLEM, items_body(starting, PROBLEM, seen, data, **draft))
    lengthen(starting, 140)
    starting.meter.hits["simple"] = [*hits_of(45), *[0] * 40]
    seen = starting.first(SURE)
    notes = [NOTE, "もう 1 つの知らせ。"]
    assert seen["fixed"][-2:] == notes
    starting.settle("good", seen, goes=False, line=SURE)
    (theme,) = starting.themes()
    latest = theme["questions"][0]["conclusions"][-1]
    assert [latest["limits"].count(note) for note in notes] == [1, 1]
    # 学習し直して行を取り直すと, 足した行の知らせは当てはまらない
    starting.retrain(1)
    seen = starting.measured(PROBLEM, line=SURE)
    assert not set(notes) & set(seen["fixed"])
    assert set(notes) <= set(seen["unfit"])
    # 前の答えの限界を, そのまま送る
    starting.answer(
        PROBLEM,
        question={"text": "使ってよいか", "kind": "usable", "line": SURE},
        conclusion={
            **CONCLUSION,
            "verdict": "good",
            "evidence": sent_evidence(seen),
            "limits": ["件数が少ない。", *notes],
        },
        next_question=None,
        measurement=seen["measurement"],
    )
    # テーマの画面から答えを直すときも同じ
    (theme,) = starting.themes()
    question = theme["questions"][0]
    path = f"/themes/{theme['id']}/questions/{question['id']}/conclusions"
    body = {
        "revision": theme["revision"],
        "answer": "使える。",
        "verdict": "good",
        "evidence": sent_evidence(seen),
        "limits": ["件数が少ない。", *notes],
    }
    starting.call("POST", path, body, 201)
    for latest in starting.themes()[0]["questions"][0]["conclusions"][-2:]:
        assert not set(notes) & set(latest["limits"])
        assert "件数が少ない。" in latest["limits"]


@pytest.mark.parametrize("place", ["first", "settled", "again"])
def test_add_first_items(starting: Starting, place: str) -> None:
    """
    まだテーマに付いていない問題と, 答えを確定した 1 つ目の問いと, 確定した後に取り直し
    た行で測っている問いのどれでも, 今測っている行に足せることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    place: str
        今測っている行のある所

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    draft: dict[str, Any] = {}
    if place == "first":
        draft = {"evaluation": starting.evaluation()}
    else:
        settle_first(starting, SURE)
    if place == "again":
        starting.retrain(1)
        starting.registered = ["r-2"]
    seen = starting.measured(PROBLEM, line=UNSURE, **draft)
    note = RENEWED_ROWS if place == "again" else None
    assert seen["report"]["detail"] == note
    body = items_body(starting, PROBLEM, seen, gather(starting), **draft)
    found = ask(starting, PROBLEM, body)
    assert (found["added"], found["after"], found["reason"]) == (40, 140, None)
    # 取り分けた問題のモデルだけを, 残りの行と一緒に渡す
    (model,) = adder.asked[0]["models"]
    store = ThemeStore(starting.directory)
    (theme_id,) = [path.name for path in starting.directory.iterdir()]
    if place == "settled":
        evaluation = starting.themes()[0]["evaluations"][-1]
        rest = evaluation["set_aside"]["rest"]["source"]
        grown = evaluation["data"]["source"]
    else:
        rows = (
            store.read_first(PROBLEM)
            if place == "first"
            else store.read_again(theme_id, PROBLEM)
        )
        assert rows is not None and looks_of(rows) == 1
        rest, grown = rows.made.rest.source, rows.data.source
    bundle = "r-2" if place == "again" else "b-1"
    assert (model["bundle"], model["source"]) == (bundle, rest)
    # 書いたフォルダは, 測る行と同じテーマの中に置く
    assert Path(grown).is_relative_to(
        (starting.directory / theme_id / ROWS_DIR_NAME).resolve()
    )
    theme = starting.draft(PROBLEM)["theme"]
    assert found["revision"] == (theme and theme["revision"])

    lengthen(starting, 140)
    seen = starting.measured(PROBLEM, line=UNSURE, **draft)
    assert starting.meter.asked[-1][1]["evaluation"]["data"]["source"] == grown
    assert "140" in seen["report"]["lead"]


def test_add_to_undecided_evaluation(refilling: Refilling) -> None:
    """
    テーマに付いていて, 何で測るかがまだ決まっていない問いでも足せることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(refilling)
    problem = undecided_question(refilling)
    drafted = refilling.draft(problem)["draft"]["evaluation"]
    draft = {"evaluation": {**drafted, "metric": ACCURACY}}
    seen = refilling.measured(problem, line=UNSURE, **draft)
    data = gather(refilling)
    body = items_body(refilling, problem, seen, data, **draft)
    found = ask(refilling, problem, body)
    assert (found["added"], len(adder.asked)) == (40, 1)
    theme = refilling.themes()[0]
    rows = ThemeStore(refilling.directory).read_first(problem, theme["id"])
    assert rows is not None and [len(rows.added), looks_of(rows)] == [1, 1]
    # 評価を送らなければ, 測るときと同じ断り方をする
    seen = refilling.measured(problem, line=UNSURE, **draft)
    body = items_body(refilling, problem, seen, gather(refilling, range(5000)))
    ask(refilling, problem, body, 400)


def test_same_request(adding: Choosing) -> None:
    """
    同じ頼みを続けて受けても, 同時に受けても 1 回だけ足し, 足した後に測り直してから同じ
    データを頼むと, 足せる行が無いと返して記録を変えないことを確かめる関数

    Parameters
    ----------
    adding: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(adding)
    adder.seconds = 0.3
    second = walk(adding, None)
    seen = adding.measured(second, line=0.8)
    body = items_body(adding, second, seen, gather(adding), line=0.8)
    with ThreadPoolExecutor(3) as pool:
        found = list(pool.map(lambda _: ask(adding, second, body), range(3)))
    after = shelf(adding)
    # 画面を閉じて返事を受け取れなかった後に, もう一度送る
    found.append(ask(adding, second, body))
    assert found == [found[0]] * 4 and found[0]["added"] == 40
    assert (len(adder.asked), shelf(adding)) == (1, after)
    assert len(adding.themes()[0]["evaluations"]) == 2
    # 別の場所のデータか, 中身の替わったデータか, 別の列なら, 別の頼み
    keyed = {**body, "key_columns": ["member_id"]}
    assert refused(adding, second, keyed, 409) == CHANGED_THEME
    copied = {**body, "data": gather(adding, name="copied")}
    assert refused(adding, second, copied, 409) == CHANGED_THEME
    gather(adding, range(LATER, LATER + 41))
    assert refused(adding, second, body, 409) == CHANGED_THEME
    gather(adding)

    lengthen(adding, 140)
    seen = adding.measured(second, line=0.8)
    body = items_body(adding, second, seen, gather(adding), line=0.8)
    assert refused(adding, second, body) == NOTHING
    found.append(ask(adding, second, body))
    (left,) = found[-1]["left_out"]
    assert (left["name"], left["count"]) == ("repeated", 40)
    counts = [found[-1][name] for name in ("before", "given", "after")]
    assert counts == [140, 40, 140]
    # 列だけを替えた頼みも, 別の頼みとして聞く
    known = len(adder.asked)
    refused(adding, second, {**body, "key_columns": ["member_id"]})
    assert len(adder.asked) == known + 1


def test_changed_before_adding(choosing: Choosing) -> None:
    """
    見ていたテーマか測った結果が替わっていれば, 足さずに 409 にし, 次にすることを伝える
    ことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    for revision in ("0" * 64, None):
        old = {**body, "revision": revision}
        assert refused(choosing, second, old, 409) == CHANGED_THEME
    for number in ("m-0", None):
        other = {**body, "measurement": number}
        assert refused(choosing, second, other, 409) == CHANGED_RESULT
    # 見ていた後に, 学習し直したモデルで推論した
    choosing.results = [brief("good", id="newer")]
    choosing.bundles["newer"], choosing.registered = "b-9", ["b-9"]
    choosing.meter.hits["b-9"] = hits_of(79)
    # 古い画面からの頼みでは, 測りもしない
    known = len(choosing.meter.asked)
    ask(choosing, second, {**body, "revision": "0" * 64}, 409)
    assert len(choosing.meter.asked) == known
    assert ask(choosing, second, body, 409)["detail"] == CHANGED_RESULT
    ask(choosing, "f" * 12, body, 404)
    ask(choosing, second, {**body, "more": 1}, 422)
    assert adder.asked == []


def test_revision_without_theme(starting: Starting) -> None:
    """
    テーマに付いていない問題に, テーマのバージョンを付けて頼むと 409 になることを確かめ
    る関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    draft = {"evaluation": starting.evaluation()}
    seen = starting.first(UNSURE)
    data = gather(starting)
    body = items_body(starting, PROBLEM, seen, data, **draft)
    old = {**body, "revision": "0" * 64}
    assert refused(starting, PROBLEM, old, 409) == CHANGED_THEME
    # 足すデータが読めない
    gone = {**body, "data": {"source": "/none/later.csv"}}
    assert refused(starting, PROBLEM, gone) == NO_SOURCE
    assert adder.asked == []


def test_unmeasured_items(choosing: Choosing) -> None:
    """
    測れていなければ, 測れない理由と一緒に断ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    second = walk(choosing, None)
    choosing.meter.refusal = HTTPException(400, "読めない列があります。")
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    reason = refused(choosing, second, body)
    assert reason == NOT_MEASURED.format(seen["reason"])
    assert seen["items"]["reason"] == reason
    assert adder.asked == []


def test_decided_items(starting: Starting) -> None:
    """
    言い切れている答えには足せないが, 学習し直して外れた行だけは, 同じデータから足し直せ
    て, 知らせが消え, 回数は増えることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    draft: dict[str, Any] = {
        "evaluation": starting.evaluation(),
        "line": SURE,
    }
    seen = starting.first(**draft)
    assert seen["undecided"] is None
    data = gather(starting)
    body = items_body(starting, PROBLEM, seen, data, **draft)
    assert refused(starting, PROBLEM, body) == DECIDED
    assert seen["items"] == {"reason": DECIDED, "left": [], "notes": []}
    assert adder.asked == []

    unsure = {**draft, "line": UNSURE}
    seen = starting.first(**unsure)
    body = items_body(starting, PROBLEM, seen, data, **unsure)
    ask(starting, PROBLEM, {**body, "key_columns": ["member_id"]})
    starting.retrain(1)
    seen = starting.first(**draft)
    assert seen["report"]["detail"] == left_note(40)
    digest = seen["items"]["left"][0].pop("digest")
    assert digest == data_digest(data["source"], data["options"])
    left = LEFT_AGAIN.format(40, "later.csv") + LEFT_LEARN
    kept = {"data": {**data, "loader": None}, "key_columns": ["member_id"]}
    assert seen["items"] == {
        "reason": DECIDED + left,
        "left": [{**kept, "count": 40}],
        "notes": [],
    }
    # 行を継ぎ足したデータは, 結果を見てから選んだ行が入るので足せない
    more = gather(starting, range(LATER, LATER + 50), "more")
    body = items_body(starting, PROBLEM, seen, more, **draft)
    assert refused(starting, PROBLEM, body) == DECIDED + left
    # 別の場所に置いた, 同じ中身のデータは足し直せる
    same = {**kept, "data": gather(starting, name="same")}
    found = ask(starting, PROBLEM, {**body, **same})
    assert (found["added"], found["reason"]) == (40, None)
    rows = ThemeStore(starting.directory).read_first(PROBLEM)
    assert rows is not None and missing_of(rows) == [0]
    lengthen(starting, 140)
    seen = starting.first(**draft)
    assert seen["report"]["detail"] is None
    assert seen["fixed"] == [looked(2)]
    assert seen["items"]["left"] == []


def test_describe_items(choosing: Choosing) -> None:
    """
    「どうなっているか」の問いでは, いつでも確定できるので足さないことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    second = walk(choosing, None)
    seen = choosing.measured(second, kind="describe")
    asked = {"kind": "describe", "line": None}
    body = items_body(choosing, second, seen, gather(choosing), **asked)
    assert refused(choosing, second, body) == seen["items"]["reason"]
    assert adder.asked == []


@pytest.mark.parametrize("place", ["first", "again", "theme", "back"])
@pytest.mark.parametrize("held", [True, False])
def test_clear_missing(starting: Starting, place: str, held: bool) -> None:
    """
    外れた行を足し直そうとして, もう全てあれば知らせを消し, 同じ人の行があるなどで足せな
    ければ消さないことを, 記録のある所ごとに確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    place: str
        外れた記録のある所
    held: bool
        推論の段階が, 全ての行がもうあると返すか

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    draft: dict[str, Any] = {}
    if place == "first":
        draft = {"evaluation": starting.evaluation()}
    else:
        settle_first(starting, SURE)

    def add(numbers: range) -> dict[str, Any]:
        seen = starting.measured(PROBLEM, line=UNSURE, **draft)
        data = gather(starting, numbers)
        body = items_body(starting, PROBLEM, seen, data, **draft)
        return ask(starting, PROBLEM, body)

    if place == "back":
        # 取り直した行に足してから, 元の取り分け方に戻る
        starting.retrain(1)
        add(GATHERED)
        starting.retrain(0)
    else:
        add(GATHERED)
        starting.retrain(1)
    seen = starting.measured(PROBLEM, line=SURE, **draft)
    if place == "theme":
        starting.settle("good", seen, goes=False, line=SURE)
        seen = starting.measured(PROBLEM, line=SURE)
    limit = left_note(40, LEFT_LIMIT)
    assert limit in seen["fixed"]
    kinds = (
        ("repeated", "rest", "learned") if held else ("repeated", "grouped")
    )
    adder.extra = {
        "reason": NOTHING,
        "left_out": dict.fromkeys(kinds, 40 // len(kinds)),
        "given": 40 // len(kinds) * len(kinds),
    }
    data = gather(starting)
    sure = {**draft, "line": SURE}
    # 言い切れていても頼める
    body = items_body(starting, PROBLEM, seen, data, **sure)
    themes = starting.themes()
    found = ask(starting, PROBLEM, body)
    assert found["reason"] == NOTHING + (CLEARED if held else "")
    assert (found["added"], found["after"]) == (0, 100)
    again = starting.measured(PROBLEM, line=SURE, **draft)
    assert (limit in again["fixed"]) is not held
    # 回数は減らない
    assert looked(1) in again["fixed"]
    assert again["items"]["left"] == ([] if held else seen["items"]["left"])
    theme = starting.draft(PROBLEM)["theme"]
    assert found["revision"] == (theme and theme["revision"])
    if not held or place != "theme":
        assert starting.themes() == themes
    # もう知らせが無ければ, 言い切れている答えには足せない
    if held:
        body = items_body(starting, PROBLEM, again, data, **sure)
        assert refused(starting, PROBLEM, body) == DECIDED


def test_clear_unwritten(
    starting: Starting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    知らせを消せなければ, 消したとは伝えないことを確かめる関数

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
    adder = with_adder(starting)
    draft = {"evaluation": starting.evaluation()}
    seen = starting.first(UNSURE)
    data = gather(starting)
    ask(starting, PROBLEM, items_body(starting, PROBLEM, seen, data, **draft))
    starting.retrain(1)
    seen = starting.first(SURE)
    adder.extra = {"reason": NOTHING, "left_out": {"repeated": 40}}

    def fail(*_: Any) -> None:
        raise OSError("ディスクがいっぱい")

    monkeypatch.setattr(ThemeStore, "write_first", fail)
    sure = {**draft, "line": SURE}
    body = items_body(starting, PROBLEM, seen, data, **sure)
    assert refused(starting, PROBLEM, body) == NOTHING


def test_lost_models(choosing: Choosing) -> None:
    """
    学習に使った行を見分けられないモデルが 1 つでもあれば, どのモデルのことかと直し方を
    伝え, 推論の段階に頼まないことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    evaluation = attached_of(choosing, second)[0].evaluations[0]
    made, data = evaluation.set_aside, evaluation.data
    assert made is not None and data is not None
    held = choosing.problems[second]["data"]["source"]

    def without(source: str) -> str:
        kept = Path(source).read_bytes()
        Path(source).write_bytes(kept + b"9,9,9\n")
        reason = refused(choosing, second, body)
        Path(source).write_bytes(kept)
        return reason

    # 取り分けた残りの行と, 今の評価の行が書き換わった
    assert without(made.rest.source) == LOST_REST + POINT_AGAIN
    assert without(data.source) == LOST_EVALUATION + POINT_AGAIN
    # この問題のデータが消えた
    Path(held).rename(f"{held}.bak")
    reason = refused(choosing, second, body)
    assert reason == LOST_DATA.format(PLACES["this"])
    Path(f"{held}.bak").rename(held)
    assert adder.asked == []

    # 前のモデルの推論パッケージが分からない
    choosing.bundles["result-1"] = ""
    choosing.measured(second, line=0.8)
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    name = PLACES["previous"]
    lost = (LOST_BUNDLE + REMAKE_THAT).format(name, name)
    assert refused(choosing, second, body) == lost


def test_same_models(choosing: Choosing) -> None:
    """
    2 つの問題のモデルが, 同じ推論パッケージで同じデータから学習していれば, 1 つだけ渡
    し, 記録には両方を残すことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    second = walk(choosing, None)
    choosing.bundles, choosing.registered = {}, ["b-1"]
    seen = choosing.measured(second, line=UNSURE)
    body = items_body(choosing, second, seen, gather(choosing))
    assert ask(choosing, second, body)["added"] == 40
    assert [item["bundle"] for item in adder.asked[0]["models"]] == ["b-1"]
    (record,) = choosing.themes()[0]["evaluations"][1]["added"]
    kept = [(item["problem"], item["bundle"]) for item in record["models"]]
    assert kept == [(second, "b-1"), (PROBLEM, "b-1")]


def test_three_models(adding: Choosing) -> None:
    """
    評価の行を取り分けた問題が, 比べる相手でも今の問題でもなければ, そのモデルも残りの行
    と一緒に渡すことと, そのモデルが無いときの決まりを確かめる関数

    Parameters
    ----------
    adding: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(adding)
    third = walk(adding, None, None)
    adding.meter.hits["b-3"] = hits_of(60)
    if isinstance(adding, Sorting):
        adding.meter.right["b-3"] = 60
    seen = adding.measured(third, line=UNSURE)
    body = items_body(adding, third, seen, gather(adding))
    second = [
        item["problem"]["id"] for item in adding.themes()[0]["questions"]
    ][1]
    # 1 つ目の問題のデータが変わっても, 取り分けた残りの行があれば足せる
    found = ask(adding, third, body)
    assert found["added"] == 40
    (sent,) = adder.asked
    assert [item["bundle"] for item in sent["models"]] == ["b-3", "b-2", "b-1"]
    (evaluation, grown) = adding.themes()[0]["evaluations"]
    rest = evaluation["set_aside"]["rest"]["source"]
    assert [item["source"] for item in sent["models"]] == [
        adding.problems[third]["data"]["source"],
        adding.problems[second]["data"]["source"],
        rest,
    ]
    problems = [item["problem"] for item in grown["added"][0]["models"]]
    assert problems == [third, second, PROBLEM]


def test_lost_divider(choosing: Choosing) -> None:
    """
    評価の行を取り分けた問題のモデルが無いとき, 残りの行と照らせるモデルがほかにあれば足
    し, 無ければ, 次にすることを伝えて断ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    third = walk(choosing, None, None)
    second = choosing.themes()[0]["questions"][1]["problem"]["id"]
    choosing.meter.hits["b-3"] = hits_of(60)
    del choosing.problems[PROBLEM]
    seen = choosing.measured(third, line=UNSURE)
    header = read_table(choosing.problems[third]["data"]["source"])[0]
    later = choosing.directory.parent / "later.csv"
    rows = [
        [later_value(name, number) for name in header] for number in GATHERED
    ]
    write_rows(later, [header, *rows])
    data = {"source": str(later), "options": {"sep": ","}}
    body = items_body(choosing, third, seen, data)

    # どちらの問題のデータも, 残りの行と違うものに替わっている
    kept = {}
    for problem in (second, third):
        source = Path(choosing.problems[problem]["data"]["source"])
        kept[source] = source.read_bytes()
        source.write_bytes(kept[source].replace(b"\n", b"\r\n"))
    seen = choosing.measured(third, line=UNSURE)
    body["measurement"] = seen["measurement"]
    reason = refused(choosing, third, body)
    lost = LOST_MODEL.format(PLACES["divider"]) + POINT_AGAIN
    assert (reason, adder.asked) == (lost, [])
    for source, content in kept.items():
        source.write_bytes(content)
    seen = choosing.measured(third, line=UNSURE)
    body["measurement"] = seen["measurement"]
    assert ask(choosing, third, body)["added"] == 40
    bundles = [item["bundle"] for item in adder.asked[0]["models"]]
    assert bundles == ["b-3", "b-2"]


@pytest.fixture
def lining(tmp_path: Path) -> Iterator[Lining]:
    """
    一時ディレクトリを保存場所にした, 同じ問題でモデルをいくつも作る人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    lining: Lining
        利用者
    """
    lining = Lining(tmp_path / "studio" / "themes")
    with lining.client:
        yield lining


# 推論の段階が, 渡したデータと学習の記録が合わないモデルに返す文
UNSEEN = (
    "モデル「予測」が学習に使った行を確かめられません。渡したデータ (base_rest.csv) は、"
    "学習のときのものから変わっています。学習のときのままのデータを選んでください。"
)


def test_every_candidate(lining: Lining) -> None:
    """
    同じ問題で作ったモデルを, 選んでいないものも全て渡し, 選んだモデルか前のモデルが確か
    められなければ, 事実と次にすることだけを伝えて断ることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(lining)
    problem = lining.start()
    results = lining.build(problem, *map(hits_of, (60, 62, 61)))
    lining.solved = problem
    lining.registered = ["b-1", *lining.bundles.values()]
    asked = {"line": 0.62, "chosen": results[1]}
    seen = lining.measured(problem, **asked)
    assert (seen["undecided"] is None, seen["items"]["reason"]) == (
        False,
        None,
    )
    body = items_body(lining, problem, seen, gather(lining), **asked)
    # 選んだモデル
    chosen = f"n-{results[1]}"
    adder.unsure = {chosen: UNSEEN}
    lost = OTHER_TRAINED.format(MODELS["this"], PLACES["this"]) + LEARN_THIS
    assert refused(lining, problem, body) == lost
    models = [item["bundle"] for item in adder.asked[-1]["models"]]
    others = [f"n-{name}" for name in (results[2], results[0])]
    assert models == [chosen, *others, "b-1"]
    # 前のモデルは, 取り分けた後に学習し直している. 選んだモデルと同じ推論パッケージで
    # はないので, 選んでいない候補のように外さない
    adder.unsure = {"b-1": UNSEEN}
    lost = OTHER_SPLIT.format(MODELS["previous"]) + TAKE_AGAIN
    assert refused(lining, problem, body) == lost
    assert len(adder.asked) == 2
    # 知らない番号と, 1 つのモデルのことでない理由は, 文のまま出す
    adder.unsure = {}
    for number in (4, None, -1):
        adder.extra = {"reason": UNSEEN, "reason_model": number}
        assert refused(lining, problem, body) == UNSEEN
    adder.extra = {}
    assert ask(lining, problem, body)["added"] == 40
    (theme,) = lining.themes()
    (record,) = theme["evaluations"][1]["added"]
    kept = [item["result"] for item in record["models"]]
    assert kept[:3] == [results[1], results[2], results[0]]


def test_apart_candidates(lining: Lining) -> None:
    """
    初めから比べる相手に入れないのは, 今の評価の行を学習に使っているので並べて比べられな
    い候補だけで, 選んだモデルと同じ行で比べられる候補と, 別の理由で並ばない候補は, 確か
    めてもらうことを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(lining)
    problem = lining.start()
    # 1 つ目と選んだモデルは同じ 10 行, 3 つ目は別の 10 行を学習に使っている
    same: Hits = [*[None] * 10, *hits_of(62)[10:]]
    other: Hits = [*hits_of(62)[:-10], *[None] * 10]
    results = lining.build(problem, same, hits_of(62), other, same)
    lining.solved = problem
    lining.registered = ["b-1", *lining.bundles.values()]
    asked = {"line": 0.6, "chosen": results[3]}
    seen = lining.measured(problem, **asked)
    left = {item["result"] for item in seen["lineup"]["left"]}
    assert left == {results[1], results[2]}
    assert seen["undecided"] and seen["items"]["reason"] is None
    # 外す候補を, 足す前と後に, 画面に並べた名前で伝える
    name = next(
        item["name"]
        for item in seen["lineup"]["left"]
        if item["result"] == results[2]
    )
    before, after = [
        models_note(words, [name], ROWS)
        for words in (LEAVES_MODELS, LEFT_MODELS)
    ]
    assert seen["items"]["notes"] == before
    body = items_body(lining, problem, seen, gather(lining), **asked)
    adder.extra = {"notes": [NOTE]}
    found = ask(lining, problem, body)
    assert (found["added"], found["notes"]) == (40, [NOTE, *after])
    # 同じ頼みをもう一度受けても, 同じことを伝える
    again = ask(lining, problem, body)
    assert {**again, "revision": None} == {**found, "revision": None}
    (sent,) = adder.asked
    bundles = [item["bundle"] for item in sent["models"]]
    names = [f"n-{results[number]}" for number in (3, 1, 0)]
    assert bundles == [*names, "b-1"]
    # 確かめたモデルとして残すのは, 確かめたものだけ
    (record,) = lining.themes()[0]["evaluations"][1]["added"]
    assert [item["bundle"] for item in record["models"]] == bundles
    assert (record["unchecked"], record["notes"]) == ([name], [NOTE])
    # 行の知らせではないので, 答えの限界には残さない
    lengthen(lining, 140)
    seen = lining.measured(problem, **asked)
    assert NOTE in seen["fixed"]
    assert not any(f"「{name}」" in note for note in seen["fixed"])


def split_by(user: Any, bundle: str, method: Optional[str]) -> None:
    """
    推論パッケージの中に, 学習に使ったデータセットの分け方の記録を書く関数

    Parameters
    ----------
    user: Any
        利用者
    bundle: str
        推論パッケージの識別子
    method: Optional[str]
        分け方の名前. None なら, 分け方の無い記録

    Returns
    ----------
    None
    """
    package = user.directory.parent / "packages" / bundle
    (package / "dataset").mkdir(parents=True, exist_ok=True)
    split: dict[str, Any] = {"method": method, "column": "member_id"}
    recipe: dict[str, Any] = {"split": split} if method else {"steps": []}
    content = yaml.safe_dump(recipe)
    (package / "dataset" / RECIPE_FILE).write_text(content, "utf-8")
    user.packages[bundle] = package


@pytest.mark.parametrize("keys", [["churned"], []])
def test_unseen_candidate(lining: Lining, keys: list[str]) -> None:
    """
    足すときに外した候補を後で選ぶと, 評価の行を学習に使っていれば, 足した行に同じ人の行
    があるかもしれないと伝えて使ってよいとは言わず, 評価の行を学習に使っていない新しいモ
    デルは, 今までどおり測ることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者
    keys: list[str]
        足すときに選んだ, 同じ人や物を表す列

    Returns
    ----------
    None
    """
    with_adder(lining)
    problem = lining.start()
    models = [[*[None] * 10, *hits_of(62)[10:]], hits_of(62), hits_of(62)]
    results = lining.build(problem, *models)
    lining.solved = problem
    lining.registered = ["b-1", *lining.bundles.values()]
    asked = {"line": 0.6, "chosen": results[1]}
    seen = lining.measured(problem, **asked)
    body = items_body(lining, problem, seen, gather(lining), **asked)
    assert ask(lining, problem, {**body, "key_columns": keys})["added"] == 40
    # 足した後に, 同じ分け方で学習したモデル
    made = lining.build(problem, *models, hits_of(62))
    assert made[:3] == results
    lining.registered = ["b-1", *lining.bundles.values()]
    # 言い切れる線に, 簡単なやり方は届かない
    lining.meter.hits["simple"] = hits_of(10)
    lengthen(lining, 140)
    note = worded(UNSEEN_PEOPLE, ROWS)
    # 前からある候補なので, 新しいモデルとは呼ばない
    assert "新しいモデル" not in note

    def told(number: int) -> bool:
        found = lining.measured(problem, line=0.4, chosen=made[number])
        notes = found["report"]["notes"]
        assert (note in notes) == (NOT_CHECKED in notes)
        verdict = "unclear" if note in notes else "good"
        assert found["draft"]["verdict"] == verdict
        return note in notes

    # 学習に使った行の無いモデルは, 足すときに確かめていなくても測れる
    assert [told(number) for number in (1, 2, 3)] == [False] * 3
    # 同じ人や物を表す列があるかが分からない
    assert told(0)
    names = [f"n-{name}" for name in made[:3]]
    for name in (*names, "b-1"):
        split_by(lining, name, "random")
    assert told(0) == bool(keys)
    # 確かめなかったモデルか, 足すときに確かめたモデルが, まとまりで分けている
    for name in names[:2]:
        for method in ("group", "stratified_group", None):
            split_by(lining, name, method)
            assert told(0) and not told(3)
        split_by(lining, name, "stratified")
        assert told(0) == bool(keys)
    # 足すときに確かめたモデルは, 学習に使った行があっても疑わない
    (record,) = lining.themes()[0]["evaluations"][1]["added"]
    tracing = Tracing(cast(Any, None), cast(Any, None))
    checked = tracing.shares_people(
        [Added.model_validate(record)],
        Model(problem, results[1]),
        lining.bundles[results[1]],
        {"left_out": {"learned": 10}},
    )
    assert not asyncio.run(checked)


@pytest.mark.parametrize("who", ["previous", "own"])
def test_unseen_remade(refilling: Refilling, who: str) -> None:
    """
    足した後に, 評価の行を取り分けた問題で別の分け方で学習し直したモデルは, 前のモデルと
    して比べても, その問いで測っても, 評価の行を学習に使っていれば, 確かめられないと伝え
    ることを確かめる関数

    Parameters
    ----------
    refilling: Refilling
        利用者
    who: str
        学習し直したモデルを, 後の問いの前のモデルとして測るか, 1 つ目の問いで測るか

    Returns
    ----------
    None
    """
    with_adder(refilling)
    if who == "previous":
        problem = walk(refilling, None)
    else:
        problem = PROBLEM
        refilling.go(problem, None, next_question=None)
    line = 0.8 if who == "previous" else UNSURE
    seen = refilling.measured(problem, line=line)
    data = gather(refilling)
    body = items_body(refilling, problem, seen, data, line=line)
    found = ask(refilling, problem, {**body, "key_columns": ["churned"]})
    assert found["added"] == 40
    if who == "own":
        # 後の問いがあれば, 1 つ目の問いで学習し直しても行を取り直さない
        refilling.ready(refilling.go(problem, None))
    refilling.solved = PROBLEM
    refilling.results = [
        brief("good", id="again", created_at="2999-01-01T00:00:00Z")
    ]
    refilling.bundles["again"], refilling.turns["b-5"] = "b-5", 0
    refilling.meter.hits["b-5"] = refilling.meter.hits["b-1"]
    if who == "previous":
        refilling.go(PROBLEM, None, answer="学習し直した", next_question=None)
        refilling.show(2)
    lengthen(refilling, 140)
    plain = refilling.meter.hits["b-5"]
    note = worded(
        UNCHECKED_PREVIOUS if who == "previous" else UNSEEN_PEOPLE, ROWS
    )
    for learned in (0, 10):
        hits = [*[None] * learned, *plain[learned:]]
        refilling.meter.hits["b-5"] = hits
        found = refilling.measured(problem, line=SURE)
        assert (note in found["report"]["notes"]) == bool(learned)


def test_unsure_candidates(lining: Lining) -> None:
    """
    推論の段階が確かめられないと返した候補は, 1 つずつ外してもう一度頼み, 残りの行と照ら
    せるモデルが無くなるなら外さずに断ることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(lining)
    problem = lining.start()
    results = lining.build(problem, *map(hits_of, (60, 62, 61)))
    lining.solved = problem
    lining.registered = ["b-1", *lining.bundles.values()]
    asked = {"line": 0.62, "chosen": results[1]}
    seen = lining.measured(problem, **asked)
    body = items_body(lining, problem, seen, gather(lining), **asked)
    first, chosen, last = [f"n-{name}" for name in results]

    # 推論パッケージの登録だけが消えている候補は, 断る文の代わりに 404 で分かる
    adder.refusal = HTTPException(404, "推論パッケージがありません。")
    lining.gone = {chosen}
    lost = (LOST_BUNDLE + REMAKE_THIS).format(PLACES["this"])
    assert refused(lining, problem, body) == lost
    lining.gone, adder.refusal = set(), None

    adder.asked = []
    adder.unsure = {first: UNSEEN, last: "学習に使った行の記録がありません。"}
    # 頼むまで分からない
    assert seen["items"]["notes"] == []
    found = ask(lining, problem, body)
    names = [RUNS[f"a{number:011}"] for number in (3, 1)]
    assert found["notes"] == models_note(LEFT_MODELS, names, ROWS)
    sent = [[item["bundle"] for item in one["models"]] for one in adder.asked]
    assert sent == [
        [chosen, last, first, "b-1"],
        [chosen, first, "b-1"],
        [chosen, "b-1"],
    ]
    (record,) = lining.themes()[0]["evaluations"][1]["added"]
    assert [item["bundle"] for item in record["models"]] == [chosen, "b-1"]


def test_hidden_candidates(lining: Lining) -> None:
    """
    並べる数の上限を超えて画面に出ていない候補を外しても, 名前と時刻で伝え, 多ければ残り
    の数だけを書くことを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(lining)
    problem = lining.start()
    results = lining.build(problem, *[hits_of(62)] * (MAX_MODELS + 2))
    # 選んだモデルと同じ名前の候補は, 画面と同じように時刻で見分ける
    lining.names[f"a{len(results):011}"] = RUNS["a00000000003"]
    lining.solved = problem
    lining.registered = ["b-1", *lining.bundles.values()]
    asked = {"line": 0.62, "chosen": results[-1]}
    seen = lining.measured(problem, **asked)
    assert seen["lineup"]["more"] == 2
    shown = {item["result"]: item["name"] for item in seen["lineup"]["rows"]}
    adder.unsure = {f"n-{name}": UNSEEN for name in results[:3]}
    body = items_body(lining, problem, seen, gather(lining), **asked)
    found = ask(lining, problem, body)
    (record,) = lining.themes()[0]["evaluations"][1]["added"]
    # 新しい順. 1 つ目だけが並んでいて, 残りは並べるときと同じ呼び方にする
    names = [shown[results[2]], RUNS["a00000000002"], RUNS["a00000000001"]]
    assert names[0].startswith(f"{RUNS['a00000000003']} ")
    assert record["unchecked"] == names
    assert found["notes"] == models_note(LEFT_MODELS, names, ROWS)


@pytest.mark.parametrize("status", [400, 404])
def test_refused_candidates(lining: Lining, status: int) -> None:
    """
    推論の段階が, 候補のことでエラーを返しても, その候補を外してもう一度頼むことを確か
    める関数

    Parameters
    ----------
    lining: Lining
        利用者
    status: int
        読めない推論パッケージと伝えるか (400), 登録が消えているか (404)

    Returns
    ----------
    None
    """
    adder = with_adder(lining)
    problem = lining.start()
    results = lining.build(problem, *map(hits_of, (60, 62)))
    lining.solved = problem
    lining.registered = ["b-1", *lining.bundles.values()]
    asked = {"line": 0.62, "chosen": results[1]}
    seen = lining.measured(problem, **asked)
    body = items_body(lining, problem, seen, gather(lining), **asked)
    spare, chosen = [f"n-{name}" for name in results]
    lining.titles = {spare: "浅い木", chosen: "深い木", "b-1": "予測"}
    adder.unsure = {
        spare: HTTPException(status, "モデル「浅い木」を読めません。")
    }
    if status == 404:
        lining.gone = {spare}
    assert ask(lining, problem, body)["added"] == 40
    sent = [[item["bundle"] for item in one["models"]] for one in adder.asked]
    assert sent == [[chosen, spare, "b-1"], [chosen, "b-1"]]


def test_without_model() -> None:
    """
    外せるのは, 選んでいない候補と評価の行を取り分けた問題のモデルだけで, 残りの行と照ら
    せるモデルが 1 つも無くなるなら外さず, 必ず確かめるモデルと同じ候補は, まとめても必ず
    確かめることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """

    def model(
        bundle: str, place: str, digest: str = "rest", other: bool = False
    ) -> Compared:
        data = EvaluationData(source=f"/data/{digest}.csv")
        return Compared("p", bundle, bundle, data, digest, place, other)

    chosen, spare = model("b-1", "this"), model("b-2", "this", other=True)
    previous = model("b-3", "previous", "old")
    divider = model("b-4", "divider")
    models = [chosen, spare, previous, divider]
    assert without_model(models, spare, "rest") == [chosen, previous, divider]
    assert without_model(models, divider, "rest") == [chosen, spare, previous]
    for item in (chosen, previous):
        assert without_model(models, item, "rest") is None
    # 残りの行を渡しているのが, 外すモデルだけ
    apart = chosen._replace(digest="new")
    assert without_model([apart, previous, divider], divider, "rest") is None

    same = chosen._replace(result="again", other=True)
    for order in ([chosen, same], [same, chosen]):
        assert distinct_models(order) == [chosen]


def test_other_split(starting: Starting) -> None:
    """
    選んだモデルが, 今の評価とは違う分け方で学習したものなら, 推論の段階に頼む前に, どの
    モデルのことかと次にすることを伝え, 画面にも同じ文を先に出すことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    settle_first(starting, SURE)
    starting.meter.hits["b-1"] = [*[None] * 10, *hits_of(70)[10:]]
    seen = starting.measured(PROBLEM, line=UNSURE)
    assert seen["undecided"] is not None
    reason = OTHER_SPLIT.format(MODELS["this"]) + LEARN_THIS
    assert seen["items"]["reason"] == reason
    body = items_body(starting, PROBLEM, seen, gather(starting))
    assert refused(starting, PROBLEM, body) == reason
    assert adder.asked == []


def test_other_data_of_previous(choosing: Choosing) -> None:
    """
    前のモデルが評価の行を学習に使っていても, 評価の行を取り分けた問題のものでなければ,
    頼む前には断らないことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    with_adder(choosing)
    third = walk(choosing, None, None)
    choosing.meter.hits["b-3"] = hits_of(60)
    choosing.meter.hits["b-2"] = [*[None] * 10, *hits_of(60)[10:]]
    seen = choosing.measured(third, line=UNSURE)
    assert seen["undecided"] and seen["items"]["reason"] is None
    body = items_body(choosing, third, seen, gather(choosing))
    assert ask(choosing, third, body)["added"] == 40


def test_other_split_of_previous(choosing: Choosing) -> None:
    """
    前のモデルが, 今の評価とは違う分け方で学習したものなら, 推論の段階に頼む前に断り, 評
    価の行を取り分けた問題のものでなければ, 頼んで確かめてもらうことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    second = walk(choosing, None)
    hits = {name: choosing.meter.hits[name] for name in ("b-1", "b-2")}

    def learn(name: str) -> dict[str, Any]:
        trained = [*[None] * 10, *hits[name][10:]]
        choosing.meter.hits.update({**hits, name: trained})
        seen = choosing.measured(second, line=0.8)
        assert seen["undecided"] is not None
        return dict(seen)

    seen = learn("b-1")
    reason = OTHER_SPLIT.format(MODELS["previous"]) + TAKE_AGAIN
    assert seen["items"]["reason"] == reason
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    assert refused(choosing, second, body) == reason
    assert adder.asked == []

    # 選んだモデルは, 評価の行を取り分けた問題とは別の問題のもの. その学習に渡したデー
    # タと照らせばよい
    seen = learn("b-2")
    assert seen["items"]["reason"] is None
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    assert ask(choosing, second, body)["added"] == 40


def test_new_choice(starting: Starting) -> None:
    """
    まだ言い切れない間は, 前に足して外れた行のあるデータでも, 違う列で選んで足せることを
    確かめる関数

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
    data = gather(starting)
    body = items_body(starting, PROBLEM, starting.first(UNSURE), data, **draft)
    ask(starting, PROBLEM, {**body, "key_columns": ["member_id"]})
    starting.retrain(1)
    seen = starting.first(UNSURE)
    assert seen["items"]["left"] and seen["items"]["reason"] is None
    body = items_body(starting, PROBLEM, seen, data, **draft)
    assert ask(starting, PROBLEM, body)["added"] == 40


@pytest.mark.parametrize("keys", [["member_id"], []])
def test_other_choice(starting: Starting, keys: list[str]) -> None:
    """
    言い切れた後に外れた行を足し直せるのは, 足したときと同じ列と同じ読み方で選んだときだ
    けで, 違えば, 推論の段階に頼まずに, 足したときの選び方を伝えることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    keys: list[str]
        足したときに選んだ, 同じ人や物を表す列

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    draft = {"evaluation": starting.evaluation()}
    data = gather(starting)
    body = items_body(starting, PROBLEM, starting.first(UNSURE), data, **draft)
    chosen = [*keys, "age"]
    ask(starting, PROBLEM, {**body, "key_columns": chosen})
    starting.retrain(1)
    seen = starting.first(SURE)
    (left,) = seen["items"]["left"]
    assert (left["key_columns"], left["count"]) == (chosen, 40)
    sure = {**draft, "line": SURE}
    body = items_body(starting, PROBLEM, seen, data, **sure)
    adder.asked = []
    told = OTHER_CHOICE + KEYS_BEFORE.format("、".join(chosen))
    for other in ([], ["age", "city"], ["member_id", "age", "city"]):
        found = refused(starting, PROBLEM, {**body, "key_columns": other})
        assert found == told
    # 違う読み方で読むと, 列が同じでも別の行になる
    changed = {**data, "options": {**data["options"], "encoding": "cp932"}}
    other_reading = {**body, "data": changed, "key_columns": chosen}
    reason = refused(starting, PROBLEM, other_reading)
    assert reason == OTHER_CHOICE + OTHER_READING
    assert adder.asked == []
    # 並びだけが違うものと, 画面に返したものは, 同じ選び方
    again = {"data": left["data"], "key_columns": [*reversed(chosen)]}
    assert ask(starting, PROBLEM, {**body, **again})["added"] == 40


def test_refusals(choosing: Choosing) -> None:
    """
    推論の段階が断ったときと答えなかったときに, 起きたことと次にすることを画面の文で返し,
    英語の文を出さないことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    # 行を足す API の無い版の ML-Provide
    assert refused(choosing, second, body) == OLD_PROVIDER
    adder = with_adder(choosing)
    adder.refusal = HTTPException(405, "Method Not Allowed")
    assert refused(choosing, second, body) == OLD_PROVIDER
    # 推論パッケージの登録だけが消えている
    adder.refusal = HTTPException(404, "推論パッケージがありません。")
    choosing.gone = {"b-2"}
    name = PLACES["this"]
    lost = (LOST_BUNDLE + REMAKE_THIS).format(name)
    assert refused(choosing, second, body) == lost
    choosing.gone = {"b-1"}
    name = PLACES["previous"]
    lost = (LOST_BUNDLE + REMAKE_THAT).format(name, name)
    assert refused(choosing, second, body) == lost
    choosing.gone = set()

    # 400 の文は人に見せる文なので出し, 直し方を ML-Studio でできることに替える
    adder.refusal = HTTPException(400, "足すデータに列「age」がありません。")
    reason = "足すデータに列「age」がありません。"
    assert refused(choosing, second, body) == reason
    choosing.titles = {"b-1": "解約の予測", "b-2": "新しい予測"}
    told = "モデル「新しい予測」を確かめる所で止まりました。学習し直しました。"
    fix = "学習のときのままのデータを選んでください。"
    adder.refusal = HTTPException(400, told + fix)
    trained = OTHER_TRAINED.format(MODELS["this"], PLACES["this"])
    assert refused(choosing, second, body) == trained + LEARN_THIS
    choosing.titles = dict.fromkeys(("b-1", "b-2"), "解約の予測")
    told = "モデル「解約の予測 (1 つ目)」を確かめる所で止まりました。"
    split = "評価に使う行を取り分け直してください。"
    adder.refusal = HTTPException(400, told + split)
    assert refused(choosing, second, body) == told + SEPARATE_THIS
    # どのモデルのことかが分からない
    adder.refusal = HTTPException(400, "モデル「解約の予測」" + fix)
    assert refused(choosing, second, body) == "モデル「解約の予測」" + fix

    for broken in (HTTPException(500, "Internal"), RuntimeError("落ちた")):
        adder.refusal = broken
        assert refused(choosing, second, body) == UNFINISHED
    adder.refusal = None
    for extra in (
        {"evaluation": {"path": "/none/x.csv", "rows": 1}},
        {"evaluation": None},
        {"given": "多い"},
        {"before": None},
        {"added": 0},
    ):
        adder.extra = extra
        assert refused(choosing, second, body) == UNFINISHED
    # 行の数が合わない返事
    adder.extra = {"given": 41}
    detail = refused(choosing, second, body, 409)
    assert "数が" in detail and "もう一度" in detail


def test_broken_folder(choosing: Choosing) -> None:
    """
    断ったのに書きかけのフォルダが残っていれば, 使う人に直せる理由として出さずに片付ける
    ことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)

    async def write(sent: dict[str, Any]) -> Any:
        place = Path(sent["directory"])
        place.mkdir(parents=True)
        (place / "part.csv").write_text("a")
        raise HTTPException(400, f"{place} に書けません。")

    choosing.adder = write
    assert refused(choosing, second, body) == UNFINISHED


def test_late_items(
    choosing: Choosing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    時間内に終わらなければ, 評価を元のままにしてそのことを伝え, 後から書き終わったフォル
    ダを, 時間が経ってから片付けることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    monkeypatch: pytest.MonkeyPatch
        値を差し替える道具

    Returns
    ----------
    None
    """
    assert ADD_SECONDS == SET_ASIDE_SECONDS
    adder = with_adder(choosing)
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    adder.seconds = 1.0
    monkeypatch.setattr(theme_items, "ADD_SECONDS", 0.1)
    assert refused(choosing, second, body) == LATE
    monkeypatch.undo()
    adder.seconds = 0.0

    # 待つのをやめた後に書き終わったフォルダと, 落ちたときの書きかけ
    left = [
        choosing.directory
        / choosing.themes()[0]["id"]
        / ROWS_DIR_NAME
        / f"{ADDED_PREFIX}{number * 12}"
        for number in ("1", "2")
    ]
    for place in left:
        place.mkdir()
        (place / "x.csv").write_text("a")
    old = time.time() - LEFTOVER_SECONDS - 10
    os.utime(left[0], (old, old))
    kept = {path for path in choosing.places() if path not in left}
    found = ask(choosing, second, body)
    assert found["added"] == 40
    places = set(choosing.places())
    # 前の評価の行と残りの行は消さない
    assert kept < places and [item in places for item in left] == [False, True]


def test_unwritten_record(
    choosing: Choosing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    足した評価を記録できなければ, 書いたフォルダを消して評価を元のままにすることを確かめ
    る関数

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
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)

    def fail(*_: Any) -> None:
        raise OSError("ディスクがいっぱい")

    with monkeypatch.context() as patch:
        patch.setattr(ThemeStore, "add_rows", fail)
        assert refused(choosing, second, body) == UNWRITTEN
    # もう一度頼めば足せる
    assert ask(choosing, second, body)["added"] == 40


def test_changed_while_adding(choosing: Choosing) -> None:
    """
    足している間に, テーマかデータが替わるか, 問題かテーマが消えると, 足さずに, 評価を元
    のままにすることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    data = gather(choosing)
    body = items_body(choosing, second, seen, data, line=0.8)
    source, places = Path(data["source"]), choosing.places()
    first = choosing.question(second)["evaluation"]

    # 足すデータか, 学習に渡したデータが書き換わる
    held = Path(choosing.problems[second]["data"]["source"])
    evaluation = attached_of(choosing, second)[0].evaluations[0]
    assert evaluation.set_aside is not None and evaluation.data is not None
    rest = Path(evaluation.set_aside.rest.source)
    for path in (source, held, rest, Path(evaluation.data.source)):
        kept = path.read_bytes()

        def change(path: Path = path, kept: bytes = kept) -> None:
            path.write_bytes(kept + b"8,8,8\n")

        adder.between = change
        found = ask(choosing, second, body)
        assert (found["reason"], found["added"]) == (CHANGED_DATA, 0)
        path.write_bytes(kept)
        assert choosing.places() == places

    # 足した後に, 問題の設定の段階が答えない
    adder.between = lambda: choosing.fail.add("list")
    api = f"/problems/{second}/evaluation-items"
    reply = choosing.client.post(api, json=body)
    choosing.fail.clear()
    assert reply.status_code == 200, reply.text
    assert (reply.json()["reason"], choosing.places()) == (UNFINISHED, places)

    # 問題が消える
    kept_problem = choosing.problems[second]
    adder.between = lambda: choosing.problems.pop(second)
    assert ask(choosing, second, body, 404)["detail"] == LOST_PROBLEM
    choosing.problems[second] = kept_problem
    assert choosing.places() == places

    # 問いの評価が替わる
    def swap() -> None:
        def edit(record: dict[str, Any]) -> None:
            record["evaluations"][0]["set_aside"]["excluded_rows"] = 7

        choosing.edit_record(edit)

    before = (choosing.directory / choosing.themes()[0]["id"]) / THEME_FILE
    content = before.read_bytes()
    adder.between = swap
    assert ask(choosing, second, body, 409)["detail"] == CHANGED_ROWS
    before.write_bytes(content)
    assert choosing.places() == places
    assert choosing.question(second)["evaluation"] == first

    # テーマが消される
    folder = before.parent
    adder.between = lambda: shutil.rmtree(folder)
    ask(choosing, second, body, 404)
    assert not folder.exists()


def test_changed_while_waiting(choosing: Choosing) -> None:
    """
    次の問題を作っているなどで順番を待つ間に, ほかの画面でテーマが直されていれば, 推論の
    段階に頼まずに 409 にすることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(choosing)
    adder.seconds = 0.5
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    first = items_body(choosing, second, seen, gather(choosing), line=0.8)
    others = gather(choosing, range(3000, 3010), "other")
    found: list[dict[str, Any]] = []
    thread = threading.Thread(
        target=lambda: found.append(ask(choosing, second, first))
    )
    thread.start()
    time.sleep(0.2)
    # 先に頼んだものが足し終わると, テーマのバージョンが変わる
    detail = ask(choosing, second, {**first, "data": others}, 409)["detail"]
    thread.join()
    assert (detail, found[0]["added"]) == (CHANGED_THEME, 40)
    assert len(adder.asked) == 1


def test_changed_before_writing(
    choosing: Choosing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    頼みを受けてから推論の段階に頼むまでの間に, ほかの画面でテーマが直されていれば, 頼ま
    ずに 409 にし, 足している間は行を取り直さないことを確かめる関数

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
    adder = with_adder(choosing)
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    data = gather(choosing)
    goals = iter(("目的 1", "目的 2"))

    def edit() -> None:
        goal = next(goals)
        choosing.edit_record(lambda record: record.update(goal=goal))

    # 前に足したかを見た後と, 測り終えて足し始めるとき
    find_same, extend = Items.find_same, Items.extend

    def find(self: Items, *args: Any) -> Any:
        edit()
        return find_same(self, *args)

    async def start(self: Items, *args: Any) -> Any:
        edit()
        return await extend(self, *args)

    for name, plain in (("find_same", find), ("extend", start)):
        body = items_body(choosing, second, seen, data, line=0.8)
        with monkeypatch.context() as patch:
            patch.setattr(Items, name, plain)
            detail = ask(choosing, second, body, 409)["detail"]
        assert (detail, adder.asked) == (CHANGED_THEME, [])

    locks = []
    lock_of = Firsts.lock_of

    def watched(self: Firsts, *args: Any) -> Any:
        locks.append(lock_of(self, *args))
        return locks[-1]

    held = []
    monkeypatch.setattr(Firsts, "lock_of", watched)
    adder.between = lambda: held.append(locks[-1].locked())
    body = items_body(choosing, second, seen, data, line=0.8)
    assert ask(choosing, second, body)["added"] == 40
    assert held == [True]


def test_changed_first_rows(
    starting: Starting, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    テーマに付いていない問題で, 足し始めるまでに取り分けた行の記録が替わっていれば, 推論
    の段階に頼まずに 409 にすることを確かめる関数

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
    adder = with_adder(starting)
    draft = {"evaluation": starting.evaluation()}
    seen = starting.first(UNSURE)
    data = gather(starting)
    body = items_body(starting, PROBLEM, seen, data, **draft)
    store, extend = ThemeStore(starting.directory), Items.extend

    async def start(self: Items, *args: Any) -> Any:
        rows = store.read_first(PROBLEM)
        assert rows is not None
        made = rows.made.model_copy(update={"excluded_rows": 7})
        store.write_first(rows.model_copy(update={"made": made}), rows)
        return await extend(self, *args)

    monkeypatch.setattr(Items, "extend", start)
    detail = ask(starting, PROBLEM, body, 409)["detail"]
    assert (detail, adder.asked) == (CHANGED_ROWS, [])


def test_add_with_columns(tmp_path: Path) -> None:
    """
    問題のデータに列を足した問いでは, 評価の行を除いたデータに替えてあれば, 列の値を入れ
    た行に足し, 替えていなければ, 替えるように伝えて断ることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    separating = Separating(tmp_path / "studio" / "themes")
    adder = with_adder(separating)
    with separating.client:
        problem = separating.start()
        separating.swap(problem)
        seen = separating.measured(problem, line=0.8)
        body = items_body(
            separating, problem, seen, gather(separating), line=0.8
        )
        assert refused(separating, problem, body) == COLUMNS_FIRST.format(
            ADDED
        )
        assert adder.asked == []
        separating.take(problem)
        seen = separating.measured(problem, line=0.8)
        record = separating.question(problem)["separated"]
        wide = record["evaluation"]["source"]
        header = read_table(wide)[0]
        later = separating.directory.parent / "wide.csv"
        rows = [
            [later_value(name, number) for name in header]
            for number in GATHERED
        ]
        write_rows(later, [header, *rows])
        data = {"source": str(later), "options": {"sep": ","}}
        body = items_body(separating, problem, seen, data, line=0.8)
        found = ask(separating, problem, body)
        assert (found["added"], found["reason"]) == (40, None)
        assert adder.asked[0]["evaluation"] == wide
        assert (
            adder.asked[0]["models"][0]["source"] == (record["rest"]["source"])
            or data_digest(adder.asked[0]["models"][0]["source"])
            == (record["rest_digest"])
        )
        grown = separating.themes()[0]["evaluations"][-1]
        (added,) = grown["added"]
        assert added["base_digest"] == record["evaluation_digest"]
        assert added["evaluation_digest"] == record["set_aside_digest"]
        after = separating.question(problem)["separated"]
        assert after["evaluation"] == grown["data"]


def test_back_items(starting: Starting) -> None:
    """
    取り直した行に足した後で元の取り分け方に戻っていれば, 前の頼みを送り直しても, 足し
    てあるとは返さないことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    settle_first(starting, SURE)
    starting.retrain(1)
    seen = starting.measured(PROBLEM, line=UNSURE)
    body = items_body(starting, PROBLEM, seen, gather(starting))
    done = ask(starting, PROBLEM, body)
    assert done["added"] == 40 and ask(starting, PROBLEM, body) == done
    starting.retrain(0)
    starting.measured(PROBLEM, line=UNSURE)
    detail = ask(starting, PROBLEM, body, 409)["detail"]
    assert (detail, len(adder.asked)) == (CHANGED_RESULT, 1)


def test_lost_first_rest(starting: Starting) -> None:
    """
    取り分け直せる問いで残りの行が変わっていれば, 推論し直すように伝えることを確かめる関
    数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    adder = with_adder(starting)
    draft = {"evaluation": starting.evaluation()}
    seen = starting.first(UNSURE)
    body = items_body(starting, PROBLEM, seen, gather(starting), **draft)
    rows = ThemeStore(starting.directory).read_first(PROBLEM)
    assert rows is not None
    with Path(rows.made.rest.source).open("a") as file:
        file.write("9,9\r\n")
    assert refused(starting, PROBLEM, body) == LOST_REST + INFER_FIRST
    assert adder.asked == []


@pytest.mark.parametrize("own", [False, True])
def test_grouped_images(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, own: bool
) -> None:
    """
    前の問いで取り分けた画像には, 測るときと同じまとまりを付けて足し, 自分で取り分けた画
    像には付けないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具
    own: bool
        評価に使う画像を, 自分で取り分けた問いか

    Returns
    ----------
    None
    """

    async def grouped(problem: str, evaluation: Evaluation) -> Grouped:
        assert evaluation.data is not None
        options = {**(evaluation.data.options or {}), "groups": problem}
        data = evaluation.data.model_copy(update={"options": options})
        return Grouped(data)

    plain = Items.base

    async def base(self: Items, *args: Any) -> Any:
        # 測る代わりのものは, まとまりの付いたデータを読めない
        monkeypatch.setattr(self.measures, "grouped", grouped)
        return await plain(self, *args)

    monkeypatch.setattr(Items, "base", base)

    sorting = Sorting(tmp_path / "studio" / "themes")
    adder = with_adder(sorting)
    with sorting.client:
        draft: dict[str, Any] = {"line": UNSURE}
        problem = PROBLEM
        if own:
            drafted = sorting.draft()["draft"]["evaluation"]
            draft["evaluation"] = {**drafted, "metric": ACCURACY}
        else:
            problem = walk(sorting, None)
            sorting.meter.right["b-2"] = 60
        seen = sorting.measured(problem, **draft)
        body = items_body(sorting, problem, seen, gather(sorting), **draft)
        assert ask(sorting, problem, body)["added"] == 40
    options = adder.asked[0]["evaluation_options"]
    assert options.get("groups") == (None if own else problem)


def test_look_count_kept(choosing: Choosing) -> None:
    """
    問いから問題を外して足す前の評価を選び直すと, 足した評価を消せず, 問題を付け直すと,
    足した回数が残って消せるようになることを確かめる関数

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
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    first = choosing.question(second)["evaluation"]
    ask(choosing, second, body)
    grown = choosing.question(second)["evaluation"]

    def attach(problem: Optional[str], evaluation: str = first) -> None:
        (theme,) = choosing.themes()
        question = theme["questions"][1]
        names = ("text", "kind", "line", "margin", "compare", "premises")
        sent = {
            **{name: question[name] for name in names},
            "evaluation": evaluation,
            "problem": problem,
            "revision": theme["revision"],
        }
        path = f"/themes/{theme['id']}/questions/{question['id']}"
        choosing.call("PUT", path, sent)

    def drop(status: int) -> dict[str, Any]:
        (theme,) = choosing.themes()
        path = f"/themes/{theme['id']}/evaluations/{grown}"
        path += f"?revision={theme['revision']}"
        return dict(choosing.call("DELETE", path, status=status))

    attach(None, grown)
    attach(None)
    assert looks_on(choosing, first) == 0
    assert drop(409)["detail"] == NEEDED_LOOKS
    attach(second)
    assert looks_on(choosing, first) == 1
    drop(200)
    assert LOOKED.format(1) in choosing.draft(second)["fixed"]


@pytest.mark.parametrize("stage", ["gone", "silent"])
def test_look_count_of_gone_problem(choosing: Choosing, stage: str) -> None:
    """
    行を足した問題がもう無ければ評価を消せ, 問題の一覧を読めなければ消さないことを確かめ
    る関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    stage: str
        行を足した問題が消えているか (gone), 一覧を読めないか (silent)

    Returns
    ----------
    None
    """
    with_adder(choosing)
    second = walk(choosing, None)
    seen = choosing.measured(second, line=0.8)
    body = items_body(choosing, second, seen, gather(choosing), line=0.8)
    ask(choosing, second, body)
    (theme,) = choosing.themes()
    question, grown = theme["questions"][1], theme["evaluations"][1]["id"]
    path = f"/themes/{theme['id']}/questions/{question['id']}"
    choosing.call("DELETE", f"{path}?revision={theme['revision']}")
    if stage == "gone":
        del choosing.problems[second]
    revision = choosing.themes()[0]["revision"]
    if stage == "silent":
        choosing.fail.add("list")
    path = f"/themes/{theme['id']}/evaluations/{grown}?revision={revision}"
    status = 200 if stage == "gone" else 409
    found = choosing.call("DELETE", path, status=status)
    choosing.fail.clear()
    count = len(choosing.themes()[0]["evaluations"])
    if stage == "gone":
        assert count == 1
    else:
        assert (found["detail"], count) == (NEEDED_LOOKS, 2)
        assert "その問題を消すと" in found["detail"]
