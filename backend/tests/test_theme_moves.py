"""問題を問いに付け外ししても, 行を足した記録と回数が残ることのテスト"""

import contextlib
import copy
import os
import random
import re
import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_answers import CONCLUSION, PROBLEM, brief
from test_measures import ACCURACY, HELD, sent_evidence
from test_mobile import TOKEN, build_app
from test_theme_added import LATER
from test_theme_choices import Choosing
from test_theme_first import Starting
from test_theme_items import (
    UNSURE,
    ask,
    gather,
    items_body,
    walk,
    with_adder,
)
from test_theme_rows import read_table, write_rows

from ml_studio import theme_moves
from ml_studio.theme_looks import LOOKED
from ml_studio.theme_moves import (
    evaluation_rows,
    link_folder,
    looks_record,
    moved_rows,
)
from ml_studio.theme_records import (
    Added,
    Dropped,
    Evaluation,
    FirstRows,
    looks_of,
)
from ml_studio.theme_store import (
    FIRST_FILE,
    LEFTOVER_SECONDS,
    ROWS_DIR_NAME,
    THEME_FILE,
    UNSAVED,
    ThemeError,
    ThemeStore,
    has_tables,
    held_name,
)

# 画面の文に出る, 測り直した回数
COUNTED = re.compile(r"(\d+) 回ありました")

# 1 度に足す行の数
SOME = 40

# 行を何回足した後でも, 言い切って確定できる線
CLEAR = 0.4

# 操作の順を決める乱数の種と, 1 つの種で行う操作の数. 種は, 続けて行う 2 つの操作の組が
# なるべく多く出るように選んである
SEEDS, STEPS = (5, 8, 11, 21, 34, 69), 14

# 行を取り直した後から始める種
RETAKEN = (1, 9, 13, 15)

# あまり行わない操作
SELDOM = (
    "テーマを作る",
    "ほかのテーマを消す",
    "確定する",
    "評価のデータを替える",
)

# 2 つ目の問いの問題で試す種
FOLLOWED = (6, 18, 29, 54)

# 別のデータから評価用の行を取り分ける, ほかの問題と, そこに足す行の番号の始まり
OTHER, APART = "e" * 12, 50

# 問いを直すときに送り直す項目
KEPT = ("text", "kind", "line", "margin", "compare", "premises")


def records_of(evaluation: Evaluation) -> list[Added]:
    """
    評価に行を足した記録を, 外れたものも合わせて返す関数

    Parameters
    ----------
    evaluation: Evaluation
        評価

    Returns
    ----------
    records: list[Added]
        記録
    """
    dropped = [drop.added for drop in evaluation.dropped]

    return [*evaluation.added, *dropped]


