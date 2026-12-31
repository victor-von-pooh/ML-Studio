"""
前の問いで選んだモデルを, 作り直さずに「使ってよいか」の答えに使うテスト

どの行で測ったか, 学習に使った行が混ざっていないかは, 問題の設定と推論の段階が決め
る. 段階を代わりのものに替えると確かめられないので, 本物の段階をつないで動かす. 学習
だけは, 重みを決めた小さなモデルで済ませる
"""

import copy
import json
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import ml_quest
import numpy as np
import pytest
import torch
import yaml
from ml_quest import MEASURE_METHOD_NAMES
from PIL import Image
from test_measures import sent_evidence
from test_mobile import build_app
from test_theme_lineup import SIDE, Models
from test_theme_masks import FIRST

from ml_studio import theme_borrows, theme_traces
from ml_studio.stages import StageError, read_results
from ml_studio.theme_borrows import NO_LENT, NO_LENT_NEXT, borrows_from
from ml_studio.theme_columns import fill_columns
from ml_studio.theme_looks import CHOSEN, PICKED_BOTH_WIDTH, PICKED_WIDTH
from ml_studio.theme_measures import OTHER_PICK, Measures
from ml_studio.theme_records import FORMAT_VERSION, Theme, can_borrow
from ml_studio.theme_reports import (
    LENT_NAME,
    LENT_ROWS,
    LENT_UNMEASURED,
    REMAKE_LENT,
)
from ml_studio.theme_results import NO_RESULT, Measured, is_renewed
from ml_studio.theme_rows import UNFINISHED, Unmatched, write_sides

# 次の問い
CHOOSE = {
    "text": "どちらが良いか",
    "kind": "choose",
    "compare": ["新しいモデル", "前のモデル"],
}
CHOOSING = {**CHOOSE, "margin": 0.0}
USABLE = {"text": "使ってよいか", "kind": "usable", "line": 0.7}


