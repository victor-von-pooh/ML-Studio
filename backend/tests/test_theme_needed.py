"""まだ言い切れない答えが, あと何件足せば言い切れそうかの見積もりのテスト"""

import asyncio
import math
import random
import statistics
from typing import Any, Optional

import pytest
from ml_quest.measurement import interval_of, rate_ends
from test_measure_reviews import Reviewing
from test_measures import NEW_BUNDLE, hits_of
from test_theme_added import choosing, grow
from test_theme_candidates import Lining, lining
from test_theme_choices import Choosing
from test_theme_looks import edit_evaluations
from test_theme_rejudge import Bench, Case, Item, drawn_case
from test_theme_rivals import ACTUAL, answers

from ml_studio.theme_candidates import settled_reply
from ml_studio.theme_looks import Spread
from ml_studio.theme_measures import Measures
from ml_studio.theme_needed import (
    MAX_TIMES,
    Needed,
    evened_ends,
    grown_ends,
    grown_reply,
    is_settled,
    judged_need,
    lean_of,
    needed_count,
    needed_items,
    rate_count,
    round_counts,
    spread_of,
)
from ml_studio.theme_results import Asked, Measured
from ml_studio.theme_rivals import EDGE_KEY
from ml_studio.theme_widths import stretch_of

# 使う用意 (fixture) を, ほかのテストから借りる
__all__ = ["answers", "choosing", "lining"]


def looked_at(case: Case, times: int, looks: int) -> tuple[Bench, Any]:
    """
    同じ件を決まった倍だけ並べ, 行を足した回数に合わせて答えを決める関数

    Parameters
    ----------
    case: Case
        問い
    times: int
        件を何倍にするか. 値と差は変わらず, 幅だけが狭くなる
    looks: int
        行を足した回数

    Returns
    ----------
    found: tuple[Bench, Any]
        測ったものと, 決めた返事
    """
    bench = Bench()
    items = {name: values * times for name, values in case.items.items()}
    reply = bench.reply(case.asked, case.lines, **items)
    reply = bench.edged(reply, Spread(1, looks))
    if not looks:
        return bench, settled_reply(reply, case.asked)

    return bench, bench.look(reply, case.asked, looks)


def least_times(case: Case, looks: int, most: int) -> Optional[int]:
    """
    実際に件を増やして測り直したときに, 初めて言い切れる倍率を探す関数

    Parameters
    ----------
    case: Case
        問い
    looks: int
        行を足した回数
    most: int
        探す倍率の上限

    Returns
    ----------
    times: Optional[int]
        倍率. 上限まで言い切れなければ None
    """
    for times in range(1, most + 1):
        if is_settled(looked_at(case, times, looks)[1]):
            return times

    return None


@pytest.mark.parametrize("kind", ["usable", "choose"])
def test_needed_items(kind: str) -> None:
    """
    見積もった件数だけ増やすと, もう 1 回足した後の線で, 本物の幅の計算でもほぼ必ず言い
    切れることと, 要る件数の 2 倍より多くは求めないことを, いろいろな問いで確かめる関数

    Parameters
    ----------
    kind: str
        問い方

    Returns
    ----------
    None
    """
    draw, checked, enough, short = random.Random(8), 0, 0, 0
    while checked < 25:
        case, looks = drawn_case(draw, kind), draw.choice([0, 1, 2])
        rows = len(case.items["new"])
        bench, seen = looked_at(case, 1, looks)
        if is_settled(seen):
            continue
        asked = case.asked
        found = needed_items(bench.candidates, seen, asked, rows)
        count, small = asyncio.run(found)
        # 線も比べる相手も無いか, 差の幅を求められないときだけ, 違いの小ささのせいにしない
        plain = asked.line is None and case.items.keys() == {"new"}
        flat = kind == "choose" and seen["gap"]["low"] is None
        assert small == (count is None and not plain and not flat)
        if count is None or rows + count > 1500:
            continue
        checked += 1
        times = math.ceil((rows + count) / rows)
        least = least_times(case, looks + 1, times + 1)
        assert least is not None and times <= 2 * least
        enough += least <= times
        # 今の線で言い切れる件数では, 足した後の線に届かないことがある
        before = least_times(case, looks, times + 1)
        assert before is not None and before <= least
        short += before < least
    # 食い違う件が数件だけのときは, 1 件の違いで向きを言えるかが変わる
    assert enough >= checked - 1
    assert short >= 5