class Moving(Starting):
    """行を足した問題を, 問いに付けたり外したりする人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        # 行を足す問題と, 本当に足した回数と, 作った問いの数
        self.problem, self.count, self.asked_count = PROBLEM, 0, 0
        # 評価のデータを丸ごと替えた回数
        self.replaced = 0
        # 行を足した記録の値から, その行をデータから取り分けた問題への表
        self.origins: dict[str, str] = {}
        self.store = ThemeStore(directory)
        plain = self.meter.result

        def result(name: str, body: dict[str, Any]) -> dict[str, Any]:
            # どのモデルも, 行がいくつあっても, 言い切れない線と同じ割合で当てる
            rows = len(read_table(body["evaluation"]["data"]["source"])) - 1
            share = 6 if name == "simple" else round(UNSURE * 20)
            self.meter.hits[name] = [
                int(index * 7 % 20 < share) for index in range(rows)
            ]
            found: dict[str, Any] = plain(name, body)
            return found

        self.meter.result = result
        with_adder(self)

    def evaluation(self, metric: dict[str, str] = ACCURACY) -> dict[str, Any]:
        """
        書きかけの評価を作る関数

        Parameters
        ----------
        metric: dict[str, str] = ACCURACY
            測る項目

        Returns
        ----------
        evaluation: dict[str, Any]
            下書きの評価に, 測る項目を重ねたもの
        """
        drafted = self.draft(self.problem)["draft"]["evaluation"]

        return {**drafted, "metric": metric}

    def look(self, line: float = UNSURE) -> dict[str, Any]:
        """
        今の状態で測った下書きを読む関数

        Parameters
        ----------
        line: float = UNSURE
            使ってよい線

        Returns
        ----------
        seen: dict[str, Any]
            応答の JSON
        """
        seen = self.measured(self.problem, line=line, **self.choice())

        return seen

    def choice(self) -> dict[str, Any]:
        """
        評価がまだ決まっていないときに送る, 測るものを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        choice: dict[str, Any]
            evaluation. 評価の決まった問いでは空
        """
        placed = self.store.attached(self.problem)
        settled = placed is not None and placed[1].evaluation is not None

        return {} if settled else {"evaluation": self.evaluation()}

    def grow(self) -> dict[str, Any]:
        """
        まだ足していない行を足す関数

        Parameters
        ----------
        None

        Returns
        ----------
        found: dict[str, Any]
            足した結果
        """
        start = LATER + self.count * SOME
        numbers = range(start, start + SOME)
        data = gather(self, numbers, f"later-{self.count}")
        choice = self.choice()
        body = items_body(self, self.problem, self.look(), data, **choice)
        found = ask(self, self.problem, body)
        assert (found["added"], found["reason"]) == (SOME, None)
        self.count += 1
        held = self.store.held_rows(
            self.problem, self.store.attached(self.problem)
        )
        places = [(item.added, item.set_aside) for item in self.evaluations()]
        places += [(held.added, held.made)] if held else []
        for added, made in places:
            if made is not None:
                for item in added:
                    self.origins.setdefault(item.source_digest, made.problem)

        return found

    @contextlib.contextmanager
    def acting(self) -> Iterator[None]:
        """
        別のデータの問題 (OTHER) を使う人として動く間だけ, 問題を替える関数

        Parameters
        ----------
        None

        Yields
        ----------
        None
        """
        kept = self.problem, self.solved, self.results, self.count
        self.problem = self.solved = OTHER
        self.results, self.count = [brief("good", id="res-9")], APART
        try:
            yield
        finally:
            self.problem, self.solved, self.results, self.count = kept

    def neighbor(self) -> str:
        """
        別のデータの問題で答えを確定し, 行を 1 回足した, ほかの問いのあるテーマを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        theme: str
            テーマの識別子
        """
        made = copy.deepcopy(self.problems[PROBLEM])
        names, *rows = read_table(made["data"]["source"])
        source = self.directory.parent / "apart.csv"
        apart = [[str(int(first) + 9000), *rest] for first, *rest in rows]
        write_rows(source, [names, *apart])
        made.update(name="ほかの問題", theme=None)
        made["data"]["source"] = str(source)
        self.problems[OTHER] = made
        self.bundles["res-9"], self.turns["b-9"] = "b-9", 1
        theme = self.make_theme()
        with self.acting():
            self.attach(theme)
            Wandering(self, 0).settle()
            self.grow()

        return theme

    def measures(self) -> bool:
        """
        評価用の行で測って答える状態かを返す関数

        ほかの問題から取り分けた評価を, 人が選んで付けた問いでは, 推論の結果の判定で答える

        Parameters
        ----------
        None

        Returns
        ----------
        measures: bool
            評価が決まっていないか, 決まった評価の行で測れれば True
        """
        measures = bool(self.choice()) or self.draft(self.problem)["measures"]

        return bool(measures)

    def shown(self) -> int:
        """
        画面の文に出る, 行を足して測り直した回数を読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        count: int
            回数. 文が無ければ 0
        """
        if self.measures():
            seen = self.look()
            assert seen["report"] is not None, seen["reason"]
        else:
            seen = self.draft(self.problem)
        found = COUNTED.findall("".join(seen["fixed"]))

        return int(found[0]) if found else 0

    def make_theme(self) -> str:
        """
        問いの無いテーマを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        theme: str
            テーマの識別子
        """
        made = self.call("POST", "/themes", {"goal": "目的"}, 201)

        return str(made["id"])

    def attach(self, theme: str, evaluation: Optional[str] = None) -> str:
        """
        テーマに新しい問いを足して, 問題を付ける関数

        Parameters
        ----------
        theme: str
            テーマの識別子
        evaluation: Optional[str] = None
            問いに使う評価. None なら, まだ決めない

        Returns
        ----------
        question: str
            問いの識別子
        """
        self.asked_count += 1
        asked: dict[str, Any] = {
            "text": f"問い {self.asked_count}",
            "kind": "usable",
            "premises": [],
            "problem": self.problem,
            "evaluation": evaluation,
        }
        path = f"/themes/{theme}/questions"
        made = self.call("POST", path, asked, 201)

        return str(made["questions"][-1]["id"])

    def change(self, theme: str, question: str, **extra: Any) -> None:
        """
        テーマの画面で, 問いを直す関数

        Parameters
        ----------
        theme: str
            テーマの識別子
        question: str
            問いの識別子
        **extra: Any
            替える項目 (evaluation か problem)

        Returns
        ----------
        None
        """
        found: dict[str, Any] = self.call("GET", f"/themes/{theme}")
        (asked,) = [
            item for item in found["questions"] if item["id"] == question
        ]
        sent = {
            **{name: asked[name] for name in KEPT},
            "evaluation": asked["evaluation"],
            "problem": asked["problem"] and asked["problem"]["id"],
            "revision": found["revision"],
            **extra,
        }
        self.call("PUT", f"/themes/{theme}/questions/{question}", sent)

    def confirm(self, theme: str, question: str) -> None:
        """
        テーマの画面で, 測らずに答えを確定する関数

        Parameters
        ----------
        theme: str
            テーマの識別子
        question: str
            問いの識別子

        Returns
        ----------
        None
        """
        path = f"/themes/{theme}/questions/{question}/conclusions"
        revision = self.store.read(theme).revision
        self.call("POST", path, {**CONCLUSION, "revision": revision}, 201)

    def replace(self, theme: str, evaluation: str) -> dict[str, Any]:
        """
        テーマの画面で, 評価のデータを丸ごと別のものに替える関数

        Parameters
        ----------
        theme: str
            テーマの識別子
        evaluation: str
            評価の識別子

        Returns
        ----------
        changed: dict[str, Any]
            替えた後の評価
        """
        found = self.call("GET", f"/themes/{theme}")
        path = f"/themes/{theme}/evaluations/{evaluation}"
        (used,) = [
            item for item in found["evaluations"] if item["id"] == evaluation
        ]
        self.replaced += 1
        start = LATER + 5000 + 100 * self.replaced
        name = f"other-{self.replaced}"
        sent = {
            **{name: used[name] for name in ("name", "metric", "method")},
            "data": gather(self, range(start, start + 100), name),
            "revision": found["revision"],
        }
        (changed,) = [
            item
            for item in self.call("PUT", path, sent)["evaluations"]
            if item["id"] == evaluation
        ]

        return dict(changed)

    def detach(self, deletes: bool = False) -> None:
        """
        問題の付いている問いから問題を外すか, 問いごと消す関数

        Parameters
        ----------
        deletes: bool = False
            問いごと消すか

        Returns
        ----------
        None
        """
        placed = self.store.attached(self.problem)
        assert placed is not None
        theme, question = placed[0], placed[1].id
        if not deletes:
            self.change(theme.id, question, problem=None)
            return
        path = f"/themes/{theme.id}/questions/{question}"
        self.call("DELETE", f"{path}?revision={theme.revision}")

    def rows(self) -> FirstRows:
        """
        今の状態で測る, 評価が決まっていない問題の行の記録を読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        rows: FirstRows
            記録
        """
        rows = self.store.held_rows(
            self.problem, self.store.attached(self.problem)
        )
        assert rows is not None

        return rows

    def loose(self) -> list[Path]:
        """
        まだテーマに付いていない問題の, 先に取り分けた行の記録を探す関数

        Parameters
        ----------
        None

        Returns
        ----------
        paths: list[Path]
            記録のファイル
        """
        paths = self.store.first_paths(self.problem)

        return paths

    def evaluations(self) -> list[Evaluation]:
        """
        全てのテーマの評価を, 書いてあるまま読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        evaluations: list[Evaluation]
            評価
        """
        evaluations = [
            item
            for stored in self.store.list_all()
            for item in (stored.theme.evaluations if stored.theme else [])
        ]

        return evaluations

    def sweep(self) -> None:
        """
        使われていない行の片付けを, 全てのフォルダで行う関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        for place in self.directory.glob(f"*/{ROWS_DIR_NAME}"):
            self.store.clear_rows(place.parent.name)