class Chain(Models):
    """答えを確定しながら, 問いを続けられる ML-Studio"""

    # 簡単なやり方がいつも答える値
    usual = "no"

    def infer(self, problem: str, name: str, *parts: Any) -> str:
        """
        推論まで済ませ, 簡単なやり方の成績の表も置く関数

        Parameters
        ----------
        problem: str
            問題の識別子
        name: str
            モデルの名前
        *parts: Any
            Models.infer に渡す残りの値

        Returns
        ----------
        result: str
            推論の結果の識別子
        """
        made = super().infer(problem, name, *parts)
        run = self.root / f"trained-{problem}-{name}"
        (run / "run.json").write_text("{}", encoding="utf-8")
        (run / "evaluations").mkdir()
        row = {
            "rows": 10,
            "correct": 9,
            "trivial_correct": 5,
            "trivial_answer": self.usual,
        }
        table = {
            "name": "trivial_test",
            "split": "test",
            "kind": "table",
            "x": None,
            "columns": list(row),
            "rows": [row],
            "description": None,
            "baseline": "いつも一番多い答え",
            "guard": False,
            "epoch": 1,
            "created_at": "2026-01-01T09:00:00+09:00",
        }
        (run / "evaluations" / "trivial_test.json").write_text(
            json.dumps(table, ensure_ascii=False), encoding="utf-8"
        )

        return made

    def confirm(
        self,
        problem: str,
        question: dict[str, Any],
        then: Optional[dict[str, Any]] = None,
        chosen: Optional[str] = None,
        carries: Optional[str] = None,
        borrows: bool = True,
        answer: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        測った結果の下書きのまま答えを確定し, 次の問いへ進む関数

        Parameters
        ----------
        problem: str
            問題の識別子
        question: dict[str, Any]
            答える問い
        then: Optional[dict[str, Any]] = None
            次の問い. 進まなければ None
        chosen: Optional[str] = None
            並べたモデルから選んだものの, 推論の結果の識別子
        carries: Optional[str] = None
            次の問いに引き継ぐモデル (new か previous)
        borrows: bool = True
            次の問いで, 選んだモデルをそのまま使うか
        answer: Optional[str] = None
            書く答え. None なら下書きのまま

        Returns
        ----------
        answered: dict[str, Any]
            応答
        """
        path = f"/studio/problems/{problem}/answer"
        draft = self.call(
            "GET", path + (f"?chosen={chosen}" if chosen else "")
        )
        sent: dict[str, Any] = {"chosen": chosen} if chosen else {}
        if draft["theme"] is None:
            sent["evaluation"] = draft["draft"]["evaluation"]
        asked = {
            key: question[key]
            for key in ("kind", "line", "margin")
            if key in question
        }
        measured = self.measure(problem, **asked, **sent)
        # 「どうなっているか」には, 測れなくても答えられる
        described = question["kind"] == "describe"
        assert measured["measurement"] or described, measured["reason"]
        body = {
            **sent,
            "result": draft["result"]["id"],
            "measurement": measured["measurement"],
            "question": question,
            "conclusion": {
                "answer": answer or measured["draft"]["answer"],
                "verdict": measured["draft"]["verdict"],
                "evidence": sent_evidence(measured),
                "limits": measured["draft"]["limits"],
                "carries": carries,
            },
            "next_question": then,
            "borrows": borrows,
            **(
                {"goal": "解約を減らす"}
                if draft["theme"] is None
                else {"revision": draft["theme"]["revision"]}
            ),
            **({"previous": draft["previous"]["result"]} if carries else {}),
        }
        answered: dict[str, Any] = self.call("POST", path, body, 201)

        return answered

    def lead(
        self,
        new: str = "2 つの列",
        carries: str = "new",
        wide: bool = False,
        **changed: Any,
    ) -> tuple[str, str, dict[str, Any]]:
        """
        使えるかを確かめ, 2 つ目の問いでモデルを選び, 選んだモデルを使ってよいかの問いま
        で進める関数

        Parameters
        ----------
        new: str = "2 つの列"
            2 つ目の問いで作るモデルの名前. 1 つ目の問いのモデルは「1 つの列」
        carries: str = "new"
            選ぶモデル (new か previous)
        wide: bool = False
            2 つ目の問いの問題のデータに, 列を 1 つ足すか (モデルは使わない)
        **changed: Any
            2 つ目の問いに答えるときの, confirm の引数

        Returns
        ----------
        problem: str
            2 つ目の問いの問題の識別子
        following: str
            3 つ目の問いの問題の識別子
        answered: dict[str, Any]
            2 つ目の問いに答えた応答
        """
        self.begin()
        self.make(FIRST, "1 つの列")
        problem = self.confirm(FIRST, USABLE, CHOOSE)["next"]["problem"]
        if wide:
            self.choose(problem, self.widen(self.root / "churn.csv"))
            self.take(problem)
        self.make(problem, new)
        answered = self.confirm(
            problem, CHOOSING, USABLE, carries=carries, **changed
        )

        return problem, answered["next"]["problem"], answered

    def widen(self, table: Path) -> Path:
        """
        表に列を 1 つ足したものを書く関数

        Parameters
        ----------
        table: Path
            元の表

        Returns
        ----------
        place: Path
            書いた表
        """
        head, *lines = table.read_text("utf-8").splitlines()
        rows = [f"{line},{place % 7}" for place, line in enumerate(lines)]
        place = table.with_name(f"wide_{table.name}")
        place.write_text("\n".join([f"{head},extra", *rows]) + "\n", "utf-8")

        return place

    def grow(
        self,
        problem: str,
        line: float,
        wide: bool = False,
        count: int = 400,
    ) -> dict[str, Any]:
        """
        後から集めた行の入った表を作り, 評価に足す関数

        Parameters
        ----------
        problem: str
            答える問いの問題の識別子
        line: float
            使ってよい線
        wide: bool = False
            後から集めた表にも, 列を 1 つ足すか
        count: int = 400
            後から集めた行の数. 増やすと, 前に集めた行の後ろに続く

        Returns
        ----------
        grown: dict[str, Any]
            行を足す API の応答
        """
        whole = (self.root / "churn.csv").read_text("utf-8").splitlines()
        random = np.random.default_rng(1)
        values = random.normal(size=(400, 3))
        marks = values[:, 0] + values[:, 1] + random.normal(size=400) * 0.5
        rows = zip(values, marks, strict=True)
        fresh = [
            ",".join(
                [
                    f"n{place}",
                    *(f"{value:.4f}" for value in row),
                    "yes" if mark > 0 else "no",
                ]
            )
            for place, (row, mark) in enumerate(rows)
        ][:count]
        later = self.root / "later.csv"
        later.write_text("\n".join([*whole, *fresh]) + "\n", "utf-8")
        seen = self.measure(problem, line=line)
        assert seen["items"]["reason"] is None
        body = {
            "data": {
                "source": str(self.widen(later) if wide else later),
                "options": {},
            },
            "kind": "usable",
            "line": line,
            "measurement": seen["measurement"],
            "revision": self.draft(problem)["theme"]["revision"],
        }
        path = f"/studio/problems/{problem}/evaluation-items"
        grown: dict[str, Any] = self.call("POST", path, body)

        return grown

    def repaint(self) -> Path:
        """
        図形の画像の明るさを 1 だけ変え, 名前も変えたフォルダを置く関数

        名前が変わると, 学習に使う画像の選ばれ方も変わる. フォルダの名前と更新時刻は元と
        同じになるので, 中身を見なければ見分けられない

        Returns
        ----------
        folder: Path
            置いたフォルダ
        """
        folder = self.root / "repainted" / "shapes"
        shutil.copytree(self.root / "shapes", folder)
        for path in sorted(folder.rglob("*.png")):
            with Image.open(path) as image:
                values = np.asarray(image).copy()
            values[..., 1] += 1
            Image.fromarray(values).save(path.with_name(f"new-{path.name}"))
            path.unlink()

        return folder

    def question(self, problem: str) -> dict[str, Any]:
        """
        問題の付いた問いを, テーマのファイルから読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        question: dict[str, Any]
            問い
        """
        questions = yaml.safe_load(self.record().read_text("utf-8"))[
            "questions"
        ]

        return dict(
            next(item for item in questions if item["problem"] == problem)
        )

    def drop(self, path: str) -> None:
        """
        消す API を呼ぶ関数

        Parameters
        ----------
        path: str
            /api の後のパス

        Returns
        ----------
        None
        """
        response = self.client.delete(f"/api{path}")
        assert response.is_success, response.text

    def record(self) -> Path:
        """
        テーマのファイルの場所を返す関数

        Returns
        ----------
        place: Path
            theme.yaml
        """
        (place,) = self.root.rglob("theme.yaml")

        return place

    def forget(self) -> None:
        """
        評価を, 取り分けたモデルを記録するようになる前のものにする関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        record = yaml.safe_load(self.record().read_text("utf-8"))
        for item in record["evaluations"]:
            assert item["set_aside"].pop("bundle")
        written = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
        self.record().write_text(written, "utf-8")


@pytest.fixture
def studio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Chain:
    """
    本物の段階をつないだ ML-Studio を用意する関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    studio: Chain
        ML-Studio
    """
    (tmp_path / "empty").mkdir()

    return Chain(tmp_path, build_app(tmp_path, monkeypatch, None))


def rows_of(found: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """
    測った表の行を, 名前で引けるようにする関数

    Parameters
    ----------
    found: dict[str, Any]
        測った応答

    Returns
    ----------
    rows: dict[str, dict[str, Any]]
        名前ごとの行
    """
    return {row["name"]: row for row in found["report"]["rows"]}


@pytest.mark.parametrize(
    ("carries", "answer", "name"),
    [
        ("new", None, "2 つの列"),
        ("previous", None, "1 つの列"),
        # 今のやり方を続けると答えても, 確かめるのは引き継ぐと選んだモデル
        ("previous", "今のやり方を続ける。", "1 つの列"),
    ],
)
def test_chosen_model(
    studio: Chain, carries: str, answer: Optional[str], name: str
) -> None:
    """
    選んだモデルを, 次の問いの問題で作り直さずに測って答えられ, どのモデルかが画面と記録
    に残ることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    carries: str
        選ぶモデル
    answer: Optional[str]
        選んだときに書く答え. None なら下書きのまま
    name: str
        選んだモデルの名前

    Returns
    ----------
    None
    """
    problem, following, answered = studio.lead(carries=carries, answer=answer)
    assert answered["next"]["borrows"]
    maker = problem if carries == "new" else FIRST
    # ホームと問題のページも, 推論の結果を待たずに答えの画面へ案内できる
    card = studio.call("GET", f"/studio/problems/{following}")
    assert (
        card["theme"]["borrows"]
        and answered["theme"]["questions"][2]["borrows"]
    )
    draft = studio.draft(following)
    assert draft["lends"] and studio.draft(problem)["lends"]
    lent = draft["lent"]
    assert (lent["bundle"]["name"], lent["problem"]["id"]) == (name, maker)
    assert lent["question"]["text"] == CHOOSE["text"]
    assert lent["problem"]["name"] and lent["result"] == draft["result"]["id"]
    # この問題で比べる前のモデルは無く, 引き継ぎ直すことも無い
    assert not draft["compares"] and draft["previous"] is None

    found = studio.measure(following, line=0.7)
    assert found["report"]["lead"].startswith(LENT_ROWS)
    # 選んだモデルどうしを比べた行は出さない
    names = set(rows_of(found))
    assert LENT_NAME in names and not names & {"新しいモデル", "前のモデル"}
    assert found["draft"]["verdict"] == "good"
    confirmed = studio.confirm(following, USABLE, CHOOSE)
    saved = studio.question(following)["conclusions"][-1]
    assert saved["borrowed"] == {
        "question": lent["question"]["id"],
        "problem": maker,
        "result": lent["result"],
    }
    assert saved["candidates"] == [] and CHOSEN.format(2) in saved["limits"][0]
    (past,) = confirmed["theme"]["questions"][2]["conclusions"]
    assert past["borrowed"]["problem"]["id"] == maker

    # 次の問いで比べる相手は, 確かめたモデル
    after = confirmed["next"]["problem"]
    assert not confirmed["next"]["borrows"]
    studio.make(after, "関係の無い列")
    compared = studio.measure(after, kind="choose", margin=0.0)
    assert (
        rows_of(compared)["前のモデル"]["value"]
        == (rows_of(found)[LENT_NAME]["value"])
    )
    assert compared["draft"]["answer"].startswith("前のモデルのままにします。")


def test_theme_conclusion(studio: Chain) -> None:
    """
    テーマの API から答えを確定しても, 使ったモデルと比べた数と, 選んだことによる限界が残
    ることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    problem, following, answered = studio.lead()
    found = studio.measure(following, line=0.7)
    path = (
        f"/studio/themes/{answered['theme']['id']}/questions/"
        f"{answered['next']['question']}/conclusions"
    )
    body = {
        "answer": "使ってよい。",
        "verdict": "good",
        "evidence": sent_evidence(found),
        "limits": [],
        "revision": answered["theme"]["revision"],
    }
    studio.call("POST", path, body, 201)
    (saved,) = studio.question(following)["conclusions"]
    assert saved["borrowed"]["problem"] == problem
    assert saved["candidates"] == []
    assert CHOSEN.format(2) in saved["limits"][0]


def test_wider_interval(studio: Chain) -> None:
    """
    選んだモデルをそのまま測ったときだけ, 比べた数に合わせて幅を広げ, 同じ重みのモデルを
    作り直したら, 今までの幅で答え, 選んだことの限界も足さないことを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    _, following, _ = studio.lead()
    lent = studio.measure(following, line=0.82)
    row = rows_of(lent)[LENT_NAME]
    assert lent["report"]["width"] == PICKED_WIDTH.format(2)
    # 広げた幅では線をまたぐ. 件を足せば決まるかもしれない
    assert lent["verdicts"] == [] and lent["undecided"]
    assert lent["items"]["reason"] is None
    studio.confirm(following, USABLE)

    studio.make(following, "2 つの列")
    draft = studio.draft(following)
    assert draft["lent"] is None and draft["renewed"]
    own = studio.measure(following, line=0.82)
    remade = rows_of(own)["新しいモデル"]
    assert remade["value"] == row["value"]
    low, high = map(float, remade["width"].split("〜"))
    wide_low, wide_high = map(float, row["width"].split("〜"))
    assert wide_low < 0.82 < low and high < wide_high
    assert own["draft"]["verdict"] == "good" and own["fixed"] == []
    assert own["report"]["width"] == "幅は 90% 信頼区間です。"
    # 作り直したモデルで答えると, 前のモデルに戻らない
    studio.confirm(following, {**USABLE, "line": 0.82})
    saved = studio.question(following)["conclusions"]
    assert [bool(item["borrowed"]) for item in saved] == [True, False]
    studio.drop(f"/infer/results/{draft['result']['id']}")
    assert studio.draft(following)["lent"] is None


@pytest.mark.parametrize("kind", ["clean", "edited", "same", "following"])
def test_learned_rows(studio: Chain, kind: str) -> None:
    """
    選んだモデルが評価用の行を学習に使ったかを, 答える問いの問題でなく, モデルを作った問
    題のデータで確かめることを確かめる関数

    確かめられないモデルは「どれにするか」で選べないので, 選んだことにする記録は, ファイ
    ルを直して作る

    Parameters
    ----------
    studio: Chain
        ML-Studio
    kind: str
        選んだモデルの学習に, 評価用の行が入っていなければ clean, 値を少し変えて入ってい
        れば edited, そのまま入っていれば same. 選んだモデルには入っていなくて, 答える問
        いの問題のデータにだけあれば following

    Returns
    ----------
    None
    """
    problem, following, _ = studio.lead()
    clean = studio.draft(following)["lent"]["result"]
    whole = studio.root / "churn.csv"
    head, *lines = whole.read_text("utf-8").splitlines()
    edited = studio.root / "edited.csv"
    changed = [
        line.replace(",yes", "1,yes").replace(",no", "1,no") for line in lines
    ]
    edited.write_text("\n".join([head, *changed]) + "\n", "utf-8")
    if kind == "edited":
        studio.choose(problem, edited)
    elif kind == "following":
        studio.choose(following, edited)
    made = studio.make(problem, "1 つの列", whole if kind == "same" else None)
    record = studio.record().read_text("utf-8")
    assert clean in record
    studio.record().write_text(record.replace(clean, made), "utf-8")

    draft = studio.draft(following)
    lent = draft["lent"]
    assert (lent["problem"]["id"], lent["result"]) == (problem, made)
    found = studio.measure(following, line=0.6)
    limits = found["draft"]["limits"]
    if kind in ("clean", "following"):
        assert found["draft"]["verdict"] == "good" and limits == []
        return

    assert "good" not in found["verdicts"], found
    if kind == "edited":
        # どちらの問題のデータのことかと, この画面でできることが分かる文にする
        (reason,) = [item for item in limits if "180 行あります" in item]
        assert reason.startswith("そのモデルを作った問題のデータに、")
    body = {
        "result": made,
        "measurement": found["measurement"],
        "question": {**USABLE, "line": 0.6},
        "conclusion": {
            "answer": "使ってよい。",
            "verdict": "good",
            "evidence": sent_evidence(found),
            "limits": limits,
        },
        "next_question": None,
        "revision": draft["theme"]["revision"],
    }
    path = f"/studio/problems/{following}/answer"
    refusal = studio.call("POST", path, body, 400)
    assert refusal["detail"]


def test_changed_data(studio: Chain) -> None:
    """
    モデルを作った後に, 評価用の行を取り分けた問題のデータが変わっても, 答える問いの問題
    のデータを入れ直しても, 選んだモデルの答えは変わらないことを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    table = studio.root / "churn.csv"
    studio.begin()
    studio.make(FIRST, "1 つの列")
    problem = studio.confirm(FIRST, USABLE, CHOOSE)["next"]["problem"]
    # 並びを替えて列を足した表を入れ直し, 評価用の行を除いてから学習する
    head, *lines = table.read_text("utf-8").splitlines()
    again = studio.root / "again.csv"
    again.write_text("\n".join([head, *lines[::-1]]) + "\n", "utf-8")
    studio.choose(problem, studio.widen(again))
    studio.take(problem)
    studio.make(problem, "2 つの列")
    following = studio.confirm(problem, CHOOSING, USABLE, carries="new")[
        "next"
    ]["problem"]
    before = studio.measure(following, line=0.7)
    assert before["draft"]["verdict"] == "good"
    assert "前のデータに無かった列（extra）の値" in before["report"]["lead"]

    # 作り直すつもりで, この問いの問題に別の表を入れた. まだ推論していない
    fewer = studio.root / "fewer.csv"
    fewer.write_text("\n".join([head, *lines[:-100]]) + "\n", "utf-8")
    studio.choose(following, fewer)
    studio.take(following)
    after = studio.measure(following, line=0.7)
    assert after["draft"]["verdict"] == "good"
    assert after["report"] == before["report"]

    # 前のモデルに選び直す. 評価用の行は, そのモデルを作った問題から取り分けてある
    studio.confirm(problem, CHOOSING, carries="previous", answer="前のまま")
    assert studio.draft(following)["lent"]["problem"]["id"] == FIRST
    first = studio.measure(following, line=0.7)
    assert first["draft"]["verdict"] == "good"
    studio.choose(FIRST, fewer)
    later = studio.measure(following, line=0.7)
    assert later["draft"]["verdict"] == "good"
    assert later["draft"]["limits"] == first["draft"]["limits"]


def test_chosen_again(studio: Chain) -> None:
    """
    前の問いで選び直すと, 新しい結果が出たときと同じに確定し直してもらい, 前に確定した記
    録は書き換えないことを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    problem, following, answered = studio.lead()
    studio.confirm(following, USABLE)
    before = studio.question(following)
    seen = studio.draft(following)
    assert not seen["renewed"]

    def renewals() -> list[bool]:
        # 問題のページと, ホームの一覧
        page = studio.call("GET", f"/studio/problems/{following}")
        items = studio.call("GET", "/studio/problems")["items"]
        (card,) = [item for item in items if item["id"] == following]
        return [item["theme"]["renewed"] for item in (page, card)]

    theme = answered["theme"]["id"]

    # 答えを書き直しても, 選んだモデルが同じなら, 前の答えのままでよい
    path = f"/studio/themes/{theme}/questions/{before['id']}/kept"
    studio.confirm(problem, CHOOSING, carries="new", answer="やはり新しい方")
    draft = studio.draft(following)
    assert not draft["renewed"] and renewals() == [False, False]
    marked = studio.call("GET", f"/studio/themes/{theme}")["questions"][2]
    assert marked["marks"]
    studio.call("POST", path, {"revision": draft["theme"]["revision"]})

    studio.confirm(problem, CHOOSING, None, carries="previous")
    draft = studio.draft(following)
    assert draft["renewed"] and draft["lent"]["bundle"]["name"] == "1 つの列"
    assert renewals() == [True, True]
    found = studio.measure(following, line=0.7)
    assert not found["keeps"]
    # 選び直す前の答えのまま続けることはできない
    reply = studio.call(
        "POST", path, {"revision": draft["theme"]["revision"]}, 409
    )
    assert reply["detail"].startswith(OTHER_PICK)
    assert studio.question(following)["conclusions"] == before["conclusions"]

    studio.confirm(following, USABLE)
    first, second = studio.question(following)["conclusions"]
    assert first == before["conclusions"][0]
    assert second["borrowed"]["problem"] == FIRST
    assert not studio.draft(following)["renewed"]


def test_remake(studio: Chain) -> None:
    """
    そのまま使わないと選ぶか, 選んだモデルを使える問いでなければ, 今までと同じに, 推論の
    結果が無いと伝えることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    _, following, answered = studio.lead(borrows=False)
    assert not answered["next"]["borrows"]
    assert not studio.question(following)["borrows"]
    draft = studio.draft(following)
    assert draft["lent"] is None and draft["result"] is None
    assert draft["undecided"]["reason"] == NO_RESULT
    card = studio.call("GET", f"/studio/problems/{following}")
    assert not card["theme"]["borrows"]


def test_scope(studio: Chain) -> None:
    """
    選んだモデルをそのまま使えるのが, 「どれにするか」の次に, 取り分けた同じ評価で「使っ
    てよいか」を調べる問いだけであることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    studio.lead()
    record = yaml.safe_load(studio.record().read_text("utf-8"))

    def can(place: str, order: int, **change: Any) -> bool:
        changed = copy.deepcopy(record)
        changed[place][order].update(change)
        theme = Theme.model_validate(changed)
        names = {FIRST, *(item.problem or "" for item in theme.questions)}
        found = can_borrow(theme, theme.questions[2])
        # 使えない問いでは, 使うと書いてあっても借りない
        assert borrows_from(theme, theme.questions[2], names) == found
        return found

    assert can("questions", 2)
    for method in set(MEASURE_METHOD_NAMES) - {"fixed"}:
        assert not can("evaluations", 0, method=method)
    assert not can("evaluations", 0, set_aside=None)
    assert not can("questions", 2, evaluation=None)
    for kind in ("choose", "describe"):
        assert not can("questions", 2, kind=kind)
    for kind in ("usable", "describe"):
        assert not can("questions", 1, kind=kind)


@pytest.mark.parametrize("gone", ["result", "problem"])
def test_lost_model(studio: Chain, gone: str) -> None:
    """
    選んだモデルが消えたら, 別のモデルに黙って替えず, 作り直すことを案内することと, 問題
    を消す前に, そのまま使っている問いが分かることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    gone: str
        消す物

    Returns
    ----------
    None
    """
    problem, following, _ = studio.lead()
    owned = f"/studio/problems/{problem}/owned"
    asked = {"text": USABLE["text"], "answered": False}
    assert studio.call("GET", owned)["borrowers"] == [asked]
    assert (
        studio.call("GET", f"/studio/problems/{FIRST}/owned")["borrowers"]
        == []
    )
    studio.confirm(following, USABLE)
    assert studio.call("GET", owned)["borrowers"] == [
        {**asked, "answered": True}
    ]
    # 前の問いの答えを書き直すと, 選んだモデルが同じでも, 見直しの印が付く
    studio.confirm(problem, CHOOSING, carries="new", answer="やはり新しい方")
    lent = studio.draft(following)["lent"]
    before = studio.question(following)["conclusions"]
    if gone == "result":
        studio.drop(f"/infer/results/{lent['result']}")
    else:
        studio.drop(f"/problem/problems/{problem}")
    draft = studio.draft(following)
    assert draft["result"] is None and draft["lent"] is None
    assert draft["undecided"]["reason"] == NO_LENT
    assert draft["undecided"]["next"] == NO_LENT_NEXT
    assert draft["verdicts"] == []
    assert studio.question(following)["conclusions"] == before
    # 作った問題が無ければ, ホームと問題のページは段階を進めることを先に案内する
    card = studio.call("GET", f"/studio/problems/{following}")
    assert card["theme"]["borrows"] == (gone == "result")
    # 前の答えのまま続けられないことも, 同じ訳で伝える
    refused = studio.call(
        "POST",
        f"/studio/themes/{draft['theme']['id']}/questions/"
        f"{studio.question(following)['id']}/kept",
        {"revision": draft["theme"]["revision"]},
        409,
    )
    assert NO_LENT in refused["detail"]
    # 作り直せば, そのモデルで答えられる
    studio.make(following, "2 つの列")
    assert studio.measure(following, line=0.7)["draft"]["verdict"] == "good"
    # 自分のモデルができた問いは, もう使っていない
    if gone == "result":
        assert studio.call("GET", owned)["borrowers"] == []


def test_unmeasured_model(studio: Chain) -> None:
    """
    選んだモデルを測れなければ, 推論の結果の判定で「使ってよい」と答えられず, この問題で
    作り直すことを案内することを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    problem, following, _ = studio.lead()
    for place in studio.root.rglob("*.pt"):
        if place.is_relative_to(studio.root / f"trained-{problem}-2 つの列"):
            place.unlink()
    for place in (studio.root / "home").rglob("*.pt"):
        place.unlink()
    found = studio.measure(following, line=0.7)
    assert found["measurement"] is None and found["verdicts"] == []
    assert found["undecided"]["reason"].startswith(LENT_UNMEASURED)
    assert found["undecided"]["next"] == REMAKE_LENT


@pytest.mark.parametrize("mark", ["chain", "part"])
def test_parted_result(
    studio: Chain, monkeypatch: pytest.MonkeyPatch, mark: str
) -> None:
    """
    段に分けたモデルの結果は, 評価用の行で測れないので, 選んだモデルとして使わないことを
    確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    monkeypatch: pytest.MonkeyPatch
        関数の差し替え
    mark: str
        段をつないだ結果なら chain, 1 つの段だけの結果なら part

    Returns
    ----------
    None
    """
    _, following, _ = studio.lead()
    assert studio.draft(following)["lent"]

    async def parted(*given: Any, **options: Any) -> list[dict[str, Any]]:
        items = await read_results(*given, **options)
        return [{**item, mark: "段 1"} for item in items]

    monkeypatch.setattr(theme_borrows, "read_results", parted)
    draft = studio.draft(following)
    assert draft["lent"] is None and draft["verdicts"] == []
    assert draft["undecided"]["reason"] == NO_LENT


def test_unpassed_rows(studio: Chain) -> None:
    """
    次の問いの問題のデータから評価用の行を除けなかったときも, 選んだモデルは測れることと,
    借りて答えた後にこの問題でできた結果は, 時刻が読めなくても新しい結果とすることを確か
    める関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    _, following, _ = studio.lead()
    record = yaml.safe_load(studio.record().read_text("utf-8"))
    record["questions"][2]["passed"] = {"reason": "行を除けませんでした。"}
    studio.record().write_text(yaml.safe_dump(record), "utf-8")
    found = studio.measure(following, line=0.7)
    assert found["draft"]["verdict"] == "good"
    assert LENT_NAME in rows_of(found)

    studio.confirm(following, USABLE)
    record = yaml.safe_load(studio.record().read_text("utf-8"))
    question = Theme.model_validate(record).questions[2]
    made = {"id": "20260101-090000-000000", "created_at": None}
    assert is_renewed(following, [made], question)


@pytest.mark.parametrize("wide", [False, True])
def test_more_rows(studio: Chain, wide: bool) -> None:
    """
    言い切れなければ, 選んだモデルが学習に使っていない件を評価に足して測り直せ, 学習に使
    った行はモデルを作った問題のデータで見分けることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    wide: bool
        モデルを作った問題のデータに, 列を足してあるか

    Returns
    ----------
    None
    """
    problem, following, _ = studio.lead(wide=wide)
    # 答える問いの問題のデータを替えても, 照らすデータは替わらない
    small = studio.root / "small.csv"
    head, *lines = (studio.root / "churn.csv").read_text("utf-8").splitlines()
    small.write_text("\n".join([head, *lines[:40]]) + "\n", "utf-8")
    studio.choose(following, small)
    grown = studio.grow(following, 0.82, wide)
    # 列を足した表では, 値の近い行が学習に使った行と見分けられないことがある
    assert grown["before"] == 180 and grown["added"] in range(390, 401)
    found = studio.measure(following, line=0.82)
    width = found["report"]["width"]
    assert width == PICKED_BOTH_WIDTH.format(2, 1)
    assert found["added_rows"] == grown["added"]
    assert found["draft"]["verdict"] == "good", found
    record = yaml.safe_load(studio.record().read_text("utf-8"))
    (added,) = record["evaluations"][-1]["added"]
    assert (added["problem"], added["maker"]) == (following, problem)
    # 確かめるのは, 選んだモデルと, 評価用の行を取り分けたモデル
    checked = [item["problem"] for item in added["models"]]
    assert checked == [problem, FIRST]
    line = {**USABLE, "line": 0.7}
    studio.confirm(following, line)
    limits = studio.question(following)["conclusions"][-1]["limits"]
    assert any(CHOSEN.format(2) in item for item in limits)


def test_lost_rows(studio: Chain) -> None:
    """
    モデルを作った問題のデータに無くて, 行を足すときに評価から外した行を, 前の問いで足し
    たときも, 選んだモデルを測った結果で伝えることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    studio.begin()
    studio.make(FIRST, "1 つの列")
    problem = studio.confirm(FIRST, USABLE, CHOOSE)["next"]["problem"]
    whole = (studio.root / "churn.csv").read_text("utf-8").splitlines()
    fewer = studio.root / "fewer.csv"
    fewer.write_text("\n".join(whole[:-100]) + "\n", "utf-8")
    studio.choose(problem, studio.widen(fewer))
    studio.take(problem)
    studio.make(problem, "2 つの列")
    following = studio.confirm(problem, CHOOSING, USABLE, carries="new")[
        "next"
    ]["problem"]
    # 列を足した表でも, 一度足した後に, もう一度足せる
    for count in (60, 400):
        studio.grow(following, 0.87, True, count)
    seen = studio.measure(following, line=0.82)["report"]
    assert (
        "そのモデルを作った問題のデータに無い 25 行は外しました"
        in seen["lead"]
    )

    record = yaml.safe_load(studio.record().read_text("utf-8"))
    added = record["evaluations"][-1]["added"]
    assert len(added) == 2 and added[0]["lost"]
    # 選んだモデルのために, 前の問いで足した行だったことにする
    for item in added:
        item.update(problem=problem, maker=None)
    studio.record().write_text(yaml.safe_dump(record), "utf-8")
    assert studio.measure(following, line=0.82)["report"] == seen


def test_older_record(studio: Chain) -> None:
    """
    そのまま使うかを残すようになる前のテーマを読め, その問いでは今までと同じに答えること
    を確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    _, following, _ = studio.lead()
    record = yaml.safe_load(studio.record().read_text("utf-8"))
    assert record["format_version"] == FORMAT_VERSION == 19
    record["format_version"] = 17
    for question in record["questions"]:
        del question["borrows"]
        for conclusion in question["conclusions"]:
            del conclusion["borrowed"], conclusion["candidates"]
    studio.record().write_text(
        yaml.safe_dump(record, allow_unicode=True), "utf-8"
    )
    draft = studio.draft(following)
    assert draft["lent"] is None
    assert draft["undecided"]["reason"] == NO_RESULT
    assert draft["theme"]["questions"][1]["conclusions"][0]["answer"]


def test_uncounted_models(studio: Chain) -> None:
    """
    比べたモデルの数を残すようになる前の答えでは, 答えを確定するまでに推論したモデルを,
    前の問いまで遡って数えることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    studio.begin()
    studio.make(FIRST, "関係の無い列")
    studio.make(FIRST, "1 つの列")
    problem = studio.confirm(FIRST, USABLE, CHOOSE)["next"]["problem"]
    studio.make(problem, "2 つの列")
    following = studio.confirm(problem, CHOOSING, USABLE, carries="new")[
        "next"
    ]["problem"]
    record = yaml.safe_load(studio.record().read_text("utf-8"))
    first, second = [
        record["questions"][place]["conclusions"][0] for place in (0, 1)
    ]
    del first["candidates"], second["candidates"]
    # 1 つ目の問いに答えたのが, どのモデルの推論よりも前なら, そのモデルは比べていない
    earlier = datetime.fromisoformat(first["confirmed_at"])
    for ago, count in ((timedelta(), 3), (timedelta(hours=1), 2)):
        first["confirmed_at"] = (earlier - ago).isoformat()
        studio.record().write_text(yaml.safe_dump(record), "utf-8")
        assert studio.draft(following)["lent"]["count"] == count


def test_kept_count(studio: Chain) -> None:
    """
    選ばなかったモデルの結果を消してから答えを確定し直しても, 比べた数は減らず, 前の問い
    でモデルを足して選び直すと, その先の問いの数も増えることを確かめる関数

    減ると幅が狭くなり, 言い切れなかったものが「使ってよい」に変わる

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    line = {**USABLE, "line": 0.82}
    studio.begin()
    best = studio.make(FIRST, "1 つの列")
    others = [studio.make(FIRST, "関係の無い列")]
    asked = {**CHOOSING, "compare": ["新しいモデル", "ほかのモデル"]}
    problem = studio.confirm(FIRST, asked, CHOOSE, chosen=best)["next"][
        "problem"
    ]
    remade = studio.make(problem, "2 つの列")
    others.append(studio.make(problem, "関係の無い列"))
    following = studio.confirm(
        problem, CHOOSING, line, chosen=remade, carries="new"
    )["next"]["problem"]
    before = studio.measure(following, line=0.82)
    assert studio.draft(following)["lent"]["count"] == 4
    assert before["verdicts"] == [] and before["undecided"]

    for result in others:
        studio.drop(f"/infer/results/{result}")
    studio.confirm(problem, CHOOSING, chosen=remade, carries="new")
    assert studio.draft(following)["lent"]["count"] == 4
    after = studio.measure(following, line=0.82)
    assert after["verdicts"] == [] and after["report"] == before["report"]

    # 前の前の問いで, もう 1 つ作って選び直す
    better = studio.make(FIRST, "2 つの列")
    studio.confirm(FIRST, asked, chosen=better)
    assert studio.draft(following)["lent"]["count"] == 5


def test_unmeasured_count(
    studio: Chain, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    評価用の行で測れないまま確定した問いのモデルも, 比べた数に入り, 後で結果を消しても減ら
    ないことを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    monkeypatch: pytest.MonkeyPatch
        測る呼び出しの差し替え

    Returns
    ----------
    None
    """

    async def fail(*_: Any, **__: Any) -> Measured:
        return Measured(None, "測れませんでした。")

    studio.begin()
    other = studio.make(FIRST, "関係の無い列")
    studio.make(FIRST, "1 つの列")
    asked = {"text": "どこまで当たるか", "kind": "describe"}
    with monkeypatch.context() as patch:
        patch.setattr(Measures, "measure", fail)
        problem = studio.confirm(FIRST, asked, CHOOSE)["next"]["problem"]
    studio.drop(f"/infer/results/{other}")
    studio.make(problem, "2 つの列")
    following = studio.confirm(problem, CHOOSING, USABLE, carries="new")[
        "next"
    ]["problem"]
    assert studio.draft(following)["lent"]["count"] == 3


@pytest.mark.parametrize(
    "kind", ["edited", "reverted", "swapped", "lost", "gone", "known"]
)
def test_changed_before_learning(studio: Chain, kind: str) -> None:
    """
    評価用の行を取り分けた問題で, 値を少し変えた評価用の行を後から学習したモデルでは「使っ
    てよい」と答えられず, 取り分けた時の表で学習したモデルなら, その表が後で消えても,
    残りの行の表か, そのモデルで取り分けた記録があれば答えられることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    kind: str
        値を変えた表に入れ直して学習したなら edited, その後に元の表に戻したなら reverted, 残
        りの行の表がその表に書き換わったなら swapped. 学習した後に, 取り分ける前の表が消え
        たなら lost, 残りの行の表も消えて, 問題のデータも書き換わったなら gone と known.
        known だけは, 取り分けたモデルの記録がある

    Returns
    ----------
    None
    """
    studio.begin()
    whole = studio.root / "churn.csv"
    head, *lines = whole.read_text("utf-8").splitlines()
    changed = [
        line.replace(",yes", "1,yes").replace(",no", "1,no") for line in lines
    ]
    text = "\n".join([head, *changed[::-1]]) + "\n"
    studio.make(FIRST, "1 つの列")
    problem = studio.confirm(FIRST, USABLE, CHOOSE)["next"]["problem"]
    if kind in ("edited", "reverted", "swapped"):
        edited = studio.root / "edited.csv"
        edited.write_text(text, "utf-8")
        studio.choose(FIRST, edited)
        studio.make(FIRST, "2 つの列")
        # 評価用の行を取り分けた問いでも同じ
        first = studio.measure(FIRST, line=0.6)
        assert "good" not in first["verdicts"]
        (reason,) = [
            item
            for item in first["draft"]["limits"]
            if "180 行あります" in item
        ]
        assert reason.startswith("この問題のデータに、")
        assert "前の問題" not in str(first)
        studio.confirm(FIRST, USABLE)
    if kind == "reverted":
        studio.choose(FIRST, whole)
    studio.make(problem, "関係の無い列")
    following = studio.confirm(
        problem, CHOOSING, USABLE, carries="previous", answer="前のまま"
    )["next"]["problem"]
    record = yaml.safe_load(studio.record().read_text("utf-8"))
    made = record["evaluations"][0]["set_aside"]
    if kind == "swapped":
        Path(made["rest"]["source"]).write_text(text, "utf-8")
    if kind in ("lost", "gone"):
        studio.forget()
    if kind in ("lost", "gone", "known"):
        for name in ("original", "rest")[: 1 if kind == "lost" else 2]:
            Path(made[name]["source"]).unlink()
    if kind in ("gone", "known"):
        whole.write_text(text, "utf-8")

    assert studio.draft(following)["lent"]["problem"]["id"] == FIRST
    found = studio.measure(following, line=0.6)
    assert ("good" in found["verdicts"]) is (kind in ("lost", "known")), found
    if kind == "edited":
        limits = found["draft"]["limits"]
        assert any(
            LENT_NAME in item or "モデルを作った問題" in item
            for item in limits
        )


def test_remembered_tables(
    studio: Chain, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    並べたモデルが何で学習したかを, 線を直すたびに確かめ直さないことを確かめる関数

    大きな表では 1 つに何秒も掛かる

    Parameters
    ----------
    studio: Chain
        ML-Studio
    monkeypatch: pytest.MonkeyPatch
        確かめる呼び出しを数えるための差し替え

    Returns
    ----------
    None
    """
    asked = []

    async def counted(*parts: Any) -> Any:
        asked.append((parts[-2].source, parts[-1][1]))
        return await fill_columns(*parts)

    monkeypatch.setattr(theme_traces, "fill_columns", counted)
    studio.begin()
    whole = studio.root / "churn.csv"
    studio.make(FIRST, "1 つの列")
    studio.make(FIRST, "2 つの列")
    sent = {"evaluation": studio.draft(FIRST)["draft"]["evaluation"]}
    for line in (0.6, 0.65):
        assert studio.measure(FIRST, line=line, **sent)["measurement"]
    # 評価用の行を取り分けたモデルは, 確かめるまでもない
    assert len(asked) == 1

    # 値を変えた表で学習したモデルは, 問題の今の表と残りの行の表の両方で確かめる
    studio.confirm(FIRST, USABLE, CHOOSE)
    edited = studio.root / "edited.csv"
    edited.write_text(whole.read_text("utf-8").replace(",yes", "1,yes"))
    studio.choose(FIRST, edited)
    studio.make(FIRST, "関係の無い列")
    studio.choose(FIRST, whole)
    asked.clear()
    for line in (0.6, 0.65):
        assert studio.measure(FIRST, line=line)["measurement"]
    assert len(asked) == len(set(asked)) == 2


@pytest.mark.parametrize("kind", ["kept", "changed", "silent"])
def test_unanswered_check(
    studio: Chain, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """
    列の値を入れる呼び出しだけが失敗して, 何で学習したかを確かめられないときも, 行を取り
    分けた時の表で学習したかで, 答えられるかが決まることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    monkeypatch: pytest.MonkeyPatch
        失敗する呼び出しへの差し替え
    kind: str
        値を変えた表に入れ直して学習した後に, 元の表に戻したなら changed, 行を取り分ける呼
        び出しも失敗するなら silent

    Returns
    ----------
    None
    """

    async def fail(*_: Any) -> None:
        raise StageError("infer", 503)

    async def refuse(*_: Any) -> None:
        raise Unmatched(UNFINISHED)

    studio.begin()
    whole = studio.root / "churn.csv"
    studio.make(FIRST, "1 つの列")
    problem = studio.confirm(FIRST, USABLE, CHOOSE)["next"]["problem"]
    if kind == "changed":
        head, *lines = whole.read_text("utf-8").splitlines()
        edited = studio.root / "edited.csv"
        moved = [
            line.replace(",yes", "1,yes").replace(",no", "1,no")
            for line in lines
        ]
        edited.write_text("\n".join([head, *moved[::-1]]) + "\n", "utf-8")
        studio.choose(FIRST, edited)
        studio.make(FIRST, "2 つの列")
        studio.confirm(FIRST, USABLE)
        studio.choose(FIRST, whole)
    studio.make(problem, "関係の無い列")
    following = studio.confirm(
        problem, CHOOSING, USABLE, carries="previous", answer="前のまま"
    )["next"]["problem"]
    # 前の問いで確かめたことを覚えていない, 立ち上げ直した後と同じにする
    studio.forget()
    monkeypatch.setattr(theme_traces, "rows_key", lambda _: (object(),))
    monkeypatch.setattr(theme_traces, "fill_columns", fail)
    if kind == "silent":
        monkeypatch.setattr(theme_traces, "write_sides", refuse)
    found = studio.measure(following, line=0.6)
    assert found["measurement"]
    assert ("good" in found["verdicts"]) is (kind == "kept")


@pytest.mark.parametrize("kind", ["early", "late", "left", "fewer"])
def test_repainted_images(studio: Chain, kind: str) -> None:
    """
    明るさを少し変えた画像で学習したモデルでは, その後に元のフォルダに戻しても, 「使って
    よい」と答えられないことを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    kind: str
        評価用の画像を取り分ける前に学習したなら early, 後に学習したなら late. 後に学習し
        て, フォルダを元に戻していなければ left. 元のフォルダから何枚か消した後に, 写して
        変えて学習したなら fewer

    Returns
    ----------
    None
    """
    studio.draw()
    studio.usual = "circle"
    shapes = studio.root / "shapes"
    # 学習するずっと前からあるフォルダにする
    for path in (shapes, *shapes.rglob("*")):
        os.utime(path, (0, 0))
    if kind != "fewer":
        changed = studio.repaint()
    studio.choose(FIRST, shapes)
    seen = (-1.0, 0.0, 1.0)
    if kind == "early":
        studio.choose(FIRST, changed)
        made = studio.sort(FIRST, "変えた画像で学習", seen)
        studio.choose(FIRST, shapes)
    honest = studio.sort(FIRST, "色を見る", seen)
    problem = studio.confirm(FIRST, USABLE, CHOOSE)["next"]["problem"]
    if kind == "early":
        # 残った結果で確定し直すと, 先に作ったモデルが答えになる
        studio.drop(f"/infer/results/{honest}")
    else:
        if kind == "fewer":
            for path in sorted(shapes.rglob("*.png"))[::20]:
                path.unlink()
            changed = studio.repaint()
        studio.choose(FIRST, changed)
        made = studio.sort(FIRST, "変えた画像で学習", seen)
    # 評価用の画像を取り分けた問いでも同じ. 元に戻す前も後も変わらない
    first = studio.measure(FIRST, line=0.7)
    assert first["measurement"] and "good" not in first["verdicts"]
    assert "前の問題" not in str(first)
    studio.confirm(FIRST, USABLE)
    if kind != "left":
        studio.choose(FIRST, shapes)
        first = studio.measure(FIRST, line=0.7)
        assert first["measurement"] and "good" not in first["verdicts"]

    studio.sort(problem, "いつも丸", (0.0, 0.0, 0.0))
    following = studio.confirm(
        problem, CHOOSING, USABLE, carries="previous", answer="前のまま"
    )["next"]["problem"]
    lent = studio.draft(following)["lent"]
    assert (lent["problem"]["id"], lent["result"]) == (FIRST, made)
    found = studio.measure(following, line=0.7)
    assert found["measurement"] and "good" not in found["verdicts"]
    # モデルを作った問題のデータは, この問いの画面では戻せない
    assert "戻して学習し直す" not in str(found)
    assert REMAKE_LENT in str(found)


def test_grown_folder(studio: Chain, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    評価用の画像を取り分けたモデルは, その後に問題のフォルダに画像を足しても, 答えを控えめ
    にせず, 足した画像も学習すると, 何を元に戻せばよいかを知らせることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    monkeypatch: pytest.MonkeyPatch
        確かめる呼び出しが要らないことを確かめるための差し替え

    Returns
    ----------
    None
    """
    asked = []

    async def counted(*parts: Any) -> Any:
        asked.append(parts[1])
        return await write_sides(*parts)

    seen = (-1.0, 0.0, 1.0)
    studio.draw()
    studio.usual = "circle"
    studio.sort(FIRST, "色を見る", seen)
    studio.confirm(FIRST, USABLE, CHOOSE)
    grown = studio.root / "grown"
    shutil.copytree(studio.root / "shapes", grown)
    picture = min(studio.repaint().rglob("*.png"))
    shutil.copy(picture, grown / picture.parent.name / "added.png")
    studio.choose(FIRST, grown)
    monkeypatch.setattr(theme_traces, "write_sides", counted)
    found = studio.measure(FIRST, line=0.7)
    assert not asked and found["draft"]["verdict"] == "good"

    studio.sort(FIRST, "足して学習", seen)
    found = studio.measure(FIRST, line=0.7)
    assert len(asked) == 1 and "good" not in found["verdicts"]
    (reason,) = [
        item for item in found["draft"]["limits"] if "1 件は、" in item
    ]
    assert "評価用に取り分ける前のデータにありません" in reason
    assert "評価用に取り分ける前と同じフォルダに戻して学習し直す" in reason


def test_repainted_next(studio: Chain) -> None:
    """
    2 つ目の問いでも, 明るさを少し変えた画像で学習したモデルでは, フォルダの名前と更新時刻
    が問題のデータと同じでも, 「使ってよい」と答えられないことを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio

    Returns
    ----------
    None
    """
    seen = (-1.0, 0.0, 1.0)
    studio.draw()
    studio.usual = "circle"
    shapes = studio.root / "shapes"
    for path in (shapes, *shapes.rglob("*")):
        os.utime(path, (0, 0))
    studio.choose(FIRST, shapes)
    studio.sort(FIRST, "色を見る", seen)
    problem = studio.confirm(
        FIRST, USABLE, {**USABLE, "text": "次も使えるか"}
    )["next"]["problem"]
    for path in sorted(shapes.rglob("*.png"))[::20]:
        path.unlink()
    studio.choose(problem, studio.repaint())
    studio.sort(problem, "変えた画像で学習", seen)
    studio.choose(problem, shapes)
    found = studio.measure(problem, line=0.7)
    assert found["measurement"] and "good" not in found["verdicts"]


@pytest.mark.parametrize("kind", ["same", "column", "image"])
def test_edited_columns(
    studio: Chain, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """
    画像と一緒に表の列も使うモデルでも, フォルダの名前と更新時刻を変えずに画像か列の値を変
    えて学習すると, 元に戻した後も「使ってよい」と答えられないことを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    monkeypatch: pytest.MonkeyPatch
        学習に渡す前処理に, 表の列を足すための差し替え
    kind: str
        学習するフォルダで変えるもの. 何も変えなければ same

    Returns
    ----------
    None
    """
    start = ml_quest.recipe_from

    def with_column(problem: Any) -> Any:
        found = start(problem)
        found["recipe"]["materials"] = [
            {"name": "size", "kind": "table", "columns": ["幅"]}
        ]
        found["recipe"]["steps"] = [
            {"op": "cast", "columns": ["幅"], "to": "float"},
            {"op": "standardize", "columns": ["幅"]},
        ]
        return found

    def blend(name: str) -> str:
        # 列は 2 つのクラスに同じだけ足すので, 答えは画像だけで決まる
        shape = [2, 3, SIDE, SIDE]
        spec = {
            "format_version": 1,
            "name": "blend",
            "inputs": {"x": {"shape": shape}, "size": {"shape": [2, 1]}},
            "nodes": {
                "head": {
                    "unit": "nn.Conv2d",
                    "inputs": "x",
                    "params": {
                        "in_channels": 3,
                        "out_channels": 2,
                        "kernel_size": SIDE,
                    },
                },
                "flat": {"unit": "nn.Flatten", "inputs": "head"},
                "sum": {
                    "unit": "op.Add",
                    "inputs": {"xs": ["flat", "size"]},
                },
            },
            "outputs": {"logits": "sum"},
        }
        seen = torch.tensor([-1.0, 0.0, 1.0]).reshape(3, 1, 1)
        square = seen.expand(3, SIDE, SIDE)
        weight = torch.stack([torch.zeros_like(square), square])
        return studio.infer(FIRST, name, spec, weight)

    monkeypatch.setattr(ml_quest, "recipe_from", with_column)
    studio.draw()
    studio.usual = "circle"
    shapes = studio.root / "shapes"
    names = sorted(
        str(path.relative_to(shapes)) for path in shapes.rglob("*.png")
    )
    rows = [f"{name},{10 + index / 8}" for index, name in enumerate(names)]
    table = "\n".join(["file_name,幅", *rows]) + "\n"
    (shapes / "metadata.csv").write_text(table, "utf-8")
    for path in (shapes, *shapes.rglob("*")):
        os.utime(path, (0, 0))
    studio.choose(FIRST, shapes)
    blend("元のデータで学習")
    studio.confirm(FIRST, USABLE, CHOOSE)

    changed = studio.root / "changed" / "shapes"
    shutil.copytree(shapes, changed)
    if kind == "column":
        moved = [
            f"{name},{11 + index / 8}" for index, name in enumerate(names)
        ]
        (changed / "metadata.csv").write_text(
            "\n".join(["file_name,幅", *moved]) + "\n", "utf-8"
        )
    if kind == "image":
        for path in changed.rglob("*.png"):
            with Image.open(path) as image:
                values = np.asarray(image).copy()
            values[..., 1] += 1
            Image.fromarray(values).save(path)
    for path in (changed, *changed.rglob("*")):
        os.utime(path, (0, 0))
    studio.choose(FIRST, changed)
    blend("変えたデータで学習")
    studio.choose(FIRST, shapes)
    found = studio.measure(FIRST, line=0.7)
    assert found["measurement"]
    assert ("good" in found["verdicts"]) is (kind == "same"), found


def test_images(studio: Chain, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    画像のフォルダでも, 初めの問いで 3 つから選んだモデルをそのまま使えることを確かめる関数

    Parameters
    ----------
    studio: Chain
        ML-Studio
    monkeypatch: pytest.MonkeyPatch
        取り分けられるかを確かめる呼び出しを数えるための差し替え

    Returns
    ----------
    None
    """
    asked = []

    async def counted(*parts: Any) -> Any:
        asked.append((parts[1], parts[-1]))
        return await write_sides(*parts)

    monkeypatch.setattr(theme_traces, "write_sides", counted)
    studio.draw()
    studio.usual = "circle"
    chosen = studio.sort(FIRST, "色を見る", (-1.0, 0.0, 1.0))
    others = [
        studio.sort(FIRST, "いつも丸", (0.0, 0.0, 0.0)),
        studio.sort(FIRST, "逆に答える", (1.0, 0.0, -1.0)),
    ]
    names = ["色を見る", "いつも丸", "逆に答える"]
    question = {**CHOOSING, "compare": names}
    following = studio.confirm(FIRST, question, USABLE, chosen=chosen)["next"][
        "problem"
    ]
    # 一番後に推論したモデルではなく, 選んだモデルを測る. 選ばなかったモデルの結果を片付
    # けても, 比べた数は減らない
    for result in others:
        studio.drop(f"/infer/results/{result}")
    lent = studio.draft(following)["lent"]
    assert (lent["problem"]["id"], lent["count"]) == (FIRST, 3)
    # モデルを作った問題を, 同じ中身の別のフォルダに選び直しても, 答えは変わらない
    shutil.copytree(studio.root / "shapes", studio.root / "copied")
    studio.choose(FIRST, studio.root / "copied")
    studio.measure(following, kind="usable", line=0.6)
    found = studio.measure(following, kind="usable", line=0.7)
    # 評価用の画像を取り分けたモデルのほかを 1 回ずつだけ確かめ, 書いたものは残さない
    assert len(asked) == len({bundle for bundle, _ in asked}) == 2
    for _, place in asked:
        assert place.parent.is_dir() and not place.exists()
    assert rows_of(found)[LENT_NAME]["value"] == "1.000"
    assert found["report"]["lead"].startswith(LENT_ROWS)
    assert found["draft"]["verdict"] == "good"
    # 今のやり方は, 選んだモデルを作った問題の答えから読む
    note = rows_of(found)["今のやり方"]["note"]
    assert "比べるには、そのモデルを作った問題の「" in note
    studio.confirm(following, USABLE)
    saved = studio.question(following)["conclusions"][-1]
    assert saved["candidates"] == [] and "3 個のモデル" in saved["limits"][0]