@pytest.mark.parametrize(
    ("rows", "right", "line"),
    [(20, 18, 0.95), (25, 23, 0.97), (25, 24, 0.9), (25, 23, 0.85)],
)
def test_lopsided_width(rows: int, right: int, line: float) -> None:
    """
    1 に近い割合のように, 件が少なくて幅の片側だけが狭いときも, 狭い側と広い側のどちら
    でも, 要る件数を頭の 2 桁に切り上げた数だけを求めることを確かめる関数

    Parameters
    ----------
    rows: int
        測った件の数
    right: int
        当たった件の数
    line: float
        使ってよい線. 値より上なら幅の狭い側, 下なら広い側で決まる

    Returns
    ----------
    None
    """
    items = [{"accuracy": float(index < right)} for index in range(rows)]
    asked = Asked("usable", line, None)
    case = Case(asked, {"accuracy": None}, {"new": items})
    count = needed_count(looked_at(case, 1, 0)[1], asked, rows)
    least = least_times(case, 1, 20)
    assert count is not None
    # 件数は倍率でしか増やせないので, 見積もった倍率も切り上げて比べる
    assert math.ceil((rows + count) / rows) == least

    def reaches(added: int) -> bool:
        value = right / rows
        ends = rate_ends(value, rows + added)
        low, high = [
            value + (end - value) * stretch_of(2, rows) for end in ends
        ]
        return bool(low >= line or high < line)

    exact = next(added for added in range(1, 100 * rows) if reaches(added))
    assert count == next(
        shown for shown in round_counts(100 * rows) if shown >= exact
    )


def test_least_with_margin() -> None:
    """
    件数を増やすと, 片方を選ぶ答えから「差が無い」に替わる途中で, また言い切れなくなる問
    いでも, 初めて言い切れる件数を返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    draw = random.Random(1)
    # 差は, 決めた範囲より小さい. もう片方の精度は, しきい値のすぐ下
    shifts = [draw.gauss(0.0, 1.7) for _ in range(60)]
    middle = statistics.mean(shifts)
    new: list[Item] = [
        {"mae": 5.0, "accuracy": float(index < 49)} for index in range(60)
    ]
    other: list[Item] = [
        {"mae": 5.3 + shift - middle, "accuracy": float(index < 31)}
        for index, shift in enumerate(shifts)
    ]
    asked = Asked("choose", None, 0.5)
    lines = {"mae": None, "accuracy": 0.55}
    case = Case(asked, lines, {"new": new, "other": other})
    seen = looked_at(case, 1, 0)[1]
    counts = [*round_counts(60 * (MAX_TIMES - 1))]
    settled = [
        is_settled(settled_reply(grown_reply(seen, (60 + count) / 60), asked))
        for count in counts
    ]
    first = settled.index(True)
    assert first > 0 and False in settled[first:] and settled[-1]
    assert needed_count(seen, asked, 60) == counts[first]


@pytest.mark.parametrize("rate", [0.0, 0.05, 0.5, 0.97, 1.0])
def test_rate_count(rate: float) -> None:
    """
    割合の幅の広さから, 1 件に満たない数でも, 実質の件の数を逆算できることを確かめる関数

    Parameters
    ----------
    rate: float
        割合

    Returns
    ----------
    None
    """
    for count in (0.3, 20, 137.5, 100000):
        low, high = rate_ends(rate, count)
        assert rate_count(rate, high - low) == pytest.approx(count, rel=1e-6)
        grown = grown_ends(rate, high - low, 3.0)
        assert grown == pytest.approx(rate_ends(rate, 3 * count))


def test_grouped_rate() -> None:
    """
    似た行がまとまっているときも, 増やした後の割合の幅を, 本当の幅より狭くも, 1 割より広
    くも見積もらないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    draw = random.Random(3)
    rights = [draw.choice([1, 3, 4, 4]) for _ in range(24)]

    def width(times: int) -> tuple[float, float, float]:
        pairs = {
            f"{turn}-{group}-{index}": (
                float(index < right),
                1.0,
                ("会員", f"{turn}-{group}"),
            )
            for turn in range(times)
            for group, right in enumerate(rights)
            for index in range(4)
        }
        found = interval_of(pairs, "rate")
        return found.value, found.low, found.high

    rate, low, high = width(1)
    assert rate_count(rate, high - low) < 0.8 * 4 * len(rights)
    for times in (2, 5, 20):
        _, *real = width(times)
        ends = grown_ends(rate, high - low, times)
        assert 1.0 <= (ends[1] - ends[0]) / (real[1] - real[0]) <= 1.1