@pytest.fixture
def moving(tmp_path: Path) -> Iterator[Moving]:
    """
    一時ディレクトリを保存場所にした, 問題を付け外しする人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    moving: Moving
        利用者
    """
    moving = Moving(tmp_path / "studio" / "themes")
    with moving.client:
        yield moving


# grow と settle は, 先に並べた Moving のものを使う
class Following(Moving, Choosing):  # type: ignore[misc]
    """1 つ目の問いの評価で測る 2 つ目の問いで, 行を足した問題を付け外しする人"""

    def begin_second(self) -> None:
        """
        1 つ目の答えを確定し, 2 つ目の問いの問題で推論まで済ませる関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        self.problem = walk(self, None)
        self.asked_count = 2


@pytest.fixture
def following(tmp_path: Path) -> Iterator[Following]:
    """
    一時ディレクトリを保存場所にした, 2 つ目の問いの問題を付け外しする人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    following: Following
        利用者
    """
    following = Following(tmp_path / "studio" / "themes")
    with following.client:
        following.begin_second()
        yield following


class Wandering:
    """問題の付け外しと片付けを, 乱数の順で行うもの"""

    def __init__(self, user: Moving, seed: int, apart: Optional[str] = None):
        self.user, self.chance = user, random.Random(seed)
        # ほかの問題のテーマ (消さない) と, その問いの評価の回数
        self.apart = apart
        self.looks = self.apart_looks()
        self.done: list[str] = []
        # 評価の識別子から, 行を取り分けた問題への表. データを替えた後も元が分かる
        self.homes: dict[str, str] = {}
        # 見つけた順のテーマ. 識別子は毎回変わるので, その順に選ぶと同じ種でも変わる
        self.known: list[str] = []

    def choices(self) -> dict[str, Any]:
        """
        今の状態でできる操作を集める関数

        Parameters
        ----------
        None

        Returns
        ----------
        choices: dict[str, Any]
            操作の名前から関数への表
        """
        user, chance = self.user, self.chance
        placed, found = user.store.attached(user.problem), user.themes()
        self.known += [
            theme["id"] for theme in found if theme["id"] not in self.known
        ]
        seen = sorted(found, key=lambda one: self.known.index(one["id"]))
        themes = {
            theme["id"]: [item["id"] for item in theme["evaluations"]]
            for theme in seen
        }
        empty = [
            (theme["id"], item["id"])
            for theme in seen
            for item in theme["questions"]
            if item["problem"] is None
        ]
        kept = [
            (theme, item) for theme, items in themes.items() for item in items
        ]
        here = placed[0].id if placed else None
        others = [theme for theme in themes if theme not in (here, self.apart)]
        choices: dict[str, Any] = {
            "片付ける": user.sweep,
            **({"足す": user.grow} if user.measures() else {}),
            "学習し直す": lambda: user.retrain(chance.randrange(4)),
        }
        if len(themes) < 3:
            choices["テーマを作る"] = user.make_theme
        if others:
            choices["ほかのテーマを消す"] = lambda: self.drop(
                chance.choice(others)
            )
        if kept:
            choices["評価を消す"] = lambda: self.erase(*chance.choice(kept))
            choices["評価のデータを替える"] = lambda: user.replace(
                *chance.choice(kept)
            )
        if placed is None and empty:
            choices["付け直す"] = lambda: user.change(
                *chance.choice(empty), problem=user.problem
            )
        if placed is not None:
            choices["外す"] = user.detach
            choices["問いを消す"] = lambda: user.detach(True)
        elif themes:
            theme = chance.choice([*themes])
            choices["付ける"] = lambda: user.attach(theme)
            if themes[theme]:
                evaluation = chance.choice(themes[theme])
                choices["評価を選んで付ける"] = lambda: user.attach(
                    theme, evaluation
                )
        if placed is None or placed[1].evaluation is None:
            choices["確定する"] = self.settle
            return choices
        theme, used = placed[0].id, placed[1]
        if user.measures():
            choices["確定し直す"] = self.settle
        else:
            choices["測らずに確定する"] = lambda: user.answer(
                user.problem, next_question=None
            )
            choices["テーマの画面で確定する"] = lambda: user.confirm(
                theme, used.id
            )
        spare = [item for item in themes[theme] if item != used.evaluation]
        if spare:
            choices["評価を選び直す"] = lambda: user.change(
                theme, used.id, evaluation=chance.choice(spare)
            )

        return choices

    def drop(self, theme: str) -> None:
        """
        問題の付いていないテーマを消す関数

        Parameters
        ----------
        theme: str
            テーマの識別子

        Returns
        ----------
        None
        """
        revision = self.user.store.read(theme).revision
        self.user.call("DELETE", f"/themes/{theme}?revision={revision}")

    def erase(self, theme: str, evaluation: str) -> None:
        """
        評価を消す関数. 使っているか, 回数が減るなら断られる

        Parameters
        ----------
        theme: str
            テーマの識別子
        evaluation: str
            評価の識別子

        Returns
        ----------
        None
        """
        revision = self.user.store.read(theme).revision
        path = f"/themes/{theme}/evaluations/{evaluation}"
        reply = self.user.client.delete(f"{path}?revision={revision}")
        assert reply.status_code in (200, 409), reply.text

    def settle(self) -> None:
        """
        答えを確定して, 測った行をテーマの評価にする関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        user = self.user
        seen = user.look(CLEAR)
        user.answer(
            user.problem,
            question={"text": "使えるか", "kind": "usable", "line": CLEAR},
            conclusion={
                **CONCLUSION,
                "verdict": seen["draft"]["verdict"],
                "evidence": sent_evidence(seen),
            },
            next_question=None,
            measurement=seen["measurement"],
            **user.choice(),
        )

    def retake(self) -> None:
        """
        ほかの問題のテーマで答えを確定してから, 学習し直して, 評価の行を取り直す関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        assert self.apart is not None
        self.user.attach(self.apart)
        self.settle()
        self.user.retrain(1)
        assert self.user.shown() == 0

    def step(self) -> None:
        """
        操作を 1 つ行い, 記録の回数と画面の回数を, 本当に足した回数と比べる関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        choices = self.choices()
        # 付け外しが多く出るようにする
        weights = [1 if name in SELDOM else 3 for name in choices]
        (name,) = self.chance.choices([*choices], weights)
        self.done.append(name)
        choices[name]()
        self.check_evaluations()
        # 測ると記録が書き直されるので, 測らずに次の操作へ進むこともある
        if self.chance.random() < 0.5:
            self.check()

    def check(self) -> None:
        """
        画面の回数が, 問題のために足した回数と, 元の違う評価を選んでいれば, その評価にほ
        かの問題のために足した回数を合わせたものだと確かめる関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        user, looks = self.user, 0
        placed = user.store.attached(user.problem)
        if placed is not None and placed[0].theme is not None:
            used = placed[0].theme.evaluation(placed[1].evaluation)
            records = records_of(used) if used else []
            looks = sum(item.problem != user.problem for item in records)
        assert user.shown() == user.count + looks, self.done

    def apart_looks(self) -> Optional[int]:
        """
        ほかの問題の問いが使う評価の, 足した回数を読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        looks: Optional[int]
            回数. ほかの問題の問いか, その評価が無ければ None
        """
        placed = self.user.store.attached(OTHER)
        if placed is None or placed[0].theme is None:
            return None
        used = placed[0].theme.evaluation(placed[1].evaluation)

        return looks_of(used) if used else None

    def check_evaluations(self) -> None:
        """
        付け外しする問題のために足した記録が, 元の違う評価に混ざらず, ほかの問題の回数が
        変わっていないことを確かめる関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        user = self.user
        assert self.apart_looks() == self.looks, self.done
        for item in user.evaluations():
            if item.set_aside is not None:
                self.homes[item.id] = item.set_aside.problem
            home = self.homes.get(item.id, user.problem)
            if home == user.problem:
                continue
            origins = {
                user.origins[added.source_digest]
                for added in records_of(item)
                if added.problem == user.problem
            }
            assert origins <= {home}, self.done


