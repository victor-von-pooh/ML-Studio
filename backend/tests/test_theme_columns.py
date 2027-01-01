import asyncio
import csv
import os
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Optional

import pytest
from fastapi import HTTPException
from ml_inference.widen import EDITED, NO_COLUMNS, OTHER_VALUES
from ml_quest.conclusion import NOT_CHECKED
from test_answers import PROBLEM, brief
from test_measures import HELD, NEW_BUNDLE, Measuring, Meter, hits_of
from test_theme_rows import READING, write_rows

from ml_studio import theme_columns
from ml_studio.stages import StageError
from ml_studio.theme_columns import (
    KEPT_PREFIX,
    UNFINISHED,
    WRITING_PREFIX,
    Unwidened,
    changed_column,
    has_added,
    keep_rows,
    target_names,
)
from ml_studio.theme_measures import (
    BROKEN_NEW,
    LOST_OTHER,
    NO_ANSWERED,
    checked_rows,
    failure_text,
    too_few,
)
from ml_studio.theme_records import EvaluationData
from ml_studio.theme_reports import (
    ADDED_COLUMNS,
    CHANGED_COLUMN,
    IDENTIFY_ROWS,
    LEARNED_ROWS,
    LEFT_ROWS,
    LEFT_WORDS,
    NONE_LEFT,
    PARTLY_ROWS,
    REWRITTEN_ROWS,
    SAME_ORDER,
    SEPARATE_FIRST,
    TOO_FEW,
    UNCHECKED_ANSWER,
    UNUSED_ROWS,
    effect_notes,
    few_text,
)
from ml_studio.theme_results import Measured
from ml_studio.theme_store import LEFTOVER_SECONDS

# 次の問題のデータに足した列と, それが評価の行に無いときの推論の段階の文
ADDED = "tenure"
NO_COLUMN = f"評価に使う行に、列「{ADDED}」がありません。"

# 足した列の値をどこから入れたかの文
FROM_DATA = ADDED_COLUMNS.format(ADDED)


def table_of(path: str) -> list[list[str]]:
    """
    CSV を, 列の名前の行も含めて読む関数

    Parameters
    ----------
    path: str
        読むファイル

    Returns
    ----------
    rows: list[list[str]]
        列の名前と行
    """
    with open(path, encoding="utf-8-sig", newline="") as file:
        rows = list(csv.reader(file))

    return rows


def unsure(answer: Any) -> Any:
    """
    残った行の偏りが分からないときに, 「使ってよい」を「条件付き」にする関数

    Parameters
    ----------
    answer: Any
        測った結果から求めた答え

    Returns
    ----------
    careful: Any
        控えめにした答え
    """
    if not answer or answer.get("level") != "good":
        return answer
    careful = {**answer, "level": "unclear"}

    return careful


