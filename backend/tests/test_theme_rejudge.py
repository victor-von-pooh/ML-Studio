"""評価に行を足して測り直したときに, 広げた幅で答えを決め直すことのテスト"""

import asyncio
import math
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from types import SimpleNamespace
from typing import Any, NamedTuple, Optional, cast

import ml_quest
import pytest
from ml_quest import conclusion
from ml_quest.conclusion import (
    BEATS_CURRENT,
    BEHIND_CURRENT,
    IDENTICAL,
    REACHED,
    SET_LINE,
    SET_MARGIN,
    SIMPLE_NEAR,
    SIMPLE_REACHED,
    SIMPLE_UNSURE,
    WIDE_DIFFERENCE,
)

from ml_studio.stages import StageError
from ml_studio.theme_candidates import (
    CURRENT_SIDE,
    PLAIN_ANSWER,
    UNREAD,
    Candidates,
    settled_reply,
)
from ml_studio.theme_looks import (
    ALONE,
    LOOKS_KEY,
    PLAIN_CURRENT,
    PLAIN_LINE,
    Spread,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_rejudge import (
    CURRENT_GAP,
    WIDE_LINE,
    plain_words,
    rejudged,
)
from ml_studio.theme_reports import LEARN_WITHOUT, LEFT_EASIER, gap_side
from ml_studio.theme_results import Asked, Measured
from ml_studio.theme_rivals import EDGE_KEY
from ml_studio.theme_widths import (
    PLAIN_KEY,
    gap_view,
    normal_point,
    stretch_of,
    widened_entry,
    widened_gap,
)

# 項目の, 良くなる向き
BETTER = {"accuracy": "higher", "mae": "lower", "rmse": "lower"}

# 1 件ごとの値 (項目の名前から, 分子)
Item = dict[str, float]


class Bench:
    """
    推論の段階の代わりに, 1 件ごとの値から, 測った結果と答えを作るもの

    値と幅と答えは ML-Quest の関数で求める (本物と同じ)
    """

    def __init__(self) -> None:
        self.kept: dict[str, dict[str, Any]] = {}
        self.read = 0
        self.gone = False
        problems = SimpleNamespace(owner=self, seconds=1.0)
        self.candidates = Candidates(cast(ThemeProblems, problems))

    def for_request(self, seconds: float) -> "Bench":
        """
        段階の API を呼ぶものを返す関数

        Parameters
        ----------
        seconds: float
            待つ秒数

        Returns
        ----------
        bench: Bench
            これ自身
        """
        assert seconds > 0

        return self

    async def get(self, stage: str, path: str) -> dict[str, Any]:
        """
        番号の結果を, 1 件ごとの数も入れて返す関数

        Parameters
        ----------
        stage: str
            段階
        path: str
            API の場所

        Returns
        ----------
        found: dict[str, Any]
            ml_quest.measured の値

        Raises
        ----------
        StageError
            結果が残っていない場合
        """
        assert stage == "infer"
        self.read += 1
        if self.gone:
            raise StageError(stage, 404)

        return self.kept[path.removeprefix("/measurements/")]

    def result(
        self,
        name: str,
        items: Sequence[Item],
        lines: dict[str, Optional[float]],
    ) -> dict[str, Any]:
        """
        1 つのモデルかやり方を測った結果を作る関数

        Parameters
        ----------
        name: str
            モデルかやり方の名前
        items: Sequence[Item]
            1 件ごとの値
        lines: dict[str, Optional[float]]
            測る項目の名前から, しきい値 (初めの項目は主な項目で None)

        Returns
        ----------
        result: dict[str, Any]
            ml_quest.measured の値
        """
        main, *guards = [
            {"name": key, "better": BETTER[key], "line": line}
            for key, line in lines.items()
        ]
        main.pop("line")
        theme = ml_quest.with_theme(
            {},
            "0123456789ab",
            {"id": "q", "text": "どれか", "kind": "choose"},
            {"id": "e", "method": "fixed", "metric": main, "guards": guards},
        )["theme"]
        values = [
            {
                "id": str(index),
                "values": {key: [item[key], 1] for key in lines},
            }
            for index, item in enumerate(items)
        ]
        result: dict[str, Any] = ml_quest.measured(
            theme["evaluation"],
            {"kind": "bundle", "name": name, "reading": {}},
            values,
            "行",
            "2026-11-03T10:00:00+09:00",
            "data-1",
            {},
            True,
        )
        self.kept[name] = result

        return result

    def reply(
        self,
        asked: Asked,
        lines: dict[str, Optional[float]],
        **items: Sequence[Item],
    ) -> dict[str, Any]:
        """
        測る API の返事を作る関数

        Parameters
        ----------
        asked: Asked
            問い方と線と範囲
        lines: dict[str, Optional[float]]
            result と同じ
        **items: Sequence[Item]
            new, other, current, simple のうち, 測ったものの 1 件ごとの値

        Returns
        ----------
        reply: dict[str, Any]
            answer が, 推論の段階の決めたままの返事
        """
        found = {
            name: self.result(name, values, lines)
            for name, values in items.items()
        }
        new, other = found["new"], found.get("other")
        main = new["metrics"][0]
        if asked.kind == "choose":
            assert other is not None
            judged: Any = ml_quest.judge_choice(new, other, asked.margin)
        else:
            rivals = found.get("current"), found.get("simple")
            judged = ml_quest.judge_usable(new, asked.line, *rivals)
        reply: dict[str, Any] = {
            "measurement": self.view("new"),
            "gap": None,
            "gap_reason": None,
            "answer": {"kind": asked.kind, **asdict(judged)},
            "answer_reason": None,
        }
        for name in ("other", "current", "simple"):
            known = name in found
            reply[name] = {
                "measurement": self.view(name) if known else None,
                "reason": None if known else "測っていません。",
            }
        if other is not None:
            gap = ml_quest.difference(new, other, main["name"], main["form"])
            reply["gap"] = {**gap_view(gap), "notes": []}
        if "simple" in found and asked.line is None and "current" not in found:
            rival = found["simple"]
            gap = ml_quest.difference(new, rival, main["name"], main["form"])
            side = gap_side(gap_view(gap), main)
            reply[EDGE_KEY] = {
                "side": side,
                "reason": gap.reason,
                "gap": gap_view(gap),
                "replaced": False,
            }

        return reply

    def view(self, name: str) -> dict[str, Any]:
        """
        測った結果を, 1 件ごとの数を除いて返す関数

        Parameters
        ----------
        name: str
            結果の名前

        Returns
        ----------
        view: dict[str, Any]
            測る API の measurement の形
        """
        kept = {k: v for k, v in self.kept[name].items() if k != "items"}

        return {**kept, "id": name, "notes": []}

    def look(
        self, reply: dict[str, Any], asked: Asked, looks: int
    ) -> dict[str, Any]:
        """
        行を足した回数に合わせて, 本物と同じ関数で答えを決め直す関数

        Parameters
        ----------
        reply: dict[str, Any]
            reply の値
        asked: Asked
            問い方と線と範囲
        looks: int
            行を足した回数

        Returns
        ----------
        seen: dict[str, Any]
            決め直した返事
        """
        self.candidates.kept.clear()
        plain = Measured(settled_reply(reply, asked), None)
        spread = Spread(1, looks)
        seen = asyncio.run(self.candidates.look_over(plain, asked, spread))
        assert seen.reply is not None

        return seen.reply

    def edged(self, reply: dict[str, Any], spread: Spread) -> dict[str, Any]:
        """
        簡単なやり方との差を, 本物の with_edge と同じ幅まで広げる関数

        Parameters
        ----------
        reply: dict[str, Any]
            reply の値
        spread: Spread
            幅を広げる元になる数

        Returns
        ----------
        edged: dict[str, Any]
            edge の差と向きを替えた返事. 簡単なやり方と比べていなければそのまま
        """
        if EDGE_KEY not in reply:
            return reply
        main = self.kept["new"]["metrics"][0]
        pair = self.kept["new"], self.kept["simple"]
        gap = gap_view(
            widened_gap(*pair, main["name"], main["form"], spread.parts())
        )
        edge = {**reply[EDGE_KEY], "gap": gap, "side": gap_side(gap, main)}

        return {**reply, EDGE_KEY: edge}


class Case(NamedTuple):
    asked: Asked
    lines: dict[str, Optional[float]]
    items: dict[str, list[Item]]


def drawn_case(draw: random.Random, kind: str) -> Case:
    """
    線, しきい値, 比べる相手のあるなしと, 値の近さを変えた問いを 1 つ作る関数

    Parameters
    ----------
    draw: random.Random
        乱数
    kind: str
        usable か choose

    Returns
    ----------
    case: Case
        問い方, 測る項目としきい値, 1 件ごとの値
    """
    count, main = draw.choice([25, 60, 150]), draw.choice(["accuracy", "mae"])
    guard = "mae" if main == "accuracy" else "accuracy"

    def items_of(shift: float) -> list[Item]:
        return [
            {
                "accuracy": int(draw.random() < 0.7 + shift),
                "mae": draw.expovariate(1.0) + 1.0 - 2.0 * shift,
            }
            for _ in range(count)
        ]

    shifts = [-0.25, -0.12, 0.0, 0.12, 0.25]
    center = {"accuracy": 0.7, "mae": 2.0}
    lines: dict[str, Optional[float]] = {main: None}
    if draw.random() < 0.5:
        near = draw.choice([-0.15, 0.0, 0.15])
        lines[guard] = center[guard] + near
    names = ["new", "other"] if kind == "choose" else ["new"]
    if kind == "usable":
        names += [
            name for name in ("current", "simple") if draw.random() < 0.6
        ]
    items = {name: items_of(draw.choice(shifts)) for name in names}
    if draw.random() < 0.05:
        items[names[-1]] = items["new"]
    line = margin = None
    if kind == "usable" and draw.random() < 0.6:
        line = center[main] + draw.choice([-0.15, -0.05, 0.0, 0.1])
    if kind == "choose" and draw.random() < 0.6:
        margin = draw.choice([0.05, 0.2, 0.5])

    return Case(Asked(kind, line, margin), lines, items)


def quest_answer(
    bench: Bench, case: Case, parts: int, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    """
    広げた幅を ML-Quest の決まりにそのまま渡したときの答えを返す関数

    Parameters
    ----------
    bench: Bench
        測った結果を持つもの
    case: Case
        問い
    parts: int
        外れる確率をいくつに割るか
    monkeypatch: pytest.MonkeyPatch
        差の幅を差し替えるもの

    Returns
    ----------
    answer: dict[str, Any]
        judge_usable か judge_choice の値
    """
    wide = {
        name: {
            **bench.kept[name],
            "metrics": [
                widened_entry(entry, parts)
                for entry in bench.kept[name]["metrics"]
            ],
        }
        for name in case.items
        if name in ("new", "other")
    }
    plain = {name: bench.kept[name] for name in case.items if name not in wide}
    found = {**plain, **wide}

    def difference(first: Any, second: Any, metric: str, form: str) -> Any:
        # 簡単なやり方と今のやり方の差は, 「使ってよい」を止めるだけなので広げない
        share = parts if first is found["new"] else 1
        return widened_gap(first, second, metric, form, share)

    with monkeypatch.context() as patch:
        patch.setattr(conclusion, "difference", difference)
        if case.asked.kind == "choose":
            judged: Any = ml_quest.judge_choice(
                found["new"], found["other"], case.asked.margin
            )
        else:
            rivals = found.get("current"), found.get("simple")
            judged = ml_quest.judge_usable(
                found["new"], case.asked.line, *rivals
            )

    return asdict(judged)


@pytest.mark.parametrize("kind", ["usable", "choose"])
def test_same_rules(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    決め直した答えが, 広げた幅を ML-Quest の決まりにそのまま渡した答えと同じことを, い
    ろいろな問いで確かめる関数

    Parameters
    ----------
    kind: str
        問い方
    monkeypatch: pytest.MonkeyPatch
        差の幅を差し替えるもの

    Returns
    ----------
    None
    """
    draw, seen = random.Random(3), Counter[tuple[str, str]]()
    for _ in range(200):
        case, bench = drawn_case(draw, kind), Bench()
        reply = bench.reply(case.asked, case.lines, **case.items)
        plain = reply["answer"]
        name = "level" if kind == "usable" else "answer"
        for looks in (0, 1, 3):
            spread = Spread(1, looks)
            wide = asyncio.run(
                bench.candidates.widen(
                    (cast(Any, bench), {}),
                    {**reply, PLAIN_ANSWER: plain},
                    spread,
                )
            )
            wide = bench.edged(wide, spread)
            told = rejudged(wide, case.asked)
            expected = quest_answer(bench, case, spread.parts(), monkeypatch)
            assert told[name] == expected[name], (case.asked, looks)
            assert told["reasons"] == expected["reasons"]
            missing = [
                WIDE_LINE if item == conclusion.WIDE_LINE else item
                for item in expected["missing"]
            ]
            assert [
                WIDE_LINE if item == conclusion.WIDE_LINE else item
                for item in told["missing"]
            ] == missing
            # 限界の文も, 広げた幅で決めた答えに合うものだけが残る
            for text in (BEHIND_CURRENT, SIMPLE_UNSURE):
                kept = text in expected["limits"]
                assert (text in told["limits"]) == kept, (case.asked, looks)
            if looks == 0:
                assert told["reasons"] == plain["reasons"]
            seen[(plain[name], told[name])] += 1
    # 言い切れていた答えが, 広げるとまだ分からなくなることも, 残ることもある
    known = {plain for plain, _ in seen} - {"unknown"}
    assert len(known) >= 3
    for answer in known:
        assert seen[(answer, answer)] and seen[(answer, "unknown")]
        assert not seen[("unknown", answer)]
    if kind == "choose":
        assert seen[("same", "first")] or seen[("same", "second")]


def test_identical_models(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    全ての件で同じ数だった 2 つのモデルでは, 幅を広げた後も件を増やすようには言わず,
    気にしない差の範囲を決めることだけを言うのを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        差の幅を差し替えるもの

    Returns
    ----------
    None
    """
    items = [{"mae": 1.0 + index / 10} for index in range(30)]
    asked = Asked("choose", None, None)
    case = Case(asked, {"mae": None}, {"new": items, "other": items})
    bench = Bench()
    seen = bench.look(bench.reply(asked, case.lines, **case.items), asked, 1)
    expected = quest_answer(bench, case, 2, monkeypatch)
    assert seen["answer"]["answer"] == expected["answer"] == "unknown"
    assert seen["answer"]["reasons"] == expected["reasons"] == [IDENTICAL]
    assert seen["answer"]["missing"] == expected["missing"] == [SET_MARGIN]


def usable_reply(
    bench: Bench, right: int, line: Optional[float], **rivals: int
) -> tuple[dict[str, Any], Asked]:
    """
    100 件のうち決まった数だけ当たったモデルの, 「使ってよいか」の返事を作る関数

    Parameters
    ----------
    bench: Bench
        測るもの
    right: int
        当たった件の数
    line: Optional[float]
        使ってよい線
    **rivals: int
        比べるやり方の名前から, 当たった件の数

    Returns
    ----------
    found: tuple[dict[str, Any], Asked]
        推論の段階の決めたままの返事と, 問い方
    """
    items = {
        name: [{"accuracy": float(index < hits)} for index in range(100)]
        for name, hits in {"new": right, **rivals}.items()
    }
    asked = Asked("usable", line, None)

    return bench.reply(asked, {"accuracy": None}, **items), asked


def test_looked_usable() -> None:
    """
    1 度目なら届いた線に, 行を足した後の線では届かなければ「まだ分からない」になり, 次
    にすることが出ることと, 今のやり方と比べたときも同じことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    bench = Bench()
    reply, asked = usable_reply(bench, 80, 0.72)
    assert settled_reply(reply, asked)["answer"]["level"] == "unclear"
    for looks in (1, 2):
        answer = bench.look(reply, asked, looks)["answer"]
        assert (answer["level"], answer["label"]) == (
            "unknown",
            "まだ分からない",
        )
        assert (answer["reasons"], answer["missing"]) == ([], [WIDE_LINE])
    # 線を下げれば, 足した後の線でも届く
    reply, asked = usable_reply(bench, 80, 0.6)
    answer = bench.look(reply, asked, 2)["answer"]
    assert answer["level"] == "unclear" and answer["reasons"][0] == REACHED

    # 線の代わりに, 今のやり方と比べる
    reply, asked = usable_reply(bench, 80, None, current=75)
    assert settled_reply(reply, asked)["answer"]["reasons"][0] == BEATS_CURRENT
    seen = bench.look(reply, asked, 1)
    assert seen["answer"]["level"] == "unknown"
    assert seen["answer"]["missing"] == [WIDE_DIFFERENCE]
    assert seen[CURRENT_SIDE] == "unsure"
    # 決め直す前の答えは残る (次に見直すときに使う)
    assert seen[PLAIN_ANSWER]["level"] == "good"
    assert settled_reply({**seen, "answer": reply["answer"]}, asked) == seen

    # 今のやり方のほうが良いという限界も, 広げた幅で言えるときだけ残す
    for current, kept in ((85, False), (95, True)):
        reply, asked = usable_reply(bench, 80, 0.6, current=current)
        assert (
            BEHIND_CURRENT in settled_reply(reply, asked)["answer"]["limits"]
        )
        answer = bench.look(reply, asked, 1)["answer"]
        assert (BEHIND_CURRENT in answer["limits"]) == kept

    # 線に届いたときだけの限界は, まだ分からない答えには残さない
    for rival, count, text in (
        ("current", 95, BEHIND_CURRENT),
        ("simple", 68, SIMPLE_UNSURE),
    ):
        reply, asked = usable_reply(bench, 80, 0.72, **{rival: count})
        assert text in settled_reply(reply, asked)["answer"]["limits"]
        answer = bench.look(reply, asked, 1)["answer"]
        assert answer["level"] == "unknown" and text not in answer["limits"]


def test_looked_simple() -> None:
    """
    線も今のやり方も無いときは, 簡単なやり方との差で決め直し, 差が分からなければ言い
    切らないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    bench = Bench()
    reply, asked = usable_reply(bench, 80, None, simple=50)
    answer = bench.look(reply, asked, 1)["answer"]
    assert (answer["level"], answer["missing"]) == ("unclear", [SET_LINE])
    edge = {**reply[EDGE_KEY], "side": "unsure"}
    answer = bench.look({**reply, EDGE_KEY: edge}, asked, 1)["answer"]
    assert (answer["level"], answer["missing"]) == (
        "unknown",
        [WIDE_DIFFERENCE],
    )
    edge = {**reply[EDGE_KEY], "side": None, "gap": None}
    answer = bench.look({**reply, EDGE_KEY: edge}, asked, 1)["answer"]
    assert (answer["level"], answer["missing"]) == (
        "unknown",
        [WIDE_DIFFERENCE],
    )


@pytest.mark.parametrize(
    ("simple", "reason"), [(43, SIMPLE_REACHED), (42, SIMPLE_NEAR)]
)
def test_plain_line(simple: int, reason: str) -> None:
    """
    簡単なやり方が線に届くかは, 行を足した後も広げる前の幅で見ることと, 答えの限界に,
    そのことを伝える文を選ぶことを確かめる関数

    Parameters
    ----------
    simple: int
        簡単なやり方が 60 件のうち当たった件の数
    reason: str
        答えの 2 つ目の理由

    Returns
    ----------
    None
    """
    bench, asked = Bench(), Asked("usable", 0.6, None)
    items = {
        name: [{"accuracy": float(index < hits)} for index in range(60)]
        for name, hits in {"new": 57, "simple": simple}.items()
    }
    reply = bench.reply(asked, {"accuracy": None}, **items)
    # 簡単なやり方とは, はっきり差がある
    edge = {"side": "reached", "reason": None, "gap": None, "replaced": False}
    reply[EDGE_KEY] = edge
    for looks in (0, 2):
        seen = bench.look(reply, asked, looks)
        first, second = seen["answer"]["reasons"]
        assert first == REACHED and second.startswith(reason)
        assert plain_words(seen, asked) == PLAIN_LINE
    # 広げた幅は線をまたぐので, 伝えないと, 限界の文と食い違う
    rival = seen["simple"]["measurement"]["metrics"][0]
    assert rival["low"] < 0.6 < rival["high"]
    assert (rival[PLAIN_KEY][0] > 0.6) == (reason == SIMPLE_REACHED)


def test_plain_words() -> None:
    """
    広げない幅で見たことの文は, 簡単なやり方を, 線か今のやり方と比べた「使ってよいか」
    の答えでだけ選ぶことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    both = {"simple": 50, "current": 60}
    for line, rivals, words in (
        (0.6, {"simple": 50}, PLAIN_LINE),
        (0.6, both, PLAIN_LINE),
        (0.6, {"current": 60}, ""),
        (0.6, {}, ""),
        (None, both, PLAIN_CURRENT),
        (None, {"simple": 50}, ""),
        (None, {"current": 60}, ""),
    ):
        reply, asked = usable_reply(Bench(), 80, line, **rivals)
        assert plain_words(reply, asked) == words
        for kind in ("choose", "describe"):
            assert plain_words(reply, asked._replace(kind=kind)) == ""
    assert plain_words(None, asked) == ""


@pytest.mark.parametrize("line", [0.6, None])
def test_looked_left_rows(line: Optional[float]) -> None:
    """
    除いた行の分だけ線を厳しくする見直しにも, 広げた幅を使うことを確かめる関数

    Parameters
    ----------
    line: Optional[float]
        使ってよい線. None なら今のやり方と比べる

    Returns
    ----------
    None
    """
    bench = Bench()
    simple = {} if line is None else {"simple": 30}
    rivals = {"current": 60} if line is None else {}
    reply, asked = usable_reply(bench, 80, line, **rivals, **simple)
    assert reply["answer"]["level"] == "good"
    low = (
        bench.look(reply, asked, 1)["measurement"]["metrics"][0]["low"] - 0.6
        if line
        else bench.look(reply, asked, 1)[CURRENT_GAP]["low"]
    )
    main = reply["measurement"]["metrics"][0]
    plain = (main["low"] - 0.6) if line else None
    assert plain is None or plain > low > 0
    levels = {}
    for name, eased in {"under": low - 0.005, "over": low + 0.005}.items():
        effect = {
            "count": 7,
            "metrics": [{"eased": eased}],
            "gap": {"eased": eased},
        }
        seen = bench.look({**reply, "left_out_effect": effect}, asked, 1)
        levels[name] = seen["answer"]
    words = LEFT_EASIER.format("7", "行", LEARN_WITHOUT)
    assert words not in "".join(levels["under"]["reasons"])
    assert levels["over"]["level"] == "unclear"
    assert words in levels["over"]["reasons"]


def test_unread_width() -> None:
    """
    行を足していなければ, 返事を変えず, 1 件ごとの数も読まないことと, 足した後に幅を求
    められなければ, 広げないままの答えを出さないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    bench = Bench()
    reply, asked = usable_reply(bench, 80, None, current=60)
    plain = Measured(settled_reply(reply, asked), None)
    look = bench.candidates.look_over
    assert asyncio.run(look(plain, asked, ALONE)) is plain
    assert bench.read == 0 and LOOKS_KEY not in (plain.reply or {})
    bench.gone = True
    lost = asyncio.run(look(plain, asked, Spread(1, 1)))
    assert lost == Measured(None, UNREAD, passing=True)
    failed = Measured(None, "測れません。")
    assert asyncio.run(look(failed, asked, Spread(1, 1))) is failed


def test_many_looks() -> None:
    """
    足した回数が増えるほど幅が広がり, 何十回足しても幅を求められることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert ALONE.parts() == 1 and Spread(3, 2).parts() == 12
    assert normal_point(0.05) == pytest.approx(1.6449, abs=1e-4)
    assert normal_point(1e-12) == pytest.approx(7.0345, abs=1e-3)
    # 1 から引いても桁が落ちない所では, 2 通りの求め方が同じ点になる
    assert normal_point(0.99e-9) == pytest.approx(normal_point(1.01e-9), 1e-3)
    bench, draw = Bench(), random.Random(5)
    items = {
        name: [
            {"accuracy": float(draw.random() < rate), "mae": draw.random()}
            for _ in range(40)
        ]
        for name, rate in {"new": 0.8, "other": 0.5}.items()
    }
    for metric, form in (("accuracy", "rate"), ("mae", "mean")):
        pair = [
            bench.result(name, values, {metric: None})
            for name, values in items.items()
        ]
        before = 0.0
        for looks in (0, 1, 2, 5, 20, 40, 60):
            parts = Spread(1, looks).parts()
            for groups in (2, 5, 40):
                assert math.isfinite(stretch_of(parts, groups))
            gap = widened_gap(pair[0], pair[1], metric, form, parts)
            assert gap.low is not None and gap.high is not None
            width = gap.high - gap.low
            assert width > before or looks > 5 and width >= before
            before = width


def repeated_claims(
    name: str, start: int, trials: int, seed: int, better: float = 0.0
) -> dict[str, Counter[str]]:
    """
    「言い切れなければ行を足して測り直す」を 6 回まで繰り返し, 言い切った答えを数える
    関数

    Parameters
    ----------
    name: str
        測る項目 (当たり外れの accuracy か, 平均の mae)
    start: int
        初めの件の数. 足すたびに同じ数だけ増やす
    trials: int
        繰り返しの全体を試す回数
    seed: int
        乱数の種
    better: float = 0.0
        1 つ目のモデルが, 本当に良い分. 0 なら 2 つのモデルに差は無い

    Returns
    ----------
    claims: dict[str, Counter[str]]
        wide (足した回数に合わせて広げた幅の答え) と plain (広げない幅の答え) ごとの, 初
        めに言い切った答えの数. later は, wide のうち, 行を足した後で言い切った数
    """
    draw, asked = random.Random(seed), Asked("choose", None, None)

    def pair() -> tuple[Item, Item]:
        # 2 つのモデルは, 同じ件を同じように間違えやすい
        if name == "accuracy":
            hard = draw.choice([-0.25, 0.25])
            return tuple(  # type: ignore[return-value]
                {name: float(draw.random() < 0.7 + hard + more)}
                for more in (better, 0.0)
            )
        base = draw.expovariate(1.0)
        return tuple(  # type: ignore[return-value]
            {name: base + draw.expovariate(1.0) - more}
            for more in (better, 0.0)
        )

    names = ("wide", "plain")
    claims = {key: Counter[str]() for key in (*names, "later")}
    for _ in range(trials):
        bench, rows, open_ones = Bench(), [], set(names)
        for looks in range(7):
            rows += [pair() for _ in range(start)]
            new, other = [[row[side] for row in rows] for side in (0, 1)]
            reply = bench.reply(asked, {name: None}, new=new, other=other)
            told = {
                "plain": reply["answer"]["answer"],
                "wide": bench.look(reply, asked, looks)["answer"]["answer"],
            }
            for key in sorted(open_ones):
                if told[key] != "unknown":
                    claims[key][told[key]] += 1
                    claims["later"][told[key]] += key == "wide" and looks > 0
                    open_ones.remove(key)
            if not open_ones:
                break

    return claims


@pytest.mark.parametrize("name", ["accuracy", "mae"])
def test_repeated_claims(name: str) -> None:
    """
    差の無い 2 つのモデルで, 言い切れるまで行を足すことを 6 回まで繰り返しても, 片方が
    良いと言い切る割合は 10% より小さいことと, 幅を広げなければ超えることを確かめる関数

    Parameters
    ----------
    name: str
        測る項目

    Returns
    ----------
    None
    """
    trials = 80
    claims = repeated_claims(name, 30, trials, 1)
    wide = [claims["wide"][side] / trials for side in ("first", "second")]
    plain = [claims["plain"][side] / trials for side in ("first", "second")]
    assert 0 < max(wide) < 0.1 < max(plain)
    assert sum(wide) < sum(plain)


def test_repeated_truth() -> None:
    """
    本当に差があれば, 1 度目に言い切れなくても, 行を足すと正しく言い切れることを確かめ
    る関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    for name, better in (("accuracy", 0.3), ("mae", 0.5)):
        claims = repeated_claims(name, 40, 20, 2, better)
        assert claims["wide"] == {"first": 20}
        assert claims["later"]["first"] >= 5