@pytest.mark.parametrize(
    ("seed", "retakes"),
    [
        *((seed, False) for seed in SEEDS),
        *((seed, True) for seed in RETAKEN),
    ],
)
def test_random_moves(moving: Moving, seed: int, retakes: bool) -> None:
    """
    付ける, 外す, 付け直す, 別のテーマへ付ける, 問いを消す, 確定する, 学習し直す, 片付け
    るを, 乱数の順で並べても, 画面の回数が本当に足した回数と食い違わず, 別のデータの問題
    の評価を選んでも, その評価の回数は変わらないことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    seed: int
        乱数の種
    retakes: bool
        答えを確定した後に行を取り直してから始めるか

    Returns
    ----------
    None
    """
    wandering = Wandering(moving, seed, moving.neighbor())
    if retakes:
        wandering.retake()
    moving.grow()
    for _ in range(STEPS):
        wandering.step()
    wandering.check()


@pytest.mark.parametrize("seed", FOLLOWED)
def test_random_follows(following: Following, seed: int) -> None:
    """
    1 つ目の問いの評価で測る 2 つ目の問いの問題でも, 乱数の順で付け外しして, 画面の回数が
    本当に足した回数と食い違わず, ほかの問題の評価の回数は変わらないことを確かめる関数

    Parameters
    ----------
    following: Following
        利用者
    seed: int
        乱数の種

    Returns
    ----------
    None
    """
    wandering = Wandering(following, seed, following.neighbor())
    following.grow()
    for _ in range(STEPS):
        wandering.step()
    wandering.check()


def test_attached_rows(moving: Moving) -> None:
    """
    テーマに付いていない問題で足した行が, 問いに付けても外しても, 表ごと移って同じ行で測
    れ, 付けていたテーマを消しても残ることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.grow()
    before = moving.rows()
    table = read_table(before.data.source)
    assert len(table) == HELD + SOME + 1
    theme = moving.make_theme()
    moving.attach(theme)

    def moved(folder: str) -> None:
        rows = moving.rows()
        assert (rows.theme, rows.back) == (folder, None)
        kept = {"theme", "data", "made", "added"}
        same = [item.model_dump(exclude=kept) for item in (rows, before)]
        assert same[0] == same[1]
        # 記録の中の全ての場所が, 移った先のもの
        written = rows.model_dump_json()
        assert before.theme not in written or folder == before.theme
        (added,) = rows.added
        for data in (rows.data, rows.made.rest, added.data):
            assert moving.directory / folder in Path(data.source).parents
            assert Path(data.source).exists()
        assert read_table(rows.data.source) == table
        moving.sweep()
        asked = len(moving.asked)
        assert moving.shown() == 1
        # 取り分け直していない
        assert len(moving.asked) == asked

    # 元の記録は残さず, 途中で止まったものもない
    moved(theme)
    assert moving.loose() == []
    folders = {path.name for path in moving.directory.iterdir()}
    assert folders == {theme}
    moving.detach()
    (path,) = moving.loose()
    moved(path.parent.name)
    assert not list((moving.directory / theme).glob("first*"))
    # 前からある問いに付け直す
    (question,) = moving.themes()[0]["questions"]
    moving.change(theme, question["id"], problem=PROBLEM)
    moved(theme)
    moving.detach()
    (path,) = moving.loose()
    revision = moving.store.read(theme).revision
    moving.call("DELETE", f"/themes/{theme}?revision={revision}")
    moved(path.parent.name)


def test_attached_untouched(moving: Moving) -> None:
    """
    一度も行を足していない問題では, 付け外しても記録を移さず, 問いから外れたものは片付
    けで消えることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.look()
    (loose,) = moving.loose()
    kept = loose.read_bytes()
    theme = moving.make_theme()
    moving.attach(theme)
    held = moving.directory / theme / held_name(FIRST_FILE, PROBLEM)
    assert (held.exists(), loose.read_bytes()) == (False, kept)
    assert moving.shown() == 0 and held.exists()
    moving.detach()
    assert (held.exists(), loose.read_bytes()) == (True, kept)
    moving.sweep()
    assert not held.exists()