def skewed_case(name: str, kind: str, draw: random.Random) -> Case:
    """
    30 件に 1 件だけ誤差が大きく外れ, その外れのために言い切れない問いを作る関数

    Parameters
    ----------
    name: str
        測る項目 (mae か rmse)
    kind: str
        問い方. usable は値より少し緩い線と, choose はふだんは少し悪い前のモデルと比べる
    draw: random.Random
        乱数

    Returns
    ----------
    case: Case
        60 件の問い
    """
    power = 2 if name == "rmse" else 1
    base = [draw.expovariate(1.0) + 1.0 for _ in range(60)]
    jumps = [8.0 * (index % 30 == 15) for index in range(60)]
    new: list[Item] = [
        {name: (value + jump) ** power}
        for value, jump in zip(base, jumps, strict=True)
    ]
    if kind == "choose":
        worse: list[Item] = [
            {name: (value + 1.0 + 0.3 * draw.random()) ** power}
            for value in base
        ]
        return Case(
            Asked(kind, None, None), {name: None}, {"new": new, "other": worse}
        )
    entry = Bench().result("new", new, {name: None})["metrics"][0]
    line = entry["value"] + (entry["high"] - entry["value"]) / 3

    return Case(Asked(kind, line, None), {name: None}, {"new": new})


@pytest.mark.parametrize(
    ("name", "kind"),
    [("mae", "usable"), ("rmse", "usable"), ("rmse", "choose")],
)
def test_needed_skewed(name: str, kind: str) -> None:
    """
    誤差がたまに大きく外れて, 幅の片側だけが長いときも, 要る件数の 1.3 倍より多くは見
    積もらず, 少なく見積もりすぎもしないことを, 中央の値で確かめる関数

    Parameters
    ----------
    name: str
        測る項目
    kind: str
        問い方

    Returns
    ----------
    None
    """
    ratios = []
    for seed in range(20):
        case = skewed_case(name, kind, random.Random(seed))
        bench, seen = looked_at(case, 1, 0)
        entry = seen["gap"] or seen["measurement"]["metrics"][0]
        assert entry["high"] - entry["value"] > 1.2 * (
            entry["value"] - entry["low"]
        )
        count, _ = asyncio.run(
            needed_items(bench.candidates, seen, case.asked, 60)
        )
        least = least_times(case, 1, 40)
        assert count is not None and least is not None and least > 2
        ratios.append((60 + count) / 60 / least)
    # 差の幅は上限まで伸びていて, 本当の偏りが分からないので, 少なめになる
    assert 0.8 < statistics.median(ratios) < 1.3


@pytest.mark.parametrize("form", ["ratio", "root"])
def test_evened_ends(form: str) -> None:
    """
    件が増えたときの幅の長いほうが, ML-Quest が同じ形の値から求める長さとほぼ同じになる
    ことと, 左右の長さが同じなら変えないことを確かめる関数

    Parameters
    ----------
    form: str
        幅を差で取るか (ratio), 比で取るか (root)

    Returns
    ----------
    None
    """
    draw, name = random.Random(4), "mae" if form == "ratio" else "rmse"
    plain = [draw.expovariate(1.0) for _ in range(60)]
    items: list[Item] = [
        {name: value + 12.0 * (index % 20 == 9)}
        for index, value in enumerate(plain)
    ]
    now, later = [
        Bench().result("new", items * times, {name: None})["metrics"][0]
        for times in (1, 9)
    ]
    assert now["form"] == form

    def lengths(entry: dict[str, Any]) -> list[float]:
        value = entry["value"]
        if form == "root":
            return [abs(math.log(entry[k] / value)) for k in ("low", "high")]
        return [abs(entry[k] - value) for k in ("low", "high")]

    evened = evened_ends(now, form == "root", 9)
    short, long = lengths(now)
    kept, moved = lengths(evened)
    assert kept == short < moved < long
    # 9 倍の件では, 幅は 3 分の 1 になる. 偏りを薄めなければ, 長いほうが合わない
    actual = lengths(later)[1]
    assert moved / 3 == pytest.approx(actual, rel=0.06)
    assert long / 3 > 1.2 * actual
    even = {**now, "low": 1.0, "value": 2.0, "high": 3.0}
    assert evened_ends(even, False, 9) == even
    # 伸ばせる上限の 1.8 倍より長ければ, 上限になる偏りとみなす
    most = lean_of(1.8, 59)
    assert lean_of(5.0, 59) == pytest.approx(most, abs=1e-2)
    assert lean_of(1.2, 59) < most < 1.0