class ColumnMeter(Meter):
    """
    列の名前を見て, 送られた表にある行だけでモデルを測るもの

    行ごとの当たりは, 初めに取り分けた評価の行の順に決めておく
    """

    def __init__(self) -> None:
        super().__init__()
        # 推論パッケージごとの, 使う列. 新しいモデルの学習に使った表の列の名前
        # と行の番号 (足した列を使わないモデルは, 取り分けた行のままでも測れる
        # が, 学習に使った行を見分けられず, 覚えた正解で当てる)
        self.needs = {NEW_BUNDLE: ADDED}
        self.trained: list[str] = []
        self.learned: set[int] = set()

    def picked(self, data: dict[str, Any], bundles: list[str]) -> list[int]:
        """
        送られた表の行が, 取り分けた評価の行の何番目かを返す関数

        Parameters
        ----------
        data: dict[str, Any]
            評価のデータ
        bundles: list[str]
            測る推論パッケージ

        Returns
        ----------
        picked: list[int]
            番目 (Rows は 4 行に 1 行を取り分けるので, 番号の 4 分の 1)

        Raises
        ----------
        HTTPException
            モデルの使う列が表に無い場合
        """
        header, *rows = table_of(data["source"])
        for bundle in bundles:
            if self.needs.get(bundle, header[0]) not in header:
                raise HTTPException(400, NO_COLUMN)
        picked = [int(row[0]) // 4 for row in rows]

        return picked

    def effect(self, body: dict[str, Any], count: int, sent: Any) -> Any:
        """
        行を外したことの響きを, 本物と同じ形で返す関数

        Parameters
        ----------
        body: dict[str, Any]
            送られた内容
        count: int
            外した行の数
        sent: Any
            whole, other, whole_current, current の測った結果の番号

        Returns
        ----------
        effect: Any
            left_out_effect の値
        """
        asked = body.get("question") or {}
        if not count:
            return None
        if not sent["whole"]:
            used = None if asked.get("line") is None else "line"
            unknown = {"count": count, "metrics": None, "gap": None}
            return {**unknown, "used": used}
        whole, rest = (
            self.kept[sent[key]]["metrics"] for key in ("whole", "other")
        )
        metrics = [
            {
                "name": before["name"],
                "better": before["better"],
                "whole": before["value"],
                "rest": after["value"],
                "eased": max(after["value"] - before["value"], 0.0),
            }
            for before, after in zip(whole, rest, strict=True)
        ]
        gap, used = None, None
        if sent["whole_current"]:
            sides = [
                model[0]["value"] - self.kept[sent[key]]["metrics"][0]["value"]
                for model, key in (
                    (whole, "whole_current"),
                    (rest, "current"),
                )
            ]
            eased = max(sides[1] - sides[0], 0.0)
            gap = {"whole": sides[0], "rest": sides[1], "eased": eased}
        if asked.get("kind") == "usable":
            used = "current" if gap else None
            used = used if asked.get("line") is None else "line"
        effect = {"count": count, "metrics": metrics, "gap": gap, "used": used}

        return effect

    async def measure(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        送られた表の行だけで測り, 行を外したことの響きも返す関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        body: dict[str, Any]
            evaluation, question, other_bundle, left_out, whole_data

        Returns
        ----------
        reply: Any
            測った結果
        """
        if {bundle, body.get("other_bundle")} & self.gone:
            raise HTTPException(404, "無い推論パッケージ")
        every, data = self.hits, body["evaluation"]["data"]
        picked = self.picked(data, [bundle])
        header = table_of(data["source"])[0]
        self.unchecked -= {NEW_BUNDLE}
        if not set(self.trained) <= set(header):
            self.unchecked.add(NEW_BUNDLE)
        self.hits = {
            name: [
                1
                if name == NEW_BUNDLE and 4 * place in self.learned
                else hits[place]
                for place in picked
            ]
            for name, hits in every.items()
        }
        try:
            reply = await super().measure(bundle, body)
        finally:
            self.hits = every
        sent = {
            key: (reply[key]["measurement"] or {}).get("id")
            for key in ("other", "current")
        }
        for key, name in (
            ("other", body.get("other_bundle")),
            ("current",) * 2,
        ):
            place = "whole" if key == "other" else "whole_current"
            sent[place], reply[place] = None, None
            if body.get("whole_data") and sent[key]:
                evaluation = {**body["evaluation"], "data": body["whole_data"]}
                found = self.result(str(name), {"evaluation": evaluation})
                sent[place] = found["id"]
                reply[place] = {"measurement": found, "reason": None}
        # 前のモデルを渡されて測れなければ, 学習に使った行を外しただけでも,
        # 残った行の偏りが分からない
        count = body.get("left_out", 0)
        if body.get("other_bundle") and not sent["other"]:
            count += self.hits[bundle].count(None)
        reply["left_out_effect"] = self.effect(body, count, sent)
        if (reply["left_out_effect"] or {"metrics": ()})["metrics"] is None:
            reply["answer"] = unsure(reply["answer"])

        return reply

    async def answer(self, body: dict[str, Any]) -> Any:
        """
        測った結果の番号から, 答えと, 行を外したことの響きを返す関数

        Parameters
        ----------
        body: dict[str, Any]
            送られた内容

        Returns
        ----------
        reply: Any
            answer, answer_reason, left_out_effect
        """
        reply = await super().answer(body)
        if "question" not in body:
            return reply
        effect = self.effect(body, body["left_out"], body)
        if effect and effect["metrics"] is None:
            reply["answer"] = unsure(reply["answer"])

        return {**reply, "left_out_effect": effect}


class Widening(Measuring):
    """列を足したデータで学習し直してから, 次の問いに答える人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        self.meter = ColumnMeter()
        self.widen = self.add_columns
        # 列を足すように頼まれた内容, 新しいモデルが学習に使った番号, 同じ行を
        # 1 つに決められない番号, 起こすエラー, 失敗したのにフォルダを
        # 残すか, 入れられない理由, 返事の上書きする項目, かかる秒数, 新しいモデ
        # ルの学習した行 (None なら, 問題の今のデータで学習している)
        self.widened: list[tuple[str, dict[str, Any]]] = []
        self.learned: set[int] = set()
        self.undecided: set[int] = set()
        self.refusal: Optional[HTTPException] = None
        self.leaves = False
        self.reason: Optional[str] = None
        self.changed: dict[str, Any] = {}
        self.wait = 0.0
        self.table: Optional[list[list[str]]] = None
        # 評価の行と同じ会員の行のように, 残りの行に入れない番号
        self.linked: set[int] = set()

    async def add_columns(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        推論の段階の代わりに, 評価の行に足した列の値を入れて書く関数

        新しいモデルの推論パッケージが無ければ, 残りの行も書く

        Parameters
        ----------
        bundle: str
            前のモデルの推論パッケージの識別子
        body: dict[str, Any]
            evaluation, source, learned_bundle, directory など

        Returns
        ----------
        found: Any
            evaluation, total, left_out, columns, reason

        Raises
        ----------
        HTTPException
            断るように決めてある場合
        """
        if bundle in self.meter.gone:
            raise HTTPException(404, "無い推論パッケージ")
        self.widened.append((bundle, body))
        await asyncio.sleep(self.wait)
        place = Path(body["directory"])
        assert not place.exists()
        if self.refusal is not None:
            if self.leaves:
                place.mkdir(parents=True)
            raise self.refusal
        known, *rows = table_of(body["evaluation"])
        header, *data = table_of(body["source"])
        # 学習の前なら, 足した列が無くても残りの行を書く. 学習の後は, 学習に使っ
        # た行が全てデータにあるかを先に確かめる
        if "learned_bundle" in body:
            edited = any(row not in data for row in self.table or [])
            if edited or set(header) <= set(known):
                reason = EDITED if edited else NO_COLUMNS
                return {"total": len(rows), "columns": [], "reason": reason}
        # (同じ行かは, 前からある列の値が全て同じかで決まる)
        places = [header.index(name) for name in known]
        values = {tuple(row[place] for place in places): row for row in data}
        left = {
            "learned": sum(int(row[0]) in self.learned for row in rows),
            "undecided": sum(int(row[0]) in self.undecided for row in rows),
            "missing": sum(tuple(row) not in values for row in rows),
        }
        found: dict[str, Any] = {
            "evaluation": None,
            "rest": None,
            "total": len(rows),
            "left_out": left,
            "columns": [name for name in header if name not in known],
            "reason": self.reason,
        }
        if left["missing"] == len(rows):
            found["reason"] = OTHER_VALUES.format("churned")
        if found["reason"] is None:
            gone = self.learned | self.undecided
            kept = [
                values[tuple(row)]
                for row in rows
                if tuple(row) in values and int(row[0]) not in gone
            ]
            place.mkdir(parents=True)
            path = place / "evaluation.csv"
            write_rows(path, [header, *kept])
            found["evaluation"] = {
                "path": str(path),
                "rows": len(kept),
                "options": READING,
            }
            if "learned_bundle" not in body:
                held = {row[0] for row in rows}
                held |= {str(number) for number in self.linked}
                others = [row for row in data if row[0] not in held]
                write_rows(place / "rest.csv", [header, *others])
                found["rest"] = {
                    "path": str(place / "rest.csv"),
                    "rows": len(others),
                    "options": {"sep": ","},
                }

        return {**found, **self.changed}

    def filled(self) -> int:
        """
        学習した後に, 足した列の値を入れるように頼まれた回数を返す関数

        Returns
        ----------
        filled: int
            回数. 評価の行が問題のデータにあるかだけを調べた回は数えない
        """
        filled = sum("learned_bundle" in body for _, body in self.widened)

        return filled

    def wide(self) -> bool:
        """
        足した列の値を入れた評価の行で測ったことがあるかを返す関数

        Returns
        ----------
        wide: bool
            1 度でもあれば True
        """
        wide = any("whole_data" in body for _, body in self.meter.asked)

        return wide

    def swap(
        self,
        problem: str,
        missing: int = 0,
        order: int = 1,
        changed: Sequence[int] = (),
        added: Optional[str] = ADDED,
    ) -> None:
        """
        次の問題のデータを, 全ての行に列を足した表に替える関数

        Parameters
        ----------
        problem: str
            次の問題の識別子
        missing: int = 0
            初めの何行を表に入れないか
        order: int = 1
            行の並べ方 (-1 なら逆の順)
        changed: Sequence[int] = ()
            前からある列の値を変える行の番号
        added: Optional[str] = ADDED
            足す列の名前 (None なら足さない)

        Returns
        ----------
        None
        """
        path = self.directory.parent / "wide.csv"
        rows = [
            [
                str(index),
                str(index % 2 + 2 * (index in changed)),
                str(index % 7),
            ]
            for index in range(missing, 4 * HELD)
        ][::order]
        names = ["member_id", "churned", *([added] if added else [])]
        self.meter.trained = names
        write_rows(path, [names, *(row[: len(names)] for row in rows)])
        self.problems[problem]["data"] = {
            "source": str(path),
            "loader": "csv",
            "options": {"sep": ","},
        }


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Widening]:
    """
    一時ディレクトリを保存場所にした, 列を足した人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Widening
        利用者
    """
    answers = Widening(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_measured_with_columns(answers: Widening) -> None:
    """
    評価の行に無い列をモデルが使うときは, 何も聞かずに足した列の値を入れて測り,
    答えを確定できることを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    seen = answers.measured(problem, line=0.7)
    assert seen["reason"] is None
    assert seen["report"]["lead"] == (
        "どのモデルも学習に使っていない、評価用の同じ 100 行で測りました。"
        + FROM_DATA
    )
    values = [row["value"] for row in seen["report"]["rows"][:2]]
    assert values == ["0.800", "0.600"]
    assert seen["draft"]["verdict"] == "good"

    # 頼んだ内容. 評価の行は, 前のモデルと新しいモデルの両方に確かめてもらう
    theme = answers.draft(problem)["theme"]
    held = theme["evaluations"][0]["data"]
    ((bundle, body),) = answers.widened
    place = Path(body.pop("directory"))
    assert (bundle, body) == (
        "b-1",
        {
            "evaluation": held["source"],
            "evaluation_options": held["options"],
            "source": answers.problems[problem]["data"]["source"],
            "options": {"sep": ","},
            "learned_bundle": NEW_BUNDLE,
        },
    )
    assert not place.exists() and place.name.startswith(WRITING_PREFIX)
    # 1 度目は取り分けたままの行で測って断られている
    ((_, sent),) = answers.meter.asked
    used = Path(sent["evaluation"]["data"]["source"])
    assert used.parent.name.startswith(KEPT_PREFIX)
    assert used.parent.parent == place.parent
    assert (sent["left_out"], sent["whole_data"]) == (0, held)

    # 確定するときに測り直しても同じ場所と番号になり, 根拠に残る
    done = answers.decide(problem, "good", seen, line=0.7)
    assert len(answers.widened) == 2
    assert answers.meter.asked[1][1]["evaluation"] == sent["evaluation"]
    (kept,) = used.parent.parent.glob(f"{KEPT_PREFIX}*")
    assert kept == used.parent
    evidence = done["theme"]["questions"][1]["conclusions"][-1]["evidence"]
    assert evidence[0]["id"] == seen["draft"]["evidence"][0]["id"]
    assert FROM_DATA in evidence[0]["text"]
    # テーマの評価は, 取り分けた行のまま
    assert done["theme"]["evaluations"][0]["data"] == held


def test_learned_rows_are_left_out(answers: Widening) -> None:
    """
    新しいモデルが学習に使った行を外して測ったら, 行の数と, 前のモデルの値がど
    う変わるかを出し, 線だけを変えたときも同じ数で答えを求め直すことを確かめる
    関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    # 前のモデルの外れる 40 行のうち 30 行を外す
    answers.learned = {4 * place for place in range(70, HELD)}
    seen = answers.measured(problem, line=0.7)
    assert seen["report"]["lead"] == (
        "評価用に取り分けた 100 行のうち、新しいモデルが学習に使った 30 行を"
        f"除いた 70 行で測りました。{FROM_DATA}"
    )
    row = seen["report"]["rows"][1]
    assert (row["value"], row["note"]) == (
        "0.857",
        "行を外す前は 0.600 です。",
    )
    moved = (
        "外した 30 行を除くと、前のモデルも 0.600 から 0.857 に上がります。"
        "残った行はやさしい行に偏っているので、"
    )
    careful = f"{moved}線に届いたかは控えめに見ています。"
    assert careful in seen["draft"]["limits"]

    # 線だけを変えたら, 測らずに同じ番号で答えを求め直す
    again = answers.measured(problem, line=0.9, reuse=True)
    assert len(answers.widened) == len(answers.meter.asked) == 1
    (sent,) = answers.meter.answered
    assert sent["left_out"] == 30 and sent["whole"].startswith("m-b-1-")
    assert sent["whole"] != sent["other"]
    assert careful in again["draft"]["limits"]
    assert again["report"]["lead"] == seen["report"]["lead"]
    # 線で決めない問いでは, 控えめに見たとは言わない
    chosen = answers.measured(problem, kind="choose", reuse=True)
    loose = f"{moved}実際より良い数に見えているかもしれません。"
    assert loose in chosen["draft"]["limits"]
    described = answers.measured(problem, kind="describe", reuse=True)
    assert loose in described["draft"]["limits"]


def test_gap_with_current_way(answers: Widening) -> None:
    """
    線を書いていない問いでは, 今のやり方との差の偏りを書き, 今のやり方の外す前
    の値も並べることを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    # 今のやり方は, 外す 30 行でも半分が当たる
    answers.meter.hits["current"] = hits_of(50, 35)
    answers.learned = {4 * place for place in range(70, HELD)}
    seen = answers.measured(problem)
    row = seen["report"]["rows"][2]
    assert (row["name"], row["value"], row["note"]) == (
        "今のやり方",
        "0.500",
        None,
    )
    note = (
        "外した 30 行を除くと、前のモデルも 0.600 から 0.857 に上がります。"
        "前のモデルと今のやり方の差も、100 件あたり「10 件多い」から"
        "「36 件多い」に良くなります。残った行は今のやり方との差が良く出る行に"
        "偏っているので、今のやり方より良いかは控えめに見ています。"
    )
    assert note in seen["draft"]["limits"]

    # 線を書けば, 線に届いたかで決める
    lined = answers.measured(problem, line=0.7, reuse=True)
    (sent,) = answers.meter.answered
    assert sent["whole_current"].startswith("m-current-")
    assert sent["whole_current"] != sent["current"]
    assert note not in lined["draft"]["limits"]

    # 外すと値が変わるなら, 外す前の値も出す
    answers.meter.hits["current"] = hits_of(50, 50)
    row = answers.measured(problem)["report"]["rows"][2]
    assert (row["value"], row["note"]) == (
        "0.286",
        "行を外す前は 0.500 です。",
    )


def test_undecided_rows_are_left_out(answers: Widening) -> None:
    """
    同じ行を決められない行, 正解が違う行, 問題のデータに無い行も外し, 理由ごと
    の数を出すことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem, missing=8)
    answers.learned, answers.undecided = {8, 12, 16}, {20}
    # 無い 2 行のうち 1 行は, 正解だけが違う
    answers.changed = {"corrected": 1}
    seen = answers.measured(problem)
    words = LEFT_ROWS.format(
        "、".join(
            LEFT_WORDS[key].format(count)
            for key, count in (
                ("learned", 3),
                ("undecided", 1),
                ("corrected", 1),
                ("missing", 1),
            )
        )
    )
    lead = PARTLY_ROWS.format(100, 94, words) + FROM_DATA
    assert seen["report"]["lead"] == lead
    assert lead in seen["draft"]["evidence"][0]["text"]

    # 1 つの理由だけでも, 学習に使った行とは書き分ける
    answers.swap(problem)
    answers.learned, answers.changed = set(), {}
    for key, undecided, changed in (
        ("undecided", {20}, {}),
        ("missing", set(), {"left_out": {"missing": 1}}),
    ):
        answers.undecided, answers.changed = undecided, changed
        words = LEFT_ROWS.format(LEFT_WORDS[key].format(1))
        lead = PARTLY_ROWS.format(100, 99, words) + FROM_DATA
        assert answers.measured(problem)["report"]["lead"] == lead


@pytest.mark.parametrize(
    ("count", "shown"), [(3, "a、b、c"), (4, "a、b、c など")]
)
def test_added_column_names(answers: Widening, count: int, shown: str) -> None:
    """
    足した列が多いときは, 初めの 3 つの名前だけを出すことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者
    count: int
        足した列の数
    shown: str
        画面に出る名前

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.changed = {"columns": list("abcd")[:count]}
    lead = answers.measured(problem)["report"]["lead"]
    assert lead.endswith(ADDED_COLUMNS.format(shown))


@pytest.mark.parametrize("written", [True, False])
def test_too_few_rows(answers: Widening, written: bool) -> None:
    """
    半分を超える行が外れたら測った数を出さず, 学習し直せば比べられることを書く
    ことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者
    written: bool
        推論の段階が表を書くか (書かずに理由を返すこともある)

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.learned = {4 * place for place in range(51)}
    if not written:
        answers.reason = "残った行が少なすぎます。"
    seen = answers.measured(problem)
    words = LEFT_ROWS.format(LEFT_WORDS["learned"].format(51))
    assert seen["reason"] == (TOO_FEW.format(100, 49) + words + SEPARATE_FIRST)
    assert seen["separable"] is True
    assert seen["report"] is None

    # ちょうど半分なら測る
    answers.learned.pop()
    answers.reason = None
    assert answers.measured(problem)["report"] is not None


def test_reason_not_widened(answers: Widening) -> None:
    """
    足した列の値を入れられないときは, 推論の段階の理由だけを出すことを確かめる
    関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.reason = "同じ行が見つかりません。"
    assert answers.measured(problem)["reason"] == answers.reason

    # 書いた表が無いか, 数が読めない返事は, 決まった文にする
    answers.reason = None
    for changed in (
        {"evaluation": None},
        {"evaluation": {"path": "/無い/場所.csv"}},
        {"total": None},
    ):
        answers.changed = changed
        assert answers.measured(problem)["reason"] == UNFINISHED


@pytest.mark.parametrize(
    ("error", "leaves", "shown"),
    [
        (HTTPException(400, "番号の列がありません。"), False, None),
        (HTTPException(400, "番号の列がありません。"), True, UNFINISHED),
        (HTTPException(500, "壊れました"), False, UNFINISHED),
    ],
)
def test_widening_fails(
    answers: Widening,
    error: HTTPException,
    leaves: bool,
    shown: Optional[str],
) -> None:
    """
    推論の段階が断った理由は人に直せるものだけを出し, 直した後にもう一度測れる
    ことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者
    error: HTTPException
        推論の段階のエラー
    leaves: bool
        失敗したのにフォルダが残るか
    shown: Optional[str]
        画面に出る理由 (推論の段階の文をそのまま出すなら None)

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.refusal, answers.leaves = error, leaves
    seen = answers.measured(problem)
    assert seen["reason"] == (shown or error.detail)
    answers.refusal = None
    assert answers.measured(problem)["reason"] is None


def test_widening_takes_long(
    answers: Widening, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    時間内に列の値を入れ終わらなければ, 測り終わらないときと同じ文を出し, 次に
    開いたときは待たずに同じ文を出すことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者
    monkeypatch: pytest.MonkeyPatch
        待つ時間を縮めるもの

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    monkeypatch.setattr(theme_columns, "SET_ASIDE_SECONDS", 0.05)
    answers.wait = 0.3
    late = failure_text(StageError("infer", late=True))
    assert answers.measured(problem)["reason"] == late
    assert answers.measured(problem, reuse=True)["reason"] == late
    assert len(answers.widened) == 1


def test_columns_not_added(answers: Widening) -> None:
    """
    問題のデータが渡した残りの行のままか, 前のモデルが無くて同じ行を探せなけれ
    ば, 列の値を入れようとしないことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    assert answers.measured(problem)["reason"] == NO_COLUMN
    # データのファイルが無いか, 設定に直す所が残っていて場所が分からない
    item = answers.problems[problem]
    before = item["data"]
    item["data"] = {**before, "source": f"{before['source']}.無い"}
    assert answers.measured(problem)["reason"] == NO_COLUMN
    item.update(data=before, unfinished=True)
    assert answers.measured(problem)["reason"] == NO_COLUMN
    del item["unfinished"]
    answers.swap(problem)
    answers.meter.gone = {"b-1"}
    assert answers.measured(problem)["reason"] == LOST_OTHER
    assert answers.widened == []


def test_columns_without_previous(answers: Widening) -> None:
    """
    前の問いの答えに推論の結果が無く, 前のモデルが決まらなければ, 列の値を入れ
    ようとせずにその理由を出すことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    theme = answers.draft(problem)["theme"]
    first = theme["questions"][0]
    body = {"answer": "確かめた", "revision": theme["revision"]}
    if first["kind"] == "usable":
        body["verdict"] = "unclear"
    path = f"/themes/{theme['id']}/questions/{first['id']}/conclusions"
    answers.results.append(brief("good"))
    answers.solved = PROBLEM
    answers.call("POST", path, body, 201)
    answers.infer(problem, "good")
    assert answers.measured(problem)["reason"] == NO_ANSWERED
    assert answers.widened == []


@pytest.mark.parametrize(
    ("order", "learned", "hits", "shown"),
    [
        # 並べ替えた表では, 評価の行の半分が学習に使われている
        (-1, 50, 80, ("0.800", "good")),
        # 同じ並びの表では, 評価の行を学習に使っていない
        (1, 0, 80, ("0.800", "good")),
        # 学習に使った行の正解を覚えただけのモデル
        (-1, 50, 20, ("0.200", "bad")),
    ],
)
def test_unused_column_is_checked(
    answers: Widening,
    order: int,
    learned: int,
    hits: int,
    shown: tuple[str, str],
) -> None:
    """
    足した列をモデルが使わないときも, 学習に使った行を外して測ることを確かめる
    関数

    Parameters
    ----------
    answers: Widening
        利用者
    order: int
        行の並べ方
    learned: int
        評価の行のうち, 学習に使った行の数
    hits: int
        100 行のうち, 新しいモデルが覚えていなくても当てる行の数
    shown: tuple[str, str]
        新しいモデルの値と答え

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem, order=order)
    answers.meter.needs = {}
    answers.meter.hits = {
        name: [int(place % 10 < right // 10) for place in range(HELD)]
        for name, right in (("b-1", 60), (NEW_BUNDLE, hits), ("simple", 50))
    }
    answers.learned = {4 * place for place in range(learned)}
    answers.meter.learned = answers.learned
    seen = answers.measured(problem, line=0.6)
    assert len(answers.widened) == 1
    row = seen["report"]["rows"][0]
    assert (row["value"], seen["draft"]["verdict"]) == shown
    lead = (
        LEARNED_ROWS.format(100, learned, 100 - learned)
        if learned
        else UNUSED_ROWS.format(100)
    )
    assert seen["report"]["lead"] == lead + FROM_DATA
    assert not any(NOT_CHECKED in item for item in seen["draft"]["limits"])


@pytest.mark.parametrize("needed", [True, False])
def test_changed_values_are_refused(answers: Widening, needed: bool) -> None:
    """
    前からある列の値が全員で変わった表では, 足した列をモデルが使わなくても, 学習
    に使った行の混ざった数を出さずに, 表の直し方を書くことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者
    needed: bool
        足した列をモデルが使うか

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem, changed=range(4 * HELD))
    if not needed:
        answers.meter.needs = {}
    answers.meter.learned = {4 * place for place in range(50)}
    seen = answers.measured(problem, line=0.6)
    words = LEFT_ROWS.format(LEFT_WORDS["missing"].format(100))
    assert seen["reason"] == "".join(
        [
            NONE_LEFT.format(100),
            words,
            REWRITTEN_ROWS,
            CHANGED_COLUMN.format("churned"),
            SAME_ORDER,
        ]
    )
    assert seen["report"] is None


def test_unused_column_without_previous(answers: Widening) -> None:
    """
    足した列の値を入れられない理由が何でも, 学習に使った行の混ざった数には戻さ
    ないことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.meter.needs = {}
    answers.refusal = HTTPException(500, "壊れました")
    assert answers.measured(problem)["reason"] == UNFINISHED
    answers.meter.gone = {"b-1"}
    assert answers.measured(problem)["reason"] == LOST_OTHER


@pytest.mark.parametrize("swapped", [True, False])
def test_unchecked_is_not_good(answers: Widening, swapped: bool) -> None:
    """
    列を足していなければ, 学習に使った行を見分けられなくても今までどおりに測り,
    「使ってよい」とは答えないことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者
    swapped: bool
        問題のデータを, 渡した残りの行から替えているか

    Returns
    ----------
    None
    """
    problem = answers.start()
    if swapped:
        answers.swap(problem, added=None)
    answers.meter.needs = {}
    answers.meter.trained = ["読めない列"]
    # 線だけを直して, 番号から答えを求め直したときも同じ
    for line, reuse in ((0.6, False), (0.7, True)):
        seen = answers.measured(problem, line=line, reuse=reuse)
        draft = seen["draft"]
        assert draft["verdict"] == "unclear"
        assert seen["verdicts"] == ["unclear", "bad"]
        assert draft["answer"].startswith(
            f"使ってよい線に届いています。{UNCHECKED_ANSWER}"
        )
        assert NOT_CHECKED in draft["limits"]
        assert seen["report"]["rows"][0]["value"] == "0.800"
    assert len(answers.meter.answered) == 1
    assert len(answers.widened) == int(swapped)
    # 線に届いていなければ, 答えは変えない
    low = answers.measured(problem, line=0.95, reuse=True)["draft"]
    assert low["verdict"] == "bad"
    assert UNCHECKED_ANSWER not in low["answer"]


def test_has_added(tmp_path: Path) -> None:
    """
    足した列があるかを列の名前で決め, 読めなければあるものとして扱うことを確かめ
    る関数. 列を減らしただけの表は, 足したものに数えない

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    tables = {
        "前": ["id", "a"],
        "同じ": ["a", "id"],
        "足した": ["id", "a", "b"],
        "減らした": ["a"],
    }
    for name, columns in tables.items():
        write_rows(tmp_path / f"{name}.csv", [columns, ["1"] * len(columns)])
    (tmp_path / "壊れた.xlsx").write_text("表ではない")
    before = EvaluationData(source=str(tmp_path / "前.csv"))
    for name, added in (
        ("同じ.csv", False),
        ("足した.csv", True),
        ("減らした.csv", False),
        ("無い.csv", True),
        ("壊れた.xlsx", True),
    ):
        data = EvaluationData(source=str(tmp_path / name))
        assert has_added(before, data) is added


def test_measured_without_columns(answers: Widening) -> None:
    """
    取り分けたままの行で両方のモデルを測れて, 学習に使った行も見分けられるなら,
    問題のデータが替わっていても列の値を入れないことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem, added=None)
    answers.meter.needs = {}
    seen = answers.measured(problem)
    assert seen["report"]["lead"] == UNUSED_ROWS.format(100)
    assert not answers.wide()


def test_broken_model_is_not_widened(answers: Widening) -> None:
    """
    測れないのが, どちらかの推論パッケージが壊れているためなら, 列の値を入れよう
    としないことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    answers.unread.add(NEW_BUNDLE)
    assert answers.measured(problem)["reason"] == BROKEN_NEW
    answers.meter.needs, answers.meter.trained = {}, []
    answers.meter.broken["b-1"] = "inference.yaml がありません。"
    answers.unread.add("b-1")
    assert answers.measured(problem)["report"]["headline"]
    assert not answers.wide()
    # 評価の行に列が無いためかもしれなければ, 入れてみる. それでも前のモデルを測
    # れないなら, 取り分けたままの行で測った結果を出す
    answers.unread.clear()
    for times, reason in ((2, None), (3, "同じ行が見つかりません。")):
        answers.reason = reason
        seen = answers.measured(problem)
        assert answers.filled() == times
        assert seen["reason"] is None
        assert FROM_DATA not in seen["report"]["lead"]


def test_unknown_effect_is_kept(answers: Widening) -> None:
    """
    前のモデルを測れず, 残った行の偏りが分からないときは, 線だけを直しても
    「使ってよい」に変わらないことを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.meter.needs = {}
    answers.meter.hits[NEW_BUNDLE][:3] = [None] * 3
    answers.meter.broken = {"b-1": "予測に使う列がありません。"}
    for line, reuse in ((0.5, False), (0.6, True)):
        seen = answers.measured(problem, line=line, reuse=reuse)
        assert seen["draft"]["verdict"] == "unclear"
        assert "3 行を外して測りましたが" in str(seen["report"])
    # 番号からでは分からないので, 測り直している
    assert len(answers.meter.answered) == 1
    assert len(answers.meter.asked) == 2


def test_few_rows_without_columns(answers: Widening) -> None:
    """
    列を足していなければ, 新しいモデルが学習に使った行が半分を超えても, 残った
    行で測り, 確定した答えもそのまま残せることを確かめる関数

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    # 元の表に新しい行を足して, 全ての行で学習し直した
    answers.swap(problem, added=None)
    answers.meter.needs = {}
    answers.meter.hits[NEW_BUNDLE] = [
        None if place % 4 else int(place < 80) for place in range(HELD)
    ]
    seen = answers.measured(problem, line=0.5)
    assert seen["report"]["lead"] == LEARNED_ROWS.format(100, 75, 25)
    assert seen["report"]["rows"][0]["value"] == "0.800"
    assert not answers.wide()
    answers.decide(problem, "good", seen, line=0.5)
    assert answers.measured(problem, line=0.5)["keeps"] is True


def test_few_groups_are_kept() -> None:
    """
    まとまりごとに測った結果は, 外した数が行の数ではないので, 行の数と比べて測
    らなかったことにはしないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    widened: dict[str, Any]
    for unit, widened, kept in (
        ("人", {"widened": {}}, True),
        ("行", {}, True),
        ("行", {"widened": {}}, False),
    ):
        left = {"learned": 60}
        reply = {"measurement": {"unit": unit, "left_out": left}, **widened}
        measured = Measured(reply)
        assert (checked_rows(measured, 100) is measured) is kept
        assert checked_rows(measured, None) is measured


def test_few_text() -> None:
    """
    半分以上を測れないときだけ, 外した行の数と, 無い行があるときの注意を書くこと
    を確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert few_text(1000, {"learned": 500}) is None
    text = few_text(2000, {"learned": 1100, "missing": 100, "undecided": 0})
    assert text is not None
    assert "2,000 行のうち 800 行しか測れない" in text
    assert (
        "1,100 行、この問題のデータに無い 100 行は外しました。"
        + REWRITTEN_ROWS
        in text
    )
    assert text.endswith(REWRITTEN_ROWS)
    learned = few_text(1000, {"learned": 501, "missing": 0})
    assert learned is not None and REWRITTEN_ROWS not in learned


def test_too_few_advice() -> None:
    """
    評価に使う行を除いて学習し直せば半分以上を測れるときだけ除くように案内し, ほ
    かは, そのとおりにすれば測れる表の直し方を書くことを確かめる関数

    Returns
    ----------
    None
    """
    assert too_few(1000, {"learned": 500}) is None
    for left, advice in (
        ({"learned": 501}, None),
        ({"learned": 1, "missing": 500}, None),
        ({"learned": 1, "missing": 501}, SAME_ORDER),
        ({"learned": 300, "missing": 201, "undecided": 300}, SAME_ORDER),
        ({"missing": 100, "undecided": 500}, SAME_ORDER),
        ({"missing": 100, "undecided": 501}, IDENTIFY_ROWS),
    ):
        refused = too_few(1000, left)
        assert refused is not None and refused.reason is not None
        assert refused.few is (advice is None)
        for words in (SAME_ORDER, IDENTIFY_ROWS):
            assert refused.reason.endswith(words) is (words == advice)


def test_changed_column() -> None:
    """
    値の違う列の名前を推論の段階の理由から取り出し, 書いていなければ何も返さない
    ことを確かめる関数

    Returns
    ----------
    None
    """
    for name in ("churned", "月「予定」"):
        reason = f"どれも測れません。{OTHER_VALUES.format(name)}"
        assert changed_column(reason) == name
    assert changed_column("どれも測れません。") is None
    assert changed_column(None) is None


def test_leftover_columns_are_cleared(answers: Widening) -> None:
    """
    前に書いた表は, 使っている間は残し, 長く使っていなければ, 次に列の値を入れる
    ときに消すことを確かめる関数

    次の問いのために取り分けている途中かもしれないフォルダは, 消さない

    Parameters
    ----------
    answers: Widening
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.swap(problem)
    old = time.time() - 2 * LEFTOVER_SECONDS
    taking = answers.places()[0].with_name("c" * 12)
    taking.mkdir()

    def kept() -> list[Path]:
        return [
            place
            for place in answers.places()
            if place.name.startswith(KEPT_PREFIX)
        ]

    answers.measured(problem)
    (first,) = kept()
    # 同じ表をまた使ったら, 新しいものとして数え直す
    before = time.time() - LEFTOVER_SECONDS / 2
    os.utime(first, (before, before))
    answers.measured(problem)
    assert kept() == [first] and first.stat().st_mtime > before + 1
    answers.learned = {0}
    answers.measured(problem)
    assert first in kept() and len(kept()) == 2
    os.utime(first, (old, old))
    answers.measured(problem)
    assert first not in kept() and len(kept()) == 1
    assert taking.is_dir()


def test_keep_rows(tmp_path: Path) -> None:
    """
    中身が同じ表は同じ場所に置き, 途中で消えた表は無いものとして扱うことを確か
    める関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    kept = []
    for name, words in (("一", "a"), ("二", "a"), ("三", "b")):
        place = tmp_path / name
        place.mkdir()
        (place / "rows.csv").write_text(words)
        kept += [path for path, _ in keep_rows(place, [place / "rows.csv"])]
        assert not place.exists()
    assert kept[0] == kept[1] != kept[2]
    # 前に置いた表の中身が書き換わっていたら, 置き直す
    kept[0].write_text("壊れた")
    place = tmp_path / "四"
    place.mkdir()
    (place / "rows.csv").write_text("a")
    ((path, _),) = keep_rows(place, [place / "rows.csv"])
    assert path.read_text() == "a"
    with pytest.raises(Unwidened, match=UNFINISHED):
        keep_rows(place, [place / "rows.csv"])

    # 2 つの表は, 1 つだけの表と別の場所に置く
    place = tmp_path / "五"
    place.mkdir()
    (place / "rows.csv").write_text("a")
    (place / "rest.csv").write_text("b")
    pair = keep_rows(place, [place / "rows.csv", place / "rest.csv"])
    assert [path.read_text() for path, _ in pair] == ["a", "b"]
    assert path.exists() and pair[0][0].parent != path.parent


def effect_of(
    values: list[tuple[float, float]],
    used: Optional[str],
    gap: Optional[tuple[float, float]] = None,
    name: str = "accuracy",
    better: str = "higher",
) -> list[str]:
    """
    行を外したことの響きの文を, 値の組から作る関数

    Parameters
    ----------
    values: list[tuple[float, float]]
        主な項目と守る項目の, 外す前と後の前のモデルの値
    used: Optional[str]
        答えを決めたもの
    gap: Optional[tuple[float, float]] = None
        外す前と後の, 前のモデルと今のやり方の差
    name: str = "accuracy"
        主な項目
    better: str = "higher"
        主な項目の良い向き

    Returns
    ----------
    notes: list[str]
        effect_notes の値
    """
    form = "rate" if better == "higher" else "ratio"
    sign = 1 if better == "higher" else -1
    names = [name, "recall"][: len(values)]

    def eased(pair: tuple[float, float]) -> float:
        return max(sign * (pair[1] - pair[0]), 0.0)

    effect = {
        "count": 1200,
        "used": used,
        "metrics": [
            {
                "name": label,
                "better": better,
                "whole": pair[0],
                "rest": pair[1],
                "eased": eased(pair),
            }
            for label, pair in zip(names, values, strict=True)
        ]
        or None,
        "gap": gap and {"whole": gap[0], "rest": gap[1], "eased": eased(gap)},
    }
    entries = [{"name": label, "form": form} for label in names]
    notes = effect_notes(
        {
            "left_out_effect": effect,
            "measurement": {"unit": "行", "metrics": entries},
        }
    )

    return notes


SAME, EASY, HARD = (0.8, 0.8), (0.8, 0.9), (0.8, 0.7)
LEFT = "外した 1,200 行を除くと、"
UP = "前のモデルも 0.800 から 0.900 に上がります。"
GUARD_UP = "前のモデルの recall も 0.800 から 0.900 に上がります。"
EASIER = "残った行はやさしい行に偏っているので、"
LINE = "線に届いたかは控えめに見ています。"
CURRENT = "今のやり方より良いかは控えめに見ています。"
GAP_UP = (
    "前のモデルと今のやり方の差も、100 件あたり「10 件少ない」から"
    "「5 件多い」に良くなります。"
)
EASIER_GAP = "残った行は今のやり方との差が良く出る行に偏っているので、"


@pytest.mark.parametrize(
    ("values", "used", "gap", "note"),
    [
        ([SAME], "line", None, None),
        ([EASY], "line", None, LEFT + UP + EASIER + LINE),
        ([EASY], None, None, None),
        (
            [HARD],
            "line",
            None,
            f"{LEFT}前のモデルは 0.800 から 0.700 に下がります。残った行は"
            "やさしい行に偏っていないので、値はそのまま見ています。",
        ),
        # しきい値の項目だけが良くなったら, その値だけを並べる
        ([SAME, EASY], "line", None, LEFT + GUARD_UP + EASIER + LINE),
        ([EASY, EASY], "line", None, LEFT + UP + GUARD_UP + EASIER + LINE),
        ([EASY, HARD], "line", None, LEFT + UP + EASIER + LINE),
        # 同じ数に見える間は桁を足す
        (
            [(0.8001, 0.8004)],
            "line",
            None,
            f"{LEFT}前のモデルも 0.8001 から 0.8004 に上がります。{EASIER}{LINE}",
        ),
        # 今のやり方との差で決めるとき
        (
            [SAME],
            "current",
            (-0.1, 0.05),
            LEFT + GAP_UP + EASIER_GAP + CURRENT,
        ),
        ([SAME], "current", (0.05, -0.1), None),
        (
            [EASY],
            "current",
            (0.1, 0.1),
            f"{LEFT}{UP}残った行はやさしい行に偏っていますが、今のやり方との差は"
            "良くなっていないので、今のやり方より良いかはそのまま見ています。",
        ),
        (
            [EASY, EASY],
            "current",
            (-0.1, 0.05),
            f"{LEFT}{UP}{GUARD_UP}{GAP_UP}{EASIER}線に届いたかと、{CURRENT}",
        ),
        ([SAME, EASY], "current", (0.1, 0.1), LEFT + GUARD_UP + EASIER + LINE),
        (
            [SAME],
            "current",
            None,
            "前のモデルと今のやり方の差を外す前の行で求められないので、残った行"
            f"が差の良く出る行に偏っていないかを確かめられません。{CURRENT}",
        ),
        # 線で決めるときは, 差が良くなっていても使わない
        ([SAME], "line", (-0.1, 0.05), None),
    ],
)
def test_effect_notes(
    values: list[tuple[float, float]],
    used: Optional[str],
    gap: Optional[tuple[float, float]],
    note: Optional[str],
) -> None:
    """
    行を外して値が変わったら, 変わった値と, 答えでどう見ているかを書くことを
    確かめる関数

    Parameters
    ----------
    values: list[tuple[float, float]]
        主な項目と守る項目の, 外す前と後の前のモデルの値
    used: Optional[str]
        答えを決めたもの
    gap: Optional[tuple[float, float]]
        外す前と後の, 前のモデルと今のやり方の差
    note: Optional[str]
        出る文 (出ないなら None)

    Returns
    ----------
    None
    """
    if used is None:
        note = f"{LEFT}{UP}{EASIER}実際より良い数に見えているかもしれません。"
    assert effect_of(values, used, gap) == ([note] if note else [])


def test_effect_of_amounts() -> None:
    """
    小さいほど良い項目では, 値も差も下がったら良くなったと書き, 前のモデルを測
    れなければ, 確かめられないことを書くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert effect_of(
        [(2.5, 1.25)], "current", (-0.5, -1.5), "mae", "lower"
    ) == [
        f"{LEFT}前のモデルも 2.50 から 1.25 に下がります。前のモデルと今のやり方"
        "の差も、「0.50 小さい」から「1.50 小さい」に良くなります。"
        f"{EASIER_GAP}{CURRENT}"
    ]
    words = (
        "1,200 行を外して測りましたが、前のモデルを外す前の行で測れないので、"
        "残った行がやさしい行に偏っていないかを確かめられません。"
    )
    for used, end in (("line", LINE), ("current", CURRENT), (None, "")):
        assert effect_of([], used) == [words + end]


def test_target_names() -> None:
    """
    正解の列の名前を, 重ねずに書いた順で読み, 決まっていない正解は名前にしないことを確
    かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    for data, names in (
        ({"targets": ["y", "z"], "target": "y"}, ("y", "z")),
        ({"targets": None, "target": "y"}, ("y",)),
        ({"targets": [None], "target": ""}, ()),
        (None, ()),
    ):
        assert target_names({"data": data}) == names