@pytest.mark.parametrize("deletes", [False, True])
def test_detached_evaluation(moving: Moving, deletes: bool) -> None:
    """
    答えを確定した問いから問題を外すか, 問いを消すと, 評価に足した行と回数を引き継いで測
    り, 同じテーマに付け直して確定しても, 評価の識別子が重ならないことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    deletes: bool
        問いごと消すか

    Returns
    ----------
    None
    """
    wandering = Wandering(moving, 0)
    moving.grow()
    wandering.settle()
    moving.grow()
    placed = moving.store.attached(PROBLEM)
    assert placed is not None and placed[1].evaluation is not None
    theme, first = placed[0].id, placed[1].evaluation
    grown = moving.themes()[0]["evaluations"][-1]
    assert (grown["id"], len(grown["added"])) == (first, 2)
    table = read_table(grown["data"]["source"])
    moving.detach(deletes)
    # 外した問いの評価とは別のものとして, 同じ行で測る
    rows = moving.rows()
    assert rows.evaluation != first and len(rows.added) == 2
    assert read_table(rows.data.source) == table
    assert moving.shown() == 2
    assert read_table(moving.rows().data.source) == table
    moving.attach(theme)
    assert moving.shown() == 2
    wandering.settle()
    names = [item["id"] for item in moving.themes()[0]["evaluations"]]
    assert len({*names}) == len(names) == len({first, *names})
    assert moving.shown() == 2


@pytest.mark.parametrize("deletes", [False, True])
@pytest.mark.parametrize("early", [False, True])
def test_detached_again(moving: Moving, early: bool, deletes: bool) -> None:
    """
    答えを確定した後に行を取り直してから問題を外すと, 足した回数を評価にも残し, 取り直
    した行の記録と表を片付けても残し, 同じ問いに付け直すと同じ行で測ることを確かめる関
    数

    Parameters
    ----------
    moving: Moving
        利用者
    early: bool
        取り直す前の評価に足したか. False なら, 取り直した行に足す
    deletes: bool
        問いごと消すか

    Returns
    ----------
    None
    """
    moving.look()
    Wandering(moving, 0).settle()
    if early:
        moving.grow()
    moving.retrain(1)
    if early:
        moving.look()
    else:
        moving.grow()
    again = moving.rows()
    assert len(again.added) == int(not early)
    table = read_table(again.data.source)
    placed = moving.store.attached(PROBLEM)
    assert placed is not None and placed[1].evaluation is not None
    theme, question = placed[0].id, placed[1].id
    evaluation = placed[1].evaluation

    def looks() -> int:
        used = moving.store.read(theme).theme
        found = used.evaluation(evaluation) if used else None
        assert found is not None
        return looks_of(found)

    assert looks() == int(early)
    moving.detach(deletes)
    assert looks() == 1
    moving.sweep()
    assert moving.store.again_held(theme, PROBLEM) == again
    assert read_table(again.data.source) == table
    assert moving.shown() == 1
    if deletes:
        return
    asked = len(moving.asked)
    moving.change(theme, question, problem=PROBLEM)
    assert moving.shown() == 1
    assert len(moving.asked) == asked
    used = moving.meter.asked[-1][1]["evaluation"]["data"]["source"]
    assert used == again.data.source


def test_detached_back(moving: Moving) -> None:
    """
    元の取り分け方に戻ってから問題を外すと, 戻ったという印を移さず, 回数は残ることを確か
    める関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.look()
    Wandering(moving, 0).settle()
    moving.retrain(1)
    moving.grow()
    moving.retrain(0)
    moving.look()
    assert moving.rows().back is not None
    moving.detach()
    assert moving.rows().back is None
    assert moving.shown() == 1


@pytest.mark.parametrize("attaches", [False, True])
def test_joined_moves(
    moving: Moving, monkeypatch: pytest.MonkeyPatch, attaches: bool
) -> None:
    """
    途中で止まって 2 か所に残った記録のうち, 表の残っているほうの回数が少なくても, 移す
    と多いほうの回数になることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具
    attaches: bool
        付けるときに 1 つにまとめるか. False なら外すとき

    Returns
    ----------
    None
    """
    moving.grow()
    theme = moving.make_theme()
    if attaches:
        moving.attach(theme)
    move = moving.detach if attaches else lambda: moving.attach(theme)
    # 元の記録を消せずに, 移した先と両方に残る
    with monkeypatch.context() as patch:
        patch.setattr(ThemeStore, "drop_records", lambda *_: [])
        move()
    moving.grow()
    rows = moving.rows()
    assert len(rows.added) == 2
    shutil.rmtree(Path(rows.data.source).parent)
    # 今の記録は表が無いので, もう 1 つのほうの行を使う
    if attaches:
        moving.attach(theme)
    else:
        moving.detach()
    after = moving.rows()
    assert (len(after.added), looks_of(after)) == (1, 2)
    assert moving.shown() == 2


def test_other_evaluation_counted(moving: Moving) -> None:
    """
    ほかの問題から取り分けた評価に足してから問題を外すと, まだテーマに付いていない問題の
    記録があれば, そこに回数を加えることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.grow()
    folder = moving.directory / ("a" * 12)
    loose = moved_rows(moving.rows(), folder / ROWS_DIR_NAME)
    Wandering(moving, 0).settle()
    (folder / FIRST_FILE).write_text(loose.model_dump_json(), "utf-8")
    moving.grow()
    (path,) = moving.directory.glob(f"*/{THEME_FILE}")
    record = yaml.safe_load(path.read_text("utf-8"))
    record["evaluations"][-1]["set_aside"]["problem"] = "f" * 12
    path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    moving.detach()
    rows = moving.rows()
    # 別の問題から取り分けた行は使わない
    assert rows.theme == folder.name
    assert (len(rows.added), looks_of(rows)) == (1, 2)