def test_needed_hits() -> None:
    """
    当たり外れを件ごとに比べた差の幅は, 値の偏りで伸ばしたものではないので, 両側を同じ
    だけ縮め, 要る件数より少なく見積もらないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    for more, less, looks in ((7, 5, 1), (9, 6, 1), (12, 8, 1)):
        # 初めの more 件は 1 つ目だけ, 続く less 件は 2 つ目だけが当たる
        new: list[Item] = [
            {"accuracy": float(index < more)} for index in range(25)
        ]
        other: list[Item] = [
            {"accuracy": float(more <= index < more + less)}
            for index in range(25)
        ]
        asked = Asked("choose", None, None)
        case = Case(asked, {"accuracy": None}, {"new": new, "other": other})
        count = needed_count(looked_at(case, 1, looks)[1], asked, 25)
        least = least_times(case, looks + 1, 20)
        assert count is not None and least is not None
        assert least <= (25 + count) / 25 <= 1.3 * least


def test_never_enough() -> None:
    """
    2 つの結果が同じか, 値が線の上か, 測れていなければ, 件数を見積もらないことと, その
    うち違いが小さすぎるときだけを見分けることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    items: list[Item] = [
        {"accuracy": float(index < 40)} for index in range(50)
    ]
    line: dict[str, Optional[float]] = {"accuracy": None}
    for asked, rivals, small in (
        (Asked("choose", None, None), {"other": items}, True),
        (Asked("usable", 0.8, None), {}, True),
        # 線も, 比べる相手も無い
        (Asked("usable", None, None), {}, False),
    ):
        bench = Bench()
        reply = bench.reply(asked, line, new=items, **rivals)
        seen = settled_reply(reply, asked)
        assert not is_settled(seen)
        need = asyncio.run(needed_items(bench.candidates, seen, asked, 50))
        assert need == Needed(None, small)
    # 誤差が全ての件で同じ 2 つのモデル (差の幅が 0)
    errors: list[Item] = [{"mae": 1.0 + index / 10} for index in range(50)]
    asked = Asked("choose", None, None)
    reply = bench.reply(asked, {"mae": None}, new=errors, other=errors)
    assert reply["gap"]["low"] == reply["gap"]["high"] == 0.0
    found = judged_need(settled_reply(reply, asked), asked, 50)
    assert found == Needed(None, True)
    # 差が小さくて, 上限の倍率まで増やしても届かない
    asked = Asked("usable", 0.799, None)
    seen = settled_reply(bench.reply(asked, line, new=items), asked)
    assert judged_need(seen, asked, 50) == Needed(None, True)
    found = judged_need(seen, Asked("usable", 0.7, None), 50)
    assert found.rows is not None and not found.small


@pytest.mark.parametrize("kind", ["usable", "choose"])
def test_other_cause(kind: str) -> None:
    """
    違いが小さくても, しきい値の値を測れないなど, 件数のほかに言い切れない理由があれば,
    「違いが小さすぎる」とは言わないことを確かめる関数

    Parameters
    ----------
    kind: str
        問い方

    Returns
    ----------
    None
    """
    line = 0.8 if kind == "usable" else None
    asked = Asked(kind, line, None)
    items: list[Item] = [
        {"accuracy": float(index < 40), "mae": 1.0 + index % 5}
        for index in range(50)
    ]
    rivals = {} if kind == "usable" else {"other": items}
    lines: dict[str, Optional[float]] = {"accuracy": None, "mae": 9.0}
    reply = Bench().reply(asked, lines, new=items, **rivals)
    seen = settled_reply(reply, asked)
    assert judged_need(seen, asked, 50) == Needed(None, True)
    sides = [reply, *([reply["other"]] if rivals else [])]
    for side in sides:
        (_, guard) = side["measurement"]["metrics"]
        guard.update(value=None, low=None, high=None, reason="測れません。")
    seen = settled_reply(reply, asked)
    assert not is_settled(seen)
    assert judged_need(seen, asked, 50) == Needed(None, False)