def test_own_evaluation(moving: Moving) -> None:
    """
    問題のデータから取り分けた評価に, 問題を外している間に足した回数を, 付け直したときに
    書き, もう一度外しても残すことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.look()
    Wandering(moving, 0).settle()
    placed = moving.store.attached(PROBLEM)
    assert placed is not None
    theme, question = placed[0].id, placed[1].id
    moving.detach()
    moving.grow()
    assert [looks_of(item) for item in moving.evaluations()] == [0]
    moving.change(theme, question, problem=PROBLEM)
    assert [looks_of(item) for item in moving.evaluations()] == [1]
    moving.detach()
    assert [looks_of(item) for item in moving.evaluations()] == [1]
    assert moving.shown() == 1


@pytest.mark.parametrize("deletes", [False, True])
def test_detached_following(following: Following, deletes: bool) -> None:
    """
    1 つ目の問いの評価で測る 2 つ目の問いから問題を外すか, 問いを消すと, 評価の行は使わ
    ずに自分のデータから取り分け直し, 回数は, 元のテーマを消しても, 別のテーマに付けて答
    えを確定しても残ることを確かめる関数

    Parameters
    ----------
    following: Following
        利用者
    deletes: bool
        問いごと消すか

    Returns
    ----------
    None
    """
    following.grow()
    grown = following.question(following.problem)["evaluation"]
    following.detach(deletes)
    rows = following.rows()
    # 行は無く, 回数だけがある. 「外れた行をもう一度足してください」とは伝えない
    assert (rows.added, [item.missing for item in rows.dropped]) == (
        [],
        [None],
    )
    assert not has_tables(rows) and rows.evaluation != grown
    (theme,) = following.themes()
    Wandering(following, 0).drop(theme["id"])
    assert following.shown() == 1
    rows = following.rows()
    assert has_tables(rows) and looks_of(rows) == 1
    # 外した問題のデータから取り分けた行で測る
    given = following.problems[following.problem]["data"]["source"]
    assert following.measured_on() == rows.data.source
    held = read_table(rows.data.source)[1:]
    assert held and all(row in read_table(given) for row in held)

    following.grow()
    other = following.make_theme()
    following.attach(other)
    assert following.shown() == 2
    Wandering(following, 0).settle()
    assert following.shown() == 2
    following.detach(deletes)
    assert following.shown() == 2


def test_apart_evaluation(moving: Moving) -> None:
    """
    行を足した問題に, 別のデータの問題の評価を選んで付けると, 付いている間だけ両方の回数
    を数え, 選んだ評価には書かないので, その評価を使うほかの問いの回数と幅は変わらないこ
    とを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    theme = moving.neighbor()
    before = moving.evaluations()
    first, last = [item.id for item in before]

    def other() -> tuple[int, Any]:
        with moving.acting():
            return moving.shown(), moving.look()["report"]["rows"]

    seen = other()
    assert seen[0] == 1
    moving.grow()
    for evaluation, count in ((last, 2), (first, 1)):
        question = moving.attach(theme, evaluation)
        assert moving.shown() == count
        assert (other(), moving.evaluations()) == (seen, before)
        # 測らずに答えを確定しても, どちらの画面からでも, 限界に両方の回数が残る
        moving.answer(moving.problem, next_question=None)
        moving.confirm(theme, question)
        placed = moving.store.attached(moving.problem)
        assert placed is not None and len(placed[1].conclusions) == 2
        for conclusion in placed[1].conclusions:
            assert LOOKED.format(count) in conclusion.limits
            # 選んだ評価では一度も足していないこともあるので, どの評価かは言わない
            assert "この評価の結果" not in "".join(conclusion.limits)
        assert (other(), moving.evaluations()) == (seen, before)
        moving.detach()
        assert moving.shown() == 1
        assert (other(), moving.evaluations()) == (seen, before)


@pytest.mark.parametrize("answers", [False, True])
@pytest.mark.parametrize("replaces", [False, True])
def test_apart_retaken(moving: Moving, answers: bool, replaces: bool) -> None:
    """
    取り直した行にだけ足した回数も, 元の違う評価を選んで答えを確定したときに, その評価
    には書かず, 問題を外しても残ることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    answers: bool
        答える画面で確定するか. False なら, テーマの画面で確定する
    replaces: bool
        選んだ評価のデータを, 確定する前に替えるか

    Returns
    ----------
    None
    """
    theme = moving.neighbor()
    (first, last) = [item.id for item in moving.evaluations()]
    question = moving.attach(theme)
    Wandering(moving, 0).settle()
    moving.retrain(1)
    moving.grow()
    own = moving.evaluations()[-1].id
    again = moving.store.again_held(theme, PROBLEM)
    assert again is not None and looks_of(again) == moving.shown() == 1
    for evaluation, count in ((first, 1), (last, 2)):
        moving.change(theme, question, evaluation=evaluation)
        if replaces:
            assert moving.replace(theme, evaluation)["set_aside"] is None
        before = moving.evaluations()
        # 外れた行の話はしない. 選んだ評価に足した行ではないため
        seen = moving.draft(PROBLEM)["fixed"]
        assert seen == [LOOKED.format(count)]
        if answers:
            moving.answer(PROBLEM, next_question=None)
        else:
            moving.confirm(theme, question)
        placed = moving.store.attached(PROBLEM)
        assert placed is not None
        assert LOOKED.format(count) in placed[1].conclusions[-1].limits
        assert moving.evaluations() == before
        # 答えを確定しても, 評価に書かなかった記録は消さない
        assert moving.store.again_held(theme, PROBLEM) == again
        assert moving.shown() == count
    moving.change(theme, question, evaluation=own)
    assert moving.shown() == 1
    moving.change(theme, question, evaluation=last)
    moving.detach()
    assert moving.shown() == 1
    assert moving.evaluations()[:2] == before[:2]


def test_chosen_apart(moving: Moving) -> None:
    """
    行を足した評価から, 元の違う評価に選び直しても, 問題の回数は減らず, 足した評価を消し
    ても, 問題を外しても残ることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    theme = moving.neighbor()
    before = moving.evaluations()
    question = moving.attach(theme)
    Wandering(moving, 0).settle()
    moving.grow()
    assert moving.shown() == 1
    first, grown = [
        item.id for item in moving.evaluations() if item not in before
    ]
    # 元が同じ評価なら, 評価に書くので, 問題の記録は作らない
    for evaluation in (first, grown):
        moving.change(theme, question, evaluation=evaluation)
        assert (moving.shown(), moving.loose()) == (1, [])
    moving.change(theme, question, evaluation=before[0].id)
    assert moving.shown() == 1
    assert moving.evaluations()[:2] == before
    revision = moving.store.read(theme).revision
    for evaluation in (first, grown):
        path = f"/themes/{theme}/evaluations/{evaluation}"
        moving.call("DELETE", f"{path}?revision={revision}")
        revision = moving.store.read(theme).revision
    assert moving.shown() == 1
    moving.detach()
    assert (moving.shown(), moving.evaluations()) == (1, before)


def test_apart_width(following: Following) -> None:
    """
    評価の行で測る問いでは, 評価の外にある問題の回数も合わせて幅を広げ, 答えの限界に残
    し, 評価には書かないことを確かめる関数

    Parameters
    ----------
    following: Following
        利用者

    Returns
    ----------
    None
    """
    following.grow()
    placed = following.store.attached(following.problem)
    assert placed is not None and placed[0].theme is not None
    used = placed[0].theme.evaluation(placed[1].evaluation)
    assert used is not None
    narrow = following.look()["report"]["rows"][0]["width"]
    apart = used.added[0].model_copy(
        update={
            "evaluation": "f" * 12,
            "evaluation_digest": "f" * 64,
            "digest": "e" * 64,
        }
    )
    folder = following.directory / ("a" * 12)
    rows = looks_record(
        folder.name,
        used.model_copy(update={"added": [apart]}),
        following.problem,
        folder / "none",
    )
    assert rows is not None
    folder.mkdir()
    (folder / FIRST_FILE).write_text(rows.model_dump_json(), "utf-8")
    assert following.shown() == 2
    assert following.look()["report"]["rows"][0]["width"] != narrow
    Wandering(following, 0).settle()
    placed = following.store.attached(following.problem)
    assert placed is not None and placed[0].theme is not None
    assert LOOKED.format(2) in placed[1].conclusions[-1].limits[0]
    kept = placed[0].theme.evaluation(used.id)
    assert kept is not None and looks_of(kept) == 1
    assert following.shown() == 2


def test_uncut_following(following: Following) -> None:
    """
    外した問題のデータから行を取り分けられなくても, 測り直した回数を伝え, ほかのテーマで
    決まった評価を選んでも残ることを確かめる関数

    Parameters
    ----------
    following: Following
        利用者

    Returns
    ----------
    None
    """
    following.grow()
    following.detach()
    following.split = None
    seen = following.look()
    assert seen["report"] is None and seen["reason"]
    assert LOOKED.format(1) in seen["fixed"]
    (theme,) = following.themes()
    first = theme["evaluations"][0]
    assert (first["added"], first["dropped"]) == ([], [])
    following.attach(theme["id"], first["id"])
    assert following.shown() == 1


def test_replaced_evaluation(moving: Moving) -> None:
    """
    評価のデータを丸ごと替えて, 取り分けた記録が消えた後に問題を外しても, 測り直した回数
    が残ることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.look()
    Wandering(moving, 0).settle()
    moving.grow()
    (theme,) = moving.themes()
    changed = moving.replace(theme["id"], theme["evaluations"][-1]["id"])
    assert (changed["set_aside"], len(changed["dropped"])) == (None, 1)
    moving.detach()
    assert moving.shown() == 1