def test_small_with_margin() -> None:
    """
    気にしない差の範囲を決めた問いで, 差が範囲の端とほとんど同じなら, どれだけ増やして
    も言い切れそうにないことと, 差の幅を求められなければそうは言わないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    draw = random.Random(5)
    shifts = [draw.gauss(0.0, 1.0) for _ in range(50)]
    middle = statistics.mean(shifts)
    new: list[Item] = [{"mae": 9.0} for _ in shifts]
    other: list[Item] = [{"mae": 9.5 + one - middle} for one in shifts]
    asked = Asked("choose", None, 0.499)
    reply = Bench().reply(asked, {"mae": None}, new=new, other=other)
    assert judged_need(settled_reply(reply, asked), asked, 50).rows is not None
    # 差の向きがまだ分からず, 範囲に収まるかも決まらないほど, 差が範囲の端に近い
    guarded = {"mae": None, "accuracy": 0.5}
    halves = [
        {**one, "accuracy": float(turn % 2)} for turn, one in enumerate(new)
    ]
    reply = Bench().reply(asked, guarded, new=halves, other=halves)
    seen = settled_reply(reply, asked)
    assert judged_need(seen, asked, 50) == Needed(None, True)
    gone = {
        **seen["gap"],
        "low": None,
        "high": None,
        "reason": "幅がありません。",
    }
    assert judged_need({**seen, "gap": gone}, asked, 50) == Needed(None)


def test_needed_guard() -> None:
    """
    選ばれるはずの相手がしきい値を守れるかを言い切れないときも, 相手の幅を縮めて見積もる
    ことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """

    def items_of(right: int) -> list[Item]:
        return [
            {"accuracy": float(index < right), "mae": 1.0 + index % 5 / 5}
            for index in range(100)
        ]

    asked = Asked("choose", None, None)
    lines = {"accuracy": None, "mae": 1.42}
    case = Case(asked, lines, {"new": items_of(40), "other": items_of(80)})
    seen = looked_at(case, 1, 0)[1]
    assert not is_settled(seen)
    count, least = needed_count(seen, asked, 100), least_times(case, 1, 20)
    assert count is not None and least is not None and least > 2
    assert least - 1 <= (100 + count) / 100 <= 1.3 * least


def test_lost_items() -> None:
    """
    今のやり方との差を求めるのに要る結果が消えていれば, 見積もらないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    bench, asked = Bench(), Asked("usable", None, None)
    pair = [
        [{"accuracy": float(index < right)} for index in range(100)]
        for right in (80, 77)
    ]
    reply = bench.reply(
        asked, {"accuracy": None}, new=pair[0], current=pair[1]
    )
    seen = settled_reply(reply, asked)
    find = bench.candidates
    count, _ = asyncio.run(needed_items(find, seen, asked, 100))
    assert count is not None and 20 < count < 100
    find.kept.clear()
    bench.gone = True
    lost = asyncio.run(needed_items(find, seen, asked, 100))
    assert lost == Needed(None, False)


def test_round_counts() -> None:
    """
    見積もる件数の候補が, 頭の 2 桁だけの数で, 上限まで抜けなく並ぶことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    found = list(round_counts(12_500))
    assert found[:3] == [1, 2, 3] and found[98:102] == [99, 100, 110, 120]
    assert found[-4:] == [9900, 10000, 11000, 12000]
    assert all(set(str(count)[2:]) <= {"0"} for count in found)
    steps = [
        after / count for count, after in zip(found, found[1:], strict=False)
    ]
    assert max(steps[9:]) <= 1.1
    assert list(round_counts(0)) == [] and MAX_TIMES > 1


@pytest.fixture
def replies(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """
    画面に下書きを返すときの, 答えを決めた後の返事を集める関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        測る処理を差し替えるもの

    Returns
    ----------
    replies: list[dict[str, Any]]
        返事 (新しいものが最後)
    """
    replies, read_all = [], Measures.read_all

    async def read(measures: Measures, *given: Any) -> Measured:
        measured = await read_all(measures, *given)
        assert measured.reply is not None
        replies.append(measured.reply)

        return measured

    monkeypatch.setattr(Measures, "read_all", read)

    return replies


def test_needed_after_grown(
    choosing: Choosing, replies: list[dict[str, Any]]
) -> None:
    """
    画面の下書きと同じ返事から見積もれて, 足した回数が増えると要る件数も増えることを確
    かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    replies: list[dict[str, Any]]
        答えを決めた後の返事

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    choosing.meter.hits["b-2"] = hits_of(76)
    asked, counts = Asked("usable", 0.7, None), []
    for looks in range(3):
        if looks:
            start = 1000 * looks
            grow(choosing, second, range(start, start + 40))
        seen = choosing.measured(second, line=0.7)
        assert seen["undecided"] is not None
        assert spread_of(replies[-1]) == Spread(1, looks)
        counts.append(needed_count(replies[-1], asked, 100) or 0)
    assert 0 < counts[0] < counts[1] < counts[2]