def test_stopped_moves(
    moving: Moving, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    移している途中で止まっても, 回数が減らず, 次に移すと 1 つにまとまって, 2 重に数えな
    いことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    moving.grow()
    theme = moving.make_theme()
    held = moving.directory / theme / held_name(FIRST_FILE, PROBLEM)
    asked = {
        "text": "問い",
        "kind": "usable",
        "premises": [],
        "problem": PROBLEM,
    }
    api = f"/themes/{theme}/questions"

    def fail(*_: Any, **__: Any) -> None:
        raise OSError("ディスクがいっぱい")

    # 表を写せない
    kept = moving.directory / theme / THEME_FILE
    content = kept.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(theme_moves, "link_file", fail)
        detail = moving.call("POST", api, asked, 500)["detail"]
    assert detail == UNSAVED
    assert (kept.read_bytes(), held.exists()) == (content, False)
    assert not [*(moving.directory / theme / ROWS_DIR_NAME).glob("*")]
    assert moving.shown() == 1

    # 記録を写した後で, テーマを書けない
    with monkeypatch.context() as patch:
        patch.setattr(
            ThemeStore, "rewrite", with_late_error(OSError("いっぱい"))
        )
        with pytest.raises(OSError):
            moving.client.post(api, json=asked)
    assert held.exists() and len(moving.loose()) == 1
    assert moving.shown() == 1
    moving.grow()

    # テーマを書いた後で, 元の記録を消せない
    with monkeypatch.context() as patch:
        patch.setattr(ThemeStore, "drop_records", lambda *_: [])
        moving.call("POST", api, asked, 201)
    assert held.exists() and len(moving.loose()) == 1
    assert moving.shown() == 2
    moving.detach()
    assert moving.shown() == 2 and not held.exists()


def with_late_error(error: Exception) -> Any:
    """
    テーマを直した後, 書く前に止まる rewrite を作る関数

    Parameters
    ----------
    error: Exception
        起こすエラー

    Returns
    ----------
    rewrite: Any
        ThemeStore.rewrite の代わり
    """

    def rewrite(_: ThemeStore, stored: Any, __: Any, edit: Any) -> None:
        edit(stored.theme.model_copy(deep=True))
        raise error

    return rewrite


@pytest.mark.parametrize("deletes", [False, True])
@pytest.mark.parametrize("state", ["loose", "undecided", "settled"])
def test_deleted_problem(moving: Moving, state: str, deletes: bool) -> None:
    """
    問題を消すと, 行を足した記録と表も消え, 問いに付いていたものは, 問いから外すときに消
    えて, 使う表だけが残ることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    state: str
        テーマに付いていないか (loose), 評価の決まっていない問いか (undecided), 確定した
        問い (settled) に付いているか
    deletes: bool
        問いごと消すか

    Returns
    ----------
    None
    """
    moving.grow()
    if state == "undecided":
        moving.attach(moving.make_theme())
    elif state == "settled":
        Wandering(moving, 0).settle()
        # 取り直した行にも足した記録がある
        moving.retrain(1)
        moving.grow()
        assert [*moving.directory.glob("*/again*")]
    del moving.problems[PROBLEM]
    moving.store.drop_problem(PROBLEM)
    assert moving.loose() == []
    if state == "loose":
        assert [*moving.directory.iterdir()] == []
        return
    # 作り直すまでは, 問いに残っているものを消さない
    assert moving.store.held_rows(PROBLEM, moving.store.attached(PROBLEM))
    moving.detach(deletes)
    assert moving.store.problem_rows(PROBLEM) == {}
    moving.sweep()
    (theme,) = moving.themes()
    used = {
        Path(item["data"]["source"]).parent.name
        for item in theme["evaluations"]
    }
    rows = moving.directory / theme["id"] / ROWS_DIR_NAME
    assert used <= {path.name for path in rows.glob("*")}
    if state == "undecided":
        # 後から足した行の表は, 書いている途中のものかもしれないので, 時間が経ってから消す
        old = time.time() - LEFTOVER_SECONDS - 10
        for path in rows.glob("*"):
            os.utime(path, (old, old))
        moving.sweep()
        assert [*rows.glob("*")] == []


@pytest.mark.parametrize("deletes", [False, True])
def test_unknown_problems(moving: Moving, deletes: bool) -> None:
    """
    問題の設定の段階が答えなくても, 問いから外した問題の記録を消さずに移すことを確かめる
    関数

    Parameters
    ----------
    moving: Moving
        利用者
    deletes: bool
        問いごと消すか

    Returns
    ----------
    None
    """
    moving.grow()
    moving.attach(moving.make_theme())
    moving.fail.add("list")
    moving.detach(deletes)
    moving.fail.clear()
    assert len(moving.loose()) == 1
    assert moving.shown() == 1


def test_replaced_problem(moving: Moving) -> None:
    """
    消えた問題の代わりに新しい問題を付けると, 消えた問題の記録が消えることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.grow()
    theme = moving.make_theme()
    question = moving.attach(theme)
    assert moving.store.problem_rows(PROBLEM)
    moving.store.attach(theme, question, "e" * 12, before=PROBLEM)
    assert moving.store.problem_rows(PROBLEM) == {}


def test_problem_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    問題を消す API が, その問題の行の記録も消し, 消せなくても, 問題を消した返事を返すこ
    とを確かめる関数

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
    dropped = []

    def drop(_: ThemeStore, problem: str) -> None:
        dropped.append(problem)
        raise ThemeError(500, UNSAVED)

    monkeypatch.setattr(ThemeStore, "drop_problem", drop)
    client = TestClient(build_app(tmp_path, monkeypatch, None))
    shell = {"x-studio-token": TOKEN}
    made = client.post(
        "/api/problem/problems", json={"name": "解約"}, headers=shell
    ).json()["id"]
    path = f"/api/studio/problems/{made}"
    assert client.delete(path, headers=shell).status_code == 200
    # 無い問題では, 記録に触らない
    assert client.delete(path, headers=shell).status_code == 404
    assert dropped == [made]


def test_unused_answer(moving: Moving) -> None:
    """
    行を足した後に取り分けられなくなり, その行で測らずに確定しても, 記録が残り, 問題を外
    すと回数が戻ることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.grow()
    theme = moving.make_theme()
    moving.attach(theme)
    held = moving.directory / theme / held_name(FIRST_FILE, PROBLEM)
    plain = moving.split

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        raise HTTPException(400, "この形のデータは取り分けられません。")

    moving.split = split
    moving.retrain(1)
    seen = moving.look()
    assert (seen["measurement"], held.exists()) == (None, True)
    moving.answer(
        PROBLEM,
        question={"text": "使えるか", "kind": "usable"},
        conclusion={
            **CONCLUSION,
            "verdict": "unclear",
            "evidence": sent_evidence(seen),
        },
        next_question=None,
        **moving.choice(),
    )
    placed = moving.store.attached(PROBLEM)
    assert placed is not None and placed[1].evaluation is not None
    moving.sweep()
    assert held.exists()
    moving.split = plain
    moving.detach()
    assert not held.exists() and moving.shown() == 1


def test_evaluation_rows(moving: Moving) -> None:
    """
    評価を記録の形にするのが, その問題から取り分けて行を足した評価だけで, ほかの問題から
    取り分けた評価では, その問題のための回数だけを数えることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.look()
    Wandering(moving, 0).settle()
    theme = moving.themes()[0]["id"]

    def used() -> Evaluation:
        found = moving.store.read(theme).theme
        assert found is not None
        return found.evaluations[-1]

    # 一度も足していない
    assert evaluation_rows(theme, used(), PROBLEM) is None
    moving.grow()
    moving.grow()
    grown = used()
    rows = evaluation_rows(theme, grown, PROBLEM)
    assert rows is not None and rows.added == grown.added
    assert (rows.data, rows.made) == (grown.data, grown.set_aside)
    # どの推論パッケージの行とも決めつけない
    assert rows.bundle not in moving.bundles.values()
    other = "f" * 12
    assert evaluation_rows(theme, grown, other) is None
    place = moving.directory / "none"
    assert looks_record(theme, grown, other, place) is None
    first, last = grown.added
    first.problem = other
    grown.dropped = [Dropped(added=first, missing=3)]
    for problem, added in ((PROBLEM, last), (other, first)):
        rows = looks_record(theme, grown, problem, place)
        assert rows is not None and rows.made.problem == problem
        assert rows.dropped == [Dropped(added=added, missing=None)]
        assert rows.added == [] and not has_tables(rows)


def test_moved_rows(moving: Moving) -> None:
    """
    消えた表があっても残りを写して記録を書き直し, 写しかけのフォルダを残さず, 写し終えた
    ものには触らないことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    moving.grow()
    rows = moving.rows()
    first = Path(rows.added[0].evaluation_data.source).parent
    shutil.rmtree(first)
    folder = moving.directory / ("a" * 12) / ROWS_DIR_NAME
    moved = moved_rows(rows, folder)
    assert (moved.theme, len(moved.added)) == ("a" * 12, 1)
    table = Path(moved.data.source)
    assert table.parent.parent == folder and table.samefile(rows.data.source)
    # 消えた表の場所も, 元のフォルダを指したままにしない
    assert rows.theme not in moved.model_dump_json()
    assert not (folder / first.name).exists()
    assert not [*folder.glob(".linking-*")]
    assert moved_rows(moved, folder) == moved

    before = table.stat().st_mtime_ns
    assert moved_rows(rows, folder) == moved
    assert table.stat().st_mtime_ns == before


def test_link_folder(moving: Moving, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    表を写している途中で落ちて, 写しかけのものを片付けられなくても, 写し終えたものと取り
    違えないことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    source = moving.directory.parent / "source"
    source.mkdir(parents=True)
    for name in ("1.csv", "2.csv"):
        (source / name).write_text(name, "utf-8")
    linked: list[Path] = []
    target = source.with_name("target")

    def link(one: Path, two: Path) -> None:
        if linked:
            raise OSError("ディスクがいっぱい")
        shutil.copy(one, two)
        linked.append(two)

    with monkeypatch.context() as patch:
        patch.setattr(theme_moves, "link_file", link)
        patch.setattr(shutil, "rmtree", lambda *_, **__: None)
        with pytest.raises(OSError):
            link_folder(source, target)
    assert linked and not target.exists()
    link_folder(source, target)
    assert {path.name for path in target.iterdir()} == {"1.csv", "2.csv"}