def test_needed_lineup(lining: Lining, replies: list[dict[str, Any]]) -> None:
    """
    並べたほかのモデルとの差がはっきりしないときも, モデルの数と, 足した後の回数の両方
    で広げた幅から見積もることを確かめる関数

    Parameters
    ----------
    lining: Lining
        利用者
    replies: list[dict[str, Any]]
        答えを決めた後の返事

    Returns
    ----------
    None
    """
    problem = lining.start(kind="choose", compare=["前のモデル", "新しい案"])
    lining.build(problem, hits_of(62), hits_of(86), hits_of(90))
    found = lining.measured(problem, kind="choose")
    assert found["undecided"] is not None
    reply, asked = replies[-1], Asked("choose", None, None)
    assert spread_of(reply) == Spread(3, 0)
    (near,) = [
        row["against"]
        for row in reply["lineup"]["rows"]
        if row["name"] == "深い木"
    ]
    count = needed_count(reply, asked, 100)
    assert near["value"] == pytest.approx(0.04) and count is not None
    wider = stretch_of(6, 100) / stretch_of(3, 100)

    def half(times: float) -> float:
        return float((near["value"] - near["low"]) * wider / math.sqrt(times))

    assert half((100 + count) / 100) < near["value"]
    assert half((100 + count / 1.2) / 100) > near["value"]
    # 気にしない差の範囲を決めれば, 少ない件数で足りる
    eased = needed_count(reply, asked._replace(margin=0.15), 100)
    assert eased is not None and eased < count


@pytest.mark.parametrize("name", ["accuracy", "precision"])
def test_needed_rivals(
    answers: Reviewing, replies: list[dict[str, Any]], name: str
) -> None:
    """
    簡単なやり方との差がはっきりしないときも, その差の幅を返事に残し, もう 1 回足した
    後の線まで広げた幅から見積もることを確かめる関数

    Parameters
    ----------
    answers: Reviewing
        利用者
    replies: list[dict[str, Any]]
        答えを決めた後の返事
    name: str
        測る項目. precision では, いつも当たりを返すやり方と比べる

    Returns
    ----------
    None
    """
    answers.meter.hits.update({"simple": hits_of(75), "b-2": hits_of(78)})
    if name == "precision":
        answers.meter.actual = ACTUAL
        answers.meter.hits["simple"] = [1 - one for one in ACTUAL]
        answers.meter.hits[NEW_BUNDLE] = hits_of(56)
    problem = answers.start({"name": name, "better": "higher"})
    asked, gaps, counts = Asked("usable", None, None), [], []
    for looks in (0, 1):
        edit_evaluations(answers, looks)
        # 測った結果を覚えていても, 前の回数で広げた幅は使わない
        answers.measured(problem, reuse=True)
        assert answers.measured(problem)["draft"]["verdict"] is None
        assert replies[-1][EDGE_KEY] == replies[-2][EDGE_KEY]
        assert replies[-1][EDGE_KEY]["side"] == "unsure"
        gaps.append(replies[-1][EDGE_KEY]["gap"])
        counts.append(needed_count(replies[-1], asked, 100) or 0)
    halves = [(gap["high"] - gap["low"]) / 2 for gap in gaps]
    stretch = stretch_of(2, gaps[0]["groups"])
    assert halves[1] == pytest.approx(halves[0] * stretch, rel=0.02)
    assert 0 < counts[0] < counts[1]
